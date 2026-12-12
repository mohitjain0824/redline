# /// script
# requires-python = ">=3.12"
# dependencies = ["cryptography>=43"]
# ///
"""Deploy Redline to rg-redline-dev (make deploy; ADR-006).

Full run (a person at a terminal): Bicep in two stages, each shown with what-if and confirmed with
y/N, the generated secrets in Key Vault, image builds in ACR, the web build and its upload.

--apps-only (the GitHub workflow): new images and a new web build on the existing resources. It
cannot change infrastructure, and only it accepts --yes.

Secrets are never printed or passed on a command line: they go to az through a temporary file, and to
the Static Web Apps CLI through an environment variable.
"""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
RESOURCE_GROUP = "rg-redline-dev"
SWA_CLI = "@azure/static-web-apps-cli@2.1.0"
WEB_NAME = "redline-web"
PROVIDERS = ("App", "ContainerRegistry", "DBforPostgreSQL", "KeyVault", "Storage", "Web")
APPS = {"redline-api": "redline-api", "redline-worker": "redline-api", "redline-mcp": "redline-mcp"}
# What each image is built from; a temporary copy, so nothing else (no .env) is ever uploaded.
CONTEXTS = {
    "redline-api": (
        ROOT,
        "services/api/Dockerfile",
        (
            "services/api/pyproject.toml",
            "services/api/uv.lock",
            "services/api/alembic.ini",
            "services/api/app",
            "services/api/migrations",
            "services/api/Dockerfile",
            "data/playbook/rules.json",
        ),
    ),
    "redline-mcp": (
        ROOT / "services" / "mcp",
        "Dockerfile",
        ("pyproject.toml", "uv.lock", "redline_mcp", "Dockerfile"),
    ),
}
ESTIMATE = (
    "Estimated monthly cost: Postgres B1ms about USD 13, ACR Basic about USD 5, Container Apps "
    "(scale to zero), Storage and Key Vault under USD 2; Static Web Apps Free."
)


class DeployError(RuntimeError):
    pass


def tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise DeployError(f"{name} is not installed or not on PATH")
    return path


def run(args: list[str], *, env: dict[str, str] | None = None, cwd: Path = ROOT, check: bool = True):
    """Run a command, capturing output. Never put a secret in args: they appear in error messages."""
    done = subprocess.run(
        [tool(args[0]), *args[1:]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **(env or {})},
        cwd=cwd,
        check=False,
    )
    if check and done.returncode != 0:
        raise DeployError(f"{' '.join(args[:4])} failed:\n{done.stderr.strip()[-4000:]}")
    return done


def az(*args: str, env: dict[str, str] | None = None, check: bool = True):
    env = {"AZURE_EXTENSION_USE_DYNAMIC_INSTALL": "yes_without_prompt", **(env or {})}
    return run(["az", *args, "--only-show-errors"], env=env, check=check)


def az_json(*args: str, env: dict[str, str] | None = None):
    return json.loads(az(*args, "--output", "json", env=env).stdout or "null")


# --- Pure parts (tested in scripts/tests) ------------------------------------------


def check_resource_group(name: str) -> str:
    if name != RESOURCE_GROUP:
        raise DeployError(f"Redline deploys only to {RESOURCE_GROUP}, not {name!r}")
    return name


def confirm(question: str, ask: Callable[[str], str] = input) -> bool:
    try:
        return ask(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def summarize_what_if(result: dict) -> str:
    """One line per resource that would change, and counts of the rest."""
    changes = result.get("changes") or []
    counts = Counter(c["changeType"] for c in changes)
    lines = [
        f"  {c['changeType']:<8} {c['resourceId'].split('/providers/')[-1]}"
        for c in changes
        if c["changeType"] not in ("Ignore", "NoChange", "Unsupported")
    ]
    totals = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items())) or "nothing"
    return "\n".join([*sorted(lines), f"  Total: {totals}"])


def image_tag(sha: str, dirty: bool) -> str:
    return f"{sha}-dirty-{int(time.time())}" if dirty else sha


