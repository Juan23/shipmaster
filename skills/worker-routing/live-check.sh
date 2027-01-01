#!/bin/bash
# Astra uses one app live on one iPhone simulator, through Maestro. The report is in <log>.final.
# Usage: live-check.sh <simulator udid> <log file> <brief file>
set -u
[ $# -eq 3 ] || { echo "usage: live-check.sh <simulator-udid> <log> <brief-file>" >&2; exit 2; }
UDID=$1; LOG=$2; BRIEF=$3
[ -s "$BRIEF" ] || { echo "live-check: no brief at $BRIEF" >&2; exit 2; }
MAESTRO=$HOME/.local/share/maestro-2.11.0
JAVA=/opt/homebrew/opt/openjdk/libexec/openjdk.jdk/Contents/Home
# Maestro's agent server drives every iPhone through port 22087, so a second check would control the first phone.
# The lock covers the seconds before the port opens. It lives as long as file descriptor 9 of this run.
exec 9>"${LIVE_CHECK_LOCK:-$(getconf DARWIN_USER_TEMP_DIR)astra-live-check.lock}"
if ! /usr/bin/lockf -s -t 0 9 || lsof -nP -iTCP:22087 -sTCP:LISTEN >/dev/null; then
  echo "live-check: another live check runs on this Mac" >&2; exit 3
fi
RUN=$LOG.run; mkdir -p "$RUN"
M=mcp_servers.maestro
APPROVALS=()
for tool in take_screenshot inspect_screen run cheat_sheet; do APPROVALS+=(-c "$M.tools.$tool.approval_mode=\"approve\""); done
MEDIA_CHECK=1 exec "$(dirname "$0")/run-external.sh" "$LOG" 5 codex exec -m gpt-6.3-astra -c model_reasoning_effort=medium \
  --sandbox read-only --skip-git-repo-check -C "$RUN" \
  -c "$M.command=\"$MAESTRO/maestro/bin/maestro\"" -c "$M.args=[\"--device\",\"$UDID\",\"mcp\",\"--no-viewer\",\"--working-dir\",\"$RUN\"]" \
  -c "$M.env={JAVA_HOME=\"$JAVA\",MAESTRO_OPTS=\"-Duser.home=$MAESTRO/home\",MAESTRO_CLI_NO_ANALYTICS=\"1\",PATH=\"$JAVA/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin\"}" \
  -c "$M.enabled_tools=[\"take_screenshot\",\"inspect_screen\",\"run\",\"cheat_sheet\"]" \
  -c "$M.required=true" -c "$M.startup_timeout_sec=60" -c "$M.tool_timeout_sec=120" "${APPROVALS[@]}" \
  -o "$LOG.final" --json -- "Use only the simulator $UDID. $(cat "$BRIEF")"
