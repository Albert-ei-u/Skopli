import os
from fastapi import FastAPI, HTTPException, Header, Depends, Request, Response, Cookie
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Any, Dict, Optional
import uuid
import json
from pathlib import Path

from app.agent.core import process_cycle
from app.state import load_state, save_state, set_current_user, reset_current_user, current_user_id
from app.db import init_db
from app.schemas import (
    RequestItem, EscalationFlag, DraftInvoice, DeliverableLogEntry,
    UserSignup, UserLogin, UserResponse, AuthResponse
)
from app.auth import signup_user, login_user, get_user_by_token, logout_user
from app.live_clients.email_client import get_credentials, test_email_connection

app = FastAPI(title="Skopli Agent API")
SESSION_MAX_AGE = 7 * 24 * 60 * 60
COOKIE_SECURE = os.getenv("ENVIRONMENT", "development").lower() == "production"
COOKIE_SAMESITE = "none" if COOKIE_SECURE else "lax"

AUTH_DISABLED = os.getenv("AUTH_DISABLED", "true").lower() == "true"
DEMO_USER = {"user_id": "demo-user", "email": "demo@skopli.local", "name": "Demo User"}

def get_current_user(authorization: Optional[str] = Header(None), session: Optional[str] = Cookie(None)):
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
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

@app.post("/auth/logout")
def logout(response: Response, authorization: Optional[str] = Header(None), session: Optional[str] = Cookie(None)):
    if authorization and authorization.startswith("Bearer "):
        logout_user(authorization[7:].strip())
    elif session:
        logout_user(session)
    response.delete_cookie("skopli_session", path="/")
    return {"status": "signed_out"}

@app.get("/auth/me", response_model=UserResponse)
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    return user

@app.post("/cycles/run")
def run_cycle(user: Dict[str, Any] = Depends(get_current_user)):
    context_token = set_current_user(user["user_id"])
    try:
        actions = process_cycle(user_id=user["user_id"])
    finally:
        reset_current_user(context_token)
    return {"status": "success", "actions_taken": actions}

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
    decision: str

@app.post("/escalations/{id}/resolve")
def resolve_escalation(id: str, req: ResolveRequest, user: Dict[str, Any] = Depends(get_current_user)):
    state = load_state(user["user_id"])
    for esc in state["escalations"]:
        if esc["flag_id"] == id:
            esc["resolved"] = True
            # In a real app we'd take action based on decision
            save_state(state, user["user_id"])
            return {"status": "resolved", "decision": req.decision}
    raise HTTPException(status_code=404, detail="Escalation not found")

class InvoiceRequest(BaseModel):
    client_name: str

def generate_invoice(req: InvoiceRequest, user_id: Optional[str] = None):
    state = load_state(user_id or current_user_id())
    client_logs = [DeliverableLogEntry(**d) for d in state["deliverables"] if d["client_name"] == req.client_name]
    
    total = sum(log.hours * 150 for log in client_logs) # Assuming $150/hr rate
    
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
    address, password, server = get_credentials()
    return {
        "configured": bool(address and password),
        "address": address,
        "server": server,
        "storage": "deployment environment"
    }

@app.post("/email/verify")
def verify_email(user: Dict[str, Any] = Depends(get_current_user)):
    address, password, server = get_credentials()
    if not address or not password:
        raise HTTPException(status_code=400, detail="Email credentials are not configured in the deployment environment.")
    if not test_email_connection(address, password, server):
        raise HTTPException(status_code=502, detail="The mailbox could not be verified. Check the email address, app password, and IMAP server.")
    return {"verified": True, "address": address, "server": server}

@app.post("/data/clear")
def clear_data(user: Dict[str, Any] = Depends(get_current_user)):
    """Clear all processed data (requests, escalations, drafts, deliverables) from the database."""
    from app.db import reset_db_to_demo
    reset_db_to_demo(user["user_id"])
    return {"status": "cleared", "message": "All data cleared. Run a new cycle to process real emails."}
