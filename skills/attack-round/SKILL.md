---
name: attack-round
description: Run agy (Neon) when available to attack every code pull request round alongside merge-reviewer. Triage the findings, fix the real ones, and record who found them.
---

# Attack round

Start the attacker and merge-reviewer at the same time. Limit the attack to read-only review. Keep the merge-reviewer as the final gate.

## When

- For the first change, wait for the builder's checks to pass and for the PR to open. Start the attack in the background alongside merge-reviewer round 1.
- For later changes, start the attack after the push. Run it alongside that round's merge-reviewer.
- Skip it for wording, layout or colour changes, and for docs-only changes.

## Who attacks (owner, 2026-12-11)

Neon (agy, `gemini-4-neon-high`) attacks every code PR round when available. Before the round, run `python3 ~/.claude/skills/worker-routing/usage.py`. agy has no quota floor. Its verdict is `ok` until the window is empty, and `skip` if the quota is empty or unreadable.

1. If agy is `ok`, run the script with its default. It pings agy and reviews with agy alone if the ping passes.
2. If agy is `skip` or the script reports agy as `skipped`, `failed` or `timeout`, use a fallback.
   - Use a new `--out` folder for each fallback, such as `"$SCRATCH/attack-round-fallback"`. This keeps the first attacker's `*.err` file.
   - If Sol is `ok`, run with `--only codex`. A fresh Sol attacks, whoever built the change.
   - If Sol is `small` and the change is below complexity 2.5, run with `--only codex`.
   - Otherwise, use a fresh Claude agent. See [Run: Claude](#run-claude).
3. If the Codex fallback is `skipped`, `failed` or `timeout`, use a fresh Claude agent.

When agy is `skipped`, `failed` or `timeout`, also tell the owner its status line and the path to its `*.err` file. Neon must be fixed so it can attack again. Only the owner adds a command to agy's `permissions.allow` list.

## Run: agy or Codex

Run this in the background from the branch's checkout. Allow up to two minutes for the ping and 20 minutes for the review.

```bash
~/.claude/skills/attack-round/attack-round.sh --base origin/main --out "$SCRATCH/attack-round"
```

- Use `--only codex` for Sol alone. Use `--only agy` to select Neon explicitly.
- Use one round at a time per `--out` folder. The script holds `<out>/.lock` during the round. A second run exits 2. Delete the lock only if no round is running. If a stopped round leaves a worktree, use the `git worktree remove -f -f` command from the error.
- Stop a background round with TERM (`kill <pid>`). The script stops the attacker and removes its worktree.
- Each attacker runs in its own throwaway worktree at the branch's commit, deleted at the end, also when the round is stopped.
- Codex runs `gpt-6.2-sol` at medium effort in its read-only sandbox.
- agy runs `gemini-4-neon-high` with `--mode accept-edits`. Use its no-write prompt in the throwaway worktree. A write attempt ends the run with no output. Plan mode tries to write `implementation_plan.md` into agy's brain folder. Headless mode denies that write and the run ends with no output.
- The script pings the selected attacker first. The last line of `codex exec ... "Reply with just: pong"` or `agy -p "Reply with just: pong" --model gemini-4-neon-high --mode accept-edits --print-timeout 60s` must be `pong`. A failed ping skips the attacker.
- The default limit is 20 minutes for the review (`ATTACK_LIMIT` in seconds) and two minutes for the ping (`PING_LIMIT`). At the limit, the script stops the attacker and its child processes.
- The `--out` folder holds `findings.md` with one status line (`done`, `timeout`, `failed` or `skipped`) and a section for the answer if present.
- An answer that ends with `ATTACK DONE` is `done`. If that line is missing, the script reports `failed` and keeps the answer in `<attacker>.md`.
- For `skipped`, `failed` or `timeout`, use the fallback under Who attacks and tell the owner, as that section says. Continue the merge-reviewer round.
- agy runs only commands on `permissions.allow` in `~/.gemini/antigravity-cli/settings.json`, and one refusal ends its run with no output. Its prompt (`prompts/agy.md`) bans the command shapes its safety check refuses: `find -exec`, the words pkill, killall and kill, commands in parentheses, inline scripts. Its allow-list line (git, rg, grep, sed, cat, head, tail, ls, wc by name; no bash, sh or the code under review) is one of them. Keep all those lines when you change the prompt.

## Run: Claude

Spawn a new background subagent at the tier `perf.py route --type review --complexity <the change's #.#>` gives. It is not merge-reviewer and has not seen the work. Its brief is `prompts/common.md` with `{{BASE}}` replaced by the base ref, plus the branch's checkout path. Save its answer as `findings.md` in the `--out` folder.

## Triage

Use a fresh Claude agent to check each finding against the code. Pick its tier with `perf.py route --type review --complexity <#.#>`.

- Keep it only if its scenario holds. Drop findings without a scenario.
- For each kept finding, the builder writes the failing test it names (`/tdd`), then the fix. Charge it to the builder with `perf.py rework` (worker-routing).
- The attack fixes and the same round's merge-reviewer fixes land as one commit. Never show the merge-reviewer the attack findings: it must not have seen the work.

## Recording

After triage, add one `perf.py attack` row per attacker that ran (worker-routing, Recording):

- Use `neon-high`, `sol-medium`, or the Claude tier for `--attacker`.
- Count all reported findings in `found`. Count those that pass triage in `real`. Count real findings in `unique` if they appear only in this attacker's report for the round. Check the merge-reviewer's report too.
- Use the exact task of the PR round for `--task`. Omit the row for an attacker with status `skipped`, `failed` or `timeout`.

## Why it stays

Owner, 2026-11-17: "we'll keep the attackers." In a 10-pull-request trial, 72% to 100% of each reviewer's findings were real. Owner, 2026-12-10: the attack rows show which attacker finds more.

## Test

Run `bash skills/attack-round/test-attack-round.sh` from the checkout. Fake codex and agy binaries check the Neon default, both `--only` choices, agy's model and mode, and Sol's read-only sandbox. The tests also cover output folder locks, failed and hung pings, time limits, cancellation, failed reviews, output reuse, base refs with a slash, and rejection of uncommitted changes.

## Revert

Everything this added, and how to undo each part (about two minutes):

1. Delete the skill and its link:
   ```bash
   rm -rf ~/Projects/shipmaster/skills/attack-round ~/.claude/skills/attack-round
   ```
2. Remove the install line and attack-round references listed by `git grep -n -i 'attack.round' -- README.md skills/worker-routing`.
3. Tell Claude "attackers off" so it updates the `sol-builds-neon-attacks` memory.
