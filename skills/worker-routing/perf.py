#!/usr/bin/env python3
"""Worker performance log: `route` to pick a tier, `add` to record a finished worker, `attack` to record an attacker's round, `stats` for humans.

One log for every project, in this user-level skill folder: ~/.claude/skills/worker-routing/agent-performance-log.jsonl
"""
import uuid, time, math
import argparse, collections, json, os, re, sys
from datetime import date

MODELS = {"astra": "gpt-6.3-astra", "haiku": "haiku-5.5", "sonnet": "sonnet-5.6", "opus": "opus-5.6",
          "deepseek": "deepseek-v4.1-flash", "hydrogen": "hydrogen-gemini-4", "neon": "neon-gemini-4", "helium": "helium-gemini",
          "sol": "gpt-6.2-sol", "kimi": "kimi-k3.1-pro", "glm": "glm-5.4"}  # retired tiers and shadow models too, so their rows still show in stats
TIER_NAME = {v: k for k, v in MODELS.items()}  # "gpt-6.2-sol" -> "sol": a model id's first word is not always its tier


def tier_name(model):
    """A superseded version, such as sonnet-5.5, keeps its full name, so its rows never count for the current one."""
    return TIER_NAME.get(model, model)
EFFORTS = ["low", "medium", "high", "xhigh", "max", "unknown"]
TYPES = ["audit", "design", "frontend", "merge", "cleanup", "coding", "bug-diagnosis", "harness-build", "device-run", "harness-fix", "review", "pre-pr", "attack", "fact-check", "media-check"]
LEGACY_TYPES = ["hosted-harness"]  # pre-split rows; readable in stats, not accepted by add/route
PLATFORMS = ["ios", "android", "both", "none"]
OUTCOMES = ["pass", "partial", "fail"]
BLOCKERS = ["none", "model", "env"]
REWORK_ORDER = "kind run_id date task tier type complexity cycles wall_min note".split()
ATTACK_ORDER = "kind date task attacker found real unique ktok note".split()
ORDER = "run_id date model effort type platform task complexity outcome blocker attempts interventions escalated_from escalated_to ktok wall_min note".split()


LOG_PATH = os.path.expanduser("~/.claude/skills/worker-routing/agent-performance-log.jsonl")


def tier(s):
    """'gpt-6.2-sol/high', 'sol/high' and 'sol-high' all become 'sol-high'."""
    if not s:
        return None
    m, e = s.split("/") if "/" in s else s.rsplit("-", 1)
    return f"{tier_name(m)}-{e}"


def versioned(s):
    """'sonnet-high' becomes 'sonnet-5.6-high': a stored tier names its model version, so a later version never inherits it."""
    t = tier(s)
    if not t:
        return None
    m, e = t.rsplit("-", 1)
    return f"{MODELS.get(m, m)}-{e}"


def stored_tier(s):
    """The tier to show for a stored value. Rows from before 5.6 hold no version: a bare sonnet or opus there is 5.5."""
    unversioned = re.fullmatch(r"(sonnet|opus)-([a-z]+)", s)
    return f"{unversioned[1]}-5.5-{unversioned[2]}" if unversioned else tier(s)


def load(p):
    return [json.loads(l) for l in open(p) if l.strip()] if os.path.exists(p) else []


def split(rows):
    workers, latest, charges = [], {}, collections.defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("kind") == "attack":
            continue
        if r.get("kind") == "rework":
            # The legacy writer always charged the last preceding row for this task.
            key = r.get("run_id") or latest.get(r["task"])
            if key:
                charges[key].append(r)
        else:
            key = r.get("run_id") or f"legacy-{i+1}"
            workers.append(dict(r, run_id=key))
            latest[r["task"]] = key
    return workers, charges


