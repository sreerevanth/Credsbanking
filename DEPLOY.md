# Deploy Credsbanking (free public link)

The app is a single Streamlit project with no external services, so it deploys in a few minutes.

For every environment variable and its default, see [docs/configuration.md](docs/configuration.md).

## Option 1 · Streamlit Community Cloud (recommended, free)

1. Merge the latest code into the `main` branch on GitHub.
2. Go to **https://share.streamlit.io** and sign in with your GitHub account.
3. Click **Create app → Deploy a public app from GitHub**.
4. Fill in:
   - **Repository:** `sreerevanth/Credsbanking`
   - **Branch:** `main`
   - **Main file path:** `app.py`
   - **App URL:** pick something short, e.g. `credsbanking`
5. *(Optional, for Claude mode)* Open **Advanced settings → Secrets** and add:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   ```
   Without a key, the built-in offline agent runs everything.
6. Click **Deploy**. The first build takes 3–5 minutes (it installs the OCR model).

`packages.txt` installs the two system libraries the OCR engine needs; `requirements.txt` has the Python packages.

**Note:** Streamlit Cloud's disk is temporary. The bank queue resets when the app restarts and is re-seeded with demo files automatically. That's fine for a demo; production would use Postgres.

## Option 2 · Hugging Face Spaces (free)

1. Create a new Space → **Docker** → blank template.
2. Push this repo to the Space (or link it), keeping the `Dockerfile`.
3. In the Space settings, add a variable `PORT=7860`, and optionally a secret `ANTHROPIC_API_KEY`.

## Option 3 · Any Docker host (Render, Railway, Cloud Run)

```bash
docker build -t credsbanking .
docker run -p 8501:8501 credsbanking
```

Set `ANTHROPIC_API_KEY` as an environment variable to enable Claude mode.

## Before the demo: checklist

- [ ] Open the public link once, so the app is warm when judges arrive
- [ ] Click **⚡ See the 60-second demo** on the home page and check it reaches results
- [ ] Switch to **हिन्दी** and send one message
- [ ] Open **Bank officer** and click a file
- [ ] Have `data/sample_statement_sunita.pdf` and `data/sample_quotation_photo.jpg` downloaded, to show uploads live

## Troubleshooting

Each error below was reproduced on the systems listed with it.

### `ImportError: libGL.so.1: cannot open shared object file: No such file or directory`

You may see `libxcb.so.1` or `libgthread-2.0.so.0` in place of `libGL.so.1`. The cause and fix are the same.

**When:** the OCR engine loads, for example to read a quotation photo, on a minimal Linux install
(Ubuntu 24.04 and Debian 13, Python 3.12).

**Why:** OpenCV, which the OCR engine uses, needs system libraries that `pip` doesn't install. The
error names only the first one missing.

**Fix** (Debian/Ubuntu):

```bash
sudo apt update && sudo apt install libgl1 libglib2.0-0
```

The `Dockerfile` and `packages.txt` (Streamlit Cloud) already install both.

### `Port 8501 is not available`

**When:** you start the app with `--server.port 8501` while something else, often an earlier run, is
using that port (Windows 11, Python 3.13; Debian 13, Python 3.12). Without `--server.port`, Streamlit
moves to the next free port, so check the URL it prints.

**Fix:** use another port:

```bash
streamlit run app.py --server.port 8502
```

Or find the process that holds the port, then stop it:

```bash
# Windows (the last column is the PID)
netstat -ano | findstr :8501
taskkill /PID <PID> /F

# Linux
lsof -i :8501
kill <PID>
```

### `error while attempting to bind on address ('127.0.0.1', 8000)`

The line starts with `[Errno 10048]` on Windows and `[Errno 98]` on Linux.

**When:** you run `credsbanking api` while port 8000 is in use (Windows 11, Python 3.13; Debian 13,
Python 3.12). Unlike Streamlit, the API never moves to another port by itself.

**Fix:** use another port, or free port 8000 as shown above:

```bash
credsbanking api --port 8001
```

## Running the REST API

The API is a separate process from the Streamlit app and uses the same `CREDSBANKING_DB`:

```bash
pip install -r requirements.txt && pip install -e .
CREDSBANKING_OFFICER_TOKEN=change-me uvicorn credsbanking.api:app --host 0.0.0.0 --port 8000
```

With Docker, override the command:

```bash
docker run -p 8000:8000 -e CREDSBANKING_OFFICER_TOKEN=change-me credsbanking \
  uvicorn credsbanking.api:app --host 0.0.0.0 --port 8000
