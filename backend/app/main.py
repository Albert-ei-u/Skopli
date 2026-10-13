import os
from fastapi import FastAPI, HTTPException, Header, Depends, Request, Response, Cookie, UploadFile, File
from fastapi.responses import RedirectResponse
from fastapi.concurrency import run_in_threadpool
from urllib.parse import quote
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Any, Dict, Optional
import uuid
from datetime import datetime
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
from app import contract_extract
from app import invoicing
from app import digest
from app import sharing
from app import demo
from app import activity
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
    invoicing.init_invoice_table()
    sharing.init_links_table()
    activity.init_activity_table()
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
def send_welcome(user: Dict[str, Any]):
    def _send():
        from app import emails
        from app.password_reset import _send_email
        subject, text, html = emails.welcome(user.get("name", ""))
        _send_email(user["email"], subject, text, html=html)
    threading.Thread(target=_send, daemon=True).start()

@app.post("/auth/signup", response_model=AuthResponse)
def signup(req: UserSignup, response: Response):
    try:
        user, token = signup_user(req.email, req.password, req.name)
        send_welcome(user)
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

@app.get("/email/connect/google/start")
def gmail_connect_start(user: Dict[str, Any] = Depends(get_current_user)):
    """Send the signed-in user to Google to allow Skopli to read their Gmail (no app password)."""
    if not oauth.configured()["google"]:
        return RedirectResponse(f"{oauth.FRONTEND_URL}/app?gmail=unavailable#settings", status_code=303)
    state = f"gmail:{oauth.secrets.token_urlsafe(24)}"
    response = RedirectResponse(oauth.gmail_authorize_url(state, user.get("email", "")), status_code=303)
    response.set_cookie(OAUTH_STATE_COOKIE, state, max_age=600, httponly=True, secure=COOKIE_SECURE, samesite="lax", path="/auth/oauth")
    return response

@app.get("/auth/oauth/{provider}/callback")
def oauth_callback(provider: str, code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None,
                   expected_state: Optional[str] = Cookie(None, alias=OAUTH_STATE_COOKIE),
                   session_token: Optional[str] = Cookie(None, alias="skopli_session")):
    if provider not in oauth.PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown sign-in provider.")
    if error:
        if state and state.startswith("gmail:"):
            return RedirectResponse(f"{oauth.FRONTEND_URL}/app?gmail=cancelled#settings", status_code=303)
        return _login_redirect("Sign-in was cancelled.")
    # The state must match the one we set, so a link from someone else can't sign you in to their account.
    if not code or not state or not expected_state or not oauth.secrets.compare_digest(state, expected_state):
        return _login_redirect("Sign-in expired. Please try again.")
    if state.startswith("gmail:"):
        return _finish_gmail(code, session_token)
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

def _finish_gmail(code: str, session_token: Optional[str]):
    """Google sent the user back after allowing inbox access: store the grant for their account."""
    back = lambda outcome: RedirectResponse(f"{oauth.FRONTEND_URL}/app?gmail={outcome}#settings", status_code=303)
    user = get_user_by_token(session_token) if session_token else None
    if not user:
        return _login_redirect("Please sign in again, then connect your Gmail.")
    try:
        address, refresh_token = oauth.finish_gmail_connect(code)
    except oauth.OAuthError as e:
        print(f"[Gmail connect] {e}", flush=True)
        return back("denied")
    save_mailbox(user["user_id"], address, "oauth_refresh:" + refresh_token, "imap.gmail.com")
    response = back("connected")
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/oauth")
    return response

@app.get("/auth/me", response_model=UserResponse)
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    return user

_cycle_locks: Dict[str, threading.Lock] = {}

# Live progress of each user's check, read by the app while it runs.
_cycle_progress: Dict[str, Dict[str, Any]] = {}

def _cycle_worker(user_id: str, lock: threading.Lock, scan_days: Optional[int] = None):
    progress = _cycle_progress[user_id]
    def report(**fields):
        progress.update(fields)
    context_token = set_current_user(user_id)
    try:
        stats = {}
        actions = process_cycle(user_id=user_id, stats=stats, progress=report, scan_days=scan_days)
        activity.record_check(user_id, actions, load_state(user_id)["requests"], scan=bool(scan_days))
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

