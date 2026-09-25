#!/usr/bin/env bash
# link-skill.sh — install the openspec-orchestrator skill into agent configs.
#
# Install model (mirrors how the working walkietalkie plugin does it):
#   ~/.agents/skills/<name>/      canonical copy, read by the Harness
#   ~/.claude/skills/<name>       symlink to the canonical copy
#   ~/.gemini/config/skills/<name> symlink to the canonical copy
#
# Symlinks are used for the platform dirs so a single source of truth stays in
# sync; the canonical copy is a real file because some harnesses do not follow
# links. Rewriting is idempotent.
#
# Usage:
#   scripts/link-skill.sh [install|uninstall|status] [--copy|--link]
set -uo pipefail

SELF_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
PLUGIN_ROOT=$(cd -- "$SELF_DIR/.." && pwd)
SKILL_NAME="openspec-orchestrator"
SRC_DIR="$PLUGIN_ROOT/skills/$SKILL_NAME"

CANON_DIR="$HOME/.agents/skills/$SKILL_NAME"
PLATFORM_DIRS=(
  "$HOME/.claude/skills"
  "$HOME/.gemini/config/skills"
)

die() { echo "link-skill: $*" >&2; exit 1; }

action="${1:-install}"
mode="${2:---link}"

[ -f "$SRC_DIR/SKILL.md" ] || die "source skill not found: $SRC_DIR/SKILL.md"

install_canonical() {
  mkdir -p "$CANON_DIR" || die "cannot create $CANON_DIR"
  cp "$SRC_DIR/SKILL.md" "$CANON_DIR/SKILL.md" || die "cannot copy SKILL.md"
  echo "  installed $CANON_DIR/SKILL.md"
}

install_platform() {
  # Two separate statements on purpose: bash declares every name in a single
  # `local` before running the assignments, so `local base="$1" dest="$base/.."`
  # hits `set -u` on an unbound $base.
  local base="$1"
  local dest="$base/$SKILL_NAME"
  if [ ! -d "$base" ]; then
    echo "  skipped $base (not present)"
    return 0
  fi
  if [ -e "$dest" ] || [ -L "$dest" ]; then rm -rf "$dest"; fi
  case "$mode" in
    --copy)
      mkdir -p "$dest" && cp "$SRC_DIR/SKILL.md" "$dest/SKILL.md" \
        && echo "  installed $dest/SKILL.md (copy)" ;;
    --link|*)
      mkdir -p "$base"
      ln -s "$CANON_DIR" "$dest" && echo "  linked    $dest -> $CANON_DIR" ;;
  esac
}

case "$action" in
  install)
    echo "link-skill: installing '$SKILL_NAME'"
    install_canonical
    for d in "${PLATFORM_DIRS[@]}"; do install_platform "$d"; done
    echo "link-skill: done. Agents that read skills will now see '$SKILL_NAME'."
    ;;
  uninstall)
    echo "link-skill: removing '$SKILL_NAME'"
    rm -rf "$CANON_DIR" && echo "  removed $CANON_DIR"
    for d in "${PLATFORM_DIRS[@]}"; do
      if [ -e "$d/$SKILL_NAME" ] || [ -L "$d/$SKILL_NAME" ]; then
        rm -rf "$d/$SKILL_NAME" && echo "  removed $d/$SKILL_NAME"
      fi
    done
    ;;
  status)
    printf '%-46s ' "canonical ($CANON_DIR)"
    [ -f "$CANON_DIR/SKILL.md" ] && echo "present" || echo "MISSING"
    for d in "${PLATFORM_DIRS[@]}"; do
      printf '%-46s ' "$d/$SKILL_NAME"
      if [ ! -d "$d" ]; then echo "skipped (dir absent)"
      elif [ -L "$d/$SKILL_NAME" ]; then echo "symlink -> $(readlink "$d/$SKILL_NAME")"
      elif [ -f "$d/$SKILL_NAME/SKILL.md" ]; then echo "present (copy)"
      else echo "MISSING"; fi
    done
    ;;
  *)
    echo "usage: link-skill.sh [install|uninstall|status] [--copy|--link]" >&2
    exit 2 ;;
esac