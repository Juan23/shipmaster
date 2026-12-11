#!/bin/bash
# Attack round: agy (Neon) by default, or Codex (Sol) with --only codex, reviews the committed branch read-only,
# alongside the Claude merge-reviewer. Finishes within the ping limit plus the time limit, with whatever arrived.
# Usage: attack-round.sh --base <ref> [--out <dir>] [--only codex|agy]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
CODEX_BIN="${CODEX_BIN:-codex}"
AGY_BIN="${AGY_BIN:-agy}"
AGY_MODEL=gemini-4-neon-high
LIMIT="${ATTACK_LIMIT:-1200}"
PING_LIMIT="${PING_LIMIT:-120}"
TIMED_OUT=142 # exit status of a process killed by the perl alarm (128 + SIGALRM)

BASE="" OUT="" ATTACKERS="agy"
while [ $# -gt 0 ]; do
  case "$1" in
    --base) BASE="$2"; shift 2;;
    --out) OUT="$2"; shift 2;;
    --only) case "$2" in codex|agy) ATTACKERS="$2";; *) echo "--only takes codex or agy" >&2; exit 2;; esac; shift 2;;
    *) echo "unknown option: $1" >&2; exit 2;;
  esac
done
[ -n "$BASE" ] || { echo "usage: attack-round.sh --base <ref> [--out <dir>] [--only codex|agy] (default: agy)" >&2; exit 2; }

REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "not in a git repository" >&2; exit 2; }
git -C "$REPO" diff --quiet HEAD || { echo "commit your changes first: the round reviews a commit" >&2; exit 2; }
SHA="$(git -C "$REPO" rev-parse HEAD)"
# The commit, not the name: a name such as @{upstream} means nothing in the detached review worktree.
BASE_SHA="$(git -C "$REPO" rev-parse --verify -q "$BASE^{commit}")" || { echo "unknown base: $BASE" >&2; exit 2; }
OUT="${OUT:-${TMPDIR:-/tmp}/attack-round-${SHA:0:8}}"
mkdir -p "$OUT" && OUT="$(cd "$OUT" && pwd)" || { echo "cannot use --out $OUT as a folder" >&2; exit 2; }
LOCKED="" ADDED=""
# Two forces: a run killed hard can leave a locked worktree.
cleanup() {
  for who in $ADDED; do git -C "$REPO" worktree remove -f -f "$OUT/wt-$who" 2>/dev/null; done
  [ -z "$LOCKED" ] || rmdir "$OUT/.lock"
}
trap cleanup EXIT
trap 'exit 143' TERM HUP INT # bash runs this after the running git exits, so cleanup sees the finished worktree

# One round per folder: mkdir is the atomic claim, so a second round touches nothing here.
# shortcut: a TERM between mkdir and LOCKED=1 leaves the lock behind, and the next round's refusal names it; upgrade by claiming the lock in a trap-safe step if that ever happens.
mkdir "$OUT/.lock" 2>/dev/null && LOCKED=1 || { echo "a round is already running in $OUT; if none is, delete $OUT/.lock" >&2; exit 2; }
for who in codex agy; do
  [ ! -e "$OUT/wt-$who" ] || { echo "a killed round left $OUT/wt-$who: run git worktree remove -f -f $OUT/wt-$who (or git worktree prune)" >&2; exit 2; }
done
# A reused folder must not show an earlier run's outputs under this run's status lines.
rm -f "$OUT/findings.md"
for who in codex agy; do
  rm -f "$OUT/$who.md" "$OUT/$who.err" "$OUT/$who.status" "$OUT/$who-ping.md" "$OUT/$who-ping.err"
done
# Each attacker gets its own detached worktree: it pins the review to this commit, and neither sees the other's files.
for who in $ATTACKERS; do
  ADDED="$ADDED $who" # kept when the add fails: git may have registered the worktree before a hook failed
  git -C "$REPO" worktree add -q --detach "$OUT/wt-$who" "$SHA" || exit 2
done

