#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

SEED_DIR="$REPO_ROOT/stacks/brain/identity_seed.default"
TARGET_DIR="$REPO_ROOT/aria_memories/memory"
FORCE=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [--force] [--seed-dir <path>] [--target-dir <path>]

Seeds clone-safe identity files into aria_memories/memory.
Default behavior only creates missing files.

Options:
  --force              Overwrite existing target files
  --seed-dir <path>    Alternate seed directory
  --target-dir <path>  Alternate target directory
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --force)
      FORCE=true
      shift
      ;;
    --seed-dir)
      SEED_DIR="$2"
      shift 2
      ;;
    --target-dir)
      TARGET_DIR="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

FILES=(
  "identity_aria_v1.md"
  "identity_najia_v1.md"
  "identity_index.md"
)

if [[ ! -d "$SEED_DIR" ]]; then
  echo "Seed directory not found: $SEED_DIR" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"

seeded=0
skipped=0

for file_name in "${FILES[@]}"; do
  src="$SEED_DIR/$file_name"
  dst="$TARGET_DIR/$file_name"

  if [[ ! -f "$src" ]]; then
    echo "Missing seed file: $src" >&2
    exit 1
  fi

  if [[ -f "$dst" && "$FORCE" != "true" ]]; then
    skipped=$((skipped + 1))
    echo "Skipped existing: $dst"
    continue
  fi

  python3 - "$src" "$dst" <<'PY'
import os
import sys
from pathlib import Path

creator = os.environ.get("ARIA_CREATOR_NAME", "Najia").strip() or "Najia"
operator = os.environ.get("ARIA_OPERATOR_NAME", creator).strip() or creator
values = {
    "{{ creator.name }}": creator,
    "{{ creator.pronouns }}": os.environ.get("ARIA_CREATOR_PRONOUNS", "He").strip() or "He",
    "{{ operator.name }}": operator,
    "{{ operator.pronouns }}": os.environ.get("ARIA_OPERATOR_PRONOUNS", os.environ.get("ARIA_CREATOR_PRONOUNS", "He")).strip() or "He",
    "{{ operator.timezone }}": os.environ.get("ARIA_OPERATOR_TIMEZONE", "Europe/Paris").strip() or "Europe/Paris",
    "{{ operator.languages }}": os.environ.get("ARIA_OPERATOR_LANGUAGES", "English, French").strip() or "English, French",
    "{{ operator.style }}": os.environ.get("ARIA_OPERATOR_STYLE", "Concise, technical, code over prose").strip() or "Concise, technical, code over prose",
    "{{ operator.stack }}": os.environ.get("ARIA_OPERATOR_STACK", "Python, TypeScript, Docker, PostgreSQL").strip() or "Python, TypeScript, Docker, PostgreSQL",
    "{{ operator.projects }}": os.environ.get("ARIA_OPERATOR_PROJECTS", "Aria").strip() or "Aria",
    "{{ operator.workstation }}": os.environ.get("ARIA_OPERATOR_WORKSTATION", "Mac host").strip() or "Mac host",
    "{{ operator.channel }}": os.environ.get("ARIA_OPERATOR_CHANNEL", "VSCode Copilot Chat").strip() or "VSCode Copilot Chat",
}
text = Path(sys.argv[1]).read_text(encoding="utf-8")
for key, value in values.items():
    text = text.replace(key, value)
Path(sys.argv[2]).write_text(text, encoding="utf-8")
PY
  seeded=$((seeded + 1))
  echo "Seeded: $dst"
done

echo "Done. Seeded $seeded file(s); skipped $skipped existing file(s)."
