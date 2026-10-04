import hashlib
import os
import secrets
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple

import httpx
from dotenv import load_dotenv

from app.db import (
    get_user_by_email,
    get_user_by_token as db_get_user_by_token,
    insert_user,
    insert_token,
    revoke_token,
)

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_ENABLED = bool(SUPABASE_URL and SUPABASE_ANON_KEY)


def _supabase_headers(access_token: Optional[str] = None) -> Dict[str, str]:
    headers = {"apikey": SUPABASE_ANON_KEY, "Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def _supabase_user(user: Dict[str, Any]) -> Dict[str, Any]:
    metadata = user.get("user_metadata") or {}
    email = user.get("email") or ""
    return {
        "user_id": user.get("id"),
        "email": email,
        "name": metadata.get("name") or email.split("@", 1)[0] or "Skopli user",
    }


def _supabase_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
        return payload.get("msg") or payload.get("message") or payload.get("error_description") or "Supabase authentication failed."
    except Exception:
        return "Supabase authentication failed."


def _supabase_auth(method: str, path: str, payload: Optional[Dict[str, Any]] = None, token: Optional[str] = None):
    response = httpx.request(method, f"{SUPABASE_URL}{path}", headers=_supabase_headers(token), json=payload, timeout=15)
    if response.status_code >= 400:
        raise ValueError(_supabase_error(response))
    return response.json() if response.content else {}


def _hash_pwd(password: str, salt: str) -> str:
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return key.hex()


def create_token(user_id: str) -> str:
    token = f"skopli_{secrets.token_urlsafe(32)}"
    expires_at = (datetime.utcnow() + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    insert_token(token, user_id, expires_at)
    return token


def get_user_by_token(token: str) -> Optional[Dict[str, Any]]:
    if SUPABASE_ENABLED and not token.startswith("skopli_"):
        try:
            payload = _supabase_auth("GET", "/auth/v1/user", token=token)
            return _supabase_user(payload)
        except (ValueError, httpx.HTTPError):
            return None

    user_row = db_get_user_by_token(token)
    if not user_row:
        return None
    return {"user_id": user_row["user_id"], "email": user_row["email"], "name": user_row["name"]}


def signup_user(email: str, password: str, name: str) -> Tuple[Dict[str, Any], str]:
    email_clean = email.strip().lower()
    name_clean = name.strip()
    from app.password_rules import problem
    issue = problem(password, email_clean, name_clean)
    if issue:
        raise ValueError(issue)

    if SUPABASE_ENABLED:
        payload = _supabase_auth("POST", "/auth/v1/signup", {"email": email_clean, "password": password, "data": {"name": name_clean}})
        token = payload.get("access_token")
        user = payload.get("user")
        if not token or not user:
            raise ValueError("Account created. Check your email to confirm the account, then sign in.")
        return _supabase_user(user), token

    existing = get_user_by_email(email_clean)
    if existing:
        raise ValueError("An account with this email already exists.")
    salt = secrets.token_hex(16)
    pwd_hash = _hash_pwd(password, salt)
    user_id = f"usr_{secrets.token_hex(8)}"
    insert_user(user_id, email_clean, name_clean, pwd_hash, salt)
    return {"user_id": user_id, "email": email_clean, "name": name_clean}, create_token(user_id)


def login_user(email: str, password: str) -> Tuple[Dict[str, Any], str]:
    email_clean = email.strip().lower()

    if SUPABASE_ENABLED:
        payload = _supabase_auth("POST", "/auth/v1/token?grant_type=password", {"email": email_clean, "password": password})
        user = payload.get("user")
        token = payload.get("access_token")
        if not user or not token:
            raise ValueError("Invalid email or password.")
        return _supabase_user(user), token

    user_row = get_user_by_email(email_clean)
    if not user_row:
        raise ValueError("No account found with this email.")
    expected_hash = _hash_pwd(password, user_row["salt"])
    if not secrets.compare_digest(expected_hash, user_row["password_hash"]):
        raise ValueError("Incorrect password.")
    return {"user_id": user_row["user_id"], "email": user_row["email"], "name": user_row["name"]}, create_token(user_row["user_id"])


def logout_user(token: Optional[str]):
    if not token:
        return
    if SUPABASE_ENABLED:
        try:
            _supabase_auth("POST", "/auth/v1/logout", token=token)
        except (ValueError, httpx.HTTPError):
            pass
    else:
        revoke_token(token)
