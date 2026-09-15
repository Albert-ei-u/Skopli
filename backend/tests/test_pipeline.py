import os
import json
import pytest
from fastapi.testclient import TestClient

from app.main import app, generate_invoice, InvoiceRequest
from app.state import load_state, save_state, STATE_FILE
from app.agent.core import process_cycle

client = TestClient(app)

@pytest.fixture(autouse=True)
def reset_state():
    # Clear state before each test
    save_state({
        "requests": [],
        "deliverables": [],
        "escalations": [],
        "drafts": []
    })
    yield

def test_generate_invoice():
    # Setup some deliverables
    state = load_state()
    state["deliverables"] = [
        {"entry_id": "1", "client_name": "Wayne Enterprises", "description": "Review", "hours": 5.0, "date_logged": "2026-09-12"},
        {"entry_id": "2", "client_name": "Wayne Enterprises", "description": "Fixes", "hours": 2.5, "date_logged": "2026-09-13"},
        {"entry_id": "3", "client_name": "Acme Corp", "description": "Meeting", "hours": 1.0, "date_logged": "2026-09-13"}
    ]
    save_state(state)
    
    # Generate invoice for Wayne Enterprises
    req = InvoiceRequest(client_name="Wayne Enterprises")
    invoice = generate_invoice(req)
    
    assert invoice.client_name == "Wayne Enterprises"
    assert len(invoice.line_items) == 2
    # 7.5 hours * 150 = 1125.0
    assert invoice.total_amount == 1125.0

def test_full_cycle_mocked_llm():
    # This will run with the fallback mock LLM router since we don't have ANTHROPIC_API_KEY
    os.environ["ANTHROPIC_API_KEY"] = "dummy"
    
    # We need to ensure fixtures/mock_inbox.json is reset to un-processed before we can run it safely
    # However, for this test, we just check if it runs without errors
    actions = process_cycle()
    
    # At least check the actions returned a list
    assert isinstance(actions, list)