def stats(rows, a):
    rows_all = rows
    rw = [r for r in rows if r.get("kind") == "rework" and (not a.type or r["type"] == a.type)]
    rows, reworked = split(rows)
    version_tier = {id(c): row_tier(w) for w in rows for c in reworked.get(w["run_id"], [])}
    if a.type:
        rows = [r for r in rows if r["type"] == a.type]
    clean = [r for r in rows if r.get("blocker") != "env"]
    print(f"Timed: {sum((r.get('wall_min') or 0)>0 for r in rows)}/{len(rows)}")
    print(f"{len(rows)} rows ({len(clean)} non-env){' type=' + a.type if a.type else ''}\n")

    def table(title, key, src):
        g = collections.defaultdict(list)
        for r in src:
            g[key(r)].append(r)
        print(title)
        print(f"  {'group':34}{'n':>4}{'pass':>6}{'part':>6}{'fail':>6}{'pass%':>7}{'ktok':>7}{'ktok/pass':>10}{'rw%':>6}")
        for k in sorted(g, key=str):
            v = g[k]
            c = collections.Counter(r["outcome"] for r in v)
            kt = [r["ktok"] for r in v if isinstance(r.get("ktok"), (int, float))]
            avg = sum(kt) / len(kt) if kt else 0
            known_passes = sum(r["outcome"] == "pass" and isinstance(r.get("ktok"), (int, float)) for r in v)
            per = f"{sum(kt) / known_passes:.0f}" if known_passes else "-"
            rw = sum(r["run_id"] in reworked for r in v)
            print(f"  {str(k):34}{len(v):>4}{c['pass']:>6}{c['partial']:>6}{c['fail']:>6}{100 * c['pass'] / len(v):>6.0f}%{avg:>7.0f}{per:>10}{100 * rw / len(v):>5.0f}%")
        print()

    table("By tier (non-env):", row_tier, clean)
    table("By type x tier (non-env):", lambda r: f"{r['type']} / {row_tier(r)}", clean)
    table("By platform x tier (non-env, rows with a platform):", lambda r: f"{r['platform']} / {row_tier(r)}", [r for r in clean if r.get("platform") not in (None, "none")])
    table("By complexity x tier (non-env):", lambda r: f"c{bucket(r)} / {row_tier(r)}", clean)
    esc = collections.Counter((stored_tier(r["escalated_from"]), row_tier(r)) for r in rows if r.get("escalated_from"))
    if esc:
        print("Escalations (from -> to):")
        for (f, to), n in esc.most_common():
            print(f"  {f} -> {to}: {n}")
    if rw:
        print("Rework (by tier of the worker whose output needed it):")
        g = collections.defaultdict(list)
        for r in rw:
            g[version_tier.get(id(r), r["tier"])].append(r)
        for t in sorted(g):
            v = g[t]
            print(f"  {t:34}{len(v):>3} reworks, {sum(r['cycles'] for r in v)} rebuild/retest cycles, {sum(r.get('wall_min') or 0 for r in v):.0f} min")
    attacks = [r for r in rows_all if r.get("kind") == "attack"]
    if attacks:
        g = collections.defaultdict(list)
        for r in attacks:
            g[stored_tier(r["attacker"])].append(r)
        print("\nAttackers:")
        print(f"  {'attacker':34}{'rounds':>7}{'found':>7}{'real':>6}{'real%':>7}{'unique':>8}{'real/round':>12}")
        for t in sorted(g):
            v = g[t]
            found, real = sum(r["found"] for r in v), sum(r["real"] for r in v)
            pct = f"{100 * real / found:.0f}%" if found else "-"
            print(f"  {t:34}{len(v):>7}{found:>7}{real:>6}{pct:>7}{sum(r['unique'] for r in v):>8}{real / len(v):>12.1f}")


# Owner rule (2027-01-01): `default_worker` in tiers.json builds first under both orchestrators, then Opus. Neon never builds.
# Owner rule (2027-01-01): Astra does every media check, and builds only when it is the default worker.
# Owner rule (2026-12-19): Helium takes fact checks under both orchestrators. It is not in the NEON pool, so a faster Neon cannot take them back.
HELIUM = ["helium-high"]
NEON = ["neon-medium", "neon-high"]
CLAUDE = ["sonnet-medium", "sonnet-high", "opus-medium", "opus-high"]
REVIEWERS = CLAUDE[1:]
OPUS = CLAUDE[2:]
# Astra's sandbox blocks writes outside the checkout, so merges, device runs and harness fixes stay on Opus. So does design.
BUILD_TYPES = ("cleanup", "coding", "bug-diagnosis", "harness-build", "frontend")
ASTRA = ["astra-medium", "astra-high"]
TIERS = HELIUM + NEON + CLAUDE + ASTRA
ATTACKERS = HELIUM + NEON + REVIEWERS
# Tiers no longer routed: `--after` accepts and ignores them, so old commands keep working. Their rows still show in stats.
RETIRED = ["haiku-high", "haiku-medium", "haiku-xhigh", "opus-low", "opus-xhigh", "astra-xhigh",
           "deepseek-high", "hydrogen-medium", "hydrogen-high", "sol-medium", "sol-high", "sol-xhigh"]


