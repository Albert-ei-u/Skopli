"""Scope checking: match an email to a client and judge it against the agreed scope.

The rule-based checker here is used when no LLM is available, and its result is
also passed to the LLM as a hint. It is deliberately conservative: when it cannot
point at a specific contract line it returns "unclear" so a human decides.
"""
import re
from email.utils import parseaddr
from typing import Any, Dict, List, Optional

IN_SCOPE, OUT_OF_SCOPE, UNCLEAR, NO_SCOPE = "in_scope", "out_of_scope", "unclear", "no_scope"

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "for", "in", "on", "at", "with", "we", "you", "i", "our", "your",
    "is", "are", "be", "it", "this", "that", "can", "could", "would", "please", "need", "want", "like", "some",
    "just", "also", "from", "as", "by", "do", "does", "if", "so", "up", "any", "all", "hi", "hey", "hello",
    "thanks", "thank", "there", "go", "ahead", "them", "they", "their", "us", "me", "my", "will", "have", "has",
    "not", "no", "yes", "part", "assume", "think", "thinking", "were", "was", "what", "which", "into", "under",
    "current", "contract", "quote", "possible", "team", "realized", "build", "make", "create", "add",
}
ADDITION_WORDS = {"extra", "additional", "more", "another"}
REVISION_WORDS = {"revise", "revision", "change", "tweak", "adjust", "update", "move", "redo", "rework", "edit", "swap", "fix"}


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def keywords(text: str) -> set:
    return {_stem(w) for w in re.findall(r"[a-z][a-z0-9\-]+", (text or "").lower()) if w not in STOPWORDS and len(w) > 2}


def scope_lines(text: str) -> List[str]:
    return [line.strip(" -•*\t") for line in (text or "").splitlines() if line.strip(" -•*\t")]


def sender_address(sender: str) -> str:
    return parseaddr(sender or "")[1].lower()


def match_client(clients: List[Dict[str, Any]], sender: str, fallback_name: str = "") -> Optional[Dict[str, Any]]:
    """Match by exact contact email, then email domain, then client name."""
    address = sender_address(sender)
    domain = address.split("@")[-1] if "@" in address else ""
    for c in clients:
        contacts = [e.strip().lower() for e in (c.get("contact_emails") or "").split(",") if e.strip()]
        if address and address in contacts:
            return c
    for c in clients:
        contacts = [e.strip().lower() for e in (c.get("contact_emails") or "").split(",") if e.strip()]
        if domain and any(e == domain or e.endswith("@" + domain) for e in contacts):
            return c
    name = (parseaddr(fallback_name or "")[0] or fallback_name or parseaddr(sender or "")[0] or "").strip().lower()
    for c in clients:
        if name and c["name"].strip().lower() == name:
            return c
    return None


def is_revision_request(text: str) -> bool:
    return bool(keywords(text) & {_stem(w) for w in REVISION_WORDS})


def _best_line(lines: List[str], words: set) -> (Optional[str], int):
    best, best_score = None, 0
    for line in lines:
        score = len(keywords(line) & words)
        if score > best_score:
            best, best_score = line, score
    return best, best_score


def rule_check(client: Optional[Dict[str, Any]], subject: str, body: str) -> Dict[str, Any]:
    """Return {verdict, reason, contract_ref, is_revision}."""
    text = f"{subject}\n{body}"
    revision = is_revision_request(text)
    if not client:
        return {"verdict": NO_SCOPE, "reason": "No client scope on file for this sender.", "contract_ref": None, "is_revision": revision}
    if not (client.get("deliverables") or "").strip():
        return {"verdict": NO_SCOPE, "reason": f"{client['name']} has no deliverables recorded yet.", "contract_ref": None, "is_revision": revision}

    words = keywords(text)
    raw_words = set(re.findall(r"[a-z]+", text.lower()))

    excl, excl_score = _best_line(scope_lines(client.get("exclusions")), words)
    deliv, deliv_score = _best_line(scope_lines(client.get("deliverables")), words)
    if excl and excl_score >= 1 and excl_score >= deliv_score:
        return {"verdict": OUT_OF_SCOPE, "reason": f"Matches an item listed as not included: “{excl}”.", "contract_ref": f"Not included: {excl}", "is_revision": revision}

    if deliv and deliv_score >= 1:
        if raw_words & ADDITION_WORDS and not revision:
            return {"verdict": OUT_OF_SCOPE, "reason": f"Asks for more than the agreed deliverable “{deliv}”.", "contract_ref": f"Deliverable: {deliv}", "is_revision": revision}
        if revision:
            included, used = int(client.get("revisions_included") or 0), int(client.get("revisions_used") or 0)
            if included and used >= included:
                return {"verdict": OUT_OF_SCOPE, "reason": f"All {included} included revision rounds are used ({used}/{included}).", "contract_ref": f"Revisions: {included} included", "is_revision": revision}
            left = f" Revision {used + 1} of {included}." if included else ""
            return {"verdict": IN_SCOPE, "reason": f"Covered by “{deliv}”.{left}", "contract_ref": f"Deliverable: {deliv}", "is_revision": revision}
        return {"verdict": IN_SCOPE, "reason": f"Covered by “{deliv}”.", "contract_ref": f"Deliverable: {deliv}", "is_revision": revision}

    return {"verdict": UNCLEAR, "reason": "Doesn't clearly match any agreed deliverable or exclusion.", "contract_ref": None, "is_revision": revision}


def estimate_amount(client: Optional[Dict[str, Any]], hours: Optional[float]) -> Optional[float]:
    rate = float((client or {}).get("hourly_rate") or 0)
    if hours and rate:
        return round(float(hours) * rate, 2)
    return None


def scope_context(client: Optional[Dict[str, Any]]) -> str:
    """Plain-text scope block for the LLM prompt."""
    if not client:
        return "CLIENT SCOPE: none on file for this sender."
    rate = client.get("hourly_rate") or 0
    return (
        f"CLIENT SCOPE for {client['name']}\n"
        f"Pricing: {client.get('pricing_model') or 'fixed'}"
        + (f", project fee ${client.get('project_fee')}" if client.get("project_fee") else "")
        + (f", extra work billed at ${rate}/hr" if rate else "")
        + f"\nRevision rounds: {client.get('revisions_used') or 0} used of {client.get('revisions_included') or 0} included\n"
        f"Deliverables (included):\n{client.get('deliverables') or '(none recorded)'}\n"
        f"Not included:\n{client.get('exclusions') or '(none recorded)'}\n"
        + (f"Notes: {client['notes']}\n" if client.get("notes") else "")
    )


def change_order_reply(first_name: str, client: Optional[Dict[str, Any]], subject: str, reason: str, hours: Optional[float] = None) -> str:
    amount = estimate_amount(client, hours)
    if amount:
        price = f"I estimate about {hours:g} hours, which comes to ${amount:,.0f}."
    else:
        price = "I'll put together a short quote for it."
    greeting = f"Hi {first_name}," if first_name else "Hi,"
    return (
        f"{greeting}\n\nThanks for sending this over. Happy to help with “{subject}”. "
        f"It falls outside what we agreed in the current scope ({reason.rstrip('.')}), so I'd handle it as an add-on. "
        f"{price}\n\nShall I send over a quick change order so we can get started?\n\nBest,"
    )
