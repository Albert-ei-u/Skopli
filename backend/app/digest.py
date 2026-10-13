"""Weekly summary email: what Skopli caught in the last 7 days, and what's waiting.

Sent on Mondays (from 08:00 UTC) by the automatic checker to accounts that have it switched on,
and on demand with "Send me one now". Uses the same email service as password resets (Brevo).
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.db import get_connection
from app.state import load_state

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")


def _account(user_id: str) -> Optional[Dict[str, str]]:
    conn = get_connection()
    row = conn.execute("SELECT email, name FROM users WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return {"email": row["email"], "name": row["name"] or ""} if row else None


def _since(value, cutoff: datetime) -> bool:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        return when >= cutoff
    except (TypeError, ValueError):
        return False


def build(user_id: str) -> Dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    state = load_state(user_id)
    week = [r for r in state["requests"] if _since(r.get("created_at"), cutoff)]
    extras = [r for r in week if r.get("scope_verdict") in ("out_of_scope", "accepted")]
    open_escalations = {e["related_request_id"] for e in state["escalations"] if not e.get("resolved")}
    waiting = [r for r in state["requests"] if r["request_id"] in open_escalations]
    drafted = {d["request_id"] for d in state.get("drafts", [])}
    ready = [r for r in state["requests"] if r["request_id"] in drafted and r.get("status") == "drafted"]
    return {
        "emails_checked": len(week),
        "extras": [{"client": r["client_name"], "summary": r.get("summary") or "", "amount": r.get("est_amount") or 0,
                    "accepted": r.get("scope_verdict") == "accepted"} for r in extras],
        "extras_total": round(sum(r.get("est_amount") or 0 for r in extras), 2),
        "waiting": [{"client": r["client_name"], "summary": r.get("summary") or ""} for r in waiting[:5]],
        "waiting_count": len(waiting),
        "drafts_ready": len(ready),
    }


def compose(name: str, data: Dict[str, Any]) -> (str, str):
    first = (name or "").split(" ")[0] or "there"
    money = lambda n: f"${n:,.0f}"
    if data["extras"]:
        subject = f"Skopli caught {money(data['extras_total'])} in extra work this week"
    elif data["waiting_count"]:
        subject = f"{data['waiting_count']} client request{'s' if data['waiting_count'] != 1 else ''} waiting for your decision"
    else:
        subject = "Your week with Skopli"
    lines = [f"Hi {first},", "", "Here's your week with Skopli:", "",
             f"  Client emails checked:   {data['emails_checked']}",
             f"  Billable extras caught:  {len(data['extras'])} ({money(data['extras_total'])})",
             f"  Waiting on you:          {data['waiting_count']}",
             f"  Draft replies ready:     {data['drafts_ready']}", ""]
    if data["extras"]:
        lines.append("Extra work your clients asked for:")
        for e in data["extras"][:8]:
            status = "accepted" if e["accepted"] else "to send"
            lines.append(f"  - {e['client']}: {e['summary']}  {money(e['amount']) if e['amount'] else 'unpriced'} ({status})")
        lines.append("")
    if data["waiting"]:
        lines.append("Needs your decision:")
        lines += [f"  - {w['client']}: {w['summary']}" for w in data["waiting"]]
        lines.append("")
    if not data["emails_checked"] and not data["waiting_count"]:
        lines += ["No new client email this week. Skopli will keep watching.", ""]
    lines += [f"Open Skopli: {FRONTEND_URL}/app", "", "— Skopli",
              "", f"You get this every Monday. Turn it off in Settings: {FRONTEND_URL}/app#settings"]
    return subject, "\n".join(lines)


def send(user_id: str) -> bool:
    account = _account(user_id)
    if not account:
        return False
    from app.password_reset import _send_email
    from app import emails
    data = build(user_id)
    subject, body = compose(account["name"], data)
    return _send_email(account["email"], subject, body, html=emails.weekly(account["name"], subject, body, data))


def due(last_sent: Optional[str]) -> bool:
    """Monday from 08:00 UTC, and not already sent this week."""
    now = datetime.now(timezone.utc)
    if now.weekday() != 0 or now.hour < 8:
        return False
    return not last_sent or not _since(last_sent, now - timedelta(days=6))
