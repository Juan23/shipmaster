---
name: worker-routing
description: "Use before dispatching any worker (Agent tool or shell: builds, fixes, check runs, reviewers, merges, audits) and after one finishes: pick its tier from the performance log, then record the outcome. Also for questions about tier/model statistics."
---

Every worker dispatch is a **routing** decision backed by the performance log, and every finished worker adds one **row** to it. Route to the cheapest tier the evidence doesn't rule out.

Tool: `python3 ~/.claude/skills/worker-routing/perf.py` — `route` before a dispatch, `add` after it, `rework` when its output later needs another build or test cycle, `attack` after an attack round, `stats` only when the user asks for statistics. The log is shared by every project (`~/.claude/skills/worker-routing/agent-performance-log.jsonl`), append-only, and owned by the tool: one `route` call and one `add` call per worker, one `rework` call per defect found later, one `attack` call per attacker per round, nothing else touches the file.

## Claude builds; Codex and agy review (owner, 2026-12-10)

The Codex (Sol) and agy plans are small. Building uses many tokens (sol-medium averaged 2616k tokens a run; sonnet-high 90k, opus-medium 100k). So:

- Claude builds every worker task. Every dispatch is routed here, on the Claude ladder.
- Codex (Sol) and agy are kept for low-token checks by a different model: both attack every code pull request at the same time, whatever the builder (see the attack-round skill). They also give short second opinions on Claude's plans or diagnoses (Second opinions).
- The `merge-reviewer` stays the final gate (rule 4).
- The log tracks which attacker finds more (Recording, `attack` rows).

## Tiers

Every worker task, whatever its type, routes on the Claude ladder: `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh`. Claude tiers run as Agent-tool subagents.

- `route` steps past a tier the log shows as weak when a later tier is available.
- When every tier on a worker task's ladder has been tried, `route` prints `none`. Tell the owner.
- Reviews keep one rule: `--after` advances to the next tier and stops at `opus-xhigh`. PR reviews use the merge-reviewer agent, not a tier (rule 4).
- `route --after` accepts retired tiers and ignores them, so old commands work: `hydrogen-high`, `neon-medium`, `sol-medium`, `sol-high` and the older ones. `opus-low` counts as `sonnet-high`. Old rows stay in `stats`.

## Second opinions

For a short check of a Claude plan or diagnosis by another model. Run `python3 ~/.claude/skills/worker-routing/usage.py` first: ask Sol on `ok` or `small` (a second opinion is a small task), agy unless `skip`. Run from the repo checkout. Codex has a read-only sandbox; agy has none, so its prompt carries the no-write lines:

```bash
codex exec -m gpt-6.2-sol -c model_reasoning_effort=medium --sandbox read-only --skip-git-repo-check --ephemeral -o <answer file> "<question>" < /dev/null
agy -p "<question, then the lines of ~/.claude/skills/attack-round/prompts/agy.md>" --model gemini-4-hydrogen-high --mode accept-edits --print-timeout 0 --output-format text < /dev/null > <answer file>
```

## Dispatch

1. Classify the task's **type** (`audit`, `merge`, `cleanup`, `coding`, `bug-diagnosis`, `harness-build`, `device-run`, `harness-fix`, `review`) and score **complexity** 1.0–5.0, one decimal place (1 = mechanical, 3 = one ticket, 5 = multi-platform harness with unknown root cause). Hold both for the row. `audit` finds facts (research, read-only checks); `design` compares ways to build something and reports options with trade-offs, such as a gremlins design scout. Hosted-harness work splits three ways: `harness-build` writes or changes runner, fixture, or checkpoint code; `device-run` executes a packaged iOS/Android run and reports; `harness-fix` diagnoses a failed run, patches, and reruns. Set `--platform ios|android|both` on any task that touches a device (default `none`); it is recorded for stats and does not change routing. Old rows keep the retired type `hosted-harness`; it shows in stats but `route` and `add` reject it.
2. `perf.py route --type <type> --complexity <#.#>`. For worker tasks, `--after` skips any named tier. For reviews, `--after` advances to the next tier and stops at `opus-xhigh`. The router also steps past **weak** tiers when a later tier is available.
3. Run the worker with the Agent tool at the routed tier. Override the routed tier only for a reason the log can't see. Record that reason in the row's note. Give the worker an attempt cap for device runs.
4. **Owner default for every PR review**: spawn `merge-reviewer` on the open PR, whatever `route` returns, even at c5. It runs the current Opus model at high effort; record the row with `--model opus --effort high`, type `review`, and start its note with `owner-default review:`. The review gate accepts only this agent, and one fixed reviewer makes the review rows a measure of that reviewer.

