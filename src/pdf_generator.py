"""Redrafted corporate salary slip PDF builder (fpdf2 + AES-256 pypdf) and live HTML preview."""

from __future__ import annotations

import base64
import html
import io
from pathlib import Path
from typing import Any

from fpdf import FPDF
from PIL import Image

from src.payroll import PayslipCalculation, format_currency, mask_sensitive_value
from src.security import protect_pdf_bytes

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
REGULAR_FONT_PATH = FONTS_DIR / "DejaVuSans.ttf"
BOLD_FONT_PATH = FONTS_DIR / "DejaVuSans-Bold.ttf"


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (15, 61, 110)) -> tuple[int, int, int]:
    """Convert #RRGGBB string into an RGB tuple."""
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return fallback


def _tint_rgb(rgb: tuple[int, int, int], factor: float = 0.92) -> tuple[int, int, int]:
    """Blend an RGB color toward white by factor (0=original, 1=white)."""
    return tuple(int(c + (255 - c) * factor) for c in rgb)  # type: ignore[return-value]


def _decode_image_stream(b64_data: str) -> io.BytesIO | None:
    """Decode base64 image string and normalize to PNG BytesIO for FPDF."""
    if not b64_data:
        return None
    try:
        raw = base64.b64decode(b64_data)
        with Image.open(io.BytesIO(raw)) as img:
            converted = img.convert("RGBA") if img.mode in ("P", "LA") else img
            out = io.BytesIO()
            converted.save(out, format="PNG")
            out.seek(0)
            return out
    except Exception:
        return None


def build_profile_field_pairs(
    employee: dict[str, Any],
    selected_columns: list[str],
    *,
    mask_account: bool = False,
) -> list[tuple[str, str]]:
    """Build ordered (label, value) pairs for the employee summary grid."""
    account_val = str(employee.get("bank_account") or "").strip()
    if mask_account and account_val:
        account_display = mask_sensitive_value(account_val, visible_tail=4)
    else:
        account_display = account_val or "-"

    field_map: dict[str, str] = {
        "Employee Name": str(employee.get("full_name") or "-"),
        "Designation": str(employee.get("designation") or "-"),
        "Department": str(employee.get("department") or "-"),
        "Location": str(employee.get("location") or "-"),
        "Bank Name": str(employee.get("bank_name") or "-"),
        "Bank Account No.": account_display,
        "IFSC Code": str(employee.get("ifsc_code") or "-"),
        "PAN": str(employee.get("pan") or "-"),
        "UAN / PF No.": str(employee.get("uan_pf") or "-"),
        "ESIC No.": str(employee.get("esic_no") or "-"),
        "Work Email": str(employee.get("email") or "-"),
        "Phone": str(employee.get("phone") or "-"),
    }

    pairs: list[tuple[str, str]] = []
    for col in selected_columns:
        if col in field_map:
            pairs.append((col, field_map[col]))
    if not pairs:
        pairs = [("Employee Name", field_map["Employee Name"]), ("Designation", field_map["Designation"])]
    return pairs


def _truncate_text(pdf: FPDF, text: str, max_width: float) -> str:
    """Truncate text cleanly with ellipsis if wider than max_width."""
    cleaned = str(text or "")
    if pdf.get_string_width(cleaned) <= max_width:
        return cleaned
    ellipsis = "..."
    avail = max(4.0, max_width - pdf.get_string_width(ellipsis))
    out = cleaned
    while out and pdf.get_string_width(out) > avail:
        out = out[:-1]
    return out + ellipsis


def _clean_signatory_title(company: dict[str, Any]) -> str:
    """Return signatory title excluding deprecated HR & Payroll default phrase."""
    title = str(company.get("signatory_title") or "").strip()
    if title.lower() in {"head - human resources & payroll", "hr & payroll"}:
        return ""
    return title


def _build_company_subline(company: dict[str, Any]) -> str:
    """Build concise corporate contact & registration metadata line."""
    parts = []
    phone = str(company.get("phone") or "").strip()
    email = str(company.get("company_email") or "").strip()
    website = str(company.get("website") or "").strip()
    if phone:
        parts.append(phone)
    if email:
        parts.append(email)
    if website:
        parts.append(website)
    return "  |  ".join(parts)


