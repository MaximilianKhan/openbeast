#!/bin/bash
# install-skills.sh — set up the global skills directory and (optionally)
# symlink starter skills from this repo so they're available across all
# projects on this machine.
#
# Skill resolution order in agents/mcp_server.py:
#   1. <repo>/skills/<name>/SKILL.md          (repo skills — version controlled, project-local)
#   2. ~/.local/share/local-llm-skills/<name>/SKILL.md   (global skills — shared across projects)
# Repo wins on name collision.
#
# Usage:
#   ./scripts/install-skills.sh                    # create the dir, list what's available
#   ./scripts/install-skills.sh --link <skill>     # symlink one repo skill to global
#   ./scripts/install-skills.sh --link-all         # symlink every repo skill to global

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_SKILLS="$REPO_DIR/skills"
GLOBAL_SKILLS="$HOME/.local/share/local-llm-skills"

# _is_skill <dir>: the loader's own rule (agents/mcp_server.py _SKILL_DIR_RE,
# mirrored in scripts/generate-skill-index.py): a SKILL.md inside, and a name
# of lowercase ASCII letters, digits and hyphens, at most 64, not starting
# with a hyphen. The letters are spelled out, not a-z: a bracket range follows
# the locale's collation in bash and can match capitals. Anything else would
# be linked into the global dir and listed there as if it were a skill.
_SKILL_CH='0123456789abcdefghijklmnopqrstuvwxyz'
_is_skill() {
  local d="${1%/}" name re
  name="$(basename "$d")"
  re="^[$_SKILL_CH][$_SKILL_CH-]{0,63}\$"
  [[ -f "$d/SKILL.md" && "$name" =~ $re ]]
}

mkdir -p "$GLOBAL_SKILLS"
echo "Global skills directory: $GLOBAL_SKILLS"

case "${1:-}" in
  --link)
    NAME="${2:?--link requires a skill name}"
    SRC="$REPO_SKILLS/$NAME"
    DST="$GLOBAL_SKILLS/$NAME"
    if [[ ! -d "$SRC" ]]; then
      echo "Error: $SRC does not exist (not a known repo skill)" >&2
      exit 1
    fi
    if ! _is_skill "$SRC"; then
      echo "Error: $SRC is not a skill (no SKILL.md, or a name the loader rejects)" >&2
      exit 1
    fi
    if [[ -e "$DST" ]]; then
      echo "Error: $DST already exists; remove it first if you want to relink" >&2
      exit 1
    fi
    ln -s "$SRC" "$DST"
    echo "Linked: $DST -> $SRC"
    ;;

  --link-all)
    if [[ ! -d "$REPO_SKILLS" ]]; then
      echo "No repo skills found at $REPO_SKILLS"
      exit 0
    fi
    n=0
    for src in "$REPO_SKILLS"/*/; do
      [[ -d "$src" ]] || continue
      name="$(basename "$src")"
      if ! _is_skill "$src"; then
        echo "  skip: $name (not a skill: no SKILL.md, or a name the loader rejects)"
        continue
      fi
      dst="$GLOBAL_SKILLS/$name"
      if [[ -e "$dst" ]]; then
        echo "  skip: $name (already exists at $dst)"
        continue
      fi
      ln -s "$src" "$dst"
      echo "  link: $dst -> $src"
      n=$((n + 1))
    done
    echo "Linked $n new skill(s)."
    ;;

  --help|-h)
    grep '^#' "$0" | grep -v '^#!' | sed 's/^# *//'
    ;;

  "")
    # Inventory pass — show what's where
    echo ""
    echo "Repo skills ($REPO_SKILLS):"
    if [[ -d "$REPO_SKILLS" ]]; then
      for d in "$REPO_SKILLS"/*/; do
        [[ -d "$d" ]] || continue
        name="$(basename "$d")"
        if [[ -f "$d/SKILL.md" ]]; then
          desc="$(grep -m1 '^description:' "$d/SKILL.md" | sed 's/^description:[[:space:]]*//')"
          echo "  $name  — $desc"
        else
          echo "  $name  (no SKILL.md — broken)"
        fi
      done
    else
      echo "  (none)"
    fi
    echo ""
    echo "Global skills ($GLOBAL_SKILLS):"
    if [[ -d "$GLOBAL_SKILLS" ]]; then
      for d in "$GLOBAL_SKILLS"/*/; do
        # The glob's trailing slash makes -L follow the link (always false):
        # strip it, or a --link'ed skill is listed as a plain copy.
        d="${d%/}"
        [[ -d "$d" || -L "$d" ]] || continue
        name="$(basename "$d")"
        if [[ -L "$d" ]]; then
          target="$(readlink "$d")"
          echo "  $name  -> $target"
        else
          echo "  $name"
        fi
      done
    else
      echo "  (none)"
    fi
    echo ""
    echo "To link a starter skill globally:  ./scripts/install-skills.sh --link <name>"
    echo "To link every repo skill globally: ./scripts/install-skills.sh --link-all"
    ;;

  *)
    echo "Unknown option: $1" >&2
    echo "Try --help" >&2
    exit 1
    ;;
esac
