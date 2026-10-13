import sqlite3
import os
from pathlib import Path
import json
import uuid
import secrets
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

if DATABASE_URL:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError("DATABASE_URL is set but psycopg is not installed.") from exc

    class _PostgresCursor:
        def __init__(self, cursor):
            self._cursor = cursor

        def execute(self, sql, params=()):
            sql = sql.replace("?", "%s").replace("INSERT OR IGNORE", "INSERT")
            if sql.lstrip().upper().startswith("INSERT INTO"):
                sql = f"{sql} ON CONFLICT DO NOTHING"
            return self._cursor.execute(sql, params)

        def fetchone(self):
            return self._cursor.fetchone()

        def fetchall(self):
            return self._cursor.fetchall()

    class _PostgresConnection:
        def __init__(self):
            self._connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)

        def execute(self, sql, params=()):
            cursor = _PostgresCursor(self._connection.cursor())
            cursor.execute(sql, params)
            return cursor

        def cursor(self):
            return _PostgresCursor(self._connection.cursor())

        def commit(self):
            self._connection.commit()

        def close(self):
            self._connection.close()

DB_FILE = Path(__file__).parent.parent / "data" / "skopli.db"
DEFAULT_SCOPE = "system"

def get_connection():
    if DATABASE_URL:
        return _PostgresConnection()
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def _columns(conn, table: str) -> set:
    if DATABASE_URL:
        rows = conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,)).fetchall()
        return {r["column_name"] for r in rows}
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

def _add_column(conn, table: str, col: str, coltype: str):
    if col not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")

REQUEST_EXTRA_COLUMNS = [
    ("sender", "TEXT"), ("body", "TEXT"), ("client_id", "TEXT"),
    ("scope_verdict", "TEXT"), ("scope_reason", "TEXT"), ("contract_ref", "TEXT"),
    ("est_hours", "REAL"), ("est_amount", "REAL"),
]

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # 1. users
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL,
        email_address TEXT,
        email_app_password TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # Migrate existing databases that lack the new columns. Check first: on Postgres a failed
    # ALTER aborts the whole transaction, so "try it and ignore the error" breaks startup.
    for col, coltype in [("email_address", "TEXT"), ("email_app_password", "TEXT")]:
        _add_column(conn, "users", col, coltype)
    
    # 2. tokens
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS tokens (
        token TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id)
    )
    """)
    _add_column(conn, "tokens", "expires_at", "TIMESTAMP")
    
    # 3. requests
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS requests (
        request_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL DEFAULT 'system',
        client_name TEXT NOT NULL,
        source_email_id TEXT,
        summary TEXT,
        type TEXT NOT NULL,
        status TEXT NOT NULL,
        urgency TEXT DEFAULT 'normal',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 4. escalations
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS escalations (
        flag_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL DEFAULT 'system',
        related_request_id TEXT,
        reason TEXT NOT NULL,
        human_prompt TEXT NOT NULL,
        urgency TEXT DEFAULT 'normal',
        email_summary TEXT,
        resolved INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (related_request_id) REFERENCES requests(request_id)
    )
    """)
    
    # 5. drafts
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS drafts (
        draft_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL DEFAULT 'system',
        request_id TEXT,
        client_name TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    # 6. deliverables
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS deliverables (
        entry_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL DEFAULT 'system',
        request_id TEXT,
        client_name TEXT NOT NULL,
        description TEXT NOT NULL,
        hours REAL NOT NULL,
        date_logged TIMESTAMP,
        FOREIGN KEY (request_id) REFERENCES requests(request_id)
    )
    """)
    
    # 7. invoices
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS invoices (
        invoice_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL DEFAULT 'system',
        client_name TEXT NOT NULL,
        total_amount REAL NOT NULL,
        status TEXT DEFAULT 'draft',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 8. clients: the agreed scope Skopli checks every request against
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS clients (
        client_id TEXT PRIMARY KEY,
        owner_user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        contact_emails TEXT DEFAULT '',
        pricing_model TEXT DEFAULT 'fixed',
        hourly_rate REAL DEFAULT 0,
        project_fee REAL DEFAULT 0,
        revisions_included INTEGER DEFAULT 0,
        revisions_used INTEGER DEFAULT 0,
        deliverables TEXT DEFAULT '',
        exclusions TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    # 11. mailboxes: each user's own connected inbox (app password encrypted)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS mailboxes (
        owner_user_id TEXT PRIMARY KEY,
        email_address TEXT NOT NULL,
        imap_server TEXT NOT NULL DEFAULT 'imap.gmail.com',
        secret TEXT NOT NULL,
        connected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 10. mailbox_memory: where reading stopped, so each check only reads new mail
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS mailbox_memory (
        owner_user_id TEXT PRIMARY KEY,
        memory TEXT NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 9. seen_emails: messages already handled (processed or skipped), so a check never repeats one
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS seen_emails (
        owner_user_id TEXT NOT NULL,
        message_key TEXT NOT NULL,
        outcome TEXT,
        seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (owner_user_id, message_key)
    )
    """)
    conn.commit()

    for table in ("requests", "escalations", "drafts", "deliverables", "invoices"):
        _add_column(conn, table, "owner_user_id", "TEXT NOT NULL DEFAULT 'system'")
    for col, coltype in REQUEST_EXTRA_COLUMNS:
        _add_column(conn, "requests", col, coltype)
    _add_column(conn, "deliverables", "amount", "REAL")
    _add_column(conn, "deliverables", "kind", "TEXT DEFAULT 'work'")
    
    conn.commit()
    
    # Run automatic JSON migration
    _migrate_from_json(conn)
    
    if os.getenv("ALLOW_DEMO_USER", "false").lower() != "true":
        cursor.execute("DELETE FROM tokens WHERE user_id = 'demo-user-001'")
        cursor.execute("DELETE FROM users WHERE user_id = 'demo-user-001'")
        conn.commit()
    # Email credentials are supplied through the deployment secret store, never persisted.
    cursor.execute("UPDATE users SET email_app_password = NULL")  # legacy column, no longer used
    conn.commit()
    conn.close()

