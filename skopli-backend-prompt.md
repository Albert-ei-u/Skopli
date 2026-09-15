# Antigravity Build Prompt — Skopli (Backend, Time-Boxed)

## Context & Constraint (read first)
This is for the AWS "Agents for Humans" hackathon, **Professional Agents** track. **Submission deadline is in ~2 days.** This prompt is deliberately scoped down to what can be built, tested, and demoed in that window. Do NOT add real OAuth integrations, DynamoDB, or AgentCore deployment — those are explicitly out of scope for this pass. Prioritize a small number of things working completely over many things half-working. Backend only — no frontend/UI in this task.

## Problem Statement
Freelancers/consultants lose hours to email admin: reading client requests, drafting replies, checking calendar conflicts, tracking billable work, and eventually invoicing. Skopli processes an inbox automatically and only surfaces to the human for a real decision (ambiguous scope, payment disputes, scheduling conflicts).

## Tech Stack (fixed)
- Python 3.11+
- **Strands Agents SDK** for the agent/tool-calling logic — this must be used genuinely and non-trivially, since it's directly judged (Technical Implementation criterion)
- Amazon Bedrock as the model provider, called through the Strands SDK's model interface (not raw boto3) — if Bedrock credentials/access aren't set up yet and there's no time to fix that, fall back to Anthropic's API directly through Strands' model provider abstraction, and note this substitution clearly in the README
- FastAPI for the REST layer
- **Local JSON file** for state (`./data/state.json`) — no DynamoDB
- **Mock-only integrations** for "email" and "calendar" — no real Gmail/Calendar OAuth at all in this pass. Fixture-driven, fully self-contained.

## Project Structure
```
skopli/
├── app/
│   ├── main.py                 # FastAPI entrypoint
│   ├── agent/
│   │   ├── core.py             # Strands agent + tool registration + process_cycle()
│   │   ├── tools.py            # all tool functions in one file (keep it simple)
│   │   └── system_prompt.py
│   ├── mock_data/
│   │   ├── inbox_client.py     # MockInboxClient — reads fixtures/mock_inbox.json
│   │   └── calendar_client.py  # MockCalendarClient — reads fixtures/mock_calendar.json
│   ├── state.py                # simple JSON read/write helpers, no abstraction layers
│   └── schemas.py              # Pydantic models
├── fixtures/
│   ├── mock_inbox.json         # 6-8 realistic sample emails covering all branches (see below)
│   └── mock_calendar.json      # a few existing events for conflict-checking
├── tests/
│   └── test_pipeline.py        # a handful of focused tests, not exhaustive coverage
├── cli_harness.py              # run one full cycle end-to-end, print a clear trace
├── requirements.txt
├── .env.example
└── README.md                   # must explain what's mocked vs real, and why (for judges)
```

## Data Model (schemas.py — keep minimal)
- `RequestItem`: `request_id`, `client_name`, `source_email_id`, `summary`, `type` (`scope_change` | `new_task` | `question` | `scheduling` | `payment`), `status` (`open` | `drafted` | `needs_human` | `resolved`)
- `DeliverableLogEntry`: `entry_id`, `client_name`, `description`, `hours`, `date_logged`
- `DraftInvoice`: `invoice_id`, `client_name`, `line_items`, `total_amount`, `status`
- `EscalationFlag`: `flag_id`, `related_request_id`, `reason`, `human_prompt`, `resolved`

## Agent Behavior
`process_cycle()`:
1. Fetch all unprocessed emails from `MockInboxClient`
2. For each, use a Strands tool to classify into a `RequestItem` (type + summary)
3. Route by type:
   - `scope_change` / `question` → draft a reply (stored, never auto-sent)
   - `scheduling` → check `MockCalendarClient` for conflicts, propose a slot
   - `payment` → always escalate, never resolve automatically
   - low-confidence/ambiguous → escalate with a **specific, answerable** `human_prompt` (e.g., "Client asked to add a 3rd page to a fixed-price contract — in scope or billable extra?"), not a vague "check this email"
4. Log billable work mentioned in resolved threads
5. Persist everything to `data/state.json`

`generate_invoice(client_name)`: aggregates that client's `DeliverableLogEntry` items into a `DraftInvoice`.

## Fixture Requirements (important for the demo)
`fixtures/mock_inbox.json` must contain emails that exercise **every branch**: at least one that triggers an auto-draft reply, one scheduling request that hits a real conflict in `mock_calendar.json`, one payment-related email (always escalates), and one genuinely ambiguous scope question (escalates with a specific human_prompt). This is what the demo video will show, so make these fixtures realistic and clearly narratable.

## REST API (minimal, for future frontend)
- `POST /cycles/run` — run one cycle, return a summary of actions taken
- `GET /requests` — list all RequestItems
- `GET /escalations` — list open EscalationFlags
- `POST /escalations/{id}/resolve` — resolve with a decision
- `POST /invoices/generate` — body: `client_name`
- `GET /health`

## Acceptance Criteria (what "done" means — keep this achievable)
1. `python cli_harness.py` runs one full cycle against the fixtures with zero external credentials and prints a clear, readable trace: emails in → classification → action taken (draft / hold / escalation / logged) → final state summary.
2. Every branch (auto-draft, scheduling conflict, payment escalation, ambiguous escalation) is demonstrably exercised by the fixture data — confirm this in the CLI output.
3. `generate_invoice` produces a correct total from logged entries, verified by one test in `tests/test_pipeline.py`.
4. FastAPI app runs locally (`uvicorn app.main:app --reload`) and all endpoints above return correct responses when called in sequence (run cycle → check requests/escalations → resolve one → generate an invoice).
5. README clearly states: what's mocked (email, calendar), what's real (the agent logic and LLM calls via Strands + Bedrock/Claude), and how to run both the CLI and the API locally. This README doubles as your architecture explanation for the submission, so make it good.
6. `pytest` passes.

## Explicitly Out of Scope for This Pass
Do not implement: real Gmail/Calendar OAuth, DynamoDB, AgentCore deployment config, auto-sending of any email/invoice. If there's spare time after acceptance criteria are met, real OAuth for Gmail read-only could be a stretch goal — but only after everything above works and is tested.

## Deliverable
Generate the full project per the structure above. Prioritize getting the CLI harness fully working first (it's the fastest way to verify the agent logic end-to-end), then wrap the FastAPI layer around the same working logic.
