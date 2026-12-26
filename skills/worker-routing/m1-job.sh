#!/bin/bash
# Gives each job on the m1air one folder for its code, brief, log, report, temporary files and caches, so that one command removes all of it.
# Usage: m1-job.sh new <name> [<repo> <ref>]  prints the folder; load <folder>/env before the work; with a repo, the code is in <folder>/wt
#        m1-job.sh end <name>                 removes the folder; exit 3 while wt holds work that is not on the remote
set -euo pipefail
ROOT=${M1_JOBS:-$HOME/Projects/m1-jobs}  # not the system temp folder: macOS empties that and would delete unpushed work
FORGOTTEN_MINUTES=1440

usage() { sed -n '3,4s/^# //p' "$0" >&2; exit 2; }

unsaved() {
  [ -e "$1/wt/.git" ] || return 1
  [ -n "$(git -C "$1/wt" status --porcelain)" ] || [ -z "$(git -C "$1/wt" branch -r --contains HEAD)" ]
}

end_job() {
  if unsaved "$1"; then echo "KEPT, work is not on the remote: $1" >&2; return 3; fi
  if [ -e "$1/wt/.git" ]; then
    git --git-dir="$(git -C "$1/wt" rev-parse --path-format=absolute --git-common-dir)" worktree remove --force "$1/wt"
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

[ $# -ge 2 ] && [[ $2 =~ ^[a-z0-9][a-z0-9_-]*$ ]] || usage
JOB=$ROOT/$2
case $1 in
  new)
    [ $# = 2 ] || [ $# = 4 ] || usage
    end_forgotten_jobs
    mkdir -p "$ROOT"; mkdir "$JOB" "$JOB/tmp"
    cat > "$JOB/env" <<ENV
export JOB="$JOB" TMPDIR="$JOB/tmp" npm_config_cache="$JOB/tmp/npm" GRADLE_USER_HOME="$JOB/tmp/gradle"
export GRADLE_OPTS="-Dorg.gradle.daemon=false"
ENV
    [ $# = 2 ] || git -C "$3" worktree add -q --detach "$JOB/wt" "$4" >&2 || { rm -rf "$JOB"; exit 1; }
    echo "$JOB" ;;
  end) [ ! -d "$JOB" ] || end_job "$JOB" ;;
  *) usage ;;
esac
