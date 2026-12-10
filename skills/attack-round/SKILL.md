---
name: attack-round
description: Run Codex (Sol) and agy (Hydrogen) as read-only attackers on the committed branch of every code pull request, alongside each merge-reviewer round. Triage the findings, fix the real ones, and record which attacker found what.
---

# Attack round

Owner's choice, 2026-11-19: attack reviewers run **at the same time as** the merge-reviewer round, so the wait is the slower of the two, not their sum. Attackers never build, never run apps or emulators, and never replace a Claude review.

## When

- First change on a pull request: after the builder's own checks pass and the work is committed, pushed and its pull request opened, start it in the background and spawn merge-reviewer round 1 at once.
- Later changes on the same pull request, once pushed: run it again alongside that round's merge-reviewer.
- Skip it for wording, layout or colour changes, and for docs-only changes.

## Who attacks (owner, 2026-12-10)

Claude builds every task. On every code PR round, Codex (Sol, medium) and agy (Hydrogen, high) attack at once, whatever the builder. The script runs both.

Before the round, run `python3 ~/.claude/skills/worker-routing/usage.py`. It reads each tool's live quota and prints a verdict. Each tool is judged on the window (5-hour or weekly) with less left.

- Sol: `ok` is 25% or more left. `small` is 20–24%: an attack round is not a small task, so treat it as `skip`. `skip` is under 20%, or unreadable. The 20% floor is soft: a round that ends at 15% is fine.
- agy has no floor: it says `ok` until its window is empty. `skip` means empty or unreadable.

Then, in this order:

1. Sol `ok` and agy `ok`: run both.
2. Sol `skip` or `small`, agy `ok`: run with `--only agy`.
3. Sol `ok`, agy `skip`: run with `--only codex`.
4. Both out: do not run the script. A fresh Claude agent attacks (see Run: Claude). It is not the merge-reviewer.
5. After the run, if no attacker that ran ended `done` (this includes a single `--only` run), a fresh Claude agent attacks too.

## Run: Codex and agy

Run this in the background from the branch's checkout. Allow up to two minutes for the pings and 20 minutes for the reviews.

```bash
~/.claude/skills/attack-round/attack-round.sh --base origin/main --out "$SCRATCH/attack-round"
```

- Add `--only codex` or `--only agy` to run one attacker.
- One round at a time per `--out` folder: it holds `<out>/.lock` while it runs, and a second run exits 2. Delete the lock only if no round is running. A killed round can leave a worktree: the error names the `git worktree remove -f -f` command.
- Stop a background round with TERM (`kill <pid>`): a background job ignores Ctrl+C. The script then stops every attacker it started and removes its worktrees.
- Each attacker runs in its own throwaway worktree at the branch's commit, deleted at the end, also when the round is stopped.
- Codex runs `gpt-6.2-sol` at medium effort in its read-only sandbox.
- agy runs `gemini-4-hydrogen-high` with `--mode accept-edits`. It has no hard read-only sandbox: it runs in its own throwaway worktree, and its prompt tells it to write nothing (a write attempt ends its run with no output). Plan mode does not work headless: agy writes `implementation_plan.md` into its own brain folder, headless mode denies that write, and the run ends with no output (5 of 5 plan-mode pings failed on 2026-12-10; accept-edits pings returned pong). Codex keeps its real read-only sandbox.
- Each attacker is pinged first: `codex exec ... "Reply with just: pong"` or `agy -p "Reply with just: pong" --model gemini-4-hydrogen-high --mode accept-edits --print-timeout 60s` must print `pong` as its last line. A failed ping skips that attacker.
- Each review gets 20 minutes by default (`ATTACK_LIMIT` in seconds), each ping two (`PING_LIMIT`). At the limit, the attacker and its child processes are stopped. The wall time is the slower attacker, not the sum.
- The `--out` folder contains `findings.md`: one status line per attacker that ran (`done`, `timeout`, `failed` or `skipped`), then a `## codex` and a `## agy` section with the answers.
- `done` needs the answer's final `ATTACK DONE` line; an answer without it is `failed`, and its text stays in `<attacker>.md`. `skipped` or `failed`: see the quota rules above. `timeout`: tell the owner one line (the status line and its `*.err` file in the `--out` folder) and carry on with the merge-reviewer round.
- agy runs only commands on `permissions.allow` in `~/.gemini/antigravity-cli/settings.json`, and one refusal ends its run with no output. Its prompt (`prompts/agy.md`) bans the command shapes its safety check refuses: `find -exec`, the words pkill, killall and kill, commands in parentheses, inline scripts. Its allow-list line (git, rg, grep, sed, cat, head, tail, ls, wc by name; no bash, sh or the code under review) is one of them. Keep all those lines when you change the prompt.

## Run: Claude

Spawn a new background subagent at the tier `perf.py route --type review --complexity <the change's #.#>` gives. It is not merge-reviewer and has not seen the work. Its brief is `prompts/common.md` with `{{BASE}}` replaced by the base ref, plus the branch's checkout path. Save its answer as `findings.md` in the `--out` folder.

## Triage

A fresh Claude agent (`perf.py route --type audit --complexity <#.#>`) that is not the builder checks each finding against the code.
- Keep it only if its scenario holds. Drop findings without a scenario.
- For each kept finding, the builder writes the failing test it names (`/tdd`), then the fix. Charge it to the builder with `perf.py rework` (worker-routing).
- The attack fixes and the same round's merge-reviewer fixes land as one commit. Never show the merge-reviewer the attack findings: it must not have seen the work.

## Recording

After triage, add one `perf.py attack` row per attacker that ran (worker-routing, Recording):

- `found`: findings that attacker reported. `real`: those that survived triage. `unique`: real findings that neither the other attacker nor the merge-reviewer reported in that round.
- `--task`: the exact task of the PR round. A skipped or failed attacker gets no row.

## Why it stays

Owner, 2026-11-17: "we'll keep the attackers." In a 10-pull-request trial, 72% to 100% of each reviewer's findings were real. Owner, 2026-12-10: the attack rows show which attacker finds more.

## Test

Run `bash skills/attack-round/test-attack-round.sh` from the checkout. It uses fake codex and agy binaries to check that both attackers run at the same time, agy's accept-edits mode, `--only`, the read-only sandbox, failed and hung pings, time limits, cancellation of both, failed reviews, output reuse, base refs with a slash, and rejection of uncommitted changes.

## Revert

Everything this added, and how to undo each part (about two minutes):

1. Delete the skill and its link:
   ```bash
   rm -rf ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
   ```
2. Remove the install line and attack-round references listed by `git grep -n -i 'attack.round' -- README.md skills/worker-routing`.
3. Tell Claude "attackers off" so it updates the `claude-workers-only` memory.
