#!/usr/bin/env python3
"""Run one headless agy prompt with a total time budget and a stall check.

Usage: run-agy-print.py BRIEF_FILE OUT_FILE [--model M] [--budget 900] [--stall 300]

agy streams a JSON event for every step. A run with no event for --stall seconds is stuck: it is
killed and started again. All attempts together never pass --budget seconds (owner, 2026-12-17).
Exit 0 with the answer in OUT_FILE, 124 when the budget runs out, 1 when agy fails or exits
without an answer (an error, not a stall, so it is not retried).
"""
import argparse, json, os, selectors, signal, subprocess, sys, time

MIN_ATTEMPT = 60  # seconds; a retry with less time left cannot finish a real brief
AGY_GRACE = 30  # agy's own limit ends after ours, so running out of budget is always this script's 124


def event_of(line):
    try:
        event = json.loads(line)
    except ValueError:
        return None
    return event if isinstance(event, dict) and "event" in event else None


def attempt(cmd, deadline, stall):
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    last_event, buf = time.time(), b""

    def read_lines(final):
        nonlocal buf
        ready = sel.select(timeout=0 if final else min(1, deadline - time.time(), stall))
        chunk = os.read(proc.stdout.fileno(), 65536) if ready else b""
        *lines, buf = (buf + chunk).split(b"\n")
        eof = bool(ready) and not chunk
        return (lines + [buf] if final or eof else lines), eof

    try:
        while True:
            # Checked first: once agy is gone, one read takes what it wrote, whatever a child does after.
            final = proc.poll() is not None
            if not final:
                if time.time() >= deadline:
                    return "budget", None
                if time.time() - last_event >= stall:
                    return "stuck", None
            lines, eof = read_lines(final)
            for line in lines:
                event = event_of(line)
                if event is None:
                    continue
                last_event = time.time()
                if event.get("event") == "result":
                    result = event.get("result") if isinstance(event.get("result"), dict) else {}
                    return ("done" if result.get("status") == "SUCCESS" else "failed"), result.get("response") or ""
            if final or eof:
                return "exited", None
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # also when agy has exited: its children may live on
        except OSError:  # some sandboxes refuse group kills, and a finished group is already gone
            if proc.poll() is None:
                proc.kill()
        proc.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("brief_file")
    ap.add_argument("out_file")
    ap.add_argument("--model", default="gemini-4-neon-high")
    ap.add_argument("--budget", type=int, default=900)
    ap.add_argument("--stall", type=int, default=300)
    args = ap.parse_args()
    # A stop signal must reach the finally block, which kills agy's own process group.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(143))
    brief = open(args.brief_file).read()
    if os.path.exists(args.out_file):
        os.remove(args.out_file)
    agy = os.environ.get("AGY_BIN", "agy")
    start = time.time()
    deadline = start + args.budget
    tries = 0
    while tries == 0 or deadline - time.time() >= MIN_ATTEMPT:
        tries += 1
        cmd = [agy, "-p", brief, "--model", args.model, "--mode", "accept-edits",
               "--output-format", "stream-json", "--print-timeout", f"{int(deadline - time.time()) + AGY_GRACE}s"]
        outcome, response = attempt(cmd, deadline, args.stall)
        print(f"[run-agy-print] attempt {tries}: {outcome} after {int(time.time() - start)}s total", file=sys.stderr)
        if outcome == "done":
            open(args.out_file, "w").write(response)
            print(response)
            return 0
        if outcome in ("failed", "exited"):
            return 1
        if outcome == "budget":
            break
    print(f"[run-agy-print] gave up after {tries} attempts and {int(time.time() - start)}s", file=sys.stderr)
    return 124


if __name__ == "__main__":
    sys.exit(main())