# Run each command in its own process group so its children also stop at the limit.
limited() {
  local secs="$1"; shift
  perl -e '
    my $secs = shift;
    my $pid = fork() // exit 1;
    if ($pid == 0) { setpgrp(0, 0); exec @ARGV or exit 127; }
    # shortcut: a TERM before this line kills the wrapper but not its reviewer; the window is microseconds; upgrade by setting the handler before the fork if it ever matters
    $SIG{TERM} = $SIG{HUP} = sub { kill "KILL", -$pid; exit 143; };  # a stopped round must not leave the model running
    local $SIG{ALRM} = sub { kill "KILL", -$pid; waitpid($pid, 0); exit 142; };
    alarm $secs;
    waitpid($pid, 0);
    exit($? & 127 ? 128 + ($? & 127) : $? >> 8);
  ' "$secs" "$@" < /dev/null
}

prompt_for() { # prompt_for <attacker>: fails when a prompt file is missing, empty or unreadable, so no attacker runs without its rules
  [ -s "$HERE/prompts/common.md" ] || return 1
  local text; text="$(cat "$HERE/prompts/common.md")" || return 1
  printf '%s\n' "${text//\{\{BASE\}\}/$BASE_SHA}"
  if [ "$1" = agy ]; then [ -s "$HERE/prompts/agy.md" ] && cat "$HERE/prompts/agy.md" || return 1; fi
}

ask() { # ask <attacker> <seconds> <ping|review> <prompt> <answer file> <error file>
  local who="$1" secs="$2" kind="$3" prompt="$4" answer="$5" err="$6"
  cd "$OUT/wt-$who" || return 1
  case "$who" in
    codex) limited "$secs" "$CODEX_BIN" exec -m gpt-6.2-sol -c model_reasoning_effort=medium --sandbox read-only \
      --skip-git-repo-check --ephemeral -o "$answer" "$prompt" > /dev/null 2> "$err";;
    agy) local tail=(--print-timeout 0 --output-format text)
      [ "$kind" = ping ] && tail=(--print-timeout 60s)
      limited "$secs" "$AGY_BIN" -p "$prompt" --model "$AGY_MODEL" --mode accept-edits "${tail[@]}" > "$answer" 2> "$err";;
  esac
}

last_line() { # the last non-empty line, trimmed
  grep -v '^[[:space:]]*$' "$1" 2>/dev/null | tail -n 1 | sed 's/^[[:space:]]*//; s/[[:space:]]*$//'
}

attack_one() { # attack_one <attacker>: runs in a subshell and leaves its status in $OUT/<attacker>.status
  local who="$1" ping code status prompt
  ask "$who" "$PING_LIMIT" ping "Reply with just: pong" "$OUT/$who-ping.md" "$OUT/$who-ping.err"; ping=$?
  [ "$ping" = "$TIMED_OUT" ] && echo "no answer within ${PING_LIMIT}s" >> "$OUT/$who-ping.err"
  if [ "$ping" = 0 ] && [ "$(last_line "$OUT/$who-ping.md")" = pong ]; then
    prompt="$(prompt_for "$who")" || { echo "failed (no prompt)" > "$OUT/$who.status"; return; }
    ask "$who" "$LIMIT" review "$prompt" "$OUT/$who.md" "$OUT/$who.err"; code=$?
    if [ "$code" = "$TIMED_OUT" ]; then status=timeout
    elif [ "$code" = 0 ] && [ -s "$OUT/$who.md" ]; then
      if [ "$(last_line "$OUT/$who.md")" = "ATTACK DONE" ]; then status=done; else status="failed (no ATTACK DONE, see $who.md)"; fi
    else rm -f "$OUT/$who.md"; status="failed (exit $code, see $who.err)"; fi
  else
    status="skipped (ping failed, see $who-ping.err)"
  fi
  echo "$status" > "$OUT/$who.status"
}

# Job control gives each worker its own process group: a signal to the group stops the worker and its wrapper together.
set -m
stop_round() { for p in $(jobs -p); do kill -TERM -- "-$p" 2>/dev/null; done; exit 143; }
trap stop_round TERM HUP INT

for who in $ATTACKERS; do
  attack_one "$who" &
done
wait

{
  echo "# Attack round on ${SHA:0:8} (base $BASE)"
  echo
  for who in $ATTACKERS; do
    status="$(cat "$OUT/$who.status" 2>/dev/null)"
    echo "- $who: ${status:-failed (no status)}"
  done
  for who in $ATTACKERS; do
    if [ -s "$OUT/$who.md" ]; then echo; echo "## $who"; echo; cat "$OUT/$who.md"; fi
  done
} > "$OUT/findings.md" || exit 1
sed '/^## /,$d' "$OUT/findings.md" | grep '^-\|^#'
echo "findings: $OUT/findings.md"
