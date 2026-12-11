---
name: worker-routing
description: "Use before dispatching any worker (Agent tool or shell: builds, fixes, check runs, reviewers, merges, audits) and after one finishes: pick its tier from the performance log, then record the outcome. Also for questions about tier/model statistics."
---

Every worker dispatch is a **routing** decision backed by the performance log, and every finished worker adds one **row** to it. Route to the cheapest tier the evidence doesn't rule out.

Tool: `python3 ~/.claude/skills/worker-routing/perf.py` — `route` before a dispatch, `add` after it, `rework` when its output later needs another build or test cycle, `attack` after an attack round, `stats` only when the user asks for statistics. The log is shared by every project (`~/.claude/skills/worker-routing/agent-performance-log.jsonl`), append-only, and owned by the tool: one `route` call and one `add` call per worker, one `rework` call per defect found later, one `attack` call per attacker per round, nothing else touches the file.

## Sol builds; Claude designs and reviews (owner, 2026-12-11)

- Sol is the main worker.
- Claude orchestrates, reviews, and builds front-end designs (`--type frontend`).
- Claude handles merges, device runs, and harness fixes. Tests on 2026-12-03 showed that Sol's workspace-write sandbox blocks writes to `.git`, `~/.gradle`, and `~/.maestro`.
- Neon attacks code PR rounds. When Neon cannot run, a fresh Sol attacks, and Claude only when Sol cannot. See the [attack-round skill](../attack-round/SKILL.md).

## Tiers

