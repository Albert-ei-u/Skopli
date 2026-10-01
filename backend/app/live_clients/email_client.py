import os
import imaplib
import smtplib
import email
import socket
import time
from email.message import EmailMessage
from email.utils import formatdate
from email.header import decode_header, make_header
from datetime import datetime
from typing import List, Dict, Optional

def get_credentials():
    return (
        os.environ.get("EMAIL_ADDRESS"),
        os.environ.get("EMAIL_APP_PASSWORD"),
        os.environ.get("IMAP_SERVER", "imap.gmail.com")
    )

def fetch_live_unread_emails(user: Optional[str] = None, pwd: Optional[str] = None, imap_url: str = "imap.gmail.com") -> List[Dict]:
    # Fall back to env credentials if not provided (backwards compat)
    if not user or not pwd:
        user, pwd, imap_url = get_credentials()
    if not user or not pwd:
        return []
    
    try:
        mail = imaplib.IMAP4_SSL(imap_url)
        mail.login(user, pwd)
        mail.select('inbox')
        
        # Search for unread emails
        status, response = mail.search(None, 'UNSEEN')
        email_ids = response[0].split()
        
        # Limit to the 5 most recent unread emails so we don't process the whole inbox!
        email_ids = email_ids[-5:]
        
        parsed_emails = []
        
        for e_id in email_ids:
            status, data = mail.fetch(e_id, '(RFC822)')
            raw_email = data[0][1]
            msg = email.message_from_bytes(raw_email)
            
            subject = _decode(msg.get('Subject')) or 'No Subject'
            sender = _decode(msg.get('From')) or 'Unknown Sender'
            date = msg.get('Date', datetime.utcnow().isoformat())
            
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    content_type = part.get_content_type()
                    content_disposition = str(part.get("Content-Disposition"))
                    
                    if content_type == "text/plain" and "attachment" not in content_disposition:
                        payload = part.get_payload(decode=True)
                        if payload:
                            body += payload.decode("utf-8", errors="replace")
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    body = payload.decode("utf-8", errors="replace")
                
            parsed_emails.append({
                "id": e_id.decode(), # We use IMAP uid as id
                "client": sender,
                "subject": subject,
                "body": body.strip(),
                "date": date,
                "processed": False,
                "bulk": is_bulk_mail(msg, sender),
            })
            
            # Note: Fetching marks it as SEEN automatically in IMAP.
            
        mail.close()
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
