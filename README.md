<div align="center">

[![Credsbanking](site/share.jpg)](https://sreerevanth.github.io/Credsbanking/)

# 🌉 Credsbanking

### Loan readiness for India's small businesses, in the owner's own language

An open-source assistant that reads a bank statement, checks six government schemes against their official rules and drafts a loan file the owner approves. **15 named assistants, one per language:** all fifteen work today, from Maya (English) and Asha (आशा, Hindi) to Zoya (زویا, Urdu) and Sameer (سمير, Sindhi). [Native-speaker review](#%EF%B8%8F-15-assistants-one-per-language) is the best way to help.

[![SWoC Season 7](https://img.shields.io/badge/SWoC-Season%207-1D76DB?style=flat-square&logo=snowflake&logoColor=white)](https://www.swoc.in/)
[![CI](https://github.com/sreerevanth/Credsbanking/actions/workflows/ci.yml/badge.svg)](https://github.com/sreerevanth/Credsbanking/actions/workflows/ci.yml)
[![Landing page](https://github.com/sreerevanth/Credsbanking/actions/workflows/pages.yml/badge.svg)](https://sreerevanth.github.io/Credsbanking/)
[![License: MIT](https://img.shields.io/badge/license-MIT-16233F?style=flat-square)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-16233F?style=flat-square&logo=python&logoColor=white)
![Version](https://img.shields.io/badge/version-0.2.0-16233F?style=flat-square)
<br>
[![Assistants](https://img.shields.io/badge/assistants-15%20languages-8F5410?style=flat-square)](#%EF%B8%8F-15-assistants-one-per-language)
![Live](https://img.shields.io/badge/live-15%20languages-23694A?style=flat-square)
[![Open issues](https://img.shields.io/github/issues/sreerevanth/Credsbanking?style=flat-square&color=E8A33D&label=open%20issues)](https://github.com/sreerevanth/Credsbanking/issues)
[![Good first issues](https://img.shields.io/github/issues/sreerevanth/Credsbanking/good%20first%20issue?style=flat-square&color=7057ff&label=good%20first%20issues)](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22good+first+issue%22)
![Tests](https://img.shields.io/badge/tests-69%20Python%20%2B%2063%20browser-23694A?style=flat-square)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-23694A?style=flat-square)](CONTRIBUTING.md)

**[🌐 Landing page](https://sreerevanth.github.io/Credsbanking/)** · **[🚀 Quick start](#-quick-start)** · **[❄️ Contribute](#%EF%B8%8F-contributing-swoc-season-7)** · **[🐞 Report a bug](https://github.com/sreerevanth/Credsbanking/issues/new/choose)** · **[🔬 Research](research/)**

</div>

---

<details>
<summary><b>📑 Table of contents</b></summary>

- [At a glance](#-at-a-glance)
- [The problem](#-the-problem)
- [What Credsbanking does](#-what-credsbanking-does)
- [Product tour](#-product-tour)
- [15 assistants, one per language](#%EF%B8%8F-15-assistants-one-per-language)
- [How it works](#%EF%B8%8F-how-it-works)
- [Quick start](#-quick-start)
- [REST API and CLI](#-rest-api-and-cli)
- [Responsible AI by design](#%EF%B8%8F-responsible-ai-by-design)
- [Schemes covered](#-schemes-covered)
- [Project structure](#%EF%B8%8F-project-structure)
- [Landing page](#-landing-page)
- [Roadmap](#%EF%B8%8F-roadmap)
- [Contributing (SWoC Season 7)](#%EF%B8%8F-contributing-swoc-season-7)
- [FAQ](#-faq)
- [Research](#-research) · [Citing](#-citing-credsbanking) · [Acknowledgements](#-acknowledgements) · [Disclaimer](#%EF%B8%8F-disclaimer)

</details>

## ✨ At a glance

- 🗣️ **Speaks the owner's language.** Each language has its own named assistant. All fifteen are live today: Maya (English), Asha (Hindi and Hinglish, *"dedh lakh"*), Gauri (Marathi), Arjo (Bengali), Hetal (Gujarati), Gurpreet (Punjabi), Lipi (Odia), Jonali (Assamese), Kathir (Tamil), Lasya (Telugu), Kiran (Kannada), Nila (Malayalam), Zoya (Urdu), Bibek (Nepali) and Sameer (Sindhi). Urdu and Sindhi read right to left.
- 🔗 **Every eligibility claim cites its source.** MUDRA, PM Vishwakarma, PMEGP, Stand-Up India, CGFMU and CGTMSE, each criterion linked to the official rule. If a fact is unknown, the answer is "needs info", never a guess.
- ⚖️ **A fair score you can read.** The readiness score has no input for gender, caste, religion or region, and a test proves it. Every factor says what it measured and how to improve.
- ✍️ **The owner approves, always.** Sending a file to the bank is a button for the owner, never a tool the AI can call.
- 🏦 **Both sides of the loan.** A chat for the owner, a workspace for the bank officer, live tracking in between.
- 🔌 **Not tied to one screen.** The same engine runs as a Streamlit app, a FastAPI REST API and a CLI, so a WhatsApp bot or a bank's own system can use it.
- 📴 **Works with no API key.** The offline agent handles the whole flow; Claude is optional and falls back to offline if it fails.

## 🧩 The problem

India's small businesses (tailors, fabricators, dairy units, SHG enterprises) often have **steady income visible in their UPI flows**, but not the ITRs or audited accounts banks ask for. And most owners would rather explain their business in Tamil, Bengali or Marathi than fill an English form.

| | |
|---|---|
| **70–80%** | of the schemes they qualify for are missed |
| **15–20** | documents and months of follow-up per loan |
| **10–15%** | of the loan taken by middlemen |
| **24–36%** | interest charged by moneylenders when formal credit fails |

*Source: hackathon problem statement 3.2.* SIDBI puts the MSME sector's addressable credit gap at **about ₹30 lakh crore**, widest for women-owned businesses. More in [research/01-problem-analysis.md](research/01-problem-analysis.md).

## 💡 What Credsbanking does

Credsbanking is a **borrower-side agent** with a **lender-side workspace**. One product, both sides of the loan:

| For the business owner | For the bank |
|---|---|
| 💬 **Chat with the assistant for your language**: Maya in English, Asha in Hindi or Hinglish (*"मैं दर्जी हूँ, तीन लाख चाहिए"*) and thirteen more | 🏦 **Officer workspace** with a queue of complete, owner-approved files |
| 📎 **Upload a PDF bank statement** or a **photo of a quotation**: read on the device, never stored | 📊 Cash-flow summary, readiness score with reasons, scheme fit with sources |
| 🔗 **Every scheme result cites its official rule** | ✅ Document checklist: see at a glance what's missing |
| ⚖️ **Explainable readiness score** with concrete fixes ("register on Udyam: +10") | 🔁 One-click status updates and notes, **which the owner sees instantly** |
| ✍️ **Ready-made application** sent only when the owner presses **Approve** | 📥 Machine-readable JSON loan file for core banking systems |
| 📦 **Track the application** with a live timeline | |

**The "aha" in the demo:** Sunita, a tailor, asks for ₹3 lakh. Asha finds she fits **MUDRA Kishore**, and that as a tailor she's also likely eligible for **PM Vishwakarma**, a collateral-free loan at **5%** most artisans have never heard of. It explains why **Stand-Up India** and **PMEGP** are *not* a fit, plans the cheapest mix and drafts the file. Because her statement is synthetic, the app blocks sending it to the bank.

## 🎬 Product tour

| Home | Chat with Maya |
|---|---|
| ![Credsbanking home screen with the hero banner, Chat with Maya and guided-check buttons, credit-gap statistics and four 'How it works' steps](docs/screenshots/home.png) | ![Ask Maya chat screen showing a sample conversation about demo business Sunita with cash-flow figures and the message input](docs/screenshots/chat.png) |
| **Every scheme with its source** | **Chat with Asha in Hindi** |
| ![Ask Maya chat screen showing a monthly money-in/money-out bar chart, a suggested loan plan and an eligible MUDRA Kishore scheme card](docs/screenshots/chat-schemes.png) | ![Ask Asha chat screen in Hindi showing Asha's greeting in Devanagari, the Sunita demo and her average money-in, savings and customer figures](docs/screenshots/chat-hindi.png) |
| **Bank officer queue** | **Bank officer file view** |
| ![Bank officer workspace showing the incoming owner-approved files table with reference, business, amount, readiness score, status and missing documents](docs/screenshots/bank-queue.png) | ![Open owner-approved loan file for Sunita Tailoring Works showing the readiness score, the requested PM Vishwakarma and MUDRA Kishore plan, and the summary tab](docs/screenshots/bank-file.png) |

> All demo data is **synthetic**: a 14-month statement for Sunita, a PDF version of it, a quotation photo, and six fictional businesses in the bank queue.

**Try it in 60 seconds:** open the app → **⚡ See the 60-second demo** → **Prepare my application** → tick the approval box → **Approve and send to bank** → confirm that the sample application is blocked. To try the bank side, open **🏦 Bank officer**, pick one of the seeded files, update its status, then look up its reference in **📦 Track application**.

## 🗣️ 15 assistants, one per language

A loan conversation is easier in the language you think in. So every language gets its own assistant with a name that is common in that language, written in its own script. All 15 live in one file, [`data/assistants.json`](data/assistants.json): change a name there and the app, the agent prompts, the tests and the [landing page](https://sreerevanth.github.io/Credsbanking/#languages) follow.

| | Language | Assistant | Status |
|---|---|---|---|
| 🟢 | English | **Maya** | Live: chat and full UI |
| 🟢 | Hindi · हिन्दी (and Hinglish) | **Asha** · आशा | Live: chat and full UI |
| 🟢 | Bengali · বাংলা | **Arjo** · আর্য | Live: chat and full UI ([#69](https://github.com/sreerevanth/Credsbanking/issues/69)); native review welcome |
| 🟢 | Marathi · मराठी | **Gauri** · गौरी | Live: chat and full UI ([#22](https://github.com/sreerevanth/Credsbanking/issues/22)); native review welcome |
| 🟢 | Gujarati · ગુજરાતી | **Hetal** · હેતલ | Live: chat and full UI ([#70](https://github.com/sreerevanth/Credsbanking/issues/70)); native review welcome |
| 🟢 | Punjabi · ਪੰਜਾਬੀ | **Gurpreet** · ਗੁਰਪ੍ਰੀਤ | Live: chat and full UI ([#71](https://github.com/sreerevanth/Credsbanking/issues/71)); native review welcome |
| 🟢 | Tamil · தமிழ் | **Kathir** · கதிர் | Live: chat and full UI ([#54](https://github.com/sreerevanth/Credsbanking/issues/54)); native review welcome |
| 🟢 | Telugu · తెలుగు | **Lasya** · లాస్య | Live: chat and full UI ([#55](https://github.com/sreerevanth/Credsbanking/issues/55)); native review welcome |
| 🟢 | Kannada · ಕನ್ನಡ | **Kiran** · ಕಿರಣ್ | Live: chat and full UI ([#72](https://github.com/sreerevanth/Credsbanking/issues/72)); native review welcome |
| 🟢 | Malayalam · മലയാളം | **Nila** · നില | Live: chat and full UI ([#73](https://github.com/sreerevanth/Credsbanking/issues/73)); native review welcome |
| 🟢 | Odia · ଓଡ଼ିଆ | **Lipi** · ଲିପି | Live: chat and full UI ([#74](https://github.com/sreerevanth/Credsbanking/issues/74)); native review welcome |
| 🟢 | Assamese · অসমীয়া | **Jonali** · জোনালী | Live: chat and full UI ([#75](https://github.com/sreerevanth/Credsbanking/issues/75)); native review welcome |
| 🟢 | Urdu · اردو | **Zoya** · زویا | Live: chat and full UI ([#76](https://github.com/sreerevanth/Credsbanking/issues/76)); native review welcome |
| 🟢 | Nepali · नेपाली | **Bibek** · बिबेक | Live: chat and full UI ([#77](https://github.com/sreerevanth/Credsbanking/issues/77)); native review welcome |
| 🟢 | Sindhi · سنڌي | **Sameer** · سمير | Live: chat and full UI ([#78](https://github.com/sreerevanth/Credsbanking/issues/78)); native review welcome |

### 🔊 Voices

Every assistant will get its own voice through [ElevenLabs](https://elevenlabs.io/), so an owner can speak a question and hear the answer. The plan, including how voice IDs plug into `elevenlabs_voice_id` in `assistants.json`, is in [#68](https://github.com/sreerevanth/Credsbanking/issues/68). On-device speech to text for Hindi voice notes is [#50](https://github.com/sreerevanth/Credsbanking/issues/50).

### 🧭 How a language goes live

All of the owner-facing text lives in **`credsbanking/locales/<lang>.json`**, one file per language with the same keys as [`credsbanking/locales/en.json`](credsbanking/locales/en.json). A language goes live in four steps:

1. **Locale file**: translate `credsbanking/locales/en.json` into `credsbanking/locales/<lang>.json`. Its `nlu` section lists the words the offline agent should understand in that language: trades, number words (one and a half, two and a half), lakh and thousand, yes/no, new vs running, and the words its own quick-reply buttons use. Missing keys fall back to English, so nothing breaks while you work.
2. **Scheme texts**: add `name_<lang>`, `summary_<lang>`, `benefit_<lang>`, `apply_via_<lang>` and each criterion's `text_<lang>` / `fix_<lang>` to [`data/schemes.json`](data/schemes.json). `credsbanking rules validate --strict` lists anything missing.
3. **Switch it on**: set `"app_text": true` in [`data/assistants.json`](data/assistants.json) and run `python site/build_assistants.py`.
4. **Tests**: [`tests/test_i18n.py`](tests/test_i18n.py) checks the keys and placeholders match English, then plays a whole conversation in your language by pressing only the agent's own buttons, from hello to the scheme results.

Native speakers are the most valuable reviewers here. If you speak one of these languages but don't want to write code, comment on its issue: checking names, trade words and translations counts.

## ⚙️ How it works

```mermaid
flowchart LR
    O[Owner<br/>chat in their language] --> A{Assistant for that language<br/>Maya · Asha · …<br/>offline or Claude}
    D[PDF / CSV statement<br/>quotation photo] --> R[Document readers<br/>pdfplumber · on-device OCR]
    R --> A
    A -->|tools| P[Cash-flow profile]
    A -->|tools| E[Scheme rule engine<br/>+ official sources]
    S[(schemes.json)] --> E
    L[(assistants.json)] --> A
    P --> SC[Readiness score<br/>no protected attributes]
    E --> PL[Cheapest-first plan]
    PL --> SC
    SC --> AP[Draft application<br/>+ checklist]
    AP -->|owner approves| Q[(Application store)]
    Q --> B[Bank officer workspace]
    B -->|status + note| Q
    Q --> T[Owner tracking]
```

**The agent never decides eligibility.** The assistant (offline or Claude) talks to the owner and calls tools, but eligibility comes only from the cited rule engine, the score only from the score function, and **submission is not a tool at all**: only the owner's *Approve* button can send a file.

### Two agent modes

| | Offline agent (default) | Claude agent (optional) |
|---|---|---|
| Needs | Nothing | An Anthropic API key (sidebar, env var or Streamlit secret) |
| Understands | English, Hindi, Hinglish: trades, amounts like *"dedh lakh"* / *"तीन लाख"*, yes/no, new vs running | Any phrasing |
| Tools | Same engine | Same engine, via tool use |
| If it fails | — | Falls back to the offline agent for that message, so the demo never breaks |

## 🚀 Quick start

**Prerequisites:** Python 3.10 or newer and git. Quotation-photo OCR runs on the device with RapidOCR; on a slim Linux image it needs the two system libraries in [`packages.txt`](packages.txt).

```bash
git clone https://github.com/sreerevanth/Credsbanking.git
cd Credsbanking
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                                     # adds the `credsbanking` command
streamlit run app.py
```

Open http://localhost:8501. Optional Claude mode: paste a key under **AI mode** in the sidebar, or `export ANTHROPIC_API_KEY=...`.

**Or with Docker:**

```bash
docker build -t credsbanking .
docker run --rm -p 8501:8501 credsbanking
```

**Run the checks** (engine, fairness, agent conversations in both languages, Claude tool loop with a fake client, REST API, CLI, scheme-data validation, assistant roster, UI smoke tests):

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
credsbanking rules validate
```

**Optional settings** (see [`.env.example`](.env.example)): `CREDSBANKING_OFFICER_PIN` locks the bank workspace behind a PIN, `CREDSBANKING_OFFICER_TOKEN` turns on the officer API, `CREDSBANKING_RULES` points at a different rules file, `CREDSBANKING_DB` sets where applications are stored, and `CREDSBANKING_KEY` encrypts loan files at rest (see below). Full list: [docs/configuration.md](docs/configuration.md).

**Deploy a free public link:** see [DEPLOY.md](DEPLOY.md) (Streamlit Community Cloud in about 5 minutes; Docker and Hugging Face Spaces also covered). Install, OCR or port error? See [Troubleshooting](DEPLOY.md#troubleshooting).

### Money and EMI precision

Credsbanking uses integer paise for internal loan and EMI calculations to avoid floating-point rounding errors.

- EMI calculations use Python's `Decimal` arithmetic.
- The final EMI is rounded once to the nearest whole paise using `ROUND_HALF_UP`.
- Loan plans and internal EMI values are maintained in paise.
- API responses and user-facing displays convert amounts back to rupees for compatibility and readability.

This keeps financial calculations consistent and avoids floating-point drift.

## 🔌 REST API and CLI

The same engine runs without the UI, so a **WhatsApp bot, an SHG federation's app or a bank's own system** can use it.

```bash
credsbanking api --reload          # interactive docs at http://localhost:8000/docs
```

| Endpoint | What it does |
|---|---|
| `GET /health` | Version, scheme count, when the rules were last checked |
| `GET /v1/statuses` | Application status keys and localized English or Hindi labels (defaults to English) |
| `GET /v1/schemes?lang=hi&state=Gujarat` | Every national scheme, and those of the state if there is a [pack](data/packs) for it, with their official sources |
| `GET /v1/trades` | Returns recognised trade keys, their sectors, and whether each trade is covered by PM Vishwakarma |
| `POST /v1/eligibility` | Cited scheme results and a cheapest-first plan for an applicant |
| `POST /v1/statements/parse` | Read a CSV/PDF statement (in memory, not stored) into transactions and a cash-flow profile |
| `POST /v1/analyze` | Profile + scheme results + plan + explainable readiness score |
| `POST /v1/applications` | Send a file to the bank queue. **Refused unless `owner_approved: true`**. `statement_is_sample` is required, and `true` is refused. The flag is your declaration: statements are not verified |
| `GET /v1/applications/{ref}` | Owner-side tracking: status, officer note, timeline |
| `GET/PATCH /v1/officer/applications…` | Officer queue and status updates. Off unless `CREDSBANKING_OFFICER_TOKEN` is set; send `Authorization: Bearer <token>` |

```bash
curl -s localhost:8000/v1/eligibility -H 'content-type: application/json' \
  -d '{"applicant": {"trade": "tailor", "loan_amount": 300000, "is_new_unit": false, "age": 34, "has_default": false}}'
```

The **CLI** gives the same answers in a terminal:

```bash
credsbanking schemes                                   # every scheme and its sources (add --state Gujarat for that state's own)
credsbanking check --trade tailor --amount 300000 --existing --age 34 --no-default \
                 --statement data/sample_statement_sunita.csv          # add --state Gujarat, --lang hi or --json
credsbanking rules validate                            # check data/schemes.json and every state pack (CI runs this too)
credsbanking rules validate --json                     # the same check as machine-readable JSON
credsbanking audit verify                              # check that no status change was edited afterwards
```

**Encryption at rest.** Set `CREDSBANKING_KEY` (make one with `credsbanking keys generate`) and each new application's loan file, draft and document list are encrypted with AES-256-GCM, under a data key of its own that is wrapped by your key. Names, trade, district, amount and status stay plain, so the officer queue can still list and sort. `credsbanking keys encrypt-existing` migrates older files, and `credsbanking keys status` shows what's covered. To rotate, put the old key in `CREDSBANKING_OLD_KEYS`, the new one in `CREDSBANKING_KEY`, and run `credsbanking keys rotate`. Only the small data keys are rewritten. A KMS can replace the environment key by implementing `wrap`/`unwrap` ([`crypto.py`](credsbanking/crypto.py)). The threat model is in [SECURITY.md](SECURITY.md#encryption-at-rest).

**Audit log.** Every status change is hash-chained to the one before it, both across the whole store and per file. An edited event, or one removed or reordered from inside the history, shows up in `credsbanking audit verify` and on the officer file. Removing the *newest* events, or rebuilding the whole chain, can only be caught against a head saved somewhere else: run `credsbanking audit head` regularly and check later with `--anchor <hash>`. `credsbanking audit export --out history.jsonl` writes the events plus the hashing recipe, so an auditor can check them without Credsbanking (`audit verify --file history.jsonl`). The algorithm is in [`audit.py`](credsbanking/audit.py).

## 🛡️ Responsible AI by design

| The brief's constraint | How Credsbanking meets it | Proof |
|---|---|---|
| **Every eligibility claim cites its source** | Each criterion in `data/schemes.json` carries an official URL; unknown facts give **"needs info"**, never a guess. The agent can only relay tool results. | [`schemes.py`](credsbanking/schemes.py), [`test_engine.py`](tests/test_engine.py) |
| **Fair, explainable risk assessment** | The score function **has no parameter** for gender, caste, religion or region. A test runs every combination and fails if the score moves. Each factor states what it measured and how to improve it. | [`score.py`](credsbanking/score.py), [`test_fairness.py`](tests/test_fairness.py) |
| **Financial data only with consent** | Statements and photos are processed in the session (OCR runs on the device). Nothing is stored until the owner approves. Gender/category are not shared with the bank. | [`documents.py`](credsbanking/documents.py), [`application.py`](credsbanking/application.py) |
| **Status history can be trusted** | Each event is SHA-256 chained to the previous one. Edits, and deletions or reordering inside the history, are detected; removing the newest events is caught against a saved anchor. Exports can be checked independently. | [`audit.py`](credsbanking/audit.py), [`test_audit.py`](tests/test_audit.py) |
| **The owner approves every application** | Submit exists only behind an approval checkbox and button, never as an agent tool. | [`ui/common.py`](ui/common.py), [`claude_agent.py`](credsbanking/agent/claude_agent.py) |
| **Same rules in every language** | Assistants differ only in name, voice and words. Eligibility, score and sources come from the same engine whatever the language. | [`assistants.py`](credsbanking/assistants.py), [`test_assistants.py`](tests/test_assistants.py) |

**Honest limits:** score weights are judgement-based and **not yet calibrated** on repayment data (the app says so; calibration is [#51](https://github.com/sreerevanth/Credsbanking/issues/51)). Scheme rules were checked in November 2026 and need upkeep; Schemes can carry a `valid_until` date: PMEGP's approval ended on 31 March 2026 and its continuation is pending, so it shows as *needs info* with that explanation and stays out of suggested plans until the rules are updated. The bank workspace is a demo without real sign-in ([#52](https://github.com/sreerevanth/Credsbanking/issues/52)). Found a security issue? Please follow [SECURITY.md](SECURITY.md) rather than opening a public issue.

## 📚 Schemes covered

| Scheme | What it offers | Sunita's result |
|---|---|---|
| **PM Vishwakarma** | Collateral-free loan up to ₹1 lakh at 5% (then ₹2 lakh) for 18 traditional trades | Likely eligible: training to confirm |
| **MUDRA** (Shishu / Kishore / Tarun / Tarun Plus) | Collateral-free loans up to ₹20 lakh | **Eligible:** Kishore |
| **CGFMU** | Guarantee behind MUDRA loans | Applies with MUDRA |
| **CGTMSE** | Guarantee for collateral-free MSE loans up to ₹10 crore | Eligible, via lender |
| **PMEGP** | 15–35% subsidy for **new** units | Not a fit: existing unit |
| **Stand-Up India** | ₹10 lakh–₹1 crore for SC/ST and women, **greenfield** | Not a fit: amount and existing unit |

Full rules with sources: [research/02-scheme-rules.md](research/02-scheme-rules.md). Want another scheme? PM SVANidhi is [#17](https://github.com/sreerevanth/Credsbanking/issues/17), state-government packs are [#59](https://github.com/sreerevanth/Credsbanking/issues/59), and the [scheme update template](https://github.com/sreerevanth/Credsbanking/issues/new/choose) reports a rule that changed.

## 🗂️ Project structure

```
Credsbanking/
├── app.py                     # Entry point: navigation, language, AI mode
├── ui/                        # Pages: home, chat, guided, track, officer + shared cards
├── credsbanking/
│   ├── agent/
│   │   ├── nlu.py             # Understanding in every language (amounts, trades, yes/no), words from the locales
│   │   ├── offline.py         # Offline agent: dialogue, follow-ups, tool calls
│   │   └── claude_agent.py    # Optional Claude tool-use agent with offline fallback
│   ├── assistants.py          # The named assistant for each language (reads data/assistants.json)
│   ├── i18n.py                # Loads locales/<lang>.json, English fallback
│   ├── documents.py           # PDF statements, quotation-photo OCR
│   ├── statement.py           # CSV statements (simple + bank export formats)
│   ├── profile.py             # Cash-flow profile
│   ├── schemes.py             # Cited rule engine + cheapest-first plan, in every language
│   ├── score.py               # Explainable readiness score, in every language
│   ├── application.py         # Draft application, checklist, JSON loan file
│   ├── case.py                # One pipeline shared by chat, guided flow and seeding
│   ├── store.py               # SQLite application store + status events
│   ├── api.py                 # REST API (FastAPI) for other channels
│   ├── cli.py                 # `credsbanking` command line
│   ├── rules_check.py         # Validator for data/schemes.json and the state packs
│   ├── demo_seed.py           # Six fictional businesses for the bank queue
│   ├── synthetic.py           # Synthetic statement generator
│   └── locales/               # en.json, hi.json, mr.json …: every string the owner sees, per language
├── data/
│   ├── schemes.json           # Scheme rules, every criterion with its official source
│   ├── packs/                 # State schemes, one file per state (gujarat.json), same format
│   ├── assistants.json        # 15 assistants: names, scripts, voices, issue numbers
│   └── …                      # Synthetic statement (CSV/PDF) + quotation photo
├── tests/                     # 69 tests
├── research/                  # Problem, scheme rules, users, landscape, design decisions
├── site/                      # Landing page (static) + Playwright tests, deployed to GitHub Pages
│   └── build_assistants.py    # Regenerates the language grid from data/assistants.json
├── .github/                   # CI, Pages deploy, label config, issue and PR templates
├── CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · CITATION.cff · LICENSE
├── DEPLOY.md · Dockerfile · packages.txt · pyproject.toml
└── docs/screenshots/
```

## 🌐 Landing page

[`site/`](site/) is a static landing page, deployed to GitHub Pages by [`.github/workflows/pages.yml`](.github/workflows/pages.yml) after its Playwright tests pass. The tests cover links, images, keyboard use, an axe accessibility scan, the 15-assistant grid, and screenshot comparisons at desktop, tablet and phone widths. Fonts are self-hosted, including Noto for every Indian script on the page.

```bash
cd site
npm ci && npx playwright install chromium
npm test                       # serves the folder on :4173 and runs every check
npm run test:update            # refresh screenshots after an intended visual change
python build_assistants.py     # after editing data/assistants.json (pytest fails if you forget)
```

## 🛣️ Roadmap

**Done**

- [x] Cited scheme engine, explainable score, fairness test
- [x] Chat agent (offline + Claude) in English and Hindi, with named assistants
- [x] PDF statements and quotation-photo OCR
- [x] Owner approval, bank officer workspace, live tracking
- [x] REST API, CLI, scheme-data validator, CI, Docker
- [x] PIN lock for the bank workspace, token auth for the officer API
- [x] Landing page with browser tests, deployed by GitHub Actions

**Next: reach more owners**

- [ ] 13 more languages, end to end: [#22](https://github.com/sreerevanth/Credsbanking/issues/22), [#54](https://github.com/sreerevanth/Credsbanking/issues/54), [#55](https://github.com/sreerevanth/Credsbanking/issues/55), [#69–#78](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Atranslation+label%3Alevel3)
- [ ] A voice for every assistant with ElevenLabs: [#68](https://github.com/sreerevanth/Credsbanking/issues/68); Hindi voice notes: [#50](https://github.com/sreerevanth/Credsbanking/issues/50)
- [ ] WhatsApp channel on the REST API: [#20](https://github.com/sreerevanth/Credsbanking/issues/20)
- [ ] Low-bandwidth owner client: [#56](https://github.com/sreerevanth/Credsbanking/issues/56); Hindi landing page: [#39](https://github.com/sreerevanth/Credsbanking/issues/39)

**Then: ready for a bank**

- [ ] Bank statement exports from SBI, HDFC and ICICI: [#13](https://github.com/sreerevanth/Credsbanking/issues/13)
- [ ] Account Aggregator consent instead of uploads: [#23](https://github.com/sreerevanth/Credsbanking/issues/23)
- [ ] Postgres, encryption at rest, audit log: [#21](https://github.com/sreerevanth/Credsbanking/issues/21), [#57](https://github.com/sreerevanth/Credsbanking/issues/57), [#58](https://github.com/sreerevanth/Credsbanking/issues/58)
- [ ] Bank sign-in with roles, several lenders: [#52](https://github.com/sreerevanth/Credsbanking/issues/52), [#53](https://github.com/sreerevanth/Credsbanking/issues/53)
- [ ] SHG federation mode: [#64](https://github.com/sreerevanth/Credsbanking/issues/64)

**Later: prove it in the field**

- [ ] Score calibration on repayment outcomes, still with no protected attributes: [#51](https://github.com/sreerevanth/Credsbanking/issues/51)
- [ ] Evaluation suite for the Claude agent: [#63](https://github.com/sreerevanth/Credsbanking/issues/63)
- [ ] Field pilot with one SHG federation and one bank branch ([field research guide](research/06-field-research-guide.md))

## ❄️ Contributing (SWoC Season 7)

Credsbanking is a **Social Winter of Code Season 7** project. Issues are graded like the SWoC trail:

| Label | Tier | Points | Good for |
|---|---|---|---|
| [`level1`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel1) | 🏕️ Base Camp | +20 | Docs, tests, small fixes, one-file features |
| [`level2`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel2) | 🧗 The Ascent | +30 | Features across a few files |
| [`level3`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel3) | 🏔️ Summit Push | +40 | New languages, integrations, architecture |

**How to start**

1. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
2. Pick an open [`swoc-7`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Aswoc-7) issue without the `assigned` label and comment with your plan. One issue at a time until your first PR is merged.
3. Open a PR that links the issue (`Fixes #NN`) and passes CI. Merged PRs earn points on the [SWoC leaderboard](https://www.swoc.in/).

**Find work by area**

| Area | Label | Examples |
|---|---|---|
| 🗣️ Languages | [`translation`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Atranslation) | A new assistant end to end, Hinglish amounts like "sawa" and "paune" ([#29](https://github.com/sreerevanth/Credsbanking/issues/29)) |
| 🤖 Agent | [`area: agent`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+agent%22) | Missing PM Vishwakarma trades ([#4](https://github.com/sreerevanth/Credsbanking/issues/4)), voices ([#68](https://github.com/sreerevanth/Credsbanking/issues/68)) |
| ⚙️ Engine | [`area: engine`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+engine%22) | Reference clashes ([#28](https://github.com/sreerevanth/Credsbanking/issues/28)), ranked score fixes ([#66](https://github.com/sreerevanth/Credsbanking/issues/66)) |
| 📜 Scheme data | [`area: scheme-data`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+scheme-data%22) | PM SVANidhi ([#17](https://github.com/sreerevanth/Credsbanking/issues/17)), boundary tests ([#45](https://github.com/sreerevanth/Credsbanking/issues/45)) |
| 📄 Documents | [`area: documents`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+documents%22) | Bank CSV formats ([#13](https://github.com/sreerevanth/Credsbanking/issues/13)), GSTIN check ([#49](https://github.com/sreerevanth/Credsbanking/issues/49)) |
| 🔌 API & CLI | [`area: api`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+api%22) | `GET /v1/trades` ([#33](https://github.com/sreerevanth/Credsbanking/issues/33)), `--kind` filter ([#8](https://github.com/sreerevanth/Credsbanking/issues/8)) |
| 🖥️ UI | [`area: ui`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+ui%22) | PDF download ([#14](https://github.com/sreerevanth/Credsbanking/issues/14)), EMI slider ([#15](https://github.com/sreerevanth/Credsbanking/issues/15)) |
| 🛠️ DevOps | [`area: devops`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3A%22area%3A+devops%22) | Dependabot ([#35](https://github.com/sreerevanth/Credsbanking/issues/35)), pre-commit ([#36](https://github.com/sreerevanth/Credsbanking/issues/36)), 404 page ([#38](https://github.com/sreerevanth/Credsbanking/issues/38)) |
| 🔒 Security | [`security`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Asecurity) | Rate limits ([#19](https://github.com/sreerevanth/Credsbanking/issues/19)), audit log ([#58](https://github.com/sreerevanth/Credsbanking/issues/58)) |

Not a coder? Native-language review, checking scheme rules against official pages, and testing the app with real owners are all welcome: open an issue with the matching [template](https://github.com/sreerevanth/Credsbanking/issues/new/choose).

### 💛 Contributors

<a href="https://github.com/sreerevanth/Credsbanking/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=sreerevanth/Credsbanking" alt="Contributors to Credsbanking" />
</a>

## ❓ FAQ

<details>
<summary><b>Is Credsbanking a lender?</b></summary>

No. It prepares the owner and the file. The bank decides. Nothing is sent without the owner pressing Approve.
</details>

<details>
<summary><b>Which languages work today?</b></summary>

English, Hindi or Hinglish, Marathi, Bengali, Gujarati, Punjabi, Odia, Assamese, Tamil, Telugu, Kannada, Malayalam, Urdu, Nepali and Sindhi, for both chat and the full interface. See [15 assistants, one per language](#%EF%B8%8F-15-assistants-one-per-language).
</details>

<details>
<summary><b>Do I need an API key?</b></summary>

No. The offline agent runs the whole flow. A Claude key is optional and only changes how freely the assistant understands phrasing; eligibility and the score come from the same engine either way.
</details>

<details>
<summary><b>Where is my bank statement stored?</b></summary>

It isn't. Statements and photos are read in the session. Only the application the owner approves is stored, and gender or social category is never shared with the bank.
</details>

<details>
<summary><b>How do I add or rename an assistant?</b></summary>

Edit [`data/assistants.json`](data/assistants.json), run `python site/build_assistants.py` to refresh the landing page, then `pytest -q`. The tests check that every name is unique and that the page lists all of them.
</details>

<details>
<summary><b>The scheme rules look out of date. What do I do?</b></summary>

Open a [scheme update issue](https://github.com/sreerevanth/Credsbanking/issues/new/choose) with a link to the official page. Every rule carries its source, so changes are easy to review.
</details>

## 🔬 Research

[`research/`](research/) has the groundwork: [problem analysis](research/01-problem-analysis.md), [scheme rules with sources](research/02-scheme-rules.md), [users and journey](research/03-users-and-journey.md), [landscape (JanSamarth, AA, ULI, OCEN)](research/04-landscape.md), [design decisions](research/05-design-decisions.md), a [field research guide](research/06-field-research-guide.md), and [all sources](research/sources.md).

## 📎 Citing Credsbanking

If you use Credsbanking in research or a report, GitHub's **Cite this repository** button (from [`CITATION.cff`](CITATION.cff)) gives APA and BibTeX.

## 🙏 Acknowledgements

- [Social Winter of Code](https://www.swoc.in/) for bringing contributors to the project.
- The ministries and agencies whose public scheme guidelines the rules are built from: Ministry of MSME, MUDRA, SIDBI, CGTMSE, KVIC and the PM Vishwakarma portal (full list in [research/sources.md](research/sources.md)).
- [Noto](https://fonts.google.com/noto) fonts (SIL Open Font License), so every Indian script renders on the landing page.
- [Streamlit](https://streamlit.io/), [FastAPI](https://fastapi.tiangolo.com/), [pdfplumber](https://github.com/jsvine/pdfplumber), [RapidOCR](https://github.com/RapidAI/RapidOCR), [Playwright](https://playwright.dev/) and [axe-core](https://github.com/dequelabs/axe-core).

## ⚠️ Disclaimer

Credsbanking is an open-source project, not financial advice and not a lender. Scheme rules are simplified from official sources as of November 2026 and can change; always confirm on the official scheme page or with your bank. All names, businesses, statements and documents in the demo are fictional.

---

<div align="center">

Built by **[Sreerevanth](https://github.com/sreerevanth)** and [contributors](https://github.com/sreerevanth/Credsbanking/graphs/contributors) · [MIT License](LICENSE)

If Credsbanking is useful to you, a ⭐ helps more owners and contributors find it.

</div>
