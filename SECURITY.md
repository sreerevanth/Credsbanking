# Security and privacy policy

Credsbanking handles bank statements and loan files, so we take security and privacy
problems seriously.

## Reporting a vulnerability

**Please don't open a public issue.** Report privately through GitHub instead:

1. Go to the repository's **Security** tab.
2. Click **Report a vulnerability** and describe the problem, how to reproduce it, and its impact.

We aim to acknowledge reports within 3 days and to share a fix plan within 10 days.
We will credit you in the release notes unless you'd rather stay anonymous.

## What counts

- Anything that lets someone see another person's application, statement or score.
- Ways to submit a file to the bank queue without the owner's approval.
- Ways for protected attributes (gender, caste category, religion, region) to reach the
  readiness score or the loan file where no scheme requires them.
- Bypassing the officer PIN (`CREDSBANKING_OFFICER_PIN`), the officer API token, or OpenID Connect
  authentication/role/branch enforcement.
- Authentication downgrade from OIDC mode to demo mode, or cross-branch access to applications
  or audit logs.
- Injection, path traversal, or unsafe parsing of uploaded statements and images.
- Secrets (API keys, client secrets, tokens) leaking into logs, URLs, the UI, audit events or the loan file.

## Supported versions

Only the latest `main` branch is supported while the project is pre-1.0.

## Encryption at rest

With `CREDSBANKING_KEY` set, each application's `file_json`, `draft_md` and `documents_json`
are encrypted with AES-256-GCM under a random per-application data key. That data key is
wrapped by the key-encryption key. The row reference and column name are bound in as associated
data, so a ciphertext copied to another row or column fails to decrypt. SQLite runs with
`secure_delete` on, and `credsbanking keys encrypt-existing` vacuums the file afterwards, so the
replaced plaintext doesn't stay in free pages.

**What it protects against:** a copied or stolen database file, a backup, or a disk that leaves
your control without the key. Also casual reading of loan files by someone with database access
but not the key.

**What it does not protect against:**
- Someone who has both the database and the key: the app server's environment, or a leaked `.env`.
- A compromised running app, which decrypts files to show them.
- Fields kept plain on purpose so the officer queue works: business and owner name, trade,
  district, state, amount, score, status, officer notes and the status history.
- Plaintext the operating system kept elsewhere: swap, crash dumps, SQLite journal fragments on
  the disk.

**Keys:** keep `CREDSBANKING_KEY` in a secret manager, not in the repository. Losing it makes
encrypted files unreadable, and there is no recovery. Rotate by moving the old key to
`CREDSBANKING_OLD_KEYS`, setting the new one and running `credsbanking keys rotate`. Then remove
the old key. For a KMS, implement `wrap`/`unwrap` (see `credsbanking/crypto.py`) and register it
with `crypto.set_provider()`, so the key never sits in the app's environment.

The status history is hash-chained (`credsbanking audit verify`). Keep the head from
`credsbanking audit head` outside the database, because someone who can rewrite the database can
rebuild the chain.

## OpenID Connect (OIDC) and Role-Based Access Control

Credsbanking supports optional OpenID Connect authentication for the Streamlit bank-officer
workspace and the `/v1/officer/*` REST API. Demo modes (PIN, bearer token, or open demo UI)
remain available only when OIDC is not configured.

### Mode separation and fail-closed defaults

- `CREDSBANKING_AUTH_MODE=oidc` enforces OIDC strictly. Partial or invalid OIDC configuration
  fails closed (`503` in the API, blocked screen in the UI).
- If any `CREDSBANKING_OIDC_*` indicator variable (`ISSUER`, `CLIENT_ID`, `AUDIENCE`, `JWKS_URL`)
  is set while `CREDSBANKING_AUTH_MODE` is unset, OIDC activates automatically and legacy PIN or
  static bearer-token credentials are ignored.
- Combining `CREDSBANKING_AUTH_MODE=demo` with `CREDSBANKING_OIDC_*` fails closed so an operator
  cannot accidentally run an ambiguous dual-mode setup.
- Invalid or expired OIDC tokens never fall back to demo authentication (`401 Unauthorized`).

### Token and protocol verification

Implemented in `credsbanking/auth.py` and `credsbanking/oidc.py`:

- **Asymmetric signing only:** `RS256` and `ES256` by default (configurable via
  `CREDSBANKING_OIDC_ALGORITHMS` within `RS*/PS*/ES*`). `none` and symmetric algorithms (`HS*`)
  are rejected both in configuration and during verification.
- **Discovery and JWKS:** HTTPS is required unless `CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP=true`
  is explicitly set for local development or testing. Discovery metadata `issuer` must match
  the configured issuer exactly. HTTP requests disable redirects (`follow_redirects=False`).
- **Key rotation and IdP outages:** Public keys are cached with a TTL (`300s` default). An unknown
  `kid` triggers a cooldown-gated JWKS refresh (`5s` default) to support key rotation without
  allowing unauthenticated JWKS flooding. Unreachable or malformed discovery/JWKS endpoints fail
  closed (`503 Service Unavailable`).
- **Claims validation:** `iss`, `aud`, `exp`, `iat`, and `sub` are required and verified (plus
  `nbf` when present, `nonce` with constant-time comparison for ID tokens, and `azp` for
  multi-audience ID tokens). Unverified payload claims are never trusted.
