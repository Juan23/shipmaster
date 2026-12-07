---
name: worker-routing
description: "Use before dispatching any worker (Agent tool or shell: builds, fixes, check runs, reviewers, merges, audits) and after one finishes: pick its tier from the performance log, then record the outcome. Also for questions about tier/model statistics."
---

Every worker dispatch is a **routing** decision backed by the performance log, and every finished worker adds one **row** to it. Route to the cheapest tier the evidence doesn't rule out.

Tool: `python3 ~/.claude/skills/worker-routing/perf.py` — `route` before a dispatch, `add` after it, `rework` when its output later needs another build or test cycle, `stats` only when the user asks for statistics. The log is shared by every project (`~/.claude/skills/worker-routing/agent-performance-log.jsonl`), append-only, and owned by the tool: one `route` call and one `add` call per worker (one `add` for a whole cheap fan-out, which skips `route`), one `rework` call per defect found later, nothing else touches the file.

## Which work comes here (owner, 2026-12-03)

Every dispatch is routed here: builds, fixes and check runs, reviews (rule 4), merges, audits, diagnosis, device runs and design work. The one exception is a slow job on the m1air (below).

- agy goes first (owner, 2026-12-06): Neon (agy, Gemini) is the default worker and Hydrogen (agy, Gemini) takes cheap work. Sol (`gpt-6.2-sol`, Codex CLI) takes over when agy is out of quota or its tiers have stalled. Claude comes last.
- Claude orchestrates, reviews, and takes worker tasks as a fallback.
- Sol and agy tiers run from the shell. Claude tiers run as Agent-tool subagents.

## Tiers

`route` builds the ladder for each task and prints it:

| Work | Routing order |
|---|---|
| Reviews | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` (PR reviews are always `merge-reviewer`, rule 4) |
| Merges, device runs, harness fixes | Below c2.5, `hydrogen-high` → `neon-medium` → Claude fallback. Otherwise, `neon-medium` → `hydrogen-high` → Claude fallback. They write to `.git`, `~/.gradle` or `~/.maestro`, which Sol's sandbox blocks (tested 2026-12-03). |
| Cheap work (audits, plus cleanup and coding below c2.5) | `hydrogen-high` → `neon-medium` → `sol-medium` → `sol-high` → Claude fallback |
| All other work | `neon-medium` → `hydrogen-high` → `sol-medium` → `sol-high` → Claude fallback |
| Claude fallback | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` |

- `neon-medium` and `hydrogen-high` share one agy quota. Sol has its own Codex quota.
- `route` steps past a tier the log shows as weak when a later tier is available.
- Claude comes after the Sol and agy tiers on the task's ladder. Fall back to Claude when those tiers are down, out of quota, weak in the log, or have all stalled on the task.
- When every tier on a worker task's ladder has been tried, including Claude, `route` prints `none`. Tell the owner.
- PR reviews use the merge-reviewer agent, not a tier (rule 4).

`route --after` accepts retired tiers. `opus-low` counts as `sonnet-high`. The other retired tiers are ignored. Old rows stay in `stats`.

## Dispatch

0. If the task fits a cheap fan-out (tries an automatic check can judge, or 10 pieces), do step 1, then run the fan-out in place of steps 2 and 3.
1. Classify the task's **type** (`audit`, `merge`, `cleanup`, `coding`, `bug-diagnosis`, `harness-build`, `device-run`, `harness-fix`, `review`) and score **complexity** 1.0–5.0, one decimal place (1 = mechanical, 3 = one ticket, 5 = multi-platform harness with unknown root cause). Hold both for the row. `audit` finds facts (research, read-only checks); `design` compares ways to build something and reports options with trade-offs, such as a gremlins design scout. Hosted-harness work splits three ways: `harness-build` writes or changes runner, fixture, or checkpoint code; `device-run` executes a packaged iOS/Android run and reports; `harness-fix` diagnoses a failed run, patches, and reruns. Set `--platform ios|android|both` on any task that touches a device (default `none`); it is recorded for stats and does not change routing. Old rows keep the retired type `hosted-harness`; it shows in stats but `route` and `add` reject it.
2. `perf.py route --type <type> --complexity <#.#>`. For worker tasks, `--after` skips any named tier, including Claude tiers. For reviews, `--after` advances to the next Claude tier and stops at `opus-xhigh`. The router also steps past **weak** tiers when a later tier is available.
3. Run the shell command below for Sol or agy. Use the Agent tool for a Claude tier. Override the routed tier only for a reason the log can't see. Record that reason in the row's note. Give the worker an attempt cap for device runs.
4. **Owner default for every PR review**: spawn `merge-reviewer` on the open PR, whatever `route` returns, even at c5. It runs the current Opus model at high effort; record the row with `--model opus --effort high`, type `review`, and start its note with `owner-default review:`. The review gate accepts only this agent, and one fixed reviewer makes the review rows a measure of that reviewer.

