"""Unified database persistence layer supporting local SQLite and cloud PostgreSQL/Supabase."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.payroll import (
    DEFAULT_DEDUCTION_COLUMNS,
    DEFAULT_EARNING_COLUMNS,
    DEFAULT_PROFILE_DISPLAY_COLUMNS,
)
from src.security import (
    MAX_FAILED_ATTEMPTS,
    SecurityError,
    create_user_crypto_bundle,
    decrypt_json_payload,
    decrypt_text,
    encrypt_json_payload,
    encrypt_text,
    hash_secret,
    is_account_locked,
    next_lockout_timestamp,
    rewrap_dek_with_new_password,
    unwrap_user_dek,
    utc_now_iso,
    validate_password_strength,
    validate_user_id,
    verify_secret,
)

DEFAULT_SQLITE_PATH = Path("data") / "payroll_vault.db"


class DatabaseError(Exception):
    """Raised on validation or persistence failures."""


def resolve_database_url(explicit_url: str | None = None) -> str | None:
    """Resolve optional PostgreSQL/Supabase URL from arg, env, or Streamlit secrets."""
    if explicit_url:
        return explicit_url.strip()
    env_url = os.environ.get("DATABASE_URL", "").strip()
    if env_url:
        return env_url
    try:
        import streamlit as st

        secret_url = st.secrets.get("DATABASE_URL", "")
        if isinstance(secret_url, str) and secret_url.strip():
            return secret_url.strip()
    except Exception:
        pass
    return None


def default_company_settings() -> dict[str, Any]:
    """Return default corporate configuration and column layout."""
    return {
        "company_name": "AIVEDIX PRIVATE LIMITED",
        "tagline": "Registered Office • Pathankot, Punjab",
        "address": "Abrol Nagar, Pathankot, Punjab, India - 145001",
        "short_address": "Pathankot, Punjab",
        "phone": "+91 9915780768  |  +91 78886 03476",
        "company_email": "info@aivedix.com",
        "website": "www.aivedix.com",
        "cin": "U62090PB2025PTC066401",
        "gstin": "03ABECA2577Q1ZB",
        "cin_gst": "CIN: U62090PB2025PTC066401 | GSTIN: 03ABECA2577Q1ZB",
        "tan_pan": "",
        "bank_name": "HDFC BANK LTD",
        "bank_account": "50200119007905",
        "bank_branch": "HDFC BANK LTD OPPOSITE BHARAT FLOUR MILLS, DALHOUSIE ROAD, PATHANKOT-145001, PUNJAB",
        "ifsc_code": "HDFC0002459",
        "swift_code": "HDFCINBB",
        "invoice_declaration": (
            "We hereby declare that this invoice shows the actual price of the services described and that all "
            "particulars are true and correct. This supply is made under LUT filed with the GST Department and "
            "is exempt from payment of Integrated Tax under IGST Act, 2017"
        ),
        "invoice_terms": (
            "To be paid in full in maximum 7 days after receiving the invoice. "
            "This is a digital invoice and signature is not required."
        ),
        "currency_code": "INR",
        "accent_color": "#0F3D6E",
        "signatory_name": "Authorized Signatory",
        "signatory_title": "",
        "logo_b64": "",
        "signature_b64": "",
        "email_sender": "",
        "smtp_host": "",
        "smtp_port": 587,
        "smtp_use_ssl": False,
        "smtp_password": "",
        "earning_columns": list(DEFAULT_EARNING_COLUMNS),
        "deduction_columns": list(DEFAULT_DEDUCTION_COLUMNS),
        "profile_columns": list(DEFAULT_PROFILE_DISPLAY_COLUMNS),
        "show_employer_note": True,
        "footer_note": (
            "This is a computer-generated payslip and does not require a physical signature. "
            "Strictly confidential."
        ),
    }


class PayrollDatabase:
    """Thread-safe repository supporting SQLite locally and PostgreSQL in cloud."""

    def __init__(
        self,
        sqlite_path: str | Path = DEFAULT_SQLITE_PATH,
        database_url: str | None = None,
    ) -> None:
        self.database_url = resolve_database_url(database_url)
        self.backend = "postgres" if self.database_url else "sqlite"
        env_sqlite = os.environ.get("PAYROLL_SQLITE_PATH", "").strip()
        resolved_sqlite = Path(env_sqlite) if (sqlite_path == DEFAULT_SQLITE_PATH and env_sqlite) else Path(sqlite_path)
        self.sqlite_path = resolved_sqlite
        if self.backend == "sqlite":
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        self.ensure_schema()

    @contextmanager
    def _connect(self) -> Iterator[tuple[Any, str]]:
        if self.backend == "postgres":
            import psycopg2
            from psycopg2.extras import RealDictCursor

            conn = psycopg2.connect(self.database_url, cursor_factory=RealDictCursor)
            try:
                yield conn, "postgres"
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self.sqlite_path, timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            try:
                yield conn, "sqlite"
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _adapt_sql(self, sql: str, backend: str) -> str:
        return sql.replace("?", "%s") if backend == "postgres" else sql

    def _execute(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
        fetch: str = "none",
    ) -> Any:
        with self._connect() as (conn, backend):
            adapted = self._adapt_sql(sql, backend)
            cur = conn.cursor()
            cur.execute(adapted, params)
            if fetch == "one":
                row = cur.fetchone()
                return dict(row) if row is not None else None
            if fetch == "all":
                rows = cur.fetchall()
                return [dict(r) for r in rows]
            return cur.rowcount

    def ensure_schema(self) -> None:
        """Create required database tables if they do not already exist."""
        id_col = (
            "BIGSERIAL PRIMARY KEY"
            if self.backend == "postgres"
            else "INTEGER PRIMARY KEY AUTOINCREMENT"
        )
        amt_col = "DOUBLE PRECISION" if self.backend == "postgres" else "REAL"
        statements = [
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {id_col},
                user_id TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                kek_salt TEXT NOT NULL,
                wrapped_dek TEXT NOT NULL,
                recovery_hash TEXT NOT NULL,
                recovery_salt TEXT NOT NULL,
                recovery_wrapped_dek TEXT NOT NULL,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS company_settings (
                id {id_col},
                owner_user_id TEXT NOT NULL UNIQUE,
                settings_json TEXT NOT NULL,
                encrypted_smtp_secret TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS employee_profiles (
                id {id_col},
                owner_user_id TEXT NOT NULL,
                employee_code TEXT NOT NULL,
                full_name TEXT NOT NULL,
                designation TEXT NOT NULL DEFAULT '',
                department TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT '',
                date_of_joining TEXT NOT NULL DEFAULT '',
                tax_regime TEXT NOT NULL DEFAULT 'New Regime',
                encrypted_payload TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(owner_user_id, employee_code)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS payslip_history (
                id {id_col},
                owner_user_id TEXT NOT NULL,
                employee_code TEXT NOT NULL,
                employee_name TEXT NOT NULL,
                pay_period TEXT NOT NULL,
                payslip_ref TEXT NOT NULL,
                gross_earnings {amt_col} NOT NULL,
                total_deductions {amt_col} NOT NULL,
                net_pay {amt_col} NOT NULL,
                currency_code TEXT NOT NULL DEFAULT 'INR',
                pdf_protected INTEGER NOT NULL DEFAULT 0,
                emailed_to TEXT NOT NULL DEFAULT '',
                encrypted_snapshot TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id {id_col},
                owner_user_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS client_profiles (
                id {id_col},
                owner_user_id TEXT NOT NULL,
                client_code TEXT NOT NULL,
                client_name TEXT NOT NULL,
                encrypted_payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(owner_user_id, client_code)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS invoice_history (
                id {id_col},
                owner_user_id TEXT NOT NULL,
                invoice_no TEXT NOT NULL,
                invoice_type TEXT NOT NULL DEFAULT 'EXPORT INVOICE',
                client_name TEXT NOT NULL,
                issue_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                total_amount {amt_col} NOT NULL,
                currency_code TEXT NOT NULL DEFAULT 'EUR',
                emailed_to TEXT NOT NULL DEFAULT '',
                encrypted_snapshot TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
        ]
        with self._connect() as (conn, _backend):
            cur = conn.cursor()
            for stmt in statements:
                cur.execute(stmt)

    def log_event(self, owner_user_id: str, event_type: str, detail: str) -> None:
        """Append an immutable security/activity audit record."""
        self._execute(
            "INSERT INTO audit_logs (owner_user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (owner_user_id, event_type, detail, utc_now_iso()),
        )

    def list_audit_logs(self, owner_user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve recent security & operational audit log entries."""
        return self._execute(
            """
            SELECT event_type, detail, created_at
            FROM audit_logs
            WHERE owner_user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (owner_user_id, limit),
            fetch="all",
        )

    def has_any_users(self) -> bool:
        """Check whether at least one registered ID exists."""
        row = self._execute("SELECT COUNT(*) AS cnt FROM users", fetch="one")
        return bool(row and int(row["cnt"]) > 0)

    def register_user(self, user_id: str, full_name: str, password: str) -> dict[str, Any]:
        """Register a new secure User ID with Argon2id + AES-256-GCM DEK vault."""
        normalized_id = (user_id or "").strip().lower()
        ok_id, id_msg = validate_user_id(normalized_id)
        if not ok_id:
            raise DatabaseError(id_msg)

        cleaned_name = (full_name or "").strip()
        if len(cleaned_name) < 2:
            raise DatabaseError("Full name must be at least 2 characters.")

        ok_pwd, issues, _ = validate_password_strength(password)
        if not ok_pwd:
            raise DatabaseError("Password does not meet security policy: " + "; ".join(issues))

        existing = self._execute(
            "SELECT user_id FROM users WHERE user_id = ?",
            (normalized_id,),
            fetch="one",
        )
        if existing:
            raise DatabaseError(f"User ID '{normalized_id}' is already registered.")

        bundle = create_user_crypto_bundle(normalized_id, password)
        now = utc_now_iso()
        self._execute(
            """
            INSERT INTO users (
                user_id, full_name, password_hash, kek_salt, wrapped_dek,
                recovery_hash, recovery_salt, recovery_wrapped_dek,
                failed_attempts, locked_until, created_at, last_login_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
            """,
            (
                normalized_id,
                cleaned_name,
                bundle["password_hash"],
                bundle["kek_salt"],
                bundle["wrapped_dek"],
                bundle["recovery_hash"],
                bundle["recovery_salt"],
                bundle["recovery_wrapped_dek"],
                now,
                now,
            ),
        )

        import base64

        dek = base64.urlsafe_b64decode(bundle["dek_b64"].encode("ascii"))
        self.save_company_settings(normalized_id, dek, default_company_settings())
        self.log_event(normalized_id, "ACCOUNT_CREATED", f"Secure vault initialized for ID '{normalized_id}'.")

        return {
            "user_id": normalized_id,
            "full_name": cleaned_name,
            "recovery_key": bundle["recovery_key"],
            "dek": dek,
        }

    def authenticate_user(self, user_id: str, password: str) -> dict[str, Any]:
        """Verify User ID & Password with lockout enforcement and unwrap DEK."""
        normalized_id = (user_id or "").strip().lower()
        if not normalized_id or not password:
            raise DatabaseError("Both User ID and Password are required.")

        user = self._execute(
            "SELECT * FROM users WHERE user_id = ?",
            (normalized_id,),
            fetch="one",
        )
        if not user:
            raise DatabaseError("Invalid User ID or Password.")

        locked, remaining = is_account_locked(user.get("locked_until"))
        if locked:
            raise DatabaseError(
                f"Account temporarily locked due to repeated failed attempts. Try again in {remaining}s."
            )

        valid, needs_rehash = verify_secret(user["password_hash"], password)
        if not valid:
            attempts = int(user.get("failed_attempts") or 0) + 1
            locked_until = None
            if attempts >= MAX_FAILED_ATTEMPTS:
                locked_until = next_lockout_timestamp()
                self.log_event(
                    normalized_id,
                    "ACCOUNT_LOCKED",
                    f"Locked for {MAX_FAILED_ATTEMPTS} consecutive failed login attempts.",
                )
            else:
                self.log_event(
                    normalized_id,
                    "LOGIN_FAILED",
                    f"Failed password attempt {attempts}/{MAX_FAILED_ATTEMPTS}.",
                )
            self._execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE user_id = ?",
                (attempts, locked_until, normalized_id),
            )
            if locked_until:
                raise DatabaseError(
                    "Too many failed attempts. Account locked for 5 minutes for maximum security."
                )
            remaining_tries = MAX_FAILED_ATTEMPTS - attempts
            raise DatabaseError(
                f"Invalid User ID or Password. {remaining_tries} attempt(s) left before lockout."
            )

        try:
            dek = unwrap_user_dek(normalized_id, password, user["kek_salt"], user["wrapped_dek"])
        except SecurityError as exc:
            raise DatabaseError("Vault key decryption failed.") from exc

        new_hash = hash_secret(password) if needs_rehash else user["password_hash"]
        self._execute(
            """
            UPDATE users
            SET failed_attempts = 0, locked_until = NULL, last_login_at = ?, password_hash = ?
            WHERE user_id = ?
            """,
            (utc_now_iso(), new_hash, normalized_id),
        )
        self.log_event(normalized_id, "LOGIN_SUCCESS", "Authenticated and unlocked encrypted vault.")
        return {
            "user_id": normalized_id,
            "full_name": user["full_name"],
            "dek": dek,
        }

    def change_user_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
    ) -> None:
        """Rotate password without re-encrypting stored profiles by re-wrapping DEK."""
        normalized_id = user_id.strip().lower()
        ok_pwd, issues, _ = validate_password_strength(new_password)
        if not ok_pwd:
            raise DatabaseError("New password does not meet policy: " + "; ".join(issues))

        auth = self.authenticate_user(normalized_id, current_password)
        rewrapped = rewrap_dek_with_new_password(normalized_id, auth["dek"], new_password)
        self._execute(
            """
            UPDATE users
            SET password_hash = ?, kek_salt = ?, wrapped_dek = ?
            WHERE user_id = ?
            """,
            (
                rewrapped["password_hash"],
                rewrapped["kek_salt"],
                rewrapped["wrapped_dek"],
                normalized_id,
            ),
        )
        self.log_event(normalized_id, "PASSWORD_CHANGED", "Password updated and DEK re-wrapped.")

    def recover_user_password(
        self,
        user_id: str,
        recovery_key: str,
        new_password: str,
    ) -> None:
        """Reset forgotten password using the 24-character Recovery Key while preserving vault data."""
        normalized_id = (user_id or "").strip().lower()
        cleaned_key = (recovery_key or "").strip().upper()
        ok_pwd, issues, _ = validate_password_strength(new_password)
        if not ok_pwd:
            raise DatabaseError("New password does not meet policy: " + "; ".join(issues))

        user = self._execute("SELECT * FROM users WHERE user_id = ?", (normalized_id,), fetch="one")
        if not user:
            raise DatabaseError("User ID not found.")

        valid, _ = verify_secret(user["recovery_hash"], cleaned_key)
        if not valid:
            self.log_event(normalized_id, "RECOVERY_FAILED", "Invalid recovery key attempt.")
            raise DatabaseError("Invalid Recovery Key.")

        try:
            dek = unwrap_user_dek(
                normalized_id,
                cleaned_key,
                user["recovery_salt"],
                user["recovery_wrapped_dek"],
            )
        except SecurityError as exc:
            raise DatabaseError("Failed to unwrap DEK with recovery key.") from exc

        rewrapped = rewrap_dek_with_new_password(normalized_id, dek, new_password)
        self._execute(
            """
            UPDATE users
            SET password_hash = ?, kek_salt = ?, wrapped_dek = ?,
                failed_attempts = 0, locked_until = NULL
            WHERE user_id = ?
            """,
            (
                rewrapped["password_hash"],
                rewrapped["kek_salt"],
                rewrapped["wrapped_dek"],
                normalized_id,
            ),
        )
        self.log_event(normalized_id, "PASSWORD_RECOVERED", "Password reset via recovery key.")

    def get_company_settings(self, owner_user_id: str, dek: bytes) -> dict[str, Any]:
        """Fetch company configuration and decrypt SMTP secret."""
        defaults = default_company_settings()
        row = self._execute(
            "SELECT settings_json, encrypted_smtp_secret FROM company_settings WHERE owner_user_id = ?",
            (owner_user_id,),
            fetch="one",
        )
        if not row:
            return defaults

        stored = json.loads(row["settings_json"])
        merged = {**defaults, **stored}
        # Upgrade legacy placeholder company profiles to full Aivedix defaults when still unconfigured
        legacy_names = {"Aivedix Pvt. Ltd.", "Acme Corporate Solutions Pvt. Ltd."}
        if merged.get("company_name") in legacy_names and not str(stored.get("cin") or "").strip():
            for key in (
                "company_name",
                "tagline",
                "address",
                "short_address",
                "phone",
                "company_email",
                "website",
                "cin",
                "gstin",
                "cin_gst",
                "bank_name",
                "bank_account",
                "bank_branch",
                "ifsc_code",
                "swift_code",
                "invoice_declaration",
                "invoice_terms",
            ):
                merged[key] = defaults[key]
        # Remove deprecated profile display columns and default HR signatory title
        removed_cols = {"Employee ID", "Pay Days / LOP", "Tax Regime", "Date of Joining"}
        merged["profile_columns"] = [
            col for col in merged.get("profile_columns", []) if col not in removed_cols
        ] or list(DEFAULT_PROFILE_DISPLAY_COLUMNS)
        if str(merged.get("signatory_title") or "").strip() == "Head - Human Resources & Payroll":
            merged["signatory_title"] = ""

        enc_smtp = row.get("encrypted_smtp_secret") or ""
        if enc_smtp:
            merged["smtp_password"] = decrypt_text(
                dek,
                enc_smtp,
                aad_context=f"{owner_user_id}:smtp",
            )
        else:
            merged["smtp_password"] = ""
        return merged

    def save_company_settings(
        self,
        owner_user_id: str,
        dek: bytes,
        settings: dict[str, Any],
    ) -> None:
        """Persist company branding, column definitions, and AES-256 encrypted SMTP secret."""
        sanitized = dict(settings)
        smtp_pwd = str(sanitized.pop("smtp_password", "") or "")
        encrypted_smtp = encrypt_text(dek, smtp_pwd, aad_context=f"{owner_user_id}:smtp")
        settings_json = json.dumps(sanitized, ensure_ascii=False)
        now = utc_now_iso()

        existing = self._execute(
            "SELECT id FROM company_settings WHERE owner_user_id = ?",
            (owner_user_id,),
            fetch="one",
        )
        if existing:
            self._execute(
                """
                UPDATE company_settings
                SET settings_json = ?, encrypted_smtp_secret = ?, updated_at = ?
                WHERE owner_user_id = ?
                """,
                (settings_json, encrypted_smtp, now, owner_user_id),
            )
        else:
            self._execute(
                """
                INSERT INTO company_settings (owner_user_id, settings_json, encrypted_smtp_secret, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (owner_user_id, settings_json, encrypted_smtp, now),
            )

    def _generate_unique_code(self, table: str, col: str, owner_user_id: str, name: str, prefix: str) -> str:
        """Generate a unique uppercase identifier from a person or client name."""
        slug = re.sub(r"[^A-Z0-9]+", "_", (name or "").strip().upper()).strip("_")[:18] or prefix
        base = f"{prefix}-{slug}"
        candidate = base
        counter = 2
        while True:
            row = self._execute(
                f"SELECT id FROM {table} WHERE owner_user_id = ? AND {col} = ?",
                (owner_user_id, candidate),
                fetch="one",
            )
            if not row:
                return candidate
            candidate = f"{base}-{counter}"
            counter += 1

    def upsert_employee_profile(
        self,
        owner_user_id: str,
        dek: bytes,
        profile: dict[str, Any],
    ) -> str:
        """Permanently save or update a candidate/employee profile with encrypted PII & salary defaults."""
        full_name = (profile.get("full_name") or "").strip()
        if not full_name:
            raise DatabaseError("Employee Full Name is required.")
        employee_code = (profile.get("employee_code") or "").strip().upper()
        if not employee_code or employee_code == "DRAFT":
            employee_code = self._generate_unique_code("employee_profiles", "employee_code", owner_user_id, full_name, "EMP")

        sensitive_payload = {
            "email": (profile.get("email") or "").strip(),
            "phone": (profile.get("phone") or "").strip(),
            "pan": (profile.get("pan") or "").strip().upper(),
            "bank_name": (profile.get("bank_name") or "").strip(),
            "bank_account": (profile.get("bank_account") or "").strip(),
            "ifsc_code": (profile.get("ifsc_code") or "").strip().upper(),
            "uan_pf": (profile.get("uan_pf") or "").strip(),
            "esic_no": (profile.get("esic_no") or "").strip(),
            "pdf_password_mode": profile.get("pdf_password_mode") or "none",
            "pdf_custom_password": profile.get("pdf_custom_password") or "",
            "default_earnings": profile.get("default_earnings") or {},
            "default_deductions": profile.get("default_deductions") or {},
            "notes": (profile.get("notes") or "").strip(),
        }
        aad = f"{owner_user_id}:emp:{employee_code}"
        encrypted_payload = encrypt_json_payload(dek, sensitive_payload, aad_context=aad)
        now = utc_now_iso()
        is_active = 1 if profile.get("is_active", True) else 0

        existing = self._execute(
            "SELECT id FROM employee_profiles WHERE owner_user_id = ? AND employee_code = ?",
            (owner_user_id, employee_code),
            fetch="one",
        )
        if existing:
            self._execute(
                """
                UPDATE employee_profiles
                SET full_name = ?, designation = ?, department = ?, location = ?,
                    date_of_joining = ?, tax_regime = ?, encrypted_payload = ?,
                    is_active = ?, updated_at = ?
                WHERE owner_user_id = ? AND employee_code = ?
                """,
                (
                    full_name,
                    (profile.get("designation") or "").strip(),
                    (profile.get("department") or "").strip(),
                    (profile.get("location") or "").strip(),
                    (profile.get("date_of_joining") or "").strip(),
                    (profile.get("tax_regime") or "New Regime").strip(),
                    encrypted_payload,
                    is_active,
                    now,
                    owner_user_id,
                    employee_code,
                ),
            )
            self.log_event(owner_user_id, "PROFILE_UPDATED", f"Updated profile {employee_code} ({full_name}).")
        else:
            self._execute(
                """
                INSERT INTO employee_profiles (
                    owner_user_id, employee_code, full_name, designation, department,
                    location, date_of_joining, tax_regime, encrypted_payload,
                    is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    owner_user_id,
                    employee_code,
                    full_name,
                    (profile.get("designation") or "").strip(),
                    (profile.get("department") or "").strip(),
                    (profile.get("location") or "").strip(),
                    (profile.get("date_of_joining") or "").strip(),
                    (profile.get("tax_regime") or "New Regime").strip(),
                    encrypted_payload,
                    is_active,
                    now,
                    now,
                ),
            )
            self.log_event(owner_user_id, "PROFILE_CREATED", f"Saved permanent profile {employee_code} ({full_name}).")
        return employee_code

    def _hydrate_employee_row(
        self,
        owner_user_id: str,
        dek: bytes,
        row: dict[str, Any],
    ) -> dict[str, Any]:
        employee_code = row["employee_code"]
        aad = f"{owner_user_id}:emp:{employee_code}"
        sensitive = decrypt_json_payload(dek, row["encrypted_payload"], aad_context=aad)
        return {
            "employee_code": employee_code,
            "full_name": row["full_name"],
            "designation": row["designation"],
            "department": row["department"],
            "location": row["location"],
            "date_of_joining": row["date_of_joining"],
            "tax_regime": row["tax_regime"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            **sensitive,
        }

    def list_employee_profiles(
        self,
        owner_user_id: str,
        dek: bytes,
        active_only: bool = True,
    ) -> list[dict[str, Any]]:
        """List all saved candidate/employee profiles decrypted for the authenticated user."""
        if active_only:
            rows = self._execute(
                """
                SELECT * FROM employee_profiles
                WHERE owner_user_id = ? AND is_active = 1
                ORDER BY employee_code ASC
                """,
                (owner_user_id,),
                fetch="all",
            )
        else:
            rows = self._execute(
                """
                SELECT * FROM employee_profiles
                WHERE owner_user_id = ?
                ORDER BY employee_code ASC
                """,
                (owner_user_id,),
                fetch="all",
            )
        return [self._hydrate_employee_row(owner_user_id, dek, row) for row in rows]

    def get_employee_profile(
        self,
        owner_user_id: str,
        dek: bytes,
        employee_code: str,
    ) -> dict[str, Any] | None:
        """Fetch and decrypt a single employee profile by Employee ID."""
        row = self._execute(
            "SELECT * FROM employee_profiles WHERE owner_user_id = ? AND employee_code = ?",
            (owner_user_id, employee_code.strip().upper()),
            fetch="one",
        )
        if not row:
            return None
        return self._hydrate_employee_row(owner_user_id, dek, row)

    def delete_employee_profile(self, owner_user_id: str, employee_code: str) -> bool:
        """Permanently remove a saved employee profile."""
        code = employee_code.strip().upper()
        deleted = self._execute(
            "DELETE FROM employee_profiles WHERE owner_user_id = ? AND employee_code = ?",
            (owner_user_id, code),
        )
        if deleted:
            self.log_event(owner_user_id, "PROFILE_DELETED", f"Deleted profile {code}.")
        return bool(deleted)

    def record_payslip_generation(
        self,
        owner_user_id: str,
        dek: bytes,
        *,
        employee_code: str,
        employee_name: str,
        pay_period: str,
        payslip_ref: str,
        gross_earnings: float,
        total_deductions: float,
        net_pay: float,
        currency_code: str,
        pdf_protected: bool,
        emailed_to: str = "",
        snapshot: dict[str, Any] | None = None,
    ) -> None:
        """Store an encrypted record of a generated, downloaded, or emailed salary slip."""
        aad = f"{owner_user_id}:slip:{payslip_ref}"
        encrypted_snapshot = encrypt_json_payload(dek, snapshot or {}, aad_context=aad)
        self._execute(
            """
            INSERT INTO payslip_history (
                owner_user_id, employee_code, employee_name, pay_period, payslip_ref,
                gross_earnings, total_deductions, net_pay, currency_code,
                pdf_protected, emailed_to, encrypted_snapshot, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                employee_code,
                employee_name,
                pay_period,
                payslip_ref,
                float(gross_earnings),
                float(total_deductions),
                float(net_pay),
                currency_code,
                1 if pdf_protected else 0,
                emailed_to,
                encrypted_snapshot,
                utc_now_iso(),
            ),
        )
        action = f"emailed to {emailed_to}" if emailed_to else "generated/downloaded"
        self.log_event(
            owner_user_id,
            "PAYSLIP_ISSUED",
            f"Payslip {payslip_ref} for {employee_code} ({pay_period}) {action}.",
        )

    def list_payslip_history(
        self,
        owner_user_id: str,
        dek: bytes,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List generated salary slips with decrypted payload snapshots."""
        rows = self._execute(
            """
            SELECT * FROM payslip_history
            WHERE owner_user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (owner_user_id, limit),
            fetch="all",
        )
        results: list[dict[str, Any]] = []
        for row in rows:
            aad = f"{owner_user_id}:slip:{row['payslip_ref']}"
            snapshot = decrypt_json_payload(dek, row["encrypted_snapshot"], aad_context=aad)
            results.append(
                {
                    "id": row["id"],
                    "employee_code": row["employee_code"],
                    "employee_name": row["employee_name"],
                    "pay_period": row["pay_period"],
                    "payslip_ref": row["payslip_ref"],
                    "gross_earnings": row["gross_earnings"],
                    "total_deductions": row["total_deductions"],
                    "net_pay": row["net_pay"],
                    "currency_code": row["currency_code"],
                    "pdf_protected": bool(row["pdf_protected"]),
                    "emailed_to": row["emailed_to"],
                    "created_at": row["created_at"],
                    "snapshot": snapshot,
                }
            )
        return results

    def upsert_client_profile(
        self,
        owner_user_id: str,
        dek: bytes,
        client: dict[str, Any],
    ) -> str:
        """Permanently save or update a Bill-To client profile with encrypted contact/address details."""
        client_name = (client.get("client_name") or "").strip()
        if not client_name:
            raise DatabaseError("Bill-To Client Name is required.")
        client_code = (client.get("client_code") or "").strip().upper()
        if not client_code or client_code == "DRAFT":
            client_code = self._generate_unique_code("client_profiles", "client_code", owner_user_id, client_name, "CLI")

        sensitive_payload = {
            "address": (client.get("address") or "").strip(),
            "place_of_supply": (client.get("place_of_supply") or "").strip(),
            "country_of_supply": (client.get("country_of_supply") or "").strip(),
            "currency_code": (client.get("currency_code") or "EUR").strip().upper(),
            "email": (client.get("email") or "").strip(),
            "default_items": client.get("default_items") or [],
            "default_cgst": float(client.get("default_cgst") or 0.0),
            "default_sgst": float(client.get("default_sgst") or 0.0),
            "default_igst": float(client.get("default_igst") or 0.0),
        }
        aad = f"{owner_user_id}:cli:{client_code}"
        encrypted_payload = encrypt_json_payload(dek, sensitive_payload, aad_context=aad)
        now = utc_now_iso()

        existing = self._execute(
            "SELECT id FROM client_profiles WHERE owner_user_id = ? AND client_code = ?",
            (owner_user_id, client_code),
            fetch="one",
        )
        if existing:
            self._execute(
                """
                UPDATE client_profiles
                SET client_name = ?, encrypted_payload = ?, updated_at = ?
                WHERE owner_user_id = ? AND client_code = ?
                """,
                (client_name, encrypted_payload, now, owner_user_id, client_code),
            )
            self.log_event(owner_user_id, "CLIENT_UPDATED", f"Updated client {client_name}.")
        else:
            self._execute(
                """
                INSERT INTO client_profiles (
                    owner_user_id, client_code, client_name, encrypted_payload, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (owner_user_id, client_code, client_name, encrypted_payload, now, now),
            )
            self.log_event(owner_user_id, "CLIENT_CREATED", f"Saved permanent client {client_name}.")
        return client_code

    def list_client_profiles(self, owner_user_id: str, dek: bytes) -> list[dict[str, Any]]:
        """List all saved Bill-To client profiles decrypted for the authenticated user."""
        rows = self._execute(
            "SELECT * FROM client_profiles WHERE owner_user_id = ? ORDER BY client_name ASC",
            (owner_user_id,),
            fetch="all",
        )
        clients: list[dict[str, Any]] = []
        for row in rows:
            aad = f"{owner_user_id}:cli:{row['client_code']}"
            sensitive = decrypt_json_payload(dek, row["encrypted_payload"], aad_context=aad)
            clients.append(
                {
                    "client_code": row["client_code"],
                    "client_name": row["client_name"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                    **sensitive,
                }
            )
        return clients

    def delete_client_profile(self, owner_user_id: str, client_code: str) -> bool:
        """Delete a saved client profile."""
        code = client_code.strip().upper()
        deleted = self._execute(
            "DELETE FROM client_profiles WHERE owner_user_id = ? AND client_code = ?",
            (owner_user_id, code),
        )
        if deleted:
            self.log_event(owner_user_id, "CLIENT_DELETED", f"Deleted client {code}.")
        return bool(deleted)

    def next_invoice_number(self, owner_user_id: str) -> str:
        """Suggest the next sequential invoice number based on history."""
        rows = self._execute(
            "SELECT invoice_no FROM invoice_history WHERE owner_user_id = ? ORDER BY id DESC LIMIT 20",
            (owner_user_id,),
            fetch="all",
        )
        nums = []
        for r in rows:
            raw = str(r.get("invoice_no") or "").strip()
            if raw.isdigit():
                nums.append(int(raw))
        return str(max(nums) + 1) if nums else "1"

    def record_invoice_generation(
        self,
        owner_user_id: str,
        dek: bytes,
        *,
        invoice_no: str,
        invoice_type: str,
        client_name: str,
        issue_date: str,
        due_date: str,
        total_amount: float,
        currency_code: str,
        emailed_to: str = "",
        snapshot: dict[str, Any] | None = None,
    ) -> None:
        """Record a generated, downloaded, or emailed invoice."""
        aad = f"{owner_user_id}:inv:{invoice_no}"
        encrypted_snapshot = encrypt_json_payload(dek, snapshot or {}, aad_context=aad)
        self._execute(
            """
            INSERT INTO invoice_history (
                owner_user_id, invoice_no, invoice_type, client_name, issue_date, due_date,
                total_amount, currency_code, emailed_to, encrypted_snapshot, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_user_id,
                invoice_no,
                invoice_type,
                client_name,
                issue_date,
                due_date,
                float(total_amount),
                currency_code,
                emailed_to,
                encrypted_snapshot,
                utc_now_iso(),
            ),
        )
        action = f"emailed to {emailed_to}" if emailed_to else "downloaded"
        self.log_event(owner_user_id, "INVOICE_ISSUED", f"Invoice #{invoice_no} for {client_name} {action}.")

    def list_invoice_history(
        self,
        owner_user_id: str,
        dek: bytes,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List generated invoices with decrypted payload snapshots."""
        rows = self._execute(
            "SELECT * FROM invoice_history WHERE owner_user_id = ? ORDER BY id DESC LIMIT ?",
            (owner_user_id, limit),
            fetch="all",
        )
        results: list[dict[str, Any]] = []
        for row in rows:
            aad = f"{owner_user_id}:inv:{row['invoice_no']}"
            snapshot = decrypt_json_payload(dek, row["encrypted_snapshot"], aad_context=aad)
            results.append(
                {
                    "id": row["id"],
                    "invoice_no": row["invoice_no"],
                    "invoice_type": row["invoice_type"],
                    "client_name": row["client_name"],
                    "issue_date": row["issue_date"],
                    "due_date": row["due_date"],
                    "total_amount": row["total_amount"],
                    "currency_code": row["currency_code"],
                    "emailed_to": row["emailed_to"],
                    "created_at": row["created_at"],
                    "snapshot": snapshot,
                }
            )
        return results

    def export_user_vault_dict(self, owner_user_id: str, dek: bytes) -> dict[str, Any]:
        """Gather decrypted company settings, employees, and clients for encrypted backup."""
        settings = self.get_company_settings(owner_user_id, dek)
        employees = self.list_employee_profiles(owner_user_id, dek, active_only=False)
        clients = self.list_client_profiles(owner_user_id, dek)
        return {
            "owner_user_id": owner_user_id,
            "company_settings": settings,
            "employees": employees,
            "clients": clients,
        }

    def import_user_vault_dict(
        self,
        owner_user_id: str,
        dek: bytes,
        vault_dict: dict[str, Any],
    ) -> int:
        """Restore company settings, employee profiles, and client profiles from decrypted backup."""
        company_settings = vault_dict.get("company_settings")
        if isinstance(company_settings, dict):
            self.save_company_settings(owner_user_id, dek, company_settings)

        count = 0
        for emp in vault_dict.get("employees", []):
            if isinstance(emp, dict) and emp.get("full_name"):
                self.upsert_employee_profile(owner_user_id, dek, emp)
                count += 1
        for cli in vault_dict.get("clients", []):
            if isinstance(cli, dict) and cli.get("client_name"):
                self.upsert_client_profile(owner_user_id, dek, cli)
        self.log_event(owner_user_id, "VAULT_RESTORED", f"Imported {count} employee profile(s) from encrypted backup.")
        return count
