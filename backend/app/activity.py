"""The activity feed behind the bell icon: things worth knowing that happened while you were away."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.db import get_connection


def init_activity_table():
    conn = get_connection()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS activity (
        event_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        title TEXT NOT NULL,
        detail TEXT,
        ref TEXT,
        created_at TEXT NOT NULL,
        seen INTEGER DEFAULT 0
    )
    """)
    conn.commit()
    conn.close()


def log(user_id: str, kind: str, title: str, detail: str = "", ref: str = ""):
    """kind: extra | approved | declined | scan | payment | trial | info"""
    try:
        conn = get_connection()
        conn.execute("INSERT INTO activity (event_id, owner_user_id, kind, title, detail, ref, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (str(uuid.uuid4()), user_id, kind, title[:200], (detail or "")[:400], ref or "", datetime.now(timezone.utc).isoformat()))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[Activity] {e}", flush=True)


def recent(user_id: str, limit: int = 30) -> Dict[str, Any]:
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM activity WHERE owner_user_id = ? ORDER BY created_at DESC LIMIT ?", (user_id, limit)).fetchall()]
    unseen = conn.execute("SELECT COUNT(*) AS n FROM activity WHERE owner_user_id = ? AND seen = 0", (user_id,)).fetchone()["n"]
    conn.close()
    for r in rows:
        r["seen"] = bool(r["seen"])
    return {"items": rows, "unseen": int(unseen)}


def mark_seen(user_id: str):
    conn = get_connection()
    conn.execute("UPDATE activity SET seen = 1 WHERE owner_user_id = ? AND seen = 0", (user_id,))
    conn.commit()
    conn.close()


def record_check(user_id: str, actions: List[Dict[str, Any]], requests: List[Dict[str, Any]], scan: bool):
    """After a check: one entry per billable extra, and a summary for a scan of the past."""
    by_id = {r["request_id"]: r for r in requests}
    by_email = {r.get("source_email_id"): r for r in requests}
    total = 0.0
    for a in actions:
        if a.get("scope_verdict") != "out_of_scope":
            continue
        r = by_email.get(a.get("email_id")) or {}
        amount = float(r.get("est_amount") or 0)
        total += amount
        if not scan:
            log(user_id, "extra", f"{a.get('client')} asked for extra work" + (f" · ${amount:,.0f}" if amount else ""), a.get("subject", ""), r.get("request_id", ""))
    if scan:
        extras = sum(1 for a in actions if a.get("scope_verdict") == "out_of_scope")
        if extras:
            log(user_id, "scan", f"Scan found ${total:,.0f} of extra work", f"{extras} request{'s' if extras != 1 else ''} in the last 60 days went beyond what was agreed.")
        else:
            log(user_id, "scan", "Scan finished: no extra work found", f"Checked {len(actions)} client emails from the last 60 days.")
