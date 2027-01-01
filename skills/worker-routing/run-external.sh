#!/bin/bash
# Runs one external worker (agy or Codex) with its event stream in a log; stops it when the log has been silent too long or the Codex quota is at its hard limit.
# Usage: run-external.sh <log file> <stall minutes> <command...>; 0 stall minutes never stops it for silence.
# MEDIA_CHECK=1 marks an Astra media check, which may use Codex until 0%: no quota stop (owner, 2026-12-31).
# Exit: the command's own code, 124 when it was stopped for silence, 125 when Codex reached its hard quota limit, or 143 when the wrapper itself was stopped (the log says so). Progress: the log's size and age, readable at any time.
set -u
[ $# -ge 3 ] || { echo "usage: run-external.sh <log> <stall-minutes> <command...>" >&2; exit 2; }
LOG=$1; STALL=$(( $2 * ${RUN_EXTERNAL_UNIT:-60} )); shift 2  # RUN_EXTERNAL_UNIT: seconds per unit, for test-run-external.sh
: > "$LOG"
SECONDS=0
QUOTA_EVERY=0; [ "$1 ${2:-}" = "codex exec" ] && [ "${MEDIA_CHECK:-}" != 1 ] && QUOTA_EVERY=$(( 2 * ${RUN_EXTERNAL_UNIT:-60} ))
QUOTA_AT=$QUOTA_EVERY
trap 'printf "%s\n" "$SECONDS" > "$LOG.seconds"' EXIT
set -m  # the command gets its own process group, so a stop reaches its children too
"$@" < /dev/null >> "$LOG" 2>&1 &
PID=$!
stop_group() { kill -TERM -- "-$PID" 2>/dev/null; perl -e 'select(undef,undef,undef,10)'; kill -KILL -- "-$PID" 2>/dev/null; }
trap 'echo "run-external: stopped by signal, stopping process group $PID" >> "$LOG"; stop_group; exit 143' TERM HUP INT  # a stopped wrapper must not leave the worker editing the worktree
while kill -0 "$PID" 2>/dev/null; do
  perl -e 'select(undef,undef,undef,1)'
  AGE=$(( $(date +%s) - $(stat -c %Y "$LOG" 2>/dev/null || stat -f %m "$LOG") ))  # Linux first: there, `stat -f` prints other data before it fails
  if [ "$STALL" -gt 0 ] && [ "$AGE" -ge "$STALL" ] && kill -0 "$PID" 2>/dev/null; then
    echo "run-external: no output for $AGE s, stopping process group $PID" >> "$LOG"
    stop_group
    wait "$PID" 2>/dev/null
    exit 124
  fi
  if [ "$QUOTA_EVERY" -gt 0 ] && [ "$SECONDS" -ge "$QUOTA_AT" ]; then
    if python3 "$(dirname "$0")/usage.py" --codex-spent < /dev/null > /dev/null 2>&1 && kill -0 "$PID" 2>/dev/null; then
      echo "run-external: Codex quota is at its hard limit, stopping process group $PID" >> "$LOG"
      stop_group
      wait "$PID" 2>/dev/null
      exit 125
    fi
    QUOTA_AT=$(( SECONDS + QUOTA_EVERY ))
  fi
done
wait "$PID"
