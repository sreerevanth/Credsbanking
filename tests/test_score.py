"""Unit tests for loan calculations and Indian currency formatting."""
import pytest

from credsbanking.score import _inr, emi


@pytest.mark.parametrize(
    "principal, annual_rate_pct, months, expected",
    [
        # Zero interest rate: equal split in paise
        (100000, 0, 10, 1000000),
        (50000, 0, 5, 1000000),
        (1200, 0, 12, 10000),

        # Non-positive principal
        (0, 10, 12, 0),
        (-10000, 12, 12, 0),
        (-1, 0, 6, 0),

        # Non-positive tenure
        (100000, 10, 0, 0),
        (50000, 8, -6, 0),
        (10000, 0, -1, 0),

        # Both non-positive
        (0, 0, 0, 0),
        (-50000, 10, -12, 0),
    ],
)
def test_emi_special_cases(principal, annual_rate_pct, months, expected):
    """Test EMI edge cases with integer paise output."""
    assert emi(principal, annual_rate_pct, months) == expected



def test_emi_bank_calculator_benchmark():
    """Verify EMI against standard bank loan calculations in whole paise."""

    # ₹1,00,000 at 12% for 12 months
    assert emi(100000, 12, 12) == 888488

    # ₹50,000 at 5% for 18 months
    assert emi(50000, 5, 18) == 288903

    # ₹3,00,000 at 9% for 36 months
    assert emi(300000, 9, 36) == 953992

@pytest.mark.parametrize(
    "amount, expected",
    [
        (0, "₹0"),
        (5, "₹5"),
        (99, "₹99"),
        (100, "₹100"),
        (999, "₹999"),
        (1000, "₹1,000"),
        (10000, "₹10,000"),
        (100000, "₹1,00,000"),        # 1 Lakh
        (1234567, "₹12,34,567"),
        (10000000, "₹1,00,00,000"),    # 1 Crore
        (-500, "-₹500"),
        (-100000, "-₹1,00,000"),
        (-1234567, "-₹12,34,567"),
    ],
)
def test_inr_formatting_edge_cases(amount, expected):
    """Verify Indian currency grouping format for single, multi-lakh, crore and negative values."""
    assert _inr(amount) == expected
