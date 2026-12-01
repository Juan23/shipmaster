#!/bin/bash
# Tests run-external.sh with short stall units; no real models.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-external.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
FAILS=0
fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
pass() { echo "ok: $1"; }

start=$SECONDS
RUN_EXTERNAL_UNIT=1 "$RUN" "$T/quick.log" 5 sh -c 'echo hi; exit 7'; code=$?
[ "$code" = 7 ] && [ $((SECONDS - start)) -lt 5 ] && pass "a command that ends returns its own exit code at once" || fail "exit $code after $((SECONDS - start))s"

start=$SECONDS
RUN_EXTERNAL_UNIT=1 "$RUN" "$T/late.log" 2 sh -c 'echo hi; sleep 1.5'; code=$?
[ "$code" = 0 ] && pass "a command that ends just before the stall limit is not reported as stalled" || fail "clean exit reported as $code"

RUN_EXTERNAL_UNIT=1 "$RUN" "$T/silent.log" 2 sleep 41.5; code=$?
[ "$code" = 124 ] && grep -q "no output for" "$T/silent.log" && pass "a silent command is stopped with 124" || fail "silent command exit $code"
pgrep -f "sleep 41.5" >/dev/null && fail "a stalled command was left running" || pass "a stalled command is stopped"

start=$SECONDS
RUN_EXTERNAL_UNIT=1 "$RUN" "$T/never.log" 0 sleep 3; code=$?
[ "$code" = 0 ] && [ $((SECONDS - start)) -ge 3 ] && pass "a stall limit of 0 never stops a silent command" || fail "limit 0 gave exit $code after $((SECONDS - start))s"

RUN_EXTERNAL_UNIT=1 "$RUN" "$T/stopped.log" 60 sleep 42.5 &
w=$!
sleep 2; kill -TERM "$w"; wait "$w" 2>/dev/null; sleep 1
pgrep -f "sleep 42.5" >/dev/null && fail "stopping the wrapper left the command running" || pass "stopping the wrapper stops the command"
grep -q "run-external: stopped by signal" "$T/stopped.log" && pass "a deliberate stop is recorded in the log" || fail "a stop left no record in the log"


echo; [ "$FAILS" = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
