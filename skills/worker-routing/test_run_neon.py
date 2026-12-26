import fcntl, json, os, pathlib, subprocess, sys, tempfile, time, unittest

RUNNER = pathlib.Path(__file__).with_name("run-neon.py")
# Plays back the statuses in $FAKE_HC/script.json, one per `hc get`; "write-reply" also writes the worker's report.
FAKE_HC = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
home = pathlib.Path(os.environ["FAKE_HC"])
script, live = home / "script.json", home / "live"
with open(home / "calls", "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1] == "run":
    args = sys.argv[2:]
    live.write_text(json.dumps(dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "--label")))
elif sys.argv[1] == "get":
    if not live.exists():
        print(json.dumps({"error": {"kind": "not_found"}}))
        sys.exit(3)
    steps = json.loads(script.read_text())
    step = steps[0]
    if len(steps) > 1:
        script.write_text(json.dumps(steps[1:]))
    if "write-reply" in step:
        pathlib.Path(os.environ["FAKE_REPLY"]).write_text(step.pop("write-reply"))
    if step.pop("no-answer", False):
        sys.exit(1)
    path = step.get("msg", "").partition("Approve Edit: Write: ")[2]
    (home / "dialog").write_text(f"Reason: Tool call edit_file requires confirmation\n{path}  +5 -1\n" if path else "")
    print(json.dumps({"state": "live", "turn": 0, "labels": json.loads(live.read_text()), "status_ms": step.pop("ms", len(steps)), "status": step}))
elif sys.argv[1] == "label":
    live.write_text(json.dumps({**json.loads(live.read_text()), **dict(a.split("=", 1) for a in sys.argv[3:])}))
elif sys.argv[1] == "keys":
    sys.exit((home / "keys-fail").exists())
elif sys.argv[1] == "read":
    print((home / "screen").read_text() or (home / "dialog").read_text())
elif sys.argv[1] == "kill":
    (home / "killed").touch()
elif sys.argv[1] == "rm":
    (home / "killed").unlink()  # Herdr removes only an ended session
    live.unlink()
