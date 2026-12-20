"""Instance-specific creator/operator profile.

The repository keeps Najia as the default familiar creator. Adopters can override
the profile with environment variables in stacks/brain/.env.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class OperatorProfile:
    creator_name: str = "Najia"
    creator_pronouns: str = "He"
    operator_name: str = "Najia"
    operator_pronouns: str = "He"
    timezone: str = "Europe/Paris"
    languages: str = "English, French"
    style: str = "Concise, technical, code over prose"
    stack: str = "Python, TypeScript, Docker, PostgreSQL"
    projects: str = "Aria"
    workstation: str = "Mac host"
    channel: str = "VSCode Copilot Chat"


def load_operator_profile() -> OperatorProfile:
    creator_name = os.getenv("ARIA_CREATOR_NAME", "Najia").strip() or "Najia"
    creator_pronouns = os.getenv("ARIA_CREATOR_PRONOUNS", "He").strip() or "He"
    operator_name = os.getenv("ARIA_OPERATOR_NAME", creator_name).strip() or creator_name
    operator_pronouns = os.getenv("ARIA_OPERATOR_PRONOUNS", creator_pronouns).strip() or creator_pronouns
    return OperatorProfile(
        creator_name=creator_name,
        creator_pronouns=creator_pronouns,
        operator_name=operator_name,
        operator_pronouns=operator_pronouns,
        timezone=os.getenv("ARIA_OPERATOR_TIMEZONE", "Europe/Paris").strip() or "Europe/Paris",
        languages=os.getenv("ARIA_OPERATOR_LANGUAGES", "English, French").strip() or "English, French",
        style=os.getenv("ARIA_OPERATOR_STYLE", "Concise, technical, code over prose").strip()
        or "Concise, technical, code over prose",
        stack=os.getenv("ARIA_OPERATOR_STACK", "Python, TypeScript, Docker, PostgreSQL").strip()
        or "Python, TypeScript, Docker, PostgreSQL",
        projects=os.getenv("ARIA_OPERATOR_PROJECTS", "Aria").strip() or "Aria",
        workstation=os.getenv("ARIA_OPERATOR_WORKSTATION", "Mac host").strip() or "Mac host",
        channel=os.getenv("ARIA_OPERATOR_CHANNEL", "VSCode Copilot Chat").strip()
        or "VSCode Copilot Chat",
    )


def render_operator_profile(text: str, profile: OperatorProfile | None = None) -> str:
    """Replace profile placeholders without changing mind-file structure."""
    held = profile or load_operator_profile()
    values = {
        "{{ creator.name }}": held.creator_name,
        "{{ creator.pronouns }}": held.creator_pronouns,
        "{{ creator.name_lower }}": held.creator_name.lower(),
        "{{ operator.name }}": held.operator_name,
        "{{ operator.pronouns }}": held.operator_pronouns,
        "{{ operator.name_lower }}": held.operator_name.lower(),
        "{{ operator.timezone }}": held.timezone,
        "{{ operator.languages }}": held.languages,
        "{{ operator.style }}": held.style,
        "{{ operator.stack }}": held.stack,
        "{{ operator.projects }}": held.projects,
        "{{ operator.workstation }}": held.workstation,
        "{{ operator.channel }}": held.channel,
    }
    for key, value in values.items():
        text = text.replace(key, value)
    return text
