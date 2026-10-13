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

def _imap_login(mail, user: str, pwd: str):
    """Sign in with an app password, or with a Google access token ("oauth2:<token>") via XOAUTH2."""
    if pwd and pwd.startswith("oauth2:"):
        token = pwd[len("oauth2:"):]
        mail.authenticate("XOAUTH2", lambda _: f"user={user}\x01auth=Bearer {token}\x01\x01".encode())
    else:
        mail.login(user, pwd)


def fetch_client_history(user: str, pwd: str, imap_url: str = "imap.gmail.com", days: int = 60,
                         is_wanted=None, already_seen: Optional[set] = None, limit: int = 40,
                         stats: Optional[Dict] = None, progress=None) -> List[Dict]:
    """Client emails from the last `days` days, read or unread, newest first. Read-only: nothing is
    marked read, and the normal check's memory is left alone. Used for the first "scan the past" check."""
    already_seen = already_seen or set()
    report = progress or (lambda **_: None)
    wanted = is_wanted or (lambda _sender: True)
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        _imap_login(mail, user, pwd)
        mail.select('inbox', readonly=True)
        since = (datetime.utcnow() - timedelta(days=days)).strftime("%d-%b-%Y")
        status, response = mail.uid('search', None, 'SINCE', since)
        uids = sorted((int(u) for u in response[0].split()), reverse=True)
        report(stage="reading", message=f"Looking through {len(uids)} emails from the last {days} days", read=0, to_read=len(uids))
        candidates = []
        for i in range(0, len(uids), HEADER_BATCH):
            batch = uids[i:i + HEADER_BATCH]
            status, data = mail.uid('fetch', ",".join(map(str, batch)), f'(UID BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])')
            for part in data or []:
                if not isinstance(part, tuple):
                    continue
                match = re.search(rb"UID (\d+)", part[0])
                if not match:
                    continue
                uid, headers = int(match.group(1)), email.message_from_bytes(part[1])
                key = _message_key(headers, str(uid))
                sender = _decode(headers.get('From'))
                if key not in already_seen and wanted(sender):
                    candidates.append((uid, key))
            report(read=min(i + HEADER_BATCH, len(uids)))
        candidates.sort(reverse=True)
        if stats is not None:
            stats["client_emails_found"] = len(candidates)
        parsed = []
        for uid, key in candidates[:limit]:
            status, data = mail.uid('fetch', str(uid), '(BODY.PEEK[])')
            if not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            sender = _decode(msg.get('From')) or 'Unknown Sender'
            parsed.append({"id": key, "uid": uid, "client": sender, "subject": _decode(msg.get('Subject')) or 'No Subject',
                           "body": _read_body(msg), "date": msg.get('Date', datetime.utcnow().isoformat()),
                           "processed": False, "bulk": is_bulk_mail(msg, sender)})
        mail.logout()
        return parsed
    except Exception as e:
        print(f"[Live Email Error] Failed to scan history: {e}")
        return []


def _read_body(msg) -> str:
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
    return body.strip()

