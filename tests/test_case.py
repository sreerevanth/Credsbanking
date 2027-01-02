"""Tests for building loan packages."""

from pathlib import Path

from credsbanking import case
from credsbanking.models import Applicant
from credsbanking.statement import read_statement

ROOT = Path(__file__).resolve().parent.parent
SUNITA = ROOT / "data" / "sample_statement_sunita.csv"


def test_sample_statement_is_not_counted_as_a_held_document():
    applicant = Applicant(trade="tailor", sector="manufacturing", loan_amount=300000,
                          is_new_unit=False, age=34)
    txns = read_statement(SUNITA)
    documents = {"aadhaar", "bank_statement"}

    sample = case.build_package(applicant, txns, documents, statement_is_sample=True)
    without = case.build_package(applicant, txns, {"aadhaar"}, statement_is_sample=True)
    not_sample = case.build_package(applicant, txns, documents, statement_is_sample=False)

    assert sample.have == {"aadhaar"}
    assert sample.checklist == without.checklist
    assert sample.checklist != not_sample.checklist
    assert documents == {"aadhaar", "bank_statement"}  # the caller's set is unchanged


def test_exports_never_claim_verification():
    import json

    applicant = Applicant(trade="tailor", sector="manufacturing", loan_amount=300000,
                          is_new_unit=False, age=34)
    txns = read_statement(SUNITA)

    uploaded = case.build_package(applicant, txns)
    sample = case.build_package(applicant, txns, statement_is_sample=True)

    assert "not verified" in uploaded.draft_md
    assert "from bank statement" not in uploaded.draft_md
    assert json.loads(uploaded.file_json)["statement_provenance"] == "unverified"
    assert json.loads(sample.file_json)["statement_provenance"] == "sample"
