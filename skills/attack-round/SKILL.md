---
name: attack-round
description: Run a read-only reviewer of another tool (Codex for agy builds, Claude otherwise) on the committed branch alongside each merge-reviewer round for a code change. Triage the findings and fix the real ones.
---

# Attack round

Owner's choice, 2026-11-19: attack reviewers run **at the same time as** the merge-reviewer round, so the wait is the slower of the two, not their sum. Attackers never build, never run apps or emulators, and never replace a Claude review.

## When

- First change on a pull request: after the builder's own checks pass and the work is committed, pushed and its pull request opened, start it in the background and spawn merge-reviewer round 1 at once.
- Later changes on the same pull request, once pushed: run it again alongside that round's merge-reviewer.
- Skip it for wording, layout or colour changes, and for docs-only changes.

## Who attacks (owner, 2026-12-06)

The attacker uses a different tool from the builder:

| Builder | Attacker |
|---|---|
| agy (`hydrogen-high`, `neon-medium`) | Codex (Sol), through the script below |
| Sol, because agy is out of quota or its tiers stalled | Claude |
| Claude, because agy and Sol are out of quota | Claude |

Before the Codex round, run `python3 ~/.claude/skills/worker-routing/usage.py`. If Sol says `skip` or `small`, Claude attacks: a 20-minute review is not a small task.

## Run: Codex

Run this in the background from the branch's checkout. Allow up to two minutes for the ping and 20 minutes for the review.

```bash
~/.claude/skills/attack-round/attack-round.sh --base origin/main --out "$SCRATCH/attack-round"
```

- Codex runs `gpt-6.2-sol` at medium effort in its read-only sandbox, in a throwaway worktree at the branch's commit that is deleted at the end.
- The review gets 20 minutes by default (`ATTACK_LIMIT` in seconds). At the limit, the reviewer and its child processes are stopped.
- The `--out` folder contains `findings.md` with the Codex status (`done`, `timeout`, `failed` or `skipped`) and any findings.
- `skipped` or `failed`: Claude attacks in its place. `timeout`: tell the owner one line (the status line and its `*.err` file in the `--out` folder) and carry on with the merge-reviewer round.

## Run: Claude

Spawn a new background subagent at the tier `perf.py route --type review --complexity <the change's #.#>` gives. It is not merge-reviewer and has not seen the work. Its brief is `prompts/common.md` with `{{BASE}}` replaced by the base ref, plus the branch's checkout path. Save its answer as `findings.md` in the `--out` folder.

## Triage

One worker (type `audit`, tier from `worker-routing`) checks each finding against the code. It is not the builder's tool: route `--after` the builder's tool's tiers, so an agy build is triaged by Sol, and a Sol build by agy or, when agy is out of quota, Claude.
- Keep it only if its scenario holds. Drop findings without a scenario.
- For each kept finding, the builder writes the failing test it names (`/tdd`), then the fix. Charge it to the builder with `perf.py rework` (worker-routing).
- The attack fixes and the same round's merge-reviewer fixes land as one commit. Never show the merge-reviewer the attack findings: it must not have seen the work.

## Why it stays

Owner, 2026-11-17: "we'll keep the attackers." In a 10-pull-request trial, 72% to 100% of each reviewer's findings were real.

## Test

Run `bash skills/attack-round/test-attack-round.sh` from the checkout. It uses a fake codex binary to check the read-only sandbox, failed and hung pings, time limits and cancellation, failed reviews, output reuse, base refs with a slash, and rejection of uncommitted changes.

## Revert

Everything this added, and how to undo each part (about two minutes):

1. Delete the skill and its link:
   ```bash
   rm -rf ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
   ```
2. Remove the install line and attack-round references listed by `git grep -n -i 'attack.round' -- README.md skills/worker-routing`.
3. Tell Claude "attackers off" so it updates the `claude-workers-only` memory.
