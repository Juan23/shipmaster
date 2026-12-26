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


REVIEWERS = ["sonnet-high", "opus-medium", "opus-high"]
OPUS = ["opus-medium", "opus-high"]
BUILDERS = ["sol-medium"] + OPUS
NEON = ["neon-medium", "neon-high"]
RETIRED = ["haiku-high", "haiku-medium", "haiku-xhigh", "opus-xhigh", "astra-xhigh",
           "sol-high", "sol-xhigh",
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

    def test_design_and_sandbox_limited_workers_start_with_opus(self):
        self.assert_worker_ladder(["design", "merge", "device-run", "harness-fix"], OPUS)

    def test_frontend_starts_with_astra_medium_then_claude(self):
        self.assert_worker_ladder(["frontend"], ["astra-medium"] + OPUS)
        self.assert_route_ladder("frontend", 1.5, ["astra-medium", "sonnet-medium"] + OPUS + ["none"])

    def test_mechanical_work_starts_with_sonnet_medium_but_a_review_never_does(self):
        self.assert_route_ladder("coding", 1.9, ["sonnet-medium"] + BUILDERS + ["none"])
        self.assertEqual(routed([], "review", 1), "sonnet-high")
        for type_ in ("pre-pr", "attack"):
            self.assertEqual(routed([], type_, 1, after=["helium-high", "neon-high"]), "sonnet-high")
        self.assertEqual(routed([dict(row("sonnet", "medium", c=1), wall_min=5)] * 5, "coding", 1), "sonnet-medium")

    def test_media_checks_go_only_to_astra_because_no_other_tier_reads_video(self):
        self.assertEqual(routed([], "media-check", 2), "astra-medium")
        self.assertEqual(routed([], "media-check", 2, after=["astra-medium"]), "none")

    def test_media_check_still_routes_once_astra_has_timed_runs(self):
        timed = [dict(row("astra", "medium", "media-check", 2), wall_min=5)] * 5
        self.assertEqual(routed(timed, "media-check", 2), "astra-medium")

    def test_builders_start_with_sol_medium_then_opus_and_never_neon(self):
        self.assert_worker_ladder(["cleanup", "coding", "bug-diagnosis", "harness-build"], BUILDERS)

    def test_a_build_still_routes_once_sol_has_timed_runs(self):
        timed = [dict(row("sol", "medium"), wall_min=5)] * 5
        self.assertEqual(routed(timed, "coding", 3), "sol-medium")

    def test_audits_spend_neon_then_sol_then_opus(self):
        self.assert_worker_ladder(["audit"], NEON + BUILDERS)

    def test_fact_checks_spend_helium_then_neon_then_opus(self):
        self.assert_worker_ladder(["fact-check"], ["helium-high", "neon-high"] + OPUS)

    def test_pre_pr_reviews_spend_helium_then_neon_then_claude(self):
        self.assert_worker_ladder(["pre-pr"], ["helium-high", "neon-high"] + REVIEWERS)

    def test_a_faster_neon_does_not_take_fact_checks_from_helium(self):
        slow_helium = [dict(row("helium", "high", "fact-check"), wall_min=9)] * 5
        fast_neon = [dict(row("neon", "high", "fact-check"), wall_min=3)] * 5
        self.assertEqual(routed(slow_helium + fast_neon, "fact-check", 3), "helium-high")

    def test_workers_skip_only_the_tried_tiers(self):
        self.assertEqual(routed([], "coding", 3, after=["sol-medium", "opus-high"]), "opus-medium")
        self.assertEqual(routed([], "design", 3, after=["opus-medium"]), "opus-high")

    def test_final_review_starts_with_sonnet_and_escalates_to_opus(self):
        for c in (2, 3, 5):
            self.assert_route_ladder("review", c, REVIEWERS + ["none"])

    def test_a_faster_opus_high_does_not_take_the_default_from_opus_medium(self):
        slow_medium = [dict(row("opus", "medium", "design"), wall_min=20)] * 5
        fast_high = [dict(row("opus", "high", "design"), wall_min=3)] * 5
        self.assertEqual(routed(slow_medium + fast_high, "design", 3), "opus-medium")

    def test_failures_of_an_older_model_do_not_count_against_its_successor(self):
        old = [dict(row("opus", "medium", "design"), model="opus-5.5", outcome="fail")] * 2
        self.assertEqual(routed(old, "design", 3), "opus-medium")
        self.assertEqual(perf.row_tier(old[0]), "opus-5.5-medium")

    def test_a_weak_default_escalates_to_the_next_tier(self):
        weak_sol = [dict(row("sol", "medium"), outcome="fail")] * 2
        weak_opus = [dict(row("opus", "medium"), outcome="fail")] * 2
        self.assertEqual(routed(weak_sol, "coding", 3), "opus-medium")
        self.assertEqual(routed(weak_sol + weak_opus, "coding", 3), "opus-high")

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
            result = cli(log, "route", "--type", "frontend", "--complexity", "3", "--after", *NEON, *perf.SOL, *REVIEWERS, *perf.ASTRA)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("route: none "), result.stdout)

    def test_a_run_the_environment_stopped_does_not_count_against_sol(self):
        stopped = dict(row("sol", "medium"), outcome="fail", blocker="env")
        self.assertEqual(routed([stopped] * 2, "coding", 3), "sol-medium")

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


    def test_rework_table_charges_the_model_version_that_did_the_work(self):
        old = dict(row("sonnet", "high"), run_id="r1", model="sonnet-5.5")
        rework = {"kind": "rework", "run_id": "r1", "task": "t", "tier": "sonnet-high", "type": "coding", "cycles": 1}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats([old, rework], SimpleNamespace(type=None))
        self.assertIn("sonnet-5.5-high", out.getvalue().split("Rework (")[1])

    def test_attack_and_escalation_tables_keep_old_versions_apart(self):
        escalated = dict(row("opus", "medium"), escalated_from=perf.versioned("sonnet-high"))
        rows = [attack_row("sonnet-high", 1, 1, 1), attack_row(perf.versioned("sonnet-high"), 1, 1, 1),
                escalated, dict(escalated, escalated_from="sonnet-high")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            perf.stats(rows, SimpleNamespace(type=None))
        attackers = [l.split()[0] for l in out.getvalue().split("Attackers:")[1].splitlines() if l.strip()]
        self.assertEqual(attackers, ["attacker", "sonnet-5.5-high", "sonnet-high"])
        self.assertIn("  sonnet-5.5-high -> opus-medium: 1", out.getvalue())
        self.assertIn("  sonnet-high -> opus-medium: 1", out.getvalue())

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
        self.assertEqual(rows, [{"kind": "attack", "date": "2026-12-10", "task": "PR 1 round 1", "attacker": "neon-gemini-4-high",
                                 "found": 3, "real": 2, "unique": 1, "ktok": 40, "note": "n"}])

    def test_counts_must_nest_and_not_be_negative(self):
        for found, real, unique in ((1, 2, 0), (3, 2, 3), (3, -1, 0), (3, 2, -1)):
            with self.subTest(found=found, real=real, unique=unique):
                result, rows = self.run_attack("--attacker", "neon-high", "--found", str(found), "--real", str(real), "--unique", str(unique))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unique <= real <= found", result.stderr)
                self.assertEqual(rows, [])

    def test_attacker_rejects_a_tier_that_never_attacks(self):
        result, rows = self.run_attack("--attacker", "sonnet-medium", "--found", "0", "--real", "0", "--unique", "0")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(rows, [])

    def test_attacker_accepts_a_claude_tier(self):
        result, rows = self.run_attack("--attacker", "sonnet-high", "--found", "0", "--real", "0", "--unique", "0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(rows[0]["attacker"], "sonnet-5.6-high")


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