def start_check(uid: str, source: str = "manual", scan_days: Optional[int] = None) -> bool:
    """Start a background check for this account. False if one is already running.
    Used by the "Check inbox" button and by the automatic checker."""
    # State is saved by rewriting the user's rows, so two overlapping cycles would overwrite each other.
    lock = _cycle_locks.setdefault(uid, threading.Lock())
    if not lock.acquire(blocking=False):
        return False
    _cycle_progress[uid] = {"running": True, "stage": "connecting", "message": "Connecting to your inbox", "started_at": time.time(),
                            "total": 0, "done": 0, "current": None, "skipped": {}, "result": None, "error": None, "source": source}
    threading.Thread(target=_cycle_worker, args=(uid, lock, scan_days), daemon=True).start()
    return True

@app.post("/cycles/scan")
def scan_history(days: int = 60, user: Dict[str, Any] = Depends(get_current_user)):
    """Check client email from the past `days` days (read or unread) to find extra work already requested."""
    uid = user["user_id"]
    blocked = entitlements.check_blocked_reason(entitlements.for_user(uid))
    if blocked:
        raise HTTPException(status_code=402, detail=blocked)
    if not get_mailbox(uid):
        raise HTTPException(status_code=400, detail="Connect your inbox first.")
    if not list_clients(uid):
        raise HTTPException(status_code=400, detail="Add a client first, so Skopli knows whose emails to look for.")
    if not start_check(uid, source="scan", scan_days=max(7, min(days, 90))):
        raise HTTPException(status_code=409, detail="A check is already running.")
    billing._save(uid, last_scan_at=datetime.utcnow().isoformat())
    return {"status": "started"}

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

class DraftEdit(BaseModel):
    body: str

def _find_draft(state, draft_id):
    draft = next((d for d in state.get("drafts", []) if d.get("draft_id") == draft_id), None)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft

@app.post("/drafts/{draft_id}")
def edit_draft(draft_id: str, req: DraftEdit, user: Dict[str, Any] = Depends(get_current_user)):
    """Save your edits to a draft reply."""
    if not req.body.strip():
        raise HTTPException(status_code=400, detail="The reply can't be empty.")
    state = load_state(user["user_id"])
    draft = _find_draft(state, draft_id)
    draft["body"] = req.body.strip()[:20000]
    save_state(state, user["user_id"])
    return draft

