# shipmaster

Claude Code skills for routing workers from a performance log and reviewing changes. Claude or Codex orchestrates. Claude gives final merge approval.

- **attack-round**, under either orchestrator, runs agy (Neon Medium) when available on each code PR round alongside Claude's `merge-reviewer` until triage keeps no findings from a round, with another model when agy is unavailable.
- **worker-routing** picks a tier for each task and records worker outcomes. Opus Medium is the default worker, then Opus High; `default_worker` in tiers.json changes it. Opus 5.6 Medium does the final review. Sonnet 5.6 Medium takes mechanical work. Astra Medium checks every visible or audible change: a phone app live on the simulator, the rest from a clip. Neon Medium does pre-PR reviews and attacks. Neon also audits. Helium checks facts.
- **device-design** points front-end work to the live Apple and Google design guidelines.

## worker-routing

Run `perf.py route` before dispatching a worker and `perf.py add` when it finishes. Routing skips worker tiers already tried and moves past weak tiers when a later tier is available. `perf.py rework` lowers a tier's score when its accepted work needs another build or test cycle.

```bash
python3 ~/.claude/skills/worker-routing/perf.py route --orchestrator claude --type coding --complexity 3
python3 ~/.claude/skills/worker-routing/perf.py stats
```

Configure the default worker and the available model and effort pairs in [tiers.json](skills/worker-routing/tiers.json). Follow the [routing guide](skills/worker-routing/SKILL.md) for quotas, roles, evidence and timing.

The log has one JSON line per worker, per rework and per attacker round, and is shared by every project on the machine: `~/.claude/skills/worker-routing/agent-performance-log.jsonl`. It never goes in this repo, and `.gitignore` blocks it if it ends up here.

## Install

```bash
git clone https://github.com/Juan23/shipmaster ~/Projects/shipmaster
mkdir -p ~/.claude/skills/worker-routing ~/.claude/agents
ln -sfn ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
mkdir -p ~/.codex/skills
ln -sfn ~/Projects/shipmaster/skills/device-design ~/.claude/skills/device-design
ln -sfn ~/Projects/shipmaster/skills/device-design ~/.codex/skills/device-design
ln -sf ~/Projects/shipmaster/skills/worker-routing/{SKILL.md,m1air.md,fx505.md,m1-job.sh,perf.py,live-check.sh,run-agy-print.py,run-external.sh,run-neon.py,usage.py} ~/.claude/skills/worker-routing/
ln -sf ~/Projects/shipmaster/agents/*.md ~/.claude/agents/
touch ~/.claude/skills/worker-routing/agent-performance-log.jsonl
```

The links let `git pull` update the installed files. The log stays in `~/.claude/skills/worker-routing/`. After a pull that adds a file or changes the agent list, run the `ln` commands above again and remove broken links in `~/.claude/agents/` and `~/.claude/skills/`.

You also need Claude Code with the Agent tool, `git`, Python 3, and signed-in Codex and agy CLIs.
