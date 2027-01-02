# Configuration

Every setting is an environment variable, and all of them are optional.

"App" is the Streamlit app (`streamlit run app.py`). "API" is the REST API (`credsbanking api`).

| Variable | Default | Used by | Example |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | empty (the offline agent runs) | App | `sk-ant-...` |
| `CREDSBANKING_DB` | `.data/credsbanking.db` | Both | `/var/lib/credsbanking/app.db` |
| `CREDSBANKING_RULES` | bundled `data/schemes.json` | Both | `/etc/credsbanking/schemes.json` |
| `CREDSBANKING_OFFICER_PIN` | empty (bank page is not locked) | App | `2468` (demo mode only; ignored in OIDC mode) |
| `CREDSBANKING_OFFICER_TOKEN` | empty (officer API is off) | API | a long random string (demo mode only; ignored in OIDC mode) |
| `CREDSBANKING_AUTH_MODE` | empty (auto-detect) | Both | `oidc` or `demo` |
| `CREDSBANKING_OIDC_ISSUER` | empty | Both | `https://idp.example.org/realms/bank` |
| `CREDSBANKING_OIDC_CLIENT_ID` | empty | Both | `credsbanking-ui` |
| `CREDSBANKING_OIDC_CLIENT_SECRET` | empty (public client) | App | confidential client secret (never commit) |
| `CREDSBANKING_OIDC_AUDIENCE` | `CREDSBANKING_OIDC_CLIENT_ID` | API | `credsbanking-api` |
| `CREDSBANKING_OIDC_REDIRECT_URI` | empty | App | `https://app.example.org/bank` |
| `CREDSBANKING_OIDC_POST_LOGOUT_REDIRECT_URI` | empty | App | `https://app.example.org/` |
| `CREDSBANKING_OIDC_SCOPES` | `openid profile` | App | `openid profile` |
| `CREDSBANKING_OIDC_ROLE_CLAIM` | empty (checks client, `realm_access.roles`, `roles`) | Both | `realm_access.roles` |
| `CREDSBANKING_OIDC_DEFAULT_BRANCH` | required for OIDC submissions without a destination | Both | `bhilwara` |
| `CREDSBANKING_OIDC_BRANCH_CLAIM` | `branch_id` | Both | `branch_id` |
| `CREDSBANKING_OIDC_ALGORITHMS` | `RS256,ES256` | Both | `RS256` (asymmetric only) |
| `CREDSBANKING_OIDC_JWKS_URL` | discovery `jwks_uri` | Both | `https://idp.example.org/.../certs` |
| `CREDSBANKING_OIDC_JWKS_CACHE_SECONDS` | `300` | Both | `300` |
| `CREDSBANKING_OIDC_JWKS_MIN_REFRESH_SECONDS` | `5` | Both | `5` |
| `CREDSBANKING_OIDC_CLOCK_SKEW_SECONDS` | `30` | Both | `30` |
| `CREDSBANKING_OIDC_TIMEOUT_SECONDS` | `5` | Both | `5` |
| `CREDSBANKING_OIDC_SESSION_MAX_SECONDS` | `1800` | App | `900` (bounded by `min(id_token.exp, now + cap)`) |
| `CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP` | `false` | Both | `true` (local dev/tests only) |
| `CREDSBANKING_CORS_ORIGINS` | empty (no CORS headers) | API | `http://localhost:3000,https://example.org` |
| `CREDSBANKING_KEY` | empty (new loan files are stored unencrypted) | Both | output of `credsbanking keys generate` |
| `CREDSBANKING_OLD_KEYS` | empty | Both | previous key(s), comma-separated |
| `CREDSBANKING_MODEL` | `claude-sonnet-5-5` | App | a Claude model ID |

The `credsbanking` command line also reads `CREDSBANKING_DB`, `CREDSBANKING_RULES`,
`CREDSBANKING_KEY` and `CREDSBANKING_OLD_KEYS`.

## Setting a variable

The code does not load `.env` files by itself. Set variables in the shell or in your host's settings.

```bash
# macOS / Linux
export CREDSBANKING_OFFICER_PIN=2468
streamlit run app.py
```

```powershell
# Windows PowerShell
$env:CREDSBANKING_OFFICER_PIN = "2468"
streamlit run app.py
```

To load everything from a `.env` file on macOS / Linux, run `set -a; source .env; set +a` first.

## Notes

- **Claude mode:** the app also accepts a key pasted under **AI mode** in the sidebar, or a
  Streamlit secret named `ANTHROPIC_API_KEY`.
- **Shared database:** the default path is relative to the folder you start from. Start the app
  and the API from the same folder, or give both the same absolute `CREDSBANKING_DB`.
- **Rules file:** check a custom file with `credsbanking rules validate path/to/schemes.json`. State packs are read from
  a `packs` folder next to it; without that folder there are no state schemes.
- **Officer token:** make one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- **Encryption:** keep the key safe. If you lose it, encrypted files can't be read. See
  [SECURITY.md](../SECURITY.md#encryption-at-rest).

For hosting steps, see [DEPLOY.md](../DEPLOY.md).