@app.post("/drafts/{draft_id}/gmail")
def draft_to_gmail(draft_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Put the (edited) reply in the Drafts folder of your connected inbox, ready to send."""
    state = load_state(user["user_id"])
    draft = _find_draft(state, draft_id)
    box = get_mailbox(user["user_id"], with_password=True)
    if not box:
        raise HTTPException(status_code=400, detail="Connect your inbox in Settings first.")
    request = next((r for r in state["requests"] if r["request_id"] == draft.get("request_id")), {})
    from app.live_clients.email_client import save_draft_replies
    saved = save_draft_replies([(request.get("sender") or draft["client_name"], request.get("summary") or "Your request", draft["body"])], box)
    if not saved:
        raise HTTPException(status_code=502, detail="Couldn't reach your inbox. Try again in a moment.")
    return {"saved": True, "address": box["address"]}

# ── Change orders: the client said yes (or no) to a billable extra ──
class AcceptExtra(BaseModel):
    amount: Optional[float] = None

def _extra_request(state, request_id):
    request = next((r for r in state["requests"] if r["request_id"] == request_id), None)
    if not request:
        raise HTTPException(status_code=404, detail="Request not found")
    if request.get("scope_verdict") != "out_of_scope":
        raise HTTPException(status_code=400, detail="Only billable extras can be accepted or declined.")
    return request

def _accept_extra(uid: str, request_id: str, amount_override: Optional[float] = None, how: str = "you") -> Dict[str, Any]:
    """Shared by "Client accepted" in the app and the client's own approval link."""
    req = AcceptExtra(amount=amount_override)
    state = load_state(uid)
    request = _extra_request(state, request_id)
    amount = req.amount if req.amount is not None else request.get("est_amount")
    if not amount or amount <= 0:
        raise HTTPException(status_code=400, detail="Set the agreed price first.")
    agreed = datetime.utcnow().strftime("%d %b %Y")
    client = get_client(uid, request["client_id"]) if request.get("client_id") else None
    if client:
        line = f"Change order: {request.get('summary') or 'extra work'} (${amount:,.0f}, agreed {agreed})"
        client["deliverables"] = ((client.get("deliverables") or "").rstrip() + "\n" + line).strip()
        client["project_fee"] = float(client.get("project_fee") or 0) + float(amount)
        upsert_client(uid, {k: client.get(k) for k in ("client_id", "name", "contact_emails", "pricing_model", "hourly_rate", "project_fee",
                                                      "revisions_included", "revisions_used", "deliverables", "exclusions", "notes")})
    request.update({"scope_verdict": "accepted", "status": "resolved", "est_amount": round(float(amount), 2),
                    "scope_reason": f"Accepted as a paid change order on {agreed}" + (" by the client, via your approval link." if how == "client" else ".")})
    for esc in state["escalations"]:
        if esc.get("related_request_id") == request_id:
            esc["resolved"] = True
    state["deliverables"].append({"entry_id": str(uuid.uuid4()), "request_id": request_id, "client_name": request["client_name"],
                                  "description": f"Change order: {request.get('summary') or 'extra work'}", "hours": request.get("est_hours") or 0,
                                  "date_logged": datetime.utcnow().isoformat(), "amount": round(float(amount), 2), "kind": "extra"})
    save_state(state, uid)
    return {"request": request, "client": get_client(uid, request["client_id"]) if client else None}


@app.post("/requests/{request_id}/accept")
def accept_extra(request_id: str, req: AcceptExtra, user: Dict[str, Any] = Depends(get_current_user)):
    """The client agreed to pay: add the work to their agreement and fee, and log it as billable."""
    return _accept_extra(user["user_id"], request_id, req.amount)

@app.post("/requests/{request_id}/decline")
def decline_extra(request_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """The client didn't want the paid extra: close it without changing the agreement."""
    state = load_state(user["user_id"])
    request = _extra_request(state, request_id)
    request.update({"scope_verdict": "declined", "status": "resolved", "scope_reason": "The client decided not to go ahead with this extra."})
    save_state(state, user["user_id"])
    return {"request": request}

# ── Read a contract to fill in a new client's agreement ──
@app.post("/clients/extract")
async def extract_contract(file: UploadFile = File(...), user: Dict[str, Any] = Depends(get_current_user)):
    entitlements.require(user["user_id"], "contract_upload")
    data = await file.read()
    try:
        text = contract_extract.document_text(file.filename or "", data)
        return await run_in_threadpool(contract_extract.extract_agreement, text)
    except contract_extract.ExtractError as e:
        raise HTTPException(status_code=400, detail=str(e))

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
    extras = [r for r in load_state(uid)["requests"] if r.get("scope_verdict") in ("out_of_scope", "accepted")]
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
        "accepted_count": len([r for r in extras if r.get("scope_verdict") == "accepted"]),
        "accepted_amount": round(sum(r.get("est_amount") or 0 for r in extras if r.get("scope_verdict") == "accepted"), 2),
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

# ── Invoices ────────────────────────────────────────────────
class NewInvoice(BaseModel):
    client_name: str
    entry_ids: Optional[List[str]] = None
    notes: str = ""

class InvoiceStatus(BaseModel):
    status: str

@app.get("/invoices")
def get_invoices(user: Dict[str, Any] = Depends(get_current_user)):
    uid = user["user_id"]
    return {"invoices": invoicing.list_invoices(uid), "unbilled": invoicing.unbilled(uid), "summary": invoicing.summary(uid),
            "from": {"name": user.get("name"), "email": user.get("email")}}

@app.post("/invoices")
def create_invoice(req: NewInvoice, user: Dict[str, Any] = Depends(get_current_user)):
    try:
        return invoicing.create_invoice(user["user_id"], req.client_name, req.entry_ids, req.notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/invoices/{invoice_id}/status")
def invoice_status(invoice_id: str, req: InvoiceStatus, user: Dict[str, Any] = Depends(get_current_user)):
    try:
        return invoicing.set_status(user["user_id"], invoice_id, req.status)
    except LookupError:
        raise HTTPException(status_code=404, detail="Invoice not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# ── Links for clients: online invoice and change-order approval ──
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

class SendToClient(BaseModel):
    to: Optional[str] = None
    message: str = ""

def _client_address(uid: str, client_id: Optional[str], client_name: str, given: Optional[str]) -> str:
    if given and "@" in given:
        return given.strip()
    client = get_client(uid, client_id) if client_id else next((c for c in list_clients(uid) if c["name"] == client_name), None)
    emails = [e.strip() for e in ((client or {}).get("contact_emails") or "").split(",") if "@" in e]
    if not emails:
        raise HTTPException(status_code=400, detail="This client has no email address on file. Add one to the client, or type it in.")
    return emails[0]

@app.post("/invoices/{invoice_id}/send")
def send_invoice(invoice_id: str, req: SendToClient, user: Dict[str, Any] = Depends(get_current_user)):
    """Email the invoice to the client with a link to view or print it. Replies go to you."""
    uid = user["user_id"]
    entitlements.require(uid, "invoice_email")
    invoice = invoicing.get_invoice(uid, invoice_id)
    if not invoice or invoice["status"] == "void":
        raise HTTPException(status_code=404, detail="Invoice not found")
    to = _client_address(uid, invoice.get("client_id"), invoice["client_name"], req.to)
    link = f"{FRONTEND_URL}/p/{sharing.create(uid, 'invoice', invoice_id)}"
    sender = user.get("name") or user.get("email")
    lines = [f"Hi,", "", (req.message.strip() + "\n") if req.message.strip() else "",
             f"Here is invoice {invoice['number']} for {invoice_amount(invoice)}, due {invoice['due_date']}.", "",
             *[f"  - {i['description']}: ${i['amount']:,.2f}" for i in invoice["items"]], "",
             f"View or print the invoice: {link}", "", "Thank you,", sender]
    from app.password_reset import _send_email
    from app import emails
    if not _send_email(to, f"Invoice {invoice['number']} from {sender}", "\n".join(l for l in lines if l is not None),
                       reply_to=user.get("email", ""), sender_name=f"{sender} via Skopli",
                       html=emails.invoice(sender, invoice, link, req.message.strip())):
        raise HTTPException(status_code=502, detail="Couldn't send the email. Try again in a moment.")
    if invoice["status"] == "draft":
        invoicing.set_status(uid, invoice_id, "sent")
    return {"sent": True, "to": to, "link": link}

def invoice_amount(invoice) -> str:
    return f"${invoice['total_amount']:,.2f}"

@app.post("/requests/{request_id}/approval-link")
def approval_link(request_id: str, req: Optional[SendToClient] = None, send: bool = False, user: Dict[str, Any] = Depends(get_current_user)):
    req = req or SendToClient()
    """A page where the client approves or declines this extra work themselves. Optionally emailed to them."""
    uid = user["user_id"]
    entitlements.require(uid, "client_approval")
    state = load_state(uid)
    request = _extra_request(state, request_id)
    if not request.get("est_amount"):
        raise HTTPException(status_code=400, detail="Set the price first, so the client knows what they're approving.")
    link = f"{FRONTEND_URL}/p/{sharing.create(uid, 'approval', request_id)}"
    if not send:
        return {"link": link}
    to = _client_address(uid, request.get("client_id"), request["client_name"], req.to or request.get("sender"))
    sender = user.get("name") or user.get("email")
    body = "\n".join([f"Hi,", "", f"About your request \u201c{request.get('summary')}\u201d: this is outside what we agreed, so I'd do it as an add-on for ${request['est_amount']:,.0f}.",
                     "", f"Approve or decline here (takes a few seconds): {link}", "", "Thanks,", sender])
    from app.password_reset import _send_email
    from app import emails
    if not _send_email(to, f"Approve extra work: {request.get('summary')}", body, reply_to=user.get("email", ""), sender_name=f"{sender} via Skopli",
                       html=emails.approval(sender, request, link)):
        raise HTTPException(status_code=502, detail="Couldn't send the email. Try again in a moment.")
    return {"link": link, "sent": True, "to": to}

def _public_link(token: str) -> Dict[str, Any]:
    link = sharing.resolve(token)
    if not link:
        raise HTTPException(status_code=404, detail="This link is invalid or has expired. Ask for a new one.")
    return link

def _owner(uid: str) -> Dict[str, str]:
    conn = get_connection_for_owner()
    row = conn.execute("SELECT name, email FROM users WHERE user_id = ?", (uid,)).fetchone()
    conn.close()
    return {"name": row["name"], "email": row["email"]} if row else {"name": "", "email": ""}

def get_connection_for_owner():
    from app.db import get_connection
    return get_connection()

@app.get("/public/{token}")
def public_page(token: str):
    """What a client sees when they open a link from you (no sign-in)."""
    link = _public_link(token)
    uid, owner = link["owner_user_id"], _owner(link["owner_user_id"])
    if link["kind"] == "invoice":
        invoice = invoicing.get_invoice(uid, link["ref_id"])
        if not invoice or invoice["status"] == "void":
            raise HTTPException(status_code=404, detail="This invoice is no longer available.")
        return {"kind": "invoice", "from": owner, "invoice": invoice}
    request = next((r for r in load_state(uid)["requests"] if r["request_id"] == link["ref_id"]), None)
    if not request:
        raise HTTPException(status_code=404, detail="This request is no longer available.")
    return {"kind": "approval", "from": owner, "answered": link["answer"], "request": {
        "client_name": request["client_name"], "summary": request.get("summary"), "reason": request.get("scope_reason"),
        "contract_ref": request.get("contract_ref"), "amount": request.get("est_amount"), "hours": request.get("est_hours"),
        "status": request.get("scope_verdict")}}

class PublicAnswer(BaseModel):
    answer: str  # "approve" | "decline"

@app.post("/public/{token}/answer")
def public_answer(token: str, req: PublicAnswer):
    link = _public_link(token)
    if link["kind"] != "approval" or req.answer not in ("approve", "decline"):
        raise HTTPException(status_code=400, detail="This link can't be answered.")
    if not sharing.answer(token, req.answer):
        raise HTTPException(status_code=409, detail="You've already answered. Thank you!")
    uid = link["owner_user_id"]
    state = load_state(uid)
    request = next((r for r in state["requests"] if r["request_id"] == link["ref_id"]), None)
    if request and request.get("scope_verdict") == "out_of_scope":
        token_ctx = set_current_user(uid)
        try:
            if req.answer == "approve":
                _accept_extra(uid, link["ref_id"], how="client")
                activity.log(uid, "approved", f"{request['client_name']} approved ${request.get('est_amount') or 0:,.0f} of extra work", request.get("summary", ""), link["ref_id"])
            else:
                request.update({"scope_verdict": "declined", "status": "resolved", "scope_reason": "The client declined this extra via your approval link."})
                save_state(state, uid)
                activity.log(uid, "declined", f"{request['client_name']} declined the extra work", request.get("summary", ""), link["ref_id"])
        finally:
            reset_current_user(token_ctx)
    return {"answer": req.answer}

# ── Weekly summary email ────────────────────────────────────
class DigestSetting(BaseModel):
    enabled: bool

@app.post("/settings/weekly-digest")
def set_weekly_digest(req: DigestSetting, user: Dict[str, Any] = Depends(get_current_user)):
    entitlements.for_user(user["user_id"])
    billing._save(user["user_id"], weekly_digest=1 if req.enabled else 0)
    return entitlements.for_user(user["user_id"])

@app.post("/digest/send-now")
def send_digest_now(user: Dict[str, Any] = Depends(get_current_user)):
    """Send this week's summary to yourself right away (to see what it looks like)."""
    entitlements.require(user["user_id"], "weekly_digest")
    if not digest.send(user["user_id"]):
        raise HTTPException(status_code=502, detail="Couldn't send the email. Check the email settings on the server.")
    return {"sent": True, "to": user.get("email")}

# ── "Try it now" on the homepage (no account) ───────────────
class DemoCheck(BaseModel):
    email: str
    agreement: str
    rate: float = 0

@app.post("/demo/check")
def demo_check(req: DemoCheck, request: Request):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    if not demo.allow(ip):
        raise HTTPException(status_code=429, detail="You've tried the demo a few times. Create a free account to keep going.")
    try:
        return demo.check(req.email, req.agreement, req.rate)
    except demo.DemoError as e:
        raise HTTPException(status_code=400, detail=str(e))

# ── Delete my account ───────────────────────────────────────
class DeleteAccount(BaseModel):
    confirm: str

ACCOUNT_TABLES = ("requests", "escalations", "drafts", "deliverables", "clients", "seen_emails", "mailbox_memory",
                  "mailboxes", "invoices", "share_links", "subscriptions", "activity")

@app.post("/account/delete")
def delete_account(req: DeleteAccount, response: Response, user: Dict[str, Any] = Depends(get_current_user)):
    """Permanently delete the account and everything Skopli stored for it. Cancels any paid plan first."""
    if req.confirm.strip().upper() != "DELETE":
        raise HTTPException(status_code=400, detail='Type DELETE to confirm.')
    uid = user["user_id"]
    sub = billing.get_subscription(uid) or {}
    if sub.get("subscription_id") and sub.get("status") in ("active", "trialing", "past_due") and os.getenv("STRIPE_SECRET_KEY"):
        try:
            billing.stripe.Subscription.cancel(sub["subscription_id"], api_key=os.getenv("STRIPE_SECRET_KEY"))
        except Exception as e:
            print(f"[Account] Could not cancel Stripe subscription for {uid}: {e}", flush=True)
            raise HTTPException(status_code=502, detail="Couldn't cancel your subscription with Stripe. Please try again, or cancel it in Manage billing first.")
    from app.db import get_connection
    conn = get_connection()
    for table in ("escalations", "drafts", "deliverables"):  # rows that point at requests go first
        conn.execute(f"DELETE FROM {table} WHERE owner_user_id = ?", (uid,))
    for table in ACCOUNT_TABLES:
        conn.execute(f"DELETE FROM {table} WHERE owner_user_id = ?", (uid,))
    conn.execute("DELETE FROM password_resets WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM tokens WHERE user_id = ?", (uid,))
    conn.execute("DELETE FROM users WHERE user_id = ?", (uid,))
    conn.commit()
    conn.close()
    response.delete_cookie("skopli_session", path="/")
    print(f"[Account] Deleted {uid} and all its data.", flush=True)
    return {"deleted": True}

# ── Activity feed (the bell) ────────────────────────────────
@app.get("/notifications")
def notifications(user: Dict[str, Any] = Depends(get_current_user)):
    feed = activity.recent(user["user_id"])
    ent = entitlements.for_user(user["user_id"])
    if ent["tier"] == "trial" and ent["trial_days_left"] <= 3:  # a live reminder, not stored
        feed["items"].insert(0, {"event_id": "trial", "kind": "trial", "title": f"Your Pro trial ends in {ent['trial_days_left']} day{'s' if ent['trial_days_left'] != 1 else ''}",
                                 "detail": "Choose a plan to keep checking client email.", "created_at": datetime.utcnow().isoformat(), "seen": False})
    return feed

@app.post("/notifications/seen")
def notifications_seen(user: Dict[str, Any] = Depends(get_current_user)):
    activity.mark_seen(user["user_id"])
    return {"ok": True}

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
        "method": box["method"] if box else None,
        "google_available": oauth.configured()["google"],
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
