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
_REDACTED = "[redacted]"
_PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL
)
_URL_USERINFO = re.compile(r"(?<=://)[^/\s@]+(?=@)")
_URL_KEY_PARAM = re.compile(r"(?i)([?&](?:api[_-]?key|key|token|access_token)=)[^&\s\"']+")


def redact_secrets(text: str | None) -> str | None:
    """Text someone else wrote (a provider's error, a model id) as it may be stored or shown.

    The credential shapes of the outbound check, a private-key block and credentials in a URL
    become [redacted]; the rest of the text is kept.
    """
    if not text:
        return text
    text = _PRIVATE_KEY_BLOCK.sub(_REDACTED, text)
    for label, pattern in _LEAK_PATTERNS:
        if label == "credential":
            text = pattern.sub(_REDACTED, text)
    text = _URL_USERINFO.sub(_REDACTED, text)
    return _URL_KEY_PARAM.sub(lambda found: found.group(1) + _REDACTED, text)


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


# ── A publishing tool sends the writer's stored draft, never the caller's words ──

LIST_TOOL = "social__social_list"
REFUSE_TOOL = "moltbook__refuse_draft"
NOTHING_SENT = "Send nothing for it and say so in the report."
UNSENT_ARGUMENTS_NOTE = (
    "Sent the writer's draft as stored. Arguments other than draft_id and allow_link are never sent."
)
UNRECORDED_NOTE = (
    "It is out, but its record could not be stored (api_synced false), so the draft still looks unsent. "
    "Do not send this draft again; say so in the report."
)


async def draft_to_send(api, draft_id: str | None, platform: str) -> tuple:
    """What a publishing tool sends: the stored values of the writer's draft, or the refusal to return.

    Public text is written by one agent and sent by another. The tool passes the draft's id,
    the API decides (src/api/social_drafts.py) and answers with the draft's own text, title,
    link, community and target. Nothing the caller passed to the tool is sent.
    Returns ``(values, None)`` or ``(None, SkillResult)``.
    """
    from urllib.parse import quote

    from aria_skills.base import SkillResult

    draft_id = str(draft_id or "").strip()
    if not draft_id:
        return None, SkillResult.fail(
            f"Not sent: draft_id is required, this tool sends only a draft the writer saved. Next step: take the id "
            f'from {LIST_TOOL}({{"platform": "{platform}"}}) and pass it as draft_id. If the list is empty, send '
            "nothing and say so in the report: the writer writes the draft, you never do."
        )
    if api is None:
        return None, SkillResult.fail(f"Not sent: the API that holds the drafts is not reachable. Next step: {NOTHING_SENT}")
    result = await api.get(f"/social/{quote(draft_id, safe='')}/publishable", params={"platform": platform})
    answer = result.data if result.success and isinstance(result.data, dict) else {}
    if answer.get("publishable") is True and isinstance(answer.get("send"), dict):
        return answer["send"], None
    reason = answer.get("reason") or "the draft could not be checked"
    return None, SkillResult.fail(f"Not sent: {reason}. Next step: {answer.get('next_step') or NOTHING_SENT}")


def leak_refusal(leak: str, draft_id: str):
    """The refusal for a draft the leak check stopped: the editor returns it to the writer."""
    from aria_skills.base import SkillResult

    return SkillResult.fail(
        f"Not sent: the draft contains a {leak}. Next step: record it with "
        f'{REFUSE_TOOL}({{"draft_id": "{draft_id}", "check": "private_detail"}}); the writer may then redo it once today.'
    )


def sent_answer(data: dict, recorded: bool, unsent: tuple = ()) -> dict:
    """What a publishing tool answers once the platform accepted the draft: whether the
    record was stored, and that arguments other than the draft's id were not sent."""
    notes = [UNSENT_ARGUMENTS_NOTE] if any(value is not None for value in unsent) else []
    if not recorded:
        notes.append(UNRECORDED_NOTE)
    answer = {**data, "published": True, "api_synced": recorded}
    return {**answer, "note": " ".join(notes)} if notes else answer
