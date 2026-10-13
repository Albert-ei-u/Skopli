"""Subscriptions with Stripe: Checkout to subscribe, the customer portal to manage, webhooks to stay in sync.

Settings:
  STRIPE_SECRET_KEY        sk_test_... in test mode (sandbox), sk_live_... when going live
  STRIPE_WEBHOOK_SECRET    whsec_... from the webhook endpoint (or `stripe listen` locally)
  STRIPE_PRICE_SOLO / _PRO / _STUDIO   the monthly price IDs (price_...), created by scripts/stripe_setup.py

Card details never reach Skopli: Stripe's hosted pages collect them. Skopli only stores the customer and
subscription IDs and the plan's status.
"""
import os
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from app.db import get_connection

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
PLANS = ("solo", "pro", "studio")
ACTIVE = ("active", "trialing", "past_due")  # past_due keeps access while Stripe retries the card


def _key() -> str:
    key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Payments aren't set up yet.")
    return key


def _price_ids() -> Dict[str, str]:
    """Plan -> Stripe price ID. Values that aren't price IDs (e.g. "$19") are ignored, with a hint in the log."""
    ids = {}
    for plan in PLANS:
        value = os.getenv(f"STRIPE_PRICE_{plan.upper()}", "").strip()
        if value and not value.startswith("price_"):
            print(f"[Billing] STRIPE_PRICE_{plan.upper()}={value!r} is not a Stripe price ID (they start with price_). Run scripts/stripe_setup.py.")
            value = ""
        ids[plan] = value
    return ids


def _plan_for_price(price_id: str) -> Optional[str]:
    return next((plan for plan, pid in _price_ids().items() if pid and pid == price_id), None)


