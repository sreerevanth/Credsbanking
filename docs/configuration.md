# Configuration

Every setting is an environment variable, and all of them are optional.

"App" is the Streamlit app (`streamlit run app.py`). "API" is the REST API (`credsbanking api`).

| Variable | Default | Used by | Example |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | empty (the offline agent runs) | App | `sk-ant-...` |
| `CREDSBANKING_DB` | `.data/credsbanking.db` | Both | `/var/lib/credsbanking/app.db` |
| `CREDSBANKING_RULES` | bundled `data/schemes.json` | Both | `/etc/credsbanking/schemes.json` |
| `CREDSBANKING_OFFICER_PIN` | empty (bank page is not locked) | App | `2468` |
| `CREDSBANKING_OFFICER_TOKEN` | empty (officer API is off) | API | a long random string |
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