- **Browser sign-in flow:** Authorization Code flow with CSPRNG `state`, `nonce`, PKCE
  `S256`, and browser binding derived from Streamlit's `_streamlit_xsrf` cookie (V2 cookie is
  unmasked to its stable 16-byte token so mask rotation does not break redirects, then stored
  only as an HMAC-SHA256 digest in memory). Missing or mismatched browser bindings fail closed
  and consume the single-use transaction. Callback query parameters are cleared immediately after
  exchange, and raw tokens are discarded after verification rather than persisted in session
  state, URLs, logs, or audit events.
- **Bounded UI session lifetime:** The Streamlit officer workspace stores only an
  `AuthenticatedSession` (`principal`, `authenticated_at`, `expires_at`) bounded by
  `min(id_token.exp, authenticated_at + CREDSBANKING_OIDC_SESSION_MAX_SECONDS)` (default `1800s`).
  Every rerun checks expiry before trusting cached state; expired, malformed, or bare
  `oidc_principal` state clears auth and sensitive officer selection/search/table keys and
  requires fresh SSO sign-in (never falling back to demo mode).

### Role permissions

Every OIDC caller must carry **exactly one** recognized Credsbanking role (`officer`,
`branch_admin`, or `auditor`) and a valid `branch_id` claim (`^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`).
Missing roles, unknown roles, ambiguous multiple roles, missing branch assignments, and invalid
branch identifiers are denied (`403 Forbidden`).

| Capability | `officer` | `branch_admin` | `auditor` |
|---|---|---|---|
| `GET /v1/officer/me` | Own principal summary | Own principal summary | Own principal summary |
| `GET /v1/officer/applications` | Own branch only | Own branch only | Own branch only |
| `GET /v1/officer/applications/{ref}` | Own branch only (`404` other) | Own branch only (`404` other) | Own branch only (`404` other) |
| `PATCH /v1/officer/applications/{ref}` | Own branch only | Own branch only | Denied (`403`) |
| `GET /v1/officer/audit/verify` | Denied (`403`) | Own branch only | Own branch only |
| `GET /v1/officer/audit/export` | Denied (`403`) | Own branch only | Own branch only |
| Cross-branch `?branch_id=<other>` | Denied (`403`) | Denied (`403`) | Denied (`403`) |
| Reset demo queue (UI) | Disabled in OIDC mode | Disabled in OIDC mode | Disabled in OIDC mode |

Permissions and branch filters are enforced server-side in FastAPI and `credsbanking/store.py`,
not only by hiding Streamlit controls. Cross-branch detail/update attempts return `404` to avoid
enumerating foreign application references.

Administrative capabilities beyond branch-scoped status updates and branch audit verification/export
(for example user management or cross-branch access) are intentionally out of scope pending
maintainer guidance.

### Audit identity

Status updates recorded in `events.actor` use the stable verified identity:

```text
oidc:<sub> (<role>@<branch_id>)
```

Access tokens, ID tokens, emails, and display names are never recorded in `events`.
`PATCH /v1/officer/applications/{ref}` forbids extra request fields (`extra="forbid"`) so callers
cannot spoof `actor`, `role`, or `branch_id`. Existing `credsbanking-audit-v1` events remain valid.

### Known security limitations

- **In-memory PKCE/state/binding store:** `PendingAuthStore` and the ephemeral HMAC key for
  browser-binding digests live in process memory with a 5-minute TTL and single-use pop. It is
  suitable for local development and single-process deployments only. A reverse proxy cannot share the app's
  transaction store or binding key. Route the login, callback and Streamlit connection to
  the same worker. Without affinity, use one worker until both secrets and pending state
  are shared with atomic consumption.
- **Browser-binding cookie limitations in Streamlit:** The binding token is read from
  Streamlit's built-in `_streamlit_xsrf` cookie via `st.context.cookies` (requiring
  `server.enableXsrfProtection = true`; if disabled or stripped by a proxy, OIDC sign-in fails
  closed). Because Streamlit's frontend JS reads `_streamlit_xsrf` for double-submit XSRF checks,
  that cookie is not `HttpOnly`. Same-origin XSS would therefore defeat browser binding as well
  as any in-origin session. A hardened proxy can add a separate access control layer.
- **Branch routing.** Configure a trusted default receiving branch for guided and chat
  submissions. Explicit API branch IDs select a destination only and confer no read access.
  Existing unassigned records remain hidden until an operator maps them (see DEPLOY.md).
- **Branch audit exports.** The CLI requires explicit branch mode. It checks event hashes,
  per-file links, event count and the last included hash. Global predecessors may be omitted.
  This cannot prove global completeness, branch membership or detect removal of an entire
  file by someone able to rewrite the header. Preserve a separate anchored global log.

## For contributors

- Never commit real bank statements, Aadhaar or PAN numbers, phone numbers or API keys.
  Use the synthetic data in `data/`.
- Keep secrets in environment variables or `.streamlit/secrets.toml` (git-ignored).
- Without OIDC configured, the bank workspace and officer API are **demo grade**: a PIN or static
  bearer token, no user accounts. Don't deploy them with real data without proper authentication
  and TLS.
