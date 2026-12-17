import os, pathlib, signal, subprocess, sys, tempfile, time, unittest

RUNNER = pathlib.Path(__file__).with_name("run-agy-print.py")
OK = '{"event":"result","result":{"status":"SUCCESS","response":"FACT CHECK DONE"}}'


class RunAgyPrint(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        (self.dir / "brief").write_text("x")
        self.out = self.dir / "out"

    def fake(self, body):
        agy = self.dir / "agy"
        agy.write_text("#!/bin/bash\nn=$(( $(cat %s/count 2>/dev/null || echo 0) + 1 )); echo $n > %s/count\n%s\n"
                       % (self.dir, self.dir, body))
        agy.chmod(0o755)
        return agy

    def run_with(self, body, *flags, wait=True):
        env = {**os.environ, "AGY_BIN": str(self.fake(body))}
        cmd = [sys.executable, str(RUNNER), str(self.dir / "brief"), str(self.out), *flags]
        if not wait:
            return subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, stdout=subprocess.PIPE)
        start = time.time()
        done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
        return done.returncode, int((self.dir / "count").read_text()), time.time() - start

    def test_an_immediate_crash_is_an_error_not_a_retry_loop(self):
        code, attempts, took = self.run_with("exit 1", "--budget", "70", "--stall", "3")
        self.assertEqual((code, attempts), (1, 1))
        self.assertLess(took, 10)

    def test_an_error_result_is_not_retried(self):
        code, attempts, _ = self.run_with("echo '{\"event\":\"result\",\"result\":{\"status\":\"ERROR\"}}'", "--budget", "70")
        self.assertEqual((code, attempts), (1, 1))

    def test_a_run_that_only_prints_chatter_is_stuck_and_retried(self):
        body = f"if [ $n -eq 1 ]; then while true; do echo warning >&2; sleep 1; done; fi\necho '{OK}'"
        code, attempts, _ = self.run_with(body, "--budget", "70", "--stall", "3")
        self.assertEqual((code, attempts), (0, 2))
        self.assertEqual(self.out.read_text(), "FACT CHECK DONE")

    def test_stuck_every_time_ends_at_the_budget(self):
        code, _, took = self.run_with("exec sleep 1000", "--budget", "8", "--stall", "3")
        self.assertEqual(code, 124)
        self.assertLess(took, 20)

    def test_non_object_json_and_a_last_line_without_newline_still_answer(self):
        code, _, _ = self.run_with(f"echo 123; echo null; echo '{{\"warn\":1}}'; printf '%s' '{OK}'", "--budget", "70")
        self.assertEqual(code, 0)
        self.assertEqual(self.out.read_text(), "FACT CHECK DONE")

    def test_stopping_the_wrapper_stops_agy(self):
        proc = self.run_with(f"echo $$ > {self.dir}/pid; exec sleep 60", "--budget", "70", wait=False)
        pid_file = self.dir / "pid"
        for _ in range(50):
            if pid_file.exists() and pid_file.read_text().strip():
                break
            time.sleep(0.1)
        child = int(pid_file.read_text())
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_a_run_that_works_until_the_budget_is_a_124(self):
        body = ('t=$(echo "$@" | grep -o "print-timeout [0-9]*" | grep -o "[0-9]*")\n'
                'for i in $(seq 1 $t); do echo \'{"event":"step"}\'; sleep 1; done\n'
                'echo \'{"event":"result","result":{"status":"ERROR"}}\'; exit 1')
        code, attempts, _ = self.run_with(body, "--budget", "5", "--stall", "10")
        self.assertEqual((code, attempts), (124, 1))

    def test_agy_that_exits_while_a_child_holds_the_pipe_is_an_error_and_the_child_dies(self):
        code, attempts, took = self.run_with(f"sleep 20 & echo $! > {self.dir}/bg; exit 1", "--budget", "70", "--stall", "15")
        self.assertEqual((code, attempts), (1, 1))
        self.assertLess(took, 12)
        time.sleep(0.5)
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.dir / "bg").read_text()), 0)

    def test_stderr_never_corrupts_the_answer(self):
        code, _, _ = self.run_with(f"printf 'warn: ' >&2; echo '{OK}'", "--budget", "70")
        self.assertEqual(code, 0)
        self.assertEqual(self.out.read_text(), "FACT CHECK DONE")

    def test_a_last_answer_line_is_kept_when_a_child_holds_the_pipe(self):
        code, attempts, _ = self.run_with(f"sleep 20 & printf '%s' '{OK}'; exit 0", "--budget", "70", "--stall", "15")
        self.assertEqual((code, attempts), (0, 1))
        self.assertEqual(self.out.read_text(), "FACT CHECK DONE")

    def test_agy_gone_with_a_chatty_child_is_an_error_not_a_stall(self):
        code, attempts, _ = self.run_with("(while true; do echo tick; sleep 1; done) & exit 1", "--budget", "70", "--stall", "3")
        self.assertEqual((code, attempts), (1, 1))

    def test_an_answer_just_before_exit_near_the_budget_is_kept(self):
        code, attempts, _ = self.run_with(f"sleep 20 & printf '%s' '{OK}'; sleep 0.2; exit 0", "--budget", "4", "--stall", "15")
        self.assertEqual((code, attempts), (0, 1))
        self.assertEqual(self.out.read_text(), "FACT CHECK DONE")

    def test_a_crash_with_a_silent_child_is_an_error_not_a_stall(self):
        code, attempts, _ = self.run_with("sleep 20 & sleep 0.2; exit 1", "--budget", "70", "--stall", "3")
        self.assertEqual((code, attempts), (1, 1))

    def test_a_crash_with_a_flooding_child_is_an_error_not_a_stall(self):
        code, attempts, took = self.run_with("yes & exit 1", "--budget", "65", "--stall", "3")
        self.assertEqual((code, attempts), (1, 1))
        self.assertLess(took, 10)


if __name__ == "__main__":
    unittest.main()
