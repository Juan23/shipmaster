#!/usr/bin/env python3
"""Live quota left for the Codex (Astra) and agy (Gemini) tiers, with a dispatch verdict for each.

Codex keeps a floor (owner, 2026-12-31): no new task at the soft limit, and run-external.sh stops a running worker at the hard limit.
An Astra media check has no floor (owner, 2026-12-31): the `codex-media-check` line gives its verdict.
agy runs its windows to empty. `--codex-spent` exits 0 only when Codex is at its hard limit."""
import json, re, subprocess, sys, threading
from datetime import datetime, timezone


# % left
CODEX_SOFT = 14
CODEX_HARD = 10


def verdict(left, floor=0):
    return "ok" if left > floor else "skip"


def tightest(limits):
    """The Codex window with the least quota left decides the verdict."""
    names = {300: "5-hour", 10080: "weekly", None: "unknown"}
    windows = []
    for window in (limits.get("primary"), limits.get("secondary")):
        if window is None:
            continue
        minutes = window.get("windowDurationMins")
        resets = datetime.fromtimestamp(window["resetsAt"], timezone.utc).isoformat()
        windows.append((100 - window["usedPercent"], resets, names.get(minutes, f"{minutes}-min")))
    if not windows:
        raise RuntimeError("codex returned no rate limit windows")
    return min(windows)


def codex():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "usage-check", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read"}]
    p = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    timer = threading.Timer(30, p.kill)
    timer.start()
    try:
        p.stdin.write("".join(json.dumps(m) + "\n" for m in msgs))
        p.stdin.flush()
        for line in p.stdout:
            msg = json.loads(line)
            if msg.get("id") == 2:
                left, resets, window = tightest(msg["result"]["rateLimits"])
                return left, f"{resets} ({window})"
    finally:
        timer.cancel()
        p.kill()
    raise RuntimeError("codex app-server gave no rate limits")


def agy_tightest(out):
    """The Gemini window (five-hour or weekly) with the least left, as (percent left, "reset (window)").
    Both lines must be readable: a missing or unreadable one must not pass as ok."""
    seen = {}
    for m in re.finditer(r"Gemini Models\s+(Five Hour|Weekly) Limit Remaining[ \t]+(\S+)[ \t]+(\S+)", out):
        pct = re.fullmatch(r"(\d+)%", m[2])
        if not pct:
            raise RuntimeError(f"agy /quota {m[1]} line is unreadable: {m[2]!r}")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?", m[3]):
            raise RuntimeError(f"agy /quota {m[1]} reset is not a timestamp: {m[3]!r}")
        seen[m[1]] = (int(pct[1]), f"{m[3]} ({'5-hour' if m[1] == 'Five Hour' else 'weekly'})")
    if len(seen) < 2:
        raise RuntimeError("agy /quota needs both the Gemini five-hour and weekly lines")
    return min(seen.values())


def agy():
    out = subprocess.run(["agy", "-p", "/quota", "--print-timeout", "60s"], stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=90).stdout
    return agy_tightest(out)


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        assert [verdict(x) for x in (100, 13, 6, 1, 0)] == ["ok", "ok", "ok", "ok", "skip"]
        assert [verdict(x, CODEX_SOFT) for x in (100, 15, 14, 10, 0)] == ["ok", "ok", "skip", "skip", "skip"]
        light = {"usedPercent": 10, "resetsAt": 0, "windowDurationMins": 300}
        heavy = {"usedPercent": 85, "resetsAt": 3600, "windowDurationMins": 10080}
        assert tightest({"primary": dict(heavy, usedPercent=0), "secondary": None}) == (100, "1970-01-01T01:00:00+00:00", "weekly")
        assert tightest({"primary": light, "secondary": heavy}) == (15, "1970-01-01T01:00:00+00:00", "weekly")
        assert tightest({"primary": heavy, "secondary": light})[2] == "weekly"
        assert tightest({"primary": None, "secondary": light})[2] == "5-hour"
        assert tightest({"primary": light}) == (90, "1970-01-01T00:00:00+00:00", "5-hour")
        assert tightest({"primary": dict(light, windowDurationMins=60), "secondary": None})[2] == "60-min"
        assert tightest({"primary": {"usedPercent": 10, "resetsAt": 0}})[2] == "unknown"
        try:
            tightest({"primary": None, "secondary": None})
        except RuntimeError:
            pass
        else:
            raise AssertionError("accepted rate limits without a window")
        quota = ("Gemini Models Weekly Limit Remaining 46% 2026-12-13T02:39:29Z\n"
                 "Gemini Models Five Hour Limit Remaining 88% 2026-12-10T16:12:40Z\n")
        assert agy_tightest(quota) == (46, "2026-12-13T02:39:29Z (weekly)")
        assert agy_tightest(quota.replace("46%", "99%"))[1].endswith("(5-hour)")
        for broken in (quota.split("\n")[1],  # weekly line missing
                       quota.replace("46%", "unavailable"),  # weekly line unreadable
                       quota.replace("88%", "unavailable"),
                       quota.replace(" 2026-12-13T02:39:29Z", ""),  # weekly reset missing
                       quota.replace(" 2026-12-10T16:12:40Z", ""),  # five-hour reset missing
                       quota.replace("2026-12-13T02:39:29Z", "unavailable"),  # reset is not a timestamp
                       quota.replace("2026-12-13T02:39:29Z", "2026-invalid"),  # no full date
                       quota.replace("2026-12-13T02:39:29Z", "2026-12-13garbage"),  # trailing text after the date
                       ""):
            try:
                agy_tightest(broken)
            except RuntimeError:
                continue
            raise AssertionError(f"read as ok: {broken!r}")
        sys.exit(print("ok"))
    if sys.argv[1:] == ["--codex-spent"]:
        sys.exit(codex()[0] > CODEX_HARD)
    for name, read, floor in (("codex", codex, CODEX_SOFT), ("agy", agy, 0)):
        try:
            left, resets = read()
            print(f"{name}\t{left}% left\t{verdict(left, floor)}\tresets {resets}")
            if name == "codex":
                print(f"codex-media-check\t{left}% left\t{verdict(left)}\tresets {resets}")
        except Exception as e:  # one quota source down must not hide the other
            print(f"{name}\tunknown\tskip\t{e}")
