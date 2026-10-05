"""Automatic inbox checks for plans that include them (Pro, Studio and the trial).

A background thread wakes up every minute and starts a check for each account that:
has automatic checks on, has an inbox connected, has at least one client, and wasn't checked
in the last AUTO_CHECK_MINUTES (default 15). Checks use the same path as the "Check inbox" button.

Note: on hosts that put idle servers to sleep (Render's free plan), the server only runs while it gets
traffic. Keep it awake with an uptime ping to /health every 10 minutes, or use a paid instance.
"""
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from app.db import get_connection

INTERVAL_MINUTES = int(os.getenv("AUTO_CHECK_MINUTES", "15"))
FIRST_RUN_DELAY_SECONDS = 120
_started = False


def _due_accounts():
    conn = get_connection()
    rows = conn.execute(
        "SELECT m.owner_user_id AS uid FROM mailboxes m "
        "WHERE EXISTS (SELECT 1 FROM clients c WHERE c.owner_user_id = m.owner_user_id)"
    ).fetchall()
    conn.close()
    return [r["uid"] for r in rows]


def _tick(start_check):
    from app import entitlements, billing
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=INTERVAL_MINUTES)
    for uid in _due_accounts():
        try:
            ent = entitlements.for_user(uid)
            if not ent["auto_check_enabled"] or entitlements.check_blocked_reason(ent):
                continue
            last = entitlements._parse(ent["last_auto_check"])
            if last and last > cutoff:
                continue
            if start_check(uid, source="auto"):
                billing._save(uid, last_auto_check=datetime.now(timezone.utc).isoformat())
                print(f"[Auto check] Started for {uid}", flush=True)
        except Exception as e:
            print(f"[Auto check] {uid}: {e}", flush=True)


def _digest_tick():
    from app import billing, digest, entitlements
    conn = get_connection()
    users = [r["user_id"] for r in conn.execute("SELECT user_id FROM users").fetchall()]
    conn.close()
    for uid in users:
        try:
            ent = entitlements.for_user(uid)
            if ent["weekly_digest"] and digest.due(ent["last_digest_at"]):
                billing._save(uid, last_digest_at=datetime.now(timezone.utc).isoformat())  # mark first: never send twice
                digest.send(uid)
                print(f"[Weekly summary] Sent to {uid}", flush=True)
        except Exception as e:
            print(f"[Weekly summary] {uid}: {e}", flush=True)


def start(start_check):
    """Start the background loop once. `start_check(user_id, source)` returns True if a check began."""
    global _started
    if _started or os.getenv("AUTO_CHECKS", "true").lower() != "true":
        return
    _started = True

    def loop():
        time.sleep(FIRST_RUN_DELAY_SECONDS)
        while True:
            _tick(start_check)
            if datetime.now(timezone.utc).weekday() == 0:
                _digest_tick()
            time.sleep(60)

    threading.Thread(target=loop, daemon=True, name="auto-checks").start()
    print(f"[Auto check] Every {INTERVAL_MINUTES} minutes for eligible accounts.", flush=True)
