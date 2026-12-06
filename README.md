# shipmaster

Claude Code skills for routing workers from a performance log and reviewing changes. Claude orchestrates and reviews.

- **attack-round** runs a 20-minute read-only review of the committed branch alongside Claude's `merge-reviewer`, by another tool than the builder's: Codex for agy builds, Claude for Sol and Claude builds.
- **worker-routing** picks a tier for each task and records worker outcomes.

## worker-routing

Run `perf.py route` before dispatching a worker and `perf.py add` when it finishes. Routing skips worker tiers already tried and moves past weak tiers when a later tier is available. `perf.py rework` lowers a tier's score when its accepted work needs another build or test cycle.

```bash
python3 ~/.claude/skills/worker-routing/perf.py route --type coding --complexity 3
python3 ~/.claude/skills/worker-routing/perf.py stats
```

agy goes first: the default worker ladder is `neon-medium` → `hydrogen-high` → `sol-medium` → `sol-high`, and cheap work swaps the two agy tiers. Sol needs at least 20% left in both its 5-hour and weekly Codex windows. Merges, device runs and harness fixes skip Sol, whose sandbox cannot write to git or the device tool folders: cheap ones try Hydrogen then Neon, others Neon then Hydrogen. The orchestrator commits Sol's diff.

When the Sol and agy tiers on the task's ladder are down, out of quota, or have all stalled, fall back to Claude's `sonnet-high` and then the Opus tiers.

Cheap fan-out runs 10 Hydrogen workers when an automatic check can pick a winner or the work splits into 10 pieces. Record one log row for the fan-out. Claude reviews go from `sonnet-high` through the Opus tiers. PR reviews use `merge-reviewer`. See [worker-routing](skills/worker-routing/SKILL.md) for the full rules.

The log has one JSON line per worker and per rework, and is shared by every project on the machine: `~/.claude/skills/worker-routing/agent-performance-log.jsonl`. It never goes in this repo, and `.gitignore` blocks it if it ends up here.

## Install

```bash
git clone https://github.com/Juan23/shipmaster ~/Projects/shipmaster
mkdir -p ~/.claude/skills/worker-routing ~/.claude/agents
ln -sfn ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
ln -sf ~/Projects/shipmaster/skills/worker-routing/{SKILL.md,perf.py,run-external.sh,usage.py} ~/.claude/skills/worker-routing/
ln -sf ~/Projects/shipmaster/agents/*.md ~/.claude/agents/
touch ~/.claude/skills/worker-routing/agent-performance-log.jsonl
```

The links let `git pull` update the installed files. The log stays in `~/.claude/skills/worker-routing/`. After a pull that changes the agent list, refresh the agent links with the command above and remove broken links in `~/.claude/agents/` and `~/.claude/skills/`.

You also need Claude Code with the Agent tool, `git`, Python 3, and signed-in Codex and agy CLIs.
