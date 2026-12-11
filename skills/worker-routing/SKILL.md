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
4. **Owner default for every PR review**: spawn `merge-reviewer` on the open PR, whatever `route` returns, even at c5. It runs the current Opus model at high effort; record the row with `--model opus --effort high`, type `review`, and start its note with `owner-default review:`. The review gate accepts only this agent, and one fixed reviewer makes the review rows a measure of that reviewer.

### On the m1air, when the owner asks (owner, 2026-12-07)

When the owner asks to use the m1 or m1air, run Claude workers there as Herdr sessions in place of Agent-tool subagents (tested 2026-12-07). Before each dispatch, `hc server status` must exit 0.

- Check that `hc exec --on m1air 'command -v claude node'` prints both paths. If one is missing, check `hc exec --on m1air 'hc server status'`. If it shows `"live":0`, restart Herdr with `ssh m1air 'zsh -lc "hc server stop; hc server start"'` to restore its login PATH. If there are live terminals, tell the owner. A restart ends those sessions.
- For Sol, `ssh m1air 'zsh -lc "command -v codex"'` must print a path. The Sol command uses this shell.
- Paths there start with `/Users/Juan`; the SKC clone is `/Users/Juan/Projects/source`. Make the worktree there with `hc exec --on m1air '<git command>'`.
- Start: `hc run --bg --no-notify --no-parent --on m1air --name <worker> --cwd <worktree> claude --model <sonnet|opus> --effort <effort>`. Address the worker as `m1air/<worker>`. A terminal here cannot parent an m1air worker, and `hc wait --children` does not reach the m1air.
- `hc wait m1air/<worker> --timeout 60` until it is `idle`. Close a start dialog with `hc keys m1air/<worker> esc`. Before each later `hc send`, `hc read m1air/<worker>`: a menu can stay open after a turn while it reports `done`.
- `hc send m1air/<worker> "<task>"`, the brief ending with "Write your final report to /Users/Juan/Projects/worker-replies/<worker>.md." Make the folder with `hc exec --on m1air 'mkdir -p /Users/Juan/Projects/worker-replies'`.
- Wait with `hc wait m1air/<worker> --timeout 540` in a foreground Bash call with the Bash `timeout` set to 600000, repeated while it is `working`. `blocked`: `hc read m1air/<worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree.
- Read the reply with `hc file read --on m1air <path>`. At the end, `hc kill m1air/<worker>` and `hc rm m1air/<worker>`.
- For Sol, follow these steps.
  1. Write the brief to a file here. Copy it to the m1air with `scp <brief file> m1air:/Volumes/ExternalSSD/claude-work/<worker>-brief.md`.
  2. Start this Bash call here in the background. With `-tt`, stopping the call here also stops the run on the m1air.

     ```bash
     ssh -tt m1air "zsh -lc 'test -s /Volumes/ExternalSSD/claude-work/<worker>-brief.md && cd <worktree> && ~/.claude/skills/worker-routing/run-external.sh /Volumes/ExternalSSD/claude-work/<worker>.log 30 codex exec -m gpt-6.2-sol -c model_reasoning_effort=<effort> --sandbox workspace-write -c sandbox_workspace_write.network_access=true -C <worktree> --json -- \"\$(cat /Volumes/ExternalSSD/claude-work/<worker>-brief.md)\"'"
     ```

  3. When the call ends, read the last `agent_message` with `ssh m1air 'tail -5 /Volumes/ExternalSSD/claude-work/<worker>.log'`. Use this log and the [Sol tiers](#sol-tiers) rule to get Sol ktok.
- PR reviews stay here as `merge-reviewer` (rule 4).
- Bring the code back: push the worker's branch from the m1air with `hc exec --on m1air 'git -C <worktree> push -u origin <branch>'`, then fetch it here and check it as usual.
- For Claude workers on the m1air, say in the note that ktok is unknown. Get Sol ktok from its log.

## Shadow runs (owner, 2026-12-05)

Every routed worker task gets three shadows: the same brief, run at the same time, so the log learns where each is strong. All three run through OpenCode Go (tested 2026-12-05):

| Shadow | `-m` | `--model` in the row |
|---|---|---|
| DeepSeek V4.1 Flash | `opencode-go/deepseek-v4.1-flash#high` | `deepseek` |
| Kimi K3.1 Pro | `opencode-go/kimi-k3.1-pro#high` | `kimi` |
| GLM 5.4 | `opencode-go/glm-5.4#high` | `glm` |

- Skip the shadows for merges, device runs and harness fixes (they write to shared `.git`, devices or caches) and for PR reviews (the review gate reads only `merge-reviewer`).
- Ping each first: `opencode run -m '<-m>' --format json "Run the shell command echo pong and reply with just its output" < /dev/null` must end with a text part `pong`. A failed ping or a rate-limit error skips that shadow; record nothing.
- Start each with the routed worker, in its own worktree, in the background, from inside that worktree (`opencode run` has no folder flag): `cd <worktree> && run-external.sh <log> 0 opencode run -m '<-m>' --format json "<task>"`. Use the routed worker's brief word for word, with "Do not commit."
- Time cap: 1.2 × the routed worker's wall-clock time, all counted from the shared start. When the routed worker ends, stop each shadow still running at that mark (kill its `run-external.sh`) and record it `fail` with a note that it hit the cap.
- Never wait for a shadow before you act on the routed worker's result, except to judge them side by side within the cap.
- Judge all with the same checks (the tests, the diff, the review). Keep the routed worker's result. Take a shadow's only when it passes the same checks and is clearly better; then its rework charges to its own row.
- Record each shadow's row as in Recording, after the routed worker's row: `--model <from the table> --effort high`, the same `--type`, `--complexity` and `--task` with ` [shadow <its model>]` added, such as ` [shadow glm]`, `--ktok` the sum of every `step_finish` event's `tokens` (input, output and reasoning) in thousands, `--wall-min` its own time, and a note that starts `shadow vs <routed tier>: <better|equal|worse>,` then one line on what it did well or badly. `route` never picks a shadow model, so these rows do not move routing.
- Read where each stands with `perf.py stats --type <type>` and the `shadow vs` notes. Bring the owner a plan once a shadow model has 10 rows of one type.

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
