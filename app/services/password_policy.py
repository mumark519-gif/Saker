"""Central password acceptance policy for account credential changes."""

from __future__ import annotations

import re


class PasswordPolicyError(ValueError):
    pass


_COMPROMISED = {
    "123456789012",
    "administrator",
    "changeme123!",
    "letmein12345",
    "password123",
    "password123!",
    "qwerty123456",
    "testpassword",
}


def validate_password(password: str, *, username: str = "", email: str = "") -> None:
    value = str(password)
    folded = value.casefold()
    if len(value) < 12 or len(value) > 256:
        raise PasswordPolicyError("Password must contain between 12 and 256 characters")
    if folded in _COMPROMISED:
        raise PasswordPolicyError("Choose a password that is not commonly compromised")
    if len(set(folded)) < 6 or re.fullmatch(r"(.)\1+", value):
        raise PasswordPolicyError("Choose a less predictable password")
    identifiers = {str(username).casefold().strip(), str(email).casefold().split("@", 1)[0].strip()}
    if any(identifier and len(identifier) >= 4 and identifier in folded for identifier in identifiers):
        raise PasswordPolicyError("Password must not contain your username or email name")
