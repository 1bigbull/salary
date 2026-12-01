"""Corporate Salary Slip Creator — Secure Enterprise Streamlit Application."""

from __future__ import annotations

import base64
import calendar
import html
import io
import re
import zipfile
import zlib
from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from src.database import DatabaseError, PayrollDatabase
from src.emailer import (
    EmailDispatchError,
    SmtpConfig,
    infer_smtp_server,
    is_valid_email,
    resolve_secret_smtp_fallback,
    send_invoice_email,
    send_payslip_email,
)
from src.invoice_generator import build_export_invoice_pdf, render_invoice_html
from src.payroll import (
    ALL_PROFILE_DISPLAY_COLUMNS,
    CURRENCY_CONFIGS,
    calculate_invoice,
    calculate_payslip,
    format_currency,
    format_invoice_number,
    mask_sensitive_value,
)
from src.pdf_generator import build_corporate_payslip_pdf, render_payslip_html
from src.security import (
    SecurityError,
    decrypt_vault_export,
    encrypt_vault_export,
)

st.set_page_config(
    page_title="AIVEDIX PRIVATE LIMITED — Payroll & Invoice Portal",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_db() -> PayrollDatabase:
    """Return shared database repository instance."""
    return PayrollDatabase()


def inject_corporate_css() -> None:
    """Apply sleek executive corporate theme, cards, buttons, and tabs."""
    st.markdown(
        """
        <style>
          .stApp {
            background-color: #f3f6fb;
          }
          .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1280px;
          }
          [data-testid="stSidebar"] {
            background-color: #ffffff;
            border-right: 1px solid #e2e8f0;
          }
          [data-testid="stForm"] {
            background-color: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            padding: 1.25rem 1.35rem;
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.04);
          }
          div.stButton > button[kind="primary"],
          div.stFormSubmitButton > button[kind="primary"],
          div.stDownloadButton > button[kind="primary"] {
            background: linear-gradient(135deg, #0f3d6e 0%, #17569b 100%) !important;
            border: none !important;
            color: #ffffff !important;
            font-weight: 600 !important;
            border-radius: 8px !important;
            padding: 0.55rem 1rem !important;
            box-shadow: 0 4px 12px rgba(15, 61, 110, 0.22) !important;
            transition: transform 0.12s ease, box-shadow 0.12s ease !important;
          }
          div.stButton > button[kind="primary"]:hover,
          div.stFormSubmitButton > button[kind="primary"]:hover,
          div.stDownloadButton > button[kind="primary"]:hover {
            background: linear-gradient(135deg, #0b2e54 0%, #124680 100%) !important;
            box-shadow: 0 6px 16px rgba(15, 61, 110, 0.30) !important;
          }
          div.stButton > button[kind="secondary"],
          div.stFormSubmitButton > button[kind="secondary"] {
            background-color: #ffffff !important;
            border: 1px solid #cbd5e1 !important;
            color: #0f172a !important;
            font-weight: 600 !important;
            border-radius: 8px !important;
          }
          .stTabs [data-baseweb="tab-list"] {
            gap: 6px;
            background-color: #e8eef6;
            padding: 5px;
            border-radius: 10px;
          }
          .stTabs [data-baseweb="tab"] {
            border-radius: 7px;
            padding: 8px 16px;
            font-weight: 600;
            color: #475569;
            border: none !important;
          }
          .stTabs [aria-selected="true"] {
            background-color: #ffffff !important;
            color: #0f3d6e !important;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
          }
          .stTabs [data-baseweb="tab-highlight"] {
            display: none;
          }
          .corp-hero {
            background: linear-gradient(120deg, #091f3c 0%, #0f3d6e 58%, #1a5ca3 100%);
            color: #ffffff;
            padding: 1.2rem 1.5rem;
            border-radius: 14px;
            margin-bottom: 1.25rem;
            box-shadow: 0 10px 26px rgba(11, 45, 82, 0.18);
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 1rem;
            flex-wrap: wrap;
          }
          .corp-hero-brand {
            display: flex;
            align-items: center;
            gap: 0.95rem;
          }
          .corp-hero h2 {
            margin: 0;
            font-size: 1.4rem;
            font-weight: 700;
            letter-spacing: -0.01em;
            color: #ffffff;
          }
          .corp-hero p {
            margin: 0.2rem 0 0 0;
            font-size: 0.88rem;
            color: #cbd5e1;
          }
          .corp-hero-badge {
            background: rgba(255, 255, 255, 0.12);
            border: 1px solid rgba(255, 255, 255, 0.22);
            padding: 0.35rem 0.8rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            color: #e2e8f0;
          }
          .security-pill {
            display: inline-block;
            background: #ecfdf5;
            color: #065f46;
            border: 1px solid #a7f3d0;
            padding: 0.25rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
          }
          .kpi-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.85rem;
            margin-bottom: 0.4rem;
          }
          .kpi-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-left: 4px solid #0f3d6e;
            border-radius: 10px;
            padding: 0.75rem 1rem;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
          }
          .kpi-card.ded {
            border-left-color: #d97706;
          }
          .kpi-card.net {
            border-left-color: #059669;
            background: linear-gradient(180deg, #ffffff 0%, #f0fdf4 100%);
          }
          .kpi-label {
            font-size: 0.76rem;
            font-weight: 600;
            color: #64748b;
            text-transform: uppercase;
            letter-spacing: 0.04em;
          }
          .kpi-value {
            font-size: 1.28rem;
            font-weight: 800;
            color: #0f172a;
            margin-top: 0.2rem;
            font-variant-numeric: tabular-nums;
          }
          .kpi-card.net .kpi-value {
            color: #065f46;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_hero_banner(title: str, subtitle: str, badge: str = "") -> None:
    """Render sleek corporate header banner with SVG monogram badge."""
    svg_logo = (
        '<svg width="42" height="42" viewBox="0 0 42 42" fill="none" xmlns="http://www.w3.org/2000/svg">'
        '<rect width="42" height="42" rx="10" fill="rgba(255,255,255,0.14)" stroke="rgba(255,255,255,0.28)"/>'
        '<path d="M21 9L11 31H15.8L17.9 26H24.1L26.2 31H31L21 9ZM19.2 22.4L21 17.6L22.8 22.4H19.2Z" fill="#FFFFFF"/>'
        "</svg>"
    )
    badge_html = f'<div class="corp-hero-badge">{html.escape(badge)}</div>' if badge else ""
    st.markdown(
        f"""
        <div class="corp-hero">
          <div class="corp-hero-brand">
            {svg_logo}
            <div>
              <h2>{html.escape(title)}</h2>
              <p>{html.escape(subtitle)}</p>
            </div>
          </div>
          {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _decode_b64_to_bytes(b64_str: str) -> bytes | None:
    if not b64_str:
        return None
    try:
        return base64.b64decode(b64_str)
    except Exception:
        return None


def _resolve_pdf_password(
    employee: dict[str, Any],
    mode_override: str | None = None,
    custom_override: str | None = None,
) -> tuple[str, str]:
    """Return (pdf_password, human_hint_for_email)."""
    mode = mode_override if mode_override is not None else str(employee.get("pdf_password_mode") or "none")
    if mode == "none":
        return "", ""
    if mode == "pan":
        pwd = str(employee.get("pan") or "").strip().upper()
        if pwd:
            return pwd, "Use your PAN number (uppercase) to unlock the PDF."
        return "", ""
    if mode == "custom":
        pwd = (custom_override if custom_override is not None else str(employee.get("pdf_custom_password") or "")).strip()
        return pwd, "Use the confidential payroll PDF password shared with you by HR."
    return "", ""


def _safe_filename_slug(text: str, fallback: str = "Document") -> str:
    """Sanitize a user-provided label into a portable, safe filename component."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(text or "").strip())
    cleaned = cleaned.strip("._-")
    return cleaned or fallback


def _safe_cell_float(val: Any) -> float:
    """Safely convert a DataEditor cell value (including NaN/pd.NA/None) to float."""
    if val is None or not pd.notna(val):
        return 0.0
    try:
        num = float(val)
    except (TypeError, ValueError):
        return 0.0
    return num if pd.notna(num) else 0.0


def _clear_session_auth() -> None:
    """Wipe sensitive cryptographic material from session state."""
    for key in list(st.session_state.keys()):
        if key.startswith(("auth_", "slip_", "active_slip_", "inv_", "active_inv_", "batch_", "studio_", "dir_", "pending_")):
            del st.session_state[key]


def render_auth_portal(db: PayrollDatabase) -> None:
    """Render clean, centered corporate login, registration, and password recovery portal."""
    _, center_col, _ = st.columns([0.8, 1.8, 0.8])
    with center_col:
        _render_hero_banner(
            "AIVEDIX PRIVATE LIMITED",
            "Corporate Payroll & Invoice Portal",
            "🔒 Encrypted Portal",
        )

        if st.session_state.get("pending_recovery_key"):
            rec_key = st.session_state["pending_recovery_key"]
            reg_id = st.session_state.get("pending_recovery_user", "")
            st.success(f"Account '{reg_id}' created successfully!")
            st.warning("Save this one-time **Recovery Key** safely in case you ever need to reset your password:")
            st.code(rec_key, language="text")
            if st.button("Continue to Workspace", type="primary", width="stretch"):
                st.session_state.pop("pending_recovery_key", None)
                st.session_state.pop("pending_recovery_user", None)
                st.rerun()
            return

        tab_login, tab_register, tab_recover = st.tabs(["Sign In", "Create ID", "Reset Password"])

        with tab_login:
            with st.form("login_form", clear_on_submit=False):
                login_id = st.text_input("User ID", placeholder="Enter your User ID")
                login_pwd = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign In", type="primary", width="stretch")

            if submitted:
                try:
                    auth = db.authenticate_user(login_id, login_pwd)
                    st.session_state["auth_user_id"] = auth["user_id"]
                    st.session_state["auth_full_name"] = auth["full_name"]
                    st.session_state["auth_dek"] = auth["dek"]
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

        with tab_register:
            with st.form("register_form", clear_on_submit=False):
                reg_id = st.text_input("User ID", placeholder="e.g. user_a")
                reg_name = st.text_input("Full Name", placeholder="e.g. User A")
                reg_pwd = st.text_input("Password", type="password", placeholder="Min 10 chars (A-Z, a-z, 0-9, symbol)")
                reg_pwd_confirm = st.text_input("Confirm Password", type="password", placeholder="Re-enter password")
                reg_submit = st.form_submit_button("Create Account", type="primary", width="stretch")

            if reg_submit:
                if reg_pwd != reg_pwd_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        created = db.register_user(reg_id, reg_name, reg_pwd)
                        st.session_state["auth_user_id"] = created["user_id"]
                        st.session_state["auth_full_name"] = created["full_name"]
                        st.session_state["auth_dek"] = created["dek"]
                        st.session_state["pending_recovery_key"] = created["recovery_key"]
                        st.session_state["pending_recovery_user"] = created["user_id"]
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))

        with tab_recover:
            with st.form("recover_form"):
                rec_uid = st.text_input("User ID")
                rec_key_in = st.text_input("Recovery Key", placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX")
                rec_new_pwd = st.text_input("New Password", type="password")
                rec_confirm = st.text_input("Confirm New Password", type="password")
                rec_submit = st.form_submit_button("Reset Password", type="primary", width="stretch")

            if rec_submit:
                if rec_new_pwd != rec_confirm:
                    st.error("New passwords do not match.")
                else:
                    try:
                        db.recover_user_password(rec_uid, rec_key_in, rec_new_pwd)
                        st.success("Password reset successfully! Please sign in.")
                    except DatabaseError as exc:
                        st.error(str(exc))


def _sync_slip_state_from_profile(
    emp: dict[str, Any] | None,
    earning_cols: list[str],
    deduction_cols: list[str],
) -> None:
    """Populate workbench input fields cleanly whenever the selected employee changes."""
    data = emp or {}
    st.session_state["active_slip_internal_code"] = str(data.get("employee_code") or "")
    st.session_state["slip_full_name"] = str(data.get("full_name") or "")
    st.session_state["slip_designation"] = str(data.get("designation") or "")
    st.session_state["slip_department"] = str(data.get("department") or "")
    st.session_state["slip_location"] = str(data.get("location") or "")
    st.session_state["slip_email"] = str(data.get("email") or "")
    st.session_state["slip_receiver_email"] = str(data.get("email") or "")
    st.session_state["slip_phone"] = str(data.get("phone") or "")
    st.session_state["slip_pan"] = str(data.get("pan") or "")
    st.session_state["slip_bank_name"] = str(data.get("bank_name") or "")
    st.session_state["slip_bank_account"] = str(data.get("bank_account") or "")
    st.session_state["slip_ifsc"] = str(data.get("ifsc_code") or "")
    st.session_state["slip_uan"] = str(data.get("uan_pf") or "")
    st.session_state["slip_esic"] = str(data.get("esic_no") or "")
    pdf_mode = str(data.get("pdf_password_mode") or "none")
    if pdf_mode not in ("none", "pan", "custom"):
        pdf_mode = "none"
    st.session_state["slip_pdf_mode"] = pdf_mode
    st.session_state["slip_pdf_mode_sel"] = pdf_mode
    st.session_state["slip_pdf_custom"] = str(data.get("pdf_custom_password") or "")
    st.session_state["slip_pdf_custom_in"] = str(data.get("pdf_custom_password") or "")

    def_earn = data.get("default_earnings") or {}
    def_ded = data.get("default_deductions") or {}
    for idx, col in enumerate(earning_cols):
        st.session_state[f"slip_earn_{idx}"] = float(def_earn.get(col, 0.0) or 0.0)
    for idx, col in enumerate(deduction_cols):
        st.session_state[f"slip_ded_{idx}"] = float(def_ded.get(col, 0.0) or 0.0)


def _render_email_dispatch_inputs(
    company: dict[str, Any],
    *,
    key_prefix: str,
    receiver_key: str | None = None,
    default_receiver: str = "",
) -> dict[str, Any]:
    """Render shared Sender/Receiver/SMTP credentials form fields cleanly."""
    secret_smtp = resolve_secret_smtp_fallback()
    default_sender = str(company.get("email_sender") or secret_smtp.get("SMTP_SENDER") or "")
    default_smtp_pwd = str(company.get("smtp_password") or secret_smtp.get("SMTP_PASSWORD") or "")
    default_host = str(company.get("smtp_host") or secret_smtp.get("SMTP_HOST") or "")
    default_port = int(company.get("smtp_port") or secret_smtp.get("SMTP_PORT") or 587)

    em_c1, em_c2 = st.columns(2)
    sender_email_in = em_c1.text_input(
        "Sender Email *",
        value=default_sender,
        placeholder="e.g. a@example.com",
        key=f"{key_prefix}_sender_email",
    )
    if receiver_key:
        receiver_email_in = em_c2.text_input(
            "Receiver Email *",
            placeholder="e.g. b@example.com",
            key=receiver_key,
        )
    else:
        receiver_email_in = em_c2.text_input(
            "Receiver Email *",
            value=default_receiver,
            placeholder="e.g. b@example.com",
            key=f"{key_prefix}_receiver_email_in",
        )

    em_c3, em_c4 = st.columns(2)
    smtp_pwd_in = em_c3.text_input(
        "Sender Email App Password *",
        value=default_smtp_pwd,
        type="password",
        key=f"{key_prefix}_smtp_pwd",
    )
    cc_email_in = em_c4.text_input(
        "Optional CC Email",
        placeholder="e.g. c@example.com",
        key=f"{key_prefix}_cc_email",
    )

    inferred_host, inferred_port, inferred_ssl = infer_smtp_server(sender_email_in)
    with st.expander("SMTP Server Details"):
        s_c1, s_c2, s_c3 = st.columns([2, 1, 1])
        smtp_host_in = s_c1.text_input("SMTP Host", value=default_host or inferred_host, key=f"{key_prefix}_smtp_host")
        smtp_port_in = int(
            s_c2.number_input("Port", min_value=1, max_value=65535, value=default_port or inferred_port, key=f"{key_prefix}_smtp_port")
        )
        smtp_ssl_in = s_c3.checkbox("Use SSL (465)", value=bool(company.get("smtp_use_ssl") or inferred_ssl), key=f"{key_prefix}_smtp_ssl")
        remember_smtp = st.checkbox("Save Sender Email & App Password", value=False, key=f"{key_prefix}_remember_smtp")
        email_note_in = st.text_input("Custom Message in Email Body", placeholder="Optional note", key=f"{key_prefix}_email_note")

    return {
        "sender_email": sender_email_in,
        "receiver_email": receiver_email_in,
        "smtp_password": smtp_pwd_in,
        "cc_email": cc_email_in,
        "smtp_host": smtp_host_in,
        "smtp_port": smtp_port_in,
        "smtp_ssl": smtp_ssl_in,
        "remember_smtp": remember_smtp,
        "email_note": email_note_in,
    }


def render_sidebar(db: PayrollDatabase, user_id: str, full_name: str, dek: bytes, company: dict[str, Any]) -> None:
    """Render concise sidebar profile summary, password update, and sign-out."""
    with st.sidebar:
        st.markdown(f"### 👤 {full_name}")
        st.caption(f"ID: `{user_id}`")
        st.markdown("<span class='security-pill'>🔒 Encrypted Session</span>", unsafe_allow_html=True)
        st.divider()

        employees = db.list_employee_profiles(user_id, dek, active_only=True)
        st.metric("Saved Employees", len(employees))
        st.caption(f"**{company.get('company_name', 'Aivedix Pvt. Ltd.')}** • {company.get('currency_code', 'INR')}")

        with st.expander("🔐 Change Password"):
            with st.form("sb_pwd_form", clear_on_submit=True):
                cur_pwd = st.text_input("Current Password", type="password")
                new_pwd = st.text_input("New Password", type="password")
                cnf_pwd = st.text_input("Confirm New Password", type="password")
                if st.form_submit_button("Update Password", type="primary", width="stretch"):
                    if new_pwd != cnf_pwd:
                        st.error("New passwords do not match.")
                    else:
                        try:
                            db.change_user_password(user_id, cur_pwd, new_pwd)
                            st.success("Password updated.")
                        except DatabaseError as exc:
                            st.error(str(exc))

        st.divider()
        if st.button("🔓 Sign Out", width="stretch"):
            _clear_session_auth()
            st.rerun()


def render_salary_slip_studio(
    db: PayrollDatabase,
    user_id: str,
    dek: bytes,
    company: dict[str, Any],
) -> None:
    """Main Corporate Salary Slip Creator workbench with dropdown auto-fill, PDF download & Email send."""
    employees = db.list_employee_profiles(user_id, dek, active_only=True)
    emp_by_code = {e["employee_code"]: e for e in employees}
    earning_cols = list(company.get("earning_columns") or [])
    deduction_cols = list(company.get("deduction_columns") or [])
    currency_code = str(company.get("currency_code") or "INR")

    # Top Profile Selector Bar
    NEW_OPTION = "__NEW__"
    options = [NEW_OPTION] + [e["employee_code"] for e in employees]
    pending_code = st.session_state.pop("pending_select_emp_code", None)
    if pending_code and pending_code in emp_by_code:
        st.session_state["studio_profile_selector"] = pending_code
    elif st.session_state.get("studio_profile_selector") not in options:
        st.session_state["studio_profile_selector"] = NEW_OPTION

    def _format_emp_option(code: str) -> str:
        if code == NEW_OPTION:
            return "+ New Employee / Manual Entry"
        e = emp_by_code[code]
        desig = f" — {e['designation']}" if e.get("designation") else ""
        return f"{e['full_name']}{desig}"

    sel_col1, sel_col2, sel_col3 = st.columns([2.2, 1.0, 1.0])
    with sel_col1:
        selected_code = st.selectbox(
            "Select Employee Profile",
            options=options,
            format_func=_format_emp_option,
            key="studio_profile_selector",
        )
    with sel_col2:
        now_today = date.today()
        month_names = list(calendar.month_name)[1:]
        pay_month = st.selectbox("Pay Month", month_names, index=now_today.month - 1, key="studio_month")
    with sel_col3:
        pay_year = st.number_input("Pay Year", min_value=2000, max_value=2100, value=now_today.year, step=1, key="studio_year")

    # Sync auto-fill fields whenever dropdown selection or saved profile changes
    selected_emp = emp_by_code.get(selected_code)
    prev_code = st.session_state.get("active_slip_emp_code")
    emp_updated = str(selected_emp.get("updated_at") or "") if selected_emp else ""
    schema_sig = (selected_code, emp_updated, tuple(earning_cols), tuple(deduction_cols))
    if st.session_state.get("active_slip_schema_sig") != schema_sig or prev_code != selected_code:
        _sync_slip_state_from_profile(selected_emp, earning_cols, deduction_cols)
        st.session_state["active_slip_emp_code"] = selected_code
        st.session_state["active_slip_schema_sig"] = schema_sig

    # Optional quick column chooser right inside the studio
    with st.expander("⚙️ Customize Payslip Columns"):
        c_col1, c_col2 = st.columns(2)
        with c_col1:
            chosen_profile_cols = st.multiselect(
                "Employee & Banking Columns on Payslip",
                options=ALL_PROFILE_DISPLAY_COLUMNS,
                default=[c for c in company.get("profile_columns", []) if c in ALL_PROFILE_DISPLAY_COLUMNS],
                key="studio_profile_cols",
            )
            earn_text = st.text_area(
                "Earnings Columns (one per line)",
                value="\n".join(earning_cols),
                height=130,
                key="studio_earn_cols_text",
            )
        with c_col2:
            ded_text = st.text_area(
                "Deductions Columns (one per line)",
                value="\n".join(deduction_cols),
                height=130,
                key="studio_ded_cols_text",
            )
            if st.button("Save Column Layout Permanently", width="stretch"):
                new_earn = [line.strip() for line in earn_text.splitlines() if line.strip()]
                new_ded = [line.strip() for line in ded_text.splitlines() if line.strip()]
                if not new_earn:
                    st.error("At least 1 Earnings column is required.")
                else:
                    updated_company = dict(company)
                    updated_company["profile_columns"] = chosen_profile_cols or ["Employee Name", "Designation"]
                    updated_company["earning_columns"] = new_earn
                    updated_company["deduction_columns"] = new_ded
                    db.save_company_settings(user_id, dek, updated_company)
                    for k in ("active_slip_schema_sig", "studio_profile_cols", "studio_earn_cols_text", "studio_ded_cols_text"):
                        st.session_state.pop(k, None)
                    st.success("Column layout saved permanently!")
                    st.rerun()

    # Employee Auto-Filled Columns (hypothetical A/B/C suggestions; no Date of Joining, Employee ID, Tax Regime, LOP, Total Days)
    st.markdown("#### 1. Employee Details")
    r1c1, r1c2, r1c3, r1c4 = st.columns(4)
    full_name_val = r1c1.text_input("Full Name *", key="slip_full_name", placeholder="e.g. Employee A").strip()
    desig_val = r1c2.text_input("Designation", key="slip_designation", placeholder="e.g. Role A").strip()
    dept_val = r1c3.text_input("Department", key="slip_department", placeholder="e.g. Department B").strip()
    loc_val = r1c4.text_input("Location", key="slip_location", placeholder="e.g. City C").strip()

    r2c1, r2c2, r2c3, r2c4 = st.columns(4)
    email_val = r2c1.text_input("Employee Email", key="slip_email", placeholder="e.g. a@example.com").strip()
    phone_val = r2c2.text_input("Phone", key="slip_phone", placeholder="e.g. +00-0000000000").strip()
    pan_val = r2c3.text_input("PAN", key="slip_pan", placeholder="e.g. AAAAA0000A").strip().upper()
    bank_name_val = r2c4.text_input("Bank Name", key="slip_bank_name", placeholder="e.g. Bank A").strip()

    r3c1, r3c2, r3c3, r3c4 = st.columns(4)
    bank_acc_val = r3c1.text_input("Bank Account No.", key="slip_bank_account", placeholder="e.g. 000000000000").strip()
    ifsc_val = r3c2.text_input("IFSC Code", key="slip_ifsc", placeholder="e.g. BANK0000001").strip().upper()
    uan_val = r3c3.text_input("UAN / PF No.", key="slip_uan", placeholder="e.g. 000000000000").strip()
    esic_val = r3c4.text_input("ESIC No.", key="slip_esic", placeholder="Optional").strip()

    month_idx = month_names.index(pay_month) + 1

    # Salary Component Columns
    st.markdown("#### 2. Salary Breakdown")
    pay_col_left, pay_col_right = st.columns(2, gap="large")

    earnings_input: dict[str, float] = {}
    with pay_col_left:
        st.markdown(f"**Earnings ({currency_code})**")
        for idx, col_name in enumerate(earning_cols):
            earnings_input[col_name] = float(
                st.number_input(
                    col_name,
                    min_value=0.0,
                    step=500.0,
                    format="%.2f",
                    key=f"slip_earn_{idx}",
                )
            )

    deductions_input: dict[str, float] = {}
    with pay_col_right:
        st.markdown(f"**Deductions ({currency_code})**")
        for idx, col_name in enumerate(deduction_cols):
            deductions_input[col_name] = float(
                st.number_input(
                    col_name,
                    min_value=0.0,
                    step=100.0,
                    format="%.2f",
                    key=f"slip_ded_{idx}",
                )
            )

    opt_c1, opt_c2, opt_c3, opt_c4 = st.columns([1.1, 1.1, 1.3, 1.5])
    mask_acc_flag = opt_c1.checkbox("Mask Bank Account No.", value=True)
    pay_date_val = opt_c2.date_input("Pay Date", value=date.today()).strftime("%d-%b-%Y")
    payment_mode_val = opt_c3.selectbox(
        "Payment Mode",
        ["NEFT / Direct Bank Transfer", "IMPS / RTGS", "Cheque", "UPI / Corporate Wallet"],
    )
    remarks_val = opt_c4.text_input("Optional Remarks", placeholder="e.g. Note A")

    pay_period_str = f"{pay_month} {int(pay_year)}"
    internal_emp_code = st.session_state.get("active_slip_internal_code", "")
    ref_suffix = _safe_filename_slug(full_name_val.split(" ")[0] if full_name_val else "A", "A").upper()[:12]
    payslip_ref = f"SLIP-{int(pay_year)}{month_idx:02d}-{ref_suffix}"

    # Build employee snapshot
    current_employee: dict[str, Any] = {
        "employee_code": internal_emp_code,
        "full_name": full_name_val or "Employee A",
        "designation": desig_val,
        "department": dept_val,
        "location": loc_val,
        "email": email_val,
        "phone": phone_val,
        "pan": pan_val,
        "bank_name": bank_name_val,
        "bank_account": bank_acc_val,
        "ifsc_code": ifsc_val,
        "uan_pf": uan_val,
        "esic_no": esic_val,
        "pdf_password_mode": st.session_state.get("slip_pdf_mode_sel", st.session_state.get("slip_pdf_mode", "none")),
        "pdf_custom_password": st.session_state.get("slip_pdf_custom_in", st.session_state.get("slip_pdf_custom", "")),
        "default_earnings": earnings_input,
        "default_deductions": deductions_input,
        "is_active": True,
    }

    calc = calculate_payslip(
        earnings_input,
        deductions_input,
        currency_code=currency_code,
    )

    # Save / Update Permanent Profile Action
    save_col1, save_col2 = st.columns([1.2, 2.8], gap="medium")
    with save_col1:
        if st.button("💾 Save Profile Permanently", width="stretch"):
            if not full_name_val:
                st.error("Employee Full Name is required.")
            else:
                try:
                    saved_code = db.upsert_employee_profile(user_id, dek, current_employee)
                    st.session_state["active_slip_emp_code"] = saved_code
                    st.session_state["pending_select_emp_code"] = saved_code
                    st.session_state.pop("active_slip_schema_sig", None)
                    st.success(f"Profile for '{full_name_val}' saved!")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))
    with save_col2:
        st.markdown(
            f"""
            <div class="kpi-grid">
              <div class="kpi-card">
                <div class="kpi-label">Gross Earnings (A)</div>
                <div class="kpi-value">{html.escape(format_currency(calc.gross_earnings, currency_code))}</div>
              </div>
              <div class="kpi-card ded">
                <div class="kpi-label">Total Deductions (B)</div>
                <div class="kpi-value">{html.escape(format_currency(calc.total_deductions, currency_code))}</div>
              </div>
              <div class="kpi-card net">
                <div class="kpi-label">Net Salary Payable</div>
                <div class="kpi-value">{html.escape(format_currency(calc.net_pay, currency_code))}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()

    # Section 3: Security + PDF Download Button + Automated Email Send Option
    st.markdown("#### 3. Download PDF & Send Email")
    sec_c1, sec_c2 = st.columns([1.2, 1.8])
    pdf_mode_labels = {
        "none": "No PDF Password (Standard PDF)",
        "pan": "Protect PDF with Employee PAN (AES-256)",
        "custom": "Protect PDF with Custom Password (AES-256)",
    }
    if st.session_state.get("slip_pdf_mode_sel") not in pdf_mode_labels:
        st.session_state["slip_pdf_mode_sel"] = "none"
    chosen_pdf_mode = sec_c1.selectbox(
        "PDF Security Protection",
        options=list(pdf_mode_labels.keys()),
        format_func=lambda k: pdf_mode_labels[k],
        key="slip_pdf_mode_sel",
    )
    custom_pdf_pwd = ""
    if chosen_pdf_mode == "custom":
        custom_pdf_pwd = sec_c2.text_input(
            "Custom PDF Password",
            type="password",
            key="slip_pdf_custom_in",
        )
    elif chosen_pdf_mode == "pan":
        if pan_val:
            sec_c2.info(f"PDF will unlock with PAN: `{pan_val}`")
        else:
            sec_c2.warning("Enter employee PAN above to lock PDF with PAN.")

    effective_pdf_pwd, pdf_pwd_hint = _resolve_pdf_password(
        current_employee,
        mode_override=chosen_pdf_mode,
        custom_override=custom_pdf_pwd,
    )

    pdf_bytes = build_corporate_payslip_pdf(
        company=company,
        employee=current_employee,
        calc=calc,
        pay_period=pay_period_str,
        payslip_ref=payslip_ref,
        pay_date=pay_date_val,
        payment_mode=payment_mode_val,
        remarks=remarks_val,
        mask_account=mask_acc_flag,
        pdf_password=effective_pdf_pwd,
    )
    safe_name_slug = _safe_filename_slug(full_name_val, "Employee_A")
    safe_period_slug = _safe_filename_slug(pay_period_str, "Period")
    pdf_filename = f"Payslip_{safe_name_slug}_{safe_period_slug}.pdf"

    action_col_pdf, action_col_email = st.columns([1, 1.6], gap="large")

    with action_col_pdf:
        st.markdown("##### 📄 PDF Download Option")
        downloaded = st.download_button(
            label=f"⬇️ Download Corporate PDF ({'AES-256 Locked' if effective_pdf_pwd else 'PDF'})",
            data=pdf_bytes,
            file_name=pdf_filename,
            mime="application/pdf",
            type="primary",
            width="stretch",
        )
        if downloaded:
            db.record_payslip_generation(
                user_id,
                dek,
                employee_code=internal_emp_code or safe_name_slug,
                employee_name=current_employee["full_name"],
                pay_period=pay_period_str,
                payslip_ref=payslip_ref,
                gross_earnings=calc.gross_earnings,
                total_deductions=calc.total_deductions,
                net_pay=calc.net_pay,
                currency_code=currency_code,
                pdf_protected=bool(effective_pdf_pwd),
                snapshot={
                    "employee": current_employee,
                    "earnings": calc.earnings,
                    "deductions": calc.deductions,
                    "pay_date": pay_date_val,
                    "payment_mode": payment_mode_val,
                    "remarks": remarks_val,
                },
            )
            st.toast("Payslip PDF downloaded and saved to history!")

    with action_col_email:
        st.markdown("##### ✉️ Automated Email Send Option")
        email_cfg = _render_email_dispatch_inputs(company, key_prefix="slip", receiver_key="slip_receiver_email")

        if st.button("🚀 Send Salary Slip Email Automatically", type="primary", width="stretch"):
            try:
                if email_cfg["remember_smtp"]:
                    updated_cfg = dict(company)
                    updated_cfg["email_sender"] = email_cfg["sender_email"].strip()
                    updated_cfg["smtp_host"] = email_cfg["smtp_host"].strip()
                    updated_cfg["smtp_port"] = email_cfg["smtp_port"]
                    updated_cfg["smtp_use_ssl"] = email_cfg["smtp_ssl"]
                    updated_cfg["smtp_password"] = email_cfg["smtp_password"]
                    db.save_company_settings(user_id, dek, updated_cfg)

                send_payslip_email(
                    SmtpConfig(
                        sender_email=email_cfg["sender_email"],
                        password=email_cfg["smtp_password"],
                        host=email_cfg["smtp_host"],
                        port=email_cfg["smtp_port"],
                        use_ssl=email_cfg["smtp_ssl"],
                    ),
                    receiver_email=email_cfg["receiver_email"],
                    company_name=str(company.get("company_name") or "AIVEDIX PRIVATE LIMITED"),
                    employee_name=current_employee["full_name"],
                    employee_code=internal_emp_code or safe_name_slug,
                    pay_period=pay_period_str,
                    payslip_ref=payslip_ref,
                    net_pay=calc.net_pay,
                    currency_code=currency_code,
                    pdf_bytes=pdf_bytes,
                    pdf_filename=pdf_filename,
                    pdf_protected=bool(effective_pdf_pwd),
                    pdf_password_hint=pdf_pwd_hint,
                    custom_note=email_cfg["email_note"],
                    cc_email=email_cfg["cc_email"],
                )
                db.record_payslip_generation(
                    user_id,
                    dek,
                    employee_code=internal_emp_code or safe_name_slug,
                    employee_name=current_employee["full_name"],
                    pay_period=pay_period_str,
                    payslip_ref=payslip_ref,
                    gross_earnings=calc.gross_earnings,
                    total_deductions=calc.total_deductions,
                    net_pay=calc.net_pay,
                    currency_code=currency_code,
                    pdf_protected=bool(effective_pdf_pwd),
                    emailed_to=email_cfg["receiver_email"].strip(),
                    snapshot={
                        "employee": current_employee,
                        "earnings": calc.earnings,
                        "deductions": calc.deductions,
                    },
                )
                st.success(f"Salary slip emailed automatically to {email_cfg['receiver_email'].strip()}!")
            except EmailDispatchError as exc:
                st.error(str(exc))

    # Live Corporate Payslip Preview
    st.markdown("#### 4. Live Salary Slip Preview")
    preview_html = render_payslip_html(
        company=company,
        employee=current_employee,
        calc=calc,
        pay_period=pay_period_str,
        payslip_ref=payslip_ref,
        pay_date=pay_date_val,
        payment_mode=payment_mode_val,
        remarks=remarks_val,
        mask_account=mask_acc_flag,
    )
    st.html(preview_html)


def _sync_invoice_state_from_client(client: dict[str, Any] | None) -> None:
    """Populate invoice Bill-To fields whenever selected saved client changes."""
    data = client or {}
    st.session_state["active_inv_internal_code"] = str(data.get("client_code") or "")
    st.session_state["inv_client_name"] = str(data.get("client_name") or "")
    st.session_state["inv_client_address"] = str(data.get("address") or "")
    st.session_state["inv_place_of_supply"] = str(data.get("place_of_supply") or "")
    st.session_state["inv_country_of_supply"] = str(data.get("country_of_supply") or "")
    cur = str(data.get("currency_code") or "EUR")
    if cur not in CURRENCY_CONFIGS:
        cur = "EUR"
    st.session_state["inv_currency_sel"] = cur
    st.session_state["inv_client_email"] = str(data.get("email") or "")
    st.session_state["inv_receiver_email"] = str(data.get("email") or "")
    st.session_state["inv_cgst_rate"] = float(data.get("default_cgst") or 0.0)
    st.session_state["inv_sgst_rate"] = float(data.get("default_sgst") or 0.0)
    st.session_state["inv_igst_rate"] = float(data.get("default_igst") or 0.0)
    items = data.get("default_items") or [
        {"Item Description": "Service A", "SAC": "000000", "Amount": 100.0}
    ]
    st.session_state["inv_items_seed"] = items


def render_invoice_creator_tab(
    db: PayrollDatabase,
    user_id: str,
    dek: bytes,
    company: dict[str, Any],
) -> None:
    """Export / Tax Invoice Creator with automatic due-date and automatic value-in-words."""
    clients = db.list_client_profiles(user_id, dek)
    client_by_code = {c["client_code"]: c for c in clients}

    NEW_CLIENT = "__NEW_CLIENT__"
    cli_options = [NEW_CLIENT] + [c["client_code"] for c in clients]
    pending_cli = st.session_state.pop("pending_select_client_code", None)
    if pending_cli and pending_cli in cli_options:
        st.session_state["inv_client_selector"] = pending_cli
    elif st.session_state.get("inv_client_selector") not in cli_options:
        st.session_state["inv_client_selector"] = NEW_CLIENT

    def _fmt_client(code: str) -> str:
        if code == NEW_CLIENT:
            return "+ New Bill-To Client / Manual Entry"
        c = client_by_code[code]
        country = f" ({c['country_of_supply']})" if c.get("country_of_supply") else ""
        return f"{c['client_name']}{country}"

    sel_c1, sel_c2, sel_c3 = st.columns([2.1, 1.0, 1.0])
    selected_cli_code = sel_c1.selectbox(
        "Select Saved Bill-To Client",
        options=cli_options,
        format_func=_fmt_client,
        key="inv_client_selector",
    )
    inv_type = sel_c2.selectbox(
        "Invoice Type",
        ["EXPORT INVOICE", "TAX INVOICE", "PROFORMA INVOICE"],
        key="inv_type_sel",
    )
    suggested_no = db.next_invoice_number(user_id)
    if (
        "inv_no_in" not in st.session_state
        or st.session_state.get("inv_no_in") == st.session_state.get("inv_last_suggested_no")
    ):
        st.session_state["inv_no_in"] = suggested_no
    st.session_state["inv_last_suggested_no"] = suggested_no
    inv_no = sel_c3.text_input("Invoice No *", key="inv_no_in").strip() or suggested_no

    selected_client = client_by_code.get(selected_cli_code)
    cli_updated = str(selected_client.get("updated_at") or "") if selected_client else ""
    cli_sig = (selected_cli_code, cli_updated)
    if st.session_state.get("active_inv_client_sig") != cli_sig:
        _sync_invoice_state_from_client(selected_client)
        st.session_state["active_inv_client_sig"] = cli_sig

    st.markdown("#### 1. Bill To & Supply Details")
    i_c1, i_c2, i_c3, i_c4, i_c5 = st.columns([1.0, 0.9, 1.0, 1.1, 1.3])
    issue_dt = i_c1.date_input("Issue Date", value=date.today(), key="inv_issue_dt")
    due_days = int(
        i_c2.number_input(
            "Due in (Days)",
            min_value=0,
            max_value=365,
            value=7,
            step=1,
            key="inv_due_days",
        )
    )
    due_dt = issue_dt + timedelta(days=due_days)
    i_c3.text_input("Auto Due Date", value=due_dt.strftime("%d-%m-%Y"), disabled=True)

    cur_codes = list(CURRENCY_CONFIGS.keys())
    if st.session_state.get("inv_currency_sel") not in cur_codes:
        st.session_state["inv_currency_sel"] = "EUR"
    inv_currency = i_c4.selectbox(
        "Currency",
        options=cur_codes,
        format_func=lambda k: f"{k} — {CURRENCY_CONFIGS[k]['display_name']}",
        key="inv_currency_sel",
    )
    client_email_val = i_c5.text_input("Client Email", key="inv_client_email", placeholder="e.g. b@example.com").strip()

    b_c1, b_c2 = st.columns([1.3, 1.7])
    with b_c1:
        client_name_val = st.text_input(
            "Bill To Client Name *",
            key="inv_client_name",
            placeholder="e.g. Client B",
        ).strip()
        place_supply = st.text_input("Place of Supply", key="inv_place_of_supply", placeholder="e.g. City C").strip()
        country_supply = st.text_input("Country of Supply", key="inv_country_of_supply", placeholder="e.g. Country C").strip()
    with b_c2:
        client_addr_val = st.text_area(
            "Bill To Address",
            key="inv_client_address",
            height=136,
            placeholder="e.g. Address Line A\n00000 City C\nCountry C",
        )

    st.markdown("#### 2. Line Items, Tax & Exchange Rate")
    seed_rows = st.session_state.get("inv_items_seed") or [
        {"Item Description": "Service A", "SAC": "000000", "Amount": 100.0}
    ]
    items_df = pd.DataFrame(seed_rows)
    edited_items_df = st.data_editor(
        items_df,
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        column_config={
            "Item Description": st.column_config.TextColumn("Item Description", width="large", required=True),
            "SAC": st.column_config.TextColumn("SAC", width="small"),
            "Amount": st.column_config.NumberColumn(f"Amount ({CURRENCY_CONFIGS[inv_currency]['short_label']})", min_value=0.0, step=100.0),
        },
        key=f"inv_items_editor_{selected_cli_code}_{cli_updated}",
    )

    t_c1, t_c2, t_c3, t_c4, t_c5 = st.columns([0.8, 0.8, 0.8, 1.3, 1.5])
    cgst_rate = float(t_c1.number_input("CGST (%)", min_value=0.0, max_value=50.0, step=0.5, key="inv_cgst_rate"))
    sgst_rate = float(t_c2.number_input("SGST (%)", min_value=0.0, max_value=50.0, step=0.5, key="inv_sgst_rate"))
    igst_rate = float(t_c3.number_input("IGST (%)", min_value=0.0, max_value=50.0, step=0.5, key="inv_igst_rate"))

    auto_exch_date = issue_dt.strftime("%d %B %Y")
    if "inv_exch_date" not in st.session_state or (
        st.session_state.get("inv_last_issue_dt") != issue_dt
        and st.session_state.get("inv_exch_date") == st.session_state.get("inv_last_auto_exch_date")
    ):
        st.session_state["inv_exch_date"] = auto_exch_date
    st.session_state["inv_last_issue_dt"] = issue_dt
    st.session_state["inv_last_auto_exch_date"] = auto_exch_date
    exch_date_str = t_c4.text_input(
        "Exchange Rate Date",
        placeholder="e.g. DD Month YYYY",
        key="inv_exch_date",
    ).strip()
    exch_rate_str = t_c5.text_input(
        "Exchange Rate (Optional)",
        placeholder="e.g. 1 EUR = INR 90.00",
        key="inv_exch_rate",
    ).strip()

    default_terms_auto = (
        f"To be paid in full in maximum {due_days} days after receiving the invoice. "
        "This is a digital invoice and signature is not required."
    )
    stored_terms = str(company.get("invoice_terms") or "").strip()
    terms_value = (
        default_terms_auto
        if (not stored_terms or "To be paid in full in maximum 7 days" in stored_terms)
        else stored_terms
    )

    company_decl = str(company.get("invoice_declaration") or "")
    if "inv_decl_text" not in st.session_state or (
        st.session_state.get("inv_last_company_decl") != company_decl
        and st.session_state.get("inv_decl_text") == st.session_state.get("inv_last_company_decl")
    ):
        st.session_state["inv_decl_text"] = company_decl
    st.session_state["inv_last_company_decl"] = company_decl

    with st.expander("Declaration, Important Terms & Custom Words Override"):
        words_override = st.text_input(
            "Custom Value in Words Override (leave blank for automatic words)",
            placeholder="Optional custom language words",
            key="inv_words_override",
        ).strip()
        inv_decl = st.text_area(
            "Declaration",
            height=75,
            key="inv_decl_text",
        )
        inv_terms = st.text_input(
            "Important Terms",
            value=terms_value,
            key=f"inv_terms_text_{due_days}",
        )

    raw_items = [
        {
            "description": str(r.get("Item Description")) if pd.notna(r.get("Item Description")) else "",
            "sac": str(r.get("SAC")) if pd.notna(r.get("SAC")) else "",
            "amount": _safe_cell_float(r.get("Amount")),
        }
        for _, r in edited_items_df.iterrows()
    ]
    inv_calc = calculate_invoice(
        raw_items,
        cgst_rate=cgst_rate,
        sgst_rate=sgst_rate,
        igst_rate=igst_rate,
        currency_code=inv_currency,
        words_override=words_override,
    )

    sanitized_default_items = [
        {"Item Description": it["description"], "SAC": it["sac"], "Amount": it["amount"]}
        for it in raw_items
        if it["description"] or it["amount"] > 0
    ]

    internal_cli_code = st.session_state.get("active_inv_internal_code", "")
    save_cli_c1, save_cli_c2 = st.columns([1.4, 2.6], gap="medium")
    with save_cli_c1:
        save_btn_col, del_btn_col = (
            st.columns([1.3, 1.0]) if selected_cli_code != NEW_CLIENT else (st.container(), None)
        )
        if save_btn_col.button("💾 Save Client Permanently", width="stretch", key="inv_save_client_btn"):
            if not client_name_val:
                st.error("Bill To Client Name is required.")
            else:
                try:
                    saved_cli = db.upsert_client_profile(
                        user_id,
                        dek,
                        {
                            "client_code": internal_cli_code,
                            "client_name": client_name_val,
                            "address": client_addr_val,
                            "place_of_supply": place_supply,
                            "country_of_supply": country_supply,
                            "currency_code": inv_currency,
                            "email": client_email_val,
                            "default_items": sanitized_default_items,
                            "default_cgst": cgst_rate,
                            "default_sgst": sgst_rate,
                            "default_igst": igst_rate,
                        },
                    )
                    st.session_state["pending_select_client_code"] = saved_cli
                    st.session_state.pop("active_inv_client_sig", None)
                    st.success(f"Client '{client_name_val}' saved!")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))
        if del_btn_col is not None and del_btn_col.button("🗑️ Delete Client", width="stretch", key="inv_delete_client_btn"):
            db.delete_client_profile(user_id, selected_cli_code)
            st.session_state["pending_select_client_code"] = NEW_CLIENT
            st.session_state.pop("active_inv_client_sig", None)
            st.success("Saved client deleted.")
            st.rerun()
    with save_cli_c2:
        total_gst = inv_calc.cgst_amount + inv_calc.sgst_amount + inv_calc.igst_amount
        st.markdown(
            f"""
            <div class="kpi-grid">
              <div class="kpi-card">
                <div class="kpi-label">Taxable Value</div>
                <div class="kpi-value">{html.escape(format_invoice_number(inv_calc.taxable_value, with_symbol=True, currency_code=inv_currency))}</div>
              </div>
              <div class="kpi-card ded">
                <div class="kpi-label">Total Tax (GST)</div>
                <div class="kpi-value">{html.escape(format_invoice_number(total_gst, with_symbol=True, currency_code=inv_currency))}</div>
              </div>
              <div class="kpi-card net">
                <div class="kpi-label">Total Amount Due</div>
                <div class="kpi-value">{html.escape(format_invoice_number(inv_calc.total_amount_due, with_symbol=True, currency_code=inv_currency))}</div>
              </div>
            </div>
            <div style="font-size:0.86rem;color:#334155;margin-top:0.25rem;">
              <strong>Value in Words:</strong> {html.escape(inv_calc.total_words)}
            </div>
            """,
            unsafe_allow_html=True,
        )

    issue_str = issue_dt.strftime("%d-%m-%Y")
    due_str = due_dt.strftime("%d-%m-%Y")
    invoice_payload = {
        "invoice_type": inv_type,
        "invoice_no": inv_no,
        "issue_date": issue_str,
        "due_date": due_str,
        "place_of_supply": place_supply,
        "country_of_supply": country_supply,
        "currency_code": inv_currency,
        "client_name": client_name_val or "Client B",
        "client_address": client_addr_val,
        "exchange_rate_date": exch_date_str,
        "exchange_rate_text": exch_rate_str,
        "declaration": inv_decl,
        "terms": inv_terms,
    }

    st.divider()
    st.markdown("#### 3. Download Invoice PDF & Send Email")
    inv_pdf_pwd = st.text_input("Optional Invoice PDF Password (AES-256)", type="password", key="inv_pdf_pwd")
    inv_pdf_bytes = build_export_invoice_pdf(
        company=company,
        invoice_data=invoice_payload,
        calc=inv_calc,
        pdf_password=inv_pdf_pwd.strip(),
    )
    inv_filename = f"Invoice_{_safe_filename_slug(inv_no, '1')}_{_safe_filename_slug(client_name_val, 'Client_B')}.pdf"

    inv_act_pdf, inv_act_email = st.columns([1, 1.6], gap="large")
    with inv_act_pdf:
        st.markdown("##### 📄 PDF Download Option")
        inv_dl = st.download_button(
            label=f"⬇️ Download {inv_type.title()} PDF",
            data=inv_pdf_bytes,
            file_name=inv_filename,
            mime="application/pdf",
            type="primary",
            width="stretch",
            key="inv_download_btn",
        )
        if inv_dl:
            db.record_invoice_generation(
                user_id,
                dek,
                invoice_no=inv_no,
                invoice_type=inv_type,
                client_name=invoice_payload["client_name"],
                issue_date=issue_str,
                due_date=due_str,
                total_amount=inv_calc.total_amount_due,
                currency_code=inv_currency,
                snapshot={**invoice_payload, "items": inv_calc.items},
            )
            st.toast(f"Invoice #{inv_no} downloaded and saved to history!")

    with inv_act_email:
        st.markdown("##### ✉️ Automated Email Send Option")
        inv_email_cfg = _render_email_dispatch_inputs(
            company,
            key_prefix="inv",
            receiver_key="inv_receiver_email",
        )
        if st.button("🚀 Send Invoice Email Automatically", type="primary", width="stretch", key="inv_send_btn"):
            try:
                if inv_email_cfg["remember_smtp"]:
                    updated_cfg = dict(company)
                    updated_cfg["email_sender"] = inv_email_cfg["sender_email"].strip()
                    updated_cfg["smtp_host"] = inv_email_cfg["smtp_host"].strip()
                    updated_cfg["smtp_port"] = inv_email_cfg["smtp_port"]
                    updated_cfg["smtp_use_ssl"] = inv_email_cfg["smtp_ssl"]
                    updated_cfg["smtp_password"] = inv_email_cfg["smtp_password"]
                    db.save_company_settings(user_id, dek, updated_cfg)

                send_invoice_email(
                    SmtpConfig(
                        sender_email=inv_email_cfg["sender_email"],
                        password=inv_email_cfg["smtp_password"],
                        host=inv_email_cfg["smtp_host"],
                        port=inv_email_cfg["smtp_port"],
                        use_ssl=inv_email_cfg["smtp_ssl"],
                    ),
                    receiver_email=inv_email_cfg["receiver_email"],
                    company_name=str(company.get("company_name") or "AIVEDIX PRIVATE LIMITED"),
                    invoice_type=inv_type,
                    invoice_no=inv_no,
                    client_name=invoice_payload["client_name"],
                    issue_date=issue_str,
                    due_date=due_str,
                    total_amount=inv_calc.total_amount_due,
                    currency_code=inv_currency,
                    pdf_bytes=inv_pdf_bytes,
                    pdf_filename=inv_filename,
                    custom_note=inv_email_cfg["email_note"],
                    cc_email=inv_email_cfg["cc_email"],
                )
                db.record_invoice_generation(
                    user_id,
                    dek,
                    invoice_no=inv_no,
                    invoice_type=inv_type,
                    client_name=invoice_payload["client_name"],
                    issue_date=issue_str,
                    due_date=due_str,
                    total_amount=inv_calc.total_amount_due,
                    currency_code=inv_currency,
                    emailed_to=inv_email_cfg["receiver_email"].strip(),
                    snapshot={**invoice_payload, "items": inv_calc.items},
                )
                st.success(f"Invoice #{inv_no} emailed automatically to {inv_email_cfg['receiver_email'].strip()}!")
            except EmailDispatchError as exc:
                st.error(str(exc))

    st.markdown("#### 4. Live Invoice Preview")
    st.html(render_invoice_html(company=company, invoice_data=invoice_payload, calc=inv_calc))


def render_batch_payroll_tab(
    db: PayrollDatabase,
    user_id: str,
    dek: bytes,
    company: dict[str, Any],
) -> None:
    """Multi-employee tabular payroll entry with auto-filled columns, bulk ZIP PDF & bulk Email."""
    st.subheader("Multi-Employee Columnar Payroll Sheet (Batch Payslips)")
    employees = db.list_employee_profiles(user_id, dek, active_only=True)
    if not employees:
        st.info("Save at least one candidate profile in the Salary Slip Studio or Candidate Profiles tab to run batch payroll.")
        return

    emp_map = {e["employee_code"]: e for e in employees}
    earning_cols = list(company.get("earning_columns") or [])
    deduction_cols = list(company.get("deduction_columns") or [])
    currency_code = str(company.get("currency_code") or "INR")

    b_c1, b_c2, b_c3 = st.columns([2.2, 1, 1])
    selected_codes = b_c1.multiselect(
        "Select Employees for Batch Payroll",
        options=[e["employee_code"] for e in employees],
        default=[e["employee_code"] for e in employees],
        format_func=lambda c: emp_map[c]["full_name"],
    )
    today = date.today()
    month_names = list(calendar.month_name)[1:]
    batch_month = b_c2.selectbox("Batch Month", month_names, index=today.month - 1, key="batch_m")
    batch_year = int(b_c3.number_input("Batch Year", min_value=2000, max_value=2100, value=today.year, key="batch_y"))

    if not selected_codes:
        st.warning("Select at least one employee above.")
        return

    m_idx = month_names.index(batch_month) + 1
    pay_period = f"{batch_month} {batch_year}"

    rows = []
    for code in selected_codes:
        emp = emp_map[code]
        row: dict[str, Any] = {
            "Send / Include": True,
            "Full Name": emp["full_name"],
            "Designation": emp.get("designation", ""),
            "Email": emp.get("email", ""),
        }
        for c in earning_cols:
            row[f"Earn: {c}"] = float((emp.get("default_earnings") or {}).get(c, 0.0))
        for c in deduction_cols:
            row[f"Ded: {c}"] = float((emp.get("default_deductions") or {}).get(c, 0.0))
        rows.append(row)

    df = pd.DataFrame(rows)
    disabled_cols = ["Full Name", "Designation", "Email"]
    st.caption("Repeating employee columns are auto-filled; edit any Earnings/Deductions amount column directly below:")
    batch_sig = zlib.crc32(repr((tuple(selected_codes), tuple(earning_cols), tuple(deduction_cols))).encode("utf-8"))
    edited_df = st.data_editor(
        df,
        disabled=disabled_cols,
        width="stretch",
        hide_index=True,
        key=f"batch_editor_{batch_sig}",
    )

    batch_mask = st.checkbox("Mask Bank Account No. on Batch PDFs", value=True)
    use_emp_pdf_rules = st.checkbox("Apply Each Employee's Saved PDF Password Protection", value=True)

    included_rows = edited_df[edited_df["Send / Include"].fillna(False).astype(bool)]
    st.write(f"**Selected Rows:** {len(included_rows)}")

    col_zip, col_bulk_email = st.columns([1, 1.5])
    with col_zip:
        if not included_rows.empty:
            zip_buf = io.BytesIO()
            seen_zip_names: set[str] = set()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for row_idx, r in included_rows.iterrows():
                    code = selected_codes[int(row_idx)]
                    emp = emp_map[code]
                    earn_dict = {c: _safe_cell_float(r.get(f"Earn: {c}")) for c in earning_cols}
                    ded_dict = {c: _safe_cell_float(r.get(f"Ded: {c}")) for c in deduction_cols}
                    calc = calculate_payslip(
                        earn_dict,
                        ded_dict,
                        currency_code=currency_code,
                    )
                    pwd, _ = _resolve_pdf_password(emp) if use_emp_pdf_rules else ("", "")
                    safe_n = _safe_filename_slug(emp["full_name"], "Employee_A")
                    ref = f"SLIP-{batch_year}{m_idx:02d}-{safe_n[:10].upper()}"
                    pdf_bytes = build_corporate_payslip_pdf(
                        company=company,
                        employee=emp,
                        calc=calc,
                        pay_period=pay_period,
                        payslip_ref=ref,
                        pay_date=today.strftime("%d-%b-%Y"),
                        mask_account=batch_mask,
                        pdf_password=pwd,
                    )
                    base_pdf = f"Payslip_{safe_n}_{batch_month}_{batch_year}"
                    entry_name = f"{base_pdf}.pdf"
                    suffix_idx = 2
                    while entry_name in seen_zip_names:
                        entry_name = f"{base_pdf}_{suffix_idx}.pdf"
                        suffix_idx += 1
                    seen_zip_names.add(entry_name)
                    zf.writestr(entry_name, pdf_bytes)

            st.download_button(
                f"⬇️ Download All {len(included_rows)} PDFs (ZIP)",
                data=zip_buf.getvalue(),
                file_name=f"Corporate_Payslips_{batch_month}_{batch_year}.zip",
                mime="application/zip",
                type="primary",
                width="stretch",
            )

    with col_bulk_email:
        secret_smtp = resolve_secret_smtp_fallback()
        sender = str(company.get("email_sender") or secret_smtp.get("SMTP_SENDER") or "")
        smtp_pwd = str(company.get("smtp_password") or secret_smtp.get("SMTP_PASSWORD") or "")
        b_sender = st.text_input("Batch Sender Email", value=sender, key="batch_sender")
        b_pwd = st.text_input("Batch Sender App Password", value=smtp_pwd, type="password", key="batch_smtp_pwd")
        if st.button("🚀 Send Batch Emails to All Selected Employees", width="stretch"):
            if not is_valid_email(b_sender) or not b_pwd:
                st.error("Enter a valid Batch Sender Email and SMTP App Password.")
            else:
                sent_count = 0
                errors = []
                inferred_h, inferred_p, inferred_s = infer_smtp_server(b_sender)
                smtp_cfg = SmtpConfig(
                    sender_email=b_sender,
                    password=b_pwd,
                    host=str(company.get("smtp_host") or inferred_h),
                    port=int(company.get("smtp_port") or inferred_p),
                    use_ssl=bool(company.get("smtp_use_ssl") or inferred_s),
                )
                for row_idx, r in included_rows.iterrows():
                    code = selected_codes[int(row_idx)]
                    emp = emp_map[code]
                    recv = str(emp.get("email") or "").strip()
                    if not is_valid_email(recv):
                        errors.append(f"{emp['full_name']}: missing/invalid email")
                        continue
                    earn_dict = {c: _safe_cell_float(r.get(f"Earn: {c}")) for c in earning_cols}
                    ded_dict = {c: _safe_cell_float(r.get(f"Ded: {c}")) for c in deduction_cols}
                    calc = calculate_payslip(
                        earn_dict,
                        ded_dict,
                        currency_code=currency_code,
                    )
                    pwd, hint = _resolve_pdf_password(emp) if use_emp_pdf_rules else ("", "")
                    safe_n = _safe_filename_slug(emp["full_name"], "Employee_A")
                    ref = f"SLIP-{batch_year}{m_idx:02d}-{safe_n[:10].upper()}"
                    pdf_bytes = build_corporate_payslip_pdf(
                        company=company,
                        employee=emp,
                        calc=calc,
                        pay_period=pay_period,
                        payslip_ref=ref,
                        pay_date=today.strftime("%d-%b-%Y"),
                        mask_account=batch_mask,
                        pdf_password=pwd,
                    )
                    try:
                        send_payslip_email(
                            smtp_cfg,
                            receiver_email=recv,
                            company_name=str(company.get("company_name") or "AIVEDIX PRIVATE LIMITED"),
                            employee_name=emp["full_name"],
                            employee_code=code,
                            pay_period=pay_period,
                            payslip_ref=ref,
                            net_pay=calc.net_pay,
                            currency_code=currency_code,
                            pdf_bytes=pdf_bytes,
                            pdf_filename=f"Payslip_{safe_n}_{batch_month}_{batch_year}.pdf",
                            pdf_protected=bool(pwd),
                            pdf_password_hint=hint,
                        )
                        db.record_payslip_generation(
                            user_id,
                            dek,
                            employee_code=code,
                            employee_name=emp["full_name"],
                            pay_period=pay_period,
                            payslip_ref=ref,
                            gross_earnings=calc.gross_earnings,
                            total_deductions=calc.total_deductions,
                            net_pay=calc.net_pay,
                            currency_code=currency_code,
                            pdf_protected=bool(pwd),
                            emailed_to=recv,
                        )
                        sent_count += 1
                    except EmailDispatchError as exc:
                        errors.append(f"{emp['full_name']}: {exc}")
                if sent_count:
                    st.success(f"Sent {sent_count} salary slip email(s) successfully!")
                if errors:
                    st.warning("Some rows failed: " + " | ".join(errors))


def render_profiles_directory_tab(
    db: PayrollDatabase,
    user_id: str,
    dek: bytes,
    company: dict[str, Any],
) -> None:
    """Manage permanent encrypted candidate/employee profiles."""
    st.subheader("Permanent Candidate / Employee Profiles Directory")
    employees = db.list_employee_profiles(user_id, dek, active_only=False)
    earning_cols = list(company.get("earning_columns") or [])
    deduction_cols = list(company.get("deduction_columns") or [])
    currency_code = str(company.get("currency_code") or "INR")

    if employees:
        summary_rows = []
        for e in employees:
            calc = calculate_payslip(
                e.get("default_earnings") or {},
                e.get("default_deductions") or {},
                currency_code=currency_code,
            )
            summary_rows.append(
                {
                    "Full Name": e["full_name"],
                    "Designation": e.get("designation", ""),
                    "Department": e.get("department", ""),
                    "Email": e.get("email", ""),
                    "PAN": e.get("pan", ""),
                    "Bank A/C": mask_sensitive_value(e.get("bank_account", "")),
                    "Default Net Pay": format_currency(calc.net_pay, currency_code),
                    "PDF Lock": e.get("pdf_password_mode", "none"),
                    "Status": "Active" if e.get("is_active", True) else "Archived",
                }
            )
        st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)
    else:
        st.info("No saved employee profiles yet. Add your first employee below!")

    st.divider()
    emp_map = {e["employee_code"]: e for e in employees}
    dir_options = ["__CREATE__"] + [e["employee_code"] for e in employees]
    pending_dir = st.session_state.pop("pending_dir_edit_sel", None)
    if pending_dir and pending_dir in dir_options:
        st.session_state["dir_edit_sel"] = pending_dir
    elif st.session_state.get("dir_edit_sel") not in dir_options:
        st.session_state["dir_edit_sel"] = "__CREATE__"
    edit_choice = st.selectbox(
        "Create New or Edit Existing Profile",
        options=dir_options,
        format_func=lambda x: "+ Create New Employee Profile" if x == "__CREATE__" else f"Edit: {emp_map[x]['full_name']}",
        key="dir_edit_sel",
    )
    editing = emp_map.get(edit_choice, {})

    with st.form(f"profile_directory_form_{edit_choice}"):
        c1, c2, c3, c4 = st.columns(4)
        f_name = c1.text_input("Full Name *", value=editing.get("full_name", ""), placeholder="e.g. Employee A")
        f_desig = c2.text_input("Designation", value=editing.get("designation", ""), placeholder="e.g. Role A")
        f_dept = c3.text_input("Department", value=editing.get("department", ""), placeholder="e.g. Department B")
        f_loc = c4.text_input("Location", value=editing.get("location", ""), placeholder="e.g. City C")

        c5, c6, c7, c8 = st.columns(4)
        f_email = c5.text_input("Email Address", value=editing.get("email", ""), placeholder="e.g. a@example.com")
        f_phone = c6.text_input("Phone", value=editing.get("phone", ""), placeholder="e.g. +00-0000000000")
        f_pan = c7.text_input("PAN", value=editing.get("pan", ""), placeholder="e.g. AAAAA0000A")
        f_bank = c8.text_input("Bank Name", value=editing.get("bank_name", ""), placeholder="e.g. Bank A")

        c9, c10, c11, c12 = st.columns(4)
        f_acc = c9.text_input("Bank Account No.", value=editing.get("bank_account", ""), placeholder="e.g. 000000000000")
        f_ifsc = c10.text_input("IFSC Code", value=editing.get("ifsc_code", ""), placeholder="e.g. BANK0000001")
        f_uan = c11.text_input("UAN / PF No.", value=editing.get("uan_pf", ""), placeholder="e.g. 000000000000")
        f_esic = c12.text_input("ESIC No.", value=editing.get("esic_no", ""))

        f_active = st.checkbox("Active Profile", value=bool(editing.get("is_active", True)))

        st.markdown("**Default Monthly Salary Amounts (Auto-Filled Every Time You Select This Employee)**")
        d_col1, d_col2 = st.columns(2)
        def_earn_saved = editing.get("default_earnings") or {}
        def_ded_saved = editing.get("default_deductions") or {}
        new_def_earn: dict[str, float] = {}
        new_def_ded: dict[str, float] = {}
        with d_col1:
            for col in earning_cols:
                new_def_earn[col] = float(
                    st.number_input(f"Default {col}", min_value=0.0, value=float(def_earn_saved.get(col, 0.0)), step=500.0)
                )
        with d_col2:
            for col in deduction_cols:
                new_def_ded[col] = float(
                    st.number_input(f"Default {col}", min_value=0.0, value=float(def_ded_saved.get(col, 0.0)), step=100.0)
                )

        p_c1, p_c2 = st.columns(2)
        modes = ["none", "pan", "custom"]
        cur_m = editing.get("pdf_password_mode", "none")
        if cur_m not in modes:
            cur_m = "none"
        f_pdf_mode = p_c1.selectbox(
            "Default PDF Password Rule",
            modes,
            index=modes.index(cur_m),
            format_func=lambda x: {
                "none": "No Password",
                "pan": "Employee PAN (AES-256)",
                "custom": "Custom Fixed Password (AES-256)",
            }[x],
        )
        f_pdf_custom = p_c2.text_input("Custom PDF Password (if selected)", value=editing.get("pdf_custom_password", ""), type="password")

        save_btn = st.form_submit_button("💾 Save Permanent Profile to Encrypted Vault", type="primary", width="stretch")
        if save_btn:
            try:
                db.upsert_employee_profile(
                    user_id,
                    dek,
                    {
                        "employee_code": editing.get("employee_code", ""),
                        "full_name": f_name,
                        "designation": f_desig,
                        "department": f_dept,
                        "location": f_loc,
                        "email": f_email,
                        "phone": f_phone,
                        "bank_name": f_bank,
                        "bank_account": f_acc,
                        "ifsc_code": f_ifsc,
                        "pan": f_pan,
                        "uan_pf": f_uan,
                        "esic_no": f_esic,
                        "is_active": f_active,
                        "default_earnings": new_def_earn,
                        "default_deductions": new_def_ded,
                        "pdf_password_mode": f_pdf_mode,
                        "pdf_custom_password": f_pdf_custom,
                    },
                )
                st.success(f"Profile for '{f_name}' saved permanently!")
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    if edit_choice != "__CREATE__":
        if st.button(f"🗑️ Delete '{emp_map[edit_choice]['full_name']}' Permanently"):
            db.delete_employee_profile(user_id, edit_choice)
            st.session_state["pending_dir_edit_sel"] = "__CREATE__"
            st.success("Profile deleted.")
            st.rerun()


