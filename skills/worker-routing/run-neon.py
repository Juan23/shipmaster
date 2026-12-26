#!/usr/bin/env python3
"""Runs one Neon or Helium job in a live Herdr session, because headless agy cannot edit files.

Usage: run-neon.py <checkout> <brief file> <report file> [neon-medium|neon-high|helium-high]
Approves edits inside the checkout, the report file and the model's own step list. Any other request stays open for the orchestrator.
Exit: 0 report printed and session closed; 1 session ended early or Herdr did not answer; 2 needs the orchestrator, then run the same command again to rejoin;
124 no progress for 30 minutes, session closed.
A session that no runner watches closes after 30 minutes without progress, so an unanswered question cannot leave agy open.
"""
import fcntl, hashlib, json, os, pathlib, re, subprocess, sys, time

POLL = float(os.getenv("RUN_NEON_POLL", "5"))
STALL = float(os.getenv("RUN_NEON_STALL", "1800"))
ABANDONED = float(os.getenv("RUN_NEON_ABANDONED", "1800"))
IDLE_POLLS = 6
MODELS = {"neon-medium": "gemini-4-neon-medium", "neon-high": "gemini-4-neon-high", "helium-high": "gemini-helium-high"}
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
    if result.returncode == 0:
        return json.loads(result.stdout)
    return {"state": "finished" if '"not_found"' in result.stdout + result.stderr else "unknown"}


def may_approve(message, screen, checkout, report):
    """Judges the dialog that is on the screen now: the status can be old, and it cuts long paths."""
    above, found, dialog = f"\n{screen}\n".rpartition("\nReason: ")
    if not found:
        return False
    if message == "Approve UpdateSteps: tool:update_steps":
        return dialog.startswith("Tool call update_steps requires confirmation")
    shown = re.fullmatch(r"Approve Edit: \w+: (/.+?)…?", message)
    target = re.match(r"Tool call (?:edit|write)_file requires confirmation *\n *(/.+?) +[+-]\d+(?: -\d+)? *\n", dialog)
    if dialog.startswith("outside workspace"):
        # This dialog names the file above the diff. Diff lines are indented, so text in the file cannot pose as the path.
        target = re.search(r"\n(/.+?) +[+-]\d+(?: -\d+)? *(?:\n(?: .*)?)*\Z", above)
    if not shown or not target or not target[1].startswith(shown[1]):
        return False
    path = pathlib.Path(target[1]).resolve()
    if path == report:
        return True
    # macOS opens .GIT as .git.
    return path.is_relative_to(checkout) and ".git" not in (part.lower() for part in path.relative_to(checkout).parts)


def digest(path):
    return hashlib.sha1(str(path).encode()).hexdigest()[:12]


def failed(name, message):
    print(f"run-neon: {name} failed: {message}\nRead it with `hc read {name}`. To drop it, run `hc kill {name}` and `hc rm {name}`.")
    return 2


