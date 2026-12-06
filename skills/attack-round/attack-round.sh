#!/bin/bash
# Attack round: a read-only Codex (Sol) reviewer on the committed branch of an agy build,
# alongside the Claude merge-reviewer. Finishes within the ping limit plus the time limit, with whatever arrived.
# Usage: attack-round.sh --base <ref> [--out <dir>]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
CODEX_BIN="${CODEX_BIN:-codex}"
LIMIT="${ATTACK_LIMIT:-1200}"
PING_LIMIT="${PING_LIMIT:-120}"
TIMED_OUT=142 # exit status of a process killed by the perl alarm (128 + SIGALRM)

BASE="" OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE="$2"; shift 2;;
    --out) OUT="$2"; shift 2;;
    *) echo "unknown option: $1" >&2; exit 2;;
  esac
done
[ -n "$BASE" ] || { echo "usage: attack-round.sh --base <ref> [--out dir]" >&2; exit 2; }

REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not in a git repository" >&2; exit 2; }
git -C "$REPO" diff --quiet HEAD || { echo "commit your changes first: the round reviews a commit" >&2; exit 2; }
SHA="$(git -C "$REPO" rev-parse HEAD)"
# The commit, not the name: a name such as @{upstream} means nothing in the detached review worktree.
BASE_SHA="$(git -C "$REPO" rev-parse --verify -q "$BASE^{commit}")" || { echo "unknown base: $BASE" >&2; exit 2; }
OUT="${OUT:-${TMPDIR:-/tmp}/attack-round-${SHA:0:8}}"
mkdir -p "$OUT"
# A reused folder must not show an earlier run's outputs under this run's status lines.
rm -f "$OUT"/codex.md "$OUT"/ping.md "$OUT"/codex-ping.err "$OUT"/codex.err
WT="$OUT/wt"

# The read-only sandbox already blocks writes; the detached worktree pins the review to this commit.
git -C "$REPO" worktree add -q --detach "$WT" "$SHA" || exit 2
cleanup() { git -C "$REPO" worktree remove --force "$WT" 2>/dev/null; }
trap cleanup EXIT

# Run each command in its own process group so its children also stop at the limit.
limited() {
  local secs="$1"; shift
  perl -e '
    my $secs = shift;
    my $pid = fork() // exit 1;
    if ($pid == 0) { setpgrp(0, 0); exec @ARGV or exit 127; }
    $SIG{TERM} = $SIG{HUP} = sub { kill "KILL", -$pid; exit 143; };  # a stopped round must not leave the model running
    local $SIG{ALRM} = sub { kill "KILL", -$pid; waitpid($pid, 0); exit 142; };
    alarm $secs;
    waitpid($pid, 0);
    exit($? & 127 ? 128 + ($? & 127) : $? >> 8);
  ' "$secs" "$@" < /dev/null
}

common_prompt() {
  local text; text="$(cat "$HERE/prompts/common.md")"
  printf '%s\n' "${text//\{\{BASE\}\}/$BASE_SHA}"
}

codex_run() { # codex_run <seconds> <prompt> <answer file> <error file>
  (cd "$WT" && limited "$1" "$CODEX_BIN" exec -m gpt-6.2-sol -c model_reasoning_effort=medium --sandbox read-only \
    --skip-git-repo-check --ephemeral -o "$3" "$2" > /dev/null 2> "$4")
}

codex_run "$PING_LIMIT" "Reply with just: pong" "$OUT/ping.md" "$OUT/codex-ping.err"; ping=$?
[ "$ping" = "$TIMED_OUT" ] && echo "no answer within ${PING_LIMIT}s" >> "$OUT/codex-ping.err"
if [ "$ping" = 0 ] && grep -q pong "$OUT/ping.md" 2>/dev/null; then
  codex_run "$LIMIT" "$(common_prompt)" "$OUT/codex.md" "$OUT/codex.err"; code=$?
  if [ "$code" = "$TIMED_OUT" ]; then status=timeout
  elif [ "$code" = 0 ] && [ -s "$OUT/codex.md" ]; then status=done
  else rm -f "$OUT/codex.md"; status="failed (exit $code, see codex.err)"; fi
else
  status="skipped (ping failed, see codex-ping.err)"
fi

{
  echo "# Attack round on ${SHA:0:8} (base $BASE)"
  echo
  echo "- codex: $status"
  [ -s "$OUT/codex.md" ] && { echo; echo "## codex"; echo; cat "$OUT/codex.md"; }
} > "$OUT/findings.md"
sed '/^## /,$d' "$OUT/findings.md" | grep '^-\|^#'
echo "findings: $OUT/findings.md"
