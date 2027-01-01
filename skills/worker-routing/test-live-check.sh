#!/bin/bash
# Tests live-check.sh with a fake codex and a free port; no real model or simulator.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
FAILS=0
printf '#!/bin/bash\necho started >> "%s/started"\necho "$*" > "%s/args"\necho "${MEDIA_CHECK:-}" > "%s/media"\nsleep 3\n' "$T" "$T" "$T" > "$T/codex"
printf '#!/bin/bash\nexit 1\n' > "$T/lsof"
chmod +x "$T/codex" "$T/lsof"; echo brief > "$T/brief"
export PATH="$T:$PATH" LIVE_CHECK_LOCK="$T/lock"

# Catches: two checks that start together, where the second one controls the first phone.
"$HERE/live-check.sh" phone-a "$T/a.log" "$T/brief" & first=$!
sleep 1
"$HERE/live-check.sh" phone-b "$T/b.log" "$T/brief" 2>/dev/null; second=$?
wait "$first"; a=$?
[ "$second" = 3 ] && [ "$(wc -l < "$T/started")" -eq 1 ] && echo "ok: a second check is refused while the first one runs" \
  || { echo "FAIL: second check exit $second, codex started $(wc -l < "$T/started") times"; FAILS=1; }
[ "$a" = 0 ] || { echo "FAIL: first check exit $a"; FAILS=1; }
"$HERE/live-check.sh" phone-b "$T/b.log" "$T/brief"; c=$?
[ "$c" = 0 ] && echo "ok: the next check runs after the first one ends" || { echo "FAIL: next check exit $c"; FAILS=1; }
# Catches: a report that looks complete although Maestro did not start and Astra never saw the phone.
grep -q 'mcp_servers.maestro.required=true' "$T/args" && echo "ok: the check stops when Maestro does not start" \
  || { echo "FAIL: codex runs on without Maestro"; FAILS=1; }
# Catches: a live check that stops at the Codex reserve, which does not apply to media checks.
[ "$(cat "$T/media")" = 1 ] && echo "ok: the check may use the Codex reserve" || { echo "FAIL: the check stops at the Codex reserve"; FAILS=1; }
# Catches: Astra picks another running phone, or asks which one, because the brief does not name it.
grep -q 'Use only the simulator phone-b' "$T/args" && echo "ok: Astra gets the phone id" || { echo "FAIL: the brief names no phone"; FAILS=1; }
# Catches: a check that starts while another Maestro run, which holds no lock, already drives a phone.
printf '#!/bin/bash\nexit 0\n' > "$T/lsof"
"$HERE/live-check.sh" phone-c "$T/c.log" "$T/brief" 2>/dev/null; d=$?
[ "$d" = 3 ] && echo "ok: a check is refused while Maestro's port is in use" || { echo "FAIL: check on a busy port exit $d"; FAILS=1; }
exit "$FAILS"
