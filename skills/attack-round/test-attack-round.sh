#!/bin/bash
# Tests attack-round.sh against a fake agy binary; no network, no real models.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/attack-round.sh"
FAILS=0
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT

fail() { echo "FAIL: $1"; FAILS=$((FAILS + 1)); }
pass() { echo "ok: $1"; }

child_exited() {
  [ -s "$1" ] || return 1
  python3 - "$(cat "$1")" <<'PY'
import os
import sys

try:
    os.getpgid(int(sys.argv[1]))
except ProcessLookupError:
    sys.exit(0)
sys.exit(1)
PY
}

mkdir -p "$T/bin"
# Fake agy (stream-json): FAKE_HYDROGEN and FAKE_NEON = ok | quota | quota-run | down | hang | print-timeout | denied | denied-once.
cat > "$T/bin/agy" <<'EOF'
#!/bin/bash
model=""; prompt=""; mode=""
hydrogen="${FAKE_HYDROGEN:-ok}"
neon="${FAKE_NEON:-ok}"
while [ $# -gt 0 ]; do
  case "$1" in --model) model="$2"; shift 2;; -p) prompt="$2"; shift 2;; --mode) mode="$2"; shift 2;; *) shift;; esac
done
case "$model" in
  gemini-4-hydrogen-high) behavior="$hydrogen";;
  gemini-4-neon-medium) behavior="$neon";;
  *) exit 2;;
esac
if [[ "$prompt" == *"Reply with just: pong"* ]]; then
  [ "$behavior" = quota ] && { echo 'AGY_ERROR: {"status":"RESOURCE_EXHAUSTED"}' >&2; exit 1; }
  [ "$behavior" = down ] && sleep 30
  echo pong; exit 0
fi
[ "$mode" = plan ] && grep -q '^+b' .attack/diff.patch && grep -q ' test change$' .attack/commits.txt || exit 2
case "$behavior" in
    quota|quota-run) echo 'AGY_ERROR: {"status":"RESOURCE_EXHAUSTED"}' >&2; exit 1;;
    hang|down)
      sleep 37 &
      child=$!
      [ -z "${AGY_CHILD_PID_FILE:-}" ] || echo "$child" > "$AGY_CHILD_PID_FILE"
      wait "$child";;
    print-timeout) echo '{"event":"result","result":{"status":"ERROR","response":"","error":"print timeout after 14m30s"}}'
      echo 'AGY_ERROR: {"status":"DEADLINE_EXCEEDED","reason":"print_timeout"}' >&2; exit 1;;
    denied) echo '{"event":"result","result":{"status":"SUCCESS","response":"","denied_actions":[{"action":"command"}]}}'; exit 0;;
    denied-once)
      if [[ "$prompt" != *"was refused"* ]]; then
        echo '{"event":"step_update","step_update":{"tool_info":{"parameters":{"CommandLine":"git grep x dir/89*"}}}}'
        echo '{"event":"result","result":{"status":"SUCCESS","response":"","denied_actions":[{"action":"command"}]}}'; exit 0
      fi
      [[ "$prompt" == *"git grep x dir/89*"* ]] || { echo '{"event":"result","result":{"response":"retry did not name the refused command"}}'; exit 0; };;
esac
echo '{"event":"step_update","step_update":{"state":"DONE"}}'
printf '{"event":"result","result":{"status":"SUCCESS","response":"AGY finding from %s (%s)\\n- bullet inside finding"}}\n' "$model" "$(printf '%s\n' "$prompt" | grep -o 'commit in [^ ]*\.\.HEAD' | head -n 1)"
EOF
chmod +x "$T/bin/agy"
export AGY_BIN="$T/bin/agy"

R="$T/repo"
git init -q "$R" && cd "$R" || exit 1
# Import both snapshots into the throwaway repository without staging files.
git fast-import --quiet <<'EOF' || exit 1
commit refs/heads/fixture
committer Test <test@example.invalid> 0 +0000
data 9
test base
M 100644 inline f.txt
data 2
a

commit refs/heads/fixture
committer Test <test@example.invalid> 1 +0000
data 11
test change
M 100644 inline f.txt
data 4
a
b