def https_origin(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.hostname == "localhost":
        raise DeployError(f"a deployed address must be https and not localhost: {url!r}")
    return f"https://{parts.netloc}"


def environment_ts(api_url: str, web_url: str) -> str:
    api, web = https_origin(api_url), https_origin(web_url)
    return (
        "// Written by scripts/deploy.py for the deployed build; not committed.\n"
        "export const environment = {\n"
        f"  apiUrl: '{api}',\n"
        # Unused by the demo sign-in; ready for Entra ID (ADR-005).
        f"  msal: {{ clientId: '', authority: '', redirectUri: '{web}' }},\n"
        "};\n"
    )


def swa_config(template: str, api_url: str) -> str:
    config = template.replace("__API_ORIGIN__", https_origin(api_url))
    json.loads(config)  # a broken template fails here, not on the deployed site
    return config


def generated_secrets() -> dict[str, Callable[[], str]]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    def signing_key() -> str:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()

    return {
        # The suffix satisfies Postgres's "three of four character classes" rule.
        "postgres-password": lambda: secrets.token_urlsafe(32) + "aA1",
        "demo-analyst-password": lambda: secrets.token_urlsafe(18),
        "demo-manager-password": lambda: secrets.token_urlsafe(18),
        "demo-signing-key": signing_key,
    }


# --- Azure steps --------------------------------------------------------------------


def register_providers() -> None:
    missing = [
        f"Microsoft.{p}"
        for p in PROVIDERS
        if az(
            "provider", "show", "-n", f"Microsoft.{p}", "--query", "registrationState", "-o", "tsv"
        ).stdout.strip()
        != "Registered"
    ]
    if not missing:
        return
    print(f"These resource providers are not registered on the subscription: {', '.join(missing)}")
    if not confirm("Register them (subscription setting, no cost)?"):
        raise DeployError("not registered; nothing was deployed")
    for name in missing:
        print(f"Registering {name} ...")
        az("provider", "register", "-n", name, "--wait")


def budget_email(override: str, signed_in: str) -> str:
    """REDLINE_BUDGET_EMAIL, else the signed-in account when it is an address, else no budget."""
    address = override.strip() or signed_in.strip()
    return address if "@" in address and "#" not in address else ""


def bicep_stage(group: str, name: str, env: dict[str, str], ask: Callable[[str], str] = input) -> dict:
    """what-if, ask, create. Returns the deployment's outputs."""
    template = ["--resource-group", group, "--parameters", str(ROOT / "infra" / "main.bicepparam")]
    print(f"\nwhat-if for {name} in {group} ...")
    plan = az_json("deployment", "group", "what-if", *template, "--no-pretty-print", env=env)
    print(summarize_what_if(plan))
    print(ESTIMATE)
    if not confirm(f"Create or update these resources in {group}?", ask):
        raise DeployError("not confirmed; this stage was not deployed")
    print(f"Deploying {name} (several minutes the first time) ...")
    done = az_json("deployment", "group", "create", "--name", name, *template, env=env)
    return {k: v["value"] for k, v in done["properties"]["outputs"].items()}


def ensure_secrets(vault: str, attempts: int = 12) -> None:
    """Create each generated secret that is missing. A new role assignment takes a minute to apply."""
    for attempt in range(attempts):
        listed = az("keyvault", "secret", "list", "--vault-name", vault, "-o", "json", check=False)
        if listed.returncode == 0:
            break
        if attempt == attempts - 1:
            raise DeployError(f"cannot read {vault}:\n{listed.stderr.strip()[-2000:]}")
        print("Waiting for Key Vault access to take effect ...")
        time.sleep(15)
    present = {s["name"] for s in json.loads(listed.stdout)}
    for name, make in generated_secrets().items():
        if name in present:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "value"
            file.write_bytes(make().encode())
            az(
                "keyvault", "secret", "set", "--vault-name", vault, "--name", name,
                "--file", str(file), "--encoding", "utf-8", "--output", "none",
            )  # fmt: skip
        print(f"Created secret {name} in {vault}")


def current_tag() -> str:
    sha = run(["git", "rev-parse", "--short=12", "HEAD"]).stdout.strip()
    dirty = bool(run(["git", "status", "--porcelain"]).stdout.strip())
    return image_tag(sha, dirty)


def stage_context(image: str, into: Path) -> Path:
    base, _, paths = CONTEXTS[image]
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".env*")
    for relative in paths:
        source, target = base / relative, into / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, ignore=ignore)
        else:
            shutil.copy2(source, target)
    return into


def build_images(registry: str, server: str, tag: str) -> dict[str, str]:
    images = {}
    for image, (_, dockerfile, _) in CONTEXTS.items():
        with tempfile.TemporaryDirectory() as tmp:
            context = stage_context(image, Path(tmp))
            print(f"Building {image}:{tag} in {registry} ...")
            done = run(
                ["az", "acr", "build", "--registry", registry, "--image", f"{image}:{tag}",
                 "--file", str(context / dockerfile), "--no-logs", "--only-show-errors",
                 "--output", "json", str(context)],
                check=False,
            )  # fmt: skip
            if done.returncode != 0 or '"Succeeded"' not in done.stdout:
                raise DeployError(
                    f"the {image} build failed (az acr task logs --registry {registry}):\n"
                    f"{(done.stderr or done.stdout).strip()[-3000:]}"
                )
        images[image] = f"{server}/{image}:{tag}"
    return images


