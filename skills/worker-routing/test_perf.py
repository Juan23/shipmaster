import contextlib, io, json, os, sys, tempfile, unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf

def routed(rows, type_, c, after=None, cycle=False):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        perf.route(rows, SimpleNamespace(type=type_, complexity=c, after=[after] if isinstance(after, str) else after, cycle=cycle))
    return out.getvalue().split()[1]


def row(model, effort, type_="coding", c=3):
    return {"model": perf.MODELS[model], "effort": effort, "type": type_, "complexity": c, "outcome": "pass", "blocker": "none", "task": f"{model}-{effort}"}


class Route(unittest.TestCase):
    def test_local_test_building_and_audits_start_on_neon(self):
        for type_, c in (("coding", 2), ("coding", 4), ("cleanup", 3), ("audit", 3)):
            self.assertEqual(routed([], type_, c), "neon-medium")

    def test_neon_stays_the_default_however_many_rows_it_has(self):
        self.assertEqual(routed([row("neon", "medium")] * 3, "coding", 3), "neon-medium")

    def test_a_failed_agy_task_tries_the_other_agy_tier_then_claude(self):
        self.assertEqual(routed([], "coding", 3, after="neon-medium"), "hydrogen-high")
        self.assertEqual(routed([], "coding", 3, after="hydrogen-high"), "neon-medium")
        self.assertEqual(routed([], "coding", 3, after=["neon-medium", "hydrogen-high"]), "opus-medium")

    def test_codex_is_never_routed(self):
        for type_, c, cycle in (("coding", 3, False), ("coding", 3, True), ("audit", 3, False), ("merge", 3, False), ("device-run", 3, False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                perf.route([], SimpleNamespace(type=type_, complexity=c, after=None, cycle=cycle))
            self.assertNotIn("sol-", out.getvalue())

    def test_fan_out_rows_are_no_evidence_for_a_single_worker(self):
        fan_out = [dict(row("hydrogen", "high"), outcome="fail", note="fan-out: 0 of 5 passed")] * 2
        self.assertEqual(routed(fan_out, "coding", 3, after="neon-medium"), "hydrogen-high")

    def test_the_retired_hydrogen_medium_name_is_still_accepted_after_a_stall(self):
        self.assertEqual(routed([], "coding", 3, after="hydrogen-medium"), "neon-medium")

    def test_a_run_the_environment_stopped_does_not_count_against_neon(self):
        stopped = dict(row("neon", "medium"), outcome="fail", blocker="env")
        self.assertEqual(routed([stopped] * 2, "coding", 3), "neon-medium")

    def test_after_every_external_tier_simple_work_goes_to_haiku_and_the_rest_to_opus_medium(self):
        self.assertEqual(routed([], "coding", 2, after=perf.EXTERNAL), "haiku-medium")
        self.assertEqual(routed([], "coding", 2, after="haiku-medium"), "opus-medium")
        self.assertEqual(routed([], "coding", 3, after=perf.EXTERNAL), "opus-medium")
        self.assertEqual(routed([], "audit", 3, after=perf.EXTERNAL), "haiku-medium")

    def test_cycle_work_harness_work_and_hard_coding_go_external_then_opus_medium(self):
        for type_, c, cycle in (("coding", 3, True), ("harness-build", 2, False), ("harness-fix", 3, False), ("coding", 4.5, False)):
            self.assertEqual(routed([], type_, c, cycle=cycle), "neon-medium")
            self.assertEqual(routed([], type_, c, cycle=cycle, after=perf.EXTERNAL), "opus-medium")
        self.assertEqual(routed([], "coding", 3, cycle=True, after=perf.EXTERNAL + ["opus-medium"]), "opus-high")

    def test_route_never_sends_builds_to_sonnet_or_deepseek(self):
        for c, cycle in ((2, False), (3, False), (3, True), (5, False)):
            tier, seen = routed([], "coding", c, cycle=cycle), []
            while tier not in seen:
                seen.append(tier)
                tier = routed([], "coding", c, cycle=cycle, after=list(seen))
            self.assertFalse({"sonnet-high", "deepseek-high"} & set(seen), seen)

    def test_other_work_keeps_its_ladder(self):
        self.assertEqual(routed([], "bug-diagnosis", 2), "neon-medium")
        self.assertEqual(routed([], "bug-diagnosis", 4.5, after=perf.EXTERNAL), "sonnet-high")
        self.assertEqual(routed([], "bug-diagnosis", 2, after="sonnet-medium"), "sonnet-high")
        self.assertEqual(routed([], "audit", 4.5), "neon-medium")
        self.assertEqual(routed([], "cleanup", 4.5), "neon-medium")
        self.assertEqual(routed([], "cleanup", 3, cycle=True), "neon-medium")

    def test_diagnosis_and_device_runs_try_every_external_tier_then_sonnet(self):
        self.assertEqual(routed([], "device-run", 3), "neon-medium")
        self.assertEqual(routed([], "bug-diagnosis", 3, after=perf.EXTERNAL), "sonnet-high")
        self.assertEqual(routed([], "device-run", 3, after=perf.EXTERNAL), "sonnet-high")

    def test_an_escalation_steps_over_a_weak_tier_too(self):
        weak_opus = [dict(row("opus", "medium", "coding", 2), outcome="fail")] * 2
        self.assertEqual(routed(weak_opus, "coding", 2, after="haiku-medium"), "opus-high")

    def test_merges_go_external_then_claude_and_reviews_stay_on_claude(self):
        self.assertEqual(routed([], "merge", 2), "neon-medium")
        self.assertEqual(routed([], "merge", 2, after=perf.EXTERNAL), "haiku-medium")
        self.assertEqual(routed([], "merge", 3, after=perf.EXTERNAL), "sonnet-high")
        self.assertEqual(routed([], "review", 3), "sonnet-high")

    def test_after_a_retired_tier_a_low_merge_never_drops_below_it(self):
        self.assertEqual(routed([], "merge", 2, after="sonnet-medium"), "sonnet-high")
        self.assertEqual(routed([], "merge", 2, after="deepseek-high"), "neon-medium")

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
            for m in ("deepseek", "hydrogen", "neon", "sol"):
                a = SimpleNamespace(model=m, effort="high", type="coding", platform="none", task=m, complexity=2, outcome="pass",
                                    blocker="none", attempts=0, interventions=0, escalated_from=None, escalated_to=None, ktok=1,
                                    wall_min=None, note="t", date=None)
                with contextlib.redirect_stdout(io.StringIO()):
                    perf.add([], a, p)
            tiers = [perf.tier(f"{r['model']}/{r['effort']}") for r in map(json.loads, open(p))]
            self.assertEqual(tiers, ["deepseek-high", "hydrogen-high", "neon-high", "sol-high"])


if __name__ == "__main__":
    unittest.main()
