""""Try it now" on the homepage: check one pasted client email against a pasted agreement, no account needed.

Nothing is stored. Each visitor (by IP) gets a few tries per hour so the AI keys can't be abused.
Falls back to the rule-based checker when the AI is unavailable.
"""
import json
import os
import random
import re
import time
from collections import defaultdict, deque
from typing import Any, Dict

from app import scope

TRIES_PER_HOUR = int(os.getenv("DEMO_TRIES_PER_HOUR", "8"))
_recent: Dict[str, deque] = defaultdict(deque)

PROMPT = """You are Skopli. A freelancer agreed the scope below with a client. Decide whether the client's email asks for
work that is covered by the agreement. Reply with ONLY a JSON object:
  "verdict":  "in_scope", "out_of_scope" or "unclear"
  "reason":   one plain sentence explaining why
  "clause":   the exact line of the agreement your decision rests on ("" if none)
  "hours":    realistic hours for any extra work (0 if in scope)
  "reply":    a short, warm reply to the client. If out of scope, offer it as a paid add-on and ask whether to send a
              change order. Sign off with "Best,". Don't invent facts that aren't in the email or agreement.

AGREEMENT (what's included, and what's not):
{agreement}

CLIENT EMAIL:
{email}
"""


class DemoError(Exception):
    pass


def allow(ip: str) -> bool:
    now = time.time()
    q = _recent[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= TRIES_PER_HOUR:
        return False
    q.append(now)
    return True


def _split_agreement(text: str):
    """Lines after a "not included" style heading are exclusions; the rest are deliverables."""
    included, excluded, target = [], [], None
    for line in (text or "").splitlines():
        clean = line.strip(" -•*\t")
        if not clean:
            continue
        lower = clean.lower()
        if re.match(r"^(not included|excluded|exclusions|out of scope)\b", lower):
            target = excluded
            rest = re.sub(r"^(not included|excluded|exclusions|out of scope)\s*[:\-]?\s*", "", clean, flags=re.I)
            if rest:
                excluded.append(rest)
            continue
        if re.match(r"^(included|deliverables|scope)\b\s*[:\-]?\s*$", lower):
            target = included
            continue
        (target if target is not None else included).append(clean)
    return "\n".join(included), "\n".join(excluded)


def _ask_ai(prompt: str) -> Dict[str, Any]:
    from app.contract_extract import _ask_gemini, _ask_groq
    attempts = []
    for env, ask in (("GROQ_API_KEYS", _ask_groq), ("GEMINI_API_KEYS", _ask_gemini)):
        keys = [k.strip() for k in os.environ.get(env, "").split(",") if k.strip() and "xxx" not in k]
        random.shuffle(keys)
        attempts += [(ask, k) for k in keys[:1]]
    for ask, key in attempts:
        try:
            return json.loads(re.search(r"\{.*\}", ask(key, prompt), re.S).group(0))
        except Exception as e:
            print(f"[Demo] {ask.__name__} failed: {str(e)[:80]}", flush=True)
    return {}


def check(email: str, agreement: str, rate: float = 0) -> Dict[str, Any]:
    email, agreement = (email or "").strip(), (agreement or "").strip()
    if len(email) < 15 or len(agreement) < 10:
        raise DemoError("Paste a client email and a few lines of what you agreed.")
    email, agreement = email[:4000], agreement[:4000]
    data = _ask_ai(PROMPT.format(agreement=agreement, email=email))
    if data.get("verdict") not in ("in_scope", "out_of_scope", "unclear"):
        deliverables, exclusions = _split_agreement(agreement)
        rule = scope.rule_check({"name": "the client", "deliverables": deliverables, "exclusions": exclusions,
                                 "revisions_included": 0, "revisions_used": 0}, email.split("\n")[0][:80], email)
        verdict = rule["verdict"] if rule["verdict"] != scope.NO_SCOPE else "unclear"
        data = {"verdict": verdict, "reason": rule["reason"], "clause": rule.get("contract_ref") or "", "hours": 0,
                "reply": scope.change_order_reply("", None, "your request", rule["reason"]) if verdict == "out_of_scope" else ""}
    hours = max(0.0, float(data.get("hours") or 0))
    return {
        "verdict": data["verdict"],
        "reason": str(data.get("reason") or "")[:400],
        "clause": str(data.get("clause") or "")[:300],
        "hours": round(hours, 1),
        "amount": round(hours * rate, 2) if rate and data["verdict"] == "out_of_scope" else None,
        "reply": str(data.get("reply") or "")[:2000],
    }
