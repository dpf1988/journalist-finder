"""
email_finder.py — SMTP-based email pattern guessing and verification.

Generates common email patterns from a journalist's name and publication domain,
then probes the domain's SMTP server to check if each address is accepted.
No email is ever sent — only EHLO/MAIL FROM/RCPT TO commands are issued.
"""

import smtplib
import socket
import time


def find_email(name: str, domain: str) -> dict:
    """
    Generate common email patterns for a journalist and attempt SMTP verification.

    Returns:
        {"email": "first.last@domain.com", "verified": True}
        {"email": "first.last@domain.com", "verified": False}   # SMTP inconclusive
        {"email": None, "verified": False}                       # unusable input
    """
    if not name or not domain:
        return {"email": None, "verified": False}

    parts = name.strip().lower().split()
    if len(parts) < 2:
        return {"email": None, "verified": False}

    first = parts[0]
    last = parts[-1]

    patterns = [
        f"{first}.{last}@{domain}",    # first.last  (most common)
        f"{first[0]}{last}@{domain}",  # flast
        f"{first}{last[0]}@{domain}",  # firstl
        f"{first}@{domain}",           # first
        f"{last}@{domain}",            # last
        f"{first}_{last}@{domain}",    # first_last
        f"{first}-{last}@{domain}",    # first-last
    ]

    mx_host = _get_mx(domain)

    for email in patterns:
        verdict = _smtp_verify(email, mx_host)
        if verdict == "verified":
            return {"email": email, "verified": True}
        time.sleep(1)

    return {"email": patterns[0], "verified": False}


def _get_mx(domain: str) -> str:
    """Return the highest-priority MX hostname for domain, or the domain itself."""
    try:
        import dns.resolver
        records = dns.resolver.resolve(domain, "MX")
        best = min(records, key=lambda r: r.preference)
        return str(best.exchange).rstrip(".")
    except Exception:
        return domain


def _smtp_verify(email: str, mx_host: str) -> str:
    """
    Probe SMTP server to check whether email is accepted.
    Returns "verified", "rejected", or "unknown".
    Does NOT send any email.
    """
    if not mx_host:
        return "unknown"
    try:
        smtp = smtplib.SMTP(timeout=3)
        smtp.connect(mx_host, 25)
        smtp.ehlo("journalist-finder.app")
        smtp.mail("noreply@journalist-finder.app")
        code, _ = smtp.rcpt(email)
        smtp.quit()
        return "verified" if code == 250 else "rejected"
    except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError,
            socket.timeout, TimeoutError, ConnectionRefusedError, OSError):
        return "unknown"
    except Exception:
        return "unknown"