def fetch_live_unread_emails(user: Optional[str] = None, pwd: Optional[str] = None, imap_url: str = "imap.gmail.com",
                             already_seen: Optional[set] = None, limit: int = MAX_EMAILS_PER_CHECK,
                             is_wanted=None, stats: Optional[Dict] = None,
                             memory: Optional[Dict] = None, progress=None) -> List[Dict]:
    """Return up to `limit` new unread client emails, newest first, WITHOUT marking them as read.

    The mailbox is opened read-only and messages are fetched with BODY.PEEK, so the inbox looks
    exactly as before. `memory` (updated in place, saved by the caller) makes reading incremental:

      last_uid     Gmail numbers messages in arrival order; only messages newer than this are read.
      uidvalidity  if Gmail renumbers the mailbox, memory is reset and everything is re-read once.
      parked       unread messages that were read but not processed, with their sender:
                   "not_clients"/"newsletters" are reconsidered when their sender becomes a client,
                   "deferred" (client mail beyond `limit`) is always picked up on the next check.
                   Entries disappear once the message is read in Gmail or falls out of the window.

    `already_seen` holds message keys Skopli already processed; those are never returned again.
    `progress(**fields)` receives reading progress for the live status in the app.
    """
    if not user or not pwd:
        user, pwd, imap_url = get_credentials()
    if not user or not pwd:
        return []
    already_seen = already_seen or set()
    memory = memory if memory is not None else {}
    report = progress or (lambda **_: None)
    wanted = is_wanted or (lambda _sender: True)

    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        _imap_login(mail, user, pwd)
        mail.select('inbox', readonly=True)

        uidvalidity = (mail.response('UIDVALIDITY')[1] or [b""])[0]
        uidvalidity = uidvalidity.decode() if isinstance(uidvalidity, bytes) else str(uidvalidity or "")
        if memory.get("uidvalidity") != uidvalidity:
            memory.update({"uidvalidity": uidvalidity, "last_uid": 0, "parked": {}})
        last_uid = int(memory.get("last_uid") or 0)
        parked = memory.setdefault("parked", {})

        since = (datetime.utcnow() - timedelta(days=LOOKBACK_DAYS)).strftime("%d-%b-%Y")
        status, response = mail.uid('search', None, 'UNSEEN', 'SINCE', since)
        unread = {int(u) for u in response[0].split()}

        # Forget parked messages that were read in Gmail or are now older than the window.
        for uid in [u for u in parked if int(u) not in unread]:
            del parked[uid]

        new_uids = sorted((u for u in unread if u > last_uid), reverse=True)
        report(stage="reading", message=f"Reading {len(new_uids)} new email{'s' if len(new_uids) != 1 else ''}" if new_uids else "No new email since your last check",
               read=0, to_read=len(new_uids))

        # Headers only, in batches: enough to know the sender and skip non-client mail cheaply.
        candidates = []  # (uid, key)
        for i in range(0, len(new_uids), HEADER_BATCH):
            batch = new_uids[i:i + HEADER_BATCH]
            status, data = mail.uid('fetch', ",".join(map(str, batch)), f'(UID BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])')
            for part in data or []:
                if not isinstance(part, tuple):
                    continue
                match = re.search(rb"UID (\d+)", part[0])
                if not match:
                    continue
                uid, headers = int(match.group(1)), email.message_from_bytes(part[1])
                key = _message_key(headers, str(uid))
                if key in already_seen:
                    continue
                sender = _decode(headers.get('From'))
                if wanted(sender):
                    candidates.append((uid, key, sender))
                else:
                    reason = "newsletters" if is_bulk_mail(headers, sender) else "not_clients"
                    parked[str(uid)] = {"key": key, "sender": sender, "reason": reason}
                    if stats is not None:
                        stats[reason] = stats.get(reason, 0) + 1
            report(read=min(i + HEADER_BATCH, len(new_uids)))
        if new_uids:
            memory["last_uid"] = max(last_uid, new_uids[0])

        # Parked mail that now matters: deferred client mail, or senders added as clients since.
        for uid, entry in list(parked.items()):
            if entry["key"] in already_seen:
                del parked[uid]
            elif entry["reason"] == "deferred" or wanted(entry["sender"]):
                candidates.append((int(uid), entry["key"], entry["sender"]))
                del parked[uid]

        candidates.sort(reverse=True)  # newest first
        for uid, key, sender in candidates[limit:]:
            parked[str(uid)] = {"key": key, "sender": sender, "reason": "deferred"}
        candidates = candidates[:limit]
        # Park the chosen ones too until their text is downloaded, so a dropped connection loses nothing.
        for uid, key, sender in candidates:
            parked[str(uid)] = {"key": key, "sender": sender, "reason": "deferred"}

        if stats is not None:
            # Deferred = client mail left for the next check (the ones being processed now are excluded).
            stats["deferred"] = sum(1 for e in parked.values() if e["reason"] == "deferred") - len(candidates)
            stats["new_read"] = len(new_uids)

        parsed_emails = []
        for uid, key, _sender in candidates:
            status, data = mail.uid('fetch', str(uid), '(BODY.PEEK[])')
            if not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            sender = _decode(msg.get('From')) or 'Unknown Sender'
            parked.pop(str(uid), None)
            parsed_emails.append({
                "id": key,
                "uid": uid,
                "client": sender,
                "subject": _decode(msg.get('Subject')) or 'No Subject',
                "body": _read_body(msg),
                "date": msg.get('Date', datetime.utcnow().isoformat()),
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
        _imap_login(mail, user, pwd)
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

def mark_emails_read(uids: List[int], mailbox: Dict) -> int:
    """Mark the given inbox messages as read in the user's mailbox."""
    user, pwd, imap_url = mailbox["address"], mailbox["password"], mailbox["server"]
    uids = [int(u) for u in uids if u]
    if not uids or not user or not pwd:
        return 0
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        _imap_login(mail, user, pwd)
        mail.select('inbox')  # writable this time: setting a flag is the whole point
        mail.uid('store', ",".join(map(str, uids)), '+FLAGS', r'(\Seen)')
        mail.logout()
        return len(uids)
    except Exception as e:
        print(f"[Live Email Error] Could not mark {len(uids)} emails as read: {e}")
        return 0

def save_draft_replies(drafts: List[tuple], mailbox: Dict) -> int:
    """Save several (recipient, subject, body) drafts to the Drafts folder over a single connection."""
    user, pwd, imap_url = mailbox["address"], mailbox["password"], mailbox["server"]
    if not drafts or not user or not pwd:
        return 0
    saved = 0
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        _imap_login(mail, user, pwd)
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
        _imap_login(mail, user, pwd)
        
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
