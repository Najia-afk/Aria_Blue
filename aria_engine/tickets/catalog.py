"""Reader of the ticket catalog, aria_engine/tickets/tickets.yaml (S-221).

Every list and limit of the ticket module is in that file. The functions here answer the
questions the routes and the migration ask of it; they hold no state, kind or word themselves.
"""
from pathlib import Path
from typing import Any

import yaml

CATALOG_PATH = Path(__file__).with_name("tickets.yaml")
OPERATOR_ROLE = "operator"
_read: dict = {"at": None, "catalog": None}


def load_catalog() -> dict[str, Any]:
    """The catalog, read again when the file changed."""
    changed = CATALOG_PATH.stat().st_mtime_ns
    if _read["at"] != changed:
        _read.update(at=changed, catalog=yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {})
    return _read["catalog"]


def limit(name: str) -> int:
    return int(load_catalog()["limits"][name])


def initial_state() -> str:
    return load_catalog()["initial_state"]


def state(name: str) -> dict[str, Any]:
    """The entry of a state; empty for a name the catalog does not know."""
    return load_catalog()["states"].get(name) or {}


def run_state() -> str:
    """The state that only an open run gives a ticket."""
    return next(name for name, entry in load_catalog()["states"].items() if entry.get("entered_by") == "run")


def withdrawn() -> dict[str, str]:
    """Where the ticket of a deleted goal or proposal goes, and the mark its details gain."""
    return load_catalog()["write_through"]["withdrawn"]


def _words(kind: str) -> dict[str, Any]:
    catalog = load_catalog()
    return catalog["status_words"][catalog["kinds"][kind]["status_words"]]


def status_of_state(kind: str, state_name: str) -> str | None:
    """The word the `status` column holds for a state; None where the state has no word of its own."""
    return _words(kind)["of_state"].get(state_name)


def state_of_status(kind: str, status: str | None, board_column: str | None = None) -> tuple[str, str | None]:
    """(state, block kind) that a stored status word stands for. A word the catalog lacks is the initial state.

    An open ticket in a held board column is in that column's state, as the goal routes treat it.
    """
    words = _words(kind)
    found = [*words["to_state"].get(status, [initial_state()]), None][:2]
    held = (words.get("held_columns") or {}).get(board_column)
    if held and state(found[0]).get("open"):
        found = [*held, None][:2]
    return found[0], found[1]


def kinds_worded_as(kind: str) -> list[str]:
    """The kinds whose `status` words are those of ``kind``: for a goal, every kind of work the goal list holds."""
    kinds = load_catalog()["kinds"]
    return [name for name, entry in kinds.items() if entry["status_words"] == kinds[kind]["status_words"]]


def word_read(kind: str, status: str | None, board_column: str | None = None) -> str | None:
    """The word of the state that a stored status and board column stand for. States that share a word are one here."""
    return status_of_state(kind, state_of_status(kind, status, board_column)[0])


def column_for(kind: str, word: str | None, board_column: str | None) -> str | None:
    """The board column of a word: the one the ticket is in when it fits, else the first that does."""
    fits = (_words(kind).get("columns") or {}).get(word) or [board_column]
    return board_column if board_column in fits else fits[0]


def _operator_releases(state_name: str, block_kind: str | None) -> bool:
    """Whether only the operator takes a ticket out of this state: a block of an operator-only kind."""
    blocked = state(state_name).get("needs") == "block_kind"
    return blocked and block_kind in load_catalog()["operator_only"]["leaving_block"]


def moves_for(kind: str, state_name: str, block_kind: str | None, role: str) -> list[str]:
    """The states a caller of ``role`` may move a ticket of ``kind`` to from where it is."""
    catalog = load_catalog()
    moves = list(catalog["transitions"].get(state_name, []))
    if role == OPERATOR_ROLE:
        return moves
    if _operator_releases(state_name, block_kind):
        return []
    own = catalog["kinds"][kind].get("agent_transitions")
    return moves if own is None else [move for move in moves if move in own.get(state_name, [])]


