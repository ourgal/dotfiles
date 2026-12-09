#!/bin/sh
# Zellij-style MoveFocusOr* for herdr: focus the neighbouring pane first; at
# the layout edge, wrap to the adjacent tab (left/right) or workspace (up/down).
# POSIX sh so the same file runs under Git Bash on Windows. Avoid external
# filters here: each fork costs more than the herdr call it supports.
set -eu

dir=${1:-}
case "$dir" in
  left|right|up|down) ;;
  *) exit 0 ;;
esac

herdr_bin=${HERDR_BIN_PATH:-herdr}

edges=$("$herdr_bin" pane edges --current 2>/dev/null || true)
# edges.<dir> = false means a pane exists on that side.
case $edges in
  *"\"$dir\":false"*)
    "$herdr_bin" pane focus --direction "$dir" >/dev/null 2>&1 || true
    exit 0
    ;;
esac

# One snapshot carries both the focused id and the tab/workspace list.
snapshot=$("$herdr_bin" api snapshot 2>/dev/null || true)
case "$dir" in
  left|right)
    kind=tab
    id_key='"focused_tab_id":"'
    list_key='"tab_id":"'
    ;;
  up|down)
    kind=workspace
    id_key='"focused_workspace_id":"'
    list_key='"workspace_id":"'
    ;;
esac

case $snapshot in
  *"$id_key"*)
    current=${snapshot#*"$id_key"}
    current=${current%%\"*}
    ;;
  *) exit 0 ;;
esac
[ -n "$current" ] || exit 0

set --
rest=$snapshot
while :; do
  case $rest in
    *"$list_key"*)
      rest=${rest#*"$list_key"}
      id=${rest%%\"*}
      set -- "$@" "$id"
      ;;
    *) break ;;
  esac
done
count=$#
[ "$count" -gt 0 ] || exit 0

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

# POSIX sh has no arrays; walk the positional parameters again.
i=1
for target in "$@"; do
  [ "$i" -eq "$index" ] && break
  i=$((i + 1))
done
[ -n "$target" ] || exit 0
if [ "$kind" = tab ]; then
  "$herdr_bin" tab focus "$target" >/dev/null 2>&1 || true
else
  "$herdr_bin" workspace focus "$target" >/dev/null 2>&1 || true
fi
