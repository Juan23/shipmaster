#!/bin/bash
# Gives each job on the m1air one folder for its code, brief, log, report, temporary files and caches, so that one command removes all of it.
# Usage: m1-job.sh new <name> [<repo> <ref>]  prints the folder; load <folder>/env before the work; with a repo, the code is in <folder>/wt on branch m1/<name>
#        m1-job.sh end <name>                 removes the folder and the records Claude and agy keep of it; exit 3 while wt holds work that is not on the remote
set -euo pipefail
ROOT=${M1_JOBS:-$HOME/Projects/m1-jobs}  # not the system temp folder: macOS empties that and would delete unpushed work
FORGOTTEN_MINUTES=1440
PATH=$HOME/.local/bin:$PATH  # ssh without a login shell does not find claude and agy

usage() { sed -n '3,4s/^# //p' "$0" >&2; exit 2; }

job_branch() { git -C "$1/wt" rev-parse --quiet --verify --symbolic-full-name "refs/heads/m1/${1##*/}"; }

# A git error counts as unsaved.
unsaved() {
  local files commits
  [ -e "$1/wt" ] || return 1
  files=$(git -C "$1/wt" status --porcelain --untracked-files=normal) || return 0
  commits=$(git -C "$1/wt" rev-list --max-count=1 HEAD $(job_branch "$1") --not --remotes) || return 0
  [ -n "$files$commits" ]
}

remove_records() {
  local agy_db=$HOME/.gemini/antigravity-cli/conversation_summaries.db ids=  # sqlite cannot open this WAL database with -readonly while agy is closed
  if [ -d "$HOME/.claude/projects/${1//[^a-zA-Z0-9]/-}" ]; then
    claude purge --yes "$1" >/dev/null 2>&1 || echo "LEFT: Claude's records of $1" >&2
  fi
  [ ! -f "$agy_db" ] || ids=$(sqlite3 "$agy_db" "select conversation_id from conversation_summaries where workspace_uris = '[\"file://$1\"]'") || echo "LEFT: agy's records of $1" >&2
  # Without an id, agy could match every conversation.
  [ -z "$ids" ] || agy conversations clean --yes $ids >/dev/null || echo "LEFT: agy's records of $1" >&2
}

end_job() {
  local repo branch
  if unsaved "$1"; then echo "KEPT, work is not on the remote: $1" >&2; return 3; fi
  if [ -e "$1/wt" ]; then
    remove_records "$1/wt"
    repo=$(git -C "$1/wt" rev-parse --path-format=absolute --git-common-dir)
    branch=$(job_branch "$1") || true
    git --git-dir="$repo" worktree remove --force "$1/wt"
    [ -z "$branch" ] || git --git-dir="$repo" update-ref -d "$branch"
  fi
  rm -rf "$1"
}

end_forgotten_jobs() {
  local job
  for job in "$ROOT"/*/; do
    job=${job%/}
    [ -d "$job" ] && [ -z "$(find "$job" -mmin -$FORGOTTEN_MINUTES -print -quit)" ] || continue
    end_job "$job" || true
  done
}

[ $# -ge 2 ] && [[ $2 =~ ^[a-z0-9][a-z0-9-]*$ ]] || usage
JOB=$ROOT/$2
case $1 in
  new)
    [ $# = 2 ] || [ $# = 4 ] || usage
    end_forgotten_jobs
    mkdir -p "$ROOT"; mkdir "$JOB" "$JOB/tmp"
    # The caches are in tmp because the Codex sandbox can write only there and in wt.
    cat > "$JOB/env" <<ENV
export JOB="$JOB" TMPDIR="$JOB/tmp" CLAUDE_CODE_TMPDIR="$JOB/tmp" npm_config_cache="$JOB/tmp/npm" GRADLE_USER_HOME="$JOB/tmp/gradle"
export GRADLE_OPTS="-Dorg.gradle.daemon=false"
ENV
    [ $# = 2 ] || git -C "$3" worktree add -q --no-track -b "m1/$2" "$JOB/wt" "$4" >&2 || { rm -rf "$JOB"; exit 1; }
    echo "$JOB" ;;
  end)
    [ -d "$JOB" ] || { echo "No job folder: $JOB" >&2; exit 1; }
    end_job "$JOB" ;;
  *) usage ;;
esac
