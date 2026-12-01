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
- Bypassing the officer PIN (`CREDSBANKING_OFFICER_PIN`) or the officer API token.
- Injection, path traversal, or unsafe parsing of uploaded statements and images.
- Secrets (API keys) leaking into logs, the UI or the loan file.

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

## For contributors

- Never commit real bank statements, Aadhaar or PAN numbers, phone numbers or API keys.
  Use the synthetic data in `data/`.
- Keep secrets in environment variables or `.streamlit/secrets.toml` (git-ignored).
- The bank workspace and officer API are **demo grade**: a PIN or bearer token, no user
  accounts. Don't deploy them with real data without proper authentication.
