from typing import Dict, Any, Tuple
from contextvars import ContextVar
import uuid
from datetime import datetime
from app.state import load_state, save_state
from app.schemas import DeliverableLogEntry, RequestStatus
from app.mock_data.calendar_client import check_conflict

# During a check, Gmail drafts are collected here and saved together over one connection.
pending_drafts: ContextVar = ContextVar("pending_drafts", default=None)

def draft_reply(request_id: str, client_name: str, reply_body: str) -> str:
    """Drafts a reply to an email."""
    state = load_state()
    draft = {
        "draft_id": str(uuid.uuid4()),
        "request_id": request_id,
        "client_name": client_name,
        "body": reply_body,
        "created_at": datetime.utcnow().isoformat()
    }
    state["drafts"] = [d for d in state["drafts"] if d.get("request_id") != request_id] + [draft]
    subject, recipient = "Re: Your Request", client_name

    for req in state["requests"]:
        if req["request_id"] == request_id:
            req["status"] = RequestStatus.drafted.value
            subject = req.get("summary", "Re: Your Request")
            recipient = req.get("sender") or client_name
            
    save_state(state)
    
    # Live Email Integration
    import os
    if os.environ.get("EMAIL_ADDRESS") and os.environ.get("EMAIL_APP_PASSWORD"):
        queue = pending_drafts.get()
        if queue is not None:
            queue.append((recipient, subject, reply_body))
        else:
            from app.live_clients.email_client import save_draft_reply
            save_draft_reply(recipient, subject, reply_body)
        
    return f"Reply drafted successfully for request {request_id}."

def escalate_to_human(request_id: str, reason: str, human_prompt: str, urgency: str = "normal", email_summary: str = "") -> str:
    """Escalates a request to a human with a specific prompt, urgency level, and email context."""
    state = load_state()
    
    if not email_summary:
        for req in state.get("requests", []):
            if req.get("request_id") == request_id:
                email_summary = req.get("summary", "")
                break

    escalation = {
        "flag_id": str(uuid.uuid4()),
        "related_request_id": request_id,
        "reason": reason,
        "human_prompt": human_prompt,
        "urgency": urgency,
        "email_summary": email_summary,
        "resolved": False
    }
    state["escalations"].append(escalation)
    
    for req in state["requests"]:
        if req["request_id"] == request_id:
            req["status"] = RequestStatus.needs_human.value
            req["urgency"] = urgency
            
    save_state(state)
    return f"Escalated to human for request {request_id}."

def set_scope(request_id: str, verdict: str, reason: str = "", contract_ref: str = None, est_hours: float = None, est_amount: float = None) -> None:
    """Records the scope verdict on a request."""
    state = load_state()
    for req in state["requests"]:
        if req["request_id"] == request_id:
            req.update({"scope_verdict": verdict, "scope_reason": reason, "contract_ref": contract_ref})
            if est_hours is not None:
                req["est_hours"] = est_hours
            if est_amount is not None:
                req["est_amount"] = est_amount
    save_state(state)

def flag_out_of_scope(request_id: str, client_name: str, reason: str, contract_reference: str, reply_body: str, estimated_hours: float = None, hourly_rate: float = None) -> str:
    """Marks a request as billable extra work and drafts a change-order reply."""
    amount = round(estimated_hours * hourly_rate, 2) if estimated_hours and hourly_rate else None
    set_scope(request_id, "out_of_scope", reason, contract_reference, estimated_hours, amount)
    draft_reply(request_id, client_name, reply_body)
    return f"Flagged as out of scope for {client_name}" + (f" (est. ${amount:,.0f})." if amount else ".")

def check_calendar_and_propose(request_id: str, requested_date: str, requested_time: str, alternative_time: str, client_name: str = "Unknown") -> str:
    """Checks for calendar conflict and drafts a reply proposing a time."""
    conflict = check_conflict(requested_date, requested_time)
    if conflict:
        reply = f"Unfortunately, I have a conflict on {requested_date} at {requested_time}. Would {alternative_time} work instead?"
    else:
        reply = f"Yes, {requested_date} at {requested_time} works for me. I'll send an invite."
    
    return draft_reply(request_id, client_name, reply)

def log_billable_work(request_id: str, client_name: str, description: str, hours: float, amount: float = None, kind: str = "work") -> str:
    """Logs billable work (kind="work") or an approved out-of-scope extra (kind="extra")."""
    state = load_state()
    entry = DeliverableLogEntry(
        entry_id=str(uuid.uuid4()),
        client_name=client_name,
        description=description,
        hours=hours or 0,
        date_logged=datetime.utcnow().isoformat()
    ).model_dump()
    entry.update({"request_id": request_id, "amount": amount, "kind": kind})
    state["deliverables"].append(entry)

    for req in state["requests"]:
        if req["request_id"] == request_id and kind == "work":
            req["status"] = RequestStatus.resolved.value
            
    save_state(state)
    return f"Logged {hours} hours for {client_name}."
