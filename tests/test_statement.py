"""Tests for CSV bank statement parsing (Issue #13).

NOTE: All SBI-style, HDFC-style, and ICICI-style fixtures in this file are
synthetic and fictional, representing assumed compatibility variations rather
than verified official bank export templates. No real personal or financial
data is used anywhere in these tests.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import pytest

from credsbanking import cli
from credsbanking.documents import read_pdf_statement, read_statement_file
from credsbanking.profile import build_profile
from credsbanking.statement import BOUNCE_PATTERN, _counterparty_from_narration, detect_mode, read_statement
from credsbanking.synthetic import BusinessRhythm, generate_statement

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = ROOT / "data" / "sample_statement_sunita.csv"
SAMPLE_PDF = ROOT / "data" / "sample_statement_sunita.pdf"


# ------------------------------------------------------------ regression tests
def test_reads_sample_statement_all_source_types():
    raw = SAMPLE_CSV.read_bytes()
    text = raw.decode("utf-8")

    from_path = read_statement(SAMPLE_CSV)
    from_str_path = read_statement(str(SAMPLE_CSV))
    from_bytes = read_statement(raw)
    from_bytesio = read_statement(io.BytesIO(raw))
    from_stringio = read_statement(io.StringIO(text))

    assert len(from_path) == 763
    assert {t.direction for t in from_path} == {"CR", "DR"}
    assert from_path == from_str_path == from_bytes == from_bytesio == from_stringio

    # Concrete golden assertions for representative boundary rows.
    first, last = from_path[0], from_path[-1]
    assert (first.date, first.amount, first.direction, first.mode, first.counterparty, first.balance) == (
        date(2025, 9, 1), 1817.0, "CR", "UPI", "Gopal Jain", 14317.0,
    )
    assert (last.date, last.amount, last.direction, last.mode, last.counterparty, last.balance) == (
        date(2026, 10, 30), 1860.0, "CR", "UPI", "Rahul Patel", 352969.0,
    )

    profile = build_profile(from_path)
    assert profile.months == 14
    assert profile.avg_monthly_surplus > 0
    assert 0 < profile.digital_share <= 1
    assert "July" in profile.low_months or "August" in profile.low_months


def test_reads_generic_bank_style_export():
    csv_bytes = (
        b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        b"01/04/2026,UPI-RAVI KUMAR-ravi@okaxis,,1200.00,5200.00\n"
        b"02/04/2026,ATM CASH WDL,2000.00,,3200.00\n"
        b"03/04/2026,ACH RETURN INSUFFICIENT FUNDS,500.00,,2700.00\n"
    )
    txns = read_statement(csv_bytes)
    assert [t.direction for t in txns] == ["CR", "DR", "DR"]
    assert [t.amount for t in txns] == [1200.0, 2000.0, 500.0]
    assert [t.balance for t in txns] == [5200.0, 3200.0, 2700.0]
    assert txns[0].mode == "UPI" and txns[1].mode == "ATM"
    assert txns[0].counterparty == "Ravi Kumar"
    assert build_profile(txns).bounced_count == 1
    assert BOUNCE_PATTERN.search(txns[2].description)
    assert detect_mode("NEFT/1234/TEST") == "NEFT"


def test_reads_generated_synthetic_statement():
    raw = generate_statement(BusinessRhythm(months=3), months=3, seed=7)
    txns = read_statement(raw)
    assert len(txns) > 0
    assert all(t.amount > 0 and t.direction in {"CR", "DR"} for t in txns)
    assert txns == sorted(txns, key=lambda t: t.date)


def test_pdf_statement_still_parses():
    if not SAMPLE_PDF.exists():
        pytest.skip("sample PDF not present")
    txns = read_pdf_statement(SAMPLE_PDF.read_bytes())
    assert len(txns) > 500
    assert {t.direction for t in txns} == {"CR", "DR"}


# ----------------------------------------- synthetic SBI / HDFC / ICICI styles
def test_sbi_style_synthetic_csv_with_preamble_and_footer():
    # Assumed synthetic SBI-style export (not an official verified template).
    csv_text = (
        "Account Name,DEMO TAILORS\n"
        "Address,Example Road, Demo Town\n"
        "Account Number,0000000001234\n"
        "Branch Name,Demo Market Branch\n"
        "Account Type,Savings\n"
        "Statement Period,01 Apr 2026 to 30 Apr 2026\n"
        "\n"
        "Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"
        "02 Apr 2026,01 Apr 2026,\"BY TRANSFER-UPI/CR/100001/ANITA SHARMA, BILL 4\",, ,\"1,25,000.00\",\"1,50,000.00\"\n"
        "05-Apr-2026,05-Apr-2026,ATM WDL DEMO CASH,,\"5,000.00\",,\n"
        "10 Apr 2026,10 Apr 2026,NEFT/CR/998877/DEMO BUYER,,-,\"2,500.00\",\"1,47,500.00\"\n"
        "\n"
        "*** This is a computer generated statement ***\n"
    )
    txns = read_statement(csv_text.encode("utf-8"))
    assert len(txns) == 3
    # Must prefer Txn Date (2026-04-02) over Value Date (2026-04-01).
    assert txns[0].date == date(2026, 4, 2)
    assert txns[0].amount == 125000.0 and txns[0].direction == "CR"
    assert txns[0].mode == "UPI"
    assert "BILL 4" in txns[0].description
    # Branch Name must never leak into counterparty.
    assert all("Demo Market Branch" not in t.counterparty for t in txns)
    # Blank balance cell must be None, not 0.0.
    assert txns[1].date == date(2026, 4, 5)
    assert txns[1].amount == 5000.0 and txns[1].direction == "DR"
    assert txns[1].balance is None
    assert txns[2].mode == "NEFT" and txns[2].amount == 2500.0


def test_hdfc_style_synthetic_csv_with_preamble_and_trailing_column():
    # Assumed synthetic HDFC-style export (not an official verified template).
    csv_text = (
        "Account Statement - Demo Co-op (Fictional)\n"
        "Period : 01/04/2026 To 30/04/2026\n"
        "\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance,\n"
        "01/04/2026,\"UPI-DEMO CUSTOMER, SHOP-demo@oksbi\",123456,02/04/2026,,\"3,450.50\",\"23,450.50\",\n"
        "04/04/2026,IMPS-DEMO SUPPLIER,654321,04/04/2026,\"1,200.00\",,\"22,250.50\",\n"
        "06/04/2026,CHQ RETURN INSUFFICIENT FUNDS,000012,06/04/2026,500.00,,\"21,750.50\",\n"
        "\n"
        "STATEMENT SUMMARY :- Opening Balance 20,000.00\n"
    )
    txns = read_statement(csv_text.encode("utf-8"))
    assert [t.date for t in txns] == [date(2026, 4, 1), date(2026, 4, 4), date(2026, 4, 6)]
    assert [t.direction for t in txns] == ["CR", "DR", "DR"]
    assert [t.amount for t in txns] == [3450.50, 1200.0, 500.0]
    assert [t.balance for t in txns] == [23450.50, 22250.50, 21750.50]
    assert [t.mode for t in txns] == ["UPI", "IMPS", "CHEQUE"]
    assert txns[0].counterparty == "Demo Customer, Shop"
    assert txns[1].counterparty == "Demo Supplier"
    assert build_profile(txns).bounced_count == 1


def test_icici_style_synthetic_csv_with_currency_and_value_date_first():
    # Assumed synthetic ICICI-style export (not an official verified template).
    csv_text = (
        "DETAILED STATEMENT (SYNTHETIC)\n"
        "Account Number: 000000009999\n"
        "Branch Name: Demo Central\n"
        "Account Type: Current\n"
        "S No.,Value Date,Transaction Date,Cheque Number,Transaction Remarks,"
        "Withdrawal Amount (INR ),Deposit Amount (INR ),Balance (INR )\n"
        "0,01/04/2026,01/04/2026,-,Opening Balance,,,\"INR 40,000.00\"\n"
        "1,01/04/2026,03/04/2026,-,UPI/CR/555/MEENA DEVI/okaxis,,\"INR 8,900.00\",\"INR 48,900.00\"\n"
        "2,05/04/2026,06/04/2026,-,CASH DEP DEMO,,\"Rs. 2,000.00\",\"Rs. 50,900.00\"\n"
        "3,08/04/2026,09/04/2026,-,ATM CASH WDL,\"Rs. 1,500.00\",,\n"
        "Total,,,\"Rs. 1,500.00\",\"Rs. 10,900.00\",\n"
    )
    txns = read_statement(csv_text.encode("utf-8"))
    assert len(txns) == 3
    # Value Date precedes Transaction Date in header; Transaction Date must still win.
    assert [t.date for t in txns] == [date(2026, 4, 3), date(2026, 4, 6), date(2026, 4, 9)]
    assert [t.amount for t in txns] == [8900.0, 2000.0, 1500.0]
    assert [t.direction for t in txns] == ["CR", "CR", "DR"]
    assert txns[2].balance is None
    # Account Type must not confuse direction; Branch Name must not become counterparty.
    assert all(t.counterparty != "Demo Central" for t in txns)


def test_utf8_bom_and_cp1252_decoding():
    utf8_bom = (
        "\ufeffDate,Description,Debit,Credit,Balance\n"
        "01-04-2026,UPI/CR/1/RAVI KUMAR,,1000.00,5000.00\n"
    ).encode("utf-8")
    bom_txns = read_statement(utf8_bom)
    assert bom_txns[0].amount == 1000.0
    assert bom_txns[0].description == "UPI/CR/1/RAVI KUMAR"

    # U+2013 encodes to byte 0x96 in cp1252 (invalid UTF-8 byte sequence).
    cp1252_data = (
        "Date,Description,Debit,Credit,Balance\n"
        "01-04-2026,UPI \u2013 DEMO PAYER,,2500.00,7500.00\n"
    ).encode("cp1252")
    txns = read_statement(cp1252_data)
    assert len(txns) == 1 and txns[0].amount == 2500.0 and txns[0].direction == "CR"
    assert txns[0].description == "UPI \u2013 DEMO PAYER"


def test_multiline_quoted_narration_and_unsorted_input():
    csv_text = (
        "Date,Narration,Debit,Credit,Balance\n"
        "05/04/2026,\"UPI/CR/2/SECOND\nLINE TWO\",,200.00,1200.00\n"
        "01/04/2026,UPI/CR/1/FIRST A,,100.00,1000.00\n"
        "01/04/2026,UPI/DR/1/FIRST B,50.00,,950.00\n"
    )
    txns = read_statement(csv_text.encode("utf-8"))
    assert [(t.date, t.amount, t.direction) for t in txns] == [
        (date(2026, 4, 1), 100.0, "CR"),
        (date(2026, 4, 1), 50.0, "DR"),
        (date(2026, 4, 5), 200.0, "CR"),
    ]
    assert "LINE TWO" in txns[2].description


def test_header_detection_at_scan_boundary():
    preamble = "\n".join(f"Metadata line {i}" for i in range(49)) + "\n"
    csv_at_50 = (
        preamble
        + "Date,Narration,Debit,Credit,Balance\n"
        + "01/04/2026,DEMO,,500.00,1500.00\n"
    )
    assert read_statement(csv_at_50.encode("utf-8"))[0].amount == 500.0

    csv_at_51 = "Extra line\n" + csv_at_50
    with pytest.raises(ValueError, match="date and a description"):
        read_statement(csv_at_51.encode("utf-8"))


# ------------------------------------------- header matching & date precedence
def test_falls_back_to_value_date_when_no_txn_date():
    csv_bytes = (
        b"Value Date,Particulars,Dr,Cr,Balance\n"
        b"12/04/2026,UPI/CR/1/DEMO,,750.00,1750.00\n"
    )
    txns = read_statement(csv_bytes)
    assert txns[0].date == date(2026, 4, 12)
    assert txns[0].direction == "CR" and txns[0].amount == 750.0


def test_iso_dates_are_not_day_month_swapped():
    csv_bytes = (
        b"date,description,amount,type\n"
        b"2026-04-01,UPI/CR/1/FIRST,100.00,CR\n"
        b"2026.04.01,UPI/CR/2/DOTTED,120.00,CR\n"
        b"2026/04/01,UPI/CR/3/SLASH,130.00,CR\n"
        b"2026-10-05,UPI/DR/4/SECOND,50.00,DR\n"
    )
    txns = read_statement(csv_bytes)
    assert [t.date for t in txns] == [
        date(2026, 4, 1),
        date(2026, 4, 1),
        date(2026, 4, 1),
        date(2026, 10, 5),
    ]


@pytest.mark.parametrize("raw_date, expected", [
    ("01/04/2026", date(2026, 4, 1)),
    ("01-04-2026", date(2026, 4, 1)),
    ("01.04.2026", date(2026, 4, 1)),
    ("01/04/26", date(2026, 4, 1)),
    ("01-Apr-2026", date(2026, 4, 1)),
    ("1 Apr 26", date(2026, 4, 1)),
    ("2026-04-01", date(2026, 4, 1)),
    ("2026.04.01", date(2026, 4, 1)),
])
def test_supported_date_formats(raw_date, expected):
    csv_bytes = f"Date,Narration,Amount,Type\n{raw_date},DEMO,100,CR\n".encode()
    assert read_statement(csv_bytes)[0].date == expected


def test_prefers_closing_balance_over_opening_and_available_balance():
    csv_bytes = (
        b"Date,Narration,Opening Balance,Debit,Credit,Closing Balance,Available Balance\n"
        b"01/04/2026,DEMO,1000.00,,500.00,1500.00,1400.00\n"
    )
    assert read_statement(csv_bytes)[0].balance == 1500.0

    avail_only = (
        b"Date,Narration,Debit,Credit,Available Balance\n"
        b"01/04/2026,DEMO,,500.00,1400.00\n"
    )
    assert read_statement(avail_only)[0].balance == 1400.0


@pytest.mark.parametrize("header, expected_bal, expected_party, expected_mode", [
    ("Txn. Dt.,Transaction Particular,Debit (Dr),Credit (Cr),Account Balance,Payee Name,Payment Channel",
     1500.0, "Ravi", "IMPS"),
    ("Date,Narration,Withdrawal (Dr),Deposit (Cr),Net Balance,Payer Name,Mode",
     1500.0, "Ravi", "IMPS"),
    ("Date,Narration,Withdrawal (Dr),Deposit (Cr),Ledger Balance,Counterparty Name,Channel",
     1500.0, "Ravi", "IMPS"),
])
def test_extended_bank_header_aliases(header, expected_bal, expected_party, expected_mode):
    csv_bytes = f"{header}\n01/04/2026,DEMO,,500.00,{expected_bal},{expected_party},{expected_mode}\n".encode()
    txn = read_statement(csv_bytes)[0]
    assert (txn.date, txn.amount, txn.direction, txn.balance, txn.counterparty, txn.mode) == (
        date(2026, 4, 1), 500.0, "CR", expected_bal, expected_party, expected_mode,
    )


@pytest.mark.parametrize("amount_header", ["Amount in INR", "Amount in Rs", "Amount (INR)"])
def test_amount_currency_suffix_headers(amount_header):
    csv_bytes = f"Date,Narration,{amount_header},Type\n01/04/2026,DEMO,250.00,CR\n".encode()
    txn = read_statement(csv_bytes)[0]
    assert txn.amount == 250.0 and txn.direction == "CR"


def test_duplicate_optional_party_and_mode_columns_are_deterministic():
    csv_bytes = (
        b"Date,Narration,Amount,Type,Merchant,Payee,Channel,Mode\n"
        b"01/04/2026,DEMO,100,CR,Shop X,Ravi Kumar,WEB,UPI\n"
    )
    txn = read_statement(csv_bytes)[0]
    # Payee beats Merchant; Mode beats Channel.
    assert txn.counterparty == "Ravi Kumar"
    assert txn.mode == "UPI"

    tie_party = (
        b"Date,Narration,Amount,Type,Payee,Payer\n"
        b"01/04/2026,DEMO,100,CR,First Party,Second Party\n"
    )
    assert read_statement(tie_party)[0].counterparty == "First Party"


def test_blank_mode_and_party_fall_back_to_narration():
    csv_bytes = (
        b"Date,Narration,Amount,Type,Mode,Counterparty\n"
        b"01/04/2026,UPI/CR/123456/RAVI KUMAR/okaxis,100,CR,,\n"
        b"02/04/2026,NEFT/DR/789/DEMO SUPPLIER,50,DR,nan,none\n"
    )
    txns = read_statement(csv_bytes)
    assert [(t.mode, t.counterparty) for t in txns] == [
        ("UPI", "Ravi Kumar"),
        ("NEFT", "Demo Supplier"),
    ]


def test_ambiguous_duplicate_columns_raise_value_error():
    csv_bytes = (
        b"Date,Narration,Debit,Withdrawal,Balance\n"
        b"01/04/2026,DEMO,100,,900\n"
    )
    with pytest.raises(ValueError, match="Ambiguous debit columns"):
        read_statement(csv_bytes)

    dup_amount = (
        b"Date,Description,Amount,Txn Amount\n"
        b"01/04/2026,DEMO,100,100\n"
    )
    with pytest.raises(ValueError, match="Ambiguous amount columns"):
        read_statement(dup_amount)


# -------------------------------------------- summary & footer row handling
def test_skips_dated_summary_rows_without_dropping_real_transactions():
    csv_bytes = (
        b"Date,Narration,Debit,Credit,Balance\n"
        b"01/04/2026,Opening Balance,,,1000.00\n"
        b"02/04/2026,UPI/CR/1/TOTAL MART,,500.00,1500.00\n"
        b"03/04/2026,NEFT/DR/2/SUMMARY SOLUTIONS,200.00,,1300.00\n"
        b"30/04/2026,Total,200.00,500.00,\n"
        b"30/04/2026,Grand Total,200.00,,\n"
        b"30/04/2026,Statement Summary,,500.00,\n"
        b"30/04/2026,Carried Forward Balance,,,1300.00\n"
        b"30/04/2026,Closing Balance,,,1300.00\n"
    )
    txns = read_statement(csv_bytes)
    assert [(t.date, t.description, t.amount, t.direction) for t in txns] == [
        (date(2026, 4, 2), "UPI/CR/1/TOTAL MART", 500.0, "CR"),
        (date(2026, 4, 3), "NEFT/DR/2/SUMMARY SOLUTIONS", 200.0, "DR"),
    ]


# -------------------------------------------- amounts & direction precedence
@pytest.mark.parametrize("raw_amt, expected_amt, expected_dir", [
    ("1,234.00", 1234.0, "CR"),
    ("1,23,456.78", 123456.78, "CR"),
    ("₹1,234.00", 1234.0, "CR"),
    ("Rs. 1,234.50", 1234.5, "CR"),
    ("INR 1,234.00", 1234.0, "CR"),
    ("1,234.00 Dr", 1234.0, "DR"),
    ("1,234.00 Cr", 1234.0, "CR"),
    ("1234.00CR", 1234.0, "CR"),
    ("Dr 1,234.00", 1234.0, "DR"),
    ("Cr. Rs. 500.00", 500.0, "CR"),
    ("(1,234.00)", 1234.0, "DR"),
    ("(₹1,234.00)", 1234.0, "DR"),
    ("-1,234.00", 1234.0, "DR"),
    ("1,234.00-", 1234.0, "DR"),
    ("\u22121,234.00", 1234.0, "DR"),
    ("1\xa0234.00\xa0Dr", 1234.0, "DR"),
    ("(1,234.00) Dr", 1234.0, "DR"),
])
def test_single_amount_formats(raw_amt, expected_amt, expected_dir):
    csv_text = f'Date,Narration,Amount\n01/04/2026,DEMO,"{raw_amt}"\n'
    txns = read_statement(csv_text.encode("utf-8"))
    assert txns[0].amount == expected_amt
    assert txns[0].direction == expected_dir


def test_separate_debit_credit_negative_and_explicit_reversals():
    csv_text = (
        "Date,Narration,Debit,Credit,Balance\n"
        "01/04/2026,SIGNED WITHDRAWAL,-500.00,,\n"
        "02/04/2026,PAREN WITHDRAWAL,(250.00),,\n"
        "03/04/2026,DEBIT REVERSAL,300.00 Cr,,\n"
        "04/04/2026,CREDIT REVERSAL,,150.00 Dr,\n"
        "05/04/2026,ZERO ROW,0.00,0.00,1000.00\n"
    )
    txns = read_statement(csv_text.encode("utf-8"))
    assert [(t.amount, t.direction) for t in txns] == [
        (500.0, "DR"),
        (250.0, "DR"),
        (300.0, "CR"),
        (150.0, "DR"),
    ]


def test_incomplete_debit_credit_pair_with_generic_amount():
    # Uses generic Amount when direction is unambiguous.
    csv_bytes = (
        b"Date,Narration,Debit,Amount\n"
        b"01/04/2026,EXPLICIT CR,,100.00 Cr\n"
        b"02/04/2026,NEGATIVE DR,,-50.00\n"
        b"03/04/2026,DEBIT ONLY,25.00,\n"
    )
    txns = read_statement(csv_bytes)
    assert [(t.amount, t.direction) for t in txns] == [
        (100.0, "CR"),
        (50.0, "DR"),
        (25.0, "DR"),
    ]

    with_type = (
        b"Date,Narration,Debit,Amount,Type\n"
        b"01/04/2026,TYPED CR,,100.00,CR\n"
    )
    assert [(t.amount, t.direction) for t in read_statement(with_type)] == [(100.0, "CR")]

    # Unsigned Amount with no type or marker cannot be safely guessed.
    ambiguous = (
        b"Date,Narration,Debit,Amount\n"
        b"01/04/2026,AMBIGUOUS,,100.00\n"
    )
    with pytest.raises(ValueError, match="Cannot safely determine direction"):
        read_statement(ambiguous)

    conflicting = (
        b"Date,Narration,Debit,Amount\n"
        b"01/04/2026,MISMATCH,100.00,200.00 Cr\n"
    )
    with pytest.raises(ValueError, match="Conflicting debit and amount"):
        read_statement(conflicting)


def test_balance_overdraft_conflict_and_malformed_values():
    overdraft = (
        b"Date,Narration,Debit,Credit,Balance\n"
        b"01/04/2026,OVERDRAFT,500.00,,500.00 Dr\n"
        b"02/04/2026,DEPOSIT,,1000.00,500.00 Cr\n"
    )
    assert [t.balance for t in read_statement(overdraft)] == [-500.0, 500.0]

    conflict = (
        b"Date,Narration,Debit,Credit,Balance\n"
        b"01/04/2026,DEMO,,100.00,-500.00 Cr\n"
    )
    with pytest.raises(ValueError, match="Conflicting negative sign and Cr marker in balance"):
        read_statement(conflict)

    malformed = (
        b"Date,Narration,Debit,Credit,Balance\n"
        b"01/04/2026,DEMO,,100.00,BAD_BAL\n"
    )
    with pytest.raises(ValueError, match="column 'Balance' \\(row 2\\)"):
        read_statement(malformed)


def test_rejects_both_debit_and_credit_nonzero():
    csv_bytes = (
        b"Date,Narration,Debit,Credit\n"
        b"01/04/2026,AMBIGUOUS,100.00,200.00\n"
    )
    with pytest.raises(ValueError, match="both debit and credit"):
        read_statement(csv_bytes)


def test_rejects_conflicting_direction_and_sign():
    # Single amount column: negative sign with explicit Cr marker.
    with pytest.raises(ValueError, match="Conflicting"):
        read_statement(b"Date,Narration,Amount\n01/04/2026,BAD,-100.00 Cr\n")

    # Amount + type column: type says CR but cell says Dr.
    with pytest.raises(ValueError, match="Conflicting direction"):
        read_statement(b"Date,Narration,Amount,Type\n01/04/2026,BAD,100.00 Dr,CR\n")

    # Amount + type column: type says CR but amount is negative.
    with pytest.raises(ValueError, match="Conflicting CR type"):
        read_statement(b"Date,Narration,Amount,Type\n01/04/2026,BAD,-100.00,CR\n")

    # Negative credit without explicit Dr/Cr marker is ambiguous.
    with pytest.raises(ValueError, match="negative amount in credit"):
        read_statement(b"Date,Narration,Debit,Credit\n01/04/2026,BAD,,-100.00\n")


def test_type_column_variants_and_unrecognized_type():
    csv_bytes = (
        b"Date,Narration,Amount,Dr/Cr\n"
        b"01/04/2026,A,100,Deposit\n"
        b"02/04/2026,B,50,Withdrawal\n"
        b"03/04/2026,C,75,C\n"
        b"04/04/2026,D,25,D\n"
    )
    assert [t.direction for t in read_statement(csv_bytes)] == ["CR", "DR", "CR", "DR"]

    bad_type = b"Date,Narration,Amount,Type\n01/04/2026,A,100,Savings\n"
    with pytest.raises(ValueError, match="Unrecognized transaction type"):
        read_statement(bad_type)


# -------------------------------------------- empty, missing & malformed rows
def test_missing_narration_is_empty_string_not_nan():
    csv_bytes = (
        b"Date,Narration,Debit,Credit,Balance\n"
        b"01/04/2026,,,500.00,\n"
        b"02/04/2026,nan,100.00,,\n"
    )
    txns = read_statement(csv_bytes)
    assert [t.description for t in txns] == ["", ""]
    assert all(t.balance is None for t in txns)


def test_empty_and_invalid_statements_raise_clear_errors():
    with pytest.raises(ValueError, match="empty"):
        read_statement(b"")
    with pytest.raises(ValueError, match="empty"):
        read_statement(b"   \n\n")
    with pytest.raises(ValueError, match="No transactions found"):
        read_statement(b"Date,Narration,Debit,Credit\n")
    with pytest.raises(ValueError, match="date and a description"):
        read_statement(b"hello,world\n1,2\n")
    with pytest.raises(ValueError, match="amount columns"):
        read_statement(b"Date,Narration,Balance\n01/04/2026,DEMO,1000\n")
    with pytest.raises(ValueError, match="row 2"):
        read_statement(b"Date,Narration,Amount\n01/04/2026,DEMO,NOT_A_NUMBER\n")
    with pytest.raises(ValueError, match="Conflicting direction"):
        read_statement(b"Date,Narration,Amount\n01/04/2026,DEMO,Dr 100 Cr\n")


# ------------------------------------------------- API and CLI integration
def test_cli_and_router_accept_synthetic_bank_csv(tmp_path):
    csv_text = (
        "Account Statement (Synthetic)\n"
        "Txn Date,Value Date,Description,Debit,Credit,Balance\n"
        "01/04/2026,01/04/2026,UPI/CR/1/CUSTOMER A,,5000.00,15000.00\n"
        "05/04/2026,05/04/2026,UPI/DR/2/SUPPLIER,2000.00,,13000.00\n"
    )
    path = tmp_path / "sbi_synthetic.csv"
    path.write_text(csv_text, encoding="utf-8")

    txns = read_statement_file(path.name, path.read_bytes())
    assert len(txns) == 2

    out = io.StringIO()
    code = cli.main(
        ["check", "--trade", "tailor", "--amount", "100000", "--existing", "--age", "34",
         "--no-default", "--statement", str(path), "--json"],
        out=out,
    )
    assert code == 0 and '"profile"' in out.getvalue()


# ------------------------------------------------- upstream statement helpers
@pytest.mark.parametrize(
    "narration, expected",
    [
        ("UPI/CR/123/RAVI KUMAR/okaxis", "UPI"),
        ("NEFT-CR-123456-SAMPLE PAYER-BANKREF", "NEFT"),
        ("IMPS-CR-123456-TEST CUSTOMER-BANKREF", "IMPS"),
        ("BY CASH DEP", "CASH"),
        ("ATM WDL", "ATM"),
        ("CHQ CLG", "CHEQUE"),
        ("unknown transaction 123", "OTHER"),
    ],
)
def test_detect_mode_classifies_bank_narrations(narration, expected):
    assert detect_mode(narration) == expected


@pytest.mark.parametrize(
    "narration, expected",
    [
        ("UPI/CR/123/RAVI KUMAR/okaxis", "Ravi Kumar"),
        ("NEFT-CR-123456-SAMPLE PAYER-BANKREF", "Sample Payer"),
        ("IMPS-CR-123456-TEST CUSTOMER-BANKREF", "Test Customer"),
    ],
)
def test_counterparty_from_narration_skips_payment_markers(narration, expected):
    assert _counterparty_from_narration(narration) == expected
