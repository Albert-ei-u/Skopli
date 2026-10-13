import os
import re
import json
import uuid
import random
import time
import threading
import contextvars
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime
from typing import Dict, Any, Optional
from dotenv import load_dotenv

try:
    from groq import Groq
except ImportError:
    Groq = None

from app.agent.system_prompt import SYSTEM_PROMPT
from app.agent import tools
from app import scope
from app.db import list_clients, increment_revisions_used, get_seen_keys, mark_seen, get_mailbox_memory, save_mailbox_memory, get_mailbox
from app.schemas import RequestItem, RequestType
from app.state import load_state, save_state, current_user_id
from app.mock_data.inbox_client import fetch_unprocessed_emails, mark_as_processed

load_dotenv()

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
LLM_TIMEOUT_SECONDS = float(os.environ.get("LLM_TIMEOUT_SECONDS", "45"))
MAX_KEYS_PER_PROVIDER = 3
QUOTA_ERRORS = ("exceeded your current quota", "resource_exhausted")
NETWORK_ERRORS = ("503 unavailable", "overloaded", "high demand", "exceeded your current quota", "resource_exhausted", "getaddrinfo", "connection error", "connection attempts failed", "connecterror", "timed out", "timeout")

# One definition of every tool, shared by the Groq and Gemini paths.
TOOL_SPECS = {
    "draft_reply": {
        "description": "Draft a reply for work that is in scope, or an answer to a question. Never for payment emails.",
        "properties": {
            "reply_body": {"type": "string"},
            "scope_verdict": {"type": "string", "enum": ["in_scope", "not_applicable"], "description": "in_scope if the request is covered by the client scope; not_applicable for questions or non-work emails."},
            "contract_reference": {"type": "string", "description": "The scope line that covers the request, if any."},
        },
        "required": ["reply_body", "scope_verdict"],
    },
    "flag_out_of_scope": {
        "description": "The request is NOT covered by the client scope (excluded, beyond agreed quantity, or revisions used up). Records it as billable extra work and drafts a friendly change-order reply.",
        "properties": {
            "reason": {"type": "string", "description": "One sentence: why this is out of scope."},
            "contract_reference": {"type": "string", "description": "The exact scope line this conflicts with."},
            "estimated_hours": {"type": "number", "description": "Realistic hour estimate for the extra work."},
            "reply_body": {"type": "string", "description": "Polite reply offering to do it as a paid add-on and quoting the estimate."},
        },
        "required": ["reason", "contract_reference", "estimated_hours", "reply_body"],
    },
    "escalate_to_human": {
        "description": "Ask the freelancer to decide. Use for payments, and for scope you cannot judge from the client scope.",
        "properties": {
            "reason": {"type": "string"},
            "human_prompt": {"type": "string", "description": "A specific yes/no or either/or question quoting the request and the relevant scope line."},
            "urgency": {"type": "string", "enum": ["normal", "high", "urgent"]},
        },
        "required": ["reason", "human_prompt"],
    },
    "check_calendar_and_propose": {
        "description": "Check the calendar for a requested meeting slot and draft a reply.",
        "properties": {
            "requested_date": {"type": "string", "description": "YYYY-MM-DD"},
            "requested_time": {"type": "string", "description": "HH:MM (24h)"},
            "alternative_time": {"type": "string", "description": "HH:MM (24h)"},
        },
        "required": ["requested_date", "requested_time", "alternative_time"],
    },
    "log_billable_work": {
        "description": "Log hours for work the client confirms was completed.",
        "properties": {"description": {"type": "string"}, "hours": {"type": "number"}},
        "required": ["description", "hours"],
    },
}


class EmailContext:
    def __init__(self, email: Dict, request_id: str, client_name: str, client: Optional[Dict], check: Dict):
        self.email, self.request_id, self.client_name, self.client, self.check = email, request_id, client_name, client, check

    @property
    def first_name(self) -> str:
        display = parseaddr(self.email.get("client", ""))[0]
        return display.split()[0] if display and "@" not in display else ""


