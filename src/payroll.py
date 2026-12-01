"""Payroll calculation, column schema, currency formatting, and number-to-words helpers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

CURRENCY_CONFIGS: dict[str, dict[str, str]] = {
    "INR": {
        "code": "INR",
        "symbol": "₹",
        "pdf_fallback_symbol": "Rs.",
        "major_unit": "Rupees",
        "minor_unit": "Paise",
        "grouping": "indian",
        "display_name": "Indian Rupees",
        "short_label": "INR",
    },
    "USD": {
        "code": "USD",
        "symbol": "$",
        "pdf_fallback_symbol": "$",
        "major_unit": "Dollars",
        "minor_unit": "Cents",
        "grouping": "international",
        "display_name": "US Dollars",
        "short_label": "USD",
    },
    "EUR": {
        "code": "EUR",
        "symbol": "€",
        "pdf_fallback_symbol": "EUR ",
        "major_unit": "Euros",
        "minor_unit": "Cents",
        "grouping": "international",
        "display_name": "Euros",
        "short_label": "Euro",
    },
    "GBP": {
        "code": "GBP",
        "symbol": "£",
        "pdf_fallback_symbol": "GBP ",
        "major_unit": "Pounds",
        "minor_unit": "Pence",
        "grouping": "international",
        "display_name": "British Pounds",
        "short_label": "GBP",
    },
    "AED": {
        "code": "AED",
        "symbol": "AED ",
        "pdf_fallback_symbol": "AED ",
        "major_unit": "Dirhams",
        "minor_unit": "Fils",
        "grouping": "international",
        "display_name": "UAE Dirhams",
        "short_label": "AED",
    },
}

DEFAULT_EARNING_COLUMNS: list[str] = [
    "Basic Salary",
    "House Rent Allowance (HRA)",
    "Conveyance Allowance",
    "Medical Allowance",
    "Special Allowance",
    "Performance Bonus",
]

DEFAULT_DEDUCTION_COLUMNS: list[str] = [
    "Provident Fund (EPF)",
    "Professional Tax (PT)",
    "Income Tax (TDS)",
    "ESIC",
    "Loan / Advance Recovery",
]

DEFAULT_PROFILE_DISPLAY_COLUMNS: list[str] = [
    "Employee Name",
    "Designation",
    "Department",
    "Location",
    "Bank Name",
    "Bank Account No.",
    "IFSC Code",
    "PAN",
    "UAN / PF No.",
    "ESIC No.",
]

ALL_PROFILE_DISPLAY_COLUMNS: list[str] = list(DEFAULT_PROFILE_DISPLAY_COLUMNS) + [
    "Work Email",
    "Phone",
]

_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
]


def to_decimal(value: Any) -> Decimal:
    """Safely convert an amount value to a 2-decimal-place Decimal."""
    if value is None or value == "":
        return Decimal("0.00")
    try:
        dec = Decimal(str(value).replace(",", "").strip())
    except Exception:
        return Decimal("0.00")
    if not dec.is_finite() or dec < Decimal("0"):
        return Decimal("0.00")
    return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_indian_number(amount: float | Decimal | int) -> str:
    """Format a numeric value using Indian comma grouping (e.g. 12,34,567.89)."""
    dec = to_decimal(amount)
    int_part, frac_part = f"{dec:.2f}".split(".")
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last_three = int_part[-3:]
        remaining = int_part[:-3]
        pairs = []
        while len(remaining) > 2:
            pairs.append(remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            pairs.append(remaining)
        grouped = ",".join(reversed(pairs)) + "," + last_three
    return f"{grouped}.{frac_part}"


def format_currency(
    amount: float | Decimal | int,
    currency_code: str = "INR",
    use_pdf_safe_symbol: bool = False,
) -> str:
    """Format a monetary amount with the configured currency symbol and grouping."""
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["INR"])
    symbol = cfg["pdf_fallback_symbol"] if use_pdf_safe_symbol else cfg["symbol"]
    if cfg["grouping"] == "indian":
        formatted_num = format_indian_number(amount)
    else:
        dec = to_decimal(amount)
        formatted_num = f"{dec:,.2f}"
    return f"{symbol}{formatted_num}"


def _two_digits_to_words(n: int) -> str:
    if n == 0:
        return ""
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return f"{_TENS[tens]} {_ONES[ones]}".strip()


def _three_digits_to_words(n: int) -> str:
    hundreds, rem = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} Hundred")
    if rem:
        parts.append(_two_digits_to_words(rem))
    return " ".join(parts).strip()


def _integer_to_indian_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    crores, n = divmod(n, 10_000_000)
    if crores:
        parts.append(f"{_integer_to_indian_words(crores)} Crore")
    lakhs, n = divmod(n, 100_000)
    if lakhs:
        parts.append(f"{_two_digits_to_words(lakhs)} Lakh")
    thousands, n = divmod(n, 1_000)
    if thousands:
        parts.append(f"{_two_digits_to_words(thousands)} Thousand")
    if n:
        parts.append(_three_digits_to_words(n))
    return " ".join(parts).strip()


def _integer_to_international_words(n: int) -> str:
    if n == 0:
        return "Zero"
    scales = [(1_000_000_000, "Billion"), (1_000_000, "Million"), (1_000, "Thousand"), (1, "")]
    parts = []
    for divisor, label in scales:
        chunk, n = divmod(n, divisor)
        if chunk:
            chunk_words = _three_digits_to_words(chunk)
            parts.append(f"{chunk_words} {label}".strip())
    return " ".join(parts).strip()


def amount_to_words(amount: float | Decimal | int, currency_code: str = "INR") -> str:
    """Convert a monetary amount into formal corporate words (e.g. Rupees ... Only)."""
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["INR"])
    dec = to_decimal(amount)
    whole = int(dec)
    fraction = int((dec - whole) * 100)

    if cfg["grouping"] == "indian":
        whole_words = _integer_to_indian_words(whole)
        minor_words = _two_digits_to_words(fraction)
    else:
        whole_words = _integer_to_international_words(whole)
        minor_words = _two_digits_to_words(fraction)

    result = f"{cfg['major_unit']} {whole_words}"
    if fraction > 0:
        result += f" and {minor_words} {cfg['minor_unit']}"
    return f"{result} Only"


def mask_sensitive_value(value: str, visible_tail: int = 4) -> str:
    """Mask bank account or ID numbers except the last few characters."""
    cleaned = (value or "").strip()
    if not cleaned:
        return "-"
    if len(cleaned) <= visible_tail:
        return cleaned
    return ("X" * (len(cleaned) - visible_tail)) + cleaned[-visible_tail:]


@dataclass
class PayslipCalculation:
    """Calculated salary slip summary."""

    earnings: dict[str, float]
    deductions: dict[str, float]
    gross_earnings: float
    total_deductions: float
    net_pay: float
    net_pay_words: str


def calculate_payslip(
    earnings: dict[str, Any],
    deductions: dict[str, Any],
    currency_code: str = "INR",
    total_days: int = 30,
    paid_days: float = 30.0,
    prorate_earnings: bool = False,
) -> PayslipCalculation:
    """Compute earnings, deductions, optional day-proration, and net pay."""
    ratio = Decimal("1")
    if prorate_earnings and total_days > 0:
        clamped_paid = max(0.0, min(float(paid_days), float(total_days)))
        ratio = Decimal(str(clamped_paid)) / Decimal(str(total_days))

    computed_earnings: dict[str, float] = {}
    gross = Decimal("0.00")
    for label, raw_val in earnings.items():
        base_dec = to_decimal(raw_val)
        final_dec = (base_dec * ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        computed_earnings[label] = float(final_dec)
        gross += final_dec

    computed_deductions: dict[str, float] = {}
    total_ded = Decimal("0.00")
    for label, raw_val in deductions.items():
        ded_dec = to_decimal(raw_val)
        computed_deductions[label] = float(ded_dec)
        total_ded += ded_dec

    net = max(Decimal("0.00"), gross - total_ded).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return PayslipCalculation(
        earnings=computed_earnings,
        deductions=computed_deductions,
        gross_earnings=float(gross),
        total_deductions=float(total_ded),
        net_pay=float(net),
        net_pay_words=amount_to_words(net, currency_code=currency_code),
    )


def format_invoice_number(amount: float | Decimal | int, with_symbol: bool = False, currency_code: str = "EUR", use_pdf_safe_symbol: bool = False) -> str:
    """Format invoice amounts cleanly (e.g. 3000 when whole, 3000.50 when fractional)."""
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["EUR"])
    dec = to_decimal(amount)
    if dec == dec.to_integral_value():
        num_str = str(int(dec))
    else:
        num_str = f"{dec:.2f}"
    if not with_symbol:
        return num_str
    symbol = cfg["pdf_fallback_symbol"] if use_pdf_safe_symbol else cfg["symbol"]
    return f"{symbol}{num_str}"


def invoice_amount_to_words(amount: float | Decimal | int, currency_code: str = "EUR") -> str:
    """Convert an invoice total into clean words (e.g. Three Thousand Euros Only)."""
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["EUR"])
    dec = to_decimal(amount)
    whole = int(dec)
    fraction = int((dec - whole) * 100)
    if cfg["grouping"] == "indian":
        whole_words = _integer_to_indian_words(whole)
    else:
        whole_words = _integer_to_international_words(whole)

    unit = cfg["major_unit"]
    if whole == 1 and unit.endswith("s"):
        unit = unit[:-1]
    result = f"{whole_words} {unit}".strip()
    if fraction > 0:
        minor = cfg["minor_unit"]
        if fraction == 1 and minor.endswith("s"):
            minor = minor[:-1]
        result += f" and {_two_digits_to_words(fraction)} {minor}"
    return f"{result} Only"


@dataclass
class InvoiceCalculation:
    """Computed invoice line items, GST breakdown, and grand total."""

    items: list[dict[str, Any]]
    taxable_value: float
    cgst_rate: float
    sgst_rate: float
    igst_rate: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_amount_due: float
    total_words: str


def calculate_invoice(
    items: list[dict[str, Any]],
    *,
    cgst_rate: float = 0.0,
    sgst_rate: float = 0.0,
    igst_rate: float = 0.0,
    currency_code: str = "EUR",
    words_override: str = "",
) -> InvoiceCalculation:
    """Compute invoice taxable value, GST components, and total amount due."""
    normalized_items: list[dict[str, Any]] = []
    taxable = Decimal("0.00")
    for idx, row in enumerate(items, start=1):
        desc = str(row.get("description") or "").strip()
        sac = str(row.get("sac") or "").strip()
        amt_dec = to_decimal(row.get("amount", 0))
        if not desc and amt_dec == Decimal("0.00"):
            continue
        normalized_items.append(
            {
                "sno": len(normalized_items) + 1,
                "description": desc or f"Service Item {idx}",
                "sac": sac,
                "amount": float(amt_dec),
            }
        )
        taxable += amt_dec

    def _tax_amt(rate: float) -> Decimal:
        r = max(Decimal("0.00"), to_decimal(rate))
        return (taxable * r / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    cgst_dec = _tax_amt(cgst_rate)
    sgst_dec = _tax_amt(sgst_rate)
    igst_dec = _tax_amt(igst_rate)
    total_dec = (taxable + cgst_dec + sgst_dec + igst_dec).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    cleaned_override = (words_override or "").strip()
    total_words = cleaned_override or invoice_amount_to_words(total_dec, currency_code=currency_code)

    return InvoiceCalculation(
        items=normalized_items,
        taxable_value=float(taxable),
        cgst_rate=float(to_decimal(cgst_rate)),
        sgst_rate=float(to_decimal(sgst_rate)),
        igst_rate=float(to_decimal(igst_rate)),
        cgst_amount=float(cgst_dec),
        sgst_amount=float(sgst_dec),
        igst_amount=float(igst_dec),
        total_amount_due=float(total_dec),
        total_words=total_words,
    )
