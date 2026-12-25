"""Aria's workspace catalog: the one loader of workspace.yaml.

Categories, protected files, source roots, limits and periods of her workspace are written
once, in workspace.yaml beside this module. The artifact and source routes, the workspace
search, the brain's MemoryManager and the api_client defaults read them here, and
GET /workspace/config serves the same document to the dashboard and to tools.

The catalog is checked when it is loaded: a wrong entry stops the reader at start with the
key that is wrong, instead of changing every reader at once.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from aria_models.loader import _load_yaml_or_json

CATALOG_PATH = Path(__file__).resolve().parent / "workspace.yaml"

SORTS = ("name", "newest")
_NAME_RE = re.compile(r"[a-z0-9_]+")
_PATH_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*")
_LIFETIME_RE = re.compile(r"forever|heartbeat|[1-9][0-9]*[hd]")

# Every number a reader takes from the catalog; each must be greater than zero.
_NUMBERS = (
    "artifacts.listing.route.limit", "artifacts.listing.tool.limit",
    "artifacts.read.default_lines", "artifacts.read.max_lines", "artifacts.read.max_chars",
    "artifacts.receipt.head_lines", "artifacts.receipt.head_chars",
    "artifacts.history.max_file_bytes", "artifacts.history.default_entries", "artifacts.history.max_entries",
    "artifacts.history.diff_chars", "artifacts.history.seconds",
    "source.max_path_chars", "source.tree.max_entries", "source.tree.max_scan",
    "source.read.default_lines", "source.read.max_lines", "source.read.max_file_bytes",
    "source.read.max_line_chars", "source.read.max_content_chars",
    "search.default_limit", "search.max_limit", "search.matches_per_file", "search.context_lines",
    "search.snippet_chars", "search.max_chars", "search.max_query_chars", "search.max_file_bytes",
    "search.seconds",
    "request_log.days", "request_log.prune_seconds", "request_log.batch", "request_log.queue",
    "request_log.flush_seconds", "request_log.tables_per_row", "request_log.read.default_minutes",
    "request_log.read.max_minutes", "request_log.read.default_limit", "request_log.read.max_limit",
    "request_log.read.max_groups",
    "retention.sessions.interactive_days", "retention.sessions.cron_days",
    "retention.sessions.swarm_days", "retention.sessions.subagent_hours",
    "retention.sessions.ghost_minutes", "retention.sessions.stale_interval_seconds",
    "retention.sessions.ghost_interval_seconds", "retention.sessions.cron_interval_seconds",
    "retention.chat_attachments.orphan_seconds", "retention.chat_attachments.sweep_seconds",
    "chat_attachments.max_file_bytes", "chat_attachments.max_send_bytes",
    "chat_attachments.max_files", "chat_attachments.max_image_pixels",
    "chat_attachments.max_pdf_pages", "chat_attachments.max_text_chars",
    "chat_attachments.ocr_page_timeout_seconds", "chat_attachments.parse_timeout_seconds",
    "chat_attachments.parse_cpu_seconds", "chat_attachments.parse_memory_bytes", "chat_attachments.max_parsers",
    "retention.memories.working_memory_checkpoint_hours",
    "retention.files.batch", "retention.files.archived_working_days",
    "artifacts.results.default_limit", "artifacts.results.max_limit",
    "retention.request_log.days", "retention.backups.local_keep_days",
    "retention.backups.destination_keep_days", "retention.backups.old_after_hours",
    "digests.review.default_hours", "digests.review.max_hours", "digests.review.rows",
    "digests.review.text_chars", "digests.brief.feedback_posts", "digests.brief.feedback_chars",
    "digests.brief.published_posts", "digests.brief.activities", "digests.brief.text_chars",
    "lessons.derive.default_days", "lessons.derive.max_days", "lessons.derive.min_events",
    "lessons.derive.max_events", "lessons.derive.event_ids", "lessons.derive.max_lessons",
)


def _at(catalog: dict[str, Any], dotted: str) -> Any:
    node: Any = catalog
    for key in dotted.split("."):
        if not isinstance(node, dict) or key not in node:
            raise ValueError(f"workspace.yaml: '{dotted}' is missing")
        node = node[key]
    return node


def _check_paths(catalog: dict[str, Any], dotted: str) -> None:
    paths = _at(catalog, dotted)
    if not isinstance(paths, list) or not paths:
        raise ValueError(f"workspace.yaml: '{dotted}' must be a list with at least one path")
    for path in paths:
        if not isinstance(path, str) or not _PATH_RE.fullmatch(path) or ".." in path.split("/"):
            raise ValueError(f"workspace.yaml: '{dotted}' holds {path!r}, which is not a plain relative path")


def check_workspace(catalog: dict[str, Any]) -> dict[str, Any]:
    """Return ``catalog`` when every key a reader uses is there and well formed; else ValueError."""
    categories = _at(catalog, "artifacts.categories")
    if not isinstance(categories, dict) or not categories:
        raise ValueError("workspace.yaml: 'artifacts.categories' must name at least one category")
    for name, entry in categories.items():
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            raise ValueError(f"workspace.yaml: category {name!r} must be lower-case letters, digits or '_'")
        lifetime = entry.get("lifetime") if isinstance(entry, dict) else None
        if not isinstance(lifetime, str) or not _LIFETIME_RE.fullmatch(lifetime):
            raise ValueError(
                f"workspace.yaml: 'artifacts.categories.{name}.lifetime' must be forever, heartbeat, "
                "or a count of hours or days such as 24h or 30d"
            )
    _check_paths(catalog, "artifacts.protected")
    _check_paths(catalog, "source.roots")
    for listing in ("artifacts.listing.route.sort", "artifacts.listing.tool.sort"):
        if _at(catalog, listing) not in SORTS:
            raise ValueError(f"workspace.yaml: '{listing}' must be one of {', '.join(SORTS)}")
    for dotted in _NUMBERS:
        number = _at(catalog, dotted)
        if isinstance(number, bool) or not isinstance(number, (int, float)) or number <= 0:
            raise ValueError(f"workspace.yaml: '{dotted}' must be a number greater than zero")
    dotted = "retention.memories.working_memory_prune_interval_seconds"
    interval = _at(catalog, dotted)
    if isinstance(interval, bool) or not isinstance(interval, int) or interval < 0:
        raise ValueError(f"workspace.yaml: '{dotted}' must be a non-negative integer")
    for dotted in (
        "retention.memories.semantic",
        "retention.runs.lifetime",
        "retention.tickets.lifetime",
    ):
        lifetime = _at(catalog, dotted)
        if lifetime != "forever":
            raise ValueError(f"workspace.yaml: '{dotted}' must be 'forever'")
    for key in ("similarity_fraction", "daily_decay", "minimum_decay"):
        dotted = f"semantic_weighting.{key}"
        number = _at(catalog, dotted)
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not 0 <= number <= 1:
            raise ValueError(f"workspace.yaml: '{dotted}' must be a number between zero and one")
        if key == "daily_decay" and number == 0:
            raise ValueError(f"workspace.yaml: '{dotted}' must be greater than zero")
    _check_memory_scope(catalog)
    _check_files(catalog)
    _check_reading(catalog)
    return catalog


def _check_globs(dotted: str, patterns: Any) -> None:
    if not isinstance(patterns, list) or not patterns or not all(
            isinstance(glob, str) and glob and not glob.startswith("/") and ".." not in glob.split("/")
            for glob in patterns):
        raise ValueError(f"workspace.yaml: '{dotted}' must list patterns below the storage root")


def _check_files(catalog: dict[str, Any]) -> None:
    """The clean-up removes by these patterns: each kind names one folder first, never the whole store."""
    _check_globs("artifacts.kept", _at(catalog, "artifacts.kept"))
    kinds = _at(catalog, "retention.files.kinds")
    if not isinstance(kinds, dict) or not kinds:
        raise ValueError("workspace.yaml: 'retention.files.kinds' must name at least one kind")
    folders = _at(catalog, "artifacts.categories")
    for name, kind in kinds.items():
        dotted = f"retention.files.kinds.{name}"
        days, patterns = _at(catalog, f"{dotted}.days"), _at(catalog, f"{dotted}.patterns")
        if isinstance(days, bool) or not isinstance(days, int) or days < 1:
            raise ValueError(f"workspace.yaml: '{dotted}.days' must be a whole number of days")
        _check_globs(f"{dotted}.patterns", patterns)
        if any(glob.split("/")[0] not in folders or glob.endswith(("/**", "/*")) for glob in patterns):
            raise ValueError(f"workspace.yaml: '{dotted}.patterns' must begin with a category and name its files")
    documents = _at(catalog, "artifacts.results.documents")
    _check_globs("artifacts.results.documents", [entry.get("pattern") for entry in documents])


def _check_reading(catalog: dict[str, Any]) -> None:
    """The page Soul & Identity: every kind stands in a declared group and every pattern begins below a root."""
    groups = _at(catalog, "reading.groups")
    keys = [group.get("key") for group in groups]
    if len(set(keys)) != len(keys) or any(
            not _NAME_RE.fullmatch(str(group.get("key"))) or not group.get("label") or group.get("sort") not in ("newest", "declared")
            for group in groups):
        raise ValueError("workspace.yaml: each of 'reading.groups' needs its own key, a label and sort: newest or declared")
    _check_globs("reading.never", _at(catalog, "reading.never"))
    for entry in _at(catalog, "reading.kinds"):
        _check_globs(f"reading.kinds.{entry.get('kind')}", entry.get("patterns"))
        if entry.get("group") not in keys or not entry.get("label"):
            raise ValueError(f"workspace.yaml: 'reading.kinds.{entry.get('kind')}' needs a label and a group of 'reading.groups'")
        if any(glob.startswith("*") for glob in entry["patterns"]):
            raise ValueError(f"workspace.yaml: 'reading.kinds.{entry.get('kind')}' must begin each pattern with a root")
    for group in groups:
        kinds = {entry["kind"] for entry in _at(catalog, "reading.kinds") if entry["group"] == group["key"]}
        if group.get("sections") is not None and set(group["sections"]) != kinds:
            raise ValueError(f"workspace.yaml: 'reading.groups.{group['key']}.sections' must name each of its kinds: {', '.join(sorted(kinds))}")


def _check_memory_scope(catalog: dict[str, Any]) -> None:
    """S-175: the classes are plain names (they become column defaults) and every class named is one of them."""
    classes = _at(catalog, "memory_scope.classes")
    if not isinstance(classes, list) or not classes or not all(
            isinstance(name, str) and _NAME_RE.fullmatch(name) for name in classes):
        raise ValueError("workspace.yaml: 'memory_scope.classes' must list lower-case names")
    owner = _at(catalog, "memory_scope.default_owner")
    if not isinstance(owner, str) or not _NAME_RE.fullmatch(owner):
        raise ValueError("workspace.yaml: 'memory_scope.default_owner' must be a lower-case name")
    readers = _at(catalog, "memory_scope.readers")
    if not isinstance(readers, dict) or "public_post" not in readers:
        raise ValueError("workspace.yaml: 'memory_scope.readers' must name public_post")
    named = [_at(catalog, "memory_scope.default_class"), _at(catalog, "memory_scope.owner_chat_class")]
    named += _at(catalog, "memory_scope.refused_at_write")
    named += [name for received in readers.values() for name in received]
    named.append(_at(catalog, "memory_scope.direction.class"))
    unknown = sorted({str(name) for name in named} - set(classes))
    if unknown:
        raise ValueError(f"workspace.yaml: 'memory_scope' names a class that is not one: {', '.join(unknown)}")
    if not isinstance(_at(catalog, "memory_scope.owner_chat_session_types"), list):
        raise ValueError("workspace.yaml: 'memory_scope.owner_chat_session_types' must be a list")


@lru_cache(maxsize=1)
def load_workspace() -> dict[str, Any]:
    """The checked catalog. Read once per process: a change needs a restart."""
    return check_workspace(_load_yaml_or_json(CATALOG_PATH))


def value(*keys: str) -> Any:
    """One entry of the catalog, e.g. ``value("source", "read", "max_lines")``."""
    return _at(load_workspace(), ".".join(keys))


def categories() -> tuple[str, ...]:
    """Names of the categories a write may name, sorted."""
    return tuple(sorted(value("artifacts", "categories")))


def retention() -> dict[str, Any]:
    """The checked retention policy, in one place for session, memory and backup loops."""
    return dict(load_workspace().get("retention") or {})
