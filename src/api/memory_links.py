"""The memory graph: which memories belong together, and why.

Every line is a recorded fact or a measured distance: a ticket and the day it was finished, a talk or a
decision and the ticket it names, two exchanges of one chat, the sections of one file, the tickets of
one experiment, and two memories whose vectors are close. A memory with no line is not drawn.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import zip_longest
from typing import Any, Iterable

ON_DAY, ABOUT, SAME_CHAT, HANDED_ON, IN_FILE, IN_EXPERIMENT, SIMILAR = (
    "on_day", "about_ticket", "same_chat", "handed_on", "in_file", "in_experiment", "similar")
HUBS = {IN_FILE: "file", IN_EXPERIMENT: "experiment"}
SIMILAR_AT = 0.88
NEIGHBOURS = 2


def recorded(rows: Iterable[Any]) -> list[dict]:
    """The links the records state between memories, and between a memory and its file or experiment."""
    rows = list(rows)
    meta = {row.id: row.metadata_json or {} for row in rows}
    # A ticket is its own snippet; what its analysis says is a second one, a part that links to it.
    ticket = {meta[r.id]["ticket_id"]: r.id for r in rows
              if r.category == "ticket" and meta[r.id].get("ticket_id") and not meta[r.id].get("part")}
    day = {meta[r.id]["day"]: r.id for r in rows if r.category == "day" and meta[r.id].get("day")}
    chats: dict[str, list] = defaultdict(list)
    for row in sorted(rows, key=lambda r: (r.created_at, str(r.id))):
        if row.category in ("conversation", "delegation") and row.origin_session_id:
            chats[str(row.origin_session_id)].append(row.id)
    links: dict[tuple, str] = {}

    def link(start, end, kind: str) -> None:
        if end is not None and start != end and (end, start) not in links:
            links.setdefault((start, end), kind)

    for row in rows:
        own = meta[row.id]
        for name in own.get("tickets") or []:
            link(row.id, ticket.get(name), ABOUT)
        if own.get("parent_session"):
            link(row.id, next(iter(chats.get(str(own["parent_session"]), [])), None), HANDED_ON)
        for name in own.get("experiments") or []:
            link(row.id, f"experiment:{name}", IN_EXPERIMENT)
        if row.category == "souvenir":
            link(row.id, f"file:{own['file_path']}" if own.get("file_path") else None, IN_FILE)
        elif row.category != "day":
            link(row.id, day.get(str(row.created_at)[:10]), ON_DAY)
    for members in chats.values():
        for before, after in zip(members, members[1:]):
            link(before, after, SAME_CHAT)
    return [{"from": start, "to": end, "type": kind} for (start, end), kind in links.items()]


def choose(rows: Iterable[Any], limit: int) -> list[Any]:
    """The newest memories, in turn from every kind, so that no kind fills the drawing."""
    kinds: dict[str, list] = defaultdict(list)
    for row in sorted(rows, key=lambda r: (r.created_at, str(r.id)), reverse=True):
        kinds[row.category].append(row)
    turns = zip_longest(*(kinds[kind] for kind in sorted(kinds)))
    return [row for turn in turns for row in turn if row is not None][:limit]


def similar(ids: list, vectors: list, known: set, at: float = SIMILAR_AT, neighbours: int = NEIGHBOURS) -> list[dict]:
    """The closest memories of each memory, by the cosine of their vectors."""
    import numpy as np

    if len(ids) < 2:
        return []
    matrix = np.asarray(vectors, dtype=np.float32)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
    closeness = matrix @ matrix.T
    np.fill_diagonal(closeness, -1.0)
    links: dict[tuple, float] = {}
    for row, nearest in enumerate(np.argsort(-closeness, axis=1)[:, :neighbours]):
        for column in nearest:
            value, pair = float(closeness[row, column]), (ids[min(row, column)], ids[max(row, column)])
            if value >= at and pair not in known and pair[::-1] not in known:
                links[pair] = value
    return [{"from": start, "to": end, "type": SIMILAR, "similarity": round(value, 3)} for (start, end), value in links.items()]


def drawing(rows: list[Any], chosen: list[Any], links: list[dict], close: list[dict], iso) -> dict:
    """Nodes, edges and counts of the page. A file or an experiment is drawn when it joins two memories."""
    shown = {row.id for row in chosen}
    members = Counter(link["to"] for link in links if link["type"] in HUBS and link["from"] in shown)
    hubs = {name for name, count in members.items() if count > 1}
    edges = [link for link in [*links, *close] if link["from"] in shown and (link["to"] in shown or link["to"] in hubs)]
    joined = {end for edge in edges for end in (edge["from"], edge["to"])}
    nodes = [{
        "id": str(row.id), "label": (row.summary or "")[:60], "title": row.summary or "", "type": row.category or "general",
        "importance": float(row.importance or 0), "created_at": iso(row.created_at),
    } for row in chosen if row.id in joined]
    for name in sorted(hubs):
        kind, _, value = name.partition(":")
        nodes.append({"id": name, "label": value.rsplit("/", 1)[-1][:60], "title": value, "type": kind,
                      "importance": min(1.0, members[name] / 10), "created_at": None})
    return {
        "nodes": nodes,
        "edges": [{**edge, "id": f"e_{number}", "from": str(edge["from"]), "to": str(edge["to"])} for number, edge in enumerate(edges)],
        "stats": {
            "total_nodes": len(nodes), "total_edges": len(edges),
            "by_type": dict(Counter(node["type"] for node in nodes)), "by_link": dict(Counter(edge["type"] for edge in edges)),
            "memories": len(rows), "selected": len(chosen), "without_link": sum(row.id not in joined for row in chosen),
        },
    }