def render_company_settings_tab(
    db: PayrollDatabase,
    user_id: str,
    dek: bytes,
    company: dict[str, Any],
) -> None:
    """Company branding, custom columns, currency, and SMTP email configuration."""
    st.subheader("Company Branding, Column Designer & Encrypted SMTP Config")

    with st.form("company_settings_form"):
        c1, c2 = st.columns(2)
        comp_name = c1.text_input("Company Legal Name *", value=str(company.get("company_name", "")))
        tagline = c2.text_input("Division / Tagline", value=str(company.get("tagline", "")))
        address = st.text_area("Registered Corporate Address", value=str(company.get("address", "")), height=70)

        a1, a2, a3, a4 = st.columns(4)
        short_address = a1.text_input("City / State Short Address", value=str(company.get("short_address", "")))
        comp_phone = a2.text_input("Company Phone(s)", value=str(company.get("phone", "")))
        comp_email = a3.text_input("Company Email", value=str(company.get("company_email", "")))
        website = a4.text_input("Company Website", value=str(company.get("website", "")))

        c3, c4, c5, c6 = st.columns(4)
        cin_val = c3.text_input("CIN", value=str(company.get("cin", "")))
        gstin_val = c4.text_input("GSTIN", value=str(company.get("gstin", "")))
        cur_codes = list(CURRENCY_CONFIGS.keys())
        cur_idx = cur_codes.index(company.get("currency_code", "INR")) if company.get("currency_code") in cur_codes else 0
        currency = c5.selectbox("Default Payslip Currency", cur_codes, index=cur_idx)
        accent = c6.color_picker("Corporate Accent Color", value=str(company.get("accent_color", "#0F3D6E")))

        st.divider()
        st.markdown("**Company Bank Details (Shown on Export / Tax Invoices)**")
        bk1, bk2, bk3, bk4 = st.columns(4)
        bank_name_cfg = bk1.text_input("Bank Name", value=str(company.get("bank_name", "")))
        bank_acc_cfg = bk2.text_input("Account Number", value=str(company.get("bank_account", "")))
        ifsc_cfg = bk3.text_input("IFSC Code", value=str(company.get("ifsc_code", "")))
        swift_cfg = bk4.text_input("SWIFT Code", value=str(company.get("swift_code", "")))
        bank_branch_cfg = st.text_input("Bank Branch Name & Address", value=str(company.get("bank_branch", "")))

        inv_decl_cfg = st.text_area("Default Invoice Declaration", value=str(company.get("invoice_declaration", "")), height=68)
        inv_terms_cfg = st.text_input("Default Invoice Important Terms", value=str(company.get("invoice_terms", "")))

        c7, c8 = st.columns(2)
        sig_name = c7.text_input("Payslip Signatory Name", value=str(company.get("signatory_name", "")))
        sig_title = c8.text_input("Payslip Signatory Designation", value=str(company.get("signatory_title", "")))
        footer_note = st.text_input("Payslip Footer Compliance Disclaimer", value=str(company.get("footer_note", "")))

        up1, up2 = st.columns(2)
        logo_file = up1.file_uploader("Upload Company Logo (PNG/JPG)", type=["png", "jpg", "jpeg"])
        sig_file = up2.file_uploader("Upload Authorized Signature Image (PNG/JPG)", type=["png", "jpg", "jpeg"])
        clear_images = st.checkbox("Remove Existing Logo & Signature Images", value=False)

        st.divider()
        st.markdown("**Column Configuration**")
        col_p, col_e, col_d = st.columns(3)
        prof_cols = col_p.multiselect(
            "Employee Summary Columns",
            options=ALL_PROFILE_DISPLAY_COLUMNS,
            default=[c for c in company.get("profile_columns", []) if c in ALL_PROFILE_DISPLAY_COLUMNS],
        )
        earn_lines = col_e.text_area(
            "Earnings Columns (1 per line)",
            value="\n".join(company.get("earning_columns", [])),
            height=150,
        )
        ded_lines = col_d.text_area(
            "Deductions Columns (1 per line)",
            value="\n".join(company.get("deduction_columns", [])),
            height=150,
        )

        st.divider()
        st.markdown("**Default Automated Email (SMTP) Settings (AES-256 Encrypted at Rest)**")
        s1, s2, s3, s4 = st.columns([1.8, 1.5, 0.8, 0.9])
        smtp_sender = s1.text_input("Default Sender Email", value=str(company.get("email_sender", "")))
        smtp_host = s2.text_input("SMTP Host (blank = auto-detect)", value=str(company.get("smtp_host", "")))
        smtp_port = int(s3.number_input("SMTP Port", min_value=1, max_value=65535, value=int(company.get("smtp_port", 587))))
        smtp_ssl = s4.checkbox("SSL (465)", value=bool(company.get("smtp_use_ssl", False)))
        smtp_pwd = st.text_input("SMTP Password / App Password", value=str(company.get("smtp_password", "")), type="password")

        if st.form_submit_button("💾 Save All Company & Column Settings", type="primary", width="stretch"):
            logo_b64 = "" if clear_images else str(company.get("logo_b64", ""))
            if logo_file is not None:
                logo_b64 = base64.b64encode(logo_file.getvalue()).decode("ascii")
            sig_b64 = "" if clear_images else str(company.get("signature_b64", ""))
            if sig_file is not None:
                sig_b64 = base64.b64encode(sig_file.getvalue()).decode("ascii")

            new_earn = [x.strip() for x in earn_lines.splitlines() if x.strip()]
            new_ded = [x.strip() for x in ded_lines.splitlines() if x.strip()]
            if not new_earn:
                st.error("At least 1 Earnings column is required.")
            else:
                cin_gst_joined = " | ".join(
                    p for p in (f"CIN: {cin_val.strip()}" if cin_val.strip() else "", f"GSTIN: {gstin_val.strip()}" if gstin_val.strip() else "") if p
                )
                db.save_company_settings(
                    user_id,
                    dek,
                    {
                        "company_name": comp_name.strip() or "AIVEDIX PRIVATE LIMITED",
                        "tagline": tagline.strip(),
                        "address": address.strip(),
                        "short_address": short_address.strip(),
                        "phone": comp_phone.strip(),
                        "company_email": comp_email.strip(),
                        "website": website.strip(),
                        "cin": cin_val.strip(),
                        "gstin": gstin_val.strip(),
                        "cin_gst": cin_gst_joined,
                        "tan_pan": str(company.get("tan_pan", "")),
                        "bank_name": bank_name_cfg.strip(),
                        "bank_account": bank_acc_cfg.strip(),
                        "bank_branch": bank_branch_cfg.strip(),
                        "ifsc_code": ifsc_cfg.strip(),
                        "swift_code": swift_cfg.strip(),
                        "invoice_declaration": inv_decl_cfg.strip(),
                        "invoice_terms": inv_terms_cfg.strip(),
                        "currency_code": currency,
                        "accent_color": accent,
                        "signatory_name": sig_name.strip(),
                        "signatory_title": sig_title.strip(),
                        "footer_note": footer_note.strip(),
                        "logo_b64": logo_b64,
                        "signature_b64": sig_b64,
                        "profile_columns": prof_cols or ["Employee Name", "Designation"],
                        "earning_columns": new_earn,
                        "deduction_columns": new_ded,
                        "email_sender": smtp_sender.strip(),
                        "smtp_host": smtp_host.strip(),
                        "smtp_port": smtp_port,
                        "smtp_use_ssl": smtp_ssl,
                        "smtp_password": smtp_pwd,
                    },
                )
                for k in (
                    "active_slip_schema_sig",
                    "studio_profile_cols",
                    "studio_earn_cols_text",
                    "studio_ded_cols_text",
                    "inv_decl_text",
                    "inv_last_company_decl",
                    "slip_sender_email",
                    "slip_smtp_pwd",
                    "slip_smtp_host",
                    "slip_smtp_port",
                    "slip_smtp_ssl",
                    "inv_sender_email",
                    "inv_smtp_pwd",
                    "inv_smtp_host",
                    "inv_smtp_port",
                    "inv_smtp_ssl",
                    "batch_sender",
                    "batch_smtp_pwd",
                ):
                    st.session_state.pop(k, None)
                for k in list(st.session_state.keys()):
                    if k.startswith("inv_terms_text_"):
                        st.session_state.pop(k, None)
                st.success("Company branding, columns, and encrypted SMTP configuration saved!")
                st.rerun()


