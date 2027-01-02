# Configuration

Every setting is an environment variable, and all of them are optional.

"App" is the Streamlit app (`streamlit run app.py`). "API" is the REST API (`credsbanking api`).

| Variable | Default | Used by | Example |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | empty (the offline agent runs) | App | `sk-ant-...` |
| `CREDSBANKING_DB` | `.data/credsbanking.db` | Both | `/var/lib/credsbanking/app.db` |
| `CREDSBANKING_RULES` | bundled `data/schemes.json` | Both | `/etc/credsbanking/schemes.json` |
| `CREDSBANKING_OFFICER_PIN` | empty (demo branch only, unlocked) | App | legacy Bhilwara demo PIN |
| `CREDSBANKING_OFFICER_PINS` | empty | App | JSON map of branch IDs to unique PINs |
| `CREDSBANKING_OFFICER_TOKEN` | empty (officer API is off) | API | legacy Bhilwara demo token |
| `CREDSBANKING_OFFICER_TOKENS` | empty | API | JSON map of branch IDs to unique tokens |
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
- **Rules file:** check a custom file with `credsbanking rules validate path/to/schemes.json`.
- **Officer token:** make one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- **Encryption:** keep the key safe. If you lose it, encrypted files can't be read. See
  [SECURITY.md](../SECURITY.md#encryption-at-rest).

For hosting steps, see [DEPLOY.md](../DEPLOY.md).

## Branch routing

Three fictional demo lenders are seeded: `demo-bhilwara`, `demo-jaipur`, and
`demo-ajmer`. The registry records each bank, branch, district and accepted scheme IDs.
Existing applications automatically migrate to the original Bhilwara branch; their
previous audit histories and encrypted content are preserved.

The owner selects a branch accepting **every** scheme in the plan before approving.
The eligibility and analysis API responses expose `eligible_lenders`; pass the chosen
`id` as `lender_id` in the approved application request. Empty plans may only route to
the original demo branch for manual review. The selected lender is recorded in the
new file and audit event, not recomputed during officer review.

For multi-branch operation set the officer PIN and/or token mappings to JSON objects
whose keys are branch IDs and values are distinct secrets. For example, using placeholders:
`{"demo-bhilwara":"<unique-secret-A>","demo-ajmer":"<unique-secret-B>"}`.
Use strong secrets; never commit actual credentials. A PIN or token authorizes only its
own branch. The legacy single credentials apply exclusively to Bhilwara. Explicit
mappings take precedence for that branch. Unknown branches, invalid configuration
and ambiguous shared credentials are rejected. Without any PIN configuration the
Streamlit page remains an unlocked Bhilwara demo only; configure PINs and proper
deployment access controls before handling any actual data. Without tokens the officer
API stays disabled. Demo reset cannot delete a store containing owner/API or other-branch files.
