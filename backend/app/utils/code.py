"""Referral code generation.

Codes are the public identifier of an inviter, so they must be:

* **unguessable** - not derived from a sequential id, otherwise anyone could
  enumerate users or estimate the size of the user base;
* **human-transcribable** - shareable over chat or read out loud, so visually
  ambiguous glyphs (0/O, 1/I/l) are excluded from the alphabet entirely;
* **short** - it lives inside a URL that people paste around.

An 8-character code over a 31-symbol alphabet yields 31**8 ~= 8.5e11
possibilities, which keeps collisions negligible while remaining brute-force
resistant for a system of this size.
"""

import secrets

# Crockford-style alphabet: no 0/O, no 1/I/L to avoid transcription mistakes.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def generate_referral_code(length: int = 8) -> str:
    """Return a cryptographically random referral code."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def normalize_referral_code(raw: str) -> str:
    """Canonicalise a user-supplied code before lookup.

    Because the alphabet contains no ambiguous glyphs, normalisation is just a
    case fold plus removal of separators people tend to add when copying
    ("abc1-23 " -> "ABC123").
    """
    return raw.strip().upper().replace("-", "").replace(" ", "")
