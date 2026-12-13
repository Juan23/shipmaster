#!/usr/bin/env python3
"""Runs one Neon build in a live Herdr session, because headless agy cannot edit files.

Usage: run-neon.py <checkout> <brief file> <report file> [medium|high]
Approves edits inside the checkout, the report file and Neon's own step list. Any other request stays open for the orchestrator.
Exit: 0 report printed and session closed; 1 session ended early; 2 needs the orchestrator, then run the same command again to rejoin;
124 no progress for 30 minutes, session closed.
"""
import fcntl, hashlib, json, os, pathlib, re, subprocess, sys, time

POLL = float(os.getenv("RUN_NEON_POLL", "5"))
STALL = float(os.getenv("RUN_NEON_STALL", "1800"))
IDLE_POLLS = 6
# agy's safety check ends or blocks the run on these shapes, even for allowed commands.
RULES = """
Do not commit, push or open a pull request. Work only inside this folder.
Never use `find -exec`: list the files first, or use `rg`. Never write the words pkill, killall or kill in a command.
Never use rm. Never put commands in parentheses. Never use `node -e`, `python -c`, `ruby -e` or any inline script.
Run a repo script as `bash <script>` or `node <script>`. Keep each command on one line.
When the work is finished, write your final report, with each check and its result, to {report}."""


def hc(*args):
    return subprocess.run(["hc", *args], capture_output=True, text=True)


def session(name):
    result = hc("get", name)
    return json.loads(result.stdout) if result.returncode == 0 else {"state": "finished"}


def full_path(shown, screen):
    """Herdr cuts a long path in its status, so take the whole path from the dialog on the screen."""
    if not shown.endswith("…"):
        return shown
    dialog = re.findall(r"^ *Reason: Tool call (?:edit|write)_file requires confirmation *\n *(/.+?) +[+-]\d+(?: -\d+)? *$", screen, re.M)
    return dialog[-1] if dialog and dialog[-1].startswith(shown[:-1]) else None


def may_approve(message, screen, checkout, report):
    if message == "Approve UpdateSteps: tool:update_steps":
        return True
    edit = re.fullmatch(r"Approve Edit: \w+: (/.+)", message)
    target = edit and full_path(edit[1], screen)
    if not target:
        return False
    path = pathlib.Path(target).resolve()
    return path == report or (path.is_relative_to(checkout) and ".git" not in path.relative_to(checkout).parts)


def digest(path):
    return hashlib.sha1(str(path).encode()).hexdigest()[:12]


def failed(name, message):
    print(f"run-neon: {name} failed: {message}\nRead it with `hc read {name}`. To drop it, run `hc kill {name}` and `hc rm {name}`.")
    return 2


def launch(name, checkout, report, effort):
    started = hc("run", "--bg", "--no-notify", "--no-parent", "--name", name, "--label", f"report={digest(report)}", "--cwd", str(checkout),
                 "agy", "--model", f"gemini-4-neon-{effort}", "--mode", "accept-edits", "--sandbox")
    if started.returncode:
        sys.exit(f"run-neon: Herdr did not start Neon: {started.stderr or started.stdout}")


def send_brief(name, checkout, task):
    """Waits until Neon is ready, then sends the task. Returns an exit code when Neon failed to start."""
    deadline = time.time() + 120
    while True:
        status = session(name).get("status") or {}
        if status.get("state") == "idle":
            break
        if status.get("state") == "error":
            return failed(name, status.get("msg"))
        screen = hc("read", name).stdout
        if "Do you trust the contents of this project?" in screen and str(checkout) in screen:
            hc("keys", name, "enter")
        if time.time() > deadline:
            print(screen)
            close(name)
            sys.exit("run-neon: Neon was not ready after 2 minutes")
        time.sleep(POLL)
    sent = hc("send", name, task)
    if sent.returncode:
        close(name)
        sys.exit(f"run-neon: the brief was not sent: {sent.stderr or sent.stdout}")


def close(name):
    hc("kill", name)
    hc("rm", name)


def watch(name, checkout, report):
    seen, changed, idle, answered = None, time.time(), 0, None
    while True:
        now = session(name)
        status = now.get("status") or {}
        state, message, screen = status.get("state"), status.get("msg") or "", hc("read", name).stdout
        if now["state"] != "live":
            print("run-neon: the Neon session ended early")
            return 1
        if state == "error":
            return failed(name, message)
        if state == "blocked" and not may_approve(message, screen, checkout, report):
            print(f"run-neon: {name} asks: {message}\nRead it with `hc read {name}`, answer with `hc keys {name} ...`, then run the same command again.")
            return 2
        # Herdr can report an answered request for a moment; a second Enter would accept the next one unread.
        if state == "blocked" and now["status_ms"] != answered:
            if hc("keys", name, "enter").returncode:
                print(f"run-neon: Herdr did not deliver the approval to {name}. Run the same command again.")
                return 2
            answered = now["status_ms"]
        idle = idle + 1 if state in ("idle", "done") else 0
        if idle and report.exists():
            print(report.read_text())
            close(name)
            return 0
        if idle >= IDLE_POLLS:
            print(f"run-neon: {name} stopped without a report. Read it with `hc read {name}`, answer with `hc send {name} ...`, then run the same command again.")
            return 2
        progress = (status, screen)
        if progress != seen:
            seen, changed = progress, time.time()
        elif time.time() - changed > STALL:
            print("run-neon: no progress, session closed")
            close(name)
            return 124
        time.sleep(POLL)


def main():
    if len(sys.argv) not in (4, 5) or sys.argv[4:] not in ([], ["medium"], ["high"]):
        sys.exit(__doc__)
    checkout, brief, report = (pathlib.Path(p).resolve() for p in sys.argv[1:4])
    task = brief.read_text() + RULES.format(report=report)
    name = f"neon-{digest(checkout)}"
    lock = open(f"{report}.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("run-neon: another runner already watches this job")
        return 2
    current = session(name)
    if current["state"] == "live" and (current.get("labels") or {}).get("report") != digest(report):
        print(f"run-neon: {name} is busy with another job in this checkout")
        return 2
    if current["state"] != "live":
        if report.exists():
            print(f"run-neon: {report} already exists, use a new report path")
            return 2
        launch(name, checkout, report, (sys.argv[4:] or ["medium"])[0])
        current = {"turn": 0}
    # Turn 0 means no brief was sent yet, also when an earlier runner stopped before it could send.
    if current.get("turn") == 0 and (code := send_brief(name, checkout, task)):
        return code
    return watch(name, checkout, report)


if __name__ == "__main__":
    sys.exit(main())