def build_corporate_payslip_pdf(
    *,
    company: dict[str, Any],
    employee: dict[str, Any],
    calc: PayslipCalculation,
    pay_period: str,
    pay_date: str,
    payslip_ref: str = "",
    payment_mode: str = "NEFT / Direct Bank Transfer",
    remarks: str = "",
    mask_account: bool = False,
    pdf_password: str = "",
) -> bytes:
    """Render a clean, modern executive single-page A4 salary slip PDF (no reference number)."""
    del payslip_ref  # Never printed on salary slip output
    currency_code = str(company.get("currency_code") or "INR")
    accent_rgb = _hex_to_rgb(str(company.get("accent_color") or "#0F3D6E"))
    soft_accent = _tint_rgb(accent_rgb, 0.92)
    label_bg = (241, 245, 249)
    light_stripe = (248, 250, 252)
    border_rgb = (203, 213, 225)
    dark_text = (15, 23, 42)
    muted_text = (71, 85, 105)

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    has_unicode_font = REGULAR_FONT_PATH.exists() and BOLD_FONT_PATH.exists()
    if has_unicode_font:
        pdf.add_font("CorpSans", "", str(REGULAR_FONT_PATH))
        pdf.add_font("CorpSans", "B", str(BOLD_FONT_PATH))
        font_family = "CorpSans"
        pdf_safe_symbol = False
    else:
        font_family = "Helvetica"
        pdf_safe_symbol = True

    margin = 14.0
    content_w = 210.0 - 2 * margin  # 182mm

    # Top sleek corporate accent ribbon
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(0, 0, 210.0, 4.5, style="F")

    y = 13.0
    logo_stream = _decode_image_stream(str(company.get("logo_b64") or ""))
    text_x = margin
    if logo_stream is not None:
        pdf.image(logo_stream, x=margin, y=y, h=15)
        text_x = margin + 20.0

    badge_w = 56.0
    left_w = (margin + content_w) - text_x - badge_w - 6.0

    comp_name = str(company.get("company_name") or "AIVEDIX PRIVATE LIMITED").upper()
    pdf.set_xy(text_x, y)
    pdf.set_font(font_family, "B", 14.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(left_w, 6.2, _truncate_text(pdf, comp_name, left_w))

    cur_ly = y + 6.6
    address = str(company.get("address") or "").strip()
    if address:
        pdf.set_xy(text_x, cur_ly)
        pdf.set_font(font_family, "", 8.2)
        pdf.set_text_color(*muted_text)
        pdf.multi_cell(left_w, 4.0, address)
        cur_ly = pdf.get_y() + 0.5

    contact_line = _build_company_subline(company)
    if contact_line:
        pdf.set_xy(text_x, cur_ly)
        pdf.set_font(font_family, "", 7.8)
        pdf.set_text_color(*muted_text)
        pdf.cell(left_w, 4.0, _truncate_text(pdf, contact_line, left_w))
        cur_ly += 4.2

    reg_parts = []
    if company.get("cin"):
        reg_parts.append(f"CIN: {company['cin']}")
    if company.get("gstin"):
        reg_parts.append(f"GSTIN: {company['gstin']}")
    elif company.get("cin_gst") and not company.get("cin"):
        reg_parts.append(str(company["cin_gst"]))
    if reg_parts:
        pdf.set_xy(text_x, cur_ly)
        pdf.set_font(font_family, "B", 7.6)
        pdf.set_text_color(*dark_text)
        pdf.cell(left_w, 4.0, _truncate_text(pdf, "  |  ".join(reg_parts), left_w))
        cur_ly += 4.2

    # Right Salary Slip Summary Badge (NO reference number)
    badge_x = margin + content_w - badge_w
    badge_h = 20.5
    pdf.set_fill_color(*soft_accent)
    pdf.set_draw_color(*accent_rgb)
    pdf.set_line_width(0.35)
    pdf.rect(badge_x, y, badge_w, badge_h, style="DF")

    pdf.set_xy(badge_x, y + 2.4)
    pdf.set_font(font_family, "B", 11.0)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(badge_w, 5.2, "SALARY SLIP", align="C")

    pdf.set_xy(badge_x, y + 8.6)
    pdf.set_font(font_family, "B", 8.8)
    pdf.set_text_color(*dark_text)
    pdf.cell(badge_w, 4.6, _truncate_text(pdf, pay_period.upper(), badge_w - 4), align="C")

    pdf.set_xy(badge_x, y + 14.0)
    pdf.set_font(font_family, "", 7.8)
    pdf.set_text_color(*muted_text)
    pdf.cell(badge_w, 4.2, _truncate_text(pdf, f"Pay Date: {pay_date}", badge_w - 4), align="C")

    # Clean horizontal letterhead rule
    y = max(cur_ly, y + badge_h) + 4.5
    pdf.set_draw_color(*accent_rgb)
    pdf.set_line_width(0.55)
    pdf.line(margin, y, margin + content_w, y)
    y += 7.0

    # Section 1: Employee & Payment Details Grid
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(margin, y, 2.2, 5.2, style="F")
    pdf.set_xy(margin + 4.0, y)
    pdf.set_font(font_family, "B", 9.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(content_w - 4.0, 5.2, "EMPLOYEE & BANKING INFORMATION")
    y += 7.0

    selected_cols = list(company.get("profile_columns") or [])
    pairs = build_profile_field_pairs(employee, selected_cols, mask_account=mask_account)
    if len(pairs) % 2 == 1:
        pairs.append(("", ""))

    col_lbl_w = 34.0
    col_val_w = (content_w - 2 * col_lbl_w) / 2.0  # 57mm each
    row_h = 6.8
    pdf.set_draw_color(*border_rgb)
    pdf.set_line_width(0.24)

    for idx in range(0, len(pairs), 2):
        left_lbl, left_val = pairs[idx]
        right_lbl, right_val = pairs[idx + 1]
        is_alt = (idx // 2) % 2 == 1
        val_fill = light_stripe if is_alt else (255, 255, 255)

        x = margin
        for lbl, val in ((left_lbl, left_val), (right_lbl, right_val)):
            pdf.set_fill_color(*label_bg)
            pdf.set_xy(x, y)
            pdf.set_font(font_family, "B", 7.9)
            pdf.set_text_color(*muted_text)
            pdf.cell(col_lbl_w, row_h, f"  {_truncate_text(pdf, lbl, col_lbl_w - 3)}" if lbl else "", border=1, fill=True)

            pdf.set_fill_color(*val_fill)
            pdf.set_xy(x + col_lbl_w, y)
            pdf.set_font(font_family, "", 8.2)
            pdf.set_text_color(*dark_text)
            pdf.cell(col_val_w, row_h, f"  {_truncate_text(pdf, val, col_val_w - 3)}" if lbl else "", border=1, fill=True)
            x += col_lbl_w + col_val_w
        y += row_h

    y += 7.5

    # Section 2: Earnings & Deductions Ledger
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(margin, y, 2.2, 5.2, style="F")
    pdf.set_xy(margin + 4.0, y)
    pdf.set_font(font_family, "B", 9.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(content_w - 4.0, 5.2, "COMPENSATION BREAKDOWN")
    y += 7.0

    half_w = content_w / 2.0  # 91mm
    desc_w = 59.0
    amt_w = half_w - desc_w  # 32mm

    pdf.set_fill_color(*accent_rgb)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 8.5)
    pdf.set_xy(margin, y)
    pdf.cell(desc_w, 7.4, "  EARNINGS", border=1, fill=True)
    pdf.cell(amt_w, 7.4, "AMOUNT  ", border=1, fill=True, align="R")
    pdf.cell(desc_w, 7.4, "  DEDUCTIONS", border=1, fill=True)
    pdf.cell(amt_w, 7.4, "AMOUNT  ", border=1, fill=True, align="R")
    y += 7.4

    earning_items = list(calc.earnings.items())
    deduction_items = list(calc.deductions.items())
    max_rows = max(len(earning_items), len(deduction_items), 1)
    comp_row_h = 6.8

    for i in range(max_rows):
        if y + comp_row_h > 258.0:
            pdf.add_page()
            pdf.set_fill_color(*accent_rgb)
            pdf.rect(0, 0, 210.0, 4.5, style="F")
            y = 14.0
            pdf.set_fill_color(*accent_rgb)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font(font_family, "B", 8.5)
            pdf.set_xy(margin, y)
            pdf.cell(desc_w, 7.4, "  EARNINGS", border=1, fill=True)
            pdf.cell(amt_w, 7.4, "AMOUNT  ", border=1, fill=True, align="R")
            pdf.cell(desc_w, 7.4, "  DEDUCTIONS", border=1, fill=True)
            pdf.cell(amt_w, 7.4, "AMOUNT  ", border=1, fill=True, align="R")
            y += 7.4

        row_fill = light_stripe if i % 2 == 1 else (255, 255, 255)
        pdf.set_fill_color(*row_fill)
        pdf.set_text_color(*dark_text)
        pdf.set_font(font_family, "", 8.3)
        pdf.set_xy(margin, y)

        if i < len(earning_items):
            e_name, e_val = earning_items[i]
            e_amt_str = format_currency(e_val, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
            pdf.cell(desc_w, comp_row_h, f"  {_truncate_text(pdf, e_name, desc_w - 4)}", border=1, fill=True)
            pdf.cell(amt_w, comp_row_h, f"{e_amt_str}  ", border=1, fill=True, align="R")
        else:
            pdf.cell(desc_w, comp_row_h, "", border=1, fill=True)
            pdf.cell(amt_w, comp_row_h, "", border=1, fill=True)

        if i < len(deduction_items):
            d_name, d_val = deduction_items[i]
            d_amt_str = format_currency(d_val, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
            pdf.cell(desc_w, comp_row_h, f"  {_truncate_text(pdf, d_name, desc_w - 4)}", border=1, fill=True)
            pdf.cell(amt_w, comp_row_h, f"{d_amt_str}  ", border=1, fill=True, align="R")
        else:
            pdf.cell(desc_w, comp_row_h, "", border=1, fill=True)
            pdf.cell(amt_w, comp_row_h, "", border=1, fill=True)
        y += comp_row_h

    # Totals Row
    gross_str = format_currency(calc.gross_earnings, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
    ded_str = format_currency(calc.total_deductions, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
    pdf.set_fill_color(*soft_accent)
    pdf.set_text_color(*accent_rgb)
    pdf.set_font(font_family, "B", 8.8)
    pdf.set_xy(margin, y)
    pdf.cell(desc_w, 7.6, "  Total Earnings (A)", border=1, fill=True)
    pdf.cell(amt_w, 7.6, f"{gross_str}  ", border=1, fill=True, align="R")
    pdf.cell(desc_w, 7.6, "  Total Deductions (B)", border=1, fill=True)
    pdf.cell(amt_w, 7.6, f"{ded_str}  ", border=1, fill=True, align="R")
    y += 12.5

    # Section 3: Executive Net Pay Summary Card
    if y + 32.0 > 268.0:
        pdf.add_page()
        pdf.set_fill_color(*accent_rgb)
        pdf.rect(0, 0, 210.0, 4.5, style="F")
        y = 16.0
    net_str = format_currency(calc.net_pay, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
    net_box_h = 24.0
    pdf.set_fill_color(*soft_accent)
    pdf.set_draw_color(*border_rgb)
    pdf.set_line_width(0.3)
    pdf.rect(margin, y, content_w, net_box_h, style="DF")

    # Left bold accent stripe on Net Pay Card
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(margin, y, 2.5, net_box_h, style="F")

    pdf.set_xy(margin + 6, y + 3.0)
    pdf.set_font(font_family, "B", 9.0)
    pdf.set_text_color(*muted_text)
    pdf.cell(85, 5.5, "NET SALARY PAYABLE (A - B)")

    pdf.set_xy(margin + 92, y + 2.5)
    pdf.set_font(font_family, "B", 14.5)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(content_w - 97, 6.8, net_str, align="R")

    pdf.set_xy(margin + 6, y + 10.2)
    pdf.set_font(font_family, "B", 8.1)
    pdf.set_text_color(*dark_text)
    pdf.cell(30, 4.5, "In Words:")
    pdf.set_font(font_family, "", 8.1)
    pdf.multi_cell(content_w - 40, 4.5, calc.net_pay_words)

    pdf.set_xy(margin + 6, y + 17.5)
    pdf.set_font(font_family, "", 7.8)
    pdf.set_text_color(*muted_text)
    pdf.cell(content_w - 10, 4.2, f"Payment Mode: {payment_mode}")
    y += net_box_h + 6.0

    # Optional Remarks Box
    cleaned_remarks = (remarks or "").strip()
    if cleaned_remarks:
        pdf.set_draw_color(*border_rgb)
        pdf.set_fill_color(*light_stripe)
        pdf.set_xy(margin, y)
        pdf.set_font(font_family, "B", 7.8)
        pdf.set_text_color(*muted_text)
        pdf.cell(content_w, 5.2, "  REMARKS", border="LTR", fill=True)
        pdf.set_xy(margin, y + 5.2)
        pdf.set_font(font_family, "", 8.0)
        pdf.set_text_color(*dark_text)
        pdf.multi_cell(content_w, 4.6, f"  {cleaned_remarks}", border="LBR", fill=True)
        y = pdf.get_y() + 5.0

    # Clean Footer & Optional Signatory
    if y + 30.0 > 276.0:
        pdf.add_page()
        pdf.set_fill_color(*accent_rgb)
        pdf.rect(0, 0, 210.0, 4.5, style="F")
        y = 16.0
    footer_y = max(y + 6.0, 248.0)
    sig_stream = _decode_image_stream(str(company.get("signature_b64") or ""))
    sig_name = str(company.get("signatory_name") or "").strip()
    sig_title = _clean_signatory_title(company)

    if sig_stream is not None or sig_name:
        sig_x = margin + content_w - 58.0
        if sig_stream is not None:
            pdf.image(sig_stream, x=sig_x + 12, y=footer_y - 3.0, h=11)
            sig_text_y = footer_y + 9.0
        else:
            sig_text_y = footer_y + 6.5

        pdf.set_draw_color(*border_rgb)
        pdf.line(sig_x, sig_text_y, margin + content_w, sig_text_y)
        if sig_name:
            pdf.set_xy(sig_x, sig_text_y + 1.4)
            pdf.set_font(font_family, "B", 8.2)
            pdf.set_text_color(*dark_text)
            pdf.cell(58, 4.2, _truncate_text(pdf, sig_name, 58), align="C")
        if sig_title:
            pdf.set_xy(sig_x, sig_text_y + 5.6)
            pdf.set_font(font_family, "", 7.4)
            pdf.set_text_color(*muted_text)
            pdf.cell(58, 3.8, _truncate_text(pdf, sig_title, 58), align="C")

    footer_note = str(company.get("footer_note") or "").strip()
    pdf.set_xy(margin, footer_y + 2.5)
    pdf.set_font(font_family, "", 7.6)
    pdf.set_text_color(*muted_text)
    pdf.multi_cell(content_w - 68.0, 4.0, footer_note)

    # Bottom clean confidentiality bar (no reference number or timestamp)
    pdf.set_fill_color(*label_bg)
    pdf.rect(0, 281.0, 210.0, 16.0, style="F")
    pdf.set_xy(margin, 284.0)
    pdf.set_font(font_family, "B", 7.3)
    pdf.set_text_color(*muted_text)
    pdf.cell(content_w, 4.2, "CONFIDENTIAL PAYROLL STATEMENT", align="C")

    raw_pdf = bytes(pdf.output())
    if pdf_password:
        return protect_pdf_bytes(raw_pdf, user_password=pdf_password)
    return raw_pdf


def render_payslip_html(
    *,
    company: dict[str, Any],
    employee: dict[str, Any],
    calc: PayslipCalculation,
    pay_period: str,
    pay_date: str,
    payslip_ref: str = "",
    payment_mode: str = "NEFT / Direct Bank Transfer",
    remarks: str = "",
    mask_account: bool = False,
) -> str:
    """Render an HTML corporate payslip preview matching the redrafted PDF layout."""
    del payslip_ref
    currency_code = str(company.get("currency_code") or "INR")
    accent = str(company.get("accent_color") or "#0F3D6E")
    if not accent.startswith("#") or len(accent) != 7:
        accent = "#0F3D6E"

    logo_b64 = str(company.get("logo_b64") or "")
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" style="height:52px;max-width:130px;object-fit:contain;margin-right:16px;" />'
        if logo_b64
        else ""
    )

    pairs = build_profile_field_pairs(
        employee,
        list(company.get("profile_columns") or []),
        mask_account=mask_account,
    )
    if len(pairs) % 2 == 1:
        pairs.append(("", ""))

    info_rows_html = []
    for i in range(0, len(pairs), 2):
        l_lbl, l_val = pairs[i]
        r_lbl, r_val = pairs[i + 1]
        bg_val = "#f8fafc" if (i // 2) % 2 == 1 else "#ffffff"
        info_rows_html.append(
            f"<tr>"
            f"<td style='background:#f1f5f9;color:#475569;font-weight:600;padding:7px 10px;border:1px solid #cbd5e1;width:19%;'>{html.escape(l_lbl)}</td>"
            f"<td style='background:{bg_val};padding:7px 10px;border:1px solid #cbd5e1;width:31%;'>{html.escape(l_val)}</td>"
            f"<td style='background:#f1f5f9;color:#475569;font-weight:600;padding:7px 10px;border:1px solid #cbd5e1;width:19%;'>{html.escape(r_lbl)}</td>"
            f"<td style='background:{bg_val};padding:7px 10px;border:1px solid #cbd5e1;width:31%;'>{html.escape(r_val)}</td>"
            f"</tr>"
        )

    earnings = list(calc.earnings.items())
    deductions = list(calc.deductions.items())
    max_len = max(len(earnings), len(deductions), 1)
    comp_rows_html = []
    for i in range(max_len):
        bg = "#f8fafc" if i % 2 == 1 else "#ffffff"
        if i < len(earnings):
            e_n, e_v = earnings[i]
            e_cells = (
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'>{html.escape(e_n)}</td>"
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};text-align:right;font-variant-numeric:tabular-nums;'>{html.escape(format_currency(e_v, currency_code))}</td>"
            )
        else:
            e_cells = (
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
            )

        if i < len(deductions):
            d_n, d_v = deductions[i]
            d_cells = (
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'>{html.escape(d_n)}</td>"
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};text-align:right;font-variant-numeric:tabular-nums;'>{html.escape(format_currency(d_v, currency_code))}</td>"
            )
        else:
            d_cells = (
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
                f"<td style='padding:7px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
            )
        comp_rows_html.append(f"<tr>{e_cells}{d_cells}</tr>")

    gross_fmt = format_currency(calc.gross_earnings, currency_code)
    ded_fmt = format_currency(calc.total_deductions, currency_code)
    net_fmt = format_currency(calc.net_pay, currency_code)

    reg_bits = []
    if company.get("cin"):
        reg_bits.append(f"CIN: {html.escape(str(company['cin']))}")
    if company.get("gstin"):
        reg_bits.append(f"GSTIN: {html.escape(str(company['gstin']))}")
    elif company.get("cin_gst") and not company.get("cin"):
        reg_bits.append(html.escape(str(company["cin_gst"])))
    reg_html = f"<div style='font-size:11px;color:#0f172a;font-weight:700;margin-top:3px;'>{' | '.join(reg_bits)}</div>" if reg_bits else ""
    contact_sub = _build_company_subline(company)
    contact_html = f"<div style='font-size:11.5px;color:#475569;margin-top:2px;'>{html.escape(contact_sub)}</div>" if contact_sub else ""

    remarks_html = (
        f"<div style='margin-top:12px;padding:8px 12px;border:1px solid #cbd5e1;background:#f8fafc;border-radius:4px;font-size:12px;'>"
        f"<strong>Remarks:</strong> {html.escape(remarks.strip())}</div>"
        if remarks and remarks.strip()
        else ""
    )

    sig_b64 = str(company.get("signature_b64") or "")
    sig_name = str(company.get("signatory_name") or "").strip()
    sig_title = _clean_signatory_title(company)
    sig_img = (
        f'<img src="data:image/png;base64,{sig_b64}" style="height:36px;object-fit:contain;margin-bottom:4px;" /><br/>'
        if sig_b64
        else ""
    )
    sig_block = ""
    if sig_img or sig_name:
        title_div = f"<div>{html.escape(sig_title)}</div>" if sig_title else ""
        sig_block = (
            f"<div style='text-align:center;min-width:170px;'>"
            f"{sig_img}"
            f"<div style='border-top:1px solid #94a3b8;padding-top:4px;color:#0f172a;font-weight:700;'>{html.escape(sig_name)}</div>"
            f"{title_div}"
            f"</div>"
        )

    return f"""
    <div style="background:#ffffff;border:1px solid #cbd5e1;border-top:6px solid {accent};border-radius:8px;padding:24px 26px 18px 26px;color:#0f172a;font-family:Arial,Helvetica,sans-serif;box-shadow:0 4px 18px rgba(15,23,42,0.06);">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;padding-bottom:14px;border-bottom:2px solid {accent};margin-bottom:16px;">
        <div style="display:flex;align-items:flex-start;">
          {logo_html}
          <div>
            <div style="font-size:19px;font-weight:800;color:#0f172a;letter-spacing:0.2px;">{html.escape(str(company.get('company_name') or 'AIVEDIX PRIVATE LIMITED').upper())}</div>
            <div style="font-size:12px;color:#475569;margin-top:3px;">{html.escape(str(company.get('address') or ''))}</div>
            {contact_html}
            {reg_html}
          </div>
        </div>
        <div style="background:#eef4fb;border:1px solid {accent};border-radius:6px;padding:10px 18px;text-align:center;min-width:205px;">
          <div style="font-size:14px;font-weight:800;color:{accent};letter-spacing:0.6px;">SALARY SLIP</div>
          <div style="font-size:12.5px;font-weight:700;color:#0f172a;margin-top:3px;">{html.escape(pay_period.upper())}</div>
          <div style="font-size:11.5px;color:#475569;margin-top:4px;">Pay Date: {html.escape(pay_date)}</div>
        </div>
      </div>

      <div style="font-size:12px;font-weight:800;color:#0f172a;border-left:4px solid {accent};padding-left:8px;margin-bottom:8px;letter-spacing:0.3px;">
        EMPLOYEE &amp; BANKING INFORMATION
      </div>
      <table style="width:100%;border-collapse:collapse;font-size:12px;margin-bottom:18px;">
        {''.join(info_rows_html)}
      </table>

      <div style="font-size:12px;font-weight:800;color:#0f172a;border-left:4px solid {accent};padding-left:8px;margin-bottom:8px;letter-spacing:0.3px;">
        COMPENSATION BREAKDOWN
      </div>
      <table style="width:100%;border-collapse:collapse;font-size:12px;">
        <thead>
          <tr style="background:{accent};color:#ffffff;">
            <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:left;width:32%;">EARNINGS</th>
            <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;width:18%;">AMOUNT</th>
            <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:left;width:32%;">DEDUCTIONS</th>
            <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;width:18%;">AMOUNT</th>
          </tr>
        </thead>
        <tbody>
          {''.join(comp_rows_html)}
          <tr style="background:#eef4fb;color:{accent};font-weight:700;">
            <td style="padding:8px 10px;border:1px solid #cbd5e1;">Total Earnings (A)</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;">{html.escape(gross_fmt)}</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;">Total Deductions (B)</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;">{html.escape(ded_fmt)}</td>
          </tr>
        </tbody>
      </table>

      <div style="margin-top:16px;background:#eef4fb;border:1px solid #cbd5e1;border-left:5px solid {accent};border-radius:6px;padding:13px 18px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <span style="font-size:12.5px;font-weight:700;color:#475569;">NET SALARY PAYABLE (A - B)</span>
          <span style="font-size:21px;font-weight:800;color:{accent};">{html.escape(net_fmt)}</span>
        </div>
        <div style="font-size:12px;margin-top:6px;">
          <strong>In Words:</strong> {html.escape(calc.net_pay_words)}
        </div>
        <div style="font-size:11.5px;color:#475569;margin-top:4px;">
          Payment Mode: {html.escape(payment_mode)}
        </div>
      </div>

      {remarks_html}

      <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-top:22px;padding-top:12px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;gap:16px;flex-wrap:wrap;">
        <div style="max-width:65%;">{html.escape(str(company.get('footer_note') or ''))}</div>
        {sig_block}
      </div>
    </div>
    """