def row_tier(r):
    return f"{tier_name(r['model'])}-{r['effort']}"


def ladder_for(a, tried):
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "tiers.json")) as config:
        tiers = json.load(config)
    enabled, default = set(tiers["enabled"]), tiers["default_worker"]
    unknown = (enabled | {default}) - set(TIERS)
    if unknown:
        sys.exit(f"unknown tiers: {unknown}")
    if a.only:
        enabled.intersection_update(a.only)
    claude = a.orchestrator == "claude"
    mechanical = ["sonnet-medium"] if a.complexity < 2 else []
    builders = [default] + [x for x in OPUS if x != default]
    if claude:
        workers = mechanical + (builders if a.type in BUILD_TYPES else OPUS)
    else:  # Opus Medium is the only Claude tier that may build for Codex
        workers = [x for x in builders if x == "opus-medium" or x not in CLAUDE] if a.type in BUILD_TYPES else []
    if a.type == "review":
        ladder = OPUS
    elif a.type == "fact-check":
        ladder = HELIUM + ["neon-high"] + workers
    elif a.type in ("pre-pr", "attack"):
        ladder = ["neon-medium"] + REVIEWERS
    elif a.type == "media-check":
        ladder = ["astra-medium"]  # only Astra reads video and audio
    else:
        ladder = (NEON if a.type == "audit" else []) + workers
    return [x for x in ladder if x in enabled and x not in tried]


def cx(s):
    """argparse type: complexity 1.0-5.0, at most one decimal place."""
    try:
        v = float(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"complexity must be a number 1-5, got {s!r}")
    if not 1 <= v <= 5 or round(v, 1) != v:
        raise argparse.ArgumentTypeError("complexity must be 1-5 with at most one decimal place (e.g. 3.5)")
    return int(v) if v == int(v) else v


def bucket(r):
    """Whole-number bucket for stats tables (half rounds up), so 3.5 groups with c4."""
    c = r.get("complexity")
    return "?" if c is None else int(c + 0.5)


def route(rows, a):
    """Choose by eligibility, quality and observed time per clean pass. Evidence: same type, non-env, known effort,
    complexity within 1.0. Score = (pass + partial/2) / n. With n >= 2, score < .5 is 'weak' and is stepped over. Weakness doesn't propagate down: escalated tasks are the
    hardest ones, so a strong tier's failures say little about a cheaper tier with its own record.
    A reworked row loses 0.5: a pass that needed another build/test cycle scores like a partial."""
    rows, reworked = split(rows)
    stalled = [tier(x) for x in a.after or []]
    ladder = ladder_for(a, stalled)
    if not ladder:
        print(f"route: none (no eligible tier for {a.type} under {a.orchestrator})")
        return
    ev = collections.defaultdict(list)
    for r in rows:
        t = row_tier(r)
        if r["type"] == a.type and r.get("blocker") != "env" and t in ladder and abs((r.get("complexity") or 0) - a.complexity) <= 1.0:
            ev[t].append(r)
    val = lambda r: max({"pass": 1, "partial": 0.5}.get(r["outcome"], 0) - 0.5 * (r["run_id"] in reworked), 0)
    score = {t: sum(val(r) for r in v) / len(v) for t, v in ev.items()}
    weak = [i for i, t in enumerate(ladder) if len(ev[t]) >= 2 and score[t] < 0.5]
    i, why = 0, [f"default {ladder[0]}"]
    if stalled:
        why.append(f"after {', '.join(stalled)} stalled")
    while i in weak and i < len(ladder) - 1:
        why.append(f"skipped {ladder[i]}: weak")
        i += 1
    # Compare observed minutes per clean success only with sufficient timing coverage.
    costs = {}
    for idx,t in enumerate(ladder):
        recent = ev[t][-30:]
        timed = [r for r in recent if (r.get("wall_min") or 0) > 0]
        if idx in weak or len(timed) < 5 or 2*len(timed) < len(recent):
            continue
        minutes = sum(r["wall_min"] + sum(c.get("wall_min") or 0 for c in reworked.get(r["run_id"], [])) for r in timed)
        accepted = sum(r["outcome"]=="pass" and r["run_id"] not in reworked for r in timed)
        costs[idx] = minutes/accepted if accepted else math.inf
    if i in costs and ladder[i] not in CLAUDE and a.type not in ("review", "pre-pr", "attack"):
        # A faster model of another quota pool must not jump the owner's pool order.
        pool = next(p for p in (HELIUM, NEON, ASTRA) if ladder[i] in p)
        i = min((x for x in costs if ladder[x] in pool), key=costs.get)
        why.append(f"estimated {costs[i]:.1f} min/clean pass")
    print(f"route: {ladder[i]} ({'; '.join(why)})")
    print(f"  started-at: {time.time():.3f}")
    print("  ladder: " + " > ".join(ladder))
    for t in ladder:
        if ev[t]:
            c = collections.Counter(r["outcome"] for r in ev[t])
            kt = [r["ktok"] for r in ev[t] if isinstance(r.get("ktok"), (int, float))]
            rw = sum(r["run_id"] in reworked for r in ev[t])
            print(f"  {t}: {c['pass']}/{c['partial']}/{c['fail']} p/pt/f, {rw} reworked, score {score[t]:.2f}, avg {sum(kt) / max(len(kt), 1):.0f}k")


