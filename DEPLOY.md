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
