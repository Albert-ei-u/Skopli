"""Links you can send to clients: an online copy of an invoice, and a page to approve a change order.

Each link carries a random token. Only a hash of it is stored, links expire after 60 days, and an
approval link can be answered once.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.db import get_connection

LINK_DAYS = 60


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def init_links_table():
    conn = get_connection()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS share_links (
        token_hash TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        ref_id TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        answered_at TEXT,
        answer TEXT
    )
    """)
    conn.commit()
    conn.close()


def create(user_id: str, kind: str, ref_id: str) -> str:
    token = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(days=LINK_DAYS)).isoformat()
    conn = get_connection()
    conn.execute("INSERT INTO share_links (token_hash, owner_user_id, kind, ref_id, expires_at) VALUES (?, ?, ?, ?, ?)",
                 (_hash(token), user_id, kind, ref_id, expires))
    conn.commit()
    conn.close()
    return token


def resolve(token: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM share_links WHERE token_hash = ?", (_hash(token or ""),)).fetchone()
    conn.close()
    if not row:
        return None
    link = dict(row)
    if datetime.fromisoformat(str(link["expires_at"])) < datetime.now(timezone.utc):
        return None
    return link


def answer(token: str, value: str) -> bool:
    """Record the client's answer once. False if it was already answered."""
    conn = get_connection()
    row = conn.execute("SELECT answered_at FROM share_links WHERE token_hash = ?", (_hash(token),)).fetchone()
    if not row or row["answered_at"]:
        conn.close()
        return False
    conn.execute("UPDATE share_links SET answered_at = ?, answer = ? WHERE token_hash = ?",
                 (datetime.now(timezone.utc).isoformat(), value, _hash(token)))
    conn.commit()
    conn.close()
    return True
