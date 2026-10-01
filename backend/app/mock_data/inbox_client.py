import json
from pathlib import Path
from typing import List, Dict

FIXTURE_FILE = Path(__file__).parent.parent.parent / "fixtures" / "mock_inbox.json"

def fetch_unprocessed_emails() -> List[Dict]:
    if not FIXTURE_FILE.exists():
        return []
    with open(FIXTURE_FILE, "r") as f:
        emails = json.load(f)
    return [e for e in emails if not e.get("processed", False)]

def mark_as_processed(email_id: str):
    if not FIXTURE_FILE.exists():
        return
    with open(FIXTURE_FILE, "r") as f:
        emails = json.load(f)
    for e in emails:
        if e["id"] == email_id:
            e["processed"] = True
    with open(FIXTURE_FILE, "w") as f:
        json.dump(emails, f, indent=2)

def reset_mock_inbox():
    """Marks every demo email unprocessed again so the demo can be re-run."""
    if not FIXTURE_FILE.exists():
        return
    with open(FIXTURE_FILE, "r") as f:
        emails = json.load(f)
    for e in emails:
        e["processed"] = False
    with open(FIXTURE_FILE, "w") as f:
        json.dump(emails, f, indent=2)
