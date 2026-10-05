import os
from fastapi import FastAPI, HTTPException, Header, Depends, Request, Response, Cookie
from fastapi.responses import RedirectResponse
from urllib.parse import quote
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Any, Dict, Optional
import uuid
import threading
import time
import json
from pathlib import Path

from app.agent.core import process_cycle
from app.state import load_state, save_state, set_current_user, reset_current_user, current_user_id
from app.db import init_db
from app.db import list_clients, get_client, upsert_client, delete_client, get_mailbox, save_mailbox, delete_mailbox
from app.agent import tools
from app.schemas import (
    RequestItem, EscalationFlag, DraftInvoice, DeliverableLogEntry, ClientIn,
    UserSignup, UserLogin, UserResponse, AuthResponse
)
from app.auth import signup_user, login_user, get_user_by_token, logout_user
from app import oauth
from app import password_reset
from app import billing
from app import entitlements
from app import scheduler
from app.live_clients.email_client import get_credentials, test_email_connection

app = FastAPI(title="Skopli Agent API")
SESSION_MAX_AGE = 7 * 24 * 60 * 60
COOKIE_SECURE = os.getenv("ENVIRONMENT", "development").lower() == "production"
COOKIE_SAMESITE = "none" if COOKIE_SECURE else "lax"

AUTH_DISABLED = os.getenv("AUTH_DISABLED", "false").lower() == "true"
DEMO_USER = {"user_id": "demo-user", "email": "demo@skopli.local", "name": "Demo User"}

def get_current_user(authorization: Optional[str] = Header(None), session: Optional[str] = Cookie(None, alias="skopli_session")):
    if AUTH_DISABLED:
        return DEMO_USER
    authorization = authorization or (f"Bearer {session}" if session else None)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization[7:].strip()
    if not token or token != authorization[7:]:
        raise HTTPException(status_code=401, detail="Authentication required.")
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return user

@app.on_event("startup")
def on_startup():
    init_db()
    password_reset.init_reset_table()
    billing.init_billing_table()
    scheduler.start(start_check)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# ── Authentication Endpoints ─────────────────────────────────
@app.post("/auth/signup", response_model=AuthResponse)
def signup(req: UserSignup, response: Response):
    try:
        user, token = signup_user(req.email, req.password, req.name)
        response.set_cookie("skopli_session", token, max_age=SESSION_MAX_AGE, httponly=True, secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE, path="/")
        return {"user": user}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/auth/login", response_model=AuthResponse)
def login(req: UserLogin, response: Response):
    try:
        user, token = login_user(req.email, req.password)
        response.set_cookie("skopli_session", token, max_age=SESSION_MAX_AGE, httponly=True, secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE, path="/")
        return {"user": user}
    except ValueError as e:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

class ForgotPassword(BaseModel):
    email: str

@app.post("/auth/forgot")
def forgot_password(req: ForgotPassword):
    """Email a reset link. The answer is the same whether or not the account exists."""
    if "@" in req.email:
        password_reset.request_reset(req.email)
    return {"status": "sent"}

class ResetPassword(BaseModel):
    token: str
    password: str = Field(min_length=12, max_length=128)

