# shipmaster

Claude Code skills for routing workers from a performance log and reviewing changes. Claude orchestrates and reviews.

- **attack-round** runs Codex and agy at the same time as read-only reviewers of the committed branch (20 minutes each at most) alongside Claude's `merge-reviewer`, whatever the builder. Claude builds every task.
- **worker-routing** picks a tier for each task and records worker outcomes.

## worker-routing

Run `perf.py route` before dispatching a worker and `perf.py add` when it finishes. Routing skips worker tiers already tried and moves past weak tiers when a later tier is available. `perf.py rework` lowers a tier's score when its accepted work needs another build or test cycle.

```bash
python3 ~/.claude/skills/worker-routing/perf.py route --type coding --complexity 3
python3 ~/.claude/skills/worker-routing/perf.py stats
```

Claude builds every task: routing climbs `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh`. Codex (Sol) and agy are kept for the attack round and short second opinions (worker-routing, Second opinions), because their plans are small. `perf.py attack` records each attacker's findings per round, and `stats` shows which finds more. PR reviews use `merge-reviewer`. See [worker-routing](skills/worker-routing/SKILL.md) for the full rules.

The log has one JSON line per worker, per rework and per attacker round, and is shared by every project on the machine: `~/.claude/skills/worker-routing/agent-performance-log.jsonl`. It never goes in this repo, and `.gitignore` blocks it if it ends up here.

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
