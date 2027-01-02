"""Synthetic OpenAPI request and response examples (Sunita Tailoring Works)."""

from __future__ import annotations

import json
from pathlib import Path

SAMPLE_STATEMENT_CSV = (
    "date,description,debit,credit,balance\n"
    "05-10-2026,UPI/Boutique Order,,18500.0,42500.0\n"
    "12-10-2026,NEFT/Fabric Supplier,7200.0,,35300.0\n"
    "06-11-2026,UPI/School Uniforms,,24000.0,59300.0\n"
    "18-11-2026,UPI/Shop Rent,4500.0,,54800.0\n"
    "08-12-2026,UPI/Festive Stitching,,29500.0,84300.0\n"
    "20-12-2026,NEFT/Thread & Trim,6800.0,,77500.0\n"
)

SUNITA_APPLICANT: dict = {
    "business_name": "Sunita Tailoring Works",
    "owner_name": "Sunita",
    "trade": "tailor",
    "sector": "manufacturing",
    "enterprise_size": "micro",
    "is_new_unit": False,
    "years_in_business": None,
    "loan_amount": 300000,
    "loan_purpose": "",
    "age": 34,
    "has_default": False,
    "udyam_registered": False,
    "prior_tarun_repaid": None,
    "vishwakarma_trained": None,
    "prior_scheme_loan": False,
    "gender": "female",
    "social_category": "obc",
    "area": "urban",
    "district": "Bhilwara",
    "state": "Rajasthan",
}

SUNITA_TRANSACTIONS: list[dict] = [
    {
        "date": "2026-10-05",
        "description": "UPI/Boutique Order",
        "amount": 18500.0,
        "direction": "CR",
        "mode": "UPI",
        "counterparty": "Meera Boutique",
        "balance": 42500.0,
    },
    {
        "date": "2026-10-12",
        "description": "NEFT/Fabric Supplier",
        "amount": 7200.0,
        "direction": "DR",
        "mode": "NEFT",
        "counterparty": "Jaipur Textiles",
        "balance": 35300.0,
    },
    {
        "date": "2026-11-06",
        "description": "UPI/School Uniforms",
        "amount": 24000.0,
        "direction": "CR",
        "mode": "UPI",
        "counterparty": "Vidya Mandir",
        "balance": 59300.0,
    },
    {
        "date": "2026-11-18",
        "description": "UPI/Shop Rent",
        "amount": 4500.0,
        "direction": "DR",
        "mode": "UPI",
        "counterparty": "Ramesh Kumar",
        "balance": 54800.0,
    },
    {
        "date": "2026-12-08",
        "description": "UPI/Festive Stitching",
        "amount": 29500.0,
        "direction": "CR",
        "mode": "UPI",
        "counterparty": "Walk-in Sales",
        "balance": 84300.0,
    },
    {
        "date": "2026-12-20",
        "description": "NEFT/Thread & Trim",
        "amount": 6800.0,
        "direction": "DR",
        "mode": "NEFT",
        "counterparty": "Bhilwara Traders",
        "balance": 77500.0,
    },
]

ELIGIBILITY_REQUEST_EXAMPLE: dict = {
    "applicant": SUNITA_APPLICANT,
    "lang": "en",
}

ANALYZE_REQUEST_EXAMPLE: dict = {
    "applicant": SUNITA_APPLICANT,
    "transactions": SUNITA_TRANSACTIONS,
    "lang": "en",
}

SUBMIT_REQUEST_EXAMPLE: dict = {
    "applicant": SUNITA_APPLICANT,
    "transactions": SUNITA_TRANSACTIONS,
    "documents_have": ["aadhaar", "pan", "bank_statement"],
    "owner_approved": True,
    "statement_is_sample": False,
}

STATUS_UPDATE_EXAMPLE: dict = {
    "status": "under_review",
    "note": "Initial documents verified; sent for branch appraisal.",
}

RESPONSE_EXAMPLES: dict = json.loads(
    (Path(__file__).with_name("api_examples.json")).read_text(encoding="utf-8")
)