def may_claim(kind: str, state_name: str, role: str) -> bool:
    """Whether a caller of ``role`` may open a run on a ticket of ``kind`` in this state."""
    own = load_catalog()["kinds"][kind].get("agent_transitions")
    allowed = role == OPERATOR_ROLE or own is None or state_name in own
    return bool(state(state_name).get("claimable")) and allowed


def problems() -> list[str]:
    """What the catalog names without declaring it; empty when it is consistent."""
    catalog, found = load_catalog(), []
    states, kinds, blocks = set(catalog["states"]), set(catalog["kinds"]), set(catalog["block_kinds"])

    def known(where: str, names, among: set) -> None:
        found.extend(f"{where}: unknown name {name!r}" for name in names if name not in among)

    def a_state(where: str, pair) -> None:
        known(where, pair[:1], states)
        known(where, pair[1:], blocks)

    known("initial_state", [catalog["initial_state"]], states)
    known("transitions", states, set(catalog["transitions"]))
    for name, moves in catalog["transitions"].items():
        known(f"transitions.{name}", [name, *moves], states)
    known("operator_only.leaving_block", catalog["operator_only"]["leaving_block"], blocks)
    for name, outcome in catalog["run_outcomes"].items():
        known(f"run_outcomes.{name}", [outcome["state"]], states)
    for name, words in catalog["status_words"].items():
        known(f"status_words.{name}.of_state", words["of_state"], states)
        for word, pair in {**words["to_state"], **(words.get("held_columns") or {})}.items():
            a_state(f"status_words.{name}.{word}", pair)
        known(f"status_words.{name}.columns", words.get("columns") or {}, set(words["to_state"]))
    for name, kind in catalog["kinds"].items():
        known(f"kinds.{name}.status_words", [kind["status_words"]], set(catalog["status_words"]))
        for from_state, moves in (kind.get("agent_transitions") or {}).items():
            known(f"kinds.{name}.agent_transitions", [from_state, *moves], states)
    known("default_kind", [catalog["default_kind"]], kinds)
    known("origins", [origin["kind"] for origin in catalog["origins"].values() if origin.get("kind")], kinds)
    known("write_through.withdrawn.state", [catalog["write_through"]["withdrawn"]["state"]], states)
    known("marks.legacy_verified", [catalog["marks"]["legacy_verified"]], set(catalog["marks"]["verified"]["values"]))
    proofs, values = set(catalog["proofs"]), set(catalog["marks"]["verified"]["values"])
    known("marks", [catalog["marks"]["check_passed"], catalog["marks"]["check_failed"]], values)
    known("proofs.unproven", [proof["unproven"] for proof in catalog["proofs"].values() if proof.get("unproven")], values)
    known("kinds.evidence", [kind["evidence"] for kind in catalog["kinds"].values() if kind.get("evidence")], proofs)
    for name, check in catalog["checks"].items():
        known(f"checks.{name}.proves", [check["proves"]], proofs)
        known(f"checks.{name}.params", [param["type"] for param in (check.get("params") or {}).values()],
              set(catalog["check_param_types"]))
    known("deliverable_gate.check", [catalog["deliverable_gate"]["check"]], set(catalog["checks"]))
    sides = set(catalog["disagreement"]["right"])
    known("disagreement.mark_withdrawn", [catalog["disagreement"]["mark_withdrawn"]], sides)
    for name, mode in catalog["close_modes"].items():
        known(f"close_modes.{name}.roles", mode.get("roles", []), set(catalog["roles"]))
        known(f"close_modes.{name}.needs_proof", [mode["needs_proof"]] if mode.get("needs_proof") else [], proofs)
        known(f"close_modes.{name}.settles_for", [mode["settles_for"]] if mode.get("settles_for") else [], sides)
    known("default_close_mode", [catalog["default_close_mode"]], set(catalog["close_modes"]))
    known("similar.states", catalog["similar"]["states"], states)
    known("register.on_states", catalog["register"]["on_states"], states)
    known("triage.waiting", [entry["state"] for entry in catalog["triage"]["waiting"]], states)
    known("check_kind_proposal.kind", [catalog["check_kind_proposal"]["kind"]], kinds)
    if sum(entry.get("entered_by") == "run" for entry in catalog["states"].values()) != 1:
        found.append("states: exactly one state is entered by a run")
    return found
