import os
import re
import imaplib
import smtplib
import email
import socket
import time
from email.message import EmailMessage
from email.utils import formatdate
from email.header import decode_header, make_header
from datetime import datetime, timedelta
from typing import List, Dict, Optional

def get_credentials():
    return (
        os.environ.get("EMAIL_ADDRESS"),
        os.environ.get("EMAIL_APP_PASSWORD"),
        os.environ.get("IMAP_SERVER", "imap.gmail.com")
    )

MAX_EMAILS_PER_CHECK = 10
HEADER_BATCH = 50
HEADER_FIELDS = "FROM MESSAGE-ID LIST-UNSUBSCRIBE LIST-ID PRECEDENCE AUTO-SUBMITTED"
LOOKBACK_DAYS = 14

def _message_key(msg, uid: str) -> str:
    """Stable id for de-duplication: the Message-ID header, or the IMAP UID as a fallback."""
    return (msg.get("Message-ID") or "").strip() or f"uid:{uid}"

def fetch_live_unread_emails(user: Optional[str] = None, pwd: Optional[str] = None, imap_url: str = "imap.gmail.com",
                             already_seen: Optional[set] = None, limit: int = MAX_EMAILS_PER_CHECK,
                             is_wanted=None, stats: Optional[Dict] = None) -> List[Dict]:
    """Return up to `limit` new unread emails, newest first, WITHOUT marking them as read.

    The mailbox is opened read-only and messages are fetched with BODY.PEEK, so the
    user's inbox looks exactly as it did before. `already_seen` holds message keys
    Skopli handled on earlier checks; those are skipped. `is_wanted(sender)` decides from
    the From header alone whether a message is worth downloading (i.e. it is from a client);
    unwanted mail is counted in `stats` but not remembered, so adding a client later
    picks up their unread email on the next check.
    """
    if not user or not pwd:
        user, pwd, imap_url = get_credentials()
    if not user or not pwd:
        return []
    already_seen = already_seen or set()

    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        mail.login(user, pwd)
        mail.select('inbox', readonly=True)

        since = (datetime.utcnow() - timedelta(days=LOOKBACK_DAYS)).strftime("%d-%b-%Y")
        status, response = mail.uid('search', None, 'UNSEEN', 'SINCE', since)
        uids = list(reversed(response[0].split()))  # newest first

        # One round trip for the headers of every candidate (fetching them one by one took minutes).
        headers_by_uid = {}
        for i in range(0, len(uids), HEADER_BATCH):
            batch = b",".join(uids[i:i + HEADER_BATCH]).decode()
            status, data = mail.uid('fetch', batch, f'(UID BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])')
            for part in data or []:
                if isinstance(part, tuple):
                    match = re.search(rb"UID (\d+)", part[0])
                    if match:
                        headers_by_uid[match.group(1)] = email.message_from_bytes(part[1])

        parsed_emails = []
        for uid in uids:
            if len(parsed_emails) >= limit:
                break
            headers = headers_by_uid.get(uid)
            if headers is None:
                continue
            key = _message_key(headers, uid.decode())
            if key in already_seen:
                continue
            sender_header = _decode(headers.get('From'))
            if is_wanted and not is_wanted(sender_header):
                if stats is not None:
                    reason = "newsletters" if is_bulk_mail(headers, sender_header) else "not_clients"
                    stats[reason] = stats.get(reason, 0) + 1
                continue

            status, data = mail.uid('fetch', uid, '(BODY.PEEK[])')
            msg = email.message_from_bytes(data[0][1])
            subject = _decode(msg.get('Subject')) or 'No Subject'
            sender = _decode(msg.get('From')) or 'Unknown Sender'
            date = msg.get('Date', datetime.utcnow().isoformat())

            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition")):
                        payload = part.get_payload(decode=True)
                        if payload:
                            body += payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    body = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")

            parsed_emails.append({
                "id": key,
                "client": sender,
                "subject": subject,
                "body": body.strip(),
                "date": date,
                "processed": False,
                "bulk": is_bulk_mail(msg, sender),
            })

        mail.logout()
        return parsed_emails
    except Exception as e:
        print(f"[Live Email Error] Failed to fetch emails: {e}")
        return []

def _decode(value: Optional[str]) -> str:
    """Decode RFC 2047 headers like =?UTF-8?Q?...?= into readable text."""
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except Exception:
        return value.strip()

BULK_SENDER_HINTS = ("noreply", "no-reply", "donotreply", "do-not-reply", "notifications@", "notification@", "newsletter", "mailer-daemon", "news@", "marketing@", "updates@", "hello@", "info@")

def is_bulk_mail(msg, sender: str) -> bool:
    """Newsletters, notifications and automated mail, which are never client requests."""
    if msg.get("List-Unsubscribe") or msg.get("List-Id"):
        return True
    if (msg.get("Precedence") or "").lower() in ("bulk", "list", "junk"):
        return True
    if (msg.get("Auto-Submitted") or "no").lower() != "no":
        return True
    return any(hint in sender.lower() for hint in BULK_SENDER_HINTS)

def test_email_connection(user: str, pwd: str, imap_url: str = "imap.gmail.com") -> bool:
    """Quick connectivity test — returns True if credentials are valid."""
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        mail.login(user, pwd)
        mail.select('inbox')
        mail.close()
        mail.logout()
        return True
    except Exception as e:
        print(f"[Email Test] Connection failed: {e}")
        return False

def _draft_message(user: str, original_sender: str, subject: str, reply_body: str) -> bytes:
    msg = EmailMessage()
    msg['Subject'] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    msg['From'] = user
    msg['To'] = original_sender
    msg['Date'] = formatdate(localtime=True)
    msg.set_content(reply_body)
    return str(msg).encode('utf-8')

def save_draft_replies(drafts: List[tuple]) -> int:
    """Save several (recipient, subject, body) drafts to the Drafts folder over a single connection."""
    user, pwd, imap_url = get_credentials()
    if not drafts or not user or not pwd:
        return 0
    saved = 0
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        mail.login(user, pwd)
        drafts_folder = '[Gmail]/Drafts' if 'gmail' in imap_url.lower() else 'Drafts'
        for recipient, subject, body in drafts:
            mail.append(drafts_folder, '', imaplib.Time2Internaldate(time.time()), _draft_message(user, recipient, subject, body))
            saved += 1
        mail.logout()
    except Exception as e:
        print(f"[Live Email Error] Saved {saved} of {len(drafts)} drafts: {e}")
    return saved

def save_draft_reply(original_sender: str, subject: str, reply_body: str, user: Optional[str] = None, pwd: Optional[str] = None, imap_url: str = "imap.gmail.com") -> bool:
    if not user or not pwd:
        user, pwd, imap_url = get_credentials()
    if not user or not pwd:
        print("[Live Email Error] Missing credentials for drafting reply.")
        return False
        
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        mail.login(user, pwd)
        
        # Construct the email message
        msg = EmailMessage()
        msg['Subject'] = f"Re: {subject}" if not subject.startswith("Re:") else subject
        msg['From'] = user
        msg['To'] = original_sender
        msg['Date'] = formatdate(localtime=True)
        msg.set_content(reply_body)
        
        # Append to Drafts folder (Google uses '[Gmail]/Drafts', others might use 'Drafts')
        drafts_folder = '[Gmail]/Drafts' if 'gmail' in imap_url.lower() else 'Drafts'
        mail.append(drafts_folder, '', imaplib.Time2Internaldate(time.time()), str(msg).encode('utf-8'))
        
        mail.close()
        mail.logout()
        return True
    except Exception as e:
        print(f"[Live Email Error] Failed to save draft: {e}")
        return False
