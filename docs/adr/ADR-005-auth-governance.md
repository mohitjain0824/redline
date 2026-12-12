# ADR-005: Sign-in, roles and the approval guarantee

## Status

Accepted (M07, Sat 19 Dec). Decided by the project owner. Supersedes the dev-only `X-Dev-User` / `X-Dev-Role`
headers of M05.

## Context

M05 and M06 took the user and role from two headers that anyone on the machine could set. M07 must tie every
decision to a signed-in user, keep high and critical items Manager-only, and show that 10 bypass attempts fail.
The plan was Entra ID (app registration, app roles, MSAL Angular). M07.md allows a fallback if the Entra setup
stalls: a two-user demo login that keeps the same role checks. The project owner chose the fallback for M07;
Entra ID moves to the buffer days.

## Decision

**One token format for both modes.** The API accepts only bearer tokens shaped like Entra ID access tokens:
RS256 JWTs with `iss`, `aud`, `exp`, `iat`, `sub`, `preferred_username` and an app-roles claim
`roles: ["Analyst"]` or `["Manager"]`. `app/auth/tokens.py` validates them:

- only RS256: `alg: none`, HS256 and key confusion (HS256 with the public key as the secret) are refused before
  any key is used;
- signature through a key source chosen by `kid`: in demo mode the API's own key, in entra mode the tenant's
  JWKS (`https://login.microsoftonline.com/<tenant>/discovery/v2.0/keys`, cached by `PyJWKClient`);
- `iss` and `aud` must match the settings; `exp` is checked with 30 s leeway;
- no known role gives 403, not a guessed default.

**Demo mode (`AUTH_MODE=demo`, M07).** `POST /auth/login` signs in one of two seeded users, `arun` (Analyst)
and `priya` (Manager), and returns a 60-minute token. Passwords come from `DEMO_ANALYST_PASSWORD` and
`DEMO_MANAGER_PASSWORD`. Only scrypt digests are kept, and the code has no defaults: a user without a
password cannot sign in. Compose supplies local-only defaults, and the API is bound to loopback. After five
failed attempts in 5 minutes a username gets 429. The signing key is created on first use in a volume
(`/srv/auth`, owner-only) and is published at `GET /auth/jwks.json`.

**Entra mode (`AUTH_MODE=entra`, built, not yet live).** Same validator and same role checks. The issuer is
`https://login.microsoftonline.com/<ENTRA_TENANT_ID>/v2.0`, the audience is `ENTRA_CLIENT_ID`, and there is no
login route. Unit-tested against a fake JWKS.

**Roles per endpoint.**

| Endpoint | Analyst | Manager |
| --- | --- | --- |
| `/health`, `/auth/login`, `/auth/jwks.json` | open | open |
| contracts, reviews, events, audit, export, chat, `/auth/me` | yes | yes |
| `PUT .../redline` (medium and low items) | yes | yes |
| `PUT .../redline` on high, critical or unassessed | 409 | 409 (use the queue) |
| `GET /approvals`, `POST .../approval` | 403 | yes |
| `POST /reviews/{id}/cancel` while awaiting approval | 403 | yes |

Every router except auth and health is mounted with the signed-in dependency. Manager-only routes add
`require_manager`, and the approval route checks the role a second time inline. Audit entries take the actor
(`preferred_username`) and role from the token.

**The approval guarantee.** A paused review moves on only when a `resume` job runs and the graph's approval
gate finds no open item. An item is closed only by an `approvals` row, and the only way to write one is
`POST .../approval` by a Manager. A resume with no decision pauses again. There is no HTTP route that resumes a
review. `tests/test_approval_bypass.py` tries ten ways around this, and all ten fail:

1. no token; 2. an Analyst token; 3. an expired Manager token; 4. a Manager role signed by another key (our
`kid` and an unknown one); 5. an Analyst token with `roles` edited; 6. `alg: none`, and HS256 signed with the
public key; 7. a Manager token for another audience or issuer; 8. a graph resume with no decision, and no
resume route among the write endpoints; 9. a replayed decision (409, one row); 10. an Analyst going around the
queue (redline `PUT` 409, cancel 403).

**Web.** `Auth` (signals) keeps the session in sessionStorage, so it lasts for this tab only, and drops it at
expiry. `authInterceptor` adds the token to API calls only, and a 401 ends the session. `authGuard` covers
every route, and `managerGuard` covers `/approvals`. An Analyst sees no Approvals link and no queue link. The
review event stream is now read with `fetch` (`FetchEventStream`, the same shape as `EventSource` for
`SseService`), because `EventSource` cannot send an `Authorization` header. The chat already used `fetch` and
now sends the token too.

**Chat rate limit.** 6 questions per user per minute (`CHAT_RATE_PER_MINUTE`), counted in memory per API
process, gives 429 with `Retry-After`.

## Moving to Entra ID (buffer days)

1. With approval, run `az ad app create` and `az ad sp create`: one registration with app roles `Analyst` and
   `Manager`, an exposed API scope, `requestedAccessTokenVersion: 2`, and SPA redirect
   `http://localhost:4200`. Then assign two test users (created by the owner) to the roles. Script it in
   `infra/entra/`.
2. API: `AUTH_MODE=entra`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`. Nothing else changes.
3. Web: MSAL Angular (`@azure/msal-angular`, standalone providers) replaces the login page. `Auth.headers()`
   asks MSAL for a token (`acquireTokenSilent`), so the interceptor, chat and event stream keep working.
   `user.role` comes from the ID token's `roles`.
4. e2e: keep the demo mode for `make e2e` (no real passwords in automation), plus one manual Entra check.

## Consequences

- Every write and every decision is tied to a token. The audit log shows who did what, as which role.
- Demo mode is for the local stack only. M09 must deploy with `AUTH_MODE=entra`, or keep demo mode with real
  secrets in Key Vault and say so in the README.
- The login failure limit and the chat limit are per process and reset on restart; M08/M10 may move them to
  Postgres.
- Tokens are not revoked before they expire (60 minutes); signing out only drops the tab's copy.
