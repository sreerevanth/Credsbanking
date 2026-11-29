<div align="center">

# 🌉 CreditSetu

### The bridge between India's small businesses and the formal credit meant for them

*Setu* (सेतु) means **bridge**.

[![SWoC Season 7](https://img.shields.io/badge/SWoC-Season%207-1D76DB?style=flat-square&logo=snowflake&logoColor=white)](https://www.swoc.in/)
[![CI](https://github.com/sreerevanth/Credsbanking/actions/workflows/ci.yml/badge.svg)](https://github.com/sreerevanth/Credsbanking/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-16233F?style=flat-square)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10%2B-16233F?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/app-Streamlit-E8A33D?style=flat-square&logo=streamlit&logoColor=white)
![Languages](https://img.shields.io/badge/English%20%7C%20हिन्दी-full%20UI-8F5410?style=flat-square)
![Tests](https://img.shields.io/badge/tests-63%20passing-23694A?style=flat-square)
![Agent](https://img.shields.io/badge/agent-offline%20%2B%20Claude-22335C?style=flat-square)

Open-source and part of **[Social Winter of Code Season 7](https://www.swoc.in/)** ❄️ · [Start contributing →](CONTRIBUTING.md)

[What it does](#-what-creditsetu-does) · [Product tour](#-product-tour) · [How it works](#%EF%B8%8F-how-it-works) · [Run it](#-run-it) · [API & CLI](#-rest-api-and-cli) · [Deploy](DEPLOY.md) · [Responsible AI](#%EF%B8%8F-responsible-ai-by-design) · [Contribute](#%EF%B8%8F-contributing-swoc-season-7) · [Research](research/)

</div>

---

## 🧩 The problem

India's small businesses (tailors, fabricators, dairy units, SHG enterprises) often have **steady income visible in their UPI flows**, but not the ITRs or audited accounts banks ask for.

| | |
|---|---|
| **70–80%** | of the schemes they qualify for are missed |
| **15–20** | documents and months of follow-up per loan |
| **10–15%** | of the loan taken by middlemen |
| **24–36%** | interest charged by moneylenders when formal credit fails |

*Source: hackathon problem statement 3.2.* SIDBI puts the MSME sector's addressable credit gap at **about ₹30 lakh crore**, widest for women-owned businesses. More in [research/01-problem-analysis.md](research/01-problem-analysis.md).

## 💡 What CreditSetu does

CreditSetu is a **borrower-side agent** with a **lender-side workspace**. One product, both sides of the loan:

| For the business owner | For the bank |
|---|---|
| 💬 **Chat with Setu** in English, Hindi or Hinglish: *"मैं दर्जी हूँ, तीन लाख चाहिए"* | 🏦 **Officer workspace** with a queue of complete, owner-approved files |
| 📎 **Upload a PDF bank statement** or a **photo of a quotation**: read on the device, never stored | 📊 Cash-flow summary, readiness score with reasons, scheme fit with sources |
| 🔗 **Every scheme result cites its official rule**: MUDRA, PM Vishwakarma, PMEGP, Stand-Up India, CGFMU, CGTMSE | ✅ Document checklist: see at a glance what's missing |
| ⚖️ **Explainable readiness score** with concrete fixes ("register on Udyam: +10") | 🔁 One-click status updates and notes, **which the owner sees instantly** |
| ✍️ **Ready-made application** sent only when the owner presses **Approve** | 📥 Machine-readable JSON loan file for core banking systems |
| 📦 **Track the application** with a live timeline | |

**The "aha" in the demo:** Sunita, a tailor, asks for ₹3 lakh. Setu finds she fits **MUDRA Kishore**, and that as a tailor she's also likely eligible for **PM Vishwakarma**, a collateral-free loan at **5%** most artisans have never heard of. It explains why **Stand-Up India** and **PMEGP** are *not* a fit, plans the cheapest mix, drafts the file, and sends it to the bank once she approves.

## 🎬 Product tour

| Home | Chat with Setu |
|---|---|
| ![CreditSetu home screen with the hero banner, Chat with Setu and guided-check buttons, credit-gap statistics and four 'How it works' steps](docs/screenshots/home.png) | ![Ask Setu chat screen showing a sample conversation about demo business Sunita with cash-flow figures and the message input](docs/screenshots/chat.png) |
| **Every scheme with its source** | **Full Hindi experience** |
| ![Ask Setu chat screen showing a monthly money-in/money-out bar chart, a suggested loan plan and an eligible MUDRA Kishore scheme card](docs/screenshots/chat-schemes.png) | ![Ask Setu chat screen in Hindi showing Setu's guidance in Devanagari, sample borrower details and yes/no/unsure reply buttons](docs/screenshots/chat-hindi.png) |
| **Bank officer queue** | **Bank officer file view** |
| ![Bank officer workspace showing the incoming owner-approved files table with reference, business, amount, readiness score, status and missing documents](docs/screenshots/bank-queue.png) | ![Open owner-approved loan file for Sunita Tailoring Works showing readiness score 73, the requested PM Vishwakarma and MUDRA Kishore plan, and the summary tab](docs/screenshots/bank-file.png) |

> All demo data is **synthetic**: a 14-month statement for Sunita, a PDF version of it, a quotation photo, and six fictional businesses in the bank queue.

**Try it in 60 seconds:** open the app → **⚡ See the 60-second demo** → **Prepare my application** → tick the approval box → **Approve and send to bank** → open **🏦 Bank officer** to see it arrive → update its status → check **📦 Track application**.

## ⚙️ How it works

```mermaid
flowchart LR
    O[Owner<br/>chat · Hindi/English] --> A{Setu agent<br/>offline or Claude}
    D[PDF / CSV statement<br/>quotation photo] --> R[Document readers<br/>pdfplumber · on-device OCR]
    R --> A
    A -->|tools| P[Cash-flow profile]
    A -->|tools| E[Scheme rule engine<br/>+ official sources]
    S[(schemes.json)] --> E
    P --> SC[Readiness score<br/>no protected attributes]
    E --> PL[Cheapest-first plan]
    PL --> SC
    SC --> AP[Draft application<br/>+ checklist]
    AP -->|owner approves| Q[(Application store)]
    Q --> B[Bank officer workspace]
    B -->|status + note| Q
    Q --> T[Owner tracking]
```

**The agent never decides eligibility.** Setu (offline or Claude) talks to the owner and calls tools, but eligibility comes only from the cited rule engine, the score only from the score function, and **submission is not a tool at all**: only the owner's *Approve* button can send a file.

### Two agent modes

| | Offline agent (default) | Claude agent (optional) |
|---|---|---|
| Needs | Nothing | An Anthropic API key (sidebar, env var or Streamlit secret) |
| Understands | English, Hindi, Hinglish: trades, amounts like *"dedh lakh"* / *"तीन लाख"*, yes/no, new vs running | Any phrasing |
| Tools | Same engine | Same engine, via tool use |
| If it fails | — | Falls back to the offline agent for that message, so the demo never breaks |

## 🚀 Run it

```bash
git clone https://github.com/sreerevanth/Credsbanking.git
cd Credsbanking
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                                     # adds the `creditsetu` command
streamlit run app.py
```

Open http://localhost:8501. Optional Claude mode: paste a key under **AI mode** in the sidebar, or `export ANTHROPIC_API_KEY=...`.

**Run the tests** (engine, fairness, agent conversations in both languages, Claude tool loop with a fake client, REST API, CLI, scheme-data validation, UI smoke tests):

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

**Optional settings** (see [`.env.example`](.env.example)): `CREDITSETU_OFFICER_PIN` locks the bank workspace behind a PIN, `CREDITSETU_OFFICER_TOKEN` turns on the officer API, `CREDITSETU_RULES` points at a different rules file, and `CREDITSETU_DB` sets where applications are stored.

## 🔌 REST API and CLI

The same engine runs without the UI, so a **WhatsApp bot, an SHG federation's app or a bank's own system** can use it.

```bash
creditsetu api --reload          # interactive docs at http://localhost:8000/docs
```

| Endpoint | What it does |
|---|---|
| `GET /health` | Version, scheme count, when the rules were last checked |
| `GET /v1/schemes?lang=hi` | Every scheme with its official sources |
| `POST /v1/eligibility` | Cited scheme results and a cheapest-first plan for an applicant |
| `POST /v1/statements/parse` | Read a CSV/PDF statement (in memory, not stored) into transactions and a cash-flow profile |
| `POST /v1/analyze` | Profile + scheme results + plan + explainable readiness score |
| `POST /v1/applications` | Send a file to the bank queue. **Refused unless `owner_approved: true`** |
| `GET /v1/applications/{ref}` | Owner-side tracking: status, officer note, timeline |
| `GET/PATCH /v1/officer/applications…` | Officer queue and status updates. Off unless `CREDITSETU_OFFICER_TOKEN` is set; send `Authorization: Bearer <token>` |

```bash
curl -s localhost:8000/v1/eligibility -H 'content-type: application/json' \
  -d '{"applicant": {"trade": "tailor", "loan_amount": 300000, "is_new_unit": false, "age": 34, "has_default": false}}'
```

The **CLI** gives the same answers in a terminal:

```bash
creditsetu schemes                                   # every scheme and its sources
creditsetu check --trade tailor --amount 300000 --existing --age 34 --no-default \
                 --statement data/sample_statement_sunita.csv          # add --lang hi or --json
creditsetu rules validate                            # check data/schemes.json (CI runs this too)
```

**Deploy a free public link:** see [DEPLOY.md](DEPLOY.md) (Streamlit Community Cloud in about 5 minutes; Docker and Hugging Face Spaces also covered).

## 🛡️ Responsible AI by design

| The brief's constraint | How CreditSetu meets it | Proof |
|---|---|---|
| **Every eligibility claim cites its source** | Each criterion in `data/schemes.json` carries an official URL; unknown facts give **"needs info"**, never a guess. The agent can only relay tool results. | [`schemes.py`](creditsetu/schemes.py), [`test_engine.py`](tests/test_engine.py) |
| **Fair, explainable risk assessment** | The score function **has no parameter** for gender, caste, religion or region. A test runs every combination and fails if the score moves. Each factor states what it measured and how to improve it. | [`score.py`](creditsetu/score.py), [`test_fairness.py`](tests/test_fairness.py) |
| **Financial data only with consent** | Statements and photos are processed in the session (OCR runs on the device). Nothing is stored until the owner approves. Gender/category are not shared with the bank. | [`documents.py`](creditsetu/documents.py), [`application.py`](creditsetu/application.py) |
| **The owner approves every application** | Submit exists only behind an approval checkbox and button, never as an agent tool. | [`ui/common.py`](ui/common.py), [`claude_agent.py`](creditsetu/agent/claude_agent.py) |

**Honest limits:** score weights are judgement-based and **not yet calibrated** on repayment data (the app says so). Scheme rules were checked in November 2026 and need upkeep; PMEGP's continuation after March 2026 is flagged *verify*. The bank workspace is a demo with no login.

## 🗂️ Project structure

```
CreditSetu/
├── app.py                     # Entry point: navigation, language, AI mode
├── ui/                        # Pages: home, chat, guided, track, officer + shared cards
├── creditsetu/
│   ├── agent/
│   │   ├── nlu.py             # English / Hindi / Hinglish understanding (amounts, trades, yes/no)
│   │   ├── offline.py         # Setu offline agent: dialogue, follow-ups, tool calls
│   │   └── claude_agent.py    # Optional Claude tool-use agent with offline fallback
│   ├── documents.py           # PDF statements, quotation-photo OCR
│   ├── statement.py           # CSV statements (simple + bank export formats)
│   ├── profile.py             # Cash-flow profile
│   ├── schemes.py             # Cited rule engine + cheapest-first plan (English & Hindi)
│   ├── score.py               # Explainable readiness score (English & Hindi)
│   ├── application.py         # Draft application, checklist, JSON loan file
│   ├── case.py                # One pipeline shared by chat, guided flow and seeding
│   ├── store.py               # SQLite application store + status events
│   ├── api.py                 # REST API (FastAPI) for other channels
│   ├── cli.py                 # `creditsetu` command line
│   ├── rules_check.py         # Validator for data/schemes.json
│   ├── demo_seed.py           # Six fictional businesses for the bank queue
│   └── synthetic.py           # Synthetic statement generator
├── data/                      # schemes.json + synthetic statement (CSV/PDF) + quotation photo
├── tests/                     # 63 tests
├── research/                  # Problem, scheme rules, users, landscape, design decisions
├── .github/                   # CI, label config, issue and PR templates
├── CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · LICENSE
├── DEPLOY.md · Dockerfile · packages.txt · pyproject.toml
└── docs/screenshots/
```

## 📚 Schemes covered

| Scheme | What it offers | Sunita's result |
|---|---|---|
| **PM Vishwakarma** | Collateral-free loan up to ₹1 lakh at 5% (then ₹2 lakh) for 18 traditional trades | Likely eligible: training to confirm |
| **MUDRA** (Shishu / Kishore / Tarun / Tarun Plus) | Collateral-free loans up to ₹20 lakh | **Eligible:** Kishore |
| **CGFMU** | Guarantee behind MUDRA loans | Applies with MUDRA |
| **CGTMSE** | Guarantee for collateral-free MSE loans up to ₹10 crore | Eligible, via lender |
| **PMEGP** | 15–35% subsidy for **new** units | Not a fit: existing unit |
| **Stand-Up India** | ₹10 lakh–₹1 crore for SC/ST and women, **greenfield** | Not a fit: amount and existing unit |

Full rules with sources: [research/02-scheme-rules.md](research/02-scheme-rules.md).

## 🛣️ Roadmap

- [x] Cited scheme engine, explainable score, fairness test
- [x] Chat agent (offline + Claude) in English and Hindi
- [x] PDF statements and quotation-photo OCR
- [x] Owner approval, bank officer workspace, live tracking
- [x] Deployable (Streamlit Cloud / Docker)
- [x] REST API and CLI, scheme-data validator, CI
- [x] PIN lock for the bank workspace, token auth for the officer API
- [ ] WhatsApp channel with voice notes
- [ ] More languages (Marathi, Tamil, Telugu, Bengali)
- [ ] Account Aggregator consent flow instead of uploads; hand-off to JanSamarth / Udyamimitra
- [ ] **Field pilot** with one SHG federation and one bank branch; calibrate the score on repayment outcomes
- [ ] Bank SSO and Postgres for production

## ❄️ Contributing (SWoC Season 7)

CreditSetu is a **Social Winter of Code Season 7** project. Issues are graded like the SWoC trail:

| Label | Tier | Points |
|---|---|---|
| [`level1`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel1) | 🏕️ Base Camp: docs, tests, translations, small fixes | +20 |
| [`level2`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel2) | 🧗 The Ascent: features across a few files | +30 |
| [`level3`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel3) | 🏔️ Summit Push: integrations and architecture | +40 |

1. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
2. Pick an open [`swoc-7`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Aswoc-7) issue and comment with your plan to get assigned.
3. Open a PR that links the issue. Merged PRs earn points on the [SWoC leaderboard](https://www.swoc.in/).

Good places to help: **new Indian languages**, **more bank statement formats**, **more schemes with sources**, the **WhatsApp channel**, and **production storage**.

## 🔬 Research

[`research/`](research/) has the groundwork: [problem analysis](research/01-problem-analysis.md), [scheme rules with sources](research/02-scheme-rules.md), [users and journey](research/03-users-and-journey.md), [landscape (JanSamarth, AA, ULI, OCEN)](research/04-landscape.md), [design decisions](research/05-design-decisions.md), a [field research guide](research/06-field-research-guide.md), and [all sources](research/sources.md).

## ⚠️ Disclaimer

CreditSetu is an open-source project, not financial advice and not a lender. Scheme rules are simplified from official sources as of November 2026 and can change; always confirm on the official scheme page or with your bank. All names, businesses, statements and documents in the demo are fictional.

---

<div align="center">

Built by **[Sreerevanth](https://github.com/sreerevanth)** and contributors · [MIT License](LICENSE)

</div>
