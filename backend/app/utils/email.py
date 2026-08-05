"""Email normalisation used for the uniqueness key.

Without normalisation, ``alice@gmail.com``, ``Alice@Gmail.com`` and
``al.ice+ref@gmail.com`` are three different accounts - which is exactly the
loophole someone would use to farm referral credits with a single mailbox.

We therefore store two columns: the address the user typed (for display and
future mail delivery) and a normalised form used as the unique index.
"""

# Providers where dots are ignored and "+tag" suffixes route to the same inbox.
_DOT_INSENSITIVE_DOMAINS = {"gmail.com", "googlemail.com"}
_PLUS_ADDRESSING_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "me.com",
    "fastmail.com",
    "protonmail.com",
    "proton.me",
    "yahoo.com",
}


def normalize_email(email: str) -> str:
    """Return the canonical form of an email address.

    Always lowercases and trims. For known providers it additionally strips
    ``+tag`` suffixes and, for Google domains, removes dots from the local part.
    Unknown domains keep their local part untouched because dot-insensitivity is
    a provider-specific behaviour, not an RFC rule.
    """
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return cleaned

    local, _, domain = cleaned.rpartition("@")
    if domain == "googlemail.com":
        domain = "gmail.com"

    if domain in _PLUS_ADDRESSING_DOMAINS:
        local = local.split("+", 1)[0]
    if domain in _DOT_INSENSITIVE_DOMAINS:
        local = local.replace(".", "")

    return f"{local}@{domain}" if local else cleaned
