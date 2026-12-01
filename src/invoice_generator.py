"""Corporate Export/Tax Invoice PDF generator (fpdf2) and matching HTML preview."""

from __future__ import annotations

import html
from typing import Any

from fpdf import FPDF

from src.payroll import CURRENCY_CONFIGS, InvoiceCalculation, format_invoice_number
from src.pdf_generator import BOLD_FONT_PATH, REGULAR_FONT_PATH, _decode_image_stream
from src.security import protect_pdf_bytes


def _write_bold_prefix_line(
    pdf: FPDF,
    x: float,
    y: float,
    max_w: float,
    prefix: str,
    value: str,
    font_family: str,
    font_size: float = 8.4,
    line_h: float = 4.3,
) -> float:
    """Draw a line starting with a bold label followed by wrapped regular text. Returns next Y."""
    pdf.set_xy(x, y)
    pdf.set_font(font_family, "B", font_size)
    prefix_w = pdf.get_string_width(prefix) + 1.0
    pdf.cell(prefix_w, line_h, prefix)

    pdf.set_font(font_family, "", font_size)
    remaining_w = max(20.0, max_w - prefix_w)
    if pdf.get_string_width(value) <= remaining_w:
        pdf.cell(remaining_w, line_h, value)
        return y + line_h

    # Split first line segment so continuation wraps cleanly under x
    words = value.split(" ")
    first_line = ""
    rest_words: list[str] = []
    for i, w in enumerate(words):
        cand = f"{first_line} {w}".strip()
        if pdf.get_string_width(cand) <= remaining_w:
            first_line = cand
        else:
            rest_words = words[i:]
            break
    pdf.cell(remaining_w, line_h, first_line)
    next_y = y + line_h
    if rest_words:
        pdf.set_xy(x, next_y)
        pdf.multi_cell(max_w, line_h, " ".join(rest_words))
        next_y = pdf.get_y()
    return next_y


