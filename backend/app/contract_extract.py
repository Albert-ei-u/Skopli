"""Read a contract or proposal (PDF, DOCX-as-text or plain text) and draft the client's agreement from it.

The result only pre-fills the "New client" form; the freelancer reviews it before saving.
Uses the same AI providers as the inbox check (Gemini first, then Groq), asking for strict JSON.
"""
import io
import json
import os
import random
import re
from typing import Any, Dict

MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 30_000

PROMPT = """You read freelance contracts, proposals and statements of work. From the document below, extract the agreement
between the freelancer and their client. Reply with ONLY a JSON object with these keys:

  "client_name":         the client's company or person name ("" if unknown)
  "contact_emails":      client email addresses or domain found in the document, comma separated ("" if none)
  "pricing_model":       "fixed", "retainer" or "hourly"
  "project_fee":         total fixed fee or monthly retainer as a number (0 if none)
  "hourly_rate":         hourly rate for extra work as a number (0 if none)
  "revisions_included":  number of revision rounds included (0 if not stated)
  "deliverables":        list of short strings, one per deliverable that IS included
  "exclusions":          list of short strings, one per item explicitly NOT included / out of scope
  "notes":               one or two short sentences: deadlines, payment terms, rush fees, anything else that matters

Use the document's own wording for deliverables and exclusions, keep each under 15 words, and do not invent anything
that isn't in the document. Amounts are plain numbers without currency symbols.

DOCUMENT:
"""


class ExtractError(Exception):
    """A problem to show the user."""


def document_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ExtractError("That file is larger than 5 MB. Upload just the contract or statement of work.")
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:40])
        except Exception:
            raise ExtractError("That PDF couldn't be read. Try exporting it again, or paste the text instead.")
        if len(text.strip()) < 40:
            raise ExtractError("That PDF has no readable text (it may be a scan). Paste the key parts into the form instead.")
        return text[:MAX_CHARS]
    if name.endswith((".txt", ".md")):
        return data.decode("utf-8", errors="replace")[:MAX_CHARS]
    raise ExtractError("Upload a PDF or a .txt file.")


def _ask_gemini(key: str, prompt: str) -> str:
    from google import genai
    from app.agent.core import GEMINI_MODEL, LLM_TIMEOUT_SECONDS
    client = genai.Client(api_key=key, http_options={"timeout": int(LLM_TIMEOUT_SECONDS * 1000)})
    response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt,
                                              config={"response_mime_type": "application/json", "temperature": 0.1})
    return response.text or ""


def _ask_groq(key: str, prompt: str) -> str:
    from groq import Groq
    from app.agent.core import GROQ_MODEL, LLM_TIMEOUT_SECONDS
    response = Groq(api_key=key, timeout=LLM_TIMEOUT_SECONDS, max_retries=1).chat.completions.create(
        model=GROQ_MODEL, messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"}, temperature=0.1, max_tokens=1500)
    return response.choices[0].message.content or ""


def _number(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"\d[\d,]*\.?\d*", str(value or ""))
    return float(match.group(0).replace(",", "")) if match else 0.0


def _lines(value) -> str:
    items = value if isinstance(value, list) else str(value or "").splitlines()
    return "\n".join(str(i).strip(" -•*\t") for i in items if str(i).strip(" -•*\t"))[:5000]


def extract_agreement(text: str) -> Dict[str, Any]:
    prompt = PROMPT + text
    providers = []
    for env, ask in (("GEMINI_API_KEYS", _ask_gemini), ("GROQ_API_KEYS", _ask_groq)):
        keys = [k.strip() for k in os.environ.get(env, "").split(",") if k.strip() and "xxx" not in k]
        random.shuffle(keys)
        providers += [(ask, k) for k in keys[:2]]
    if not providers:
        raise ExtractError("Reading contracts needs the AI service, which isn't configured. Fill in the form by hand for now.")

    raw = ""
    for ask, key in providers:
        try:
            raw = ask(key, prompt)
            data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            break
        except Exception as e:
            print(f"[Contract] {ask.__name__} failed: {str(e)[:100]}", flush=True)
    else:
        raise ExtractError("Couldn't read the agreement right now. Try again in a minute, or fill in the form by hand.")

    model = str(data.get("pricing_model", "fixed")).lower()
    return {
        "name": str(data.get("client_name") or "").strip()[:120],
        "contact_emails": str(data.get("contact_emails") or "").strip()[:1000],
        "pricing_model": model if model in ("fixed", "retainer", "hourly") else "fixed",
        "project_fee": _number(data.get("project_fee")),
        "hourly_rate": _number(data.get("hourly_rate")),
        "revisions_included": int(_number(data.get("revisions_included"))),
        "revisions_used": 0,
        "deliverables": _lines(data.get("deliverables")),
        "exclusions": _lines(data.get("exclusions")),
        "notes": str(data.get("notes") or "").strip()[:2000],
    }