def render_history_backup_tab(db: PayrollDatabase, user_id: str, dek: bytes) -> None:
    """Display payslip/invoice history, security audit log, and encrypted vault backup/restore."""
    st.subheader("History, Encrypted Backups & Security Audit Log")

    tab_hist, tab_inv_hist, tab_backup, tab_audit = st.tabs(
        ["📜 Issued Payslips", "🧾 Issued Invoices", "🛡️ Encrypted Backups", "🔍 Security Audit"]
    )

    with tab_hist:
        history = db.list_payslip_history(user_id, dek, limit=100)
        if not history:
            st.info("No payslips generated or emailed yet.")
        else:
            hist_rows = [
                {
                    "Name": h["employee_name"],
                    "Pay Period": h["pay_period"],
                    "Gross": format_currency(h["gross_earnings"], h["currency_code"]),
                    "Deductions": format_currency(h["total_deductions"], h["currency_code"]),
                    "Net Pay": format_currency(h["net_pay"], h["currency_code"]),
                    "AES PDF": "Yes" if h["pdf_protected"] else "No",
                    "Emailed To": h["emailed_to"] or "-",
                    "Timestamp (UTC)": h["created_at"][:19].replace("T", " "),
                }
                for h in history
            ]
            st.dataframe(pd.DataFrame(hist_rows), width="stretch", hide_index=True)

    with tab_inv_hist:
        inv_history = db.list_invoice_history(user_id, dek, limit=100)
        if not inv_history:
            st.info("No invoices generated or emailed yet.")
        else:
            inv_rows = [
                {
                    "Invoice No": h["invoice_no"],
                    "Type": h["invoice_type"],
                    "Client": h["client_name"],
                    "Issue Date": h["issue_date"],
                    "Due Date": h["due_date"],
                    "Total Amount": format_invoice_number(h["total_amount"], with_symbol=True, currency_code=h["currency_code"]),
                    "Emailed To": h["emailed_to"] or "-",
                    "Timestamp (UTC)": h["created_at"][:19].replace("T", " "),
                }
                for h in inv_history
            ]
            st.dataframe(pd.DataFrame(inv_rows), width="stretch", hide_index=True)

    with tab_backup:
        st.markdown(
            "Export your entire workspace (Company Settings + All Saved Employee Profiles) into an "
            "**AES-256-GCM password-encrypted `.vault` file**, or restore it anytime."
        )
        b_col1, b_col2 = st.columns(2, gap="large")
        with b_col1:
            st.markdown("##### Export Encrypted Backup")
            exp_pass = st.text_input("Backup Encryption Passphrase", type="password", key="vault_exp_pwd")
            if exp_pass:
                vault_bytes = encrypt_vault_export(db.export_user_vault_dict(user_id, dek), exp_pass)
                st.download_button(
                    "⬇️ Download Encrypted .vault Backup",
                    data=vault_bytes,
                    file_name=f"payroll_vault_{user_id}_{date.today().isoformat()}.vault",
                    mime="application/json",
                    type="primary",
                    width="stretch",
                )
            else:
                st.caption("Enter a passphrase above to generate the encrypted backup download.")

        with b_col2:
            st.markdown("##### Restore from Encrypted Backup")
            up_vault = st.file_uploader("Upload `.vault` File", type=["vault", "json"], key="vault_imp_file")
            imp_pass = st.text_input("Backup Decryption Passphrase", type="password", key="vault_imp_pwd")
            if st.button("Restore Profiles & Settings", width="stretch"):
                if up_vault is None or not imp_pass:
                    st.error("Select a `.vault` file and enter its passphrase.")
                else:
                    try:
                        decrypted = decrypt_vault_export(up_vault.getvalue(), imp_pass)
                        imported_count = db.import_user_vault_dict(user_id, dek, decrypted)
                        st.session_state.pop("active_slip_schema_sig", None)
                        st.success(f"Restored settings and {imported_count} employee profile(s)!")
                        st.rerun()
                    except SecurityError as exc:
                        st.error(str(exc))

    with tab_audit:
        logs = db.list_audit_logs(user_id, limit=50)
        if logs:
            st.dataframe(pd.DataFrame(logs), width="stretch", hide_index=True)
        else:
            st.info("No security events recorded yet.")


