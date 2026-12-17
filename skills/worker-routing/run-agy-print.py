#!/usr/bin/env python3
"""Run one headless agy prompt with a total time budget and a stall check.

Usage: run-agy-print.py BRIEF_FILE OUT_FILE [--model M] [--budget 900] [--stall 300]

agy streams an event for every step. A run with no event for --stall seconds is stuck: it is
killed and started again. All attempts together never pass --budget seconds (owner, 2026-12-17).
Exit 0 with the answer in OUT_FILE, 124 when the budget runs out, 1 on any other failure.
"""
import argparse, json, os, selectors, signal, subprocess, sys, time

MIN_ATTEMPT = 60  # seconds; a retry with less time left cannot finish a real brief


def attempt(cmd, deadline, stall):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    last_event, buf = time.time(), b""
    try:
        while True:
            now = time.time()
            if now >= deadline:
                return "budget", None
            if now - last_event >= stall:
                return "stuck", None
            if not sel.select(timeout=min(5, deadline - now)):
                if proc.poll() is not None:
                    return "exited", None
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                proc.wait()
                return "exited", None
            last_event, buf = time.time(), buf + chunk
            *lines, buf = buf.split(b"\n")
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("event") == "result":
                    result = event.get("result", {})
                    return ("done" if result.get("status") == "SUCCESS" else "failed"), result.get("response", "")
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:  # some sandboxes refuse group kills; agy itself still stops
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
    brief = open(args.brief_file).read()
    agy = os.environ.get("AGY_BIN", "agy")
    start = time.time()
    deadline = start + args.budget
    tries = 0
    while deadline - time.time() >= MIN_ATTEMPT or tries == 0:
        tries += 1
        left = int(deadline - time.time())
        cmd = [agy, "-p", brief, "--model", args.model, "--mode", "accept-edits",
               "--output-format", "stream-json", "--print-timeout", f"{left}s"]
        outcome, response = attempt(cmd, deadline, args.stall)
        elapsed = int(time.time() - start)
        print(f"[run-agy-print] attempt {tries}: {outcome} after {elapsed}s total", file=sys.stderr)
        if outcome == "done":
            open(args.out_file, "w").write(response)
            print(response)
            return 0
        if outcome == "budget":
            break
    print(f"[run-agy-print] gave up after {tries} attempts and {int(time.time() - start)}s", file=sys.stderr)
    return 124 if time.time() >= deadline - MIN_ATTEMPT else 1


if __name__ == "__main__":
    sys.exit(main())
