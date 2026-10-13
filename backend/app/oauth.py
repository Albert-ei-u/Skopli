"""Sign in with Google or GitHub (OAuth 2.0 authorization-code flow).

Flow: /auth/oauth/{provider}/start redirects to the provider with a random `state` (also kept in a
short-lived cookie). The provider sends the user back to /auth/oauth/{provider}/callback with a code;
we check the state, exchange the code for an access token, read the user's *verified* email, find or
create the Skopli account for that email, start a normal Skopli session and send them to the app.

Configure with GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET and GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET.
The redirect URL to register with each provider is {BACKEND_URL}/auth/oauth/{provider}/callback.
"""
import os
import secrets
from typing import Dict, Optional, Tuple
from urllib.parse import urlencode

import httpx
from dotenv import load_dotenv

from app.auth import create_token, _hash_pwd
from app.db import get_user_by_email, insert_user

load_dotenv()

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

PROVIDERS = {
    "google": {
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "scope": "openid email profile",
        "client_id": os.getenv("GOOGLE_CLIENT_ID", ""),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
    },
    "github": {
        "authorize_url": "https://github.com/login/oauth/authorize",
        "token_url": "https://github.com/login/oauth/access_token",
        "scope": "read:user user:email",
        "client_id": os.getenv("GITHUB_CLIENT_ID", ""),
        "client_secret": os.getenv("GITHUB_CLIENT_SECRET", ""),
    },
}


class OAuthError(Exception):
    """A problem we can show to the user on the login page."""


def configured() -> Dict[str, bool]:
    return {name: bool(p["client_id"] and p["client_secret"]) for name, p in PROVIDERS.items()}


def redirect_uri(provider: str) -> str:
    return f"{BACKEND_URL}/auth/oauth/{provider}/callback"


def authorize_url(provider: str, state: str) -> str:
    p = PROVIDERS[provider]
    params = {"client_id": p["client_id"], "redirect_uri": redirect_uri(provider), "scope": p["scope"], "state": state}
    if provider == "google":
        params.update({"response_type": "code", "prompt": "select_account"})
    else:
        params["allow_signup"] = "true"
    return f"{p['authorize_url']}?{urlencode(params)}"


def _exchange_code(provider: str, code: str) -> str:
    p = PROVIDERS[provider]
    response = httpx.post(p["token_url"], headers={"Accept": "application/json"}, timeout=15, data={
        "client_id": p["client_id"], "client_secret": p["client_secret"], "code": code,
        "redirect_uri": redirect_uri(provider), "grant_type": "authorization_code",
    })
    token = response.json().get("access_token") if response.status_code == 200 else None
    if not token:
        raise OAuthError("Sign-in was not completed. Please try again.")
    return token


def _google_profile(access_token: str) -> Tuple[str, str]:
    info = httpx.get("https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {access_token}"}, timeout=15).json()
    if not info.get("email") or not info.get("email_verified"):
        raise OAuthError("Your Google account has no verified email address.")
    return info["email"], info.get("name") or info["email"].split("@")[0]


def _github_profile(access_token: str) -> Tuple[str, str]:
    headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"}
    user = httpx.get("https://api.github.com/user", headers=headers, timeout=15).json()
    emails = httpx.get("https://api.github.com/user/emails", headers=headers, timeout=15).json()
    verified = [e for e in emails if isinstance(e, dict) and e.get("verified")] if isinstance(emails, list) else []
    primary = next((e for e in verified if e.get("primary")), verified[0] if verified else None)
    if not primary:
        raise OAuthError("Your GitHub account has no verified email address.")
    return primary["email"], user.get("name") or user.get("login") or primary["email"].split("@")[0]


def finish_sign_in(provider: str, code: str) -> Tuple[Dict[str, str], str]:
    """Exchange the code, then find or create the Skopli account for the provider's verified email."""
    access_token = _exchange_code(provider, code)
    email, name = (_google_profile if provider == "google" else _github_profile)(access_token)
    email = email.strip().lower()

    row = get_user_by_email(email)
    if row:
        user = {"user_id": row["user_id"], "email": row["email"], "name": row["name"]}
    else:
        # No password for this account; it signs in through the provider. A random hash keeps
        # password sign-in impossible until the user sets one.
        salt = secrets.token_hex(16)
        user = {"user_id": f"usr_{secrets.token_hex(8)}", "email": email, "name": name.strip()[:120]}
        insert_user(user["user_id"], email, user["name"], _hash_pwd(secrets.token_urlsafe(32), salt), salt)
        from app.main import send_welcome
        send_welcome(user)
    return user, create_token(user["user_id"])


# ── Connect Gmail with Google (instead of an app password) ──────────────────
GMAIL_SCOPE = "https://mail.google.com/ openid email"


def gmail_authorize_url(state: str, login_hint: str = "") -> str:
    p = PROVIDERS["google"]
    params = {"client_id": p["client_id"], "redirect_uri": redirect_uri("google"), "scope": GMAIL_SCOPE, "state": state,
              "response_type": "code", "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"}
    if login_hint:
        params["login_hint"] = login_hint
    return f"{p['authorize_url']}?{urlencode(params)}"


def finish_gmail_connect(code: str) -> Tuple[str, str]:
    """Exchange the code for a long-lived refresh token and the Gmail address it belongs to."""
    p = PROVIDERS["google"]
    response = httpx.post(p["token_url"], timeout=15, data={
        "client_id": p["client_id"], "client_secret": p["client_secret"], "code": code,
        "redirect_uri": redirect_uri("google"), "grant_type": "authorization_code"})
    tokens = response.json() if response.status_code == 200 else {}
    if not tokens.get("refresh_token") or not tokens.get("access_token"):
        raise OAuthError("Google didn't grant inbox access. Please try again and allow Skopli to read your email.")
    if "mail.google.com" not in tokens.get("scope", ""):
        raise OAuthError("Skopli needs permission to read your Gmail. Please try again and tick the Gmail box.")
    email, _ = _google_profile(tokens["access_token"])
    return email.lower(), tokens["refresh_token"]


_access_cache: Dict[str, Tuple[str, float]] = {}


def gmail_access_token(refresh_token: str) -> str:
    """A fresh access token for IMAP (cached until shortly before it expires)."""
    import time
    cached = _access_cache.get(refresh_token)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    p = PROVIDERS["google"]
    response = httpx.post(p["token_url"], timeout=15, data={
        "client_id": p["client_id"], "client_secret": p["client_secret"],
        "refresh_token": refresh_token, "grant_type": "refresh_token"})
    data = response.json() if response.status_code == 200 else {}
    if not data.get("access_token"):
        raise OAuthError("Google access to this inbox was removed. Reconnect it in Settings.")
    _access_cache[refresh_token] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
    return data["access_token"]