'''
IDLE, WORKING = {"state": "idle"}, {"state": "working"}
DONE = {"state": "idle", "write-reply": "tests pass"}


def blocked(msg):
    return {"state": "blocked", "msg": msg}


class RunNeon(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = pathlib.Path(tmp.name).resolve()
        self.checkout = self.home / "checkout"
        self.checkout.mkdir()
        self.brief, self.reply = self.home / "brief.txt", self.home / "reply.md"
        self.brief.write_text("Fix the slug.")
        (self.home / "screen").write_text("")
        hc = self.home / "hc"
        hc.write_text(FAKE_HC)
        hc.chmod(0o755)

    def run_neon(self, *steps, report=None, abandoned="600", stall="1", tier=()):
        (self.home / "script.json").write_text(json.dumps(steps))
        env = {**os.environ, "PATH": f"{self.home}:{os.environ['PATH']}", "FAKE_HC": str(self.home), "FAKE_REPLY": str(self.reply),
               "RUN_NEON_POLL": "0.01", "RUN_NEON_STALL": stall, "RUN_NEON_ABANDONED": abandoned}
        return subprocess.run([sys.executable, str(RUNNER), str(self.checkout), str(self.brief), str(report or self.reply), *tier],
                              capture_output=True, text=True, env=env, timeout=60)

    def calls(self, command):
        return [c for c in map(json.loads, (self.home / "calls").read_text().splitlines()) if c[0] == command]

    def test_edits_inside_the_checkout_are_approved_and_the_report_is_printed(self):
        result = self.run_neon(IDLE, WORKING, blocked(f"Approve Edit: Write: {self.checkout}/slug.py"), WORKING, DONE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tests pass", result.stdout)
        self.assertEqual([c[2:] for c in self.calls("keys")], [["enter"]])
        self.assertEqual(len(self.calls("rm")), 1)

    def test_the_routed_tier_decides_which_model_runs(self):
        for tier, model in (((), "gemini-4-neon-medium"), (("neon-high",), "gemini-4-neon-high"), (("helium-high",), "gemini-helium-high")):
            with self.subTest(tier=tier):
                self.reply.unlink(missing_ok=True)
                (self.home / "calls").unlink(missing_ok=True)
                self.assertEqual(self.run_neon(IDLE, WORKING, DONE, tier=tier).returncode, 0)
                started = self.calls("run")[0]
                self.assertEqual(started[started.index("--model") + 1], model)

    def test_a_worker_in_an_m1air_job_keeps_its_temporary_files_in_the_job(self):
        self.checkout = self.home / "job" / "wt"
        self.checkout.mkdir(parents=True)
        (self.home / "job" / "env").write_text('export TMPDIR="/the job/tmp"\n')
        self.run_neon(IDLE, DONE)
        agy = self.home / "agy"
        agy.write_text('#!/bin/sh\necho "$TMPDIR $*"\n')
        agy.chmod(0o755)
        command = self.calls("run")[0]
        worker = subprocess.run(command[command.index("--cwd") + 2:], capture_output=True, text=True,
                                env={**os.environ, "PATH": f"{self.home}:{os.environ['PATH']}"})
        self.assertTrue(worker.stdout.startswith("/the job/tmp --model "), worker.stderr)
        self.assertIn(f"--log-file {self.home}/job/agy.log", worker.stdout)

    def test_another_tier_does_not_join_a_live_session_and_take_its_report(self):
        self.run_neon(IDLE, blocked("Approve Bash: npm ci"), tier=("helium-high",))
        result = self.run_neon(WORKING, DONE, tier=("neon-high",))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("tests pass", result.stdout)

    def test_a_shortened_path_is_judged_by_the_full_path_on_the_screen(self):
        cut = blocked(f"Approve Edit: Write: {self.checkout}/src/a…")
        edit, create = "edit_file requires confirmation\n{}  +5 -1", "write_file requires confirmation\n{}  +95"
        for dialog, path, code in ((edit, f"{self.checkout}/src/app.py", 0), (create, f"{self.checkout}/src/app.py", 0),
                                   (edit, f"{self.checkout}/src/a/../../../other.py", 2), (create, f"{self.home}/other.py", 2)):
            with self.subTest(dialog=dialog, path=path):
                (self.home / "live").unlink(missing_ok=True)
                self.reply.unlink(missing_ok=True)
                (self.home / "screen").write_text(f"Reason: Tool call {dialog.format(path)}\n  1  + x\n")
                steps = (IDLE, cut) if code else (IDLE, cut, WORKING, DONE)
                self.assertEqual(self.run_neon(*steps).returncode, code)

    def test_the_report_is_approved_when_agy_calls_it_outside_the_workspace(self):
        other = self.home / "other.md"
        for path, code in ((self.reply, 0), (other, 2)):
            with self.subTest(path=path):
                (self.home / "live").unlink(missing_ok=True)
                self.reply.unlink(missing_ok=True)
                # The added text names the report too, and must not count as the target.
                (self.home / "screen").write_text(f"Create file\n────\n\n{path}  +2\n  1  + # Report\n  2  +\n           {self.reply}  +1\n"
                                                  "Reason: outside workspace\n\nAllow creation of this file?\n")
                ask = blocked(f"Approve Edit: Write: {path}")
                steps = (IDLE, ask) if code else (IDLE, ask, WORKING, DONE)
                (self.home / "calls").unlink(missing_ok=True)
                self.assertEqual(self.run_neon(*steps).returncode, code)
                self.assertEqual(len(self.calls("keys")), 0 if code else 1)

    def test_an_old_request_does_not_approve_the_dialog_now_on_the_screen(self):
        (self.home / "screen").write_text("Reason: High risk: shell command\nRequesting permission for:\n   git push\n")
        for msg in (f"Approve Edit: Write: {self.checkout}/slug.py", "Approve UpdateSteps: tool:update_steps"):
            with self.subTest(msg=msg):
                (self.home / "live").unlink(missing_ok=True)
                self.assertEqual(self.run_neon(IDLE, blocked(msg)).returncode, 2)
                self.assertEqual(self.calls("keys"), [])

    def test_the_step_list_is_approved(self):
        (self.home / "screen").write_text("Reason: Tool call update_steps requires confirmation\ntool:update_steps\n")
        self.assertEqual(self.run_neon(IDLE, blocked("Approve UpdateSteps: tool:update_steps"), WORKING, DONE).returncode, 0)

    def test_one_missed_status_does_not_end_the_watch(self):
        self.assertEqual(self.run_neon(IDLE, WORKING, {"no-answer": True}, WORKING, DONE).returncode, 0)

    def test_an_empty_report_is_no_result(self):
        result = self.run_neon(IDLE, WORKING, {"state": "idle", "write-reply": ""})
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(self.calls("rm"), [])

    def test_one_request_is_answered_once_so_the_next_one_is_read_first(self):
        stale = dict(blocked(f"Approve Edit: Write: {self.checkout}/slug.py"), ms=99)
        self.run_neon(IDLE, stale, stale, WORKING, DONE)
        self.assertEqual(len(self.calls("keys")), 1)

    def test_any_other_request_is_left_for_the_orchestrator(self):
        (self.checkout / "link").symlink_to(self.home)
        for msg in (f"Approve Edit: Write: {self.home}/other.py", f"Approve Edit: Write: {self.checkout}/../other.py",
                    f"Approve Edit: Write: {self.checkout}/link/other.py", f"Approve Edit: Write: {self.checkout}-2/slug.py",
                    f"Approve Edit: Write: {self.checkout}/.git/hooks/pre-commit", f"Approve Edit: Write: {self.checkout}/.GIT/config",
                    "Approve Bash: git push"):
            with self.subTest(msg=msg):
                (self.home / "live").unlink(missing_ok=True)
                (self.home / "calls").unlink(missing_ok=True)
                result = self.run_neon(IDLE, blocked(msg))
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(msg, result.stdout)
                self.assertEqual(self.calls("keys"), [])
                self.assertEqual(self.calls("rm"), [])

    def test_a_rerun_rejoins_the_live_session_without_sending_the_brief_again(self):
        self.run_neon(IDLE, blocked("Approve Bash: npm ci"))
        result = self.run_neon(WORKING, DONE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((len(self.calls("run")), len(self.calls("send"))), (1, 1))

    def test_another_job_on_a_busy_checkout_is_refused(self):
        self.run_neon(IDLE, blocked("Approve Bash: npm ci"))
        other = self.home / "other-reply.md"
        other.write_text("report of an earlier job")
        result = self.run_neon(IDLE, report=other)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("report of an earlier job", result.stdout)
        self.assertEqual(self.calls("rm"), [])

    def test_a_second_runner_does_not_answer_the_same_session(self):
        self.run_neon(IDLE, blocked("Approve Bash: npm ci"))
        with open(f"{self.reply}.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            result = self.run_neon(blocked(f"Approve Edit: Write: {self.checkout}/slug.py"), DONE)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(self.calls("keys"), [])

    def test_a_missing_brief_starts_no_session(self):
        self.brief.unlink()
        self.assertNotEqual(self.run_neon(IDLE, WORKING).returncode, 0)
        self.assertFalse((self.home / "live").exists())

    def test_an_old_report_does_not_pass_as_a_new_one(self):
        self.reply.write_text("old report")
        result = self.run_neon(IDLE, WORKING, IDLE)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("old report", result.stdout)

    def test_a_failed_worker_is_reported_at_once_and_kept_open(self):
        error = {"state": "error", "msg": "quota exhausted"}
        for steps in ((IDLE, error), (error,)):
            with self.subTest(steps=steps):
                (self.home / "live").unlink(missing_ok=True)
                result = self.run_neon(*steps)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("quota exhausted", result.stdout)
                self.assertEqual(self.calls("rm"), [])

    def test_a_rerun_sends_the_brief_that_a_stopped_runner_did_not_send(self):
        self.run_neon(IDLE, blocked("Approve Bash: npm ci"))
        (self.home / "live").write_text(json.dumps({**json.loads((self.home / "live").read_text()), "brief": "pending"}))
        (self.home / "calls").unlink()
        self.assertEqual(self.run_neon(IDLE, IDLE, WORKING, DONE).returncode, 0)
        self.assertEqual((len(self.calls("run")), len(self.calls("send"))), (0, 1))

    def test_an_approval_that_did_not_arrive_is_reported(self):
        (self.home / "keys-fail").touch()
        result = self.run_neon(IDLE, blocked(f"Approve Edit: Write: {self.checkout}/slug.py"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(self.calls("rm"), [])

    def test_a_silent_worker_is_stopped(self):
        result = self.run_neon(IDLE, WORKING)
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        self.assertEqual(len(self.calls("rm")), 1)

    def wait_until_closed(self):
        deadline = time.time() + 15
        while (self.home / "live").exists():
            self.assertLess(time.time(), deadline, "the session is still open")
            time.sleep(0.05)

    def test_a_question_nobody_answers_closes_the_session(self):
        self.assertEqual(self.run_neon(IDLE, blocked("Approve Bash: npm ci"), abandoned="0.5").returncode, 2)
        self.wait_until_closed()

    def test_an_answered_session_stays_open_while_it_works(self):
        self.assertEqual(self.run_neon(IDLE, blocked("Approve Bash: npm ci"), abandoned="1").returncode, 2)
        (self.home / "script.json").write_text(json.dumps([{"state": "working", "msg": f"step {n}"} for n in range(15)]))
        self.wait_until_closed()
        self.assertEqual(len(json.loads((self.home / "script.json").read_text())), 1, "closed before the work stopped")

    def test_a_watched_session_is_not_abandoned(self):
        result = self.run_neon(IDLE, *[dict(WORKING, ms=1)] * 20, DONE, abandoned="0.2", stall="30")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
