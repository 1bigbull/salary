"""Corporate Salary Slip Creator — Secure Enterprise Streamlit Application."""

from __future__ import annotations

import base64
import calendar
import html
import io
import zipfile
from datetime import date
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
    send_payslip_email,
)
from src.payroll import (
    ALL_PROFILE_DISPLAY_COLUMNS,
    CURRENCY_CONFIGS,
    calculate_payslip,
    format_currency,
    mask_sensitive_value,
)
from src.pdf_generator import build_corporate_payslip_pdf, render_payslip_html
from src.security import (
    SecurityError,
    decrypt_vault_export,
    encrypt_vault_export,
)

st.set_page_config(
    page_title="Aivedix Pvt. Ltd. — Salary Slip Creator",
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
    if mode == "emp_id":
        pwd = str(employee.get("employee_code") or "").strip().upper()
        return pwd, "Use your Employee ID (uppercase) to unlock the PDF."
    if mode == "pan":
        pwd = str(employee.get("pan") or "").strip().upper()
        if pwd:
            return pwd, "Use your PAN number (uppercase) to unlock the PDF."
        fallback = str(employee.get("employee_code") or "").strip().upper()
        return fallback, "PAN was blank, so your Employee ID (uppercase) unlocks the PDF."
    if mode == "custom":
        pwd = (custom_override if custom_override is not None else str(employee.get("pdf_custom_password") or "")).strip()
        return pwd, "Use the confidential payroll PDF password shared with you by HR."
    return "", ""


def _clear_session_auth() -> None:
    """Wipe sensitive cryptographic material from session state."""
    for key in list(st.session_state.keys()):
        if key.startswith(("auth_", "slip_", "active_slip_")):
            del st.session_state[key]


def render_auth_portal(db: PayrollDatabase) -> None:
    """Render clean, centered corporate login, registration, and password recovery portal."""
    _, center_col, _ = st.columns([0.8, 1.8, 0.8])
    with center_col:
        _render_hero_banner(
            "Aivedix Pvt. Ltd.",
            "Corporate Payroll & Salary Slip Portal",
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
                reg_id = st.text_input("User ID", placeholder="e.g. manjeet")
                reg_name = st.text_input("Full Name", placeholder="e.g. Manjeet")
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
    """Populate workbench input fields cleanly whenever the selected Employee ID changes."""
    data = emp or {}
    st.session_state["slip_emp_code"] = str(data.get("employee_code") or "")
    st.session_state["slip_full_name"] = str(data.get("full_name") or "")
    st.session_state["slip_designation"] = str(data.get("designation") or "")
    st.session_state["slip_department"] = str(data.get("department") or "")
    st.session_state["slip_location"] = str(data.get("location") or "")
    st.session_state["slip_doj"] = str(data.get("date_of_joining") or "")
    regime = str(data.get("tax_regime") or "New Regime")
    if regime not in ("New Regime", "Old Regime", "Not Applicable"):
        regime = "New Regime"
    st.session_state["slip_tax_regime"] = regime
    st.session_state["slip_tax_regime_sel"] = regime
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
    if pdf_mode not in ("none", "pan", "emp_id", "custom"):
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
            return "+ New Candidate / Manual Entry (Save as Profile)"
        e = emp_by_code[code]
        desig = f" — {e['designation']}" if e.get("designation") else ""
        return f"{code} | {e['full_name']}{desig}"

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
                    updated_company["profile_columns"] = chosen_profile_cols or ["Employee ID", "Employee Name"]
                    updated_company["earning_columns"] = new_earn
                    updated_company["deduction_columns"] = new_ded
                    db.save_company_settings(user_id, dek, updated_company)
                    for k in ("active_slip_schema_sig", "studio_profile_cols", "studio_earn_cols_text", "studio_ded_cols_text"):
                        st.session_state.pop(k, None)
                    st.success("Column layout saved permanently!")
                    st.rerun()

    # Employee Auto-Filled Columns
    st.markdown("#### 1. Employee Details")
    r1c1, r1c2, r1c3, r1c4 = st.columns(4)
    emp_code_val = r1c1.text_input("Employee ID *", key="slip_emp_code", placeholder="EMP-001").strip().upper()
    full_name_val = r1c2.text_input("Full Name *", key="slip_full_name", placeholder="Rahul Sharma").strip()
    desig_val = r1c3.text_input("Designation", key="slip_designation", placeholder="Senior Software Engineer").strip()
    dept_val = r1c4.text_input("Department", key="slip_department", placeholder="Engineering").strip()

    r2c1, r2c2, r2c3, r2c4 = st.columns(4)
    loc_val = r2c1.text_input("Location", key="slip_location", placeholder="Gurugram / Hybrid").strip()
    doj_val = r2c2.text_input("Date of Joining", key="slip_doj", placeholder="01-Apr-2023").strip()
    email_val = r2c3.text_input("Employee Email", key="slip_email", placeholder="rahul@company.com").strip()
    regime_opts = ["New Regime", "Old Regime", "Not Applicable"]
    cur_regime = st.session_state.get("slip_tax_regime", "New Regime")
    if cur_regime not in regime_opts:
        regime_opts.append(cur_regime)
    regime_val = r2c4.selectbox("Tax Regime", regime_opts, index=regime_opts.index(cur_regime), key="slip_tax_regime_sel")

    r3c1, r3c2, r3c3, r3c4, r3c5 = st.columns(5)
    bank_name_val = r3c1.text_input("Bank Name", key="slip_bank_name", placeholder="HDFC Bank").strip()
    bank_acc_val = r3c2.text_input("Bank Account No.", key="slip_bank_account", placeholder="50100XXXX1234").strip()
    ifsc_val = r3c3.text_input("IFSC Code", key="slip_ifsc", placeholder="HDFC0001234").strip().upper()
    pan_val = r3c4.text_input("PAN", key="slip_pan", placeholder="ABCDE1234F").strip().upper()
    uan_val = r3c5.text_input("UAN / PF No.", key="slip_uan", placeholder="100987654321").strip()

    r4c1, r4c2, r4c3, r4c4, r4c5 = st.columns(5)
    esic_val = r4c1.text_input("ESIC No.", key="slip_esic", placeholder="Optional").strip()
    phone_val = r4c2.text_input("Phone", key="slip_phone", placeholder="+91-98XXXXXXXX").strip()
    month_idx = month_names.index(pay_month) + 1
    days_in_month = calendar.monthrange(int(pay_year), month_idx)[1]
    total_days = int(r4c3.number_input("Total Days", min_value=1, max_value=31, value=days_in_month, step=1))
    lop_days = float(r4c4.number_input("LOP Days", min_value=0.0, max_value=float(total_days), value=0.0, step=0.5))
    paid_days = max(0.0, float(total_days) - lop_days)
    r4c5.metric("Paid Days", f"{paid_days:g} / {total_days}")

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

    opt_c1, opt_c2, opt_c3, opt_c4 = st.columns([1.2, 1.2, 1.3, 1.3])
    prorate_flag = opt_c1.checkbox("Pro-rate Earnings by Paid Days", value=False)
    mask_acc_flag = opt_c2.checkbox("Mask Bank Account No. on Slip", value=True)
    pay_date_val = opt_c3.date_input("Pay Date", value=date.today()).strftime("%d-%b-%Y")
    payment_mode_val = opt_c4.selectbox(
        "Payment Mode",
        ["NEFT / Direct Bank Transfer", "IMPS / RTGS", "Cheque", "UPI / Corporate Wallet"],
    )

    pay_period_str = f"{pay_month} {int(pay_year)}"
    default_ref = f"SLIP-{int(pay_year)}{month_idx:02d}-{emp_code_val or 'DRAFT'}"
    meta_c1, meta_c2 = st.columns([1, 2])
    payslip_ref = meta_c1.text_input("Payslip Reference ID", value=default_ref).strip() or default_ref
    remarks_val = meta_c2.text_input("Optional Remarks / Bonus Note", placeholder="e.g. Includes Q3 performance incentive")

    # Build temporary employee snapshot for calculation, preview, PDF & save
    current_employee: dict[str, Any] = {
        "employee_code": emp_code_val or "DRAFT",
        "full_name": full_name_val or "Employee Name",
        "designation": desig_val,
        "department": dept_val,
        "location": loc_val,
        "date_of_joining": doj_val,
        "tax_regime": regime_val,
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
        total_days=total_days,
        paid_days=paid_days,
        prorate_earnings=prorate_flag,
    )

    # Save / Update Permanent Profile Action
    save_col1, save_col2 = st.columns([1.2, 2.8], gap="medium")
    with save_col1:
        if st.button("💾 Save Profile Permanently", width="stretch"):
            try:
                saved_code = db.upsert_employee_profile(user_id, dek, current_employee)
                st.session_state["active_slip_emp_code"] = saved_code
                st.session_state["pending_select_emp_code"] = saved_code
                st.session_state.pop("active_slip_schema_sig", None)
                st.success(f"Profile '{saved_code}' saved!")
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
        "emp_id": "Protect PDF with Employee ID (AES-256)",
        "custom": "Protect PDF with Custom Password (AES-256)",
    }
    cur_pdf_mode = st.session_state.get("slip_pdf_mode", "none")
    if cur_pdf_mode not in pdf_mode_labels:
        cur_pdf_mode = "none"
    chosen_pdf_mode = sec_c1.selectbox(
        "PDF Security Protection",
        options=list(pdf_mode_labels.keys()),
        index=list(pdf_mode_labels.keys()).index(cur_pdf_mode),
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
        sec_c2.info(f"PDF will unlock with PAN: `{pan_val or '(PAN empty — falls back to Employee ID)'}`")
    elif chosen_pdf_mode == "emp_id":
        sec_c2.info(f"PDF will unlock with Employee ID: `{emp_code_val or 'DRAFT'}`")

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
        paid_days=paid_days,
        total_days=total_days,
        lop_days=lop_days,
        remarks=remarks_val,
        mask_account=mask_acc_flag,
        pdf_password=effective_pdf_pwd,
    )
    safe_period_slug = pay_period_str.replace(" ", "_")
    pdf_filename = f"Payslip_{current_employee['employee_code']}_{safe_period_slug}.pdf"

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
                employee_code=current_employee["employee_code"],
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
                    "paid_days": paid_days,
                    "total_days": total_days,
                    "lop_days": lop_days,
                    "remarks": remarks_val,
                },
            )
            st.toast("Payslip PDF downloaded and logged to Vault History!")

    with action_col_email:
        st.markdown("##### ✉️ Automated Email Send Option")
        secret_smtp = resolve_secret_smtp_fallback()
        default_sender = str(company.get("email_sender") or secret_smtp.get("SMTP_SENDER") or "")
        default_smtp_pwd = str(company.get("smtp_password") or secret_smtp.get("SMTP_PASSWORD") or "")
        default_host = str(company.get("smtp_host") or secret_smtp.get("SMTP_HOST") or "")
        default_port = int(company.get("smtp_port") or secret_smtp.get("SMTP_PORT") or 587)

        em_c1, em_c2 = st.columns(2)
        sender_email_in = em_c1.text_input("Sender Email *", value=default_sender, placeholder="hr@yourcompany.com")
        receiver_email_in = em_c2.text_input("Receiver Email *", placeholder="employee@domain.com", key="slip_receiver_email")

        em_c3, em_c4 = st.columns(2)
        smtp_pwd_in = em_c3.text_input(
            "Sender Email App Password *",
            value=default_smtp_pwd,
            type="password",
            help="Required by Gmail/Outlook/Zoho SMTP. You can save it encrypted in Company & SMTP Settings.",
        )
        cc_email_in = em_c4.text_input("Optional CC Email", placeholder="accounts@yourcompany.com")

        inferred_host, inferred_port, inferred_ssl = infer_smtp_server(sender_email_in)
        with st.expander("SMTP Server Details (Auto-Detected from Sender Email)"):
            s_c1, s_c2, s_c3 = st.columns([2, 1, 1])
            smtp_host_in = s_c1.text_input("SMTP Host", value=default_host or inferred_host)
            smtp_port_in = int(s_c2.number_input("Port", min_value=1, max_value=65535, value=default_port or inferred_port))
            smtp_ssl_in = s_c3.checkbox("Use SSL (465)", value=bool(company.get("smtp_use_ssl") or inferred_ssl))
            remember_smtp = st.checkbox("Save Sender Email & App Password (AES-256 Encrypted)", value=False)
            email_note_in = st.text_input("Custom Message in Email Body", placeholder="Optional message to employee")

        if st.button("🚀 Send Salary Slip Email Automatically", type="primary", width="stretch"):
            try:
                if remember_smtp:
                    updated_cfg = dict(company)
                    updated_cfg["email_sender"] = sender_email_in.strip()
                    updated_cfg["smtp_host"] = smtp_host_in.strip()
                    updated_cfg["smtp_port"] = smtp_port_in
                    updated_cfg["smtp_use_ssl"] = smtp_ssl_in
                    updated_cfg["smtp_password"] = smtp_pwd_in
                    db.save_company_settings(user_id, dek, updated_cfg)

                send_payslip_email(
                    SmtpConfig(
                        sender_email=sender_email_in,
                        password=smtp_pwd_in,
                        host=smtp_host_in,
                        port=smtp_port_in,
                        use_ssl=smtp_ssl_in,
                    ),
                    receiver_email=receiver_email_in,
                    company_name=str(company.get("company_name") or "Corporate Payroll"),
                    employee_name=current_employee["full_name"],
                    employee_code=current_employee["employee_code"],
                    pay_period=pay_period_str,
                    payslip_ref=payslip_ref,
                    net_pay=calc.net_pay,
                    currency_code=currency_code,
                    pdf_bytes=pdf_bytes,
                    pdf_filename=pdf_filename,
                    pdf_protected=bool(effective_pdf_pwd),
                    pdf_password_hint=pdf_pwd_hint,
                    custom_note=email_note_in,
                    cc_email=cc_email_in,
                )
                db.record_payslip_generation(
                    user_id,
                    dek,
                    employee_code=current_employee["employee_code"],
                    employee_name=current_employee["full_name"],
                    pay_period=pay_period_str,
                    payslip_ref=payslip_ref,
                    gross_earnings=calc.gross_earnings,
                    total_deductions=calc.total_deductions,
                    net_pay=calc.net_pay,
                    currency_code=currency_code,
                    pdf_protected=bool(effective_pdf_pwd),
                    emailed_to=receiver_email_in.strip(),
                    snapshot={
                        "employee": current_employee,
                        "earnings": calc.earnings,
                        "deductions": calc.deductions,
                    },
                )
                st.success(f"Salary slip emailed automatically to {receiver_email_in.strip()}!")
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
        paid_days=paid_days,
        total_days=total_days,
        lop_days=lop_days,
        remarks=remarks_val,
        mask_account=mask_acc_flag,
    )
    st.html(preview_html)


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

    b_c1, b_c2, b_c3, b_c4 = st.columns([2, 1, 1, 1])
    selected_codes = b_c1.multiselect(
        "Select Employee IDs for Batch Payroll",
        options=[e["employee_code"] for e in employees],
        default=[e["employee_code"] for e in employees],
        format_func=lambda c: f"{c} — {emp_map[c]['full_name']}",
    )
    today = date.today()
    month_names = list(calendar.month_name)[1:]
    batch_month = b_c2.selectbox("Batch Month", month_names, index=today.month - 1, key="batch_m")
    batch_year = int(b_c3.number_input("Batch Year", min_value=2000, max_value=2100, value=today.year, key="batch_y"))
    prorate_batch = b_c4.checkbox("Pro-rate Paid Days", value=False, key="batch_prorate")

    if not selected_codes:
        st.warning("Select at least one Employee ID above.")
        return

    m_idx = month_names.index(batch_month) + 1
    total_days = calendar.monthrange(batch_year, m_idx)[1]
    pay_period = f"{batch_month} {batch_year}"

    rows = []
    for code in selected_codes:
        emp = emp_map[code]
        row: dict[str, Any] = {
            "Send / Include": True,
            "Employee ID": code,
            "Full Name": emp["full_name"],
            "Designation": emp.get("designation", ""),
            "Email": emp.get("email", ""),
            "Paid Days": float(total_days),
        }
        for c in earning_cols:
            row[f"Earn: {c}"] = float((emp.get("default_earnings") or {}).get(c, 0.0))
        for c in deduction_cols:
            row[f"Ded: {c}"] = float((emp.get("default_deductions") or {}).get(c, 0.0))
        rows.append(row)

    df = pd.DataFrame(rows)
    disabled_cols = ["Employee ID", "Full Name", "Designation", "Email"]
    st.caption("Repeating employee columns are auto-filled; edit Paid Days or any Earnings/Deductions amount column directly below:")
    edited_df = st.data_editor(
        df,
        disabled=disabled_cols,
        width="stretch",
        hide_index=True,
        key="batch_editor",
    )

    batch_mask = st.checkbox("Mask Bank Account No. on Batch PDFs", value=True)
    use_emp_pdf_rules = st.checkbox("Apply Each Employee's Saved PDF Password Protection", value=True)

    included_rows = edited_df[edited_df["Send / Include"] == True]  # noqa: E712
    st.write(f"**Selected Rows:** {len(included_rows)}")

    col_zip, col_bulk_email = st.columns([1, 1.5])
    with col_zip:
        if not included_rows.empty:
            zip_buf = io.BytesIO()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for _, r in included_rows.iterrows():
                    code = str(r["Employee ID"])
                    emp = emp_map[code]
                    earn_dict = {c: float(r[f"Earn: {c}"] or 0.0) for c in earning_cols}
                    ded_dict = {c: float(r[f"Ded: {c}"] or 0.0) for c in deduction_cols}
                    p_days = float(r["Paid Days"] or total_days)
                    calc = calculate_payslip(
                        earn_dict,
                        ded_dict,
                        currency_code=currency_code,
                        total_days=total_days,
                        paid_days=p_days,
                        prorate_earnings=prorate_batch,
                    )
                    pwd, _ = _resolve_pdf_password(emp) if use_emp_pdf_rules else ("", "")
                    ref = f"SLIP-{batch_year}{m_idx:02d}-{code}"
                    pdf_bytes = build_corporate_payslip_pdf(
                        company=company,
                        employee=emp,
                        calc=calc,
                        pay_period=pay_period,
                        payslip_ref=ref,
                        pay_date=today.strftime("%d-%b-%Y"),
                        paid_days=p_days,
                        total_days=total_days,
                        lop_days=max(0.0, float(total_days) - p_days),
                        mask_account=batch_mask,
                        pdf_password=pwd,
                    )
                    zf.writestr(f"Payslip_{code}_{batch_month}_{batch_year}.pdf", pdf_bytes)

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
                for _, r in included_rows.iterrows():
                    code = str(r["Employee ID"])
                    emp = emp_map[code]
                    recv = str(emp.get("email") or "").strip()
                    if not is_valid_email(recv):
                        errors.append(f"{code}: missing/invalid email")
                        continue
                    earn_dict = {c: float(r[f"Earn: {c}"] or 0.0) for c in earning_cols}
                    ded_dict = {c: float(r[f"Ded: {c}"] or 0.0) for c in deduction_cols}
                    p_days = float(r["Paid Days"] or total_days)
                    calc = calculate_payslip(
                        earn_dict,
                        ded_dict,
                        currency_code=currency_code,
                        total_days=total_days,
                        paid_days=p_days,
                        prorate_earnings=prorate_batch,
                    )
                    pwd, hint = _resolve_pdf_password(emp) if use_emp_pdf_rules else ("", "")
                    ref = f"SLIP-{batch_year}{m_idx:02d}-{code}"
                    pdf_bytes = build_corporate_payslip_pdf(
                        company=company,
                        employee=emp,
                        calc=calc,
                        pay_period=pay_period,
                        payslip_ref=ref,
                        pay_date=today.strftime("%d-%b-%Y"),
                        paid_days=p_days,
                        total_days=total_days,
                        lop_days=max(0.0, float(total_days) - p_days),
                        mask_account=batch_mask,
                        pdf_password=pwd,
                    )
                    try:
                        send_payslip_email(
                            smtp_cfg,
                            receiver_email=recv,
                            company_name=str(company.get("company_name") or "Corporate Payroll"),
                            employee_name=emp["full_name"],
                            employee_code=code,
                            pay_period=pay_period,
                            payslip_ref=ref,
                            net_pay=calc.net_pay,
                            currency_code=currency_code,
                            pdf_bytes=pdf_bytes,
                            pdf_filename=f"Payslip_{code}_{batch_month}_{batch_year}.pdf",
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
                        errors.append(f"{code}: {exc}")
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
                    "Employee ID": e["employee_code"],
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
        st.info("No saved candidate profiles yet. Add your first candidate below!")

    st.divider()
    emp_map = {e["employee_code"]: e for e in employees}
    edit_choice = st.selectbox(
        "Create New or Edit Existing Profile",
        options=["__CREATE__"] + [e["employee_code"] for e in employees],
        format_func=lambda x: "+ Create New Candidate Profile" if x == "__CREATE__" else f"Edit: {x} — {emp_map[x]['full_name']}",
        key="dir_edit_sel",
    )
    editing = emp_map.get(edit_choice, {})

    with st.form("profile_directory_form"):
        c1, c2, c3, c4 = st.columns(4)
        f_code = c1.text_input("Employee ID *", value=editing.get("employee_code", ""), placeholder="EMP-001")
        f_name = c2.text_input("Full Name *", value=editing.get("full_name", ""), placeholder="Priya Nair")
        f_desig = c3.text_input("Designation", value=editing.get("designation", ""), placeholder="Product Manager")
        f_dept = c4.text_input("Department", value=editing.get("department", ""), placeholder="Product")

        c5, c6, c7, c8 = st.columns(4)
        f_loc = c5.text_input("Location", value=editing.get("location", ""), placeholder="Bengaluru")
        f_doj = c6.text_input("Date of Joining", value=editing.get("date_of_joining", ""), placeholder="15-Jan-2024")
        f_email = c7.text_input("Email Address", value=editing.get("email", ""), placeholder="priya@company.com")
        f_phone = c8.text_input("Phone", value=editing.get("phone", ""), placeholder="+91-98XXXXXXXX")

        c9, c10, c11, c12 = st.columns(4)
        f_bank = c9.text_input("Bank Name", value=editing.get("bank_name", ""), placeholder="ICICI Bank")
        f_acc = c10.text_input("Bank Account No.", value=editing.get("bank_account", ""))
        f_ifsc = c11.text_input("IFSC Code", value=editing.get("ifsc_code", ""))
        f_pan = c12.text_input("PAN", value=editing.get("pan", ""))

        c13, c14, c15, c16 = st.columns(4)
        f_uan = c13.text_input("UAN / PF No.", value=editing.get("uan_pf", ""))
        f_esic = c14.text_input("ESIC No.", value=editing.get("esic_no", ""))
        reg_choices = ["New Regime", "Old Regime", "Not Applicable"]
        cur_reg = editing.get("tax_regime", "New Regime")
        if cur_reg not in reg_choices:
            reg_choices.append(cur_reg)
        f_regime = c15.selectbox("Tax Regime", reg_choices, index=reg_choices.index(cur_reg))
        f_active = c16.checkbox("Active Profile", value=bool(editing.get("is_active", True)))

        st.markdown("**Default Monthly Salary Amounts (Auto-Filled Every Time You Select This ID)**")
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
        modes = ["none", "pan", "emp_id", "custom"]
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
                "emp_id": "Employee ID (AES-256)",
                "custom": "Custom Fixed Password (AES-256)",
            }[x],
        )
        f_pdf_custom = p_c2.text_input("Custom PDF Password (if selected)", value=editing.get("pdf_custom_password", ""), type="password")

        save_btn = st.form_submit_button("💾 Save Permanent Profile to Encrypted Vault", type="primary", width="stretch")
        if save_btn:
            try:
                saved = db.upsert_employee_profile(
                    user_id,
                    dek,
                    {
                        "employee_code": f_code,
                        "full_name": f_name,
                        "designation": f_desig,
                        "department": f_dept,
                        "location": f_loc,
                        "date_of_joining": f_doj,
                        "email": f_email,
                        "phone": f_phone,
                        "bank_name": f_bank,
                        "bank_account": f_acc,
                        "ifsc_code": f_ifsc,
                        "pan": f_pan,
                        "uan_pf": f_uan,
                        "esic_no": f_esic,
                        "tax_regime": f_regime,
                        "is_active": f_active,
                        "default_earnings": new_def_earn,
                        "default_deductions": new_def_ded,
                        "pdf_password_mode": f_pdf_mode,
                        "pdf_custom_password": f_pdf_custom,
                    },
                )
                st.success(f"Candidate profile '{saved}' saved permanently!")
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    if edit_choice != "__CREATE__":
        if st.button(f"🗑️ Delete Profile '{edit_choice}' Permanently"):
            db.delete_employee_profile(user_id, edit_choice)
            st.success(f"Deleted '{edit_choice}'.")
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

        c3, c4, c5, c6 = st.columns(4)
        cin_gst = c3.text_input("CIN / GSTIN", value=str(company.get("cin_gst", "")))
        tan_pan = c4.text_input("Company TAN / PAN", value=str(company.get("tan_pan", "")))
        cur_codes = list(CURRENCY_CONFIGS.keys())
        cur_idx = cur_codes.index(company.get("currency_code", "INR")) if company.get("currency_code") in cur_codes else 0
        currency = c5.selectbox("Currency", cur_codes, index=cur_idx)
        accent = c6.color_picker("Corporate Accent Color", value=str(company.get("accent_color", "#0F3D6E")))

        c7, c8 = st.columns(2)
        sig_name = c7.text_input("Signatory Name", value=str(company.get("signatory_name", "")))
        sig_title = c8.text_input("Signatory Designation", value=str(company.get("signatory_title", "")))
        footer_note = st.text_input("Footer Compliance Disclaimer", value=str(company.get("footer_note", "")))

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
                db.save_company_settings(
                    user_id,
                    dek,
                    {
                        "company_name": comp_name.strip() or "Corporate Payroll",
                        "tagline": tagline.strip(),
                        "address": address.strip(),
                        "cin_gst": cin_gst.strip(),
                        "tan_pan": tan_pan.strip(),
                        "currency_code": currency,
                        "accent_color": accent,
                        "signatory_name": sig_name.strip(),
                        "signatory_title": sig_title.strip(),
                        "footer_note": footer_note.strip(),
                        "logo_b64": logo_b64,
                        "signature_b64": sig_b64,
                        "profile_columns": prof_cols or ["Employee ID", "Employee Name"],
                        "earning_columns": new_earn,
                        "deduction_columns": new_ded,
                        "email_sender": smtp_sender.strip(),
                        "smtp_host": smtp_host.strip(),
                        "smtp_port": smtp_port,
                        "smtp_use_ssl": smtp_ssl,
                        "smtp_password": smtp_pwd,
                    },
                )
                for k in ("active_slip_schema_sig", "studio_profile_cols", "studio_earn_cols_text", "studio_ded_cols_text"):
                    st.session_state.pop(k, None)
                st.success("Company branding, columns, and encrypted SMTP configuration saved!")
                st.rerun()