### On the m1air, when the owner asks (owner, 2026-12-07)

When the owner asks to use the m1 or m1air, run Claude workers there as Herdr sessions in place of Agent-tool subagents (tested 2026-12-07). Before each dispatch, `hc server status` must exit 0.

- Check: `hc exec --on m1air 'command -v claude node'` prints both paths. If one is missing, the m1air Herdr server lost its login PATH: when `hc exec --on m1air 'hc server status'` shows `"live":0`, restart it with `ssh m1air 'zsh -lc "hc server stop; hc server start"'`. With live terminals there, a restart would end them: tell the owner.
- Paths there start with `/Users/Juan`; the SKC clone is `/Users/Juan/Projects/source`. Make the worktree there with `hc exec --on m1air '<git command>'`.
- Start: `hc run --bg --no-notify --no-parent --on m1air --name <worker> --cwd <worktree> claude --model <sonnet|opus> --effort <effort>`. Address the worker as `m1air/<worker>`. A terminal here cannot parent an m1air worker, and `hc wait --children` does not reach the m1air.
- `hc wait m1air/<worker> --timeout 60` until it is `idle`. Close a start dialog with `hc keys m1air/<worker> esc`. Before each later `hc send`, `hc read m1air/<worker>`: a menu can stay open after a turn while it reports `done`.
- `hc send m1air/<worker> "<task>"`, the brief ending with "Write your final report to /Users/Juan/Projects/worker-replies/<worker>.md." Make the folder with `hc exec --on m1air 'mkdir -p /Users/Juan/Projects/worker-replies'`.
- Wait with `hc wait m1air/<worker> --timeout 540` in a foreground Bash call with the Bash `timeout` set to 600000, repeated while it is `working`. `blocked`: `hc read m1air/<worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree.
- Read the reply with `hc file read --on m1air <path>`. At the end, `hc kill m1air/<worker>` and `hc rm m1air/<worker>`.
- PR reviews stay here as `merge-reviewer` (rule 4).
- Bring the code back: push the worker's branch from the m1air with `hc exec --on m1air 'git -C <worktree> push -u origin <branch>'`, then fetch it here and check it as usual.
- Ktok on the m1air is unknown: say so in the note.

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

- Name every stalled tier each time. For example, after `sonnet-high` and `opus-medium` stall, pass both to `--after` to reach `opus-high`.

## Recording

After **each** worker finishes, append its row before acting on the result:

```bash
python3 ~/.claude/skills/worker-routing/perf.py add --model sonnet --effort high --type coding --platform none --task "#88 capacity copy fix" --complexity 3 --outcome pass --blocker none --attempts 0 --interventions 0 --ktok 90 --note "one line: what happened and why"
```

- `ktok` is the worker's tokens in thousands. For a Claude subagent, use `subagent_tokens` from the task-notification `<usage>`.
- `blocker`: `model` when the worker's reasoning or harness code failed it; `env` when the device, host, network, or staging state did; `none` otherwise.
- `attempts`: device runs or retries used. `interventions`: orchestrator messages that redirected or unblocked it.
- `--escalated-from`/`--escalated-to`: tier names, set on both rows of a hand-off. `--wall-min` when known.

Done when `add` reports the appended row.

After each attack round's triage, add one row per attacker that ran:

```bash
python3 ~/.claude/skills/worker-routing/perf.py attack --attacker sol-medium --task "<exact task of the PR round>" --found 3 --real 2 --unique 1 --ktok 120 --note "one line"
```

- `--attacker`: `sol-medium`, `hydrogen-high`, or a Claude tier when a Claude agent attacked in its place.
- `--found`: findings the attacker reported. `--real`: findings that survived triage. `--unique`: real findings that neither the other attacker nor the merge-reviewer reported in that round. The tool rejects counts unless `0 <= unique <= real <= found`.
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
