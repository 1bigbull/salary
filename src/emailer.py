"""Automated corporate SMTP email dispatch with PDF payslip attachment."""

from __future__ import annotations

import html
import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from src.payroll import format_currency, format_invoice_number

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

SMTP_PRESETS: dict[str, tuple[str, int, bool]] = {
    "gmail.com": ("smtp.gmail.com", 587, False),
    "googlemail.com": ("smtp.gmail.com", 587, False),
    "outlook.com": ("smtp.office365.com", 587, False),
    "hotmail.com": ("smtp.office365.com", 587, False),
    "live.com": ("smtp.office365.com", 587, False),
    "yahoo.com": ("smtp.mail.yahoo.com", 587, False),
    "yahoo.co.in": ("smtp.mail.yahoo.com", 587, False),
    "zoho.com": ("smtp.zoho.com", 587, False),
    "zoho.in": ("smtp.zoho.in", 587, False),
    "zohomail.in": ("smtp.zoho.in", 587, False),
}


class EmailDispatchError(Exception):
    """Raised when email validation or SMTP delivery fails."""


@dataclass
class SmtpConfig:
    """SMTP connection parameters."""

    sender_email: str
    password: str
    host: str = ""
    port: int = 587
    use_ssl: bool = False


def is_valid_email(address: str) -> bool:
    """Validate basic email address syntax."""
    return bool(_EMAIL_RE.fullmatch((address or "").strip()))


def infer_smtp_server(sender_email: str) -> tuple[str, int, bool]:
    """Infer SMTP host, port, and SSL flag from the sender email domain."""
    if "@" not in (sender_email or ""):
        return "smtp.gmail.com", 587, False
    domain = sender_email.strip().lower().split("@", 1)[1]
    if domain in SMTP_PRESETS:
        return SMTP_PRESETS[domain]
    return f"smtp.{domain}", 587, False


def resolve_secret_smtp_fallback() -> dict[str, str]:
    """Read optional fallback SMTP secrets from environment or Streamlit secrets."""
    result: dict[str, str] = {}
    for key in ("SMTP_SENDER", "SMTP_PASSWORD", "SMTP_HOST", "SMTP_PORT"):
        val = os.environ.get(key, "").strip()
        if val:
            result[key] = val
    try:
        import streamlit as st

        for key in ("SMTP_SENDER", "SMTP_PASSWORD", "SMTP_HOST", "SMTP_PORT"):
            if key not in result and key in st.secrets:
                result[key] = str(st.secrets[key]).strip()
    except Exception:
        pass
    return result


def build_payslip_email_message(
    *,
    sender_email: str,
    receiver_email: str,
    company_name: str,
    employee_name: str,
    employee_code: str,
    pay_period: str,
    payslip_ref: str,
    net_pay: float,
    currency_code: str,
    pdf_bytes: bytes,
    pdf_filename: str,
    pdf_protected: bool = False,
    pdf_password_hint: str = "",
    custom_note: str = "",
    cc_email: str = "",
) -> EmailMessage:
    """Compose a corporate multipart email with the salary slip PDF attached."""
    msg = EmailMessage()
    msg["Subject"] = f"Payslip for {pay_period} | {employee_name} - {company_name}"
    msg["From"] = f"{company_name} Payroll <{sender_email.strip()}>"
    msg["To"] = receiver_email.strip()
    if cc_email and is_valid_email(cc_email):
        msg["Cc"] = cc_email.strip()

    formatted_net = format_currency(net_pay, currency_code=currency_code)
    protection_text = (
        f"\nSecurity Notice: This PDF is AES-256 password protected. {pdf_password_hint}\n"
        if pdf_protected
        else ""
    )
    note_text = f"\nNote from HR/Payroll: {custom_note.strip()}\n" if custom_note.strip() else ""

    plain_body = (
        f"Dear {employee_name},\n\n"
        f"Please find attached your official salary slip from {company_name} for {pay_period}.\n\n"
        f"Summary:\n"
        f"- Employee Name: {employee_name}\n"
        f"- Payslip Reference: {payslip_ref}\n"
        f"- Pay Period: {pay_period}\n"
        f"- Net Payable: {formatted_net}\n"
        f"{protection_text}"
        f"{note_text}\n"
        f"Please review the attached statement and contact HR/Payroll in case of any discrepancy.\n\n"
        f"Regards,\n"
        f"Payroll Team\n"
        f"{company_name}\n"
    )

    safe_company = html.escape(company_name)
    safe_emp = html.escape(employee_name)
    safe_period = html.escape(pay_period)
    safe_ref = html.escape(payslip_ref)
    safe_net = html.escape(formatted_net)
    safe_note = html.escape(custom_note.strip())
    safe_hint = html.escape(pdf_password_hint)

    protection_html = ""
    if pdf_protected:
        protection_html = (
            "<div style='margin-top:14px;padding:10px 12px;background:#fef3c7;border-left:4px solid #d97706;"
            "color:#92400e;font-size:13px;'>"
            f"<strong>Encrypted PDF Attachment:</strong> This payslip is protected with AES-256 encryption. {safe_hint}"
            "</div>"
        )

    note_html = ""
    if safe_note:
        note_html = (
            "<p style='margin-top:14px;padding:10px 12px;background:#f1f5f9;border-radius:6px;"
            f"color:#334155;font-size:13px;'><strong>HR Note:</strong> {safe_note}</p>"
        )

    html_body = f"""
    <html>
      <body style="font-family:Arial,Helvetica,sans-serif;background:#f8fafc;padding:24px;color:#0f172a;">
        <div style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;">
          <div style="background:#0f3d6e;color:#ffffff;padding:18px 24px;">
            <div style="font-size:18px;font-weight:700;">{safe_company}</div>
            <div style="font-size:12px;opacity:0.85;margin-top:2px;">Official Salary Slip Notification</div>
          </div>
          <div style="padding:24px;font-size:14px;line-height:1.6;">
            <p>Dear <strong>{safe_emp}</strong>,</p>
            <p>Please find attached your official corporate salary slip for <strong>{safe_period}</strong>.</p>
            <table style="width:100%;border-collapse:collapse;margin-top:14px;font-size:13px;">
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;width:40%;"><strong>Employee Name</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_emp}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Payslip Reference</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_ref}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Pay Period</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_period}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Net Payable</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;font-weight:700;color:#0f3d6e;">{safe_net}</td>
              </tr>
            </table>
            {protection_html}
            {note_html}
            <p style="margin-top:18px;color:#475569;font-size:13px;">
              This is an automated payroll dispatch. Please verify your details and contact HR/Payroll if you have questions.
            </p>
          </div>
        </div>
      </body>
    </html>
    """

    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=pdf_filename,
    )
    return msg


