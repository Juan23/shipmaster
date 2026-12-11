#!/usr/bin/env python3
"""Worker performance log: `route` to pick a tier, `add` to record a finished worker, `attack` to record an attacker's round, `stats` for humans.

One log for every project, in this user-level skill folder: ~/.claude/skills/worker-routing/agent-performance-log.jsonl
"""
import argparse, collections, json, os, sys
from datetime import date

MODELS = {"haiku": "haiku-5.5", "sonnet": "sonnet-5.5", "opus": "opus-5.5",
          "deepseek": "deepseek-v4.1-flash", "hydrogen": "hydrogen-gemini-4", "neon": "neon-gemini-4",
          "sol": "gpt-6.2-sol", "kimi": "kimi-k3.1-pro", "glm": "glm-5.4"}  # retired tiers and shadow models too, so their rows still show in stats
TIER_NAME = {v: k for k, v in MODELS.items()}  # "gpt-6.2-sol" -> "sol": a model id's first word is not always its tier


def tier_name(model):
    return TIER_NAME.get(model, model.split("-")[0])
EFFORTS = ["low", "medium", "high", "xhigh", "max", "unknown"]
TYPES = ["audit", "design", "frontend", "merge", "cleanup", "coding", "bug-diagnosis", "harness-build", "device-run", "harness-fix", "review"]
LEGACY_TYPES = ["hosted-harness"]  # pre-split rows; readable in stats, not accepted by add/route
PLATFORMS = ["ios", "android", "both", "none"]
OUTCOMES = ["pass", "partial", "fail"]
BLOCKERS = ["none", "model", "env"]
REWORK_ORDER = "kind date task tier type complexity cycles wall_min note".split()
ATTACK_ORDER = "kind date task attacker found real unique ktok note".split()
ORDER = "date model effort type platform task complexity outcome blocker attempts interventions escalated_from escalated_to ktok wall_min note".split()


LOG_PATH = os.path.expanduser("~/.claude/skills/worker-routing/agent-performance-log.jsonl")


def tier(s):
    """'gpt-6.2-sol/high', 'sol/high' and 'sol-high' all become 'sol-high'."""
    if not s:
        return None
    m, e = s.split("/") if "/" in s else s.rsplit("-", 1)
    return f"{tier_name(m)}-{e}"


def load(p):
    return [json.loads(l) for l in open(p) if l.strip()] if os.path.exists(p) else []


def split(rows):
    """Worker rows, plus the set of tasks a later rework row charged back to them."""
    reworked = {r["task"] for r in rows if r.get("kind") == "rework"}
    return [r for r in rows if r.get("kind") not in ("rework", "attack")], reworked


def stats(rows, a):
    rows_all = rows
    rw = [r for r in rows if r.get("kind") == "rework" and (not a.type or r["type"] == a.type)]
    rows, reworked = split(rows)
    if a.type:
        rows = [r for r in rows if r["type"] == a.type]
    clean = [r for r in rows if r.get("blocker") != "env"]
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
            per = f"{sum(kt) / c['pass']:.0f}" if c["pass"] and kt else "-"
            rw = sum(r["task"] in reworked for r in v)
            print(f"  {str(k):34}{len(v):>4}{c['pass']:>6}{c['partial']:>6}{c['fail']:>6}{100 * c['pass'] / len(v):>6.0f}%{avg:>7.0f}{per:>10}{100 * rw / len(v):>5.0f}%")
        print()

    table("By tier (non-env):", row_tier, clean)
    table("By type x tier (non-env):", lambda r: f"{r['type']} / {row_tier(r)}", clean)
    table("By platform x tier (non-env, rows with a platform):", lambda r: f"{r['platform']} / {row_tier(r)}", [r for r in clean if r.get("platform") not in (None, "none")])
    table("By complexity x tier (non-env):", lambda r: f"c{bucket(r)} / {row_tier(r)}", clean)
    esc = collections.Counter((r["escalated_from"] or "-", row_tier(r)) for r in rows if r.get("escalated_from"))
    if esc:
        print("Escalations (from -> to):")
        for (f, to), n in esc.most_common():
            print(f"  {f} -> {to}: {n}")
    if rw:
        print("Rework (by tier of the worker whose output needed it):")
        g = collections.defaultdict(list)
        for r in rw:
            g[r["tier"]].append(r)
        for t in sorted(g):
            v = g[t]
            print(f"  {t:34}{len(v):>3} reworks, {sum(r['cycles'] for r in v)} rebuild/retest cycles, {sum(r.get('wall_min') or 0 for r in v):.0f} min")
    attacks = [r for r in rows_all if r.get("kind") == "attack"]
    if attacks:
        g = collections.defaultdict(list)
        for r in attacks:
            g[r["attacker"]].append(r)
        print("\nAttackers:")
        print(f"  {'attacker':34}{'rounds':>7}{'found':>7}{'real':>6}{'real%':>7}{'unique':>8}{'real/round':>12}")
        for t in sorted(g):
            v = g[t]
            found, real = sum(r["found"] for r in v), sum(r["real"] for r in v)
            pct = f"{100 * real / found:.0f}%" if found else "-"
            print(f"  {t:34}{len(v):>7}{found:>7}{real:>6}{pct:>7}{sum(r['unique'] for r in v):>8}{real / len(v):>12.1f}")


