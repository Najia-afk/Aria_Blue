"""Offline synthetic retrieval baseline, not an adapter for real stores."""
import hashlib
import json
import re
from dataclasses import dataclass, replace

SourceKey = tuple[str, str, str, str]
SUPPORTED_KINDS = frozenset({"conversation", "souvenir", "goal", "ticket", "lesson", "knowledge", "event", "sentiment"})


@dataclass(frozen=True)
class Link:
    target: SourceKey
    relation: str
    inferred: bool | None


@dataclass(frozen=True)
class Source:
    kind: str
    source_id: str
    revision: str
    owner: str
    sensitivity: str
    text: str
    current: bool = True
    deleted: bool = False
    recorded_at: str | None = None
    links: tuple[Link, ...] = ()
    proven_source: SourceKey | None = None
    archived: bool = False
    evidence_status: str = "unknown"
    method: str | None = None

    @property
    def key(self) -> SourceKey:
        return (self.kind, self.source_id, self.revision, self.owner)


def simulate_archive(sources: list[Source], key: SourceKey) -> list[Source]:
    """Mark one synthetic source archived without deleting its copies."""
    if sum(source.key == key for source in sources) != 1:
        raise ValueError("the synthetic source must be unique")
    return [replace(source, archived=True) if source.key == key else source for source in sources]


def simulate_delete(sources: list[Source], key: SourceKey) -> list[Source]:
    """Remove a synthetic source and explicitly linked synthetic copies or sentiment."""
    if sum(source.key == key for source in sources) != 1:
        raise ValueError("the synthetic source must be unique")
    return [
        source for source in sources
        if source.key != key
        and not (source.kind in {"copy", "sentiment"} and source.proven_source == key)
    ]


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def evidence_span_recall(rows: list[dict], expected: list[dict]) -> float:
    """Fraction of annotated spans covered, within one caller's synthetic owner scope."""
    if not expected:
        raise ValueError("expected evidence must not be empty")
    if any(item["start"] < 0 or item["start"] >= item["end"] for item in expected):
        raise ValueError("expected evidence spans must be nonempty and nonnegative")
    fields = ("kind", "source_id", "revision")
    return sum(
        any(
            all(row[field] == item[field] for field in fields)
            and row["start"] <= item["start"] and row["end"] >= item["end"]
            for row in rows
        )
        for item in expected
    ) / len(expected)


def search(
    sources: list[Source], query: str, *, owner: str,
    readable_classes: set[str], limit: int = 5, chunk_size: int = 256,
    match_kinds: set[str] | None = None,
) -> list[dict]:
    """Search fixture word substrings; chunks may exceed the target to preserve words.

    Offsets use Python code points. IDs include the owner but do not disclose it directly;
    they are not authorization tokens, and source fields are local to the supplied owner.
    """
    if limit < 1 or chunk_size < 1:
        raise ValueError("limit and chunk_size must be positive")
    visible = [
        source for source in sources
        if source.owner == owner and source.sensitivity in readable_classes and not source.deleted and source.current
    ]
    visible_keys = {source.key for source in visible}
    if len(visible_keys) != len(visible):
        raise ValueError("duplicate eligible synthetic source identity")
    words = _words(query)
    if not words:
        return []
    results = []
    for source in visible:
        if match_kinds is not None and source.kind not in match_kinds:
            continue
        links = [
            {"kind": link.target[0], "source_id": link.target[1], "revision": link.target[2],
             "relation": link.relation, "inferred": link.inferred}
            for link in source.links if link.target in visible_keys
        ]
        start = 0
        while start < len(source.text):
            end = min(start + chunk_size, len(source.text))
            while (
                end < len(source.text)
                and re.match(r"\w", source.text[end - 1])
                and re.match(r"\w", source.text[end])
            ):
                end += 1
            quote = source.text[start:end]
            folded_quote = quote.casefold()
            overlap = sum(word in folded_quote for word in words)
            if overlap:
                identity = json.dumps([*source.key, start, end], ensure_ascii=False, separators=(",", ":"))
                results.append({
                    "id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
                    "kind": source.kind, "source_id": source.source_id, "revision": source.revision,
                    "start": start, "end": end, "quote": quote, "recorded_at": source.recorded_at,
                    "scope": source.sensitivity, "evidence_status": source.evidence_status, "method": source.method,
                    "archived": source.archived, "links": links, "score": overlap / len(words),
                })
            start = end
    return sorted(
        results, key=lambda row: (-row["score"], row["kind"], row["source_id"], row["revision"], row["start"]),
    )[:limit]


def search_report(
    sources: list[Source], query: str, *, owner: str, readable_classes: set[str],
    requested_kinds: set[str], limit: int = 5,
) -> dict:
    """Report unsupported synthetic kinds separately from a successful empty search."""
    if limit < 1:
        raise ValueError("limit must be positive")
    unsupported = sorted(requested_kinds - SUPPORTED_KINDS)
    results = search(
        sources, query, owner=owner, readable_classes=readable_classes, limit=limit + 1,
        match_kinds=requested_kinds & SUPPORTED_KINDS,
    )
    return {
        "results": results[:limit], "not_searched": unsupported,
        "incomplete": bool(unsupported), "truncated": len(results) > limit,
        "coverage": "synthetic fixtures only",
    }