@app.post("/auth/reset", response_model=AuthResponse)
def reset_password(req: ResetPassword, response: Response):
    try:
        user, token = password_reset.reset_password(req.token, req.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    response.set_cookie("skopli_session", token, max_age=SESSION_MAX_AGE, httponly=True, secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE, path="/")
    return {"user": user}

@app.post("/auth/logout")
def logout(response: Response, authorization: Optional[str] = Header(None), session: Optional[str] = Cookie(None, alias="skopli_session")):
    if authorization and authorization.startswith("Bearer "):
        logout_user(authorization[7:].strip())
    elif session:
        logout_user(session)
    response.delete_cookie("skopli_session", path="/")
    return {"status": "signed_out"}

# ── Sign in with Google / GitHub ────────────────────────────
OAUTH_STATE_COOKIE = "skopli_oauth_state"

def _login_redirect(message: str) -> RedirectResponse:
    return RedirectResponse(f"{oauth.FRONTEND_URL}/login?error={quote(message)}", status_code=303)

@app.get("/auth/providers")
def auth_providers():
    """Which social sign-in buttons are set up on this server."""
    return oauth.configured()

@app.get("/auth/oauth/{provider}/start")
def oauth_start(provider: str):
    if provider not in oauth.PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown sign-in provider.")
    if not oauth.configured()[provider]:
        return _login_redirect(f"{provider.title()} sign-in isn't set up yet. Use your email and password for now.")
    state = f"{provider}:{oauth.secrets.token_urlsafe(24)}"
    response = RedirectResponse(oauth.authorize_url(provider, state), status_code=303)
    # Lax (not None): the provider sends the user back with a top-level navigation, which carries Lax cookies.
    response.set_cookie(OAUTH_STATE_COOKIE, state, max_age=600, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/auth/oauth")
    return response

@app.get("/auth/oauth/{provider}/callback")
def oauth_callback(provider: str, code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None,
                   expected_state: Optional[str] = Cookie(None, alias=OAUTH_STATE_COOKIE)):
    if provider not in oauth.PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown sign-in provider.")
    if error:
        return _login_redirect("Sign-in was cancelled.")
    # The state must match the one we set, so a link from someone else can't sign you in to their account.
    if not code or not state or not expected_state or not oauth.secrets.compare_digest(state, expected_state):
        return _login_redirect("Sign-in expired. Please try again.")
    try:
        user, token = oauth.finish_sign_in(provider, code)
    except oauth.OAuthError as e:
        return _login_redirect(str(e))
    except Exception as e:
        print(f"[OAuth Error] {provider}: {e}")
        return _login_redirect("Something went wrong signing you in. Please try again.")
    # First time here (no inbox connected yet): continue sign-up by connecting the inbox.
    next_page = "/app" if get_mailbox(user["user_id"]) else "/welcome"
    response = RedirectResponse(f"{oauth.FRONTEND_URL}{next_page}", status_code=303)
    response.set_cookie("skopli_session", token, max_age=SESSION_MAX_AGE, httponly=True, secure=COOKIE_SECURE, samesite=COOKIE_SAMESITE, path="/")
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/oauth")
    return response

@app.get("/auth/me", response_model=UserResponse)
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    return user

_cycle_locks: Dict[str, threading.Lock] = {}

# Live progress of each user's check, read by the app while it runs.
_cycle_progress: Dict[str, Dict[str, Any]] = {}

def _cycle_worker(user_id: str, lock: threading.Lock):
    progress = _cycle_progress[user_id]
    def report(**fields):
        progress.update(fields)
    context_token = set_current_user(user_id)
    try:
        stats = {}
        actions = process_cycle(user_id=user_id, stats=stats, progress=report)
        report(stage="done", message="Done", result={"actions_taken": actions, "skipped": stats})
    except Exception as e:
        print(f"[Cycle Error] {e}")
        report(stage="error", message="The check failed. Please try again.", error=str(e)[:200])
    finally:
        progress["running"] = False
        progress["finished_at"] = time.time()
        reset_current_user(context_token)
        lock.release()

@app.get("/cycles/status")
def cycle_status(user: Dict[str, Any] = Depends(get_current_user)):
    return _cycle_progress.get(user["user_id"]) or {"running": False, "stage": "idle"}

def start_check(uid: str, source: str = "manual") -> bool:
    """Start a background check for this account. False if one is already running.
    Used by the "Check inbox" button and by the automatic checker."""
    # State is saved by rewriting the user's rows, so two overlapping cycles would overwrite each other.
    lock = _cycle_locks.setdefault(uid, threading.Lock())
    if not lock.acquire(blocking=False):
        return False
    _cycle_progress[uid] = {"running": True, "stage": "connecting", "message": "Connecting to your inbox", "started_at": time.time(),
                            "total": 0, "done": 0, "current": None, "skipped": {}, "result": None, "error": None, "source": source}
    threading.Thread(target=_cycle_worker, args=(uid, lock), daemon=True).start()
    return True

@app.post("/cycles/run")
def run_cycle(user: Dict[str, Any] = Depends(get_current_user)):
    """Start a check in the background; poll /cycles/status for progress and the result."""
    blocked = entitlements.check_blocked_reason(entitlements.for_user(user["user_id"]))
    if blocked:
        raise HTTPException(status_code=402, detail=blocked)
    if not start_check(user["user_id"]):
        raise HTTPException(status_code=409, detail="A check is already running.")
    return {"status": "started"}

class AutoCheckSetting(BaseModel):
    enabled: bool

@app.post("/settings/auto-check")
def set_auto_check(req: AutoCheckSetting, user: Dict[str, Any] = Depends(get_current_user)):
    """Turn automatic inbox checks on or off (they only run on plans that include them)."""
    entitlements.for_user(user["user_id"])  # make sure the account row exists
    billing._save(user["user_id"], auto_check=1 if req.enabled else 0)
    return entitlements.for_user(user["user_id"])

@app.get("/requests", response_model=List[RequestItem])
def get_requests(user: Dict[str, Any] = Depends(get_current_user)):
    state = load_state(user["user_id"])
    return state["requests"]

@app.get("/drafts")
def get_drafts(user: Dict[str, Any] = Depends(get_current_user)):
    state = load_state(user["user_id"])
    return state.get("drafts", [])

@app.get("/escalations", response_model=List[EscalationFlag])
def get_escalations(user: Dict[str, Any] = Depends(get_current_user)):
    state = load_state(user["user_id"])
    return [e for e in state["escalations"] if not e["resolved"]]

class ResolveRequest(BaseModel):
    decision: str  # "in_scope" | "billable" | "dismiss"
    hours: Optional[float] = None
    amount: Optional[float] = None

@app.post("/escalations/{id}/resolve")
def resolve_escalation(id: str, req: ResolveRequest, user: Dict[str, Any] = Depends(get_current_user)):
    uid = user["user_id"]
    state = load_state(uid)
    esc = next((e for e in state["escalations"] if e["flag_id"] == id), None)
    if not esc:
        raise HTTPException(status_code=404, detail="Escalation not found")
    esc["resolved"] = True
    save_state(state, uid)
    request = next((r for r in state["requests"] if r["request_id"] == esc["related_request_id"]), None)
    if request is None:
        return {"status": "resolved", "decision": req.decision}

    token = set_current_user(uid)
    try:
        if req.decision == "billable":
            client = get_client(uid, request["client_id"]) if request.get("client_id") else None
            amount = req.amount
            if amount is None and req.hours and client and client.get("hourly_rate"):
                amount = round(req.hours * float(client["hourly_rate"]), 2)
            tools.set_scope(request["request_id"], "out_of_scope", "You marked this as a billable extra.", request.get("contract_ref"), req.hours, amount)
            tools.log_billable_work(request["request_id"], request["client_name"], request.get("summary") or "Extra work", req.hours or 0, amount=amount, kind="extra")
        elif req.decision == "in_scope":
            tools.set_scope(request["request_id"], "in_scope", "You approved this as part of the agreed scope.", request.get("contract_ref"))
        state = load_state(uid)
        for r in state["requests"]:
            if r["request_id"] == request["request_id"]:
                r["status"] = "resolved"
        save_state(state, uid)
    finally:
        reset_current_user(token)
    return {"status": "resolved", "decision": req.decision}

class PriceRequest(BaseModel):
    hours: Optional[float] = None
    amount: Optional[float] = None

@app.post("/requests/{request_id}/price")
def price_extra(request_id: str, req: PriceRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Set or correct the hours/amount on an out-of-scope request."""
    uid = user["user_id"]
    state = load_state(uid)
    request = next((r for r in state["requests"] if r["request_id"] == request_id), None)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    amount = req.amount
    if amount is None and req.hours:
        client = get_client(uid, request["client_id"]) if request.get("client_id") else None
        if client and client.get("hourly_rate"):
            amount = round(req.hours * float(client["hourly_rate"]), 2)
    request.update({"scope_verdict": "out_of_scope", "est_hours": req.hours, "est_amount": amount})
    save_state(state, uid)
    return request

# ── Clients & scope ─────────────────────────────────────────
@app.get("/clients")
def get_clients(user: Dict[str, Any] = Depends(get_current_user)):
    return list_clients(user["user_id"])

@app.post("/clients")
def save_client(client: ClientIn, user: Dict[str, Any] = Depends(get_current_user)):
    if client.client_id and not get_client(user["user_id"], client.client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    if not client.client_id:  # editing existing clients is always allowed; adding new ones follows the plan
        blocked = entitlements.client_blocked_reason(entitlements.for_user(user["user_id"]))
        if blocked:
            raise HTTPException(status_code=402, detail=blocked)
    return upsert_client(user["user_id"], client.model_dump())

@app.delete("/clients/{client_id}")
def remove_client(client_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    if not delete_client(user["user_id"], client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return {"status": "deleted"}

@app.post("/clients/sample")
def load_sample_clients(user: Dict[str, Any] = Depends(get_current_user)):
    """Adds example clients matching the demo inbox, skipping names that already exist."""
    existing = {c["name"].lower() for c in list_clients(user["user_id"])}
    samples = json.loads((Path(__file__).parent.parent / "fixtures" / "mock_clients.json").read_text(encoding="utf-8"))
    added = [upsert_client(user["user_id"], ClientIn(**c).model_dump()) for c in samples if c["name"].lower() not in existing]
    return {"added": len(added)}

@app.get("/scope/summary")
def scope_summary(user: Dict[str, Any] = Depends(get_current_user)):
    uid = user["user_id"]
    extras = [r for r in load_state(uid)["requests"] if r.get("scope_verdict") == "out_of_scope"]
    per_client = []
    for c in list_clients(uid):
        mine = [r for r in extras if r.get("client_id") == c["client_id"]]
        per_client.append({
            "client_id": c["client_id"], "name": c["name"],
            "revisions_used": c.get("revisions_used") or 0, "revisions_included": c.get("revisions_included") or 0,
            "extras_count": len(mine), "extras_amount": round(sum(r.get("est_amount") or 0 for r in mine), 2),
        })
    return {
        "extras_count": len(extras),
        "extras_amount": round(sum(r.get("est_amount") or 0 for r in extras), 2),
        "unpriced_extras": len([r for r in extras if not r.get("est_amount")]),
        "clients": per_client,
    }

class InvoiceRequest(BaseModel):
    client_name: str

DEFAULT_HOURLY_RATE = 150.0

def generate_invoice(req: InvoiceRequest, user_id: Optional[str] = None):
    uid = user_id or current_user_id()
    state = load_state(uid)
    client = next((c for c in list_clients(uid) if c["name"] == req.client_name), None)
    rate = float(client["hourly_rate"]) if client and client.get("hourly_rate") else DEFAULT_HOURLY_RATE
    client_logs = [DeliverableLogEntry(**d) for d in state["deliverables"] if d["client_name"] == req.client_name]

    total = sum(log.amount if log.amount is not None else log.hours * rate for log in client_logs)
    
    invoice = DraftInvoice(
        invoice_id=str(uuid.uuid4()),
        client_name=req.client_name,
        line_items=client_logs,
        total_amount=total
    )
    return invoice

@app.post("/invoices/generate", response_model=DraftInvoice)
def generate_invoice_endpoint(req: InvoiceRequest, user: Dict[str, Any] = Depends(get_current_user)):
    return generate_invoice(req, user["user_id"])

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/email/status")
def email_status(user: Dict[str, Any] = Depends(get_current_user)):
    """This user's own mailbox connection. The suggested address is the one they signed in with."""
    box = get_mailbox(user["user_id"])
    return {
        "configured": bool(box),
        "address": box["address"] if box else None,
        "server": box["server"] if box else "imap.gmail.com",
        "connected_at": box["connected_at"] if box else None,
        "suggested_address": user.get("email"),
    }

class ConnectMailbox(BaseModel):
    email_address: Optional[str] = None
    app_password: str
    imap_server: Optional[str] = "imap.gmail.com"

@app.post("/email/connect")
def connect_email(req: ConnectMailbox, user: Dict[str, Any] = Depends(get_current_user)):
    """Check the mailbox credentials, then store them (password encrypted) for this user only."""
    address = (req.email_address or user.get("email") or "").strip().lower()
    password = req.app_password.replace(" ", "").strip()  # Gmail shows app passwords in groups of four
    server = (req.imap_server or "imap.gmail.com").strip()
    if not address or "@" not in address:
        raise HTTPException(status_code=400, detail="Enter the email address of the inbox to connect.")
    if not password:
        raise HTTPException(status_code=400, detail="Enter the app password for this inbox.")
    if not test_email_connection(address, password, server):
        raise HTTPException(status_code=400, detail="Couldn't sign in to that inbox. Check the address and the app password (not your normal password).")
    save_mailbox(user["user_id"], address, password, server)
    return {"configured": True, "address": address, "server": server}

@app.post("/email/verify")
def verify_email(user: Dict[str, Any] = Depends(get_current_user)):
    box = get_mailbox(user["user_id"], with_password=True)
    if not box:
        raise HTTPException(status_code=400, detail="No inbox connected yet.")
    if not test_email_connection(box["address"], box["password"], box["server"]):
        raise HTTPException(status_code=502, detail="Couldn't reach the inbox. The app password may have been revoked; reconnect it.")
    return {"verified": True, "address": box["address"], "server": box["server"]}

@app.post("/email/disconnect")
def disconnect_email(user: Dict[str, Any] = Depends(get_current_user)):
    delete_mailbox(user["user_id"])
    return {"configured": False}

@app.post("/data/clear")
def clear_data(user: Dict[str, Any] = Depends(get_current_user)):
    """Clear all processed data (requests, escalations, drafts, deliverables) from the database."""
    from app.db import reset_db_to_demo
    from app.mock_data.inbox_client import reset_mock_inbox
    reset_db_to_demo(user["user_id"])
    if os.environ.get("DEMO_INBOX", "false").lower() == "true":
        reset_mock_inbox()
    return {"status": "cleared", "message": "All data cleared. Run a new cycle to process real emails."}

# ── Plans & billing (Stripe) ────────────────────────────────
app.include_router(billing.build_router(get_current_user))
