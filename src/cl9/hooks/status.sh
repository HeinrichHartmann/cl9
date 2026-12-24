#!/bin/sh
# cl9 session status hook (ADR 0006). Claude runs it with the hook JSON on stdin; it records
# <state> <event> <iso-time> <pid> in <project>/.cl9/sessions/<session-id>.status, only on a change.
# POSIX sh, no jq. Always exits 0: it must never block the harness.
input=$(cat)
# session_id extraction stops at the first quote; ids with a slash or leading dot are rejected below.
sid=$(printf '%s' "$input" | sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' | head -n 1)
ev=$(printf '%s' "$input" | sed -n 's/.*"hook_event_name" *: *"\([^"]*\)".*/\1/p' | head -n 1)
case "$ev" in
  SessionStart) state=started ;;
  UserPromptSubmit) state=working ;;
  Stop) state=idle ;;
  Notification) state=blocked ;;
  SessionEnd) state=ended ;;
  *) exit 0 ;;
esac
case "$sid" in ""|*/*|.*) exit 0 ;; esac
dir="$(dirname "$0")/../sessions"
mkdir -p "$dir" 2>/dev/null || exit 0
# master pointer: the first SessionStart with CL9_MASTER=1 wins (children inherit it); `cl9 start` clears it
if [ "$ev" = SessionStart ] && [ "$CL9_MASTER" = 1 ] && [ ! -e "$dir/master" ]; then
  mtmp="$dir/.master.$$.tmp"
  if printf '%s\n' "$sid" > "$mtmp" 2>/dev/null; then
    ln "$mtmp" "$dir/master" 2>/dev/null  # atomic: fails if another SessionStart won
  fi
  rm -f "$mtmp"
fi
file="$dir/$sid.status"
if [ -f "$file" ]; then
  read -r old _ < "$file" 2>/dev/null
  [ "$old" = "$state" ] && exit 0
fi
tmp="$dir/.$sid.$$.tmp"
if printf '%s %s %s %s\n' "$state" "$ev" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$PPID" > "$tmp" 2>/dev/null; then
  mv -f "$tmp" "$file" 2>/dev/null || rm -f "$tmp"
else
  rm -f "$tmp"
fi
exit 0