# Mark client emails as read in the mailbox once Skopli has checked them (newsletters/non-clients stay unread).
MARK_CHECKED_AS_READ = os.environ.get("MARK_CHECKED_AS_READ", "true").lower() == "true"
MAX_PARALLEL_EMAILS = int(os.environ.get("MAX_PARALLEL_EMAILS", "4"))
QUOTA_COOLDOWN_SECONDS = 60 * 60
NETWORK_COOLDOWN_SECONDS = 5 * 60

# Providers that recently failed for quota/network reasons, with the time they may be tried again.
# Shared across checks so a provider that is out of quota isn't retried on every email.
_provider_cooldown: Dict[str, float] = {}

# The agent's tools read and rewrite the user's whole state, so writes from parallel emails must not overlap.
_state_write_lock = threading.Lock()


class MultiProviderAgent:
    def __init__(self):
        self.groq_keys = [k.strip() for k in os.environ.get("GROQ_API_KEYS", "").split(",") if k.strip() and "xxx" not in k]
        self.gemini_keys = [k.strip() for k in os.environ.get("GEMINI_API_KEYS", "").split(",") if k.strip() and "xxx" not in k]
        self.unreachable = set()

    def process_email(self, ctx: EmailContext, req_type: RequestType) -> str:
        # Payments always go to the human; no model gets to decide on money.
        if req_type == RequestType.payment:
            ctx.check = {**ctx.check, "verdict": None}  # money questions aren't about scope; no scope label
            return self._execute_tool("escalate_to_human", {
                "reason": "Payment", "urgency": "urgent",
                "human_prompt": f"{ctx.client_name} wrote about payment: “{ctx.email['subject']}”. How do you want to respond?",
            }, ctx)

        prompt = (
            f"{scope.scope_context(ctx.client)}\n"
            f"RULE PRE-CHECK: {ctx.check['verdict']} — {ctx.check['reason']}\n\n"
            f"EMAIL\nFrom: {ctx.email.get('client')}\nClient: {ctx.client_name}\nSubject: {ctx.email['subject']}\n"
            f"Date: {ctx.email.get('date')}\nBody:\n{ctx.email.get('body', '')}"
        )
        for provider, keys, call in (("Gemini", self.gemini_keys, self._call_gemini), ("Groq", self.groq_keys if Groq else [], self._call_groq)):
            if provider in self.unreachable or _provider_cooldown.get(provider, 0) > time.time():
                continue
            random.shuffle(keys)
            for key in keys[:MAX_KEYS_PER_PROVIDER]:
                try:
                    result = call(key, prompt, ctx)
                    if result:
                        return result
                except Exception as e:
                    message = str(e)
                    print(f"[Fallback Log] {provider} key {key[:5]}... failed: {message[:80]}")
                    if any(m in message.lower() for m in NETWORK_ERRORS):
                        # Network or quota failures won't be fixed by another key; rest this provider for a while.
                        quota = any(m in message.lower() for m in QUOTA_ERRORS)
                        _provider_cooldown[provider] = time.time() + (QUOTA_COOLDOWN_SECONDS if quota else NETWORK_COOLDOWN_SECONDS)
                        self.unreachable.add(provider)
                        break
        print("[Fallback Log] No LLM available. Using rule-based scope routing.")
        return self._rule_routing(ctx, req_type)

    def _call_groq(self, key: str, prompt: str, ctx: EmailContext) -> Optional[str]:
        client = Groq(api_key=key, timeout=LLM_TIMEOUT_SECONDS, max_retries=1)
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
            tools=[{"type": "function", "function": {"name": n, "description": s["description"], "parameters": {"type": "object", "properties": s["properties"], "required": s["required"]}}} for n, s in TOOL_SPECS.items()],
            tool_choice="required",
            max_tokens=1200,
        )
        calls = response.choices[0].message.tool_calls
        if not calls:
            return None
        return self._execute_tool(calls[0].function.name, json.loads(calls[0].function.arguments), ctx)

    def _call_gemini(self, key: str, prompt: str, ctx: EmailContext) -> Optional[str]:
        from strands import Agent, tool
        from strands.models.gemini import GeminiModel

        results = []

        @tool(name="draft_reply", description=TOOL_SPECS["draft_reply"]["description"])
        def t_draft(reply_body: str, scope_verdict: str = "not_applicable", contract_reference: str = "") -> str:
            results.append(self._execute_tool("draft_reply", {"reply_body": reply_body, "scope_verdict": scope_verdict, "contract_reference": contract_reference}, ctx))
            return results[-1]

        @tool(name="flag_out_of_scope", description=TOOL_SPECS["flag_out_of_scope"]["description"])
        def t_flag(reason: str, contract_reference: str, estimated_hours: float, reply_body: str) -> str:
            results.append(self._execute_tool("flag_out_of_scope", {"reason": reason, "contract_reference": contract_reference, "estimated_hours": estimated_hours, "reply_body": reply_body}, ctx))
            return results[-1]

        @tool(name="escalate_to_human", description=TOOL_SPECS["escalate_to_human"]["description"])
        def t_escalate(reason: str, human_prompt: str, urgency: str = "normal") -> str:
            results.append(self._execute_tool("escalate_to_human", {"reason": reason, "human_prompt": human_prompt, "urgency": urgency}, ctx))
            return results[-1]

        @tool(name="check_calendar_and_propose", description=TOOL_SPECS["check_calendar_and_propose"]["description"])
        def t_calendar(requested_date: str, requested_time: str, alternative_time: str) -> str:
            results.append(self._execute_tool("check_calendar_and_propose", {"requested_date": requested_date, "requested_time": requested_time, "alternative_time": alternative_time}, ctx))
            return results[-1]

        @tool(name="log_billable_work", description=TOOL_SPECS["log_billable_work"]["description"])
        def t_log(description: str, hours: float) -> str:
            results.append(self._execute_tool("log_billable_work", {"description": description, "hours": hours}, ctx))
            return results[-1]

        agent = Agent(
            model=GeminiModel(model_id=GEMINI_MODEL, client_args={"api_key": key, "http_options": {"timeout": int(LLM_TIMEOUT_SECONDS * 1000)}}),
            system_prompt=SYSTEM_PROMPT,
            tools=[t_draft, t_flag, t_escalate, t_calendar, t_log],
            callback_handler=None,
            retry_strategy=None,  # one attempt; we rotate keys/providers ourselves instead of sleeping
        )
        agent(prompt)
        return results[0] if results else None

    def _execute_tool(self, name: str, kwargs: Dict, ctx: EmailContext) -> str:
        with _state_write_lock:
            return self._run_tool(name, kwargs, ctx)

    def _run_tool(self, name: str, kwargs: Dict, ctx: EmailContext) -> str:
        rid, cname = ctx.request_id, ctx.client_name
        if name == "draft_reply":
            verdict = kwargs.get("scope_verdict")
            if verdict == "in_scope":
                tools.set_scope(rid, scope.IN_SCOPE, ctx.check["reason"] if ctx.check["verdict"] == scope.IN_SCOPE else "Covered by the agreed scope.", kwargs.get("contract_reference") or ctx.check.get("contract_ref"))
            return tools.draft_reply(rid, cname, kwargs.get("reply_body", ""))
        if name == "flag_out_of_scope":
            return tools.flag_out_of_scope(rid, cname, kwargs.get("reason", ""), kwargs.get("contract_reference", ""), kwargs.get("reply_body", ""),
                                           kwargs.get("estimated_hours"), float((ctx.client or {}).get("hourly_rate") or 0) or None)
        if name == "escalate_to_human":
            if ctx.check["verdict"] in (scope.UNCLEAR, scope.NO_SCOPE):
                tools.set_scope(rid, ctx.check["verdict"], ctx.check["reason"])
            return tools.escalate_to_human(rid, kwargs.get("reason", "Needs review"), kwargs.get("human_prompt", ""),
                                           urgency=kwargs.get("urgency", "normal"), email_summary=ctx.email.get("body", "")[:280])
        if name == "check_calendar_and_propose":
            return tools.check_calendar_and_propose(rid, kwargs.get("requested_date", ""), kwargs.get("requested_time", ""), kwargs.get("alternative_time", ""), client_name=cname)
        if name == "log_billable_work":
            return tools.log_billable_work(rid, cname, kwargs.get("description", ""), float(kwargs.get("hours") or 0))
        return f"Unknown tool: {name}"

    def _rule_routing(self, ctx: EmailContext, req_type: RequestType) -> str:
        email, check = ctx.email, ctx.check
        subject, body = email["subject"], email.get("body", "")
        text = f"{subject} {body}".lower()

        hours = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\b", text)
        if hours and re.search(r"\b(completed|finished|done|delivered)\b", text):
            return self._execute_tool("log_billable_work", {"description": subject, "hours": float(hours.group(1))}, ctx)

        if req_type == RequestType.scheduling:
            slot = parse_meeting_slot(body, email.get("date"))
            if slot:
                date, time = slot
                alt = (datetime.strptime(time, "%H:%M") + timedelta(hours=1)).strftime("%H:%M")
                return self._execute_tool("check_calendar_and_propose", {"requested_date": date, "requested_time": time, "alternative_time": alt}, ctx)
            return self._execute_tool("escalate_to_human", {"reason": "Scheduling", "human_prompt": f"{ctx.client_name} wants to meet but no clear time was given. When are you free?"}, ctx)

        if check["verdict"] == scope.OUT_OF_SCOPE:
            reply = scope.change_order_reply(ctx.first_name, ctx.client, subject, check["reason"])
            return self._execute_tool("flag_out_of_scope", {"reason": check["reason"], "contract_reference": check["contract_ref"], "reply_body": reply}, ctx)

        if check["verdict"] == scope.IN_SCOPE and req_type != RequestType.question:
            greeting = f"Hi {ctx.first_name}," if ctx.first_name else "Hi,"
            reply = f"{greeting}\n\nThanks for this. It's covered by our current agreement, so I'll take care of it and follow up once it's done.\n\nBest,"
            return self._execute_tool("draft_reply", {"reply_body": reply, "scope_verdict": "in_scope", "contract_reference": check["contract_ref"]}, ctx)

        if req_type == RequestType.question:
            return self._execute_tool("escalate_to_human", {"reason": "Question", "human_prompt": f"{ctx.client_name} asked: “{subject}”. What's the answer?"}, ctx)

        if check["verdict"] == scope.NO_SCOPE:
            prompt = f"{ctx.client_name} asked: “{subject}”. There's no scope on file for them. Is this in scope or a billable extra? (Add their agreement under Clients so Skopli can decide next time.)"
        else:
            prompt = f"{ctx.client_name} asked: “{subject}”. It doesn't clearly match an agreed deliverable. In scope or billable extra?"
        return self._execute_tool("escalate_to_human", {"reason": "Scope check", "human_prompt": prompt, "urgency": "high"}, ctx)


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_meeting_slot(body: str, sent: Optional[str]) -> Optional[tuple]:
    """Find a requested date and time like 'Thursday at 2 PM' or '2026-09-17 14:00'."""
    text = body.lower()
    time_match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text) or re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if not time_match:
        return None
    hour, minute = int(time_match.group(1)), int(time_match.group(2) or 0)
    meridiem = time_match.group(3) if time_match.re.groups >= 3 else None
    if meridiem == "pm" and hour < 12:
        hour += 12
    if meridiem == "am" and hour == 12:
        hour = 0

    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso:
        return iso.group(1), f"{hour:02d}:{minute:02d}"
    day = next((d for d in WEEKDAYS if d in text), None)
    if not day:
        return None
    try:
        base = parsedate_to_datetime(sent) if sent and not sent[:4].isdigit() else datetime.fromisoformat((sent or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        base = datetime.utcnow()
    ahead = (WEEKDAYS.index(day) - base.weekday()) % 7 or 7
    if "next week" in text and base.weekday() + ahead <= 6:
        ahead += 7  # the named day is still in the current week
    return (base + timedelta(days=ahead)).strftime("%Y-%m-%d"), f"{hour:02d}:{minute:02d}"


# About money owed between client and freelancer, not features like "online payments".
PAYMENT_PATTERN = (
    r"\b(invoices?|overdue|refunds?|billing|late payment|payment (is |was |will be )?(due|late|delayed|reminder)"
    r"|(delay|postpone|hold|withhold)\w* (the |our |your )?payments?|pay (you|the invoice|later|in \d+)|paid (you|the invoice))\b"
)

def categorize_request_type(email: Dict) -> RequestType:
    subject = email["subject"].lower()
    text = f"{subject} {email.get('body', '')}".lower()
    if re.search(PAYMENT_PATTERN, text):
        return RequestType.payment
    if re.search(r"\b(meet|meeting|call|chat|schedule|calendar|zoom|available|free on)\b", subject) or re.search(r"\bare you (free|available)\b", text):
        return RequestType.scheduling
    words = set(re.findall(r"[a-z]+", text))
    if scope.is_revision_request(text) or words & scope.ADDITION_WORDS:
        return RequestType.scope_change
    if "?" in text:
        return RequestType.question
    return RequestType.new_task


def process_cycle(email_address: str = None, app_password: str = None, user_id: str = None, stats: Optional[Dict] = None, progress=None,
                  scan_days: Optional[int] = None):
    """Check new client email. `progress(**fields)` is called as the check moves along, for live status in the app."""
    report = progress or (lambda **_: None)
    user_id = user_id or current_user_id()
    agent = MultiProviderAgent()
    clients = list_clients(user_id)

    # Each user's own connected mailbox. There is no shared fallback: without a mailbox, nothing is read
    # (except the bundled demo inbox when DEMO_INBOX=true, for local demos and tests).
    mailbox = get_mailbox(user_id, with_password=True)
    if email_address and app_password:
        mailbox = {"address": email_address, "password": app_password, "server": os.environ.get("IMAP_SERVER", "imap.gmail.com")}
    live_mode = bool(mailbox)
    demo_inbox = not live_mode and os.environ.get("DEMO_INBOX", "false").lower() == "true"

    skipped = {"newsletters": 0, "not_clients": 0}
    from app import entitlements
    ent = entitlements.for_user(user_id)
    blocked = entitlements.check_blocked_reason(ent)
    if blocked:
        report(stage="reading", message=blocked)
        if stats is not None:
            stats.update(skipped, needs_plan=True, reason=blocked)
        return []
    email_budget = ent["emails_left_this_month"]
    if not live_mode and not demo_inbox:
        report(stage="reading", message="No inbox connected")
        if stats is not None:
            stats.update(skipped, needs_mailbox=True)
        return []
    report(stage="reading", message="Reading your inbox")
    if live_mode:
        print(f"[Live Mode] Fetching unread emails for {mailbox['address']}...")
        from app.live_clients.email_client import fetch_live_unread_emails
        memory = get_mailbox_memory(user_id)
        if scan_days:
            from app.live_clients.email_client import fetch_client_history
            emails = fetch_client_history(mailbox["address"], mailbox["password"], mailbox["server"], days=scan_days,
                                          is_wanted=lambda sender: scope.match_client(clients, sender, sender) is not None,
                                          already_seen=get_seen_keys(user_id), limit=min(40, email_budget), stats=skipped, progress=report)
        else:
            emails = fetch_live_unread_emails(
              user=mailbox["address"], pwd=mailbox["password"], imap_url=mailbox["server"],
              already_seen=get_seen_keys(user_id),
              is_wanted=lambda sender: scope.match_client(clients, sender, sender) is not None,
              stats=skipped, memory=memory, progress=report,
              limit=min(10, email_budget),
            )
            save_mailbox_memory(user_id, memory)
    else:
        emails = fetch_unprocessed_emails()[:email_budget]

    actions_taken = []
    jobs = []  # (email, client, client_name, req_type, check, request_id)
    for email in emails:
        sender = email.get("client", "Unknown")
        client = scope.match_client(clients, sender, sender)
        if not client:
            # Only client email is Skopli's business. Newsletters, notifications and mail from
            # anyone who isn't a client are left untouched (and stay unread in the mailbox).
            # (Live mail from non-clients is already filtered out while fetching.)
            skipped["newsletters" if email.get("bulk") else "not_clients"] += 1
            if not live_mode:
                mark_as_processed(email["id"])
            continue
        client_name = client["name"] if client else (parseaddr(sender)[0] or parseaddr(sender)[1] or sender)
        req_type = categorize_request_type(email)

        req = RequestItem(request_id=str(uuid.uuid4()), client_name=client_name, source_email_id=email["id"], summary=email["subject"], type=req_type).model_dump()
        req.update({"sender": sender, "body": email.get("body", ""), "client_id": client["client_id"] if client else None, "created_at": datetime.utcnow().isoformat()})
        jobs.append((email, client, client_name, req_type, req))

    report(stage="checking", message=f"Found {len(jobs)} new client email{'s' if len(jobs) != 1 else ''}" if jobs else "No new client email",
           total=len(jobs), done=0, skipped=dict(skipped))
    progress_lock = threading.Lock()
    finished = {"n": 0}
    if jobs:
        state = load_state()
        state["requests"].extend(job[4] for job in jobs)
        save_state(state)

    def handle(email, client, client_name, req_type, req):
        report(current=client_name, message=f"Checking {client_name}: {email['subject'][:60]}")
        # Re-check against the latest client record: an earlier email in this check may have used a revision.
        check = scope.rule_check(client, email["subject"], email.get("body", ""))
        action = agent.process_email(EmailContext(email, req["request_id"], client_name, client, check), req_type)
        with _state_write_lock:
            final = next((r for r in load_state()["requests"] if r["request_id"] == req["request_id"]), {})
            if client and check["is_revision"] and final.get("scope_verdict") == scope.IN_SCOPE:
                increment_revisions_used(user_id, client["client_id"])
                client["revisions_used"] = int(client.get("revisions_used") or 0) + 1
            if live_mode:
                mark_seen(user_id, email["id"], "processed")
                checked_uids.append(email.get("uid"))
            else:
                mark_as_processed(email["id"])
        with progress_lock:
            finished["n"] += 1
            report(done=finished["n"], current=client_name, message=f"Checked {email['subject'][:60]}")
        return {"email_id": email["id"], "subject": email["subject"], "client": client_name, "scope_verdict": final.get("scope_verdict"), "action": action}

    # One worker per client (a client's emails stay in order, so revision counts are right); clients run in parallel.
    by_client: Dict[str, list] = {}
    for job in jobs:
        by_client.setdefault(job[1]["client_id"], []).append(job)

    def handle_client(client_jobs):
        return [handle(*job) for job in client_jobs]

    pending_drafts = []
    checked_uids = []  # live emails fully checked; marked as read in the mailbox at the end
    drafts_token = tools.pending_drafts.set(pending_drafts)
    try:
        with ThreadPoolExecutor(max_workers=max(1, min(MAX_PARALLEL_EMAILS, len(by_client) or 1))) as pool:
            # Threads don't inherit context variables (the current user), so each task runs in a copy of ours.
            futures = [pool.submit(contextvars.copy_context().run, handle_client, client_jobs) for client_jobs in by_client.values()]
            for future in futures:
                actions_taken.extend(future.result())
    finally:
        tools.pending_drafts.reset(drafts_token)

    if pending_drafts and live_mode:
        from app.live_clients.email_client import save_draft_replies
        report(stage="saving", message=f"Saving {len(pending_drafts)} draft repl{'ies' if len(pending_drafts) != 1 else 'y'} to Gmail")
        save_draft_replies(pending_drafts, mailbox)

    if checked_uids and live_mode and MARK_CHECKED_AS_READ and not scan_days:  # a scan of the past never changes read status
        from app.live_clients.email_client import mark_emails_read
        report(stage="saving", message=f"Marking {len(checked_uids)} checked email{'s' if len(checked_uids) != 1 else ''} as read")
        mark_emails_read(checked_uids, mailbox)

    if stats is not None:
        stats.update(skipped)
    return actions_taken