def _migrate_from_json(conn: sqlite3.Connection):
    # Migrate users
    users_file = Path(__file__).parent.parent / "data" / "users.json"
    if users_file.exists():
        with open(users_file, "r") as f:
            try:
                users = json.load(f)
                cursor = conn.cursor()
                for u in users:
                    cursor.execute("""
                        INSERT OR IGNORE INTO users (user_id, email, name, password_hash, salt)
                        VALUES (?, ?, ?, ?, ?)
                    """, (u["user_id"], u["email"], u["name"], u["password_hash"], u["salt"]))
                conn.commit()
                users_file.rename(users_file.with_suffix(".json.migrated"))
            except Exception as e:
                print(f"Error migrating users: {e}")

    # Migrate tokens
    tokens_file = Path(__file__).parent.parent / "data" / "tokens.json"
    if tokens_file.exists():
        with open(tokens_file, "r") as f:
            try:
                tokens = json.load(f)
                cursor = conn.cursor()
                for token, user_id in tokens.items():
                    cursor.execute("""
                        INSERT OR IGNORE INTO tokens (token, user_id, expires_at)
                        VALUES (?, ?, ?)
                    """, (token, user_id, (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")))
                conn.commit()
                tokens_file.rename(tokens_file.with_suffix(".json.migrated"))
            except Exception as e:
                print(f"Error migrating tokens: {e}")

    # Migrate state
    state_file = Path(__file__).parent.parent / "data" / "state.json"
    if state_file.exists():
        with open(state_file, "r") as f:
            try:
                state = json.load(f)
                cursor = conn.cursor()
                for req in state.get("requests", []):
                    cursor.execute("""
                        INSERT OR IGNORE INTO requests (request_id, client_name, source_email_id, summary, type, status, urgency)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (req.get("request_id"), req.get("client_name"), req.get("source_email_id"), req.get("summary"), req.get("type"), req.get("status"), req.get("urgency", "normal")))
                
                for esc in state.get("escalations", []):
                    cursor.execute("""
                        INSERT OR IGNORE INTO escalations (flag_id, related_request_id, reason, human_prompt, urgency, email_summary, resolved)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (esc.get("flag_id"), esc.get("related_request_id"), esc.get("reason"), esc.get("human_prompt"), esc.get("urgency", "normal"), esc.get("email_summary"), 1 if esc.get("resolved") else 0))
                    
                for draft in state.get("drafts", []):
                    cursor.execute("""
                        INSERT OR IGNORE INTO drafts (draft_id, request_id, client_name, body, created_at)
                        VALUES (?, ?, ?, ?, ?)
                    """, (draft.get("draft_id"), draft.get("request_id"), draft.get("client_name"), draft.get("body"), draft.get("created_at")))
                    
                for deliv in state.get("deliverables", []):
                    cursor.execute("""
                        INSERT OR IGNORE INTO deliverables (entry_id, request_id, client_name, description, hours, date_logged)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (deliv.get("log_id") or deliv.get("entry_id", str(uuid.uuid4())), deliv.get("request_id"), deliv.get("client_name"), deliv.get("description"), deliv.get("hours"), deliv.get("timestamp") or deliv.get("date_logged")))
                    
                conn.commit()
                state_file.rename(state_file.with_suffix(".json.migrated"))
            except Exception as e:
                print(f"Error migrating state: {e}")

# --- Users ---
def insert_user(user_id: str, email: str, name: str, pwd_hash: str, salt: str):
    conn = get_connection()
    conn.execute("INSERT INTO users (user_id, email, name, password_hash, salt) VALUES (?, ?, ?, ?, ?)", (user_id, email, name, pwd_hash, salt))
    conn.commit()
    conn.close()

def get_user_by_email(email: str) -> Optional[sqlite3.Row]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
    conn.close()
    return row

def update_user_email_credentials(user_id: str, email_address: str, app_password: str):
    conn = get_connection()
    conn.execute(
        "UPDATE users SET email_address = ?, email_app_password = ? WHERE user_id = ?",
        (email_address, app_password, user_id)
    )
    conn.commit()
    conn.close()

def get_user_email_credentials(user_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute(
        "SELECT email_address, email_app_password FROM users WHERE user_id = ?",
        (user_id,)
    ).fetchone()
    conn.close()
    if row and row["email_address"]:
        return {"email_address": row["email_address"], "app_password": row["email_app_password"]}
    return None

def insert_token(token: str, user_id: str, expires_at: str):
    conn = get_connection()
    conn.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (?, ?, ?)", (token, user_id, expires_at))
    conn.commit()
    conn.close()

def get_user_by_token(token: str) -> Optional[sqlite3.Row]:
    conn = get_connection()
    row = conn.execute("SELECT u.* FROM users u JOIN tokens t ON u.user_id = t.user_id WHERE t.token = ? AND t.expires_at > CURRENT_TIMESTAMP", (token,)).fetchone()
    conn.close()
    return row

def revoke_token(token: str):
    conn = get_connection()
    conn.execute("DELETE FROM tokens WHERE token = ?", (token,))
    conn.commit()
    conn.close()

# --- Legacy State Translation ---
def _plain(row) -> Dict[str, Any]:
    """Row as a dict with dates as ISO text. Postgres returns datetime objects where SQLite returns strings."""
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(row).items()}


def get_all_state(user_id: str = DEFAULT_SCOPE) -> Dict[str, Any]:
    conn = get_connection()
    
    requests = [_plain(r) for r in conn.execute("SELECT * FROM requests WHERE owner_user_id = ?", (user_id,)).fetchall()]
    escalations = [_plain(e) for e in conn.execute("SELECT * FROM escalations WHERE owner_user_id = ?", (user_id,)).fetchall()]
    for esc in escalations:
        esc["resolved"] = bool(esc["resolved"])
        
    drafts = [_plain(d) for d in conn.execute("SELECT * FROM drafts WHERE owner_user_id = ?", (user_id,)).fetchall()]
    deliverables = [_plain(d) for d in conn.execute("SELECT * FROM deliverables WHERE owner_user_id = ?", (user_id,)).fetchall()]
    for d in deliverables:
        d["log_id"] = d.get("entry_id")
        d["timestamp"] = d.get("date_logged")
        
    conn.close()
    
    return {
        "requests": requests,
        "escalations": escalations,
        "drafts": drafts,
        "deliverables": deliverables
    }

def save_all_state(state: Dict[str, Any], user_id: str = DEFAULT_SCOPE):
    conn = get_connection()
    cursor = conn.cursor()
    
    # Delete rows that point at requests before the requests themselves, then insert in the reverse
    # order. Postgres enforces these links (SQLite doesn't by default), so the order matters.
    for table in ("escalations", "drafts", "deliverables", "requests"):
        cursor.execute(f"DELETE FROM {table} WHERE owner_user_id = ?", (user_id,))
    extra_cols = [c for c, _ in REQUEST_EXTRA_COLUMNS]
    req_cols = ["request_id", "owner_user_id", "client_name", "source_email_id", "summary", "type", "status", "urgency", "created_at"] + extra_cols
    req_sql = f"INSERT INTO requests ({', '.join(req_cols)}) VALUES ({', '.join('?' * len(req_cols))})"
    for req in state.get("requests", []):
        cursor.execute(req_sql, (req.get("request_id"), user_id, req.get("client_name"), req.get("source_email_id"), req.get("summary"), req.get("type"), req.get("status"), req.get("urgency", "normal"), req.get("created_at") or datetime.utcnow().isoformat(), *[req.get(c) for c in extra_cols]))
                       
    for esc in state.get("escalations", []):
        cursor.execute("INSERT INTO escalations (flag_id, owner_user_id, related_request_id, reason, human_prompt, urgency, email_summary, resolved) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (esc.get("flag_id"), user_id, esc.get("related_request_id"), esc.get("reason"), esc.get("human_prompt"), esc.get("urgency", "normal"), esc.get("email_summary"), 1 if esc.get("resolved") else 0))
                       
    for draft in state.get("drafts", []):
        cursor.execute("INSERT INTO drafts (draft_id, owner_user_id, request_id, client_name, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                       (draft.get("draft_id"), user_id, draft.get("request_id"), draft.get("client_name"), draft.get("body"), draft.get("created_at", datetime.utcnow().isoformat())))
                       
    for deliv in state.get("deliverables", []):
        cursor.execute("INSERT INTO deliverables (entry_id, owner_user_id, request_id, client_name, description, hours, date_logged, amount, kind) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (deliv.get("log_id") or deliv.get("entry_id", str(uuid.uuid4())), user_id, deliv.get("request_id"), deliv.get("client_name"), deliv.get("description"), deliv.get("hours") or 0, deliv.get("timestamp") or deliv.get("date_logged", datetime.utcnow().isoformat()), deliv.get("amount"), deliv.get("kind") or "work"))
                       
    conn.commit()
    conn.close()

def reset_db_to_demo(user_id: str = DEFAULT_SCOPE):
    conn = get_connection()
    for table in ("escalations", "drafts", "deliverables", "requests", "seen_emails", "mailbox_memory"):  # children first
        conn.execute(f"DELETE FROM {table} WHERE owner_user_id = ?", (user_id,))
    conn.commit()
    conn.close()

# --- Clients (agreed scope) ---
CLIENT_FIELDS = ["name", "contact_emails", "pricing_model", "hourly_rate", "project_fee", "revisions_included", "revisions_used", "deliverables", "exclusions", "notes"]

def list_clients(user_id: str) -> List[Dict[str, Any]]:
    conn = get_connection()
    rows = [_plain(r) for r in conn.execute("SELECT * FROM clients WHERE owner_user_id = ? ORDER BY name", (user_id,)).fetchall()]
    conn.close()
    return rows

def get_client(user_id: str, client_id: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT * FROM clients WHERE owner_user_id = ? AND client_id = ?", (user_id, client_id)).fetchone()
    conn.close()
    return _plain(row) if row else None

def upsert_client(user_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    client_id = data.get("client_id") or str(uuid.uuid4())
    values = [data.get(f) for f in CLIENT_FIELDS]
    conn = get_connection()
    exists = conn.execute("SELECT 1 FROM clients WHERE owner_user_id = ? AND client_id = ?", (user_id, client_id)).fetchone()
    if exists:
        conn.execute(f"UPDATE clients SET {', '.join(f + ' = ?' for f in CLIENT_FIELDS)} WHERE owner_user_id = ? AND client_id = ?", (*values, user_id, client_id))
    else:
        conn.execute(f"INSERT INTO clients (client_id, owner_user_id, {', '.join(CLIENT_FIELDS)}) VALUES ({', '.join('?' * (len(CLIENT_FIELDS) + 2))})", (client_id, user_id, *values))
    conn.commit()
    conn.close()
    return get_client(user_id, client_id)

def delete_client(user_id: str, client_id: str) -> bool:
    conn = get_connection()
    existed = conn.execute("SELECT 1 FROM clients WHERE owner_user_id = ? AND client_id = ?", (user_id, client_id)).fetchone()
    conn.execute("DELETE FROM clients WHERE owner_user_id = ? AND client_id = ?", (user_id, client_id))
    conn.commit()
    conn.close()
    return bool(existed)

def increment_revisions_used(user_id: str, client_id: str):
    conn = get_connection()
    conn.execute("UPDATE clients SET revisions_used = COALESCE(revisions_used, 0) + 1 WHERE owner_user_id = ? AND client_id = ?", (user_id, client_id))
    conn.commit()
    conn.close()

# --- Seen emails ---
def get_seen_keys(user_id: str) -> set:
    conn = get_connection()
    rows = conn.execute("SELECT message_key FROM seen_emails WHERE owner_user_id = ?", (user_id,)).fetchall()
    conn.close()
    return {r["message_key"] for r in rows}

def mark_seen(user_id: str, message_key: str, outcome: str):
    conn = get_connection()
    conn.execute("INSERT OR IGNORE INTO seen_emails (owner_user_id, message_key, outcome) VALUES (?, ?, ?)", (user_id, message_key, outcome))
    conn.commit()
    conn.close()

# --- Mailbox memory (incremental reading) ---
def get_mailbox_memory(user_id: str) -> Dict[str, Any]:
    conn = get_connection()
    row = conn.execute("SELECT memory FROM mailbox_memory WHERE owner_user_id = ?", (user_id,)).fetchone()
    conn.close()
    return json.loads(row["memory"]) if row else {}

def save_mailbox_memory(user_id: str, memory: Dict[str, Any]):
    conn = get_connection()
    conn.execute("DELETE FROM mailbox_memory WHERE owner_user_id = ?", (user_id,))
    conn.execute("INSERT INTO mailbox_memory (owner_user_id, memory) VALUES (?, ?)", (user_id, json.dumps(memory)))
    conn.commit()
    conn.close()

# --- Per-user mailbox connection ---
def save_mailbox(user_id: str, email_address: str, app_password: str, imap_server: str = "imap.gmail.com"):
    from app.secrets_box import encrypt
    conn = get_connection()
    conn.execute("DELETE FROM mailboxes WHERE owner_user_id = ?", (user_id,))
    conn.execute("INSERT INTO mailboxes (owner_user_id, email_address, imap_server, secret) VALUES (?, ?, ?, ?)",
                 (user_id, email_address.strip().lower(), imap_server.strip() or "imap.gmail.com", encrypt(app_password)))
    conn.commit()
    conn.close()

def get_mailbox(user_id: str, with_password: bool = False) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    row = conn.execute("SELECT email_address, imap_server, secret, connected_at FROM mailboxes WHERE owner_user_id = ?", (user_id,)).fetchone()
    conn.close()
    if not row:
        return None
    box = {"address": row["email_address"], "server": row["imap_server"], "connected_at": str(row["connected_at"])}
    from app.secrets_box import decrypt
    try:
        secret = decrypt(row["secret"])
    except ValueError:
        if with_password:
            raise
        secret = None  # status pages still work; the next check asks the user to reconnect
    box["method"] = "google" if secret and secret.startswith("oauth_refresh:") else "app_password"
    if with_password:
        if box["method"] == "google":
            from app.oauth import gmail_access_token
            box["password"] = "oauth2:" + gmail_access_token(secret[len("oauth_refresh:"):])
        else:
            box["password"] = secret
    return box

def delete_mailbox(user_id: str):
    conn = get_connection()
    conn.execute("DELETE FROM mailboxes WHERE owner_user_id = ?", (user_id,))
    conn.execute("DELETE FROM mailbox_memory WHERE owner_user_id = ?", (user_id,))
    conn.commit()
    conn.close()