```

## Locking the bank workspace (demo mode)

For quick demos without an identity provider, set `CREDSBANKING_OFFICER_PIN` (Streamlit UI) and/or
`CREDSBANKING_OFFICER_TOKEN` (REST API). These are demo-grade only; use OpenID Connect below for
user accounts and role-based branch isolation. See [SECURITY.md](SECURITY.md).

## Optional OpenID Connect (Keycloak dev setup)

Credsbanking includes a development-only Docker Compose stack with Keycloak 26 and a pre-imported
realm (`deploy/keycloak/credsbanking-realm.json`).

### 1. Start Keycloak

```bash
docker compose -f docker-compose.keycloak.yml up -d
```

Wait for the health check to report healthy (Keycloak runs at `http://localhost:8080`, realm
`credsbanking`). Admin console credentials are **development-only**: `admin` / `dev-only-change-me`.

### 2. Configure environment variables

Copy `.env.oidc.example` to `.env` (never commit `.env`) and load it into your shell:

```bash
cp .env.oidc.example .env
set -a; source .env; set +a
```

### 3. Run the Streamlit app and REST API

```bash
streamlit run app.py
# In a second terminal (with the same .env loaded):
credsbanking api --port 8000
```

Open `http://localhost:8501/bank` and click **Sign in with SSO**.

### 4. Synthetic development accounts

All accounts below are fictional and strictly for local testing:

| Username | Password (dev only) | Role | `branch_id` | Expected behavior |
|---|---|---|---|---|
| `officer_bhilwara` | `dev-officer-only` | `officer` | `bhilwara` | Sees/updates `bhilwara` files only (3 demo files); audit endpoints return `403` |
| `admin_bhilwara` | `dev-admin-only` | `branch_admin` | `bhilwara` | Sees/updates `bhilwara` files + verifies/exports `bhilwara` audit log |
| `auditor_bhilwara` | `dev-auditor-only` | `auditor` | `bhilwara` | Read-only `bhilwara` files + verifies/exports `bhilwara` audit log (`PATCH` returns `403`) |
| `officer_jaipur` | `dev-jaipur-only` | `officer` | `jaipur` | Sees/updates `jaipur` files only (other 3 demo files) |
| `unassigned_user` | `dev-unassigned-only` | `officer` | *(missing)* | Denied (`403`) — missing branch assignment |

### 5. Stop Keycloak

```bash
docker compose -f docker-compose.keycloak.yml down
```

### Production deployment requirements

- Serve the app, API, and identity provider over **HTTPS** and leave
  `CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP` unset (`false`).
- Keep Streamlit's `server.enableXsrfProtection = true` (the default) and ensure any reverse
  proxy forwards the `_streamlit_xsrf` cookie; OIDC browser sign-in fails closed if that cookie
  is missing.
- Tune `CREDSBANKING_OIDC_SESSION_MAX_SECONDS` (default `1800`) to match your branch security
  policy; UI sessions always expire at the earlier of this cap or the ID token's `exp` claim.
- Do **not** import `deploy/keycloak/credsbanking-realm.json` or reuse dev-only passwords.
- Keep Streamlit on one worker or configure session affinity across authorization,
  callback and WebSocket connections. A proxy alone does not share the application's
  pending login records or the per-process browser-binding key.
- Use a shared database (or Postgres migration) instead of ephemeral local SQLite disks, and enable
  `CREDSBANKING_KEY` for encryption at rest.
- Never configure both `CREDSBANKING_AUTH_MODE=demo` and `CREDSBANKING_OIDC_*` variables together.

### Receiving branch and audit verification

Set `CREDSBANKING_OIDC_DEFAULT_BRANCH` on every owner-facing process to a branch
served by your officers (the local example uses `bhilwara`). Guided and chat
submissions and API requests without a branch require this setting in OIDC mode.
A missing or invalid destination stops submission before a reference is issued.
The API also accepts an explicit branch ID. Verify those destinations operationally
because there is no branch registry.

For legacy rows, back up the database, stop writers and have an authorized operator
confirm each destination independently. Open the migrated database in SQLite.
List unassigned references, then bind the approved branch and reference individually
to the parameters below. Use the same branch ID as the officer claim.

```sql
SELECT ref FROM applications WHERE branch_id IS NULL;
BEGIN IMMEDIATE;
UPDATE applications SET branch_id = :branch WHERE ref = :ref AND branch_id IS NULL;
SELECT changes();
```

Commit only if exactly one row changed and its mapping is correct. Otherwise roll back.
Record the mapping in the operator change log. Never assign all old files automatically.

Verify a filtered export with `credsbanking audit verify --file branch.jsonl --branch bhilwara`.
This checks per-file chains only. Use the full export for global anchors.

Sign out clears the local session first. With a configured post-logout redirect and
a discovered end-session endpoint, follow the provider sign-out link to end SSO too.
