"""Corporate-grade salary slip PDF builder (fpdf2 + AES-256 pypdf) and live HTML preview."""

from __future__ import annotations

import base64
import html
import io
from pathlib import Path
from typing import Any

from fpdf import FPDF
from PIL import Image

from src.payroll import PayslipCalculation, format_currency, mask_sensitive_value
from src.security import protect_pdf_bytes, utc_now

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


def _tint_rgb(rgb: tuple[int, int, int], factor: float = 0.90) -> tuple[int, int, int]:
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
    paid_days: float,
    total_days: int,
    lop_days: float,
    mask_account: bool = False,
) -> list[tuple[str, str]]:
    """Build ordered (label, value) pairs for the employee summary grid."""
    account_val = str(employee.get("bank_account") or "").strip()
    if mask_account and account_val:
        account_display = mask_sensitive_value(account_val, visible_tail=4)
    else:
        account_display = account_val or "-"

    field_map: dict[str, str] = {
        "Employee ID": str(employee.get("employee_code") or "-"),
        "Employee Name": str(employee.get("full_name") or "-"),
        "Designation": str(employee.get("designation") or "-"),
        "Department": str(employee.get("department") or "-"),
        "Date of Joining": str(employee.get("date_of_joining") or "-"),
        "Location": str(employee.get("location") or "-"),
        "Pay Days / LOP": f"{paid_days:g} / {total_days} (LOP: {lop_days:g})",
        "Bank Name": str(employee.get("bank_name") or "-"),
        "Bank Account No.": account_display,
        "IFSC Code": str(employee.get("ifsc_code") or "-"),
        "PAN": str(employee.get("pan") or "-"),
        "UAN / PF No.": str(employee.get("uan_pf") or "-"),
        "ESIC No.": str(employee.get("esic_no") or "-"),
        "Tax Regime": str(employee.get("tax_regime") or "-"),
        "Work Email": str(employee.get("email") or "-"),
        "Phone": str(employee.get("phone") or "-"),
    }

    pairs: list[tuple[str, str]] = []
    for col in selected_columns:
        if col in field_map:
            pairs.append((col, field_map[col]))
    if not pairs:
        pairs = [("Employee ID", field_map["Employee ID"]), ("Employee Name", field_map["Employee Name"])]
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