EOF
git checkout -q fixture || exit 1

run() { # run <name> [env...]: runs the script with a fresh output folder
  local name="$1"; shift
  env "$@" "$SCRIPT" --base HEAD~1 --out "$T/out-$name" > "$T/$name.log" 2>&1
  echo $? > "$T/$name.exit"
}

run all-ok
F="$T/out-all-ok/findings.md"
grep -q "AGY finding from gemini-4-hydrogen-high" "$F" && pass "the primary model reported" || fail "primary finding missing"
[ "$(cat "$T/all-ok.exit")" = 0 ] && pass "exit 0" || fail "exit $(cat "$T/all-ok.exit")"
[ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "throwaway worktree removed" || fail "worktree left behind"

perl -e 'setpgrp(0, 0); exec @ARGV' env FAKE_HYDROGEN=hang AGY_CHILD_PID_FILE="$T/stopped-child" ATTACK_LIMIT=30 "$SCRIPT" --base HEAD~1 --out "$T/out-stopped" > /dev/null 2>&1 &
stopped=$!
for attempt in 1 2 3 4 5; do
  [ -s "$T/stopped-child" ] && break
  sleep 1
done
[ -s "$T/stopped-child" ] || fail "reviewer did not start before the round was stopped"
python3 -c 'import os, signal, sys; os.killpg(int(sys.argv[1]), signal.SIGTERM)' "$stopped"
wait "$stopped" 2>/dev/null
sleep 1
child_exited "$T/stopped-child" && pass "stopping the round stops its reviewer" || fail "a stopped round left a reviewer running"
[ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "a stopped round removes its worktree" || fail "a stopped round left a worktree"

run primary-quota FAKE_HYDROGEN=quota-run
F="$T/out-primary-quota/findings.md"
grep -q "AGY finding from gemini-4-neon-medium" "$F" && pass "a primary failure falls back to the backup model" || fail "no backup fallback"
run primary-no-quota FAKE_HYDROGEN=quota
grep -q "agy: done (gemini-4-neon-medium)" "$T/out-primary-no-quota/findings.md" && pass "a primary out of quota at the ping goes straight to the backup" || fail "primary out of quota skipped agy"
grep -q "RESOURCE_EXHAUSTED" "$T/out-primary-no-quota/agy-ping-gemini-4-hydrogen-high.err" && pass "a failed agy ping keeps its error for the owner" || fail "agy ping error lost"

start=$(date +%s)
run primary-down FAKE_HYDROGEN=down PING_LIMIT=2 ATTACK_LIMIT=20
took=$(( $(date +%s) - start ))
grep -q "no answer within 2s" "$T/out-primary-down/agy-ping-gemini-4-hydrogen-high.err" && pass "a hung ping says so in its error file" || fail "hung ping left an empty error file"
grep -q "agy: done (gemini-4-neon-medium)" "$T/out-primary-down/findings.md" && [ "$took" -lt 15 ] && pass "a primary that hangs on its ping is skipped for the backup (${took}s)" || fail "hung primary still started (${took}s)"

run primary-hang FAKE_HYDROGEN=hang AGY_CHILD_PID_FILE="$T/timed-out-child" ATTACK_LIMIT=3
F="$T/out-primary-hang/findings.md"
grep -q "agy: timeout" "$F" && ! grep -q "neon-medium" "$F" && pass "a primary timeout does not start the backup" || fail "primary timeout handling wrong"
child_exited "$T/timed-out-child" && pass "a timed-out reviewer leaves no child processes" || fail "timed-out child still running or never started"

grep -q '^- bullet inside finding$' "$T/out-all-ok/findings.md" && ! grep -q "bullet inside finding" "$T/all-ok.log" && pass "the full finding is saved and the printed summary shows status only" || fail "finding bullet missing or leaked into the printed summary"

run primary-quota-late FAKE_HYDROGEN=quota-run ATTACK_LIMIT=100
grep -q "agy: failed (gemini-4-hydrogen-high exit 1, too little time left for gemini-4-neon-medium)" "$T/out-primary-quota-late/findings.md" && pass "no backup retry without enough time left" || fail "backup retried with too little time"

run primary-denied FAKE_HYDROGEN=denied
F="$T/out-primary-denied/findings.md"
grep -q "agy: failed (denied: command)" "$F" && ! grep -q neon-medium "$F" && pass "a run refused twice is reported as failed, not done, and never goes to the backup" || fail "denied tool not reported"

run primary-print-timeout FAKE_HYDROGEN=print-timeout
F="$T/out-primary-print-timeout/findings.md"
grep -q "agy: timeout" "$F" && ! grep -q neon-medium "$F" && pass "agy's own time limit counts as a timeout" || fail "agy's own time limit not reported as timeout"

run primary-denied-once FAKE_HYDROGEN=denied-once
F="$T/out-primary-denied-once/findings.md"
grep -q "AGY finding from gemini-4-hydrogen-high" "$F" && grep -q "agy: done (gemini-4-hydrogen-high, after a refused command)" "$F" && pass "a refused command is retried once, naming the command" || fail "no retry after a refused command"

run both-down FAKE_HYDROGEN=quota FAKE_NEON=quota
F="$T/out-both-down/findings.md"
grep -q "agy: skipped (ping failed" "$F" && pass "two failed pings skip the reviewer" || fail "reviewer not skipped after two failed pings"

git branch -q base/x HEAD~1
"$SCRIPT" --base base/x --out "$T/out-slash" > /dev/null 2>&1
grep -q "commit in base/x..HEAD" "$T/out-slash/findings.md" && pass "a base with a slash reaches the prompt" || fail "base with a slash lost from the prompt"

"$SCRIPT" --base HEAD~1 --out "$T/out-reuse" > /dev/null 2>&1
env FAKE_HYDROGEN=quota FAKE_NEON=quota "$SCRIPT" --base HEAD~1 --out "$T/out-reuse" > /dev/null 2>&1
F="$T/out-reuse/findings.md"
grep -q "agy: skipped" "$F" && ! grep -q "AGY finding" "$F" && pass "a reused output folder shows no earlier answers" || fail "earlier answers leaked into a reused folder"

"$SCRIPT" --base HEAD~1 --builder hydrogen-high --out "$T/out-builder-hy" > /dev/null 2>&1
F="$T/out-builder-hy/findings.md"
grep -q "agy: done (gemini-4-neon-medium)$" "$F" && pass "a Hydrogen build is reviewed by Neon" || fail "Hydrogen build did not get Neon"
env FAKE_NEON=quota "$SCRIPT" --base HEAD~1 --builder hydrogen-high --out "$T/out-builder-hy-only" > /dev/null 2>&1
F="$T/out-builder-hy-only/findings.md"
grep -q "agy: done (gemini-4-hydrogen-high) - same model as the builder" "$F" && pass "a Hydrogen fallback is marked as the builder's model" || fail "missing Hydrogen fallback or same-model note"
"$SCRIPT" --base HEAD~1 --builder neon-medium --out "$T/out-builder-neon" > /dev/null 2>&1
grep -q "agy: done (gemini-4-hydrogen-high)$" "$T/out-builder-neon/findings.md" && pass "a Neon build is reviewed by Hydrogen" || fail "Neon build did not get Hydrogen"
env FAKE_HYDROGEN=quota-run "$SCRIPT" --base HEAD~1 --builder neon-medium --out "$T/out-builder-neon-only" > /dev/null 2>&1
grep -q "agy: done (gemini-4-neon-medium, after gemini-4-hydrogen-high failed) - same model as the builder" "$T/out-builder-neon-only/findings.md" && pass "a Neon fallback is marked as the builder's model" || fail "missing Neon fallback or same-model note"
"$SCRIPT" --base HEAD~1 --builder sol-medium --out "$T/out-builder-sol" > /dev/null 2>&1
grep -q "agy: done (gemini-4-hydrogen-high)$" "$T/out-builder-sol/findings.md" && pass "a Sol build is reviewed by Hydrogen" || fail "Sol build did not get Hydrogen"

echo c >> f.txt
run dirty
[ "$(cat "$T/dirty.exit")" = 2 ] && pass "uncommitted changes refused (exit 2)" || fail "dirty tree not refused"
git checkout -q f.txt

echo
[ "$FAILS" = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
