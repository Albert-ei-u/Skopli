from contextvars import ContextVar

from app.db import get_all_state, save_all_state, init_db

STATE_FILE = None  # Kept for compatibility with the legacy test harness.

_current_user_id = ContextVar("current_user_id", default="system")

def set_current_user(user_id: str):
    return _current_user_id.set(user_id)

def reset_current_user(token):
    _current_user_id.reset(token)

def current_user_id() -> str:
    return _current_user_id.get()

def load_state(user_id: str = None):
    return get_all_state(user_id or current_user_id())

def save_state(state, user_id: str = None):
    save_all_state(state, user_id or current_user_id())
