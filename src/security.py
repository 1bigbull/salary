"""Enterprise security primitives: Argon2id auth, AES-256-GCM envelope encryption, and PDF encryption."""

from __future__ import annotations

import base64
import hmac
import io
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from pypdf import PdfReader, PdfWriter

PBKDF2_ITERATIONS = 600_000
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
CIPHER_PREFIX = "v1:"

_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


class SecurityError(Exception):
    """Raised when cryptographic verification or decryption fails."""


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """Return ISO-8601 UTC timestamp string."""
    return utc_now().isoformat()


def validate_user_id(user_id: str) -> tuple[bool, str]:
    """Validate corporate User ID format."""
    cleaned = (user_id or "").strip()
    if len(cleaned) < 4 or len(cleaned) > 48:
        return False, "User ID must be between 4 and 48 characters."
    if not re.fullmatch(r"[A-Za-z0-9._@-]+", cleaned):
        return False, "User ID may contain only letters, digits, '.', '_', '@', and '-'."
    return True, ""


def validate_password_strength(password: str) -> tuple[bool, list[str], int]:
    """Check password complexity requirements and return (is_valid, issues, score_0_to_100)."""
    issues: list[str] = []
    score = 0

    if len(password) >= 10:
        score += 25
        if len(password) >= 14:
            score += 10
    else:
        issues.append("At least 10 characters")

    checks = [
        (r"[A-Z]", "At least 1 uppercase letter (A-Z)", 15),
        (r"[a-z]", "At least 1 lowercase letter (a-z)", 15),
        (r"\d", "At least 1 numeric digit (0-9)", 15),
        (r"[^A-Za-z0-9\s]", "At least 1 special character (!@#$%^&* etc.)", 20),
    ]
    for pattern, msg, weight in checks:
        if re.search(pattern, password):
            score += weight
        else:
            issues.append(msg)

    if re.search(r"\s", password):
        issues.append("Must not contain whitespace")
        score = max(0, score - 20)

    return len(issues) == 0, issues, min(100, score)


def hash_secret(secret: str) -> str:
    """Hash a password or recovery key with Argon2id."""
    return _PASSWORD_HASHER.hash(secret)


def verify_secret(stored_hash: str, candidate: str) -> tuple[bool, bool]:
    """Verify a password against an Argon2id hash. Returns (is_valid, needs_rehash)."""
    if not stored_hash or not candidate:
        return False, False
    try:
        valid = _PASSWORD_HASHER.verify(stored_hash, candidate)
        needs_rehash = _PASSWORD_HASHER.check_needs_rehash(stored_hash) if valid else False
        return valid, needs_rehash
    except (VerifyMismatchError, InvalidHashError):
        return False, False


def _derive_kek(secret: str, salt: bytes) -> bytes:
    """Derive a 256-bit Key Encryption Key using PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(secret.encode("utf-8"))


def aes_gcm_encrypt_bytes(key: bytes, plaintext: bytes, aad: bytes | None = None) -> str:
    """Encrypt raw bytes using AES-256-GCM and encode as prefixed base64 string."""
    if len(key) != 32:
        raise SecurityError("AES-256-GCM requires a 32-byte key.")
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    token = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{CIPHER_PREFIX}{token}"


def aes_gcm_decrypt_bytes(key: bytes, token: str, aad: bytes | None = None) -> bytes:
    """Decrypt a prefixed base64 AES-256-GCM token."""
    if len(key) != 32:
        raise SecurityError("AES-256-GCM requires a 32-byte key.")
    if not token or not token.startswith(CIPHER_PREFIX):
        raise SecurityError("Unsupported ciphertext format.")
    try:
        raw = base64.urlsafe_b64decode(token[len(CIPHER_PREFIX) :].encode("ascii"))
        nonce, ciphertext = raw[:12], raw[12:]
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except Exception as exc:
        raise SecurityError("Decryption failed: invalid key or tampered ciphertext.") from exc


def encrypt_json_payload(dek: bytes, payload: dict[str, Any], aad_context: str = "") -> str:
    """Serialize and AES-256-GCM encrypt a JSON-compatible dictionary."""
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    aad = aad_context.encode("utf-8") if aad_context else None
    return aes_gcm_encrypt_bytes(dek, raw, aad=aad)


def decrypt_json_payload(dek: bytes, token: str, aad_context: str = "") -> dict[str, Any]:
    """Decrypt and parse an AES-256-GCM encrypted JSON dictionary."""
    if not token:
        return {}
    aad = aad_context.encode("utf-8") if aad_context else None
    raw = aes_gcm_decrypt_bytes(dek, token, aad=aad)
    return json.loads(raw.decode("utf-8"))


def encrypt_text(dek: bytes, text: str, aad_context: str = "") -> str:
    """Encrypt an optional UTF-8 string; empty string returns empty string."""
    if not text:
        return ""
    aad = aad_context.encode("utf-8") if aad_context else None
    return aes_gcm_encrypt_bytes(dek, text.encode("utf-8"), aad=aad)


def decrypt_text(dek: bytes, token: str, aad_context: str = "") -> str:
    """Decrypt an optional UTF-8 string."""
    if not token:
        return ""
    aad = aad_context.encode("utf-8") if aad_context else None
    return aes_gcm_decrypt_bytes(dek, token, aad=aad).decode("utf-8")


def generate_recovery_key() -> str:
    """Generate a human-readable 24-character recovery key (6 groups of 4 chars)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(6)]
    return "-".join(groups)