# Owner rule (2026-12-11): Sol builds by default, Claude designs and reviews, and Neon attacks.
OPUS = ["opus-medium", "opus-high", "opus-xhigh"]
CLAUDE = ["sonnet-high"] + OPUS
TIERS = ["sol-medium", "sol-high", "sol-xhigh"] + CLAUDE
# Merges, device runs and harness fixes need writes outside Sol's sandbox.
CLAUDE_ONLY = ("review", "frontend", "merge", "device-run", "harness-fix")
ATTACKERS = ["neon-high", "sol-medium"] + CLAUDE
# Tiers no longer routed: `--after` accepts and ignores them, so old commands keep working. Their rows still show in stats.
RETIRED = {"haiku-high": None, "haiku-medium": None, "haiku-xhigh": None, "sonnet-medium": None,
           "deepseek-high": None, "hydrogen-medium": None, "opus-low": "sonnet-high",
           "hydrogen-high": None, "neon-medium": None}


def row_tier(r):
    return f"{tier_name(r['model'])}-{r['effort']}"


def ladder_for(type_, tried):
    """Reviews climb the full ladder from the tried tier; worker tasks skip tried tiers."""
    ladder = CLAUDE if type_ in CLAUDE_ONLY else TIERS
    return ladder if type_ == "review" else [x for x in ladder if x not in tried]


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
    """Cheapest tier the evidence doesn't rule out. Evidence: same type, non-env, known effort,
    complexity within 1.0. Score = (pass + partial/2) / n. With n >= 2, score < .5 is 'weak' and is stepped over. Weakness doesn't propagate down: escalated tasks are the
    hardest ones, so a strong tier's failures say little about a cheaper tier with its own record.
    A reworked row loses 0.5: a pass that needed another build/test cycle scores like a partial."""
    rows, reworked = split(rows)
    stalled = [tier(x) for x in a.after or []]
    tried = [RETIRED.get(x, x) for x in stalled]
    ladder = ladder_for(a.type, tried)
    if not ladder:
        print(f"route: none (every tier tried: {', '.join(stalled)}); tell the owner")
        return
    ev = collections.defaultdict(list)
    for r in rows:
        t = row_tier(r)
        if r["type"] == a.type and r.get("blocker") != "env" and t in ladder and abs((r.get("complexity") or 0) - a.complexity) <= 1.0:
            ev[t].append(r)
    val = lambda r: max({"pass": 1, "partial": 0.5}.get(r["outcome"], 0) - 0.5 * (r["task"] in reworked), 0)
    score = {t: sum(val(r) for r in v) / len(v) for t, v in ev.items()}
    weak = [i for i, t in enumerate(ladder) if len(ev[t]) >= 2 and score[t] < 0.5]
    i, why = 0, [f"cheapest {ladder[0]}"]
    if a.type == "review":
        for after in tried:
            if after in ladder:
                i = max(i, min(ladder.index(after) + 1, len(ladder) - 1))
    if stalled:
        why.append(f"after {', '.join(stalled)} stalled")
    while i in weak and i < len(ladder) - 1:
        why.append(f"skipped {ladder[i]}: weak")
        i += 1
    print(f"route: {ladder[i]} ({'; '.join(why)})")
    print("  ladder: " + " > ".join(ladder))
    for t in ladder:
        if ev[t]:
            c = collections.Counter(r["outcome"] for r in ev[t])
            kt = [r["ktok"] for r in ev[t] if isinstance(r.get("ktok"), (int, float))]
            rw = sum(r["task"] in reworked for r in ev[t])
            print(f"  {t}: {c['pass']}/{c['partial']}/{c['fail']} p/pt/f, {rw} reworked, score {score[t]:.2f}, avg {sum(kt) / max(len(kt), 1):.0f}k")


def add(rows, a, p):
    model = MODELS.get(a.model.split("-")[0])
    if not model:
        sys.exit(f"model must be one of {list(MODELS)}")
    r = {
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
        "escalated_from": tier(a.escalated_from),
        "escalated_to": tier(a.escalated_to),
        "ktok": a.ktok,
        "wall_min": a.wall_min,
        "note": a.note,
    }
    with open(p, "a") as f:
        f.write(json.dumps({k: r[k] for k in ORDER}) + "\n")
    print(f"appended row {len(rows) + 1} to {p}")


def rework(rows, a, p):
    """Charge a defect found after a worker's row back to that worker: latest worker row with this exact task."""
    src = [r for r in split(rows)[0] if r["task"] == a.task]
    if not src:
        near = sorted({r["task"] for r in rows if a.task.lower() in r["task"].lower()})[:5]
        sys.exit(f"perf.py: no worker row with task {a.task!r}" + (f"; close: {near}" if near else ""))
    w = src[-1]
    r = {"kind": "rework", "date": a.date or date.today().isoformat(), "task": a.task, "tier": tier(f"{w['model']}/{w['effort']}"),
         "type": w["type"], "complexity": w["complexity"], "cycles": a.cycles, "wall_min": a.wall_min, "note": a.note}
    with open(p, "a") as f:
        f.write(json.dumps({k: r[k] for k in REWORK_ORDER}) + "\n")
    print(f"appended rework row {len(rows) + 1} against {r['tier']} ({w['date']}) to {p}")


def attack(rows, a, p):
    """One row per attacker per round."""
    if not 0 <= a.unique <= a.real <= a.found:
        sys.exit(f"perf.py: need 0 <= unique <= real <= found, got found={a.found} real={a.real} unique={a.unique}")
    r = {"kind": "attack", "date": a.date or date.today().isoformat(), "task": a.task, "attacker": a.attacker,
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
    ro.add_argument("--after", nargs="+", choices=TIERS + list(RETIRED), help="each tier that stalled on this task; route goes past them")
    rw = sub.add_parser("rework", help="a defect found in a worker's accepted output forced another build/test cycle")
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
    d.add_argument("--ktok", required=True, type=int)
    d.add_argument("--escalated-from")
    d.add_argument("--escalated-to")
    d.add_argument("--wall-min", type=float)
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
