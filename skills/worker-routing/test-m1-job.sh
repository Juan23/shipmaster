#!/bin/bash
# Tests m1-job.sh with throwaway repositories; no real machine or model.
set -u
JOB="$(cd "$(dirname "$0")" && pwd)/m1-job.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export M1_JOBS="$T/jobs" GIT_CONFIG_GLOBAL=/dev/null GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export HOME="$T/home"; AGY="$HOME/.gemini/antigravity-cli"
mkdir -p "$HOME/.local/bin" "$AGY"
for tool in claude agy; do printf '#!/bin/sh\necho "%s $*" >> "$HOME/calls"\n' $tool > "$HOME/.local/bin/$tool"; chmod +x "$HOME/.local/bin/$tool"; done
sqlite3 "$AGY/conversation_summaries.db" "pragma journal_mode=wal; create table conversation_summaries (conversation_id text, workspace_uris text);
  insert into conversation_summaries values ('mine-1','[\"file://$M1_JOBS/pushed/wt\"]'),('mine-2','[\"file://$M1_JOBS/pushed/wt\"]'),('other','[\"file://$M1_JOBS/pushed-2/wt\"]');" >/dev/null
rm -f "$AGY"/*.db-wal "$AGY"/*.db-shm  # agy leaves the database like this when it closes
FAILS=0
check() { if eval "$2"; then echo "ok: $1"; else echo "FAIL: $1"; FAILS=$((FAILS + 1)); fi; }
age() { find "$1" -exec touch -h -t 202001010000 {} +; }

git init -q --bare "$T/remote.git"
git clone -q "$T/remote.git" "$T/repo" 2>/dev/null
( cd "$T/repo" && git checkout -q -b main && echo a > a && git add a && git commit -q -m a && git push -q origin main && git config status.showUntrackedFiles no )

D=$("$JOB" new pushed "$T/repo" origin/main)
[ -n "$D" ] || { echo "FAIL: new printed no folder"; exit 1; }
check "new prints the job folder, with the code in wt" '[ "$D" = "$M1_JOBS/pushed" ] && [ -f "$D/wt/a" ]'
check "caches go in the jobs temporary folder, the only place besides wt where the Codex sandbox can write" '( . "$D/env" && [ "$TMPDIR" = "$D/tmp" ] && [ -d "$TMPDIR" ] && [[ "$npm_config_cache" = "$TMPDIR"/* ]] && [[ "$GRADLE_USER_HOME" = "$TMPDIR"/* ]] )'
check "Claude Code keeps its own scratch files in the job, because it does not use TMPDIR" '( . "$D/env" && [ "$CLAUDE_CODE_TMPDIR" = "$D/tmp" ] )'
( cd "$D/wt" && git checkout -q -b work && echo b > b && git add b && git commit -q -m b && git push -q origin work )
echo log > "$D/log"; mkdir -p "$HOME/.claude/projects/$(echo "$D/wt" | tr -c 'a-zA-Z0-9\n' -)"
"$JOB" end pushed
check "end removes the folder and the worktree record" '[ ! -e "$D" ] && ! git -C "$T/repo" worktree list | grep -q pushed && [ -z "$(git -C "$T/repo" branch --list "m1/*")" ]'
check "end removes the records that Claude and agy keep of this job, and of no other" '[ "$(cat "$HOME/calls")" = "claude purge --yes $D/wt
agy conversations clean --yes mine-1 mine-2" ]'
"$JOB" end pushde 2>/dev/null; code=$?
check "a mistyped name is an error" '[ $code = 1 ]'

D=$("$JOB" new unsaved "$T/repo" origin/main); echo c > "$D/wt/c"
"$JOB" end unsaved 2>/dev/null; code=$?
check "end refuses while a file is not committed" '[ $code = 3 ] && [ -f "$D/wt/c" ]'
( cd "$D/wt" && git add c && git commit -q -m c )
"$JOB" end unsaved 2>/dev/null; code=$?
check "end refuses while a commit is not pushed" '[ $code = 3 ] && [ -f "$D/wt/c" ]'

D=$("$JOB" new moved "$T/repo" origin/main)
( cd "$D/wt" && echo d > d && git add d && git commit -q -m d && git checkout -q origin/main )
"$JOB" end moved 2>/dev/null; code=$?
check "end refuses while a commit that the worker moved away from is not pushed" '[ $code = 3 ] && [ -d "$D/wt" ]'

"$JOB" new forgotten >/dev/null; "$JOB" new running >/dev/null
age "$M1_JOBS/forgotten"; age "$M1_JOBS/unsaved"
"$JOB" new next >/dev/null 2>"$T/err"
check "new removes a job that a crash left behind" '[ ! -e "$M1_JOBS/forgotten" ]'
check "new keeps a job that is still active" '[ -d "$M1_JOBS/running" ]'
check "new keeps and names a forgotten job with unpushed work" '[ -f "$M1_JOBS/unsaved/wt/c" ] && grep -q "$M1_JOBS/unsaved" "$T/err"'

"$JOB" new retry "$T/repo" no-such-ref >/dev/null 2>&1
check "a job that could not get its code leaves no folder" '[ ! -e "$M1_JOBS/retry" ]'

mkdir "$T/keep"
"$JOB" end ../keep 2>/dev/null
check "a name cannot point outside the jobs folder" '[ -d "$T/keep" ]'

echo; [ "$FAILS" = 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
