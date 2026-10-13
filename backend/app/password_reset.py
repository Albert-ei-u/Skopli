"""Forgot password: email a single-use link that expires, then let the user choose a new password.

Only a SHA-256 hash of the reset code is stored, so a leaked database can't be used to reset accounts.
Using a link signs out every other session of that account.

Emails go out through Brevo's HTTP API (BREVO_API_KEY + MAIL_FROM, a sender verified in Brevo), or over
SMTP (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD) where the host allows it. With neither configured the
link is printed to the server log, which is enough for local testing.
"""
import hashlib
import os
import secrets
import smtplib
import time

import httpx
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Dict, Optional, Tuple

from app.auth import SUPABASE_ENABLED, _supabase_auth, _hash_pwd, create_token
from app.db import get_connection, get_user_by_email
from app import password_rules


class PasswordRuleError(ValueError):
    """The new password doesn't meet the requirements (the reset link stays valid)."""

RESET_MINUTES = 30
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
_last_sent: Dict[str, float] = {}  # email -> time of last reset email (simple per-address rate limit)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def init_reset_table():
    conn = get_connection()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS password_resets (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        used INTEGER DEFAULT 0
    )
    """)
    conn.commit()
    conn.close()


def _send_via_brevo(api_key: str, to: str, subject: str, body: str, reply_to: str = "", sender_name: str = "", html: str = "") -> bool:
    """Brevo's HTTP API (port 443), which works on hosts that block SMTP ports, e.g. Render's free plan."""
    name, address = parseaddr(os.getenv("MAIL_FROM", ""))
    if not address:
        print("[Email] MAIL_FROM is not set. It must be a sender verified in Brevo, e.g. Skopli <you@gmail.com>.")
        return False
    try:
        response = httpx.post("https://api.brevo.com/v3/smtp/email", timeout=15, headers={"api-key": api_key, "accept": "application/json"}, json={
            "sender": {"name": sender_name or name or "Skopli", "email": address},
            "to": [{"email": to}],
            "subject": subject,
            "textContent": body,
            **({"htmlContent": html} if html else {}),
            **({"replyTo": {"email": reply_to}} if reply_to else {}),
        })
        if response.status_code >= 300:
            print(f"[Email] Brevo refused the email to {to}: {response.status_code} {response.text[:200]}", flush=True)
            return False
        message_id = (response.json() or {}).get("messageId", "") if response.text else ""
        print(f"[Email] Brevo accepted the email to {to} (from {address}) {message_id}. If it doesn't arrive, check spam and Brevo > Transactional > Logs.", flush=True)
        return True
    except httpx.HTTPError as e:
        print(f"[Email] Could not reach Brevo: {e}")
        return False


def _send_via_smtp(to: str, subject: str, body: str, html: str = "", reply_to: str = "") -> bool:
    host, user, password = os.getenv("SMTP_HOST", ""), os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", "")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, os.getenv("MAIL_FROM", f"Skopli <{user}>"), to
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    if reply_to:
        msg["Reply-To"] = reply_to
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as smtp:
            smtp.starttls()
            smtp.login(user, password.replace(" ", ""))
            smtp.send_message(msg)
        return True
    except Exception as e:
        print(f"[Email] Could not send email to {to} over SMTP: {e}")
        return False


def _send_email(to: str, subject: str, body: str, reply_to: str = "", sender_name: str = "", html: str = "") -> bool:
    """Send with Brevo's API if BREVO_API_KEY is set, otherwise SMTP; with neither, print it to the log."""
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    if brevo_key:
        return _send_via_brevo(brevo_key, to, subject, body, reply_to, sender_name, html)
    if os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD"):
        return _send_via_smtp(to, subject, body, html, reply_to)
    print(f"[Email] No email service configured (set BREVO_API_KEY). Email to {to}:\n{body}")
    return False


def request_reset(email: str) -> None:
    """Send a reset link if the account exists. Always behaves the same, so it never reveals who has an account."""
    email = email.strip().lower()
    now = time.time()
    if now - _last_sent.get(email, 0) < 60:
        print(f"[Password reset] Ignored a repeat request for {email} within a minute.", flush=True)
        return
    _last_sent[email] = now

    if SUPABASE_ENABLED:
        try:
            _supabase_auth("POST", "/auth/v1/recover", {"email": email, "redirect_to": f"{FRONTEND_URL}/reset-password"})
        except Exception as e:
            print(f"[Password reset] Supabase recover failed: {e}")
        return

    row = get_user_by_email(email)
    if not row:
        # Logged for you, never shown to the visitor (the page answers the same either way).
        print(f"[Password reset] No account for {email}; no email sent.", flush=True)
        return
    code = secrets.token_urlsafe(32)
    expires = (datetime.utcnow() + timedelta(minutes=RESET_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    conn.execute("DELETE FROM password_resets WHERE user_id = ?", (row["user_id"],))  # only the newest link works
    conn.execute("INSERT INTO password_resets (token_hash, user_id, expires_at) VALUES (?, ?, ?)", (_hash(code), row["user_id"], expires))
    conn.commit()
    conn.close()

    link = f"{FRONTEND_URL}/reset-password?token={code}"
    from app import emails
    subject, text, html = emails.password_reset(row["name"], link, RESET_MINUTES)
    _send_email(email, subject, text, html=html)


def reset_password(code: str, new_password: str) -> Tuple[Dict[str, str], str]:
    """Set a new password from a valid link, sign out all other sessions, and start a new one."""
    if SUPABASE_ENABLED:
        # Supabase's reset email signs the user in; the code is that session's access token.
        try:
            from app.auth import _supabase_user
            payload = _supabase_auth("PUT", "/auth/v1/user", {"password": new_password}, token=code)
            return _supabase_user(payload), code
        except Exception:
            raise ValueError("This reset link is invalid or has expired. Ask for a new one.")
    conn = get_connection()
    row = conn.execute(
        "SELECT r.user_id, u.email, u.name, u.password_hash, u.salt FROM password_resets r JOIN users u ON u.user_id = r.user_id "
        "WHERE r.token_hash = ? AND r.used = 0 AND r.expires_at > ?",
        (_hash(code), datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")),
    ).fetchone()
    if not row:
        conn.close()
        raise ValueError("This reset link is invalid or has expired. Ask for a new one.")
    # Requirement problems keep the link usable, so the user can just try another password.
    issue = password_rules.problem(new_password, row["email"], row["name"])
    if not issue and secrets.compare_digest(_hash_pwd(new_password, row["salt"]), row["password_hash"]):
        issue = "Choose a password you haven't used for this account."
    if issue:
        conn.close()
        raise PasswordRuleError(issue)
    salt = secrets.token_hex(16)
    conn.execute("UPDATE users SET password_hash = ?, salt = ? WHERE user_id = ?", (_hash_pwd(new_password, salt), salt, row["user_id"]))
    conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (row["user_id"],))
    conn.execute("DELETE FROM tokens WHERE user_id = ?", (row["user_id"],))
    conn.commit()
    conn.close()
    user = {"user_id": row["user_id"], "email": row["email"], "name": row["name"]}
    return user, create_token(user["user_id"])
