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

## Locking the bank workspace

Set `CREDSBANKING_OFFICER_PIN` (an environment variable, or a Streamlit Cloud secret exposed as one)
to require a PIN before the bank-officer page opens. This is demo-grade protection; use real
authentication before handling real applications. See [SECURITY.md](SECURITY.md).
