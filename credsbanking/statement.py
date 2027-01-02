"""Read bank or UPI statements into a list of Transactions.

Supports:

1. Credsbanking's simple CSV: ``date, description, amount, type (CR/DR), mode, counterparty, balance``
2. Common Indian bank CSV exports (including preamble metadata rows, varied header names,
   separate debit/credit or single amount columns, currency symbols, ``Dr``/``Cr`` markers,
   parenthesized negatives, and ISO or day-first dates).
"""

from __future__ import annotations

import csv
import io
import os
import re
from datetime import date as Date
from pathlib import Path
from typing import IO, Optional, Union

import pandas as pd

from .models import Transaction

_MODE_PATTERNS = [
    ("UPI", re.compile(r"\bUPI\b", re.I)),
    ("NEFT", re.compile(r"\bNEFT\b", re.I)),
    ("IMPS", re.compile(r"\bIMPS\b", re.I)),
    ("ATM", re.compile(r"\bATM\b|\bATW\b|CASH ?WDL|NWD", re.I)),
    ("CASH", re.compile(r"CASH ?DEP|\bBY CASH\b|\bCDM\b", re.I)),
    ("CHEQUE", re.compile(r"\bCHQ\b|CHEQUE|\bCLG\b", re.I)),
]

BOUNCE_PATTERN = re.compile(r"RETURN|BOUNCE|INSUFF|REVERSAL|DISHONOU?R|ECS RTN|NACH RTN", re.I)

_COLUMN_ALIASES: dict[str, tuple[frozenset[str], ...]] = {
    "date": (
        frozenset({
            "txn date", "transaction date", "tran date", "trans date",
            "txn dt", "transaction dt", "date", "post date", "posting date",
        }),
        frozenset({"value date", "value dt"}),
    ),
    "desc": (
        frozenset({
            "narration", "description", "particulars", "transaction particular",
            "transaction particulars", "txn particular", "txn particulars",
            "transaction remarks", "txn remarks", "remarks",
            "transaction narration", "txn description", "transaction description",
        }),
        frozenset({"transaction details", "txn details", "details"}),
    ),
    "debit": (
        frozenset({
            "withdrawal amt", "withdrawal amount", "withdrawal", "withdrawals",
            "withdrawal dr", "withdrawal amt dr", "withdrawal amount dr",
            "debit amt", "debit amount", "debit", "debits",
            "debit dr", "debit amt dr", "debit amount dr",
            "dr amt", "dr amount", "dr",
        }),
    ),
    "credit": (
        frozenset({
            "deposit amt", "deposit amount", "deposit", "deposits",
            "deposit cr", "deposit amt cr", "deposit amount cr",
            "credit amt", "credit amount", "credit", "credits",
            "credit cr", "credit amt cr", "credit amount cr",
            "cr amt", "cr amount", "cr",
        }),
    ),
    "type": (
        frozenset({
            "type", "dr cr", "cr dr", "drcr", "crdr",
            "debit credit", "credit debit",
            "transaction type", "txn type", "txntype",
            "entry type", "dr cr indicator", "cr dr indicator",
        }),
    ),
    "amount": (
        frozenset({
            "amount", "transaction amount", "txn amount",
            "transaction amt", "txn amt", "amt",
        }),
    ),
    "balance": (
        frozenset({
            "closing balance", "closing bal", "running balance",
            "account balance", "net balance", "ledger balance",
            "balance", "bal",
        }),
        frozenset({"available balance", "available bal"}),
    ),
    "mode": (
        frozenset({"mode", "payment mode", "transaction mode", "txn mode"}),
        frozenset({"channel", "payment channel"}),
    ),
    "party": (
        frozenset({
            "counterparty", "counterparty name",
            "payee", "payee name", "payer", "payer name",
        }),
        frozenset({"beneficiary", "beneficiary name", "merchant", "merchant name"}),
    ),
}

_OPTIONAL_FIELDS = frozenset({"mode", "party"})
_BLANK_TOKENS = frozenset({"", "-", "--", "—", "–", "na", "n/a", "nil", "null", "none", "nan"})
_CR_TYPES = frozenset({"CR", "C", "CREDIT", "DEP", "DEPOSIT"})
_DR_TYPES = frozenset({"DR", "D", "DEBIT", "WDL", "WITHDRAWAL"})

