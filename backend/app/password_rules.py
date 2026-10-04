"""Password requirements, shared by sign-up and password reset (the frontend shows the same checklist).

Follows current guidance (NIST SP 800-63B): length matters most, block common and personal passwords,
avoid arbitrary symbol rules. We also ask for at least one letter and one number.
"""
import re
from typing import Optional

MIN_LENGTH = 12

# Frequently used passwords (and their obvious variants) that meet the length rule but are guessed first.
COMMON = {
    "password1234", "password12345", "password123456", "passw0rd1234", "p@ssword1234", "p@ssw0rd1234",
    "123456789012", "1234567890ab", "qwerty123456", "qwertyuiop12", "qwertyuiop123", "1q2w3e4r5t6y",
    "abc123456789", "abcdef123456", "iloveyou1234", "letmein12345", "welcome12345", "welcome123456",
    "admin1234567", "administrator1", "football1234", "baseball1234", "sunshine1234", "princess1234",
    "monkey123456", "dragon123456", "master123456", "superman1234", "trustno12345", "changeme1234",
    "123qweasdzxc", "1qaz2wsx3edc", "zaq12wsxcde3", "asdfghjkl123", "password2024", "password2025",
    "password2026", "skopli123456", "skoplipassword",
}


# Words that make a password guessable however they're decorated with numbers or symbols.
BASE_WORDS = {"password", "passwd", "qwerty", "qwertyuiop", "letmein", "welcome", "iloveyou", "admin", "administrator",
              "abc", "abcdef", "monkey", "dragon", "master", "superman", "football", "baseball", "sunshine", "princess",
              "trustno", "changeme", "secret", "login", "skopli", "asdfghjkl", "zxcvbnm", "qazwsx"}
LEET = str.maketrans({"@": "a", "4": "a", "0": "o", "$": "s", "5": "s", "3": "e", "1": "i", "!": "i", "7": "t"})


def problem(password: str, email: str = "", name: str = "") -> Optional[str]:
    """Return a message describing the first unmet requirement, or None if the password is acceptable."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Include at least one letter and one number."
    lowered = password.lower()
    simplified = re.sub(r"[^a-z0-9]", "", lowered)
    stem = re.sub(r"[\W\d_]+$", "", lowered)                       # "p@ssw0rd-1234" -> "p@ssw0rd"
    letters_only = re.sub(r"[^a-z]", "", stem.translate(LEET))       # "p@ssw0rd" -> "password"
    letters_kept = re.sub(r"[^a-z]", "", lowered)                  # "Password2026!" -> "password"
    if (lowered in COMMON or simplified in COMMON or len(set(lowered)) <= 3
            or letters_kept in BASE_WORDS or letters_only in BASE_WORDS):
        return "That password is too common or easy to guess. Try a short sentence instead."
    personal = [email.split("@")[0].lower()] if email else []
    personal += [part.lower() for part in re.split(r"\s+", name or "") if len(part) >= 3]
    if any(len(p) >= 3 and p in lowered for p in personal):
        return "Don't include your name or email in your password."
    return None
