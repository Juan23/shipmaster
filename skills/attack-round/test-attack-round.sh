#!/bin/bash
# Tests attack-round.sh against fake codex and agy binaries; no network, no real models.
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
# Fake codex: FAKE_CODEX = ok | quota | down | hang | fail | chatty (ping answer is not exactly pong) | no-end (no final ATTACK DONE line) | partial (ATTACK DONE is not the last line).
cat > "$T/bin/codex" <<'EOF2'
#!/bin/bash
out=""; sandbox=""; prompt=""
behavior="${FAKE_CODEX:-ok}"
[ "$1" = exec ] && shift || exit 2
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift 2;; --sandbox) sandbox="$2"; shift 2;; -m|-c|-C) shift 2;; -*) shift;; *) prompt="$1"; shift;; esac
done
if [[ "$prompt" == *"Reply with just: pong"* ]]; then
  [ "$behavior" = quota ] && { echo "You've hit your usage limit." >&2; exit 1; }
  [ "$behavior" = down ] && sleep 30
  [ "$behavior" = chatty ] && { echo "I could not return pong" > "$out"; exit 0; }
  echo pong > "$out"
  [ "$behavior" = pong-exit-1 ] && exit 1
  exit 0
fi
range="$(printf '%s\n' "$prompt" | grep -o 'git diff [^ ]*\.\.HEAD' | head -n 1 | cut -d' ' -f3 | tr -d '`')"
[ "$sandbox" = read-only ] && [ "$(git log -1 --format=%s)" = "test change" ] && git diff --quiet "$range" -- missing-path || exit 2
case "$behavior" in
  fail) echo "stream error" >&2; exit 1;;
  hang)
    sleep 37 &
    child=$!
    [ -z "${CODEX_CHILD_PID_FILE:-}" ] || echo "$child" > "$CODEX_CHILD_PID_FILE"
    wait "$child";;
esac
sleep "${FAKE_SLEEP:-0}"
printf 'CODEX finding (%s)\n- bullet inside finding\n' "$(printf '%s\n' "$prompt" | grep -o 'commit in [^ ]*\.\.HEAD' | head -n 1)" > "$out"
[[ "$prompt" == *"Do not start other agents"* ]] && echo "has-agy-lines" >> "$out"
case "$behavior" in
  no-end) ;;
  partial) printf 'ATTACK DONE\nPartial finding\n' >> "$out";;
  *) echo "ATTACK DONE" >> "$out";;
esac
exit 0
EOF2
chmod +x "$T/bin/codex"
export CODEX_BIN="$T/bin/codex"

# Fake agy: FAKE_AGY as FAKE_CODEX. Exits 2 unless called in accept-edits mode on the pinned model.
cat > "$T/bin/agy" <<'EOF3'
#!/bin/bash
prompt="" mode="" model="" timeout="" format=""
behavior="${FAKE_AGY:-ok}"
while [ $# -gt 0 ]; do
  case "$1" in -p) prompt="$2"; shift 2;; --mode) mode="$2"; shift 2;; --model) model="$2"; shift 2;; --print-timeout) timeout="$2"; shift 2;; --output-format) format="$2"; shift 2;; *) exit 2;; esac
done
[ "$mode" = accept-edits ] && [ "$model" = gemini-4-neon-high ] || exit 2
if [[ "$prompt" == *"Reply with just: pong"* ]]; then
  [ "$timeout" = 60s ] || exit 2
  [ "$behavior" = quota ] && { echo "You've hit your usage limit." >&2; exit 1; }
  [ "$behavior" = down ] && sleep 30
  [ "$behavior" = chatty ] && { echo "I could not return pong"; exit 0; }
  echo pong
  exit 0
fi
[ "$timeout" = 0 ] && [ "$format" = text ] && [ "$(git log -1 --format=%s)" = "test change" ] || exit 2
case "$behavior" in
  fail) echo "stream error" >&2; exit 1;;
  hang)
    sleep 37 &
    child=$!
    [ -z "${AGY_CHILD_PID_FILE:-}" ] || echo "$child" > "$AGY_CHILD_PID_FILE"
    wait "$child";;
esac
sleep "${FAKE_SLEEP:-0}"
echo "AGY finding"
[[ "$prompt" == *"Do not start other agents"* ]] && echo "has-agy-lines"
case "$behavior" in
  no-end) ;;
  partial) printf 'ATTACK DONE\nPartial finding\n';;
  *) echo "ATTACK DONE";;
