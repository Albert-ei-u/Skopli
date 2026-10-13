"""Branded HTML emails. Every email has the Skopli logo, a clear headline, one main button, and a plain-text twin.

Built with tables and inline styles because that's what email apps reliably render. The logo is HTML text,
not an image: Gmail and Outlook often block images (and SVG entirely), but always show styled text.
"""
import html
import os
from typing import Iterable, List, Optional, Tuple

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
INK, PAPER, PANEL, RULE, MUTED, BILLABLE, GREEN = "#16150f", "#f3efe6", "#fbf9f4", "#e2dccf", "#8a857a", "#e4471c", "#2f6b4f"
SERIF = "Georgia, 'Times New Roman', serif"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'SFMono-Regular', Consolas, 'Courier New', monospace"

e = html.escape


def logo() -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td width="34" height="34" align="center" valign="middle" style="background:{INK};border-radius:8px;color:{PAPER};'
        f'font-family:{SERIF};font-style:italic;font-size:22px;line-height:34px;">s<span style="color:{BILLABLE};font-style:normal;">.</span></td>'
        f'<td style="padding-left:10px;font-family:{SERIF};font-style:italic;font-size:24px;color:{INK};">skopli<span style="color:{BILLABLE};font-style:normal;">.</span></td>'
        f'</tr></table>'
    )


def button(label: str, url: str, color: str = INK) -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 4px;"><tr>'
            f'<td style="background:{color};border-radius:9px;"><a href="{e(url)}" style="display:inline-block;padding:13px 22px;'
            f'font-family:{SANS};font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;">{e(label)}</a></td></tr></table>')


def stat_row(stats: Iterable[Tuple[str, str, bool]]) -> str:
    """A row of number tiles: (label, value, highlight)."""
    cells = "".join(
        f'<td style="padding:14px 12px;border:1px solid {RULE};border-radius:10px;background:{INK if hot else PANEL};" width="25%">'
        f'<div style="font-family:{MONO};font-size:10px;letter-spacing:1px;text-transform:uppercase;color:{"#bdb6a7" if hot else MUTED};">{e(label)}</div>'
        f'<div style="font-family:{MONO};font-size:22px;font-weight:600;color:{BILLABLE if hot else INK};padding-top:4px;">{e(value)}</div></td>'
        for label, value, hot in stats)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="6" border="0" style="margin:6px 0 14px;"><tr>{cells}</tr></table>'


def item_rows(items: Iterable[Tuple[str, str]], total: Optional[Tuple[str, str]] = None) -> str:
    rows = "".join(f'<tr><td style="padding:10px 0;border-bottom:1px solid {RULE};font-family:{SANS};font-size:14px;color:{INK};">{e(a)}</td>'
                   f'<td align="right" style="padding:10px 0;border-bottom:1px solid {RULE};font-family:{MONO};font-size:14px;color:{INK};white-space:nowrap;">{e(b)}</td></tr>'
                   for a, b in items)
    if total:
        rows += (f'<tr><td style="padding:14px 0 0;font-family:{SANS};font-size:15px;font-weight:700;color:{INK};">{e(total[0])}</td>'
                 f'<td align="right" style="padding:14px 0 0;font-family:{MONO};font-size:20px;font-weight:700;color:{BILLABLE};">{e(total[1])}</td></tr>')
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0 16px;">{rows}</table>'


def paragraph(text: str, muted: bool = False) -> str:
    return f'<p style="margin:0 0 14px;font-family:{SANS};font-size:15px;line-height:1.6;color:{MUTED if muted else "#4a4740"};">{text}</p>'


def quote(text: str) -> str:
    return (f'<div style="margin:6px 0 16px;padding:10px 14px;border-left:3px solid {BILLABLE};background:#ebe6da;border-radius:0 6px 6px 0;'
            f'font-family:{MONO};font-size:13px;color:#4a4740;">{e(text)}</div>')


def layout(headline: str, body_html: str, preheader: str = "", footer: str = "") -> str:
    footer = footer or f'You get this email because you have a Skopli account. <a href="{FRONTEND_URL}/app#settings" style="color:{MUTED};">Email settings</a>'
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(headline)}</title></head>
<body style="margin:0;padding:0;background:{PAPER};">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;">{e(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{PAPER};"><tr><td align="center" style="padding:28px 14px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;">
    <tr><td style="padding:0 6px 18px;">{logo()}</td></tr>
    <tr><td style="background:{PANEL};border:1px solid {RULE};border-radius:16px;padding:32px 30px;">
      <h1 style="margin:0 0 14px;font-family:{SERIF};font-weight:400;font-size:30px;line-height:1.15;color:{INK};">{headline}</h1>
      {body_html}
    </td></tr>
    <tr><td style="padding:18px 8px 0;font-family:{SANS};font-size:12px;line-height:1.6;color:{MUTED};">{footer}<br>Skopli · catch scope creep in your inbox</td></tr>
  </table>
