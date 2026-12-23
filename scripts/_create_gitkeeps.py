#!/usr/bin/env python3
"""Create .gitkeep files in all canonical aria_memories directories."""
import os

CANONICAL_DIRS = [
    "aria_memories/archive",
    "aria_memories/deep/patterns",
    "aria_memories/drafts",
    "aria_memories/experiments",
    "aria_memories/exports",
    "aria_memories/knowledge",
    "aria_memories/knowledge/consolidations",
    "aria_memories/letters",
    "aria_memories/logs",
    "aria_memories/medium",
    "aria_memories/memory",
    "aria_memories/memory/logs",
    "aria_memories/research",
    "aria_memories/rpg",
    "aria_memories/rpg/campaigns",
    "aria_memories/rpg/characters",
    "aria_memories/rpg/encounters",
    "aria_memories/rpg/sessions",
    "aria_memories/rpg/world",
    "aria_memories/surface",
    "aria_memories/tickets",
]

if __name__ == "__main__":
    created = 0
    for d in CANONICAL_DIRS:
        os.makedirs(d, exist_ok=True)
        gk = os.path.join(d, ".gitkeep")
        if not os.path.exists(gk):
            open(gk, "w").close()
            created += 1
    print(f"Created {created} new .gitkeep files ({len(CANONICAL_DIRS)} dirs total)")
