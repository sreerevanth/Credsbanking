# Contributing to Credsbanking

Thank you for helping India's small businesses reach the credit meant for them. 🌉
Credsbanking is taking part in **Social Winter of Code (SWoC) Season 7**, and first-time
contributors are very welcome.

Please read this page and our [Code of Conduct](CODE_OF_CONDUCT.md) before you start.

**Contents:** [SWoC quick start](#-swoc-season-7-quick-start) ·
[Labels](#%EF%B8%8F-labels) · [Rules for SWoC contributors](#-rules-for-swoc-contributors) ·
[Set up](#-set-up-your-environment) · [Making a change](#-making-a-change) ·
[Pull requests](#-pull-requests) · [Project guides](#-project-guides) ·
[Getting help](#-getting-help)

---

## ❄️ SWoC Season 7 quick start

1. **Register** as a contributor on [swoc.in](https://www.swoc.in/) and join the
   [SWoC Discord](https://discord.gg/eHkSQYnamb).
2. **Find an issue** labelled [`swoc-7`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Aswoc-7) that isn't
   assigned yet. New here? Start with [`level1`](https://github.com/sreerevanth/Credsbanking/issues?q=is%3Aopen+label%3Alevel1).
3. **Ask to be assigned** with a comment that says how you plan to solve it (two or three lines).
   Wait for a maintainer to assign you before you open a pull request.
4. **Fork, branch, code, test**, then open a pull request that links the issue (`Closes #12`).
5. When your PR is **merged**, a maintainer adds `swoc-7` and the level label to it, and the
   points count on the SWoC leaderboard.

You need at least two merged pull requests during the coding period
(1 January – 30 March 2027) to get the SWoC certificate.

## 🏷️ Labels

### Difficulty and points

Every SWoC issue has **one** difficulty label. Points are earned per **merged** PR, using
the level of the issue it closes.

| Label | SWoC tier | What it means | Points |
|---|---|---|---|
| `level1` | 🏕️ **Base Camp** (Easy) | Small, well-scoped: docs, tests, a translation, a small fix. Good for your first PR. | +20 |
| `level2` | 🧗 **The Ascent** (Medium) | A feature or fix across a few files; you'll need to read some of the engine. | +30 |
| `level3` | 🏔️ **Summit Push** (Hard) | Architecture, integrations, or a large feature. Discuss your design in the issue first. | +40 |

Maintainers set the level. If you think an issue is mislabelled, say so in a comment before
you start, not after the PR is merged.

### Program labels

| Label | Meaning |
|---|---|
| `swoc-7` | Part of Social Winter of Code Season 7. Added to the issue, and to your PR once merged. |
| `good first issue` | Extra friendly for newcomers. Usually also `level1`. |
| `help wanted` | Maintainers would love a contributor to pick this up. |

### Type and area labels

| Type | | Area | |
|---|---|---|---|
| `bug` | Something isn't working | `area: engine` | Scheme rules engine, score, profile, case pipeline |
| `enhancement` | New feature or improvement | `area: scheme-data` | `data/schemes.json`: rules, sources, translations |
| `documentation` | Docs only | `area: agent` | Offline / Claude chat agent and NLU |
| `testing` | Tests only | `area: ui` | Streamlit pages |
| `translation` | Language and localisation | `area: api` | REST API and CLI |
| `accessibility` | Accessibility | `area: documents` | Statement and quotation readers |
| `security` | Security or privacy | `area: devops` | CI, Docker, deployment |
| `refactor` | Code quality, no behaviour change | | |

### Status labels

| Label | Meaning |
|---|---|
| `needs triage` | New; a maintainer hasn't reviewed it yet. Don't start on it. |
| `assigned` | Someone is working on it. Please pick another issue. |
| `blocked` | Waiting on something else (another issue, a decision, upstream). |
| `ready for review` | A PR is ready for a maintainer. |
| `changes requested` | Reviewer feedback needs addressing. |
| `duplicate` · `invalid` · `wontfix` · `question` | The usual GitHub meanings. Spam PRs are labelled `invalid` and earn no points. |

## 📏 Rules for SWoC contributors

These keep things fair for everyone. Breaking them repeatedly can lead to PRs being closed
without review and, for spam, a report to the SWoC organisers.

1. **Get assigned first.** PRs for issues you aren't assigned to may be closed.
2. **One issue at a time.** You can hold one assigned issue (two if one is `level1` docs).
   Finish or release it before asking for another.
3. **Show progress within 5 days.** If there's no update (a draft PR, a commit, or a comment)
   for 5 days after assignment, the issue may be unassigned and given to someone else.
   Busy? Just say so in the issue; that's fine.
4. **First come, first served, with a plan.** If several people ask, the first comment with
   a sensible plan usually gets it. "Please assign me" alone doesn't count.
5. **One issue per PR.** Keep PRs focused. Unrelated changes go in a separate PR.
6. **No spam.** Trivial PRs (whitespace, one-word wording changes, adding your name to a list)
   that aren't tied to an issue will be closed and labelled `invalid`.
7. **Your own work.** You may use AI tools, but you must understand, test and be able to
   explain every line. Say in the PR if AI helped. Don't copy someone else's open PR.
8. **Be patient.** Maintainers are volunteers. Please don't tag them repeatedly; one gentle
   ping after 3 days is fine.
9. **Want to propose something new?** Open an issue first. Maintainers will label it and
   decide the level before anyone starts.

## 🛠️ Set up your environment

You need **Python 3.10+** and Git.

```bash
# 1. Fork the repo on GitHub, then:
git clone https://github.com/<your-username>/Credsbanking.git
cd Credsbanking
git remote add upstream https://github.com/sreerevanth/Credsbanking.git

# 2. Virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Dependencies (app, API and dev tools)
pip install -r requirements-dev.txt
pip install -e .                   # gives you the `credsbanking` command

# 4. Check everything works
pytest -q                          # all tests should pass
ruff check .                       # lint
credsbanking rules validate          # scheme data check
```

Run it:

```bash
streamlit run app.py               # the app, at http://localhost:8501
credsbanking api --reload            # the REST API, docs at http://localhost:8000/docs
credsbanking check --trade tailor --amount 300000 --existing --age 34 --no-default
```

On Linux, the OCR engine needs `libgl1` and `libglib2.0-0` (`sudo apt install libgl1 libglib2.0-0`).
Copy `.env.example` to `.env` if you want to try optional settings.

## ✏️ Making a change

```bash
git checkout main && git pull upstream main
git checkout -b fix/123-short-description      # include the issue number
# ... make your change ...
pytest -q && ruff check .
git commit -m "fix(engine): handle statements with no credits (#123)"
git push origin fix/123-short-description
```

**Branch names:** `feat/<issue>-<slug>`, `fix/<issue>-<slug>`, `docs/<issue>-<slug>`,
`test/<issue>-<slug>`.

**Commit messages** follow [Conventional Commits](https://www.conventionalcommits.org/):
`type(scope): what changed`, for example `feat(api): add /v1/statuses endpoint`.
Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `i18n`.

**Code style**

- Run `ruff check . --fix` before committing. Line length is 120.
- Keep the engine (`credsbanking/`) free of Streamlit imports; UI code lives in `ui/`.
- Add or update tests for every behaviour change. Bug fixes need a test that failed before.
- Put every user-facing string in both English and Hindi (see the `T` / `TXT` dictionaries).
  If you can't write Hindi, add the English and say so in the PR; someone will help.

## 🔍 Pull requests

- Fill in the PR template, including the **SWoC section**.
- Link the issue: `Closes #123`.
- Add screenshots or a short GIF for any UI change.
- CI must be green (lint, rules check, tests on Python 3.10–3.12).
- Keep your branch up to date with `main` and resolve conflicts yourself.
- A maintainer will review, usually within a few days. Address comments with new commits;
  don't force-push during review unless asked.

### Non-negotiables

These protect real users. PRs that break them won't be merged, however good the code:

1. **Every eligibility claim cites an official source.** No rule without a `sources` entry
   pointing at a government or bank page.
2. **Unknown means "needs info", never a guess.**
3. **The readiness score never sees protected attributes** (gender, caste, religion, region).
   `tests/test_fairness.py` must keep passing.
4. **Only the owner submits.** Nothing (agent, API client, background job) may send a file
   to a bank without the owner's explicit approval.
5. **No real personal or financial data** in code, fixtures, issues or screenshots.

## 📚 Project guides

### Adding or updating a scheme

1. Edit `data/schemes.json`. Each criterion needs `id`, `text`, `check` and a `source` index
   pointing at the scheme's `sources` list. Add `_hi` translations for `name`, `summary`,
   `benefit`, `apply_via`, and each criterion's `text` and `fix`.
2. Fields in `check` must be fields of `Applicant` in `credsbanking/models.py`. Operators:
   `eq`, `in`, `gte`, `lte`, `between`, and `any` for groups.
3. Update `checked_on` to the date you verified the rules, and add the source to
   `research/sources.md` and `research/02-scheme-rules.md`.
4. Run `credsbanking rules validate --strict` and add a test in `tests/test_engine.py`.

### Adding a state's own schemes

State schemes live in packs: `data/packs/<state>.json`, named like `tamil-nadu.json`. A pack is added to the
national schemes when the owner is from that state. Copy `data/packs/gujarat.json` and follow the steps above, with
these differences:

- `state` is the full English name, with a translation such as `state_hi`. `also_written` lists other ways an owner may
  write it, such as `GJ`.
- `also_called` lists words by which the chat recognises the scheme, in every script owners use.
- `languages` lists the languages the pack is translated into. Hindi is required; other readers see English.
- Each pack has its own `checked_on`. An old one is only a warning.
- Use the state's own websites and resolutions as sources. If they leave something open, add
  `"otherwise": "needs_info"` to that criterion: an owner who doesn't match it then gets "needs info", not "not a fit".
- Leave out `indicative_rate` or `tenure_months` if no official page gives it. If either is missing, the scheme is
  shown, but not put in the suggested plan.

`credsbanking rules validate` checks every pack.

### Adding a language

1. Add the language code to `LANGUAGES` in `credsbanking/rules_check.py`, then add
   `<field>_<code>` translations to `data/schemes.json` (the validator lists what's missing).
2. Add the language to the `TXT` dictionary in `credsbanking/score.py`, the `T` / `UI`
   dictionaries in `ui/`, and the language switch in `app.py`.
3. Add words for trades, amounts and yes/no to `credsbanking/agent/nlu.py`, with tests in
   `tests/test_agent.py`.

### Working on the landing page

The page lives in `site/` (plain HTML and CSS, no build step). Run `cd site && npm ci && npx playwright install chromium && npm test`. If you change how the page looks on purpose, run `npm run test:update` and commit the new screenshots in `site/tests/__screenshots__/` with your PR. Reviewers compare them.

### Project layout

See the [Project structure](README.md#%EF%B8%8F-project-structure) section of the README.

## 💬 Getting help

- Ask in the issue you're working on; that's the best place for questions about it.
- General questions: the Credsbanking channel on the [SWoC Discord](https://discord.gg/eHkSQYnamb).
- Found a security or privacy problem? **Don't open a public issue**; see [SECURITY.md](SECURITY.md).

Happy climbing! 🏔️