def create_user_crypto_bundle(user_id: str, password: str) -> dict[str, str]:
    """Create Argon2id password hash, DEK, wrapped DEKs, and recovery key for a new user."""
    dek = AESGCM.generate_key(bit_length=256)
    kek_salt = os.urandom(16)
    recovery_key = generate_recovery_key()
    recovery_salt = os.urandom(16)

    aad = user_id.strip().lower().encode("utf-8")
    pwd_kek = _derive_kek(password, kek_salt)
    rec_kek = _derive_kek(recovery_key, recovery_salt)

    return {
        "password_hash": hash_secret(password),
        "kek_salt": base64.urlsafe_b64encode(kek_salt).decode("ascii"),
        "wrapped_dek": aes_gcm_encrypt_bytes(pwd_kek, dek, aad=aad),
        "recovery_key": recovery_key,
        "recovery_hash": hash_secret(recovery_key),
        "recovery_salt": base64.urlsafe_b64encode(recovery_salt).decode("ascii"),
        "recovery_wrapped_dek": aes_gcm_encrypt_bytes(rec_kek, dek, aad=aad),
        "dek_b64": base64.urlsafe_b64encode(dek).decode("ascii"),
    }


def unwrap_user_dek(user_id: str, secret: str, salt_b64: str, wrapped_dek: str) -> bytes:
    """Unwrap a user's 256-bit DEK using their password or recovery key."""
    salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
    kek = _derive_kek(secret, salt)
    aad = user_id.strip().lower().encode("utf-8")
    dek = aes_gcm_decrypt_bytes(kek, wrapped_dek, aad=aad)
    if len(dek) != 32:
        raise SecurityError("Invalid unwrapped DEK length.")
    return dek


def rewrap_dek_with_new_password(user_id: str, dek: bytes, new_password: str) -> dict[str, str]:
    """Re-wrap an existing DEK with a new password and Argon2id hash."""
    new_salt = os.urandom(16)
    kek = _derive_kek(new_password, new_salt)
    aad = user_id.strip().lower().encode("utf-8")
    return {
        "password_hash": hash_secret(new_password),
        "kek_salt": base64.urlsafe_b64encode(new_salt).decode("ascii"),
        "wrapped_dek": aes_gcm_encrypt_bytes(kek, dek, aad=aad),
    }


def is_account_locked(locked_until_iso: str | None) -> tuple[bool, int]:
    """Check if account lockout is active. Returns (locked, remaining_seconds)."""
    if not locked_until_iso:
        return False, 0
    try:
        locked_until = datetime.fromisoformat(locked_until_iso)
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
    except ValueError:
        return False, 0

    now = utc_now()
    if locked_until > now:
        remaining = int((locked_until - now).total_seconds()) + 1
        return True, remaining
    return False, 0


def next_lockout_timestamp(seconds: int = LOCKOUT_SECONDS) -> str:
    """Compute future UTC ISO timestamp for brute-force lockout."""
    return (utc_now() + timedelta(seconds=seconds)).isoformat()


def encrypt_vault_export(data: dict[str, Any], passphrase: str) -> bytes:
    """Create a password-encrypted portable JSON vault backup."""
    if not passphrase:
        raise SecurityError("Backup passphrase is required.")
    salt = os.urandom(16)
    key = _derive_kek(passphrase, salt)
    aad = b"corporate-salary-vault-v1"
    raw_json = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    ciphertext = aes_gcm_encrypt_bytes(key, raw_json, aad=aad)
    envelope = {
        "format": "corporate-salary-vault-v1",
        "exported_at": utc_now_iso(),
        "salt": base64.urlsafe_b64encode(salt).decode("ascii"),
        "payload": ciphertext,
    }
    return json.dumps(envelope, indent=2).encode("utf-8")


def decrypt_vault_export(raw_bytes: bytes, passphrase: str) -> dict[str, Any]:
    """Decrypt a portable password-encrypted JSON vault backup."""
    if not passphrase:
        raise SecurityError("Backup passphrase is required.")
    try:
        envelope = json.loads(raw_bytes.decode("utf-8"))
        if envelope.get("format") != "corporate-salary-vault-v1":
            raise SecurityError("Unrecognized backup format.")
        salt = base64.urlsafe_b64decode(envelope["salt"].encode("ascii"))
        key = _derive_kek(passphrase, salt)
        plaintext = aes_gcm_decrypt_bytes(key, envelope["payload"], aad=b"corporate-salary-vault-v1")
        return json.loads(plaintext.decode("utf-8"))
    except SecurityError:
        raise
    except Exception as exc:
        raise SecurityError("Could not decrypt backup file. Check passphrase or file integrity.") from exc


def protect_pdf_bytes(pdf_bytes: bytes, user_password: str, owner_password: str | None = None) -> bytes:
    """Encrypt PDF bytes with AES-256 password protection."""
    if not user_password:
        return pdf_bytes
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    if reader.metadata:
        writer.add_metadata(reader.metadata)

    effective_owner = owner_password or secrets.token_urlsafe(24)
    writer.encrypt(
        user_password=user_password,
        owner_password=effective_owner,
        algorithm="AES-256",
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def constant_time_equals(a: str, b: str) -> bool:
    """Constant-time string comparison."""
    return hmac.compare_digest((a or "").encode("utf-8"), (b or "").encode("utf-8"))
