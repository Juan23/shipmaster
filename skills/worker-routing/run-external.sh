#!/bin/bash
# Runs one external worker (agy or Codex) with its event stream in a log; stops it only when the log has been silent too long.
# Usage: run-external.sh <log file> <stall minutes> <command...>; 0 stall minutes never stops it for silence.
# Exit: the command's own code, 124 when it was stopped for silence, or 143 when the wrapper itself was stopped (the log says so). Progress: the log's size and age, readable at any time.
set -u
[ $# -ge 3 ] || { echo "usage: run-external.sh <log> <stall-minutes> <command...>" >&2; exit 2; }
LOG=$1; STALL=$(( $2 * ${RUN_EXTERNAL_UNIT:-60} )); shift 2  # RUN_EXTERNAL_UNIT: seconds per unit, for test-run-external.sh
: > "$LOG"
SECONDS=0
trap 'printf "%s\n" "$SECONDS" > "$LOG.seconds"' EXIT
set -m  # the command gets its own process group, so a stop reaches its children too
"$@" < /dev/null >> "$LOG" 2>&1 &
PID=$!
stop_group() { kill -TERM -- "-$PID" 2>/dev/null; perl -e 'select(undef,undef,undef,10)'; kill -KILL -- "-$PID" 2>/dev/null; }
trap 'echo "run-external: stopped by signal, stopping process group $PID" >> "$LOG"; stop_group; exit 143' TERM HUP INT  # a stopped wrapper must not leave the worker editing the worktree
while kill -0 "$PID" 2>/dev/null; do
  perl -e 'select(undef,undef,undef,1)'
  AGE=$(( $(date +%s) - $(stat -f %m "$LOG") ))
  if [ "$STALL" -gt 0 ] && [ "$AGE" -ge "$STALL" ] && kill -0 "$PID" 2>/dev/null; then
    echo "run-external: no output for $AGE s, stopping process group $PID" >> "$LOG"
    stop_group
    wait "$PID" 2>/dev/null
    exit 124
  fi
done
wait "$PID"