</td></tr></table></body></html>"""


# ── The emails ───────────────────────────────────────────────────────────────

def welcome(name: str) -> Tuple[str, str, str]:
    first = (name or "").split(" ")[0] or "there"
    subject = "Welcome to Skopli: let's catch your first billable extra"
    steps = [("1. Connect your inbox", "Skopli only reads email from your clients."),
             ("2. Add a client's agreement", "Upload the contract, or paste what's included."),
             ("3. Scan the last 60 days", "See the extra work you may have done for free.")]
    body = paragraph(f"Hi {e(first)}, welcome aboard. Your 14-day Pro trial has started, no card needed.") + \
        "".join(f'<div style="margin:0 0 10px;padding:12px 14px;border:1px solid {RULE};border-radius:10px;font-family:{SANS};font-size:14px;color:{INK};">'
                f'<b>{e(t)}</b><br><span style="color:{MUTED};">{e(d)}</span></div>' for t, d in steps) + \
        button("Open Skopli", f"{FRONTEND_URL}/app") + paragraph("Questions? Just reply to this email.", muted=True)
    text = f"Hi {first},\n\nWelcome to Skopli. Your 14-day Pro trial has started, no card needed.\n\n" + \
        "\n".join(f"{t}: {d}" for t, d in steps) + f"\n\nOpen Skopli: {FRONTEND_URL}/app\n\n— Skopli"
    return subject, text, layout("Welcome to Skopli", body, preheader="Your 14-day Pro trial has started.")


def password_reset(name: str, link: str, minutes: int) -> Tuple[str, str, str]:
    body = paragraph(f"Hi {e(name or 'there')}, someone asked to reset the password for your Skopli account.") + \
        button("Choose a new password", link) + \
        paragraph(f"The link works once and expires in {minutes} minutes. If you didn't ask for this, ignore this email; your password won't change.", muted=True)
    text = (f"Hi {name or 'there'},\n\nSomeone asked to reset the password for your Skopli account. To choose a new password, open this link:\n\n{link}\n\n"
            f"The link works once and expires in {minutes} minutes.\nIf you didn't ask for this, ignore this email; your password won't change.\n\n— Skopli")
    return "Reset your Skopli password", text, layout("Reset your password", body, preheader="Your password reset link")


def weekly(name: str, subject: str, text: str, data: dict) -> str:
    first = (name or "").split(" ")[0] or "there"
    money = lambda n: f"${n:,.0f}"
    body = paragraph(f"Hi {e(first)}, here's your week with Skopli.") + stat_row([
        ("Recovered", money(data["extras_total"]), True), ("Extras", str(len(data["extras"])), False),
        ("Your call", str(data["waiting_count"]), False), ("Drafts", str(data["drafts_ready"]), False)])
    if data["extras"]:
        body += f'<div style="font-family:{MONO};font-size:11px;letter-spacing:1px;text-transform:uppercase;color:{MUTED};margin-top:6px;">Extra work your clients asked for</div>'
        body += item_rows([(f"{x['client']}: {x['summary']}" + (" ✓" if x["accepted"] else ""), money(x["amount"]) if x["amount"] else "unpriced") for x in data["extras"][:8]])
    if data["waiting"]:
        body += f'<div style="font-family:{MONO};font-size:11px;letter-spacing:1px;text-transform:uppercase;color:{MUTED};margin-top:6px;">Needs your decision</div>'
        body += item_rows([(f"{w['client']}: {w['summary']}", "→") for w in data["waiting"]])
    if not data["emails_checked"] and not data["waiting_count"]:
        body += paragraph("No new client email this week. Skopli will keep watching.")
    body += button("Open Skopli", f"{FRONTEND_URL}/app")
    return layout(e(subject), body, preheader=subject,
                  footer=f'You get this every Monday. <a href="{FRONTEND_URL}/app#settings" style="color:{MUTED};">Turn it off in Settings</a>.')


def invoice(sender: str, invoice: dict, link: str, message: str = "") -> str:
    items = [(i["description"], f"${i['amount']:,.2f}") for i in invoice["items"]]
    body = (paragraph(e(message)) if message else "") + \
        paragraph(f"Here is invoice <b>{e(invoice['number'])}</b> from {e(sender)}, due <b>{e(invoice['due_date'])}</b>.") + \
        item_rows(items, ("Total due", f"${invoice['total_amount']:,.2f}")) + button("View invoice", link) + \
        paragraph(f"Questions about this invoice? Just reply to this email to reach {e(sender)}.", muted=True)
    return layout(f"Invoice {e(invoice['number'])}", body, preheader=f"Invoice {invoice['number']} · ${invoice['total_amount']:,.2f}",
                  footer=f"Sent by {e(sender)} with Skopli.")


def approval(sender: str, request: dict, link: str) -> str:
    body = paragraph(f"About your request <b>“{e(request.get('summary') or '')}”</b>: this is outside what was originally agreed, so {e(sender)} would do it as a paid add-on.") + \
        (quote(f"§ {request['contract_ref']}") if request.get("contract_ref") else "") + \
        f'<div style="font-family:{MONO};font-size:34px;font-weight:600;color:{BILLABLE};margin:4px 0 14px;">${request["est_amount"]:,.0f}</div>' + \
        button("Approve or decline", link, BILLABLE) + paragraph("It takes a few seconds. Questions? Just reply to this email.", muted=True)
    return layout("Approve extra work?", body, preheader=f"{request.get('summary')}: ${request['est_amount']:,.0f}", footer=f"Sent by {e(sender)} with Skopli.")