def build_export_invoice_pdf(
    *,
    company: dict[str, Any],
    invoice_data: dict[str, Any],
    calc: InvoiceCalculation,
    pdf_password: str = "",
) -> bytes:
    """Generate a corporate Export/Tax Invoice PDF matching the Aivedix Private Limited template."""
    currency_code = str(invoice_data.get("currency_code") or "EUR")
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["EUR"])
    unit_label = cfg.get("short_label", currency_code)
    currency_name = cfg.get("display_name", currency_code)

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
    dark_text = (15, 23, 42)
    muted_text = (71, 85, 105)
    link_blue = (37, 99, 235)
    border_dark = (30, 41, 59)

    comp_name = str(company.get("company_name") or "COMPANY A").upper()
    reg_address = str(company.get("address") or "")
    short_addr = str(company.get("short_address") or "")
    phone = str(company.get("phone") or "")
    comp_email = str(company.get("company_email") or "")
    website = str(company.get("website") or "")
    cin = str(company.get("cin") or "")
    gstin = str(company.get("gstin") or "")

    # 1. Top Letterhead Header
    y = 12.0
    logo_stream = _decode_image_stream(str(company.get("logo_b64") or ""))
    title_x = margin
    if logo_stream is not None:
        pdf.image(logo_stream, x=margin, y=y, h=12)
        title_x = margin + 16.0

    pdf.set_xy(title_x, y + 1.5)
    pdf.set_font(font_family, "B", 13.0)
    pdf.set_text_color(*dark_text)
    pdf.cell(82.0, 6.0, comp_name)

    # Right Registered Office Block
    right_x = margin + 84.0
    right_w = content_w - 84.0
    pdf.set_xy(right_x, y)
    pdf.set_font(font_family, "B", 7.2)
    pdf.set_text_color(*muted_text)
    pdf.cell(right_w, 3.8, "REGISTERED OFFICE", align="R")

    cur_ry_hdr = y + 4.0
    pdf.set_font(font_family, "", 8.2)
    pdf.set_text_color(*dark_text)
    if reg_address:
        pdf.set_xy(right_x, cur_ry_hdr)
        pdf.multi_cell(right_w, 3.9, reg_address, align="R")
        cur_ry_hdr = pdf.get_y() + 0.3

    if phone:
        pdf.set_xy(right_x, cur_ry_hdr)
        pdf.cell(right_w, 4.0, phone, align="R")
        cur_ry_hdr += 4.2

    # Blue email | website line right-aligned
    pdf.set_font(font_family, "", 8.2)
    link_parts = [p for p in (comp_email, website) if p]
    if len(link_parts) == 2:
        sep = "  |  "
        w_email = pdf.get_string_width(link_parts[0])
        w_sep = pdf.get_string_width(sep)
        w_web = pdf.get_string_width(link_parts[1])
        start_lx = margin + content_w - (w_email + w_sep + w_web)
        pdf.set_xy(start_lx, cur_ry_hdr)
        pdf.set_text_color(*link_blue)
        pdf.cell(w_email, 4.0, link_parts[0], link=f"mailto:{link_parts[0]}")
        pdf.set_text_color(*dark_text)
        pdf.cell(w_sep, 4.0, sep)
        pdf.set_text_color(*link_blue)
        web_href = link_parts[1] if link_parts[1].startswith("http") else f"https://{link_parts[1]}"
        pdf.cell(w_web, 4.0, link_parts[1], link=web_href)
        cur_ry_hdr += 4.2
    elif len(link_parts) == 1:
        pdf.set_xy(right_x, cur_ry_hdr)
        pdf.set_text_color(*link_blue)
        pdf.cell(right_w, 4.0, link_parts[0], align="R")
        cur_ry_hdr += 4.2

    if cin:
        pdf.set_xy(right_x, cur_ry_hdr)
        pdf.set_font(font_family, "B", 8.2)
        pdf.set_text_color(*dark_text)
        pdf.cell(right_w, 4.2, f"CIN: {cin}", align="R")
        cur_ry_hdr += 4.4

    # Blue divider line
    line_y = max(y + 23.0, cur_ry_hdr + 1.5)
    pdf.set_draw_color(*link_blue)
    pdf.set_line_width(0.55)
    pdf.line(margin, line_y, margin + content_w, line_y)

    # Right-aligned Date line
    header_date = str(invoice_data.get("issue_date") or "")
    pdf.set_xy(margin + content_w - 58.0, line_y + 2.2)
    pdf.set_font(font_family, "", 8.6)
    pdf.set_text_color(*dark_text)
    pdf.cell(12.0, 4.8, "Date:", align="R")
    pdf.cell(46.0, 4.8, header_date, align="R")
    pdf.set_draw_color(100, 116, 139)
    pdf.set_line_width(0.25)
    pdf.line(margin + content_w - 44.0, line_y + 6.9, margin + content_w, line_y + 6.9)

    # 2. Invoice Type Title & Number
    y = line_y + 11.5
    inv_type = str(invoice_data.get("invoice_type") or "EXPORT INVOICE").upper()
    inv_no = str(invoice_data.get("invoice_no") or "1")
    pdf.set_xy(margin, y)
    pdf.set_font(font_family, "B", 19.0)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(content_w, 8.5, inv_type)

    y += 9.0
    pdf.set_xy(margin, y)
    pdf.set_font(font_family, "", 9.2)
    pdf.set_text_color(*dark_text)
    pdf.cell(content_w, 5.0, f"Invoice No: {inv_no}")

    # 3. Two-Column Supplier/Bill-To & Metadata Block
    y += 9.0
    left_top_y = y
    left_w = 96.0
    pdf.set_xy(margin, left_top_y)
    pdf.set_font(font_family, "B", 9.6)
    pdf.cell(left_w, 4.8, comp_name)

    cur_ly = left_top_y + 4.8
    supplier_lines = [short_addr, phone.replace("  |  ", ", ").replace(" | ", ", ")]
    if gstin:
        supplier_lines.append(f"GSTIN: {gstin}")
    pdf.set_font(font_family, "", 8.8)
    for ln in supplier_lines:
        if ln.strip():
            pdf.set_xy(margin, cur_ly)
            pdf.cell(left_w, 4.4, ln.strip())
            cur_ly += 4.4

    cur_ly += 4.2
    pdf.set_xy(margin, cur_ly)
    pdf.set_font(font_family, "B", 9.4)
    pdf.cell(left_w, 4.8, "Bill To")
    cur_ly += 5.0

    client_name = str(invoice_data.get("client_name") or "").strip()
    client_addr = str(invoice_data.get("client_address") or "").strip()
    pdf.set_font(font_family, "", 8.8)
    if client_name:
        pdf.set_xy(margin, cur_ly)
        pdf.multi_cell(left_w, 4.4, client_name)
        cur_ly = pdf.get_y()
    if client_addr:
        pdf.set_xy(margin, cur_ly)
        pdf.multi_cell(left_w, 4.4, client_addr)
        cur_ly = pdf.get_y()

    # Right Metadata Column
    meta_x = margin + 106.0
    meta_lbl_w = 34.0
    meta_val_w = content_w - 106.0 - meta_lbl_w
    amt_due_str = format_invoice_number(
        calc.total_amount_due,
        with_symbol=True,
        currency_code=currency_code,
        use_pdf_safe_symbol=pdf_safe_symbol,
    )
    pdf.set_xy(meta_x, left_top_y)
    pdf.set_font(font_family, "B", 11.2)
    pdf.cell(meta_lbl_w + meta_val_w, 5.5, f"Amount Due: {amt_due_str}")

    cur_ry = left_top_y + 9.2
    meta_rows = [
        ("Issue Date:", str(invoice_data.get("issue_date") or "")),
        ("Due Date:", str(invoice_data.get("due_date") or "")),
        ("Place of Supply:", str(invoice_data.get("place_of_supply") or "")),
        ("Country of Supply:", str(invoice_data.get("country_of_supply") or "")),
        ("Currency:", currency_name),
    ]
    for lbl, val in meta_rows:
        pdf.set_xy(meta_x, cur_ry)
        pdf.set_font(font_family, "B", 8.8)
        pdf.cell(meta_lbl_w, 4.8, lbl)
        pdf.set_font(font_family, "", 8.8)
        pdf.cell(meta_val_w, 4.8, val)
        cur_ry += 4.8

    # 4. Bordered Items & Bank/Tax Summary Grid
    y = max(cur_ly, cur_ry) + 6.5
    c1_w = 16.0   # S.No.
    c2_w = 99.0   # Item Description
    c3_w = 35.0   # SAC
    c4_w = content_w - c1_w - c2_w - c3_w  # 32mm Amount

    pdf.set_draw_color(*border_dark)
    pdf.set_line_width(0.32)
    pdf.set_text_color(*dark_text)
    pdf.set_font(font_family, "B", 8.8)
    pdf.set_xy(margin, y)
    hdr_h = 8.2
    pdf.cell(c1_w, hdr_h, "S.No.", border=1, align="C")
    pdf.cell(c2_w, hdr_h, "  Item Description", border=1, align="L")
    pdf.cell(c3_w, hdr_h, "  SAC", border=1, align="L")
    pdf.cell(c4_w, hdr_h, f"Amount ({unit_label})", border=1, align="C")
    y += hdr_h

    items = calc.items or [{"sno": 1, "description": "-", "sac": "", "amount": 0.0}]
    pdf.set_font(font_family, "", 8.8)
    for item in items:
        desc = str(item.get("description") or "")
        sac = str(item.get("sac") or "")
        amt_str = format_invoice_number(item.get("amount", 0.0), with_symbol=False, currency_code=currency_code)

        # Measure wrapped description height
        line_count = max(1, len(pdf.multi_cell(c2_w - 4, 4.8, desc, dry_run=True, output="LINES")))
        row_h = max(8.0, line_count * 4.8 + 2.8)

        if y + row_h > 250.0:
            pdf.add_page()
            y = 14.0
            pdf.set_font(font_family, "B", 8.8)
            pdf.set_xy(margin, y)
            pdf.cell(c1_w, hdr_h, "S.No.", border=1, align="C")
            pdf.cell(c2_w, hdr_h, "  Item Description", border=1, align="L")
            pdf.cell(c3_w, hdr_h, "  SAC", border=1, align="L")
            pdf.cell(c4_w, hdr_h, f"Amount ({unit_label})", border=1, align="C")
            y += hdr_h
            pdf.set_font(font_family, "", 8.8)

        pdf.rect(margin, y, c1_w, row_h)
        pdf.rect(margin + c1_w, y, c2_w, row_h)
        pdf.rect(margin + c1_w + c2_w, y, c3_w, row_h)
        pdf.rect(margin + c1_w + c2_w + c3_w, y, c4_w, row_h)

        pdf.set_xy(margin, y + 1.5)
        pdf.cell(c1_w, 5.0, f"{item.get('sno', 1)}.", align="C")

        pdf.set_xy(margin + c1_w + 2.0, y + 1.5)
        pdf.multi_cell(c2_w - 4.0, 4.8, desc)

        pdf.set_xy(margin + c1_w + c2_w + 2.0, y + 1.5)
        pdf.cell(c3_w - 4.0, 5.0, sac)

        pdf.set_xy(margin + c1_w + c2_w + c3_w + 2.0, y + 1.5)
        pdf.cell(c4_w - 4.0, 5.0, amt_str, align="L")
        y += row_h

    # Merged Bank Details (left) + CGST/SGST/IGST/TOTAL AMOUNT DUE (right)
    tax_rows = [
        (f"CGST@ {calc.cgst_rate:g}%", format_invoice_number(calc.cgst_amount, currency_code=currency_code)),
        (f"SGST @{calc.sgst_rate:g}%", format_invoice_number(calc.sgst_amount, currency_code=currency_code)),
        (f"IGST @ {calc.igst_rate:g}%", format_invoice_number(calc.igst_amount, currency_code=currency_code)),
    ]
    tax_row_h = 7.4
    total_row_h = 11.0
    right_block_h = len(tax_rows) * tax_row_h + total_row_h

    bank_w = c1_w + c2_w  # 120mm
    bank_entries = [
        ("Bank Name:", str(company.get("bank_name") or "")),
        ("Account Number:", str(company.get("bank_account") or "")),
        ("Branch Name:", str(company.get("bank_branch") or "")),
        ("IFSC Code:", str(company.get("ifsc_code") or "")),
        ("SWIFT Code:", str(company.get("swift_code") or "")),
    ]
    bank_entries = [(k, v) for k, v in bank_entries if v.strip()]

    # First draw bank text in dry/measure pass to ensure box height fits comfortably
    bank_inner_y = y + 2.5
    for b_lbl, b_val in bank_entries:
        bank_inner_y = _write_bold_prefix_line(
            pdf, margin + 2.5, bank_inner_y, bank_w - 5.0, b_lbl, b_val, font_family, font_size=8.3, line_h=4.6
        )
    needed_bank_h = (bank_inner_y - y) + 2.5
    merged_h = max(right_block_h, needed_bank_h)
    if y + merged_h > 265.0:
        pdf.add_page()
        y = 14.0
        bank_inner_y = y + 2.5
        for b_lbl, b_val in bank_entries:
            bank_inner_y = _write_bold_prefix_line(
                pdf, margin + 2.5, bank_inner_y, bank_w - 5.0, b_lbl, b_val, font_family, font_size=8.3, line_h=4.6
            )
    extra_per_row = (merged_h - right_block_h) / (len(tax_rows) + 1)
    tax_row_h += extra_per_row
    total_row_h += extra_per_row

    # Draw outer border for left Bank box
    pdf.rect(margin, y, bank_w, merged_h)

    # Draw right GST + Total Amount Due cells
    ry = y
    rx_lbl = margin + bank_w
    rx_val = rx_lbl + c3_w
    for t_lbl, t_val in tax_rows:
        pdf.rect(rx_lbl, ry, c3_w, tax_row_h)
        pdf.rect(rx_val, ry, c4_w, tax_row_h)
        pdf.set_xy(rx_lbl, ry + (tax_row_h - 4.5) / 2.0)
        pdf.set_font(font_family, "B", 8.6)
        pdf.cell(c3_w - 2.2, 4.5, t_lbl, align="R")
        pdf.set_xy(rx_val + 2.2, ry + (tax_row_h - 4.5) / 2.0)
        pdf.set_font(font_family, "", 8.6)
        pdf.cell(c4_w - 4.0, 4.5, t_val, align="L")
        ry += tax_row_h

    pdf.rect(rx_lbl, ry, c3_w, total_row_h)
    pdf.rect(rx_val, ry, c4_w, total_row_h)
    pdf.set_font(font_family, "B", 8.2)
    lbl_top = ry + max(1.2, (total_row_h - 8.2) / 2.0)
    pdf.set_xy(rx_lbl, lbl_top)
    pdf.cell(c3_w - 2.2, 4.1, "TOTAL AMOUNT", align="R")
    pdf.set_xy(rx_lbl, lbl_top + 4.1)
    pdf.cell(c3_w - 2.2, 4.1, "DUE", align="R")

    total_due_plain = format_invoice_number(calc.total_amount_due, with_symbol=False, currency_code=currency_code)
    pdf.set_xy(rx_val + 2.2, ry + (total_row_h - 4.8) / 2.0)
    pdf.set_font(font_family, "B", 9.0)
    pdf.cell(c4_w - 4.0, 4.8, total_due_plain, align="L")

    y += merged_h + 6.5

    # 5. Right-Aligned Totals & Exchange Rate
    taxable_sym = format_invoice_number(
        calc.taxable_value,
        with_symbol=True,
        currency_code=currency_code,
        use_pdf_safe_symbol=pdf_safe_symbol,
    )
    total_plain = format_invoice_number(calc.total_amount_due, with_symbol=False, currency_code=currency_code)
    summary_lines = [
        f"Total Taxable value: {taxable_sym}",
        f"Total Value ({unit_label}): {total_plain}",
        f"Total Value in words ({unit_label}): {calc.total_words}",
    ]
    exch_date = str(invoice_data.get("exchange_rate_date") or "").strip()
    exch_rate = str(invoice_data.get("exchange_rate_text") or "").strip()
    if exch_rate:
        if exch_date:
            summary_lines.append(f"Exchange Rate (as of {exch_date}): {exch_rate}")
        else:
            summary_lines.append(f"Exchange Rate: {exch_rate}")

    pdf.set_font(font_family, "", 8.8)
    pdf.set_text_color(*dark_text)
    for s_line in summary_lines:
        pdf.set_xy(margin, y)
        pdf.multi_cell(content_w, 4.8, s_line, align="R")
        y = pdf.get_y() + 0.6

    y += 3.5

    # 6. Declaration
    declaration = str(invoice_data.get("declaration") or company.get("invoice_declaration") or "").strip()
    if declaration:
        pdf.set_xy(margin, y)
        pdf.set_font(font_family, "B", 8.8)
        pdf.cell(content_w, 4.6, "Declaration:")
        y += 4.8
        pdf.set_xy(margin, y)
        pdf.set_font(font_family, "", 8.4)
        pdf.multi_cell(content_w, 4.4, declaration)
        y = pdf.get_y() + 4.0

    # 7. Centered Company Footer + Teal-Blue Important Terms Banner
    if y + 32.0 > 272.0:
        pdf.add_page()
        y = 14.0
    footer_y = max(y + 4.0, 252.0)
    pdf.set_xy(margin, footer_y)
    pdf.set_font(font_family, "B", 9.4)
    pdf.set_text_color(*dark_text)
    pdf.cell(content_w, 4.8, comp_name, align="C")

    if reg_address:
        addr_upper = reg_address.upper()
        pdf.set_font(font_family, "B", 7.8)
        addr_w = min(content_w - 12.0, pdf.get_string_width(addr_upper))
        pin_start_x = (210.0 - addr_w) / 2.0 - 4.0
        pdf.set_fill_color(225, 29, 72)
        pdf.circle(pin_start_x + 1.5, footer_y + 6.7, 1.1, style="F")
        pdf.set_xy(pin_start_x + 4.0, footer_y + 5.2)
        pdf.cell(addr_w + 2.0, 4.0, addr_upper)

    if phone:
        phone_clean = phone.replace("  |  ", " | ")
        pdf.set_font(font_family, "B", 7.8)
        phone_w = min(content_w - 12.0, pdf.get_string_width(phone_clean))
        ph_start_x = (210.0 - phone_w) / 2.0 - 4.0
        pdf.set_fill_color(225, 29, 72)
        pdf.rect(ph_start_x + 0.6, footer_y + 10.2, 1.8, 2.2, style="F")
        pdf.set_xy(ph_start_x + 4.0, footer_y + 9.4)
        pdf.cell(phone_w + 2.0, 4.0, phone_clean)

    # Bottom Soft Teal Terms Bar
    terms_text = str(invoice_data.get("terms") or company.get("invoice_terms") or "").strip()
    bar_y = 274.0
    bar_h = 13.5
    pdf.set_fill_color(178, 214, 226)
    pdf.rect(margin - 4.0, bar_y, content_w + 8.0, bar_h, style="F")

    pdf.set_xy(margin, bar_y + 2.0)
    pdf.set_font(font_family, "B", 8.2)
    pdf.set_text_color(51, 65, 85)
    pdf.cell(content_w, 4.0, "IMPORTANT TERMS", align="C")

    pdf.set_xy(margin, bar_y + 6.2)
    pdf.set_font(font_family, "", 7.6)
    pdf.set_text_color(*dark_text)
    pdf.multi_cell(content_w, 3.6, terms_text, align="C")

    raw_pdf = bytes(pdf.output())
    if pdf_password:
        return protect_pdf_bytes(raw_pdf, user_password=pdf_password)
    return raw_pdf


