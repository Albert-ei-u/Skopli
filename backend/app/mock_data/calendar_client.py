import json
from pathlib import Path
from typing import List, Dict

FIXTURE_FILE = Path(__file__).parent.parent.parent / "fixtures" / "mock_calendar.json"

def check_conflict(date: str, time: str) -> bool:
    if not FIXTURE_FILE.exists():
        return False
    with open(FIXTURE_FILE, "r") as f:
        events = json.load(f)
    
    for evt in events:
        if evt["date"] == date and evt["time"] == time:
            return True
    return False
