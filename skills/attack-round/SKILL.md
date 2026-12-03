---
name: attack-round
description: Run a cheap read-only agy reviewer on the committed branch alongside each merge-reviewer round for a code change. Triage the findings and fix the real ones.
---

# Attack round

Owner's choice, 2026-11-19: cheap reviewers run **at the same time as** the merge-reviewer round, so the wait is the slower of the two, not their sum. Attackers never build, never run apps or emulators, and never replace a Claude review.

## When

- First change on a pull request: after the builder's own checks pass and the work is committed, pushed and its pull request opened, start it in the background and spawn merge-reviewer round 1 at once.
- Later changes on the same pull request, once pushed: run it again alongside that round's merge-reviewer.
- Skip it for wording, layout or colour changes, and for docs-only changes.

## Run

Run this in the background from the branch's checkout. Allow up to four minutes for pings and 20 minutes for the review.

```bash
~/.claude/skills/attack-round/attack-round.sh --base origin/main --builder <tier> --out "$SCRATCH/attack-round"
```

- `--builder` is the worker-routing tier that wrote the code. Hydrogen builds get `gemini-4-neon-medium` first, with `gemini-4-hydrogen-high` as backup. Neon, Sol, and unspecified builds get Hydrogen first, with Neon as backup. When the builder's model produces the review, the status line ends `- same model as the builder`.
- agy starts on the first model that answers its ping. If both pings fail, the round reports `skipped`.
- The review gets 20 minutes by default (`ATTACK_LIMIT` in seconds). At the limit, the reviewer and its child processes are stopped.
- If the primary review fails quickly, agy retries once on the backup. If headless agy refuses a command (it runs only authorized commands, and a refusal ends that run with no output), it retries once on the same model and names the refused command in the retry prompt. Each retry uses the time left. A timeout ends the round.
- agy runs in `--mode plan` under its command allow list, in a throwaway worktree that is deleted at the end.
- The `--out` folder contains `findings.md` with the agy status (`done`, `timeout`, `failed` or `skipped`) and any findings.
- Fail fast, never stop: a reviewer that is `skipped`, `failed` or `timeout` does not hold up the work. Tell the owner one line per such reviewer in the report (the status line and its `*.err` file in the `--out` folder), so they can fix the tool, and carry on with what arrived.
- Tell the owner about `same model as the builder` only when no reviewer of another model answered.

## Triage

One worker (type `audit`, tier from `worker-routing`) checks each finding against the code. It is not the builder's tool: route `--after` the builder's tool's tiers, so an agy build is triaged by Sol and a Sol build by Hydrogen or Neon.
- Keep it only if its scenario holds. Drop findings without a scenario.
- For each kept finding, the builder writes the failing test it names (`/tdd`), then the fix. Charge it to the builder with `perf.py rework` (worker-routing).
- The attack fixes and the same round's merge-reviewer fixes land as one commit. Never show the merge-reviewer the attack findings: it must not have seen the work.

## Why it stays

Owner, 2026-11-17: "we'll keep the attackers." In a 10-pull-request trial, 72% to 100% of each reviewer's findings were real.

## Test

Run `bash skills/attack-round/test-attack-round.sh` from the checkout. It uses a fake agy binary to check model choice and fallback, the same-model note, time limits and cancellation, failed pings and refused-command retries. It also checks plan mode, the diff and commit list, output reuse, base refs with a slash, and rejection of uncommitted changes.

## Revert

Everything this added, and how to undo each part (about two minutes):

1. Delete the skill and its link:
   ```bash
   rm -rf ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
   ```
2. Remove the install line and attack-round references listed by `git grep -n -i 'attack.round' -- README.md skills/worker-routing`.
3. Tell Claude "attackers off" so it updates the `claude-workers-only` memory.
