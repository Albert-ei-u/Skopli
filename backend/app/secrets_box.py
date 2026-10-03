"""Encrypts secrets stored in the database (users' mailbox app passwords).

The key comes from CREDENTIALS_KEY (a Fernet key) in production. For local development a key is
generated once and kept in data/credentials.key. Losing the key means users must reconnect their
mailbox; it does not affect anything else.
"""
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

KEY_FILE = Path(__file__).parent.parent / "data" / "credentials.key"


def _key() -> bytes:
    env_key = os.getenv("CREDENTIALS_KEY", "").strip()
    if env_key:
        return env_key.encode()
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_bytes(Fernet.generate_key())
    return KEY_FILE.read_bytes().strip()


def encrypt(text: str) -> str:
    return Fernet(_key()).encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return Fernet(_key()).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        raise ValueError("Stored mailbox password can't be read (the encryption key changed). Reconnect the mailbox.")
