import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple
from app.db import get_user_by_email, get_user_by_token as db_get_user_by_token, insert_user, insert_token

def _hash_pwd(password: str, salt: str) -> str:
    key = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt.encode('utf-8'),
        100000
    )
    return key.hex()

def create_token(user_id: str) -> str:
    token = f"skopli_{secrets.token_urlsafe(32)}"
    expires_at = (datetime.utcnow() + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    insert_token(token, user_id, expires_at)
    return token

def get_user_by_token(token: str) -> Optional[Dict[str, Any]]:
    user_row = db_get_user_by_token(token)
    if not user_row:
        return None
        
    return {
        "user_id": user_row["user_id"],
        "email": user_row["email"],
        "name": user_row["name"]
    }

def signup_user(email: str, password: str, name: str) -> Tuple[Dict[str, Any], str]:
    email_clean = email.strip().lower()
    
    existing = get_user_by_email(email_clean)
    if existing:
        raise ValueError("An account with this email already exists.")
            
    salt = secrets.token_hex(16)
    pwd_hash = _hash_pwd(password, salt)
    user_id = f"usr_{secrets.token_hex(8)}"
    
    insert_user(user_id, email_clean, name.strip(), pwd_hash, salt)
    token = create_token(user_id)
    
    user_resp = {
        "user_id": user_id,
        "email": email_clean,
        "name": name.strip()
    }
    return user_resp, token

def login_user(email: str, password: str) -> Tuple[Dict[str, Any], str]:
    email_clean = email.strip().lower()
    
    user_row = get_user_by_email(email_clean)
    if not user_row:
        raise ValueError("No account found with this email.")
        
    expected_hash = _hash_pwd(password, user_row["salt"])
    if secrets.compare_digest(expected_hash, user_row["password_hash"]):
        token = create_token(user_row["user_id"])
        user_resp = {
            "user_id": user_row["user_id"],
            "email": user_row["email"],
            "name": user_row["name"]
        }
        return user_resp, token
    else:
        raise ValueError("Incorrect password.")
