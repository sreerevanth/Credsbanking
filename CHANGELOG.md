# Changelog

All notable changes to Credsbanking are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Static landing page (`site/`) with self-hosted Noto fonts, Playwright checks (links, keyboard, axe accessibility, and visual snapshots at desktop, tablet, and phone widths), and a GitHub Pages deployment workflow ([#26](https://github.com/sreerevanth/Credsbanking/pull/26), [#79](https://github.com/sreerevanth/Credsbanking/pull/79)).
- Named assistants per language in `data/assistants.json`, loaded by `credsbanking/assistants.py`, with a generated landing-page language grid (`site/build_assistants.py`) and `CITATION.cff` ([#26](https://github.com/sreerevanth/Credsbanking/pull/26), [#79](https://github.com/sreerevanth/Credsbanking/pull/79)).
- Locale system (`credsbanking/i18n.py` and `credsbanking/locales/`) bundled as package data with English fallback, Unicode NFC comparison, word-start keyword matching, and button-only conversation tests ([#80](https://github.com/sreerevanth/Credsbanking/pull/80)).
- End-to-end support for all 15 assistants: Marathi (Gauri, [#80](https://github.com/sreerevanth/Credsbanking/pull/80)); Bengali (Arjo), Gujarati (Hetal), Punjabi (Gurpreet), Odia (Lipi), and Assamese (Jonali) ([#81](https://github.com/sreerevanth/Credsbanking/pull/81)); Tamil (Kathir), Telugu (Lasya), Kannada (Kiran), and Malayalam (Nila) ([#82](https://github.com/sreerevanth/Credsbanking/pull/82)); Urdu (Zoya, right to left), Nepali (Bibek), and Sindhi (Sameer, right to left) ([#93](https://github.com/sreerevanth/Credsbanking/pull/93)).
- Tamper-evident SHA-256 hash-chained audit log for application status changes, with `credsbanking audit verify`, `head`, and `export` commands, plus `history_verified` in the officer API ([#94](https://github.com/sreerevanth/Credsbanking/pull/94)).
- Scheme end-date flagging with `valid_until` and `verify_after` fields across all 15 languages; expired schemes report `needs_info` and stay out of `suggest_plan`, with validator checks. PMEGP is set to `valid_until: 2026-03-31` and CGFMU is extended to `2031-03-31` ([#95](https://github.com/sreerevanth/Credsbanking/pull/95)).
- At-rest AES-256-GCM envelope encryption for stored loan files (`CREDSBANKING_KEY`), with `credsbanking keys generate`, `status`, `encrypt-existing`, and `rotate` commands, a KMS adapter hook (`crypto.set_provider()`), SQLite `secure_delete`, and threat model documentation in `SECURITY.md` ([#96](https://github.com/sreerevanth/Credsbanking/pull/96)).
- Officer-only review flags for unusual statement patterns (same-day matching inflows and outflows, single-payer concentration, and latest-month jumps), stored encrypted and isolated from eligibility, score, and owner views, documented in `research/07-review-flags.md` ([#97](https://github.com/sreerevanth/Credsbanking/pull/97)).
- Unit tests for `emi()` edge cases, bank-calculator benchmarks, and `_inr()` formatting ([#25](https://github.com/sreerevanth/Credsbanking/pull/25)), plus docstring documentation for `emi()` arguments, units, and edge cases ([#98](https://github.com/sreerevanth/Credsbanking/pull/98)).

### Changed

- Rebranded from CreditSetu to Credsbanking: renamed the Python package and CLI (`creditsetu` to `credsbanking`), environment variables (`CREDITSETU_*` to `CREDSBANKING_*`), application references (`CS-` to `CB-`), and UI, docs, research notes, and screenshots; replaced the single assistant "Setu" with one named assistant per language ([#26](https://github.com/sreerevanth/Credsbanking/pull/26)).
- Updated the landing page and README to show all 15 languages rather than only Hindi, adding Noto fonts for nine more scripts, a multilingual hero, and updated FAQ entries ([#79](https://github.com/sreerevanth/Credsbanking/pull/79)).
- Updated README screenshot alt text for the Credsbanking rebrand and added titles with unique IDs to SVG logos ([#24](https://github.com/sreerevanth/Credsbanking/pull/24)).
- Declared `cryptography` directly as a package dependency ([#96](https://github.com/sreerevanth/Credsbanking/pull/96)).

### Fixed

- Escaped locale trade and keyword patterns once and matched at word starts (whole-word matching for female terms, new-business words checked before running ones, and Assamese `ৱেল্ডিঙ` stem) ([#80](https://github.com/sreerevanth/Credsbanking/pull/80), [#93](https://github.com/sreerevanth/Credsbanking/pull/93)).
- Detected emptied application histories and accepted the 64-zero empty-history anchor during audit verification, tightening truncation guarantees in the UI and README ([#94](https://github.com/sreerevanth/Credsbanking/pull/94)).
- Tightened review-flag thresholds to avoid false positives on synthetic demo businesses ([#97](https://github.com/sreerevanth/Credsbanking/pull/97)).
- Stabilised landing-page Playwright visual snapshot tests with deterministic font rendering, masked dynamic regions, hidden fixed bars, and phone footer framing ([#26](https://github.com/sreerevanth/Credsbanking/pull/26), [#81](https://github.com/sreerevanth/Credsbanking/pull/81), [#82](https://github.com/sreerevanth/Credsbanking/pull/82)).

### Removed

- Removed `store.backdate`; demo seeding now passes `created_at` directly when inserting events ([#94](https://github.com/sreerevanth/Credsbanking/pull/94)).

## [0.2.0] - 2026-11-30

### Added

- FastAPI REST API covering schemes, eligibility, statement parsing, analysis, owner-approved submission, tracking, and token-guarded officer endpoints ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).
- `creditsetu` CLI with `schemes`, `check` (text or JSON, English or Hindi), `rules validate`, and `api` commands ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).
- Scheme-rules validator (`rules_check.py`) executed in both tests and CI ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).
- Optional PIN lock for the bank officer workspace (`CREDITSETU_OFFICER_PIN`) and `CREDITSETU_RULES` path override ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).
- `pyproject.toml` packaging and tool configuration (pytest, ruff), plus 28 new tests bringing the suite from 35 to 63 ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).
- Open-source and SWoC Season 7 files: `LICENSE` (MIT), `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md`, issue forms, PR template, `CODEOWNERS`, `labels.yml`, CI workflow (ruff, rules check, pytest on Python 3.10 to 3.12), and label-sync workflow ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).

### Changed

- Expanded README with SWoC Season 7 details, API and CLI documentation, badges, and a corrected clone URL ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).

### Removed

- Removed tracked `.egg-info` build artifacts and updated `.gitignore` to exclude build outputs ([#3](https://github.com/sreerevanth/Credsbanking/pull/3)).

## [0.1.0] - 2026-11-20

### Added

- Hackathon prototype: research notes (`research/`), README with demo screenshots, statement reader, cash-flow profile, cited scheme engine, explainable readiness score, application drafter, six-step Streamlit flow with English and Hindi summary, and 14 tests ([#1](https://github.com/sreerevanth/Credsbanking/pull/1)).
- Full product upgrade: "Setu" chat agent (offline English, Hindi, and Hinglish plus optional Claude tool-use agent with offline fallback), PDF bank statements, on-device OCR for quotation photos, full English and Hindi UI, SQLite bank officer workspace with seeded demo queue, owner application tracking, multi-page Streamlit navigation and theme, deployment setup (`packages.txt`, `Dockerfile`, `DEPLOY.md`), and tests expanded to 35 ([#2](https://github.com/sreerevanth/Credsbanking/pull/2)).

[Unreleased]: https://github.com/sreerevanth/Credsbanking/compare/18c5add...HEAD
[0.2.0]: https://github.com/sreerevanth/Credsbanking/compare/e7b5222...18c5add
[0.1.0]: https://github.com/sreerevanth/Credsbanking/compare/1ef469a...e7b5222