def publish_web(api_url: str, web_url: str, group: str) -> None:
    web = ROOT / "apps" / "web"
    (web / "src" / "environments" / "environment.deploy.ts").write_text(
        environment_ts(api_url, web_url), encoding="utf-8"
    )
    print("Building the web app ...")
    if not (web / "node_modules").exists():
        run(["npm", "ci", "--no-audit", "--no-fund"], cwd=web)
    run(["npm", "run", "build", "--", "--configuration", "production,deploy"], cwd=web)
    dist = web / "dist" / "web" / "browser"
    template = (web / "staticwebapp.config.json").read_text(encoding="utf-8")
    (dist / "staticwebapp.config.json").write_text(swa_config(template, api_url), encoding="utf-8")
    token = az(
        "staticwebapp", "secrets", "list", "--name", WEB_NAME, "--resource-group", group,
        "--query", "properties.apiKey", "-o", "tsv",
    ).stdout.strip()  # fmt: skip
    print("Uploading to Static Web Apps ...")
    run(
        ["npx", "--yes", SWA_CLI, "deploy", str(dist), "--env", "production"],
        env={"SWA_CLI_DEPLOYMENT_TOKEN": token},
        cwd=web,
    )


def wait_healthy(api_url: str, seconds: int = 300) -> None:
    deadline = time.monotonic() + seconds
    print(f"Waiting for {api_url}/health (a cold start takes a minute) ...")
    while True:
        try:
            with urllib.request.urlopen(f"{api_url}/health", timeout=30) as response:
                if response.status == 200:
                    print("API healthy")
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            if time.monotonic() > deadline:
                raise DeployError(f"the API did not become healthy: {err}") from None
        time.sleep(5)


def discover(group: str) -> dict[str, str]:
    """The existing resources' names and addresses (--apps-only reads them; Reader is enough)."""
    registries = az_json("acr", "list", "--resource-group", group)
    if len(registries) != 1:
        raise DeployError(f"expected one container registry in {group}: run make deploy first")
    api = az_json("containerapp", "show", "--name", "redline-api", "--resource-group", group)
    web = az_json("staticwebapp", "show", "--name", WEB_NAME, "--resource-group", group)
    return {
        "registryName": registries[0]["name"],
        "registryServer": registries[0]["loginServer"],
        "apiUrl": f"https://{api['properties']['configuration']['ingress']['fqdn']}",
        "webUrl": f"https://{web['defaultHostname']}",
    }


def deploy_apps_only(group: str) -> None:
    found = discover(group)
    images = build_images(found["registryName"], found["registryServer"], current_tag())
    for app, image in APPS.items():
        print(f"Updating {app} ...")
        az(
            "containerapp", "update", "--name", app, "--resource-group", group,
            "--image", images[image], "--output", "none",
        )  # fmt: skip
    wait_healthy(found["apiUrl"])
    publish_web(found["apiUrl"], found["webUrl"], group)
    print(f"Deployed: {found['webUrl']}")


def deploy_all(group: str) -> None:
    register_providers()
    deployer = az("ad", "signed-in-user", "show", "--query", "id", "-o", "tsv").stdout.strip()
    account = az("account", "show", "--query", "user.name", "-o", "tsv").stdout
    email = budget_email(os.environ.get("REDLINE_BUDGET_EMAIL", ""), account)
    if not email:
        print("No budget alert address: set REDLINE_BUDGET_EMAIL to deploy the budget.")
    env = {
        "REDLINE_DEPLOYER_ID": deployer,
        "REDLINE_DEPLOY_APPS": "false",
        "REDLINE_BUDGET_EMAIL": email,
    }
    foundation = bicep_stage(group, "redline-foundation", env)
    ensure_secrets(foundation["vaultName"])
    images = build_images(foundation["registryName"], foundation["registryServer"], current_tag())
    env |= {
        "REDLINE_DEPLOY_APPS": "true",
        "REDLINE_API_IMAGE": images["redline-api"],
        "REDLINE_MCP_IMAGE": images["redline-mcp"],
    }
    outputs = bicep_stage(group, "redline-apps", env)
    wait_healthy(outputs["apiUrl"])
    publish_web(outputs["apiUrl"], outputs["webUrl"], group)
    print(
        f"\nWeb:  {outputs['webUrl']}\nAPI:  {outputs['apiUrl']}\nMCP:  {outputs['mcpUrl']}/mcp\n"
        f"Demo passwords: az keyvault secret show --vault-name {outputs['vaultName']} "
        "--name demo-analyst-password --query value -o tsv (and demo-manager-password)\n"
        f"GitHub variables: AZURE_CLIENT_ID={outputs['deployClientId']} "
        f"AZURE_EVALS_CLIENT_ID={outputs['evalsClientId']} AZURE_VAULT_NAME={outputs['vaultName']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--resource-group", default=RESOURCE_GROUP)
    parser.add_argument("--apps-only", action="store_true", help="images and web; no infrastructure")
    parser.add_argument("--yes", action="store_true", help="only with --apps-only")
    args = parser.parse_args(argv)
    try:
        group = check_resource_group(args.resource_group)
        if args.yes and not args.apps_only:
            raise DeployError("--yes is only for --apps-only: infrastructure changes are confirmed")
        account = az_json("account", "show")
        print(f"Subscription: {account['name']} ({account['id']}), resource group {group}")
        if args.apps_only:
            if not args.yes and not confirm(f"Deploy new images and web build to {group}?"):
                raise DeployError("not confirmed")
            deploy_apps_only(group)
        else:
            deploy_all(group)
    except DeployError as err:
        print(f"deploy: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
