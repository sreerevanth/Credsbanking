# Review flags: what they catch, and how they can be wrong

Officers asked for help spotting three statement patterns before they talk to an owner. Credsbanking
computes them in [`credsbanking/review_flags.py`](../credsbanking/review_flags.py) and shows them
**only** in the officer workspace (a "Questions to ask" tab and the officer API), with the
transactions behind each one.

They are prompts for a conversation, not findings, and they never touch the readiness score or
scheme eligibility. `score.py`, `schemes.py`, `profile.py`, `explain.py` and `application.py` don't
import the module, and `case.analyze` never calls it. Both are tested in
[`tests/test_review_flags.py`](../tests/test_review_flags.py). The owner never sees them: they
aren't in the draft, the downloadable loan file or the tracking API. With `CREDSBANKING_KEY` set,
they're stored encrypted.

## The three flags

| Flag | Rule | Why an officer asks |
|---|---|---|
| Same-day money in and out | A credit and a debit of ₹5,000 or more on the same day, equal to within 0.2% (or ₹10). One pair counts if it's with the same counterparty; otherwise it takes at least two such pairs. | Money passing straight through inflates "money in" without being the business's own income. |
| One payer brings in most of the money | A single named payer accounts for more than half of all credits, with at least 6 credits on the statement. The owner's own cash deposits and transfers ("self") don't count as a payer. | Repayment then depends on one relationship. |
| Money in jumped in the latest month | The last month's credits are at least twice the median of the earlier months, with at least 4 months of history. | A burst just before applying can make the business look larger than its usual month. |

## False-positive risks

Each of these will fire for ordinary, healthy businesses. The wording says so, and the officer is
expected to ask, not conclude.

**Same-day in and out**
- *Collecting for someone else:* SHG leaders, kirana owners who take UPI for a neighbour, and
  agents who pass customer payments to a supplier the same day.
- *Paying wages on payday:* a customer payment can match an ATM withdrawal for wages. The first
  version of this rule (1% tolerance, any single pair) fired on exactly this in our synthetic
  fabrication statement (₹15,091 in, ₹15,000 out). That's why the tolerance is now 0.2% and
  unrelated pairs must repeat.
- *Refunds and reversals:* a failed UPI payment reversed on the same day looks like a round trip.
  Narrations with "REV" or "REFUND" could be excluded in a later version.
- *Moving money between the owner's own accounts.*

**One main payer**
- *Dairy farmers selling to a co-operative,* weavers working for one master weaver, and
  fabricators with one anchor buyer. One main buyer is the normal shape of these businesses, not
  a risk sign by itself. The flag asks about the arrangement for exactly this reason.
- *Counterparty names are noisy:* the same payer can appear under several spellings (which hides
  concentration), and payment aggregators can make many customers look like one (which creates it).
- *Cash deposits:* earlier, "CASH DEPOSIT BY SELF" counted as a payer and fired on the dairy demo.
  Cash and self transfers are now excluded, but a narration this rule doesn't recognise can
  still slip through.

**Late spike**
- *Seasonal peaks:* wedding season for tailors and salons, harvest for agri-allied units, and
  festivals for sweet shops. If the statement ends in the peak month, the flag fires. The score
  already averages across all months and reads seasonality separately (busiest and slowest months).
- *A one-off large order,* or a loan disbursal credited to the account (a loan is not income).
- *Short histories:* a few months make the median unstable. Below 4 months there's no flag.

## Fairness notes

- The rules use amounts, dates and counterparties only: no gender, caste, religion or region,
  same as the score.
- Some patterns are more common in some trades and communities, for example co-operative dairy
  and SHG collections. That's another reason they stay out of the score and only start a conversation.
- The wording is checked by a test that rejects loaded words ("fraud", "suspicious", "fake",
  "reject" and similar).

## Possible next steps

- Learn reversal and refund narrations, and exclude them from round trips.
- Merge payer-name variants (normalise spacing, initials and UPI handles) before measuring concentration.
- Let a bank tune thresholds through config, and record which thresholds produced each flag
  alongside the decision record (#85).
