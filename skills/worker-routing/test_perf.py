import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf

def routed(rows, type_, c, after=None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        perf.route(rows, SimpleNamespace(orchestrator="claude", only=None, type=type_, complexity=c, after=[after] if isinstance(after, str) else after))
    return out.getvalue().split()[1]


def row(model, effort, type_="coding", c=3):
    return {"model": perf.MODELS[model], "effort": effort, "type": type_, "complexity": c, "outcome": "pass", "blocker": "none", "task": f"{model}-{effort}"}


CLAUDE = ["sonnet-high", "opus-medium", "opus-high", "opus-xhigh"]
SOL = ["sol-medium", "sol-high", "sol-xhigh"]
NEON = ["neon-medium", "neon-high"]
RETIRED = ["haiku-high", "haiku-medium", "haiku-xhigh", "sonnet-medium",
           "deepseek-high", "hydrogen-medium", "hydrogen-high"]


def cli(log, *args):
    return subprocess.run([sys.executable, perf.__file__, "--log", log, *args], capture_output=True, text=True)


def attack_row(attacker, found, real, unique, task="PR 1 round 1"):
    return {"kind": "attack", "date": "2026-12-10", "task": task, "attacker": attacker,
            "found": found, "real": real, "unique": unique, "ktok": 10, "note": "t"}


class Route(unittest.TestCase):
    def assert_route_ladder(self, type_, complexity, ladder):
        for index, expected in enumerate(ladder):
            with self.subTest(type=type_, complexity=complexity, after=ladder[:index]):
                self.assertEqual(routed([], type_, complexity, after=ladder[:index]), expected)

    def assert_worker_ladder(self, types, ladder):
        for type_ in types:
            for c in (2, 4):
                self.assert_route_ladder(type_, c, ladder)
                with self.subTest(type=type_, complexity=c):
                    self.assertEqual(routed([], type_, c, after=ladder), "none")

    def test_design_and_sandbox_limited_workers_use_the_claude_ladder(self):
        self.assert_worker_ladder(["design", "merge", "device-run", "harness-fix"], CLAUDE)

    def test_frontend_starts_with_astra_and_falls_back_to_claude(self):
        self.assertEqual(routed([], "frontend", 3), "astra-medium")
        self.assertEqual(routed([], "frontend", 3, after=perf.ASTRA), "sonnet-high")

    def test_media_checks_go_only_to_astra_because_no_other_tier_reads_video(self):
        self.assertEqual(routed([], "media-check", 2), "astra-medium")
        self.assertEqual(routed([], "media-check", 2, after=perf.ASTRA), "none")

    def test_media_check_still_routes_once_astra_has_timed_runs(self):
        timed = [dict(row("astra", "medium", "media-check", 2), wall_min=5)] * 5
        self.assertEqual(routed(timed, "media-check", 2), "astra-medium")

    def test_builders_spend_sol_then_claude_and_never_neon(self):
        self.assert_worker_ladder(["cleanup", "coding", "bug-diagnosis", "harness-build"], SOL + CLAUDE)

    def test_audits_spend_neon_then_sol_then_claude(self):
        self.assert_worker_ladder(["audit"], NEON + SOL + CLAUDE)

    def test_fact_checks_spend_helium_then_neon_then_sol_then_claude(self):
        self.assert_worker_ladder(["fact-check"], ["helium-high", "neon-high"] + SOL + CLAUDE)

    def test_pre_pr_reviews_spend_helium_then_neon_then_sol_and_never_claude(self):
        self.assert_worker_ladder(["pre-pr"], ["helium-high", "neon-high"] + SOL)

    def test_a_faster_neon_does_not_take_fact_checks_from_helium(self):
        slow_helium = [dict(row("helium", "high", "fact-check"), wall_min=9)] * 5
        fast_neon = [dict(row("neon", "high", "fact-check"), wall_min=3)] * 5
        self.assertEqual(routed(slow_helium + fast_neon, "fact-check", 3), "helium-high")

    def test_a_faster_sol_does_not_jump_ahead_of_neon(self):
        slow_neon = [dict(row("neon", "medium", "audit"), wall_min=25)] * 5
        fast_sol = [dict(row("sol", "medium", "audit"), wall_min=3)] * 5
        self.assertEqual(routed(slow_neon + fast_sol, "audit", 3), "neon-medium")

    def test_workers_skip_only_the_tried_tiers(self):
        self.assertEqual(routed([], "coding", 3, after=["sol-medium", "opus-xhigh"]), "sol-high")
        self.assertEqual(routed([], "design", 3, after=["opus-high", "opus-xhigh"]), "sonnet-high")

    def test_final_review_keeps_owner_threshold(self):
        self.assertEqual(routed([], "review", 2.9), "sonnet-high")
        self.assertEqual(routed([], "review", 3, after=RETIRED + SOL), "opus-medium")
        self.assertEqual(routed([], "review", 3, after="opus-medium"), "none")

    def test_cli_accepts_retired_names_and_ignores_them(self):
        with tempfile.TemporaryDirectory() as directory:
            log = os.path.join(directory, "log.jsonl")
            open(log, "w").close()
            result = cli(log, "route", "--type", "coding", "--complexity", "2", "--after", *RETIRED, "opus-low")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("route: sol-medium "), result.stdout)

    def test_cli_accepts_frontend_and_all_live_worker_tiers(self):
        with tempfile.TemporaryDirectory() as directory:
            log = os.path.join(directory, "log.jsonl")
            open(log, "w").close()
            result = cli(log, "route", "--type", "frontend", "--complexity", "3", "--after", *NEON, *SOL, *CLAUDE, *perf.ASTRA)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("route: none "), result.stdout)

    def test_a_run_the_environment_stopped_does_not_count_against_sol(self):
        stopped = dict(row("sol", "medium"), outcome="fail", blocker="env")
        self.assertEqual(routed([stopped] * 2, "coding", 3), "sol-medium")

    def test_a_weak_tier_is_stepped_over(self):
        weak_sol = [dict(row("sol", "medium"), outcome="fail")] * 2
        self.assertEqual(routed(weak_sol, "coding", 3), "sol-high")

    def test_attack_rows_are_no_route_evidence(self):
        self.assertEqual(routed([attack_row("sol-medium", 3, 2, 1)], "coding", 3), "sol-medium")

    def test_rows_key_to_their_tiers(self):
        self.assertEqual(perf.tier(f"{perf.MODELS['sol']}/high"), "sol-high")
        self.assertEqual(perf.row_tier(row("sol", "medium")), "sol-medium")


