"""Helpers that hide personal data (PII) before it reaches logs.

Logs are copied to many places (terminals, log servers, support tickets) and kept for a
long time, so they must not contain full emails or phone numbers. India's DPDP Act 2023
and GDPR both expect personal data to be minimised.
"""


def mask_email(email: str | None) -> str:
    """``asha.rao@example.com`` -> ``a***@example.com``."""
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    return f"{local[:1]}***@{domain}"


def mask_phone(phone: str | None) -> str:
    """``+91 98765 43210`` -> ``******3210`` (keeps only the last 4 digits)."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 4:
        return "***"
    return "*" * 6 + digits[-4:]