def add(rows, a, p):
    tokens = {}
    if getattr(a,"events",None):
        duration = a.events + ".seconds"
        if a.wall_min is None and os.path.isfile(duration) and os.path.getmtime(duration) >= os.path.getmtime(a.events):
            with open(duration) as elapsed:
                a.wall_min = float(elapsed.read()) / 60
        totals = collections.Counter()
        with open(a.events) as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event,dict) and event.get("type") == "turn.completed":
                    totals.update(event.get("usage") or {})
        if "input_tokens" in totals and "output_tokens" in totals:
            tokens["output_tokens"] = totals["output_tokens"]
            if "cached_input_tokens" in totals:
                tokens["cached_input"] = totals["cached_input_tokens"]
                tokens["uncached_input"] = totals["input_tokens"] - totals["cached_input_tokens"]
            a.ktok = round((totals["input_tokens"] + totals["output_tokens"])/1000)
    if getattr(a,"started_at",None) is not None and a.wall_min is None:
        a.wall_min = (time.time()-a.started_at)/60
    if a.wall_min is not None and (not math.isfinite(a.wall_min) or a.wall_min < 0):
        sys.exit("invalid duration")
    model = MODELS.get(tier_name(a.model))
    if not model:
        sys.exit(f"model must be one of {list(MODELS)}")
    r = {
        "run_id": uuid.uuid4().hex,
        "date": a.date or date.today().isoformat(),
        "model": model,
        "effort": a.effort,
        "type": a.type,
        "platform": a.platform,
        "task": a.task,
        "complexity": a.complexity,
        "outcome": a.outcome,
        "blocker": a.blocker,
        "attempts": a.attempts,
        "interventions": a.interventions,
        "escalated_from": versioned(a.escalated_from),
        "escalated_to": versioned(a.escalated_to),
        "ktok": a.ktok,
        "wall_min": a.wall_min,
        "note": a.note,
    }
    with open(p, "a") as f:
        f.write(json.dumps({**{k: r[k] for k in ORDER}, **tokens}) + "\n")
    print(f"appended row {len(rows) + 1} to {p} run-id={r['run_id']}")


def rework(rows, a, p):
    """Only an unambiguous worker may be charged."""
    src = [r for r in split(rows)[0] if r["task"] == a.task]
    if not src:
        near = sorted({r["task"] for r in rows if a.task.lower() in r["task"].lower()})[:5]
        sys.exit(f"perf.py: no worker row with task {a.task!r}" + (f"; close: {near}" if near else ""))
    if getattr(a,"run_id",None):
        src = [r for r in src if r["run_id"] == a.run_id]
    if len(src) != 1:
        sys.exit("specify matching --run-id: " + ", ".join(r["run_id"] for r in src))
    w = src[0]
    r = {"kind": "rework", "run_id": w["run_id"], "date": a.date or date.today().isoformat(), "task": a.task, "tier": tier(f"{w['model']}/{w['effort']}"),
         "type": w["type"], "complexity": w["complexity"], "cycles": a.cycles, "wall_min": a.wall_min, "note": a.note}
    with open(p, "a") as f:
        f.write(json.dumps({k: r[k] for k in REWORK_ORDER}) + "\n")
    print(f"appended rework row {len(rows) + 1} against {r['tier']} ({w['date']}) to {p}")