esac
exit 0
EOF3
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

run() {
  local name="$1" who="$2"; shift 2
  env "$@" "$SCRIPT" --only "$who" --base HEAD~1 --out "$T/out-$name" > "$T/$name.log" 2>&1
  echo $? > "$T/$name.exit"
}

"$SCRIPT" --base HEAD~1 --out "$T/out-default" > "$T/default.log" 2>&1
code=$?
F="$T/out-default/findings.md"
[ "$code" = 0 ] && pass "exit 0" || fail "exit $code"
[ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "throwaway worktrees removed" || fail "worktree left behind"
grep -q "^- agy: done$" "$F" && grep -q "^## agy$" "$F" && grep -q "^AGY finding$" "$F" && ! grep -q "codex" "$F" && [ ! -e "$T/out-default/codex-ping.err" ] && pass "the default runs only agy" || fail "the default did not run agy alone"
sed -n '/^## agy$/,$p' "$F" | grep -q has-agy-lines && pass "agy's prompt carries its command-shape lines" || fail "agy prompt lacks the command-shape lines"

run codex-ok codex
F="$T/out-codex-ok/findings.md"
grep -q "CODEX finding" "$F" && grep -q "^- codex: done$" "$F" && pass "codex reviewed the change in a read-only sandbox" || fail "codex finding missing"
grep -q has-agy-lines "$F" && fail "agy-only prompt lines reached codex" || pass "the agy-only prompt lines go to agy alone"
grep -q '^- bullet inside finding$' "$F" && ! grep -q "bullet inside finding" "$T/codex-ok.log" && pass "the full finding is saved and the printed summary shows status only" || fail "finding bullet missing or leaked into the printed summary"

perl -e 'setpgrp(0, 0); exec @ARGV' env FAKE_CODEX=hang CODEX_CHILD_PID_FILE="$T/stopped-child" ATTACK_LIMIT=30 "$SCRIPT" --only codex --base HEAD~1 --out "$T/out-stopped" > /dev/null 2>&1 &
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

# Send the signal to the script alone to check that it stops the whole round.
for who in codex agy; do
  for sig in TERM HUP INT; do
    child="$T/solo-$who-$sig-child"
    # Restore SIGINT so the script can trap it as a foreground job would.
    perl -e '$SIG{INT} = "DEFAULT"; exec @ARGV' env FAKE_CODEX=hang FAKE_AGY=hang CODEX_CHILD_PID_FILE="$child" AGY_CHILD_PID_FILE="$child" ATTACK_LIMIT=30 "$SCRIPT" --only "$who" --base HEAD~1 --out "$T/out-solo-$who-$sig" > /dev/null 2>&1 &
    solo=$!
    for attempt in 1 2 3 4 5 6 7 8; do
      [ -s "$child" ] && break
      sleep 1
    done
    kill -$sig "$solo"
    wait "$solo" 2>/dev/null
    sleep 1
    child_exited "$child" && [ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "$sig to the script alone stops $who and removes its worktree" || fail "$sig left $who running or its worktree behind"
  done
done

run no-quota codex FAKE_CODEX=quota
grep -q "codex: skipped (ping failed" "$T/out-no-quota/findings.md" && pass "codex out of quota skips the round" || fail "out of quota not skipped"
grep -q "usage limit" "$T/out-no-quota/codex-ping.err" && pass "a failed ping keeps its error for the owner" || fail "ping error lost"

start=$(date +%s)
run down codex FAKE_CODEX=down PING_LIMIT=2 ATTACK_LIMIT=20
took=$(( $(date +%s) - start ))
grep -q "no answer within 2s" "$T/out-down/codex-ping.err" && pass "a hung ping says so in its error file" || fail "hung ping left no note"
grep -q "codex: skipped" "$T/out-down/findings.md" && [ "$took" -lt 15 ] && pass "a hung ping skips the round fast (${took}s)" || fail "hung ping not skipped fast (${took}s)"

run hang codex FAKE_CODEX=hang CODEX_CHILD_PID_FILE="$T/timed-out-child" ATTACK_LIMIT=3
grep -q "codex: timeout" "$T/out-hang/findings.md" && pass "a review over the limit is a timeout" || fail "timeout not reported"
child_exited "$T/timed-out-child" && pass "a timed-out reviewer leaves no child processes" || fail "timed-out child still running or never started"

run failed codex FAKE_CODEX=fail
grep -q "codex: failed (exit 1" "$T/out-failed/findings.md" && pass "a failed review is reported as failed" || fail "failed review not reported"

git branch -q base/x HEAD~1
git branch -q --set-upstream-to=base/x
"$SCRIPT" --only codex --base '@{upstream}' --out "$T/out-upstream" > /dev/null 2>&1
grep -q "^- codex: done$" "$T/out-upstream/findings.md" && pass "a base that names the branch's upstream still resolves in the detached review worktree" || fail "upstream base did not resolve for the reviewer"
"$SCRIPT" --only codex --base base/x --out "$T/out-slash" > /dev/null 2>&1
grep -q "commit in $(git rev-parse base/x)..HEAD" "$T/out-slash/findings.md" && pass "a base with a slash reaches the prompt as its commit" || fail "base with a slash lost from the prompt"

run pong-exit-1 codex FAKE_CODEX=pong-exit-1
grep -q "codex: skipped (ping failed" "$T/out-pong-exit-1/findings.md" && pass "a ping that exits non-zero skips the round" || fail "a failed ping still started the review"

mkdir -p "$T/out-shared" && echo keep > "$T/out-shared/merge-reviewer.err"
"$SCRIPT" --base HEAD~1 --out "$T/out-shared" > /dev/null 2>&1
grep -q keep "$T/out-shared/merge-reviewer.err" && pass "a shared output folder keeps other tools' error files" || fail "another tool's error file was deleted"

"$SCRIPT" --only codex --base HEAD~1 --out "$T/out-reuse" > /dev/null 2>&1
env FAKE_CODEX=quota "$SCRIPT" --only codex --base HEAD~1 --out "$T/out-reuse" > /dev/null 2>&1
F="$T/out-reuse/findings.md"
grep -q "codex: skipped" "$F" && ! grep -q "CODEX finding" "$F" && pass "a reused output folder shows no earlier answers" || fail "earlier answers leaked into a reused folder"

start=$(date +%s)
run parallel-codex codex FAKE_SLEEP=4 &
parallel_codex=$!
run parallel-agy agy FAKE_SLEEP=4 &
parallel_agy=$!
wait "$parallel_codex" "$parallel_agy"
took=$(( $(date +%s) - start ))
grep -q "^- codex: done$" "$T/out-parallel-codex/findings.md" && grep -q "^- agy: done$" "$T/out-parallel-agy/findings.md" && [ "$took" -lt 7 ] && pass "rounds with separate output folders run at the same time (${took}s for two 4s reviews)" || fail "attackers did not run in parallel (${took}s)"

run agy-no-quota agy FAKE_AGY=quota
run codex-with-agy-no-quota codex FAKE_AGY=quota
F="$T/out-agy-no-quota/findings.md"
grep -q "^- agy: skipped (ping failed" "$F" && grep -q "^- codex: done$" "$T/out-codex-with-agy-no-quota/findings.md" && grep -q "usage limit" "$T/out-agy-no-quota/agy-ping.err" && pass "agy out of quota is skipped while codex still reviews" || fail "agy ping failure not isolated"

run agy-down agy FAKE_AGY=down PING_LIMIT=2
grep -q "no answer within 2s" "$T/out-agy-down/agy-ping.err" && grep -q "^- agy: skipped" "$T/out-agy-down/findings.md" && pass "a hung agy ping skips agy" || fail "hung agy ping not skipped"

run agy-hang agy FAKE_AGY=hang AGY_CHILD_PID_FILE="$T/agy-timed-out-child" ATTACK_LIMIT=3
run codex-with-agy-hang codex FAKE_AGY=hang
F="$T/out-agy-hang/findings.md"
grep -q "^- agy: timeout$" "$F" && grep -q "^- codex: done$" "$T/out-codex-with-agy-hang/findings.md" && pass "a hung agy review is a timeout and codex is unaffected" || fail "agy timeout not isolated"
child_exited "$T/agy-timed-out-child" && pass "a timed-out agy leaves no child processes" || fail "agy child still running or never started"

run agy-failed agy FAKE_AGY=fail
grep -q "^- agy: failed (exit 1, see agy.err)$" "$T/out-agy-failed/findings.md" && pass "a failed agy review is reported as failed" || fail "failed agy review not reported"
[ "$(cat "$T/agy-failed.exit")" = 0 ] && grep -q "^findings: " "$T/agy-failed.log" && pass "a failed last attacker still gives exit 0 and the summary" || fail "a failed attacker aborted the round (exit $(cat "$T/agy-failed.exit"))"

"$SCRIPT" --base HEAD~1 --out "$T/out-only-agy" --only agy > /dev/null 2>&1
F="$T/out-only-agy/findings.md"
grep -q "^- agy: done$" "$F" && ! grep -q "codex" "$F" && [ ! -e "$T/out-only-agy/codex-ping.err" ] && pass "--only agy runs agy alone" || fail "--only agy ran codex or lost agy"
"$SCRIPT" --base HEAD~1 --out "$T/out-only-codex" --only codex > /dev/null 2>&1
F="$T/out-only-codex/findings.md"
grep -q "^- codex: done$" "$F" && ! grep -q "agy" "$F" && [ ! -e "$T/out-only-codex/agy-ping.err" ] && pass "--only codex runs codex alone" || fail "--only codex ran agy or lost codex"
"$SCRIPT" --base HEAD~1 --out "$T/out-bad-only" --only gemini > /dev/null 2>&1; [ "$?" = 2 ] && pass "an unknown --only value is refused (exit 2)" || fail "bad --only accepted"

# A final line of ATTACK DONE proves the answer is whole.
run no-end agy FAKE_AGY=no-end
run codex-no-end codex FAKE_CODEX=no-end
F="$T/out-no-end/findings.md"
grep -q "^- agy: failed (no ATTACK DONE, see agy.md)$" "$F" && grep -q "^- codex: failed (no ATTACK DONE, see codex.md)$" "$T/out-codex-no-end/findings.md" && grep -q "^AGY finding$" "$F" && pass "an answer without ATTACK DONE is failed, and its text is kept" || fail "unfinished answer marked done or dropped"

# A relative --out must work: each attacker changes directory into its worktree.
(cd "$R" && "$SCRIPT" --base HEAD~1 --out rel-out > /dev/null 2>&1)
F="$R/rel-out/findings.md"
grep -q "^- agy: done$" "$F" && pass "a relative --out gives the agy status" || fail "relative --out lost a status"
rm -rf "$R/rel-out"

# A second run on the same --out must change nothing of the first run's: not its worktree, not its answer.
FAKE_SLEEP=5 "$SCRIPT" --only agy --base HEAD~1 --out "$T/out-overlap" > /dev/null 2>&1 &
first=$!
for attempt in 1 2 3 4 5 6 7 8; do
  [ -s "$T/out-overlap/agy-ping.md" ] && break
  sleep 1
done
"$SCRIPT" --only agy --base HEAD~1 --out "$T/out-overlap" > /dev/null 2>&1; second=$?
[ "$second" = 2 ] && [ -d "$T/out-overlap/wt-agy" ] && pass "an overlapping run is refused (exit 2) and leaves the first run's worktree alone" || fail "overlapping run not refused cleanly (exit $second)"
wait "$first"
grep -q "^- agy: done$" "$T/out-overlap/findings.md" && grep -q "AGY finding" "$T/out-overlap/findings.md" && pass "the first run still finishes with its answer" || fail "an overlapping run broke the first run"

# --only codex and --only agy share findings.md and the output folder: either one blocks the other.
FAKE_SLEEP=5 "$SCRIPT" --only codex --base HEAD~1 --out "$T/out-mixed" > /dev/null 2>&1 &
first=$!
for attempt in 1 2 3 4 5 6 7 8; do
  [ -s "$T/out-mixed/codex-ping.md" ] && break
  sleep 1
done
"$SCRIPT" --only agy --base HEAD~1 --out "$T/out-mixed" > /dev/null 2>&1; second=$?
[ "$second" = 2 ] && [ -s "$T/out-mixed/codex-ping.md" ] && pass "--only agy is refused while --only codex runs in the same folder" || fail "mixed --only overlap not refused (exit $second) or it deleted the first run's files"
wait "$first"
grep -q "^- codex: done$" "$T/out-mixed/findings.md" && ! grep -q "agy" "$T/out-mixed/findings.md" && pass "the first run's findings are untouched" || fail "mixed overlap changed the first run's findings"

# An --out that is a regular file is refused before anything is created or removed.
echo keep > "$T/out-file"
"$SCRIPT" --base HEAD~1 --out "$T/out-file" > "$T/out-file.log" 2>&1; code=$?
[ "$code" = 2 ] && grep -q "cannot use --out" "$T/out-file.log" && [ "$(cat "$T/out-file")" = keep ] && [ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "an --out that is a file is refused (exit 2)" || fail "file as --out not refused cleanly (exit $code)"

# TERM while git is still adding a worktree: the worktree git adds after the signal must go too.
mkdir -p "$T/gitbin"
cat > "$T/gitbin/git" <<EOF4
#!/bin/bash
case "\$*" in *"worktree add"*) sleep 4;; esac
exec "$(command -v git)" "\$@"
EOF4
chmod +x "$T/gitbin/git"
PATH="$T/gitbin:$PATH" "$SCRIPT" --only codex --base HEAD~1 --out "$T/out-setup" > /dev/null 2>&1 &
setup=$!
sleep 2
kill -TERM "$setup"
wait "$setup" 2>/dev/null
sleep 4
[ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "TERM during setup removes the worktree git adds afterwards" || fail "TERM during setup left a worktree behind"
git -C "$R" worktree prune

# A worktree add that fails after git registered the worktree (a failing post-checkout hook) leaves nothing behind.
printf '#!/bin/sh\nexit 1\n' > "$R/.git/hooks/post-checkout"
chmod +x "$R/.git/hooks/post-checkout"
"$SCRIPT" --only agy --base HEAD~1 --out "$T/out-hook" > /dev/null 2>&1; code=$?
rm -f "$R/.git/hooks/post-checkout"
[ "$code" = 2 ] && [ ! -e "$T/out-hook/wt-agy" ] && [ -z "$(git -C "$R" worktree list | sed 1d)" ] && pass "a failed worktree add leaves no worktree behind" || fail "failed worktree add left a worktree (exit $code)"
git -C "$R" worktree prune

# Two rounds started together on a fresh --out: one claims the folder, the other exits 2 and touches nothing.
cat > "$T/gitbin/git" <<EOF6
#!/bin/bash
case "\$*" in *"worktree add"*) sleep 2;; esac
exec "$(command -v git)" "\$@"
EOF6
PATH="$T/gitbin:$PATH" "$SCRIPT" --base HEAD~1 --out "$T/out-race" > /dev/null 2>&1 &
raceA=$!
PATH="$T/gitbin:$PATH" "$SCRIPT" --base HEAD~1 --out "$T/out-race" > /dev/null 2>&1 &
raceB=$!
wait "$raceA"; codeA=$?
wait "$raceB"; codeB=$?
F="$T/out-race/findings.md"
[ "$(printf '%s\n' "$codeA" "$codeB" | sort | tr '\n' ' ')" = "0 2 " ] && grep -q "^- agy: done$" "$F" && [ ! -e "$T/out-race/.lock" ] && pass "of two simultaneous rounds one runs and the other is refused (exits $codeA and $codeB)" || fail "simultaneous rounds not exclusive (exits $codeA and $codeB)"

# A cancelled round must not leave the previous round's findings.
"$SCRIPT" --only agy --base HEAD~1 --out "$T/out-cancel" > /dev/null 2>&1
FAKE_SLEEP=5 "$SCRIPT" --only agy --base HEAD~1 --out "$T/out-cancel" > /dev/null 2>&1 &
cancel=$!
for attempt in 1 2 3 4 5 6 7 8; do
  [ -d "$T/out-cancel/wt-agy" ] && [ -s "$T/out-cancel/agy-ping.md" ] && break
  sleep 1
done
kill -TERM "$cancel"
wait "$cancel" 2>/dev/null
[ ! -e "$T/out-cancel/findings.md" ] && [ ! -e "$T/out-cancel/.lock" ] && pass "a cancelled round leaves no earlier findings.md and releases the folder" || fail "stale findings.md or lock after a cancelled round"

# A missing or empty agy prompt file means agy gets no review call, and codex is unaffected.
for broken in missing empty; do
  rm -rf "$T/skill-noprompt" "$T/noprompt-child"
  cp -R "$HERE" "$T/skill-noprompt" && rm "$T/skill-noprompt/prompts/agy.md"
  [ "$broken" = empty ] && : > "$T/skill-noprompt/prompts/agy.md"
  FAKE_AGY=hang AGY_CHILD_PID_FILE="$T/noprompt-child" "$T/skill-noprompt/attack-round.sh" --base HEAD~1 --out "$T/out-noprompt-$broken" > /dev/null 2>&1
  "$T/skill-noprompt/attack-round.sh" --only codex --base HEAD~1 --out "$T/out-codex-noprompt-$broken" > /dev/null 2>&1
  F="$T/out-noprompt-$broken/findings.md"
  grep -q "^- agy: failed (no prompt)$" "$F" && grep -q "^- codex: done$" "$T/out-codex-noprompt-$broken/findings.md" && [ ! -e "$T/noprompt-child" ] && pass "a $broken agy prompt fails agy without a review call" || fail "agy reviewed with a $broken prompt file"
done

# A prompt file that exists but cannot be read stops both attackers before any review call.
if [ "$(id -u)" = 0 ]; then echo "note: running as root, skipping the unreadable common.md test"; else
  rm -rf "$T/skill-noread" "$T/noread-codex-child" "$T/noread-agy-child"
  cp -R "$HERE" "$T/skill-noread" && chmod 000 "$T/skill-noread/prompts/common.md"
  FAKE_CODEX=hang FAKE_AGY=hang CODEX_CHILD_PID_FILE="$T/noread-codex-child" AGY_CHILD_PID_FILE="$T/noread-agy-child" "$T/skill-noread/attack-round.sh" --base HEAD~1 --out "$T/out-noread" > /dev/null 2>&1
  FAKE_CODEX=hang CODEX_CHILD_PID_FILE="$T/noread-codex-child" "$T/skill-noread/attack-round.sh" --only codex --base HEAD~1 --out "$T/out-codex-noread" > /dev/null 2>&1
  F="$T/out-noread/findings.md"
  chmod 644 "$T/skill-noread/prompts/common.md"
  grep -q "^- agy: failed (no prompt)$" "$F" && grep -q "^- codex: failed (no prompt)$" "$T/out-codex-noread/findings.md" && [ ! -e "$T/noread-codex-child" ] && [ ! -e "$T/noread-agy-child" ] && pass "an unreadable common.md fails both attackers without a review call" || fail "an attacker reviewed with an empty prompt"
fi

# A findings.md that cannot be written is a failed round, not a silent success.
mkdir -p "$T/out-nowrite/findings.md"
"$SCRIPT" --only codex --base HEAD~1 --out "$T/out-nowrite" > "$T/nowrite.log" 2>&1; code=$?
[ "$code" != 0 ] && ! grep -q "^findings:" "$T/nowrite.log" && pass "an unwritable findings.md exits nonzero" || fail "unwritable findings.md reported as success (exit $code)"

# ATTACK DONE must close the answer; the ping must be exactly pong.
run partial agy FAKE_AGY=partial
run codex-partial codex FAKE_CODEX=partial
F="$T/out-partial/findings.md"
grep -q "^- agy: failed (no ATTACK DONE" "$F" && grep -q "^- codex: failed (no ATTACK DONE" "$T/out-codex-partial/findings.md" && pass "ATTACK DONE before more text does not close the answer" || fail "a mid-answer ATTACK DONE passed"
run chatty agy FAKE_AGY=chatty
run codex-chatty codex FAKE_CODEX=chatty
F="$T/out-chatty/findings.md"
grep -q "^- agy: skipped (ping failed" "$F" && grep -q "^- codex: skipped (ping failed" "$T/out-codex-chatty/findings.md" && [ ! -e "$T/out-chatty/agy.md" ] && [ ! -e "$T/out-codex-chatty/codex.md" ] && pass "a ping that only mentions pong skips the attacker" || fail "a chatty ping passed"

# A status that cannot be read shows as failed, never as a blank.
mkdir -p "$T/out-nostatus/agy.status"
"$SCRIPT" --base HEAD~1 --out "$T/out-nostatus" > /dev/null 2>&1
grep -q "^- agy: failed (no status)$" "$T/out-nostatus/findings.md" && pass "an unreadable status shows as failed (no status)" || fail "blank status line"

echo c >> f.txt
run dirty codex
[ "$(cat "$T/dirty.exit")" = 2 ] && pass "uncommitted changes refused (exit 2)" || fail "dirty tree not refused"
git checkout -q f.txt

echo
[ "$FAILS" = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