def render_history_backup_tab(db: PayrollDatabase, user_id: str, dek: bytes) -> None:
    """Display payslip history, security audit log, and encrypted vault backup/restore."""
    st.subheader("Payslip History, Encrypted Backups & Security Audit Log")

    tab_hist, tab_backup, tab_audit = st.tabs(
        ["📜 Issued Payslip History", "🛡️ Encrypted Vault Backup / Restore", "🔍 Security Audit Log"]
    )

    with tab_hist:
        history = db.list_payslip_history(user_id, dek, limit=100)
        if not history:
            st.info("No payslips generated or emailed yet.")
        else:
            hist_rows = [
                {
                    "Ref": h["payslip_ref"],
                    "Employee ID": h["employee_code"],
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

    comp_title = str(company.get("company_name") or "Aivedix Pvt. Ltd.")
    comp_sub = str(company.get("tagline") or "Payroll & Compensation Management")
    _render_hero_banner(comp_title, comp_sub, f"ID: {user_id}")

    tab_studio, tab_batch, tab_profiles, tab_company, tab_history = st.tabs(
        [
            "🧾 Salary Slip",
            "📊 Batch Sheet",
            "👥 Employees",
            "🏢 Company & SMTP",
            "📜 History & Backups",
        ]
    )

    with tab_studio:
        render_salary_slip_studio(db, user_id, bytes(dek), company)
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