def _dispatch_mime_message(
    smtp_config: SmtpConfig,
    *,
    receiver_email: str,
    cc_email: str,
    msg: EmailMessage,
    timeout_seconds: int = 20,
) -> None:
    """Validate credentials/addresses and send a composed MIME message over TLS/SSL."""
    sender = (smtp_config.sender_email or "").strip()
    receiver = (receiver_email or "").strip()
    password = smtp_config.password or ""

    if not is_valid_email(sender):
        raise EmailDispatchError("Please enter a valid Sender Email address.")
    if not is_valid_email(receiver):
        raise EmailDispatchError("Please enter a valid Receiver Email address.")
    if cc_email and not is_valid_email(cc_email):
        raise EmailDispatchError("CC Email address format is invalid.")
    if not password:
        raise EmailDispatchError(
            "SMTP App Password / Password is required to send emails automatically. "
            "Configure it in Company & SMTP Settings or in the Email panel."
        )

    inferred_host, inferred_port, inferred_ssl = infer_smtp_server(sender)
    host = (smtp_config.host or "").strip() or inferred_host
    port = int(smtp_config.port or inferred_port)
    use_ssl = bool(smtp_config.use_ssl) if smtp_config.host else inferred_ssl

    context = ssl.create_default_context()
    try:
        if use_ssl or port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=timeout_seconds, context=context) as server:
                server.login(sender, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=timeout_seconds) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(sender, password)
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise EmailDispatchError(
            "SMTP authentication failed. For Gmail/Outlook/Zoho, enable 2FA and use an App Password "
            "(not your regular login password)."
        ) from exc
    except Exception as exc:
        raise EmailDispatchError(f"Email delivery failed ({host}:{port}): {exc}") from exc


def send_payslip_email(
    smtp_config: SmtpConfig,
    *,
    receiver_email: str,
    company_name: str,
    employee_name: str,
    employee_code: str,
    pay_period: str,
    payslip_ref: str,
    net_pay: float,
    currency_code: str,
    pdf_bytes: bytes,
    pdf_filename: str,
    pdf_protected: bool = False,
    pdf_password_hint: str = "",
    custom_note: str = "",
    cc_email: str = "",
    timeout_seconds: int = 20,
) -> None:
    """Validate addresses and dispatch the payslip PDF via authenticated TLS/SSL SMTP."""
    msg = build_payslip_email_message(
        sender_email=smtp_config.sender_email,
        receiver_email=receiver_email,
        company_name=company_name,
        employee_name=employee_name,
        employee_code=employee_code,
        pay_period=pay_period,
        payslip_ref=payslip_ref,
        net_pay=net_pay,
        currency_code=currency_code,
        pdf_bytes=pdf_bytes,
        pdf_filename=pdf_filename,
        pdf_protected=pdf_protected,
        pdf_password_hint=pdf_password_hint,
        custom_note=custom_note,
        cc_email=cc_email,
    )
    _dispatch_mime_message(
        smtp_config,
        receiver_email=receiver_email,
        cc_email=cc_email,
        msg=msg,
        timeout_seconds=timeout_seconds,
    )