## Cheap fan-out (owner, 2026-12-03)

Wherever 10 cheap workers can help, start 10 Hydrogen (`hydrogen-high`) runs at once in place of one routed worker. It fits two shapes of work:

- **Tries**: a fast, automatic check picks the winner (a failing test to make pass, lint or type errors, a score that runs in minutes). Ten tries raise the odds that one passes.
- **Pieces**: the work splits into 10 separate pieces (searches, audits of different files, separate small fixes), one per worker.

It does not fit design work, a check that is slow or done by eye, or a task that needs one insight. Those go to `route`.

1. Ping Hydrogen (Non-Claude tiers). If agy fails its ping or is out of quota, skip the fan-out and route the task as usual. The ladder reaches Claude only after any Sol tiers on it.
2. Start the runs in the background, each from its own worktree with its own log (Non-Claude tiers; their briefs carry agy's command rules there), with a stall limit of 0, so `run-external.sh` never stops a run for silence and only your check in step 4 decides. Tries share one brief; pieces get one piece each. A read-only piece says "change no files" in its brief.
3. Brief each worker to run only a light check (the one target test, lint on its files), never a test suite or a build. You run the heavy checks on the results, a few at a time, as 10 at once can run a laptop out of memory.
4. A silent worker is not a stuck one: a long test or long thinking sends no events. Watch each log's age (a Monitor loop); when one has been quiet for 10 minutes, look at the run's processes and CPU, then let it finish or stop it and route the work; never restart or stop it on a timer.
5. Record one row before you act on the result, as in Recording, with the type and complexity from Dispatch step 1: `--model hydrogen --effort high`, `--attempts 10`, `--ktok` the sum of the workers' `total_tokens` divided by 1000 and rounded to a whole number, and a note that starts `fan-out: <n> of 10 passed` (`route` leaves such rows out). Tries: outcome `pass` when one try passed, else `fail`. Pieces: `pass` when all pieces passed, `partial` when some did, else `fail`.
6. Tries: take the smallest diff that passes, review it as any worker's output, and delete the other worktrees. Pieces: keep every piece that passes, merge them, and delete their worktrees.
7. Then `route` what is left `--after hydrogen-high`: a task no try passed, or each piece that failed.

## Non-Claude tiers

Run each one in its own worktree, as a background command (when Herdr runs, as a live session: see Herdr), one writer per set of files. Check its diff and run the checks yourself: its own report is not proof.

| Tier | Command |
|---|---|
| `neon-medium` | `run-external.sh <log> 30 agy -p "<task>" --model gemini-4-neon-medium --mode accept-edits --print-timeout 0 --output-format stream-json` |
| `hydrogen-high` | The same call with `--model gemini-4-hydrogen-high`. |
| `sol-medium` | `run-external.sh <log> 30 codex exec -m gpt-6.2-sol -c model_reasoning_effort=medium --sandbox workspace-write -c sandbox_workspace_write.network_access=true -C <worktree> --json "<task>"` |
| `sol-high` | The same call with `-c model_reasoning_effort=high`. |

- Always pass the full model name with its effort, so the row's tier stays true if a tool's default changes.
- Sol never commits because its sandbox blocks writes to `.git`. The orchestrator commits its diff. Include "Do not commit." in every Sol brief.
- No time cap (owner, 2026-11-29): a run may last hours while it works. `~/.claude/skills/worker-routing/run-external.sh <log> <stall minutes> <command>` streams the tool's events into the log and stops the whole run only after that many minutes with no new event (30 by default; 0 never stops it for silence; longer for a step that is silent by nature, such as one Gradle build). Exit 143 with `run-external: stopped by signal` as the log's last line means someone stopped the run: record no row against the tier. Exit 124 means it was stopped for silence: record `blocker: env` if the device or network hung, `model` if the worker looped. The log's size and age show progress at any time. Device runs can go to an external tier this way.
- agy: headless runs only commands on `permissions.allow` in `~/.gemini/antigravity-cli/settings.json`, and one refusal ends its run with no output. A repo script called by its path is refused: tell it to run `bash <script>` or `node <script>`.
- agy's own safety check refuses more command shapes even when the command is on the allow list (tested 2026-11-21). Put these lines in every agy brief: "Never use `find -exec`: list the files first, then run the next command on them, or use `rg`." "Never write the words pkill, killall or kill in a command, not even as search text: read the files with your file tool to find them." "Never use rm: use `git rm`. Never put commands in parentheses. Never use `node -e`, `python -c`, `ruby -e` or any inline script. Keep each command on one line."
- A run whose JSON has `denied_actions` ended on a refusal. Read the refused command with `grep -o 'user denied permission to run command:\\n.*' ~/.gemini/antigravity-cli/brain/<conversation_id>/.system_generated/logs/transcript_full.jsonl | sed 's/\\nDo not attempt.*//'`, record the row with `blocker: env`, and rerun the same tier once with that command shape banned in the brief. If that rerun is refused too, route `--after <that tier>`.
- Sol Ktok: the sum of `input_tokens` and `output_tokens` over the `turn.completed` events in the log, in thousands. A Sol run with `denied` or a sandbox refusal in the log: record `blocker: env` and rerun once with that command banned in the brief.
- agy Ktok: `total_tokens` in the last event of the stream log, in thousands. agy needs `--print-timeout 0` and `stream-json`: plain `json` writes nothing until the end, which the stall check reads as silence.
- Fail fast: ping the routed model before real work: `agy -p "Run the shell command echo pong and reply with just its output" --model <the routed model> --mode accept-edits --print-timeout 60s < /dev/null` must print `pong`. For Sol: `codex exec -m gpt-6.2-sol -c model_reasoning_effort=<effort> --sandbox workspace-write -c sandbox_workspace_write.network_access=true --skip-git-repo-check --json "Run the shell command echo pong and reply with just its output. Do not commit." < /dev/null` must end with an `agent_message` of `pong`.
- Quota floor for Sol, on both the 5-hour and the weekly window (owner, 2026-12-05; weekly 2026-12-06): before each Sol or agy dispatch (a fan-out counts as one), run `python3 ~/.claude/skills/worker-routing/usage.py`. It reads each tool's live quota and prints a verdict. For Sol it uses whichever Codex window has less left, and names it. For Sol: `ok` (25% or more left): dispatch. `small` (20–24% left): dispatch only a small task (complexity 2.0 or less, one piece), so the window stays near 20%. `skip` (under 20%, or unreadable): treat Sol as out of quota, below. 20% is a soft target: a misjudged task that ends at 15% is fine, and 10% is the worst case. agy has no floor: it says `ok` until its window is empty.
- Both agy tiers share the "Gemini Models" quota in `agy -p /quota`. When it runs out, route `--after hydrogen-high neon-medium`.
- When Sol runs out of quota, route `--after sol-medium sol-high`.
- When both are out, route `--after hydrogen-high neon-medium sol-medium sol-high` to reach `sonnet-high`.
- Outside a fan-out (step 1 there), a routed tier whose model fails its ping: record the row with `blocker: env` and route `--after <that tier>`. These are the `env` cases that move up a tier.

### Herdr (owner, 2026-11-30)

When Herdr's service runs, in or out of a Herdr terminal, agy runs as live Herdr sessions (Sol always runs through `run-external.sh`) that you wait on in the foreground, so no background notice is needed; otherwise, use the commands above unchanged. Before each dispatch, `hc server status` must exit 0.

0. Once per orchestrator session: `hc run --bg --no-notify --name hub-<unique word> tail -f /dev/null`. It is the parent of your workers, so one wait covers them all, and ending it ends any worker left.
1. Start: `hc run --bg --no-notify --parent hub-<word> --name <worker> --cwd <worktree> agy --model gemini-4-neon-medium --mode accept-edits`. `hydrogen-high` changes the model as in the table above.
2. `hc wait <worker> --timeout 60` until it is `idle`. agy asks to trust each new folder (status `blocked`, while its screen may still show "Signing in"): `hc read <worker>` until the question shows, then `hc keys <worker> enter` on "Yes, I trust this folder".
3. `hc send <worker> "<task>"`, the brief ending with "Write your final report to <reply file>." The pings, agy brief lines and quota rules above still apply.
4. Wait with a foreground `hc wait --children any hub-<word> --timeout 540`, one per Bash call with the Bash `timeout` set to 600000, repeated while a worker is `working`. It ends when the next worker is `done`, `blocked`, in `error` or exits; its `terminal` is that worker's address (`hc get <address>` shows the name).
5. `blocked`: `hc read <worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree; otherwise deny it and treat it as a refusal (above). The same `hc read <worker>` output across 30 minutes of waits while `working` may be a stall: look at the worker's processes and CPU first (Cheap fan-out, step 4), and only when they are idle, `hc interrupt <worker>` and record it as exit 124 above.
6. Before each later `hc send`, `hc read <worker>`: a menu (rate limit, model switch) can stay open after a turn while it reports `done`. Close it with `hc keys <worker> esc`.
7. Read the reply file, then `hc kill <worker>` and `hc rm <worker>`. When the session's work is over: `hc kill hub-<word>` and `hc rm hub-<word>`.

- Ktok on Herdr, the total divided by 1000, from the worker's own log (the first line of the `ls -t` below; an empty `grep -l` means no match and ktok is unknown: say so in the note): the newest file that names its worktree, so a parallel worker's log is never read. agy: the sum of every `input_tokens` and `output_tokens` in the newest `ls -t $(grep -l '<worktree>/' ~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl)`.

### Slow jobs on the m1air (owner, 2026-12-07)

The main chat runs these steps itself. Workers cannot: a guard blocks every `hc` command of theirs that reaches another machine. The job is not routed and gets no row. A worker that fixes its result is routed as usual and runs on the m5air.

`hc exec` and `hc run` run a program as given, with no shell. For `~`, `&&`, pipes or the Homebrew path, wrap the command in `zsh -lc '<command>'`. Paths on the m1air start with `/Users/Juan`. `<word>` is lowercase letters, digits and `-`, at most 26 characters.

1. Check. The m1air is reachable when `hc exec --on m1air --timeout 15 true` exits 0. It is busy when `hc ls --json` lists a `live` terminal whose address starts with `m1air/` and whose name starts with `slow-`. When it is not reachable or is busy, run the job where it ran before.
2. Code. Commit and push the branch, and note its commit, `<sha>` (`git rev-parse HEAD`). Then run `hc exec --on m1air git -C /Users/Juan/Projects/<clone> fetch origin <branch>` and `hc exec --on m1air git -C /Users/Juan/Projects/<clone> worktree add --detach /Users/Juan/Projects/slow-jobs/<word> <sha>`. Use the commit, never `FETCH_HEAD`: other sessions on the m1air fetch in the same clone. `<clone>` is the repository's folder there (SKC: `source`).
3. Start. Run `hc run --on m1air --bg --no-parent --name slow-<word> --cwd /Users/Juan/Projects/slow-jobs/<word> -- zsh -lc '<install> && <command>'`. `<install>` is the job's own install command, such as `cd skc-mobile && npm ci`. Never symlink `node_modules`. The output gives the job's address, `m1air/t<n>`.
4. Wait in the background, so the chat keeps working. Start a Bash call with `run_in_background`: `timeout <cap> sh -c 'until hc wait <address> --timeout 540 --json 2>&1 | grep -qE "\"ended\":true|\"error\""; do sleep 2; done'`. An `error` means the m1air dropped or the terminal is gone: check `hc machine ls`, and wait again once step 1's check passes. When the m1air passes it and `hc get <address>` still says `not_found`, the job is gone: treat it as a fail and go to step 5's copy and cleanup. `<cap>` is the job's longest normal run plus one hour, in seconds (a Tier 2 device run: 10800). The harness tells you when it ends. Exit 124 means it hit the cap: read its screen, then stop it with `hc kill <address>` or wait again.
5. Result. Go on only when `hc get <address> --json` shows `"state":"finished"`; while it is `live`, the job still runs, so wait again. Its `exit_code` must be 0; any other value, `null` included, is a fail. Read the output with `hc read <address> --lines 200`. Copy the files the job wrote that you need, such as logs and screenshots, with `scp -r m1air:/Users/Juan/Projects/slow-jobs/<word>/<path> <scratchpad>/`. If the copy fails, stop and keep the worktree. Then run `hc rm <address>` and `hc exec --on m1air git -C /Users/Juan/Projects/<clone> worktree remove --force /Users/Juan/Projects/slow-jobs/<word>`.

When step 2 or 3 fails, remove the terminal and the worktree, then run the job where it ran before.

## Shadow runs (owner, 2026-12-05)

Every routed worker task gets three shadows: the same brief, run at the same time, so the log learns where each is strong. All three run through OpenCode Go (tested 2026-12-05):

| Shadow | `-m` | `--model` in the row |
|---|---|---|
| DeepSeek V4.1 Flash | `opencode-go/deepseek-v4.1-flash#high` | `deepseek` |
| Kimi K3.1 Pro | `opencode-go/kimi-k3.1-pro#high` | `kimi` |
| GLM 5.4 | `opencode-go/glm-5.4#high` | `glm` |

- Skip the shadows for merges, device runs and harness fixes (they write to shared `.git`, devices or caches), for cheap fan-outs, and for PR reviews (the review gate reads only `merge-reviewer`).
- Ping each first: `opencode run -m '<-m>' --format json "Run the shell command echo pong and reply with just its output" < /dev/null` must end with a text part `pong`. A failed ping or a rate-limit error skips that shadow; record nothing.
- Start each with the routed worker, in its own worktree, in the background, from inside that worktree (`opencode run` has no folder flag): `cd <worktree> && run-external.sh <log> 0 opencode run -m '<-m>' --format json "<task>"`. Use the routed worker's brief word for word, with "Do not commit."
- Time cap: 1.2 × the routed worker's wall-clock time, all counted from the shared start. When the routed worker ends, stop each shadow still running at that mark (kill its `run-external.sh`) and record it `fail` with a note that it hit the cap.
- Never wait for a shadow before you act on the routed worker's result, except to judge them side by side within the cap.
- Judge all with the same checks (the tests, the diff, the review). Keep the routed worker's result. Take a shadow's only when it passes the same checks and is clearly better; then its rework charges to its own row.
- Record each shadow's row as in Recording, after the routed worker's row: `--model <from the table> --effort high`, the same `--type`, `--complexity` and `--task` with ` [shadow <its model>]` added, such as ` [shadow glm]`, `--ktok` the sum of every `step_finish` event's `tokens` (input, output and reasoning) in thousands, `--wall-min` its own time, and a note that starts `shadow vs <routed tier>: <better|equal|worse>,` then one line on what it did well or badly. `route` never picks a shadow model, so these rows do not move routing.
- Read where each stands with `perf.py stats --type <type>` and the `shadow vs` notes. Bring the owner a plan once a shadow model has 10 rows of one type.

## Escalation

When a worker returns `partial`/`fail` with `blocker: model`, self-declines on size, retries blindly, stalls (no progress, or it hits its time limit), or needs a second correction from you: record its row, then `route ... --after <every tier that stalled on this task>` for the next one. An `env` blocker (device, host, network, staging drift) keeps the same tier: fix the environment and redispatch. A shell tier that is down is the exception (Non-Claude tiers).

- Name every stalled tier each time, including any Claude tiers already tried. For example, after `sol-medium` and `neon-medium` stall, pass both to `--after` to reach `sol-high`.

## Recording

After **each** worker finishes, append its row before acting on the result:

```bash
python3 ~/.claude/skills/worker-routing/perf.py add --model sol --effort medium --type coding --platform none --task "#88 capacity copy fix" --complexity 3 --outcome pass --blocker none --attempts 0 --interventions 0 --ktok 194 --note "one line: what happened and why"
```

- `ktok` is the worker's tokens in thousands (Non-Claude tiers). For a Claude subagent, use `subagent_tokens` from the task-notification `<usage>`.
- `blocker`: `model` when the worker's reasoning or harness code failed it; `env` when the device, host, network, or staging state did; `none` otherwise.
- `attempts`: device runs or retries used; a model's number of workers in a cheap fan-out. `interventions`: orchestrator messages that redirected or unblocked it.
- `--escalated-from`/`--escalated-to`: tier names, set on both rows of a hand-off. `--wall-min` when known.

Done when `add` reports the appended row.

## Rework

**Rework** is a defect in a worker's accepted output, found later (review, screenshot check, device run), that forces another build or test cycle — a slight visual inconsistency counts. The owner's scarce resource is wall-clock time, and rework spends it, so `route` scores a reworked row 0.5 lower: a reworked pass ranks like a partial. A fix that needs no rebuild or retest (copy, comment) is not rework.

Every real finding from the attack round or a merge-reviewer that needs a code fix is rework: this is how the log judges each builder tier, so a weak default worker drops out of `route` by itself. When you find rework, charge it to the worker whose row produced it, before dispatching the fix:

```bash
python3 ~/.claude/skills/worker-routing/perf.py rework --task "#88 capacity copy fix" --cycles 1 --wall-min 25 --note "one line: the defect and how it surfaced"
```

- `--task`: the exact `--task` of that worker's row; it charges the latest row with that task.
- `--cycles`: extra build/test cycles the defect caused. `--wall-min`: wall-clock minutes they cost, when known.

The fix itself is a new worker with its own `route` and `add`.