def init_billing_table():
    conn = get_connection()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS subscriptions (
        owner_user_id TEXT PRIMARY KEY,
        customer_id TEXT,
        subscription_id TEXT,
        plan TEXT,
        status TEXT,
        current_period_end TEXT,
        cancel_at_period_end INTEGER DEFAULT 0,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    conn.commit()
    from app.db import _add_column
    for col, coltype in (("trial_ends_at", "TEXT"), ("auto_check", "INTEGER"), ("last_auto_check", "TEXT"),
                         ("weekly_digest", "INTEGER"), ("last_digest_at", "TEXT"), ("last_scan_at", "TEXT")):
        _add_column(conn, "subscriptions", col, coltype)
    conn.commit()
    conn.close()


def get_subscription(user_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM subscriptions WHERE owner_user_id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def _save(user_id: str, **fields):
    current = get_subscription(user_id) or {}
    merged = {**current, **fields, "owner_user_id": user_id}
    cols = ["owner_user_id", "customer_id", "subscription_id", "plan", "status", "current_period_end", "cancel_at_period_end",
            "trial_ends_at", "auto_check", "last_auto_check", "weekly_digest", "last_digest_at", "last_scan_at"]
    conn = get_connection()
    conn.execute("DELETE FROM subscriptions WHERE owner_user_id = ?", (user_id,))
    conn.execute(f"INSERT INTO subscriptions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                 tuple(merged.get(c) for c in cols))
    conn.commit()
    conn.close()


def _user_for_customer(customer_id: str) -> Optional[str]:
    conn = get_connection()
    row = conn.execute("SELECT owner_user_id FROM subscriptions WHERE customer_id = ?", (customer_id,)).fetchone()
    conn.close()
    return row["owner_user_id"] if row else None


def _plain(obj) -> Dict[str, Any]:
    """Stripe objects as plain dicts (they support dict access, but plain dicts are predictable)."""
    return obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)


def _sync_subscription(sub, user_id: Optional[str] = None):
    """Store a Stripe subscription's state for its user."""
    sub = _plain(sub)
    before = (get_subscription(user_id) or {}).get("status") if user_id else None
    user_id = user_id or (sub.get("metadata") or {}).get("user_id") or _user_for_customer(sub["customer"])
    if not user_id:
        print(f"[Billing] Subscription {sub['id']} has no matching Skopli user; ignored.")
        return
    item = sub["items"]["data"][0] if sub.get("items") and sub["items"]["data"] else {}
    period_end = sub.get("current_period_end") or item.get("current_period_end")  # moved onto items in newer API versions
    _save(user_id,
          customer_id=sub["customer"],
          subscription_id=sub["id"],
          plan=_plan_for_price((item.get("price") or {}).get("id", "")),
          status=sub["status"],
          current_period_end=datetime.fromtimestamp(period_end, tz=timezone.utc).isoformat() if period_end else None,
          cancel_at_period_end=1 if sub.get("cancel_at_period_end") else 0)
    if sub["status"] == "past_due" and before != "past_due":
        from app import activity
        activity.log(user_id, "payment", "Your last payment didn't go through", "Update your card in Plan & billing to keep your plan.")


def status_for(user_id: str) -> Dict[str, Any]:
    sub = get_subscription(user_id) or {}
    active = sub.get("status") in ACTIVE and bool(sub.get("plan"))
    return {
        "enabled": bool(os.getenv("STRIPE_SECRET_KEY")),
        "test_mode": os.getenv("STRIPE_SECRET_KEY", "").strip().startswith(("sk_test_", "rk_test_")),
        "key_type": (os.getenv("STRIPE_SECRET_KEY", "").strip()[:8] or "missing"),
        "plan": sub.get("plan") if active else None,
        "status": sub.get("status"),
        "current_period_end": sub.get("current_period_end"),
        "cancel_at_period_end": bool(sub.get("cancel_at_period_end")),
        "has_customer": bool(sub.get("customer_id")),
        "plans_available": [p for p, pid in _price_ids().items() if pid],
        "entitlements": __import__("app.entitlements", fromlist=["for_user"]).for_user(user_id),
    }


def _stripe_call(action: str, fn, *args, **kwargs):
    """Run a Stripe call; turn Stripe's errors into a clear message instead of a crash.

    (A crash returns a 500 without CORS headers, which the browser reports as a confusing CORS error.)
    """
    try:
        return fn(*args, **kwargs)
    except stripe.AuthenticationError:
        print(f"[Billing] {action}: Stripe rejected STRIPE_SECRET_KEY. Use the full secret key (sk_test_... / sk_live_...).", flush=True)
        raise HTTPException(status_code=502, detail="Payments are misconfigured (invalid Stripe key). Please try again later.")
    except stripe.InvalidRequestError as e:
        print(f"[Billing] {action}: Stripe said: {e.user_message or e}", flush=True)
        hint = " Check that the STRIPE_PRICE_* IDs come from the same Stripe account and mode as the secret key." if "price" in str(e).lower() else ""
        raise HTTPException(status_code=502, detail=f"Stripe couldn't start this: {e.user_message or e}.{hint}")
    except stripe.StripeError as e:
        print(f"[Billing] {action}: Stripe error: {e}", flush=True)
        raise HTTPException(status_code=502, detail="Couldn't reach Stripe. Please try again in a moment.")


class CheckoutRequest(BaseModel):
    plan: str


def build_router(get_current_user: Callable) -> APIRouter:
    router = APIRouter(prefix="/billing")

    @router.get("/status")
    def billing_status(user: Dict[str, Any] = Depends(get_current_user)):
        return status_for(user["user_id"])

    @router.post("/checkout")
    def create_checkout(req: CheckoutRequest, user: Dict[str, Any] = Depends(get_current_user)):
        """Start Stripe Checkout for a monthly plan; the browser is sent to the returned URL."""
        key = _key()
        price = _price_ids().get(req.plan)
        if not price:
            raise HTTPException(status_code=400, detail="That plan isn't available.")
        current = status_for(user["user_id"])
        if current["plan"]:
            raise HTTPException(status_code=400, detail="You already have a plan. Use “Manage billing” to change it.")
        sub = get_subscription(user["user_id"]) or {}
        session = _stripe_call("checkout", stripe.checkout.Session.create,
            api_key=key,
            mode="subscription",
            line_items=[{"price": price, "quantity": 1}],
            client_reference_id=user["user_id"],
            customer=sub.get("customer_id") or None,
            customer_email=None if sub.get("customer_id") else user.get("email"),
            subscription_data={"metadata": {"user_id": user["user_id"], "plan": req.plan}},
            metadata={"user_id": user["user_id"], "plan": req.plan},
            allow_promotion_codes=True,
            success_url=f"{FRONTEND_URL}/app?checkout=success&session_id={{CHECKOUT_SESSION_ID}}#billing",
            cancel_url=f"{FRONTEND_URL}/app?checkout=cancelled#billing",
        )
        return {"url": session.url}

    @router.post("/confirm")
    def confirm_checkout(session_id: str, user: Dict[str, Any] = Depends(get_current_user)):
        """Called when the user returns from Checkout, so the plan shows at once even if the webhook is slow."""
        key = _key()
        session = _plain(_stripe_call("confirm", stripe.checkout.Session.retrieve, session_id, api_key=key, expand=["subscription"]))
        if session.get("client_reference_id") != user["user_id"]:
            raise HTTPException(status_code=403, detail="That checkout belongs to another account.")
        if session.get("subscription"):
            _sync_subscription(session["subscription"], user["user_id"])
        return status_for(user["user_id"])

    @router.post("/portal")
    def billing_portal(user: Dict[str, Any] = Depends(get_current_user)):
        """Stripe's customer portal: change plan, update card, see invoices, cancel."""
        key = _key()
        sub = get_subscription(user["user_id"]) or {}
        if not sub.get("customer_id"):
            raise HTTPException(status_code=400, detail="You don't have a billing account yet. Choose a plan first.")
        portal = _stripe_call("portal", stripe.billing_portal.Session.create, api_key=key, customer=sub["customer_id"], return_url=f"{FRONTEND_URL}/app#billing")
        return {"url": portal.url}

    @router.post("/webhook")
    async def stripe_webhook(request: Request, stripe_signature: Optional[str] = Header(None, alias="Stripe-Signature")):
        """Stripe tells us about renewals, failed payments, plan changes and cancellations here."""
        secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
        if not secret:
            raise HTTPException(status_code=503, detail="Webhook secret not configured.")
        payload = await request.body()
        try:
            event = stripe.Webhook.construct_event(payload, stripe_signature or "", secret)
        except (ValueError, stripe.SignatureVerificationError):
            raise HTTPException(status_code=400, detail="Invalid signature.")

        obj = _plain(event["data"]["object"])
        if event["type"] == "checkout.session.completed" and obj.get("subscription"):
            sub = _stripe_call("webhook", stripe.Subscription.retrieve, obj["subscription"], api_key=_key())
            _sync_subscription(sub, obj.get("client_reference_id"))
        elif event["type"] in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
            _sync_subscription(obj)
        return {"received": True}

    return router