_PREFIX_DIR_RE = re.compile(r"^\s*(cr|dr)\.?(?=\s|$|[\d(+−-])", re.I)
_SUFFIX_DIR_RE = re.compile(r"(?:\s|(?<=\d)|(?<=\)))(cr|dr)\.?\s*$", re.I)
_CURRENCY_RE = re.compile(r"(?:₹|\brs\.?|\binr\b)", re.I)
_NUMBER_RE = re.compile(r"^(?:\d+(?:\.\d+)?|\.\d+)$")
_ISO_DATE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$")
_DATE_LIKE_RE = re.compile(
    r"^(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2}[-/ ]\s*[A-Za-z]{3,9}[-/ ]\s*\d{2,4})"
    r"(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$"
)
_SUMMARY_ROW_RE = re.compile(
    r"^(?:"
    r"(?:opening|closing|brought\s+forward|carried\s+forward|b\s*/?\s*f|c\s*/?\s*f)\s+bal(?:ance)?|"
    r"(?:grand\s+)?total(?:\s+(?:amount|amt|debit|credit|withdrawals?|deposits?|summary|for\s+period))?|"
    r"(?:statement\s+)?summary"
    r")\.?$",
    re.I,
)


def _norm_header(name: str) -> str:
    text = str(name).replace("\ufeff", "").replace("\xa0", " ").lower().strip()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    text = re.sub(r"\s+(?:in\s+)?(?:inr|rs)$", "", text).strip()
    return text


def detect_mode(text: str) -> str:
    for mode, pattern in _MODE_PATTERNS:
        if pattern.search(text or ""):
            return mode
    return "OTHER"


def _counterparty_from_narration(text: str) -> str:
    """Best-effort payer/payee name from a narration like 'UPI/CR/123456/RAVI KUMAR/okaxis'."""
    parts = [p.strip() for p in re.split(r"[/-]", text or "") if p.strip()]
    for part in parts:
        if re.search(r"[A-Za-z]{3,}", part) and part.upper() not in {"UPI", "CR", "DR", "NEFT", "IMPS", "P2A", "P2M"}:
            return part.title()
    return ""


