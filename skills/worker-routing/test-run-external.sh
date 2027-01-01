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


# A fake Codex account with $LEFT percent left, and a worker that needs 6 seconds.
mkdir "$T/quota"; cat > "$T/quota/codex" <<'FAKE'
#!/bin/sh
[ "$1" = exec ] && { sleep 6; exit 0; }
[ "$LEFT" = unknown ] && exit 1
echo "{\"id\": 2, \"result\": {\"rateLimits\": {\"primary\": {\"usedPercent\": $((100 - LEFT)), \"resetsAt\": 0, \"windowDurationMins\": 10080}}}}"
FAKE
chmod +x "$T/quota/codex"
quota_run() { LEFT=$1 RUN_EXTERNAL_UNIT=1 PATH="$T/quota:$PATH" "$RUN" "$T/quota.log" 60 "${@:2}"; }
quota_run 10 codex exec; code=$?
[ "$code" = 125 ] && grep -q "Codex quota" "$T/quota.log" && pass "a Codex worker is stopped with 125 at the hard limit" || fail "10% left gave exit $code"
quota_run 11 codex exec; code=$?
[ "$code" = 0 ] && pass "a running Codex worker may finish below the soft limit" || fail "11% left gave exit $code"
MEDIA_CHECK=1 quota_run 1 codex exec; code=$?
[ "$code" = 0 ] && pass "a media check runs on below the hard limit" || fail "a media check with 1% left gave exit $code"
printf '#!/bin/sh\nexit 1\n' > "$T/quota/agy"; chmod +x "$T/quota/agy"
verdicts() { LEFT=$1 PATH="$T/quota:$PATH" python3 "$HERE/usage.py" | awk -F'\t' '/^codex/ {printf "%s=%s ", $1, $3}'; }
for want in "15 ok ok" "14 skip ok" "1 skip ok" "0 skip skip"; do
  read -r left work media <<< "$want"; got=$(verdicts "$left")
  [ "$got" = "codex=$work codex-media-check=$media " ] && pass "with $left% left: other work $work, media check $media" || fail "$left% left gave: $got"
done
quota_run unknown codex exec; code=$?
[ "$code" = 0 ] && pass "an unreadable quota does not stop a worker" || fail "unknown quota gave exit $code"
quota_run 5 sleep 5; code=$?
[ "$code" = 0 ] && pass "the Codex quota does not stop other commands" || fail "another command gave exit $code"


echo; [ "$FAILS" = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