def build_invoice_email_message(
    *,
    sender_email: str,
    receiver_email: str,
    company_name: str,
    invoice_type: str,
    invoice_no: str,
    client_name: str,
    issue_date: str,
    due_date: str,
    total_amount: float,
    currency_code: str,
    pdf_bytes: bytes,
    pdf_filename: str,
    custom_note: str = "",
    cc_email: str = "",
) -> EmailMessage:
    """Compose a corporate multipart email with the Invoice PDF attached."""
    msg = EmailMessage()
    msg["Subject"] = f"{invoice_type} #{invoice_no} | {company_name}"
    msg["From"] = f"{company_name} Accounts <{sender_email.strip()}>"
    msg["To"] = receiver_email.strip()
    if cc_email and is_valid_email(cc_email):
        msg["Cc"] = cc_email.strip()

    formatted_amt = format_invoice_number(total_amount, with_symbol=True, currency_code=currency_code)
    note_text = f"\nNote: {custom_note.strip()}\n" if custom_note.strip() else ""

    plain_body = (
        f"Dear {client_name},\n\n"
        f"Please find attached {invoice_type} #{invoice_no} from {company_name}.\n\n"
        f"Summary:\n"
        f"- Invoice No: {invoice_no}\n"
        f"- Issue Date: {issue_date}\n"
        f"- Due Date: {due_date}\n"
        f"- Amount Due: {formatted_amt}\n"
        f"{note_text}\n"
        f"Thank you for your business.\n\n"
        f"Regards,\n"
        f"{company_name}\n"
    )

    safe_company = html.escape(company_name)
    safe_type = html.escape(invoice_type)
    safe_no = html.escape(invoice_no)
    safe_client = html.escape(client_name)
    safe_issue = html.escape(issue_date)
    safe_due = html.escape(due_date)
    safe_amt = html.escape(formatted_amt)
    safe_note = html.escape(custom_note.strip())

    note_html = ""
    if safe_note:
        note_html = (
            "<p style='margin-top:14px;padding:10px 12px;background:#f1f5f9;border-radius:6px;"
            f"color:#334155;font-size:13px;'><strong>Note:</strong> {safe_note}</p>"
        )

    html_body = f"""
    <html>
      <body style="font-family:Arial,Helvetica,sans-serif;background:#f8fafc;padding:24px;color:#0f172a;">
        <div style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;">
          <div style="background:#0f3d6e;color:#ffffff;padding:18px 24px;">
            <div style="font-size:18px;font-weight:700;">{safe_company}</div>
            <div style="font-size:12px;opacity:0.85;margin-top:2px;">{safe_type} #{safe_no}</div>
          </div>
          <div style="padding:24px;font-size:14px;line-height:1.6;">
            <p>Dear <strong>{safe_client}</strong>,</p>
            <p>Please find attached your official <strong>{safe_type}</strong> from {safe_company}.</p>
            <table style="width:100%;border-collapse:collapse;margin-top:14px;font-size:13px;">
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;width:40%;"><strong>Invoice Number</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_no}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Issue Date</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_issue}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Due Date</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;">{safe_due}</td>
              </tr>
              <tr>
                <td style="padding:8px;border:1px solid #e2e8f0;background:#f8fafc;"><strong>Amount Due</strong></td>
                <td style="padding:8px;border:1px solid #e2e8f0;font-weight:700;color:#0f3d6e;">{safe_amt}</td>
              </tr>
            </table>
            {note_html}
            <p style="margin-top:18px;color:#475569;font-size:13px;">
              Thank you for your business.
            </p>
          </div>
        </div>
      </body>
    </html>
    """

    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=pdf_filename,
    )
    return msg


def send_invoice_email(
    smtp_config: SmtpConfig,
    *,
    receiver_email: str,
    company_name: str,
    invoice_type: str,
    invoice_no: str,
    client_name: str,
    issue_date: str,
    due_date: str,
    total_amount: float,
    currency_code: str,
    pdf_bytes: bytes,
    pdf_filename: str,
    custom_note: str = "",
    cc_email: str = "",
    timeout_seconds: int = 20,
) -> None:
    """Validate addresses and dispatch an Invoice PDF via authenticated TLS/SSL SMTP."""
    msg = build_invoice_email_message(
        sender_email=smtp_config.sender_email,
        receiver_email=receiver_email,
        company_name=company_name,
        invoice_type=invoice_type,
        invoice_no=invoice_no,
        client_name=client_name,
        issue_date=issue_date,
        due_date=due_date,
        total_amount=total_amount,
        currency_code=currency_code,
        pdf_bytes=pdf_bytes,
        pdf_filename=pdf_filename,
        custom_note=custom_note,
        cc_email=cc_email,
    )
    _dispatch_mime_message(
        smtp_config,
        receiver_email=receiver_email,
        cc_email=cc_email,
        msg=msg,
        timeout_seconds=timeout_seconds,
    )