def main() -> None:
    """Application entrypoint."""
    inject_corporate_css()
    db = get_db()

    user_id = st.session_state.get("auth_user_id")
    dek = st.session_state.get("auth_dek")
    full_name = st.session_state.get("auth_full_name", "")

    if not user_id or not isinstance(dek, (bytes, bytearray)):
        render_auth_portal(db)
        return

    if st.session_state.get("pending_recovery_key"):
        render_auth_portal(db)
        return

    company = db.get_company_settings(user_id, bytes(dek))
    render_sidebar(db, user_id, full_name, bytes(dek), company)

    comp_title = str(company.get("company_name") or "AIVEDIX PRIVATE LIMITED")
    comp_sub = str(company.get("tagline") or "Registered Office • Pathankot, Punjab")
    _render_hero_banner(comp_title, comp_sub, f"ID: {user_id}")

    tab_studio, tab_invoice, tab_batch, tab_profiles, tab_company, tab_history = st.tabs(
        [
            "🧾 Salary Slip",
            "📄 Invoice Creator",
            "📊 Batch Sheet",
            "👥 Employees",
            "🏢 Company & SMTP",
            "📜 History & Backups",
        ]
    )

    with tab_studio:
        render_salary_slip_studio(db, user_id, bytes(dek), company)
    with tab_invoice:
        render_invoice_creator_tab(db, user_id, bytes(dek), company)
    with tab_batch:
        render_batch_payroll_tab(db, user_id, bytes(dek), company)
    with tab_profiles:
        render_profiles_directory_tab(db, user_id, bytes(dek), company)
    with tab_company:
        render_company_settings_tab(db, user_id, bytes(dek), company)
    with tab_history:
        render_history_backup_tab(db, user_id, bytes(dek))


if __name__ == "__main__":
    main()
