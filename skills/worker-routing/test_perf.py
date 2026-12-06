import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf

def routed(rows, type_, c, after=None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        perf.route(rows, SimpleNamespace(type=type_, complexity=c, after=[after] if isinstance(after, str) else after))
    return out.getvalue().split()[1]


def row(model, effort, type_="coding", c=3):
    return {"model": perf.MODELS[model], "effort": effort, "type": type_, "complexity": c, "outcome": "pass", "blocker": "none", "task": f"{model}-{effort}"}


class Route(unittest.TestCase):
    def assert_route_ladder(self, type_, complexity, ladder):
        for index, expected in enumerate(ladder):
            with self.subTest(type=type_, complexity=complexity, after=ladder[:index]):
                self.assertEqual(routed([], type_, complexity, after=ladder[:index]), expected)

    def test_cheap_work_uses_hydrogen_then_neon_before_sol(self):
        for type_, c in (("coding", 2.4), ("cleanup", 2), ("audit", 5)):
            self.assert_route_ladder(type_, c, ["hydrogen-high", "neon-medium", "sol-medium", "sol-high"])

    def test_other_work_uses_neon_then_hydrogen_before_sol(self):
        for type_, c in (("coding", 2.5), ("cleanup", 3), ("bug-diagnosis", 2), ("design", 3), ("harness-build", 2)):
            self.assert_route_ladder(type_, c, ["neon-medium", "hydrogen-high", "sol-medium", "sol-high"])

    def test_merges_use_hydrogen_then_neon_when_cheap_and_reverse_when_not(self):
        self.assert_route_ladder("merge", 2.4, ["hydrogen-high", "neon-medium"])
        self.assert_route_ladder("merge", 2.5, ["neon-medium", "hydrogen-high"])
        self.assertEqual(routed([], "merge", 2.5, after=["sol-medium", "sol-high"]), "neon-medium")

    def test_device_work_skips_sol(self):
        self.assert_route_ladder("device-run", 3, ["neon-medium", "hydrogen-high"])
        self.assert_route_ladder("harness-fix", 3, ["neon-medium", "hydrogen-high"])

    def test_reviews_stay_on_sonnet_then_opus(self):
        self.assert_route_ladder("review", 3, ["sonnet-high", "opus-medium", "opus-high", "opus-xhigh"])
        self.assertEqual(routed([], "review", 3, after=perf.EXTERNAL), "sonnet-high")
        self.assertEqual(routed([], "review", 3, after="opus-low"), "opus-medium")
        self.assertEqual(routed([], "review", 3, after="opus-xhigh"), "opus-xhigh")

    def test_work_falls_back_to_sonnet_then_opus(self):
        claude = ["sonnet-high", "opus-medium", "opus-high", "opus-xhigh"]
        for type_, complexity, external in (
            ("coding", 2, ["hydrogen-high", "neon-medium", "sol-medium", "sol-high"]),
            ("coding", 3, ["neon-medium", "hydrogen-high", "sol-medium", "sol-high"]),
            ("merge", 2.4, ["hydrogen-high", "neon-medium"]),
            ("merge", 3, ["neon-medium", "hydrogen-high"]),
        ):
            self.assert_route_ladder(type_, complexity, external + claude)
            with self.subTest(type=type_, complexity=complexity):
                self.assertEqual(routed([], type_, complexity, after=external + claude), "none")

    def test_cli_accepts_retired_names_without_skipping_hydrogen(self):
        ignored = ["haiku-high", "haiku-medium", "haiku-xhigh", "sonnet-medium", "deepseek-high", "hydrogen-medium"]
        with tempfile.TemporaryDirectory() as directory:
            log = os.path.join(directory, "log.jsonl")
            with open(log, "w"):
                pass
            result = subprocess.run(
                [sys.executable, perf.__file__, "--log", log,
                 "route", "--type", "coding", "--complexity", "2", "--after", *ignored],
                capture_output=True, text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("route: hydrogen-high "), result.stdout)

    def test_fan_out_rows_are_no_evidence_for_a_single_worker(self):
        fan_out = [dict(row("hydrogen", "high", c=2), outcome="fail", note="fan-out: 0 of 10 passed")] * 2
        self.assertEqual(routed(fan_out, "coding", 2), "hydrogen-high")

    def test_a_run_the_environment_stopped_does_not_count_against_neon(self):
        stopped = dict(row("neon", "medium"), outcome="fail", blocker="env")
        self.assertEqual(routed([stopped] * 2, "coding", 3), "neon-medium")

    def test_an_escalation_steps_over_a_weak_tier_too(self):
        weak_hydrogen = [dict(row("hydrogen", "high"), outcome="fail")] * 2
        self.assertEqual(routed(weak_hydrogen, "coding", 3, after="neon-medium"), "sol-medium")

    def test_external_rows_key_to_their_tiers(self):
        self.assertEqual(perf.tier(f"{perf.MODELS['neon']}/medium"), "neon-medium")
        self.assertEqual(perf.tier(f"{perf.MODELS['hydrogen']}/medium"), "hydrogen-medium")
        self.assertEqual(perf.tier(f"{perf.MODELS['sol']}/high"), "sol-high")
        self.assertEqual(perf.row_tier(row("sol", "medium")), "sol-medium")


class Stats(unittest.TestCase):
    def test_stats_prints_every_table(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats([dict(row("hydrogen", "high"), platform="ios", escalated_from="neon-medium", ktok=10)], SimpleNamespace(type=None))
        for title in ("By tier", "By type x tier", "By platform x tier", "By complexity x tier"):
            self.assertIn(title, out.getvalue())


class Add(unittest.TestCase):
    def test_add_accepts_each_new_model(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl")
            for m in ("hydrogen", "neon", "sol"):
                a = SimpleNamespace(model=m, effort="high", type="coding", platform="none", task=m, complexity=2, outcome="pass",
                                    blocker="none", attempts=0, interventions=0, escalated_from=None, escalated_to=None, ktok=1,
                                    wall_min=None, note="t", date=None)
                with contextlib.redirect_stdout(io.StringIO()):
                    perf.add([], a, p)
            with open(p) as log:
                tiers = [perf.row_tier(r) for r in map(json.loads, log)]
            self.assertEqual(tiers, ["hydrogen-high", "neon-high", "sol-high"])


if __name__ == "__main__":
    unittest.main()
