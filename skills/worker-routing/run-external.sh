#!/bin/bash
# Runs one external worker (agy or codex) with its event stream in a log; stops it only when the log has been silent too long.
# Usage: run-external.sh <log file> <stall minutes> <command...>
# Exit: the command's own code, or 124 when it was stopped for silence. Progress: the log's size and age, readable at any time.
set -u
[ $# -ge 3 ] || { echo "usage: run-external.sh <log> <stall-minutes> <command...>" >&2; exit 2; }
LOG=$1; STALL=$(( $2 * ${RUN_EXTERNAL_UNIT:-60} )); shift 2  # RUN_EXTERNAL_UNIT: seconds per unit, for its own test
: > "$LOG"
set -m  # the command gets its own process group, so a stop reaches its children too
"$@" < /dev/null >> "$LOG" 2>&1 &
PID=$!
while kill -0 "$PID" 2>/dev/null; do
  perl -e 'select(undef,undef,undef,30)'
  AGE=$(( $(date +%s) - $(stat -f %m "$LOG") ))
  if [ "$AGE" -ge "$STALL" ]; then
    echo "run-external: no output for $AGE s, stopping process group $PID" >> "$LOG"
    kill -TERM -- "-$PID" 2>/dev/null
    perl -e 'select(undef,undef,undef,10)'
    kill -KILL -- "-$PID" 2>/dev/null
    wait "$PID" 2>/dev/null
    exit 124
  fi
done
wait "$PID"
