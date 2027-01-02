import pytest

from credsbanking.statement import _counterparty_from_narration, detect_mode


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