def _parse_amount(value) -> tuple[Optional[float], Optional[str]]:
    """Parse an amount string into ``(signed_float_or_None, explicit_CR_DR_or_None)``.

    Returns ``(None, None)`` for blank/placeholder values and raises ``ValueError``
    for malformed or internally conflicting strings.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, None
    raw = str(value).replace("\u2212", "-")
    raw = re.sub(r"(?<=\d)\xa0(?=\d)", "", raw).replace("\xa0", " ").strip()
    if raw.lower() in _BLANK_TOKENS:
        return None, None

    # Strip currency markers first so forms like "INR 1,234.00 Cr" and "₹ Dr 500" normalize cleanly.
    raw = _CURRENCY_RE.sub("", raw).strip()
    if not raw:
        raise ValueError(f"Invalid amount {value!r}.")

    prefix_match = _PREFIX_DIR_RE.match(raw)
    suffix_match = _SUFFIX_DIR_RE.search(raw)
    if prefix_match and suffix_match and prefix_match.start() != suffix_match.start():
        p_dir = prefix_match.group(1).upper()
        s_dir = suffix_match.group(1).upper()
        if p_dir != s_dir:
            raise ValueError(f"Conflicting direction markers in amount {value!r}.")
        marker: Optional[str] = p_dir
        raw = raw[prefix_match.end():suffix_match.start()].strip()
    elif prefix_match:
        marker = prefix_match.group(1).upper()
        raw = raw[prefix_match.end():].strip()
    elif suffix_match:
        marker = suffix_match.group(1).upper()
        raw = raw[:suffix_match.start()].strip()
    else:
        marker = None

    paren_neg = False
    if raw.startswith("(") and raw.endswith(")"):
        paren_neg = True
        raw = raw[1:-1].strip()

    has_leading_minus = raw.startswith("-")
    has_trailing_minus = raw.endswith("-")
    if has_leading_minus and has_trailing_minus:
        raise ValueError(f"Invalid amount {value!r}.")
    if paren_neg and (has_leading_minus or has_trailing_minus or raw.startswith("+")):
        raise ValueError(f"Invalid amount {value!r}.")

    neg = paren_neg or has_leading_minus or has_trailing_minus
    if has_leading_minus:
        raw = raw[1:].strip()
    elif has_trailing_minus:
        raw = raw[:-1].strip()
    elif raw.startswith("+"):
        raw = raw[1:].strip()

    cleaned = raw.replace(",", "")
    if not _NUMBER_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid amount {value!r}.")

    number = float(cleaned)
    if neg and number != 0.0:
        number = -number
    return number, marker


def _parse_date(value) -> Optional[Date]:
    text = (value or "").strip()
    if not text or not _DATE_LIKE_RE.match(text):
        return None
    dayfirst = not bool(_ISO_DATE_RE.match(text))
    ts = pd.to_datetime(text, dayfirst=dayfirst, errors="coerce")
    if pd.isna(ts):
        return None
    return ts.date()


def _decode_bytes(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _read_csv_rows(source: Union[str, os.PathLike, bytes, IO]) -> list[list[str]]:
    if isinstance(source, (str, os.PathLike)):
        text = _decode_bytes(Path(source).read_bytes())
    elif isinstance(source, bytes):
        text = _decode_bytes(source)
    elif isinstance(source, (bytearray, memoryview)):
        text = _decode_bytes(bytes(source))
    else:
        raw = source.read()
        text = _decode_bytes(bytes(raw)) if isinstance(raw, (bytes, bytearray, memoryview)) else str(raw)
    if not text.strip():
        raise ValueError("This statement file is empty.")
    return list(csv.reader(io.StringIO(text, newline="")))


def _match_columns(header: list[str]) -> dict[str, int]:
    """Match a header row to canonical fields using exact alias priorities.

    Raises ``ValueError`` when two distinct columns tie at the highest priority
    for an essential transaction field. Optional ``mode``/``party`` ties pick
    the first column deterministically.
    """
    normed = [_norm_header(c) for c in header]
    mapping: dict[str, int] = {}
    used_indices: set[int] = set()

    # Match dedicated columns before generic "amount" so "Withdrawal Amount"
    # or "Balance Amount" never gets captured as a single amount column.
    order = ("date", "desc", "debit", "credit", "balance", "type", "amount", "mode", "party")
    for field in order:
        for tier in _COLUMN_ALIASES[field]:
            hits = [i for i, h in enumerate(normed) if h in tier and i not in used_indices]
            if len(hits) > 1 and field not in _OPTIONAL_FIELDS:
                names = ", ".join(repr(header[i].strip()) for i in hits)
                raise ValueError(f"Ambiguous {field} columns found: {names}.")
            if hits:
                mapping[field] = hits[0]
                used_indices.add(hits[0])
                break
    return mapping


def _find_header_row(rows: list[list[str]], max_scan: int = 50) -> tuple[int, dict[str, int]]:
    first_partial: Optional[tuple[int, dict[str, int]]] = None
    first_ambiguous: Optional[ValueError] = None
    non_empty_seen = 0

    for idx, row in enumerate(rows):
        if not any(cell.strip() for cell in row):
            continue
        non_empty_seen += 1
        if non_empty_seen > max_scan:
            break
        try:
            mapping = _match_columns(row)
        except ValueError as exc:
            normed = {_norm_header(c) for c in row}
            has_date = any(normed & tier for tier in _COLUMN_ALIASES["date"])
            has_desc = any(normed & tier for tier in _COLUMN_ALIASES["desc"])
            if first_ambiguous is None and has_date and has_desc:
                first_ambiguous = exc
            continue
        has_date = "date" in mapping
        has_desc = "desc" in mapping
        has_value = "debit" in mapping or "credit" in mapping or "amount" in mapping
        if has_date and has_desc and has_value:
            return idx, mapping
        if has_date and has_desc and first_partial is None:
            first_partial = (idx, mapping)

    if first_ambiguous is not None:
        raise first_ambiguous
    if first_partial is not None:
        raise ValueError("Couldn't find amount columns (amount + type, or withdrawal/deposit).")
    raise ValueError("Couldn't find a date and a description/narration column in this statement.")


def _cell(row: list[str], idx: Optional[int]) -> str:
    if idx is None or idx >= len(row):
        return ""
    return row[idx]


def _parse_cell_amount(
    row: list[str], idx: Optional[int], col_name: str, row_num: int
) -> tuple[Optional[float], Optional[str]]:
    raw = _cell(row, idx)
    try:
        return _parse_amount(raw)
    except ValueError as exc:
        raise ValueError(
            f"Couldn't parse amount {raw.strip()!r} in column '{col_name}' (row {row_num}): {exc}"
        ) from exc


def _resolve_directional_cell(
    value: float, marker: Optional[str], default_dir: str, col_label: str, row_num: int
) -> tuple[float, str]:
    if marker is not None:
        if value < 0 and marker == "CR":
            raise ValueError(f"Conflicting sign and Cr marker in {col_label} column (row {row_num}).")
        return abs(value), marker
    if default_dir == "CR" and value < 0:
        raise ValueError(f"Ambiguous negative amount in {col_label} column (row {row_num}).")
    return abs(value), default_dir


def _resolve_from_amount(
    row: list[str],
    header: list[str],
    amount_idx: int,
    type_idx: Optional[int],
    row_num: int,
    *,
    require_explicit_dir: bool = False,
) -> Optional[tuple[float, str]]:
    amt_val, amt_mark = _parse_cell_amount(row, amount_idx, header[amount_idx].strip(), row_num)
    if amt_val is None or amt_val == 0.0:
        return None
    if amt_val < 0 and amt_mark == "CR":
        raise ValueError(f"Conflicting negative sign and Cr marker in amount column (row {row_num}).")

    type_dir: Optional[str] = None
    if type_idx is not None:
        raw_type = _cell(row, type_idx).strip().rstrip(".").upper()
        if raw_type in _CR_TYPES:
            type_dir = "CR"
        elif raw_type in _DR_TYPES:
            type_dir = "DR"
        elif raw_type.lower() not in _BLANK_TOKENS:
            raise ValueError(
                f"Unrecognized transaction type {raw_type!r} in column '{header[type_idx].strip()}' (row {row_num})."
            )
        if type_dir is not None and amt_mark is not None and type_dir != amt_mark:
            raise ValueError(
                f"Conflicting direction markers ({type_dir} vs {amt_mark}) on row {row_num}."
            )
        if type_dir == "CR" and amt_val < 0:
            raise ValueError(f"Conflicting CR type and negative amount on row {row_num}.")

    if type_dir is not None:
        return abs(amt_val), type_dir
    if amt_mark is not None:
        return abs(amt_val), amt_mark
    if amt_val < 0:
        return abs(amt_val), "DR"
    if require_explicit_dir:
        raise ValueError(
            f"Cannot safely determine direction for amount on row {row_num} without a Dr/Cr marker, sign, or type."
        )
    return abs(amt_val), "CR"


def _resolve_amount_and_direction(
    row: list[str],
    header: list[str],
    mapping: dict[str, int],
    row_num: int,
) -> Optional[tuple[float, str]]:
    debit_idx = mapping.get("debit")
    credit_idx = mapping.get("credit")
    amount_idx = mapping.get("amount")
    type_idx = mapping.get("type")

    # Incomplete debit/credit header alongside a generic Amount column:
    # prefer Amount when populated, requiring explicit direction when unsigned positive.
    if amount_idx is not None and (debit_idx is None) != (credit_idx is None):
        half_idx = debit_idx if debit_idx is not None else credit_idx
        half_dir = "DR" if debit_idx is not None else "CR"
        half_label = "debit" if debit_idx is not None else "credit"
        amt_res = _resolve_from_amount(row, header, amount_idx, type_idx, row_num, require_explicit_dir=True)
        half_val, half_mark = _parse_cell_amount(row, half_idx, header[half_idx].strip(), row_num)
        has_half = half_val is not None and half_val != 0.0
        if amt_res is not None and has_half:
            half_res = _resolve_directional_cell(half_val, half_mark, half_dir, half_label, row_num)
            if amt_res != half_res:
                raise ValueError(
                    f"Conflicting {half_label} and amount values on row {row_num}."
                )
            return amt_res
        if amt_res is not None:
            return amt_res
        if has_half:
            return _resolve_directional_cell(half_val, half_mark, half_dir, half_label, row_num)
        return None

    if debit_idx is not None or credit_idx is not None:
        dr_val, dr_mark = (
            _parse_cell_amount(row, debit_idx, header[debit_idx].strip(), row_num)
            if debit_idx is not None
            else (None, None)
        )
        cr_val, cr_mark = (
            _parse_cell_amount(row, credit_idx, header[credit_idx].strip(), row_num)
            if credit_idx is not None
            else (None, None)
        )
        has_dr = dr_val is not None and dr_val != 0.0
        has_cr = cr_val is not None and cr_val != 0.0
        if has_dr and has_cr:
            raise ValueError(f"Row {row_num} has both debit and credit amounts populated.")
        if has_cr:
            return _resolve_directional_cell(cr_val, cr_mark, "CR", "credit", row_num)
        if has_dr:
            return _resolve_directional_cell(dr_val, dr_mark, "DR", "debit", row_num)
        return None

    if amount_idx is not None:
        return _resolve_from_amount(row, header, amount_idx, type_idx, row_num)

    raise ValueError("Couldn't find amount columns (amount + type, or withdrawal/deposit).")


def read_statement(source: Union[str, os.PathLike, bytes, IO]) -> list[Transaction]:
    """Read a CSV statement from a path, raw bytes or a file-like object."""
    rows = _read_csv_rows(source)
    header_idx, mapping = _find_header_row(rows)
    header = rows[header_idx]

    date_idx = mapping["date"]
    desc_idx = mapping["desc"]
    mode_idx = mapping.get("mode")
    party_idx = mapping.get("party")
    bal_idx = mapping.get("balance")

    txns: list[Transaction] = []
    for row_idx in range(header_idx + 1, len(rows)):
        row = rows[row_idx]
        if not any(cell.strip() for cell in row):
            continue
        parsed_date = _parse_date(_cell(row, date_idx))
        if parsed_date is None:
            continue

        raw_desc = _cell(row, desc_idx).strip()
        desc = "" if raw_desc.lower() in {"nan", "none"} else raw_desc
        if _SUMMARY_ROW_RE.match(desc):
            continue

        resolved = _resolve_amount_and_direction(row, header, mapping, row_idx + 1)
        if resolved is None:
            continue
        amount, direction = resolved

        raw_mode = _cell(row, mode_idx).strip() if mode_idx is not None else ""
        mode = raw_mode.upper() if raw_mode and raw_mode.lower() not in {"nan", "none"} else detect_mode(desc)

        raw_party = _cell(row, party_idx).strip() if party_idx is not None else ""
        party = (
            raw_party
            if raw_party and raw_party.lower() not in {"nan", "none"}
            else _counterparty_from_narration(desc)
        )

        balance: Optional[float] = None
        if bal_idx is not None:
            bal_val, bal_mark = _parse_cell_amount(row, bal_idx, header[bal_idx].strip(), row_idx + 1)
            if bal_val is not None:
                if bal_val < 0 and bal_mark == "CR":
                    raise ValueError(
                        f"Conflicting negative sign and Cr marker in balance column (row {row_idx + 1})."
                    )
                if bal_mark == "DR":
                    balance = -abs(bal_val)
                elif bal_mark == "CR":
                    balance = abs(bal_val)
                else:
                    balance = bal_val

        txns.append(
            Transaction(
                date=parsed_date,
                description=desc,
                amount=amount,
                direction=direction,
                mode=mode,
                counterparty=party,
                balance=balance,
            )
        )

    if not txns:
        raise ValueError("No transactions found in this statement.")
    txns.sort(key=lambda t: t.date)
    return txns