class Stats(unittest.TestCase):
    def test_stats_prints_every_table(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats([dict(row("hydrogen", "high"), platform="ios", escalated_from="neon-medium", ktok=10)], SimpleNamespace(type=None))
        for title in ("By tier", "By type x tier", "By platform x tier", "By complexity x tier"):
            self.assertIn(title, out.getvalue())


    def test_cost_per_pass_ignores_runs_with_unknown_usage(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats([dict(row("sol", "medium"), ktok=100), dict(row("sol", "medium"), ktok=None)], SimpleNamespace(type=None))
        self.assertEqual(next(l for l in out.getvalue().splitlines() if l.startswith("  sol-medium")).split()[7], "100")

    def test_attackers_table_sums_rows_per_attacker_and_ignores_type(self):
        rows = [attack_row("sol-medium", 3, 2, 1), attack_row("sol-medium", 2, 1, 0, task="PR 1 round 2"),
                attack_row("hydrogen-high", 4, 4, 2)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats(rows, SimpleNamespace(type="audit"))
        lines = {l.split()[0]: l.split() for l in out.getvalue().splitlines() if l.strip()}
        self.assertIn("Attackers:", out.getvalue())
        self.assertEqual(lines["sol-medium"], ["sol-medium", "2", "5", "3", "60%", "1", "1.5"])
        self.assertEqual(lines["hydrogen-high"], ["hydrogen-high", "1", "4", "4", "100%", "2", "4.0"])
        self.assertIn("0 rows", out.getvalue())


class Rework(unittest.TestCase):
    def test_rework_charges_the_worker_row_not_a_later_attack_row_with_the_same_task(self):
        worker = dict(row("sonnet", "high"), task="PR 1 round 1", date="2026-12-10")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "log.jsonl")
            a = SimpleNamespace(task="PR 1 round 1", cycles=1, wall_min=None, date=None, note="t")
            with contextlib.redirect_stdout(io.StringIO()):
                perf.rework([worker, attack_row("sol-medium", 1, 1, 1)], a, p)
            with open(p) as f:
                self.assertEqual(json.loads(f.read())["tier"], "sonnet-high")


class Attack(unittest.TestCase):
    def run_attack(self, *extra):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "log.jsonl")
            open(log, "w").close()
            result = cli(log, "attack", "--task", "PR 1 round 1", "--note", "n", *extra)
            with open(log) as f:
                return result, [json.loads(l) for l in f if l.strip()]

    def test_attack_row_has_the_agreed_fields(self):
        result, rows = self.run_attack("--attacker", "neon-high", "--found", "3", "--real", "2", "--unique", "1", "--ktok", "40", "--date", "2026-12-10")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(rows, [{"kind": "attack", "date": "2026-12-10", "task": "PR 1 round 1", "attacker": "neon-high",
                                 "found": 3, "real": 2, "unique": 1, "ktok": 40, "note": "n"}])

    def test_counts_must_nest_and_not_be_negative(self):
        for found, real, unique in ((1, 2, 0), (3, 2, 3), (3, -1, 0), (3, 2, -1)):
            with self.subTest(found=found, real=real, unique=unique):
                result, rows = self.run_attack("--attacker", "sol-medium", "--found", str(found), "--real", str(real), "--unique", str(unique))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unique <= real <= found", result.stderr)
                self.assertEqual(rows, [])

    def test_attacker_accepts_a_claude_tier(self):
        result, rows = self.run_attack("--attacker", "sonnet-high", "--found", "0", "--real", "0", "--unique", "0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(rows[0]["attacker"], "sonnet-high")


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
