#!/bin/sh
# Zellij-style MoveFocusOr* for herdr: focus the neighbouring pane first; at
# the layout edge, wrap to the adjacent tab (left/right) or workspace (up/down).
# POSIX sh so the same file runs under Git Bash on Windows.
set -eu

dir=${1:-}
case "$dir" in
  left|right|up|down) ;;
  *) exit 0 ;;
esac

herdr_bin=${HERDR_BIN_PATH:-herdr}

edges=$("$herdr_bin" pane edges --current 2>/dev/null || true)
# edges.<dir> = false means a pane exists on that side.
if printf '%s' "$edges" | grep -q "\"$dir\":false"; then
  "$herdr_bin" pane focus --direction "$dir" >/dev/null 2>&1 || true
  exit 0
fi

snapshot=$("$herdr_bin" api snapshot 2>/dev/null || true)
case "$dir" in
  left|right)
    kind=tab
    id_key='"focused_tab_id":"[^"]*"'
    list_key='"tab_id":"[^"]*"'
    listing=$("$herdr_bin" tab list 2>/dev/null || true)
    ;;
  up|down)
    kind=workspace
    id_key='"focused_workspace_id":"[^"]*"'
    list_key='"workspace_id":"[^"]*"'
    listing=$("$herdr_bin" workspace list 2>/dev/null || true)
    ;;
esac

current=$(printf '%s' "$snapshot" | grep -o "$id_key" | head -n 1 | cut -d'"' -f 4)
[ -n "$current" ] || exit 0
ids=$(printf '%s' "$listing" | grep -o "$list_key" | cut -d'"' -f 4)
[ -n "$ids" ] || exit 0

set -- $ids
count=$#
index=0
i=1
for id in "$@"; do
  if [ "$id" = "$current" ]; then
    index=$i
  fi
  i=$((i + 1))
done
[ "$index" -gt 0 ] || exit 0

case "$dir" in
  left|up)
    index=$((index - 1))
    [ "$index" -lt 1 ] && index=$count
    ;;
  *)
    index=$((index + 1))
    [ "$index" -gt "$count" ] && index=1
    ;;
esac

eval "target=\${$index}"
[ -n "$target" ] || exit 0
if [ "$kind" = tab ]; then
  "$herdr_bin" tab focus "$target" >/dev/null 2>&1 || true
else
  "$herdr_bin" workspace focus "$target" >/dev/null 2>&1 || true
fi