def launch(name, checkout, report, tier):
    job_env = checkout.parent / "env"  # m1-job.sh writes it; Herdr does not pass this process's environment on
    load, log = [], []
    if checkout.name == "wt" and job_env.is_file():
        load, log = ["sh", "-c", '. "$0" && exec "$@"', str(job_env)], ["--log-file", str(checkout.parent / "agy.log")]
    started = hc("run", "--bg", "--no-notify", "--no-parent", "--name", name, "--label", f"report={digest(report)}", "--label", f"tier={tier}", "--label", "brief=pending", "--cwd", str(checkout),
                 *load, "agy", "--model", MODELS[tier], "--mode", "accept-edits", "--sandbox", *log)
    if started.returncode:
        sys.exit(f"run-neon: Herdr did not start {tier}: {started.stderr or started.stdout}")
    subprocess.Popen([sys.executable, __file__, "--close-abandoned", name, str(report)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def send_brief(name, checkout, task):
    """Waits until agy is ready, then sends the task. Returns an exit code when agy failed to start."""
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
            sys.exit("run-neon: agy was not ready after 2 minutes")
        time.sleep(POLL)
    # Labelled before the send: a brief sent twice does more harm than one the orchestrator must send by hand.
    sent = hc("label", name, "brief=sent")
    if sent.returncode == 0:
        sent = hc("send", name, task)
    if sent.returncode:
        close(name)
        sys.exit(f"run-neon: the brief was not sent: {sent.stderr or sent.stdout}")


def close(name):
    hc("kill", name)
    hc("rm", name)


def close_abandoned(name, report):
    """Runs beside the session until it ends. The report lock shows whether a runner watches it."""
    seen, changed = None, time.time()
    with open(f"{report}.lock", "w") as lock:
        while True:
            time.sleep(ABANDONED / 10)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # Herdr can answer slowly, and a runner that rejoins meanwhile needs the lock.
                fcntl.flock(lock, fcntl.LOCK_UN)
                now = session(name)
                if now["state"] == "finished" or now["state"] == "live" and (now.get("labels") or {}).get("report") != digest(report):
                    return
                progress = (now.get("status"), now.get("status_ms"), hc("read", name).stdout)
                if progress != seen:
                    seen, changed = progress, time.time()
                elif now["state"] == "live" and time.time() - changed > ABANDONED:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    close(name)  # the next pass confirms it, or tries again
                    fcntl.flock(lock, fcntl.LOCK_UN)
            except BlockingIOError:
                seen = None


def watch(name, checkout, report):
    seen, changed, idle, answered, refused = None, time.time(), 0, None, None
    while True:
        now = session(name)
        status = now.get("status") or {}
        state, message, screen = status.get("state"), status.get("msg") or "", hc("read", name).stdout
        if now["state"] == "finished":
            print("run-neon: the agy session ended early")
            return 1
        if state == "error":
            return failed(name, message)
        # Herdr can report an answered request for a moment; a second Enter would accept the next one unread.
        if state == "blocked" and now["status_ms"] != answered:
            if may_approve(message, screen, checkout, report):
                if hc("keys", name, "enter").returncode:
                    print(f"run-neon: Herdr did not deliver the approval to {name}. Run the same command again.")
                    return 2
                answered = now["status_ms"]
            elif refused == now["status_ms"]:
                print(f"run-neon: {name} asks: {message}\nRead it with `hc read {name}`, answer with `hc keys {name} ...`, then run the same command again.")
                return 2
            else:
                refused = now["status_ms"]  # the dialog may not be drawn yet, so look once more
        idle = idle + 1 if state in ("idle", "done") else 0
        if idle and report.exists() and report.read_text().strip():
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
    if sys.argv[1:2] == ["--close-abandoned"]:
        return close_abandoned(sys.argv[2], pathlib.Path(sys.argv[3]))
    tier = (sys.argv[4:] or ["neon-medium"])[0]
    if len(sys.argv) not in (4, 5) or tier not in MODELS:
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
    labels = current.get("labels") or {}
    if current["state"] == "live" and (labels.get("report"), labels.get("tier")) != (digest(report), tier):
        print(f"run-neon: {name} is busy with another job or tier in this checkout")
        return 2
    if current["state"] == "unknown":
        sys.exit("run-neon: Herdr does not answer")
    if current["state"] != "live":
        if report.exists():
            print(f"run-neon: {report} already exists. If it is from this job, read it: the job is finished. For a new job, use a new report path")
            return 2
        launch(name, checkout, report, tier)
        current = {"labels": {"brief": "pending"}}
    # Still pending on a rejoin: an earlier runner stopped before it could send.
    if (current.get("labels") or {}).get("brief") == "pending" and (code := send_brief(name, checkout, task)):
        return code
    return watch(name, checkout, report)


if __name__ == "__main__":
    sys.exit(main())
