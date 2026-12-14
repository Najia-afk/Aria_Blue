"""Check applied in code to any text a skill is about to publish outside the machine."""
import ipaddress
import re

_IPV4 = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
_LEAK_PATTERNS = (
    ("credential", re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
        r"|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|moltbook_sk_[A-Za-z0-9_-]{8,})"
    )),
    ("credential", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("credential", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{20,}")),
    ("credential", re.compile(
        r"\b[A-Z][A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD|PASSWD)\s*[=:]\s*[\"']?[^\s\"'<>{}$]{8,}"
    )),
    ("host path", re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+/")),
)


def outbound_leak_reason(text: str) -> str | None:
    """Why this text must not leave the machine, or None when it is clean.

    Public posts are written by a model reading untrusted replies, so the check is
    made in code: credentials, private network addresses, host paths.
    """
    for label, pattern in _LEAK_PATTERNS:
        if pattern.search(text):
            return label
    for candidate in _IPV4.findall(text):
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if address.is_private or address.is_loopback or address.is_link_local:
            return "private network address"
    return None