def attack(rows, a, p):
    """One row per attacker per round."""
    if not 0 <= a.unique <= a.real <= a.found:
        sys.exit(f"perf.py: need 0 <= unique <= real <= found, got found={a.found} real={a.real} unique={a.unique}")
    r = {"kind": "attack", "date": a.date or date.today().isoformat(), "task": a.task, "attacker": versioned(a.attacker),
         "found": a.found, "real": a.real, "unique": a.unique, "ktok": a.ktok, "note": a.note}
    with open(p, "a") as f:
        f.write(json.dumps({k: r[k] for k in ATTACK_ORDER}) + "\n")
    print(f"appended attack row {len(rows) + 1} for {a.attacker} to {p}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", help="override log path")
    ap.add_argument("--init", action="store_true", help="allow creating the log on its first add")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stats")
    s.add_argument("--type", choices=TYPES + LEGACY_TYPES)
    sub.add_parser("path")
    ro = sub.add_parser("route")
    ro.add_argument("--type", required=True, choices=TYPES)
    ro.add_argument("--complexity", required=True, type=cx)
    ro.add_argument("--orchestrator", choices=["codex","claude"], default="codex" if os.getenv("CODEX_THREAD_ID") else "claude")
    ro.add_argument("--only", nargs="+", choices=TIERS)
    ro.add_argument("--after", nargs="+", choices=TIERS + RETIRED, help="each tier that stalled on this task; route goes past them")
    rw = sub.add_parser("rework", help="a defect found in a worker's accepted output forced another build/test cycle")
    rw.add_argument("--run-id")
    rw.add_argument("--task", required=True, help="exact --task of the worker row that produced the defect")
    rw.add_argument("--cycles", required=True, type=int, help="extra build/test cycles the defect caused (>= 1)")
    rw.add_argument("--wall-min", type=float, help="wall-clock minutes the rework cost")
    rw.add_argument("--date")
    rw.add_argument("--note", required=True)
    at = sub.add_parser("attack", help="one attacker's findings in one pull request round")
    at.add_argument("--attacker", required=True, choices=ATTACKERS)
    at.add_argument("--task", required=True, help="exact task of the pull request round")
    at.add_argument("--found", required=True, type=int, help="findings the attacker reported")
    at.add_argument("--real", required=True, type=int, help="findings that survived triage")
    at.add_argument("--unique", required=True, type=int, help="real findings that appear only in this attacker's report for the round. Check the merge-reviewer's report too.")
    at.add_argument("--ktok", type=int)
    at.add_argument("--date")
    at.add_argument("--note", required=True)
    d = sub.add_parser("add")
    d.add_argument("--model", required=True, help=" | ".join(MODELS))
    d.add_argument("--effort", required=True, choices=EFFORTS)
    d.add_argument("--type", required=True, choices=TYPES)
    d.add_argument("--platform", choices=PLATFORMS, default="none", help="device platform the task touched (default none)")
    d.add_argument("--task", required=True)
    d.add_argument("--complexity", required=True, type=cx)
    d.add_argument("--outcome", required=True, choices=OUTCOMES)
    d.add_argument("--blocker", required=True, choices=BLOCKERS)
    d.add_argument("--attempts", required=True, type=int)
    d.add_argument("--interventions", required=True, type=int)
    d.add_argument("--ktok", type=int)
    d.add_argument("--events", help="Codex JSONL usage stream")
    d.add_argument("--escalated-from")
    d.add_argument("--escalated-to")
    timing = d.add_mutually_exclusive_group()
    timing.add_argument("--wall-min", type=float)
    timing.add_argument("--started-at", type=float, help="Unix seconds at dispatch")
    d.add_argument("--date")
    d.add_argument("--note", required=True)
    a = ap.parse_args()
    p = a.log or LOG_PATH
    if a.cmd != "path" and not os.path.exists(p) and not (a.cmd == "add" and a.init):
        sys.exit(f"perf.py: no log at {p}; pass --init with add to start it")
    if a.cmd == "path":
        print(p)
    elif a.cmd == "route":
        route(load(p), a)
    elif a.cmd == "stats":
        stats(load(p), a)
    elif a.cmd == "attack":
        attack(load(p), a, p)
    elif a.cmd == "rework":
        if a.cycles < 1:
            sys.exit("perf.py: --cycles must be >= 1")
        rework(load(p), a, p)
    else:
        add(load(p), a, p)


if __name__ == "__main__":
    main()
