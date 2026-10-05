"""Invoices for billable work: accepted change orders and logged hours, grouped per client.

An invoice copies its line items when created, so it stays the same even if the work log changes later.
Work that is on an invoice (that isn't void) is never offered for invoicing again.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.db import get_connection, list_clients
from app.state import load_state

DEFAULT_RATE = 150.0
PAYMENT_DAYS = 14
STATUSES = ("draft", "sent", "paid", "void")


def init_invoice_table():
    from app.db import _add_column
    conn = get_connection()
    for col, coltype in (("number", "TEXT"), ("client_id", "TEXT"), ("items", "TEXT"), ("due_date", "TEXT"),
                         ("paid_at", "TEXT"), ("notes", "TEXT"), ("currency", "TEXT")):
        _add_column(conn, "invoices", col, coltype)
    conn.commit()
    conn.close()


def _row(r) -> Dict[str, Any]:
    d = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(r).items()}
    d["items"] = json.loads(d.get("items") or "[]")
    return d


def list_invoices(user_id: str) -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM invoices WHERE owner_user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
    conn.close()
    return [_row(r) for r in rows]


def get_invoice(user_id: str, invoice_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM invoices WHERE owner_user_id = ? AND invoice_id = ?", (user_id, invoice_id)).fetchone()
    conn.close()
    return _row(row) if row else None


def _invoiced_entry_ids(user_id: str) -> set:
    return {item["entry_id"] for inv in list_invoices(user_id) if inv["status"] != "void" for item in inv["items"]}


def unbilled(user_id: str) -> List[Dict[str, Any]]:
    """Billable work not on an invoice yet, grouped by client, with each line priced."""
    clients = {c["name"]: c for c in list_clients(user_id)}
    done = _invoiced_entry_ids(user_id)
    groups: Dict[str, Dict[str, Any]] = {}
    for entry in load_state(user_id)["deliverables"]:
        entry_id = entry.get("entry_id") or entry.get("log_id")
        if not entry_id or entry_id in done:
            continue
        client = clients.get(entry["client_name"])
        rate = float((client or {}).get("hourly_rate") or 0) or DEFAULT_RATE
        hours = float(entry.get("hours") or 0)
        amount = entry.get("amount")
        amount = float(amount) if amount is not None else round(hours * rate, 2)
        if amount <= 0:
            continue
        group = groups.setdefault(entry["client_name"], {
            "client_name": entry["client_name"], "client_id": (client or {}).get("client_id"),
            "contact_emails": (client or {}).get("contact_emails", ""), "items": [], "total": 0.0})
        group["items"].append({
            "entry_id": entry_id, "description": entry.get("description") or "Work",
            "kind": entry.get("kind") or "work", "hours": hours,
            "rate": None if entry.get("amount") is not None else rate, "amount": round(amount, 2),
            "date": str(entry.get("date_logged") or "")[:10],
        })
        group["total"] = round(group["total"] + amount, 2)
    return sorted(groups.values(), key=lambda g: -g["total"])


def _next_number(user_id: str) -> str:
    conn = get_connection()
    count = conn.execute("SELECT COUNT(*) AS n FROM invoices WHERE owner_user_id = ?", (user_id,)).fetchone()["n"]
    conn.close()
    return f"INV-{int(count) + 1:04d}"


def create_invoice(user_id: str, client_name: str, entry_ids: Optional[List[str]] = None, notes: str = "") -> Dict[str, Any]:
    group = next((g for g in unbilled(user_id) if g["client_name"] == client_name), None)
    if not group:
        raise ValueError("There's nothing left to invoice for this client.")
    items = [i for i in group["items"] if not entry_ids or i["entry_id"] in entry_ids]
    if not items:
        raise ValueError("Choose at least one item to invoice.")
    invoice_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    conn = get_connection()
    conn.execute(
        "INSERT INTO invoices (invoice_id, owner_user_id, client_name, total_amount, status, number, client_id, items, due_date, notes, currency, created_at) "
        "VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, 'USD', ?)",
        (invoice_id, user_id, client_name, round(sum(i["amount"] for i in items), 2), _next_number(user_id), group["client_id"],
         json.dumps(items), (now + timedelta(days=PAYMENT_DAYS)).strftime("%Y-%m-%d"), notes.strip()[:2000], now.isoformat()))
    conn.commit()
    conn.close()
    return get_invoice(user_id, invoice_id)


def set_status(user_id: str, invoice_id: str, status: str) -> Dict[str, Any]:
    if status not in STATUSES:
        raise ValueError("Unknown status.")
    invoice = get_invoice(user_id, invoice_id)
    if not invoice:
        raise LookupError("Invoice not found")
    if invoice["status"] == "void":
        raise ValueError("A void invoice can't be changed. Create a new one instead.")
    paid_at = datetime.now(timezone.utc).isoformat() if status == "paid" else None
    conn = get_connection()
    conn.execute("UPDATE invoices SET status = ?, paid_at = ? WHERE owner_user_id = ? AND invoice_id = ?", (status, paid_at, user_id, invoice_id))
    conn.commit()
    conn.close()
    return get_invoice(user_id, invoice_id)


def summary(user_id: str) -> Dict[str, Any]:
    invoices = [i for i in list_invoices(user_id) if i["status"] != "void"]
    return {
        "unbilled_total": round(sum(g["total"] for g in unbilled(user_id)), 2),
        "outstanding_total": round(sum(i["total_amount"] for i in invoices if i["status"] in ("draft", "sent")), 2),
        "paid_total": round(sum(i["total_amount"] for i in invoices if i["status"] == "paid"), 2),
    }
