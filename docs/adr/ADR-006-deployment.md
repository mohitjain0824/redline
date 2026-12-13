# ADR-006: Deployment

## Status

Accepted (M09, 12 Dec 2026). The live numbers are in `docs/progress.md`.

## Context

Redline needs a public URL, provisioned by code and deployed by GitHub Actions without stored cloud
keys, on a budget of ₹2,000. The repository is public. The Foundry, Document Intelligence, AI Search
and Application Insights resources already exist in `rg-redline-dev`.

## Decision

**Hosting.** Container Apps for `api`, `worker` and `mcp` (all scale from zero, one replica at most),
Static Web Apps (Free) for `web`, Postgres Flexible Server B1ms, one Azure Files share for uploads and
the Document Intelligence cache, ACR Basic with no admin user. All in East US 2 with two exceptions:
AI Search stays in East US (ADR-002), and Postgres is in **Central US**. On 12 Dec 2026 East US 2
refused `Standard_B1ms` with `SkuNotAvailable` (although `list-skus` offers it) and East US is
restricted for this subscription. Each query therefore crosses regions.

**Infrastructure and delivery are separate.** `make deploy` (Bicep, two stages) shows `what-if` and
asks before each stage; `--yes` is refused for it. `deploy.yml` only builds images, updates the three
apps and uploads the web build. So the identity GitHub uses can change no infrastructure and assign no
roles.

**Secrets.** The application is unchanged and reads environment variables. In Azure each secret
is a Key Vault reference read with the apps' user-assigned identity. Bicep copies the existing
services' keys into the vault with `listKeys`, so they never reach the repo or a terminal; the
database password, demo passwords and demo signing key are generated once by `scripts/deploy.py`.

The plan's "role assignments, no keys" is met for Key Vault and ACR, not for the model, search and
document services: those are still called with keys (held in Key Vault). Moving them to Entra tokens
means changing the one LLM wrapper and three clients, and is left for later.

One key is outside the vault: Container Apps mounts Azure Files with the storage account key, held in
the environment's storage definition.

**Identities (GitHub OIDC, no client secrets).**

| Identity | Accepted from | May |
| --- | --- | --- |
| `id-redline-app` | the three apps | read vault secrets, pull from ACR |
| `id-redline-deploy` | the `production` environment only | read the group, build in ACR, update the three apps and the web site |
| `id-redline-evals` | pull requests and `main` | read three secrets (Foundry, Document Intelligence, search query key), each scoped to the secret |

The repository uses immutable OIDC subjects, so the federated credentials carry the owner and
repository IDs.

**Database network.** Public endpoint with the "Azure services" firewall rule and TLS, not a VNet. A
VNet would need a workload-profile environment and private DNS, past the budget. The rule admits
connections from any Azure tenant, so the generated 45-character password is what protects it.

**Worker scaling.** A KEDA `postgresql` rule counts queued and running jobs; the worker sleeps when
there are none. A review waits for a cold start (under a minute) after idle time.

**Sign-in.** Demo mode (ADR-005) with the two seeded users and generated passwords. The Compose
default passwords do not exist in the deployment. Entra ID replaces this when it lands.

**Cost a month (estimate).** Postgres B1ms about USD 13, ACR Basic about USD 5, Container Apps,
Storage and Key Vault under USD 2, Static Web Apps free. Model calls are separate, about USD 0.01 a
contract.

## Consequences

- A push to `main` updates the running apps in under 10 minutes; a change under `infra/` does not
  apply until someone runs `make deploy`.
- The api runs migrations as it starts, so a new worker image can briefly run against the old schema.
- Rotating a service key means updating the vault secret (`make deploy` does it) and restarting the
  apps.
- One replica of the api and worker keeps the in-memory rate limits and request pacing correct, and
  caps throughput; M10's load test will show whether that holds.
- Anyone with write access to the repository can read the three eval keys from a workflow.
- Deleting the resource group removes everything; the vault is recoverable for 7 days.

## Addendum (M10): budget alert and load

**Budget.** `infra/modules/budget.bicep` adds `redline-budget` on `rg-redline-dev`: ₹2,000 a month, alerts at 50, 80 and 100% of actual cost, to `REDLINE_BUDGET_EMAIL` (not committed; `make deploy` falls back to the signed-in account). The budget made in the portal is on the whole subscription and is left as it is, so Bicep needs no rights outside the group.

**Load.** With one replica each, 10 concurrent reviews all finished with no errors (`make load`), at a p50 of about 4 minutes. The limit is the model deployments' 20 requests a minute, not the containers, so the replica cap stays.
