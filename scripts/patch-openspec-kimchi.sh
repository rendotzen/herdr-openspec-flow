#!/usr/bin/env bash
# patch-openspec-kimchi.sh — add native "Kimchi" support to an installed OpenSpec CLI.
#
# OpenSpec ships a native 'pi' adapter (1.17+), but no 'kimchi' adapter:
# `openspec init --tools kimchi` fails with "Invalid tool(s)", and the nearest
# alias (`kimi`) writes to `.kimi/` (`.kimi-code/` in 2.0), which Kimchi does
# not read. Kimchi reads project skills from `.kimchi/skills/`.
#
# The whole tool registry is one exported array, `AI_TOOLS` in
# `dist/core/config.js`. Everything else derives from it:
#   - `--tools` validation  -> getToolsWithSkillsDir() = AI_TOOLS.filter(t => t.skillsDir)
#   - the interactive picker
#   - the skills output path -> path.join(project, tool.skillsDir, 'skills')
#   - command adapters are optional (absent adapter => "Commands skipped ... (no adapter)")
#
# So one array entry is a complete, upstream-shaped Kimchi adapter.
#
# COMPATIBILITY: verified against 1.17 and 2.0.0 — both keep the same
# `AI_TOOLS` entry shape and the `value: 'kilocode'` anchor this script patches
# on. If a future release moves the registry, `apply` fails with "tool registry
# not found" and nothing is modified.
#
# NOTE: this edits a globally installed npm package, so a later
# `npm i -g @fission-ai/openspec` overwrites it. Re-run this script after an
# upgrade. `--revert` restores the backup.
#
# Usage:
#   scripts/patch-openspec-kimchi.sh [status|apply|revert]
set -uo pipefail

ENTRY="    { name: 'Kimchi', value: 'kimchi', available: true, successLabel: 'Kimchi', skillsDir: '.kimchi' },"
ANCHOR="value: 'kilocode'"
MARKER="value: 'kimchi'"

die() { echo "patch-openspec-kimchi: $*" >&2; exit 1; }

# Resolve the installed @fission-ai/openspec package directory.
find_pkg() {
  local bin target dir
  if bin=$(command -v openspec); then
    target=$(readlink -f "$bin" 2>/dev/null || echo "$bin")
    # <pkg>/bin/openspec.js -> <pkg>
    dir=$(dirname "$target")
    while [ -n "$dir" ] && [ "$dir" != "/" ]; do
      if [ -f "$dir/package.json" ] && grep -q '"@fission-ai/openspec"' "$dir/package.json" 2>/dev/null; then
        printf '%s\n' "$dir"; return 0
      fi
      dir=$(dirname "$dir")
    done
  fi

  # Fallback: check global npm package root (e.g. when `openspec` on PATH is the standalone binary)
  local npm_root
  if npm_root=$(npm root -g 2>/dev/null) && [ -d "$npm_root/@fission-ai/openspec" ]; then
    printf '%s\n' "$npm_root/@fission-ai/openspec"; return 0
  fi
  return 1
}

case "${1:-}" in
  -h|--help|help)
    sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
esac

PKG=$(find_pkg) || die "could not locate an installed @fission-ai/openspec package"
CONFIG="$PKG/dist/core/config.js"
BACKUP="$PKG/dist/core/config.js.orig-kimchi"
[ -f "$CONFIG" ] || die "tool registry not found at $CONFIG"

# The npm install is patchable; the standalone installer ships a compiled
# binary that is not. If the standalone binary wins on PATH, the patch below
# succeeds but the default `openspec` command ignores it — say so loudly
# instead of reporting a PATCHED state that changes nothing.
active_target=$(readlink -f "$(command -v openspec 2>/dev/null)" 2>/dev/null || true)
case "$active_target" in
  "$PKG"/*|'') ;;
  *)
    echo "note: 'openspec' on PATH is $active_target — likely the standalone binary," >&2
    echo "      which cannot be patched and shadows the npm install at $PKG." >&2
    echo "      This patch has NO effect on the default openspec command; put the" >&2
    echo "      npm bin first on PATH or uninstall the standalone binary first." >&2 ;;
esac

is_patched() { grep -q "$MARKER" "$CONFIG"; }

validate_js() {
  # config.js is ESM (package.json has "type": "module"); node --check parses it
  # as a module when resolved from inside the package directory.
  ( cd "$PKG" && node --check dist/core/config.js ) 2>/dev/null
}

case "${1:-apply}" in
  status)
    echo "package : $PKG"
    echo "registry: $CONFIG"
    if is_patched; then
      echo "state   : PATCHED — kimchi is available as a tool"
      grep -n "$MARKER" "$CONFIG" | sed 's/^/          /'
    else
      echo "state   : NOT PATCHED — 'kimchi' is not a valid --tools value"
    fi
    [ -f "$BACKUP" ] && echo "backup  : $BACKUP" || echo "backup  : (none)"
    ;;

  apply)
    if is_patched; then
      echo "already patched — nothing to do ($CONFIG)"
      exit 0
    fi
    [ -f "$BACKUP" ] || cp "$CONFIG" "$BACKUP" || die "could not write backup $BACKUP"
    # mktemp creates 0600 and mv would keep that, so remember the original mode
    # (npm installs are typically 0644) and restore it after the swap.
    orig_mode=$(stat -c '%a' "$CONFIG" 2>/dev/null || stat -f '%Lp' "$CONFIG" 2>/dev/null || echo '')
    # Insert directly after the kilocode entry.
    if ! grep -q "$ANCHOR" "$CONFIG"; then
      die "anchor ($ANCHOR) not found — OpenSpec's registry changed shape; patch by hand"
    fi
    tmp=$(mktemp)
    awk -v entry="$ENTRY" -v anchor="$ANCHOR" '
      { print }
      $0 ~ anchor && !done { print entry; done=1 }
    ' "$CONFIG" > "$tmp" || { rm -f "$tmp"; die "edit failed"; }
    mv -f "$tmp" "$CONFIG"
    [ -n "$orig_mode" ] && chmod "$orig_mode" "$CONFIG" 2>/dev/null || true

    if ! validate_js; then
      echo "patch-openspec-kimchi: patched file failed to parse; restoring backup" >&2
      cp "$BACKUP" "$CONFIG"
      die "reverted"
    fi
    echo "patched: $CONFIG"
    echo "  + $ENTRY"
    echo "backup : $BACKUP"
    echo
    echo "Verify with:  openspec init . --tools kimchi --force   (in a throwaway dir)"
    ;;

  revert)
    [ -f "$BACKUP" ] || die "no backup at $BACKUP — nothing to revert"
    orig_mode=$(stat -c '%a' "$CONFIG" 2>/dev/null || stat -f '%Lp' "$CONFIG" 2>/dev/null || echo '')
    cp "$BACKUP" "$CONFIG" || die "revert failed"
    [ -n "$orig_mode" ] && chmod "$orig_mode" "$CONFIG" 2>/dev/null || true
    validate_js || die "restored file failed to parse (backup may be corrupt)"
    echo "reverted: $CONFIG (restored from $BACKUP)"
    ;;

  -h|--help|help)
    sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
    ;;

  *)
    echo "usage: patch-openspec-kimchi.sh [status|apply|revert]" >&2
    exit 2
    ;;
esac