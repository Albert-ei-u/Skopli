"""What each account may do: free trial, plan limits and automatic checks.

  trial    14 days of Pro for every new account, no card needed
  solo     up to 5 clients, 500 client emails a month, checks when you click
  pro      unlimited clients, 3,000 client emails a month, automatic checks every 15 minutes
  studio   like Pro (team seats come later)
  none     trial over and no plan: everything stays visible, but checking and adding clients need a plan

The paid plan comes from Stripe (app/billing.py); the trial clock starts the first time an account is seen.
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.db import get_connection

TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "14"))

LIMITS: Dict[str, Dict[str, Any]] = {
    "trial":  {"label": "Pro trial", "clients": None, "emails_per_month": 3000, "auto_checks": True},
    "solo":   {"label": "Solo",      "clients": 5,    "emails_per_month": 500,  "auto_checks": False},
    "pro":    {"label": "Pro",       "clients": None, "emails_per_month": 3000, "auto_checks": True},
    "studio": {"label": "Studio",    "clients": None, "emails_per_month": 3000, "auto_checks": True},
    "none":   {"label": "No plan",   "clients": 0,    "emails_per_month": 0,    "auto_checks": False},
}
PAID_ACTIVE = ("active", "trialing", "past_due")

# Features beyond the basics (scope checks, drafts, change orders, invoices), by plan.
PRO_FEATURES = {"auto_checks", "contract_upload", "invoice_email", "client_approval", "weekly_digest"}
FEATURES: Dict[str, set] = {"trial": PRO_FEATURES, "pro": PRO_FEATURES, "studio": PRO_FEATURES, "solo": set(), "none": set()}
FEATURE_NAMES = {
    "auto_checks": "Automatic inbox checks", "contract_upload": "Reading contracts with AI",
    "invoice_email": "Emailing invoices to clients", "client_approval": "Client approval links",
    "weekly_digest": "The weekly summary email",
}


def require(user_id: str, feature: str):
    """Raise a 402 with an upgrade message if the account's plan doesn't include this feature."""
    from fastapi import HTTPException
    ent = for_user(user_id)
    if feature not in ent["features"]:
        plan = "a plan" if ent["tier"] == "none" else "Pro"
        raise HTTPException(status_code=402, detail=f"{FEATURE_NAMES[feature]}: included with Pro and Studio. Upgrade to {plan} to unlock it.")
    return ent


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(value) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _account_row(user_id: str) -> Dict[str, Any]:
    """The account's billing row, created with a fresh trial the first time we see the account."""
    from app.billing import get_subscription, _save
    row = get_subscription(user_id)
    if not row or not row.get("trial_ends_at"):
        _save(user_id, trial_ends_at=(_now() + timedelta(days=TRIAL_DAYS)).isoformat(),
              auto_check=1 if not row or row.get("auto_check") is None else row.get("auto_check"))
        row = get_subscription(user_id)
    return row


def month_start() -> str:
    now = _now()
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc).strftime("%Y-%m-%d")


def usage(user_id: str) -> Dict[str, int]:
    conn = get_connection()
    clients = conn.execute("SELECT COUNT(*) AS n FROM clients WHERE owner_user_id = ?", (user_id,)).fetchone()["n"]
    emails = conn.execute("SELECT COUNT(*) AS n FROM requests WHERE owner_user_id = ? AND created_at >= ?",
                          (user_id, month_start())).fetchone()["n"]
    conn.close()
    return {"clients": int(clients), "emails_this_month": int(emails)}


def for_user(user_id: str) -> Dict[str, Any]:
    row = _account_row(user_id)
    paid = row.get("plan") if row.get("status") in PAID_ACTIVE and row.get("plan") in LIMITS else None
    trial_end = _parse(row.get("trial_ends_at"))
    trial_left = (trial_end - _now()).total_seconds() if trial_end else 0
    tier = paid or ("trial" if trial_left > 0 else "none")
    limits = LIMITS[tier]
    used = usage(user_id)
    emails_left = max(0, limits["emails_per_month"] - used["emails_this_month"])
    return {
        "tier": tier,
        "label": limits["label"],
        "trial_ends_at": trial_end.isoformat() if trial_end else None,
        "trial_days_left": max(0, int((trial_left + 86399) // 86400)) if not paid else 0,
        "limits": {k: limits[k] for k in ("clients", "emails_per_month", "auto_checks")},
        "usage": used,
        "emails_left_this_month": emails_left,
        "can_check": tier != "none" and emails_left > 0,
        "can_add_client": tier != "none" and (limits["clients"] is None or used["clients"] < limits["clients"]),
        "auto_check_enabled": bool(limits["auto_checks"] and (row.get("auto_check") if row.get("auto_check") is not None else 1)),
        "auto_check_setting": bool(row.get("auto_check") if row.get("auto_check") is not None else 1),
        "last_auto_check": row.get("last_auto_check"),
        "features": sorted(FEATURES[tier]),
        "weekly_digest": "weekly_digest" in FEATURES[tier] and bool(row.get("weekly_digest") if row.get("weekly_digest") is not None else 1),
        "weekly_digest_setting": bool(row.get("weekly_digest") if row.get("weekly_digest") is not None else 1),
        "last_digest_at": row.get("last_digest_at"),
        "last_scan_at": row.get("last_scan_at"),
    }


def check_blocked_reason(ent: Dict[str, Any]) -> Optional[str]:
    if ent["tier"] == "none":
        return "Your free trial has ended. Choose a plan to keep checking client email. Your clients and results are safe."
    if ent["emails_left_this_month"] <= 0:
        return f"You've checked {ent['limits']['emails_per_month']:,} client emails this month, your plan's limit. Upgrade or wait until next month."
    return None


def client_blocked_reason(ent: Dict[str, Any]) -> Optional[str]:
    if ent["tier"] == "none":
        return "Your free trial has ended. Choose a plan to add clients."
    if not ent["can_add_client"]:
        return f"Your {ent['label']} plan includes up to {ent['limits']['clients']} clients. Upgrade to Pro for unlimited clients."
    return None