| Work | Ladder | Rule |
|---|---|---|
| `review` | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` | Advance after the highest tier named in `--after`. Stop at `opus-xhigh`. |
| `frontend` | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` | Skip the tiers named in `--after`. |
| `merge`, `device-run`, `harness-fix` | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` | Skip the tiers named in `--after`. |
| All other types | `sol-medium` → `sol-high` → `sol-xhigh` → `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` | Skip the tiers named in `--after`. |

- Run Sol tiers from the shell. Run Claude tiers as Agent tool subagents.
- `route` skips weak tiers when a later tier is available.
- Tell the owner if `route` prints `none` because all worker tiers were tried.
- `route --after` accepts every live tier. It also accepts and ignores `hydrogen-high`, `neon-medium`, `haiku-high`, `haiku-medium`, `haiku-xhigh`, `sonnet-medium`, `deepseek-high`, and `hydrogen-medium`. It treats the retired `opus-low` as `sonnet-high`. Old rows stay in `stats`.

## Sol quota

Run `python3 ~/.claude/skills/worker-routing/usage.py` before each Sol dispatch.

- `ok` (14% or more). Route as usual.
- `small` (7% to below 14%). Use Sol only for tasks below complexity 2.5. For other tasks, route with `--after sol-medium sol-high sol-xhigh`.
- `skip` (under 7% or unreadable). Route with `--after sol-medium sol-high sol-xhigh`.

## Sol tiers

Run the worker in its own worktree in the background.

```bash
~/.claude/skills/worker-routing/run-external.sh <log> 30 codex exec -m gpt-6.2-sol -c model_reasoning_effort=<medium|high|xhigh> --sandbox workspace-write -c sandbox_workspace_write.network_access=true -C <worktree> --json -- "<task>"
```

- Pass the full model name and the effort for the routed tier.
- Keep `--` before the brief: `codex exec` reads a brief that starts with `-` as an option.
- Put "Do not commit." in every brief. Sol's sandbox blocks writes to `.git`. The orchestrator commits.
- Use `--sandbox read-only` for an `audit` task.
- Check the diff yourself. Run the checks yourself to verify the worker's report.
- Record no row for exit 143 if the last log line is `run-external: stopped by signal`. This means someone stopped the worker.
- Exit 124 means no output for the stall time. Record `blocker: env` for a hung device or network, or `blocker: model` for a loop.
- For Sol `ktok`, sum `input_tokens` and `output_tokens` over the log's `turn.completed` events. Divide by 1,000.
- Record a sandbox refusal as `blocker: env`. Rerun once with the refused command banned in the brief.

## Second opinions

Ask a model other than the builder to check a plan or diagnosis. Run `python3 ~/.claude/skills/worker-routing/usage.py` first. Ask Sol on `ok` or `small` for this short task. Use the verdict thresholds in `usage.py`. Ask agy on `ok`. Run from the repo checkout. Include the no-write lines in agy's prompt.

```bash
codex exec -m gpt-6.2-sol -c model_reasoning_effort=medium --sandbox read-only --skip-git-repo-check --ephemeral -o <answer file> -- "<question>" < /dev/null
agy -p "<question, then the lines of ~/.claude/skills/attack-round/prompts/agy.md>" --model gemini-4-neon-high --mode accept-edits --print-timeout 0 --output-format text < /dev/null > <answer file>
```

## Dispatch

1. Classify the task as `audit`, `design`, `frontend`, `merge`, `cleanup`, `coding`, `bug-diagnosis`, `harness-build`, `device-run`, `harness-fix`, or `review`. Score its complexity from 1.0 to 5.0 with one decimal place. Use 1 for mechanical work, 3 for one ticket, and 5 for a multi-platform harness with an unknown root cause. Keep the type and complexity for the row.
   - Use `audit` to find facts with research or read-only checks.
   - Use `design` to compare ways to build something and report the trade-offs.
   - Use `frontend` for front-end design, layout, and visual UI work.
   - Use `harness-build` to change runner, fixture, or checkpoint code.
   - Use `device-run` to execute a packaged iOS or Android run and report the results.
   - Use `harness-fix` to diagnose a failed run, fix it, and rerun it.
   - Set `--platform ios|android|both` for device work. This field affects stats only. Old `hosted-harness` rows still appear in stats.
2. Run `perf.py route --type <type> --complexity <#.#>`. Apply the Sol quota rule before dispatching a Sol tier.
3. Use the shell command under [Sol tiers](#sol-tiers) for Sol. Use the Agent tool for Claude. Override the routed tier only for a reason the log cannot see. Record that reason in the row's note. Set an attempt limit for device runs.
4. **Owner default for every PR review**: spawn `merge-reviewer` on the open PR, whatever `route` returns. The review gate accepts only this agent. Score the PR's complexity at its first round and keep that score for every round. Pick the model by that score (owner, 2026-12-11):
   - Below 3.0: pass `model: "sonnet"` and `effort: "high"` to the Agent tool. Record the row with `--model sonnet --effort high`.
   - 3.0 and above: use the agent's own model, Opus at high effort. Record the row with `--model opus --effort high`.
   - Record type `review`, and start the note with `owner-default review:`.

### On the m1air, when the owner asks

When the owner asks to use the m1 or m1air, follow [m1air.md](m1air.md).

## Escalation

When a worker returns `partial`/`fail` with `blocker: model`, self-declines on size, retries blindly, stalls (no progress, or it hits its time limit), or needs a second correction from you: record its row, then `route ... --after <every tier that stalled on this task>` for the next one. An `env` blocker (device, host, network, staging drift) keeps the same tier: fix the environment and redispatch.

- Name every stalled tier each time. If `sol-medium` and `sol-high` stall, use `--after sol-medium sol-high` to reach `sol-xhigh`.

## Recording

After **each** worker finishes, append its row before acting on the result:

```bash
python3 ~/.claude/skills/worker-routing/perf.py add --model sol --effort medium --type coding --platform none --task "#88 capacity copy fix" --complexity 3 --outcome pass --blocker none --attempts 0 --interventions 0 --ktok 90 --note "one line: what happened and why"
```

- `ktok` is the worker's tokens in thousands. For Sol, calculate it as specified under [Sol tiers](#sol-tiers). The example assumes a total of 90,000 input and output tokens. For a Claude subagent, use `subagent_tokens` from the task-notification `<usage>`.
- `blocker`: `model` when the worker's reasoning or harness code failed it; `env` when the device, host, network, or staging state did; `none` otherwise.
- `attempts`: device runs or retries used. `interventions`: orchestrator messages that redirected or unblocked it.
- `--escalated-from`/`--escalated-to`: tier names, set on both rows of a hand-off. `--wall-min` when known.

Done when `add` reports the appended row.

After each attack round's triage, add one row per attacker that ran:

```bash
python3 ~/.claude/skills/worker-routing/perf.py attack --attacker neon-high --task "<exact task of the PR round>" --found 3 --real 2 --unique 1 --ktok 120 --note "one line"
```

- For `--attacker`, use `neon-high`, `sol-medium`, or a Claude tier.
- Count reported findings in `--found`. Count those that pass triage in `--real`. Count real findings in `--unique` if they appear only in this attacker's report for the round. Check the merge-reviewer's report too. The counts must meet `0 <= unique <= real <= found`.
- `--task`: the exact task of the PR round, such as `PR #59 round 2`. `--ktok` when known.
- Attack rows are not worker rows: `route`, the tier tables and `rework` never read them. `stats` prints them in an Attackers table (rounds, found, real, real%, unique, real per round).

## Rework

**Rework** is a defect in a worker's accepted output, found later (review, screenshot check, device run), that forces another build or test cycle — a slight visual inconsistency counts. The owner's scarce resource is wall-clock time, and rework spends it, so `route` scores a reworked row 0.5 lower: a reworked pass ranks like a partial. A fix that needs no rebuild or retest (copy, comment) is not rework.

Every real finding from the attack round or a merge-reviewer that needs a code fix is rework: this is how the log judges each builder tier, so a weak default worker drops out of `route` by itself. When you find rework, charge it to the worker whose row produced it, before dispatching the fix:

```bash
python3 ~/.claude/skills/worker-routing/perf.py rework --task "#88 capacity copy fix" --cycles 1 --wall-min 25 --note "one line: the defect and how it surfaced"
```

- `--task`: the exact `--task` of that worker's row; it charges the latest row with that task.
- `--cycles`: extra build/test cycles the defect caused. `--wall-min`: wall-clock minutes they cost, when known.

The fix itself is a new worker with its own `route` and `add`.