def render_invoice_html(
    *,
    company: dict[str, Any],
    invoice_data: dict[str, Any],
    calc: InvoiceCalculation,
) -> str:
    """Render an HTML live preview matching the Export Invoice PDF layout."""
    currency_code = str(invoice_data.get("currency_code") or "EUR")
    cfg = CURRENCY_CONFIGS.get(currency_code, CURRENCY_CONFIGS["EUR"])
    unit_label = cfg.get("short_label", currency_code)
    currency_name = cfg.get("display_name", currency_code)

    comp_name = str(company.get("company_name") or "COMPANY A").upper()
    reg_address = str(company.get("address") or "")
    short_addr = str(company.get("short_address") or "")
    phone = str(company.get("phone") or "")
    comp_email = str(company.get("company_email") or "")
    website = str(company.get("website") or "")
    cin = str(company.get("cin") or "")
    gstin = str(company.get("gstin") or "")

    logo_b64 = str(company.get("logo_b64") or "")
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" style="height:44px;max-width:120px;object-fit:contain;margin-right:12px;" />'
        if logo_b64
        else ""
    )

    items = calc.items or [{"sno": 1, "description": "-", "sac": "", "amount": 0.0}]
    item_rows_html = []
    for item in items:
        amt_str = format_invoice_number(item.get("amount", 0.0), with_symbol=False, currency_code=currency_code)
        item_rows_html.append(
            f"<tr>"
            f"<td style='padding:7px 8px;border:1px solid #1e293b;text-align:center;width:9%;'>{item.get('sno', 1)}.</td>"
            f"<td style='padding:7px 10px;border:1px solid #1e293b;width:57%;'>{html.escape(str(item.get('description') or ''))}</td>"
            f"<td style='padding:7px 10px;border:1px solid #1e293b;width:16%;'>{html.escape(str(item.get('sac') or ''))}</td>"
            f"<td style='padding:7px 10px;border:1px solid #1e293b;width:18%;'>{html.escape(amt_str)}</td>"
            f"</tr>"
        )

    bank_lines = [
        ("Bank Name:", str(company.get("bank_name") or "")),
        ("Account Number:", str(company.get("bank_account") or "")),
        ("Branch Name:", str(company.get("bank_branch") or "")),
        ("IFSC Code:", str(company.get("ifsc_code") or "")),
        ("SWIFT Code:", str(company.get("swift_code") or "")),
    ]
    bank_html = "".join(
        f"<div style='margin-bottom:3px;'><strong>{html.escape(k)}</strong> {html.escape(v)}</div>"
        for k, v in bank_lines
        if v.strip()
    )

    amt_due_sym = format_invoice_number(calc.total_amount_due, with_symbol=True, currency_code=currency_code)
    taxable_sym = format_invoice_number(calc.taxable_value, with_symbol=True, currency_code=currency_code)
    total_plain = format_invoice_number(calc.total_amount_due, with_symbol=False, currency_code=currency_code)

    exch_date = str(invoice_data.get("exchange_rate_date") or "").strip()
    exch_rate = str(invoice_data.get("exchange_rate_text") or "").strip()
    exch_html = ""
    if exch_rate:
        prefix = f"Exchange Rate (as of <strong>{html.escape(exch_date)}</strong>): " if exch_date else "Exchange Rate: "
        exch_html = f"<div style='margin-top:3px;'>{prefix}<strong>{html.escape(exch_rate)}</strong></div>"

    client_addr_html = "<br/>".join(
        html.escape(line) for line in str(invoice_data.get("client_address") or "").splitlines() if line.strip()
    )
    declaration = str(invoice_data.get("declaration") or company.get("invoice_declaration") or "").strip()
    terms = str(invoice_data.get("terms") or company.get("invoice_terms") or "").strip()
    issue_date = str(invoice_data.get("issue_date") or "")

    return f"""
    <div style="background:#ffffff;border:1px solid #cbd5e1;border-radius:6px;padding:26px 28px 18px 28px;color:#0f172a;font-family:Arial,Helvetica,sans-serif;box-shadow:0 4px 18px rgba(15,23,42,0.06);">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;padding-bottom:10px;border-bottom:2.5px solid #2563eb;">
        <div style="display:flex;align-items:center;">
          {logo_html}
          <div style="font-size:17px;font-weight:800;letter-spacing:0.2px;">{html.escape(comp_name)}</div>
        </div>
        <div style="text-align:right;font-size:12px;line-height:1.45;">
          <div style="font-size:10px;font-weight:700;color:#475569;letter-spacing:0.4px;">REGISTERED OFFICE</div>
          <div>{html.escape(reg_address)}</div>
          <div>{html.escape(phone)}</div>
          <div><span style="color:#2563eb;text-decoration:underline;">{html.escape(comp_email)}</span> | <span style="color:#2563eb;text-decoration:underline;">{html.escape(website)}</span></div>
          {f'<div style="font-weight:700;">CIN: {html.escape(cin)}</div>' if cin else ''}
        </div>
      </div>

      <div style="text-align:right;font-size:12px;margin-top:8px;">
        Date: <span style="display:inline-block;min-width:110px;border-bottom:1px solid #64748b;text-align:right;padding-bottom:1px;">{html.escape(issue_date)}</span>
      </div>

      <div style="margin-top:10px;">
        <div style="font-size:25px;font-weight:800;color:#1e293b;letter-spacing:0.3px;">{html.escape(str(invoice_data.get('invoice_type') or 'EXPORT INVOICE').upper())}</div>
        <div style="font-size:13px;margin-top:2px;">Invoice No: {html.escape(str(invoice_data.get('invoice_no') or ''))}</div>
      </div>

      <div style="display:flex;justify-content:space-between;gap:24px;flex-wrap:wrap;margin-top:16px;font-size:12.5px;line-height:1.45;">
        <div style="min-width:250px;flex:1;">
          <div style="font-weight:800;">{html.escape(comp_name)}</div>
          <div>{html.escape(short_addr)}</div>
          <div>{html.escape(phone.replace('  |  ', ', ').replace(' | ', ', '))}</div>
          {f'<div>GSTIN: {html.escape(gstin)}</div>' if gstin else ''}
          <div style="margin-top:14px;font-weight:700;">Bill To</div>
          <div>{html.escape(str(invoice_data.get('client_name') or ''))}</div>
          <div>{client_addr_html}</div>
        </div>
        <div style="min-width:250px;">
          <div style="font-size:15px;font-weight:800;margin-bottom:10px;">Amount Due: {html.escape(amt_due_sym)}</div>
          <table style="border-collapse:collapse;font-size:12.5px;">
            <tr><td style="font-weight:700;padding:2px 18px 2px 0;">Issue Date:</td><td>{html.escape(issue_date)}</td></tr>
            <tr><td style="font-weight:700;padding:2px 18px 2px 0;">Due Date:</td><td>{html.escape(str(invoice_data.get('due_date') or ''))}</td></tr>
            <tr><td style="font-weight:700;padding:2px 18px 2px 0;">Place of Supply:</td><td>{html.escape(str(invoice_data.get('place_of_supply') or ''))}</td></tr>
            <tr><td style="font-weight:700;padding:2px 18px 2px 0;">Country of Supply:</td><td>{html.escape(str(invoice_data.get('country_of_supply') or ''))}</td></tr>
            <tr><td style="font-weight:700;padding:2px 18px 2px 0;">Currency:</td><td>{html.escape(currency_name)}</td></tr>
          </table>
        </div>
      </div>

      <table style="width:100%;border-collapse:collapse;margin-top:18px;font-size:12.5px;">
        <thead>
          <tr>
            <th style="padding:8px;border:1px solid #1e293b;text-align:center;">S.No.</th>
            <th style="padding:8px 10px;border:1px solid #1e293b;text-align:left;">Item Description</th>
            <th style="padding:8px 10px;border:1px solid #1e293b;text-align:left;">SAC</th>
            <th style="padding:8px 10px;border:1px solid #1e293b;text-align:center;">Amount ({html.escape(unit_label)})</th>
          </tr>
        </thead>
        <tbody>
          {''.join(item_rows_html)}
          <tr>
            <td colspan="2" rowspan="4" style="padding:10px;border:1px solid #1e293b;vertical-align:top;font-size:12px;line-height:1.45;">
              {bank_html}
            </td>
            <td style="padding:6px 10px;border:1px solid #1e293b;text-align:right;font-weight:700;">CGST@ {calc.cgst_rate:g}%</td>
            <td style="padding:6px 10px;border:1px solid #1e293b;">{html.escape(format_invoice_number(calc.cgst_amount, currency_code=currency_code))}</td>
          </tr>
          <tr>
            <td style="padding:6px 10px;border:1px solid #1e293b;text-align:right;font-weight:700;">SGST @{calc.sgst_rate:g}%</td>
            <td style="padding:6px 10px;border:1px solid #1e293b;">{html.escape(format_invoice_number(calc.sgst_amount, currency_code=currency_code))}</td>
          </tr>
          <tr>
            <td style="padding:6px 10px;border:1px solid #1e293b;text-align:right;font-weight:700;">IGST @ {calc.igst_rate:g}%</td>
            <td style="padding:6px 10px;border:1px solid #1e293b;">{html.escape(format_invoice_number(calc.igst_amount, currency_code=currency_code))}</td>
          </tr>
          <tr>
            <td style="padding:8px 10px;border:1px solid #1e293b;text-align:right;font-weight:800;">TOTAL AMOUNT<br/>DUE</td>
            <td style="padding:8px 10px;border:1px solid #1e293b;font-weight:800;">{html.escape(total_plain)}</td>
          </tr>
        </tbody>
      </table>

      <div style="text-align:right;font-size:12.5px;margin-top:14px;line-height:1.55;">
        <div>Total Taxable value: {html.escape(taxable_sym)}</div>
        <div>Total Value ({html.escape(unit_label)}): {html.escape(total_plain)}</div>
        <div>Total Value in words ({html.escape(unit_label)}): {html.escape(calc.total_words)}</div>
        {exch_html}
      </div>

      {f'<div style="margin-top:14px;font-size:12px;line-height:1.45;"><strong>Declaration:</strong><br/>{html.escape(declaration)}</div>' if declaration else ''}

      <div style="text-align:center;margin-top:26px;font-size:12px;line-height:1.5;">
        <div style="font-weight:800;font-size:13px;">{html.escape(comp_name)}</div>
        <div style="font-weight:700;">📍 {html.escape(reg_address.upper())}</div>
        <div style="font-weight:700;">📞 {html.escape(phone.replace('  |  ', ' | '))}</div>
      </div>

      <div style="background:#b2d6e2;margin:14px -28px -18px -28px;padding:10px 18px;text-align:center;border-radius:0 0 6px 6px;">
        <div style="font-size:11.5px;font-weight:800;color:#334155;letter-spacing:0.4px;">IMPORTANT TERMS</div>
        <div style="font-size:11.5px;color:#0f172a;margin-top:2px;">{html.escape(terms)}</div>
      </div>
    </div>
    """
