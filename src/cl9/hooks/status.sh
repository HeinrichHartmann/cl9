#!/bin/sh
# cl9 master status hook (ADR 0006). Claude runs it with the hook JSON on stdin. Only the master session
# (session in .cl9/state.json; before standard 4 in project.toml) is tracked: its events write <project>/.cl9/master.pid
# (key=value lines session, pid, terminal, state, since). Any other session is only told so, at its start.
# POSIX sh, no jq. Always exits 0: it must never block the harness.
input=$(cat)
# session_id extraction stops at the first quote; ids with a slash or leading dot are rejected below.
sid=$(printf '%s' "$input" | sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' | head -n 1)
ev=$(printf '%s' "$input" | sed -n 's/.*"hook_event_name" *: *"\([^"]*\)".*/\1/p' | head -n 1)
case "$ev" in
  SessionStart)  # a compaction happens during a turn as well as between turns: it says nothing
    case "$(printf '%s' "$input" | sed -n 's/.*"source" *: *"\([^"]*\)".*/\1/p' | head -n 1)" in compact) exit 0 ;; esac
    state=started ;;
  UserPromptSubmit) state=working ;;
  Stop|StopFailure|Interrupt) state=idle ;;  # done, broken off by an API error, interrupted by the user
  Notification)  # only a question for the user blocks; idle_prompt, auth_success etc. change nothing
    nt=$(printf '%s' "$input" | sed -n 's/.*"notification_type" *: *"\([^"]*\)".*/\1/p' | head -n 1)
    case "$nt" in permission_prompt|elicitation_dialog) state=blocked ;; *) exit 0 ;; esac ;;
  SessionEnd) state=ended ;;
  *) exit 0 ;;
esac
case "$sid" in ""|*/*|.*) exit 0 ;; esac
dir="$(dirname "$0")/.."
if [ -f "$dir/state.json" ]; then master=$(sed -n 's/^ *"session": "\([^"]*\)".*/\1/p' "$dir/state.json" | head -n 1)
else master=$(sed -n '/^\[master\]/,/^\[/s/^[[:space:]]*session[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$dir/project.toml" 2>/dev/null | head -n 1); fi
if [ "$master" != "$sid" ]; then
  # another conversation, e.g. started by hand or after /clear: tell it once, at its start. What a hook prints then, the agent reads.
  [ "$ev" = SessionStart ] && echo "cl9 manages this project, and this conversation is not its agent: messages and \`cl9 agent start\` go to ${master:-nobody yet}. To make this one the project's agent, run \`cl9 agent pin\` here. Do that only when the owner wants it."
  exit 0
fi
file="$dir/master.pid"
terminal=-
if [ -n "$TMUX_PANE" ]; then terminal="tmux:$TMUX_PANE"
elif [ -n "$HC_TERMINAL_ID" ]; then terminal="herdr:$HC_TERMINAL_ID"; fi
# start time of a pid, trimmed; empty when ps cannot say (macOS sandbox) or the pid is gone
started_of() { LC_ALL=C TZ=UTC ps -o lstart= -p "$1" 2>/dev/null | sed 's/^[[:space:]]*//;s/[[:space:]]*$//'; }
oldpid="" oldterm="" oldstate="" oldsince="" oldstarted=""
if [ -f "$file" ]; then
  while IFS='=' read -r k v; do
    case "$k" in pid) oldpid=$v ;; started) oldstarted=$v ;; terminal) oldterm=$v ;; state) oldstate=$v ;; since) oldsince=$v ;; esac
  done < "$file"
fi
started=$(started_of "$PPID")
# another process still is the running master: leave the file, and tell a starting duplicate
if [ -n "$oldpid" ] && [ "$oldpid" != "$PPID" ] && [ "$oldstate" != ended ]; then
  cur=$(started_of "$oldpid")
  live=0
  if kill -0 "$oldpid" 2>/dev/null || [ -n "$cur" ]; then  # kill -0 can fail with EPERM on a live pid
    # same start time, or no evidence either way (ps prints nothing): running
    if [ -z "$cur" ] || [ -z "$oldstarted" ] || [ "$cur" = "$oldstarted" ]; then live=1; fi
  fi
  if [ "$live" = 1 ]; then
    [ "$ev" = SessionStart ] && echo "cl9: this session is a duplicate master: pid $oldpid already runs it (terminal $oldterm); master.pid left unchanged"
    exit 0
  fi
fi
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
[ "$oldpid" = "$PPID" ] && [ "$oldstarted" = "$started" ] && [ "$oldstate" = "$state" ] && [ -n "$oldsince" ] && since=$oldsince
tmp="$dir/.master.pid.$$.tmp"
if printf 'session=%s\npid=%s\nstarted=%s\nterminal=%s\nstate=%s\nsince=%s\n' "$sid" "$PPID" "$started" "$terminal" "$state" "$since" > "$tmp" 2>/dev/null; then
  mv -f "$tmp" "$file" 2>/dev/null || rm -f "$tmp"
else
  rm -f "$tmp"
fi
exit 0