def build_corporate_payslip_pdf(
    *,
    company: dict[str, Any],
    employee: dict[str, Any],
    calc: PayslipCalculation,
    pay_period: str,
    payslip_ref: str,
    pay_date: str,
    payment_mode: str = "NEFT / Direct Bank Transfer",
    paid_days: float = 30.0,
    total_days: int = 30,
    lop_days: float = 0.0,
    remarks: str = "",
    mask_account: bool = False,
    pdf_password: str = "",
) -> bytes:
    """Render an MNC-grade single-page A4 salary slip PDF, optionally AES-256 encrypted."""
    currency_code = str(company.get("currency_code") or "INR")
    accent_rgb = _hex_to_rgb(str(company.get("accent_color") or "#0F3D6E"))
    soft_accent = _tint_rgb(accent_rgb, 0.90)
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

    margin = 12.0
    content_w = 210.0 - 2 * margin  # 186mm
    y = 12.0

    # Outer corporate page frame
    pdf.set_draw_color(*border_rgb)
    pdf.set_line_width(0.35)
    pdf.rect(margin - 2, 10, content_w + 4, 277)

    # Top accent bar
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(margin - 2, 10, content_w + 4, 3.2, style="F")
    y = 16.5

    # Company Header Block (Logo + Name/Address on left, Payslip Badge on right)
    logo_stream = _decode_image_stream(str(company.get("logo_b64") or ""))
    text_x = margin
    if logo_stream is not None:
        pdf.image(logo_stream, x=margin, y=y, h=16)
        text_x = margin + 22.0

    right_box_w = 56.0
    left_box_w = (margin + content_w) - text_x - right_box_w - 4.0

    pdf.set_xy(text_x, y)
    pdf.set_font(font_family, "B", 13.5)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(left_box_w, 6, _truncate_text(pdf, str(company.get("company_name") or "Corporate Payroll"), left_box_w))

    pdf.set_xy(text_x, y + 6.0)
    pdf.set_font(font_family, "", 8.2)
    pdf.set_text_color(*muted_text)
    tagline = str(company.get("tagline") or "").strip()
    if tagline:
        pdf.cell(left_box_w, 4.2, _truncate_text(pdf, tagline, left_box_w))
        addr_y = y + 10.5
    else:
        addr_y = y + 6.2

    address = str(company.get("address") or "").strip()
    if address:
        pdf.set_xy(text_x, addr_y)
        pdf.multi_cell(left_box_w, 3.8, address)

    reg_parts = []
    if company.get("cin_gst"):
        reg_parts.append(f"CIN/GST: {company['cin_gst']}")
    if company.get("tan_pan"):
        reg_parts.append(f"TAN/PAN: {company['tan_pan']}")
    if reg_parts:
        pdf.set_xy(text_x, max(pdf.get_y(), addr_y + 4.2))
        pdf.set_font(font_family, "", 7.5)
        pdf.cell(left_box_w, 3.8, _truncate_text(pdf, "  |  ".join(reg_parts), left_box_w))

    # Right Payslip Title Badge
    badge_x = margin + content_w - right_box_w
    pdf.set_fill_color(*soft_accent)
    pdf.set_draw_color(*accent_rgb)
    pdf.set_line_width(0.3)
    pdf.rect(badge_x, y, right_box_w, 21.5, style="DF")

    pdf.set_xy(badge_x, y + 1.8)
    pdf.set_font(font_family, "B", 10.5)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(right_box_w, 5, "SALARY SLIP", align="C")

    pdf.set_xy(badge_x, y + 7.2)
    pdf.set_font(font_family, "B", 8.5)
    pdf.set_text_color(*dark_text)
    pdf.cell(right_box_w, 4.5, _truncate_text(pdf, pay_period.upper(), right_box_w - 4), align="C")

    pdf.set_xy(badge_x + 2.5, y + 12.2)
    pdf.set_font(font_family, "", 7.5)
    pdf.set_text_color(*muted_text)
    pdf.cell(right_box_w - 5, 3.8, _truncate_text(pdf, f"Ref: {payslip_ref}", right_box_w - 5), align="C")
    pdf.set_xy(badge_x + 2.5, y + 16.2)
    pdf.cell(right_box_w - 5, 3.8, _truncate_text(pdf, f"Pay Date: {pay_date}", right_box_w - 5), align="C")

    y = max(pdf.get_y() + 5, y + 25.5)

    # Section 1: Employee & Statutory Summary Grid
    pdf.set_fill_color(*accent_rgb)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 8.5)
    pdf.set_xy(margin, y)
    pdf.cell(content_w, 6.2, "  EMPLOYEE & BANKING SUMMARY", fill=True)
    y += 6.2

    selected_cols = list(company.get("profile_columns") or [])
    pairs = build_profile_field_pairs(
        employee,
        selected_cols,
        paid_days=paid_days,
        total_days=total_days,
        lop_days=lop_days,
        mask_account=mask_account,
    )
    if len(pairs) % 2 == 1:
        pairs.append(("", ""))

    col_lbl_w = 34.0
    col_val_w = (content_w - 2 * col_lbl_w) / 2.0  # 59mm each
    row_h = 6.2
    pdf.set_draw_color(*border_rgb)
    pdf.set_line_width(0.22)

    for idx in range(0, len(pairs), 2):
        left_lbl, left_val = pairs[idx]
        right_lbl, right_val = pairs[idx + 1]
        is_alt = (idx // 2) % 2 == 1
        val_fill = light_stripe if is_alt else (255, 255, 255)

        x = margin
        for lbl, val in ((left_lbl, left_val), (right_lbl, right_val)):
            pdf.set_fill_color(*soft_accent)
            pdf.set_xy(x, y)
            pdf.set_font(font_family, "B", 7.8)
            pdf.set_text_color(*muted_text)
            pdf.cell(col_lbl_w, row_h, f" {_truncate_text(pdf, lbl, col_lbl_w - 2)}" if lbl else "", border=1, fill=True)

            pdf.set_fill_color(*val_fill)
            pdf.set_xy(x + col_lbl_w, y)
            pdf.set_font(font_family, "", 8.0)
            pdf.set_text_color(*dark_text)
            pdf.cell(col_val_w, row_h, f" {_truncate_text(pdf, val, col_val_w - 2)}" if lbl else "", border=1, fill=True)
            x += col_lbl_w + col_val_w
        y += row_h

    y += 5.0

    # Section 2: Side-by-Side Earnings & Deductions Table
    half_w = content_w / 2.0  # 93mm
    desc_w = 60.0
    amt_w = half_w - desc_w  # 33mm

    pdf.set_fill_color(*accent_rgb)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 8.5)
    pdf.set_xy(margin, y)
    pdf.cell(desc_w, 6.8, "  EARNINGS", border=1, fill=True)
    pdf.cell(amt_w, 6.8, "AMOUNT  ", border=1, fill=True, align="R")
    pdf.cell(desc_w, 6.8, "  DEDUCTIONS", border=1, fill=True)
    pdf.cell(amt_w, 6.8, "AMOUNT  ", border=1, fill=True, align="R")
    y += 6.8

    earning_items = list(calc.earnings.items())
    deduction_items = list(calc.deductions.items())
    max_rows = max(len(earning_items), len(deduction_items), 1)
    comp_row_h = 6.2

    for i in range(max_rows):
        row_fill = light_stripe if i % 2 == 1 else (255, 255, 255)
        pdf.set_fill_color(*row_fill)
        pdf.set_text_color(*dark_text)
        pdf.set_font(font_family, "", 8.2)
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
    pdf.set_font(font_family, "B", 8.6)
    pdf.set_xy(margin, y)
    pdf.cell(desc_w, 7.2, "  Gross Earnings (A)", border=1, fill=True)
    pdf.cell(amt_w, 7.2, f"{gross_str}  ", border=1, fill=True, align="R")
    pdf.cell(desc_w, 7.2, "  Total Deductions (B)", border=1, fill=True)
    pdf.cell(amt_w, 7.2, f"{ded_str}  ", border=1, fill=True, align="R")
    y += 11.5

    # Section 3: Net Payable Box
    net_str = format_currency(calc.net_pay, currency_code, use_pdf_safe_symbol=pdf_safe_symbol)
    pdf.set_fill_color(*soft_accent)
    pdf.set_draw_color(*accent_rgb)
    pdf.set_line_width(0.4)
    net_box_h = 22.0
    pdf.rect(margin, y, content_w, net_box_h, style="DF")

    pdf.set_xy(margin + 4, y + 2.8)
    pdf.set_font(font_family, "B", 9.0)
    pdf.set_text_color(*muted_text)
    pdf.cell(85, 5.5, "NET SALARY PAYABLE (A - B)")

    pdf.set_xy(margin + 90, y + 2.4)
    pdf.set_font(font_family, "B", 13.5)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(content_w - 94, 6.5, net_str, align="R")

    pdf.set_xy(margin + 4, y + 9.5)
    pdf.set_font(font_family, "B", 8.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(32, 4.5, "Amount in Words:")
    pdf.set_font(font_family, "", 8.0)
    pdf.multi_cell(content_w - 40, 4.5, calc.net_pay_words)

    pdf.set_xy(margin + 4, y + 16.0)
    pdf.set_font(font_family, "", 7.6)
    pdf.set_text_color(*muted_text)
    pdf.cell(content_w - 8, 4.2, f"Payment Mode: {payment_mode}")
    y += net_box_h + 5.0

    # Optional Remarks Box
    cleaned_remarks = (remarks or "").strip()
    if cleaned_remarks:
        pdf.set_draw_color(*border_rgb)
        pdf.set_fill_color(*light_stripe)
        pdf.set_xy(margin, y)
        pdf.set_font(font_family, "B", 7.8)
        pdf.set_text_color(*muted_text)
        pdf.cell(content_w, 5.2, "  REMARKS / PAYROLL NOTES", border="LTR", fill=True)
        pdf.set_xy(margin, y + 5.2)
        pdf.set_font(font_family, "", 7.8)
        pdf.set_text_color(*dark_text)
        pdf.multi_cell(content_w, 4.5, f"  {cleaned_remarks}", border="LBR", fill=True)
        y = pdf.get_y() + 5.0

    # Signatory & Disclaimer Footer anchored cleanly near bottom
    footer_y = max(y + 4.0, 245.0)
    sig_stream = _decode_image_stream(str(company.get("signature_b64") or ""))
    sig_x = margin + content_w - 58.0

    if sig_stream is not None:
        pdf.image(sig_stream, x=sig_x + 12, y=footer_y - 4.0, h=11)
        sig_text_y = footer_y + 8.0
    else:
        sig_text_y = footer_y + 6.0

    pdf.set_draw_color(*border_rgb)
    pdf.line(sig_x, sig_text_y, margin + content_w, sig_text_y)
    pdf.set_xy(sig_x, sig_text_y + 1.2)
    pdf.set_font(font_family, "B", 8.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(58, 4.2, _truncate_text(pdf, str(company.get("signatory_name") or "Authorized Signatory"), 58), align="C")
    pdf.set_xy(sig_x, sig_text_y + 5.2)
    pdf.set_font(font_family, "", 7.3)
    pdf.set_text_color(*muted_text)
    pdf.cell(58, 3.8, _truncate_text(pdf, str(company.get("signatory_title") or "HR & Payroll"), 58), align="C")

    # Left compliance disclaimer
    footer_note = str(company.get("footer_note") or "").strip()
    pdf.set_xy(margin, footer_y + 2.0)
    pdf.set_font(font_family, "", 7.5)
    pdf.set_text_color(*muted_text)
    pdf.multi_cell(content_w - 66.0, 3.8, footer_note)

    # Bottom bar
    pdf.set_xy(margin, 279.0)
    pdf.set_font(font_family, "", 7.0)
    pdf.set_text_color(*muted_text)
    timestamp_str = utc_now().strftime("%Y-%m-%d %H:%M UTC")
    pdf.cell(content_w / 2, 4, f"CONFIDENTIAL PAYROLL DOCUMENT  |  Ref: {payslip_ref}")
    pdf.cell(content_w / 2, 4, f"Generated: {timestamp_str}", align="R")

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
    payslip_ref: str,
    pay_date: str,
    payment_mode: str = "NEFT / Direct Bank Transfer",
    paid_days: float = 30.0,
    total_days: int = 30,
    lop_days: float = 0.0,
    remarks: str = "",
    mask_account: bool = False,
) -> str:
    """Render an HTML corporate payslip preview matching the PDF structure."""
    currency_code = str(company.get("currency_code") or "INR")
    accent = str(company.get("accent_color") or "#0F3D6E")
    if not accent.startswith("#") or len(accent) != 7:
        accent = "#0F3D6E"

    logo_b64 = str(company.get("logo_b64") or "")
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" style="height:54px;max-width:140px;object-fit:contain;margin-right:16px;" />'
        if logo_b64
        else ""
    )

    pairs = build_profile_field_pairs(
        employee,
        list(company.get("profile_columns") or []),
        paid_days=paid_days,
        total_days=total_days,
        lop_days=lop_days,
        mask_account=mask_account,
    )
    if len(pairs) % 2 == 1:
        pairs.append(("", ""))

    info_rows_html = []
    for i in range(0, len(pairs), 2):
        l_lbl, l_val = pairs[i]
        r_lbl, r_val = pairs[i + 1]
        info_rows_html.append(
            f"<tr>"
            f"<td style='background:#eef3f8;color:#475569;font-weight:600;padding:6px 8px;border:1px solid #cbd5e1;width:19%;'>{html.escape(l_lbl)}</td>"
            f"<td style='padding:6px 8px;border:1px solid #cbd5e1;width:31%;'>{html.escape(l_val)}</td>"
            f"<td style='background:#eef3f8;color:#475569;font-weight:600;padding:6px 8px;border:1px solid #cbd5e1;width:19%;'>{html.escape(r_lbl)}</td>"
            f"<td style='padding:6px 8px;border:1px solid #cbd5e1;width:31%;'>{html.escape(r_val)}</td>"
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
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'>{html.escape(e_n)}</td>"
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};text-align:right;font-variant-numeric:tabular-nums;'>{html.escape(format_currency(e_v, currency_code))}</td>"
            )
        else:
            e_cells = (
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
            )

        if i < len(deductions):
            d_n, d_v = deductions[i]
            d_cells = (
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'>{html.escape(d_n)}</td>"
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};text-align:right;font-variant-numeric:tabular-nums;'>{html.escape(format_currency(d_v, currency_code))}</td>"
            )
        else:
            d_cells = (
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
                f"<td style='padding:6px 10px;border:1px solid #cbd5e1;background:{bg};'></td>"
            )
        comp_rows_html.append(f"<tr>{e_cells}{d_cells}</tr>")

    gross_fmt = format_currency(calc.gross_earnings, currency_code)
    ded_fmt = format_currency(calc.total_deductions, currency_code)
    net_fmt = format_currency(calc.net_pay, currency_code)

    reg_bits = []
    if company.get("cin_gst"):
        reg_bits.append(f"CIN/GST: {html.escape(str(company['cin_gst']))}")
    if company.get("tan_pan"):
        reg_bits.append(f"TAN/PAN: {html.escape(str(company['tan_pan']))}")
    reg_html = f"<div style='font-size:11px;color:#64748b;margin-top:2px;'>{' | '.join(reg_bits)}</div>" if reg_bits else ""

    remarks_html = (
        f"<div style='margin-top:12px;padding:8px 10px;border:1px solid #cbd5e1;background:#f8fafc;font-size:12px;'>"
        f"<strong>Remarks:</strong> {html.escape(remarks.strip())}</div>"
        if remarks and remarks.strip()
        else ""
    )

    sig_b64 = str(company.get("signature_b64") or "")
    sig_img = (
        f'<img src="data:image/png;base64,{sig_b64}" style="height:36px;object-fit:contain;margin-bottom:4px;" /><br/>'
        if sig_b64
        else ""
    )

    return f"""
    <div style="background:#ffffff;border:1px solid #cbd5e1;border-top:6px solid {accent};border-radius:6px;padding:22px 24px;color:#0f172a;font-family:Arial,Helvetica,sans-serif;box-shadow:0 4px 16px rgba(15,23,42,0.06);">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;margin-bottom:16px;">
        <div style="display:flex;align-items:flex-start;">
          {logo_html}
          <div>
            <div style="font-size:20px;font-weight:700;color:{accent};">{html.escape(str(company.get('company_name') or 'Corporate Payroll'))}</div>
            <div style="font-size:12px;color:#475569;margin-top:2px;">{html.escape(str(company.get('tagline') or ''))}</div>
            <div style="font-size:12px;color:#475569;margin-top:2px;">{html.escape(str(company.get('address') or ''))}</div>
            {reg_html}
          </div>
        </div>
        <div style="background:#eef3f8;border:1px solid {accent};border-radius:4px;padding:10px 16px;text-align:center;min-width:210px;">
          <div style="font-size:14px;font-weight:700;color:{accent};letter-spacing:0.6px;">SALARY SLIP</div>
          <div style="font-size:12px;font-weight:700;color:#0f172a;margin-top:2px;">{html.escape(pay_period.upper())}</div>
          <div style="font-size:11px;color:#475569;margin-top:4px;">Ref: {html.escape(payslip_ref)}</div>
          <div style="font-size:11px;color:#475569;">Pay Date: {html.escape(pay_date)}</div>
        </div>
      </div>

      <div style="background:{accent};color:#ffffff;font-weight:700;font-size:12px;padding:6px 10px;letter-spacing:0.4px;">
        EMPLOYEE &amp; BANKING SUMMARY
      </div>
      <table style="width:100%;border-collapse:collapse;font-size:12px;margin-bottom:16px;">
        {''.join(info_rows_html)}
      </table>

      <table style="width:100%;border-collapse:collapse;font-size:12px;">
        <thead>
          <tr style="background:{accent};color:#ffffff;">
            <th style="padding:7px 10px;border:1px solid #cbd5e1;text-align:left;width:32%;">EARNINGS</th>
            <th style="padding:7px 10px;border:1px solid #cbd5e1;text-align:right;width:18%;">AMOUNT</th>
            <th style="padding:7px 10px;border:1px solid #cbd5e1;text-align:left;width:32%;">DEDUCTIONS</th>
            <th style="padding:7px 10px;border:1px solid #cbd5e1;text-align:right;width:18%;">AMOUNT</th>
          </tr>
        </thead>
        <tbody>
          {''.join(comp_rows_html)}
          <tr style="background:#eef3f8;color:{accent};font-weight:700;">
            <td style="padding:8px 10px;border:1px solid #cbd5e1;">Gross Earnings (A)</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;">{html.escape(gross_fmt)}</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;">Total Deductions (B)</td>
            <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:right;">{html.escape(ded_fmt)}</td>
          </tr>
        </tbody>
      </table>

      <div style="margin-top:14px;background:#eef3f8;border:1px solid {accent};border-radius:4px;padding:12px 16px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <span style="font-size:13px;font-weight:700;color:#475569;">NET SALARY PAYABLE (A - B)</span>
          <span style="font-size:20px;font-weight:800;color:{accent};">{html.escape(net_fmt)}</span>
        </div>
        <div style="font-size:12px;margin-top:6px;">
          <strong>Amount in Words:</strong> {html.escape(calc.net_pay_words)}
        </div>
        <div style="font-size:11px;color:#475569;margin-top:4px;">
          Payment Mode: {html.escape(payment_mode)}
        </div>
      </div>

      {remarks_html}

      <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-top:20px;padding-top:10px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;gap:16px;flex-wrap:wrap;">
        <div style="max-width:65%;">{html.escape(str(company.get('footer_note') or ''))}</div>
        <div style="text-align:center;min-width:170px;">
          {sig_img}
          <div style="border-top:1px solid #94a3b8;padding-top:4px;color:#0f172a;font-weight:700;">{html.escape(str(company.get('signatory_name') or 'Authorized Signatory'))}</div>
          <div>{html.escape(str(company.get('signatory_title') or 'HR & Payroll'))}</div>
        </div>
      </div>
    </div>
    """
