---
name: worker-routing
description: "Use before dispatching any worker (Agent tool or shell: builds, fixes, check runs, reviewers, merges, audits) and after one finishes: pick its tier from the performance log, then record the outcome. Also for questions about tier/model statistics."
---

Every worker dispatch is a **routing** decision backed by the performance log, and every finished worker adds one **row** to it. Route to the cheapest tier the evidence doesn't rule out.

Tool: `python3 ~/.claude/skills/worker-routing/perf.py` — `route` before a dispatch, `add` after it, `rework` when its output later needs another build or test cycle, `stats` only when the user asks for statistics. The log is shared by every project (`~/.claude/skills/worker-routing/agent-performance-log.jsonl`), append-only, and owned by the tool: one `route` call and one `add` call per worker (one `add` per model for a whole cheap fan-out, which skips `route`), one `rework` call per defect found later, nothing else touches the file.

## Which work comes here (owner, 2026-11-29)

Every dispatch is routed here: builds, fixes and check runs, reviews (rule 4), merges, audits, diagnosis, device runs and design work. Work that fits a cheap fan-out (below) goes there first. Otherwise the external tiers go first on every type but review: agy (Gemini) and Codex (GPT-6.2-Sol), to use their limits before Claude's. Claude is for reviews; it takes other work only when both external tools are out of quota or have failed the task. Both external tools run from the shell; the Claude tiers are subagents.

## Tiers

Owner, 2026-11-29. `route` builds the ladder for each task and prints it:

| Work | Ladder, cheapest first |
|---|---|
| Reviews | `sonnet-high` → `opus-medium` → `opus-high` → `opus-xhigh` (PR reviews are always `merge-reviewer`, rule 4) |
| Coding with a staging or device run (`--cycle`), harness work, coding at c4.5 and above | `neon-medium` → `sol-medium` → `hydrogen-high` → `sol-high` → `opus-medium` → `opus-high` → `opus-xhigh` |
| Other coding and cleanup; audits | the four external tiers → `haiku-medium` (audits; coding and cleanup below c2.5) → Opus |
| Bug diagnosis, design, device runs, merges | the four external tiers → `haiku-medium` (merges below c2.5) → `sonnet-high` → Opus |

- `neon-medium` and `hydrogen-high` are agy (Gemini) and share one quota; `sol-medium` and `sol-high` are Codex (`gpt-6.2-sol`). The ladder alternates the two tools, so a task that stalls on one tries the other next.
- Owner, 2026-11-30: the two tools check each other. A Neon build is attacked and triaged by Sol, and a Sol build by Neon (`attack-round`).
- `route` never sends work to a tier the log shows weak for it, so a weak external tier is stepped over near that complexity.
- `sonnet-high` does not build. DeepSeek is an attacker only (`attack-round`); `route` never picks it.
- PR reviews use the merge-reviewer agent, not a tier (rule 4).

Retired, never dispatched: `haiku-high`, `opus-low` (owner, 2026-11-02), `haiku-xhigh` (2026-10-22), `sonnet-medium` (2026-11-19), `hydrogen-medium` (2026-11-21). `route --after` accepts a retired tier and steps above it. Old rows stay in `stats`.

## Dispatch

0. If the task fits a cheap fan-out (tries an automatic check can judge, or 10 pieces), do step 1, then run the fan-out in place of steps 2 and 3.
1. Classify the task's **type** (`audit`, `merge`, `cleanup`, `coding`, `bug-diagnosis`, `harness-build`, `device-run`, `harness-fix`, `review`) and score **complexity** 1.0–5.0, one decimal place (1 = mechanical, 3 = one ticket, 5 = multi-platform harness with unknown root cause). Hold both for the row. `audit` finds facts (research, read-only checks); `design` compares ways to build something and reports options with trade-offs, such as a gremlins design scout. Hosted-harness work splits three ways: `harness-build` writes or changes runner, fixture, or checkpoint code; `device-run` executes a packaged iOS/Android run and reports; `harness-fix` diagnoses a failed run, patches, and reruns. Set `--platform ios|android|both` on any task that touches a device (default `none`); it is recorded for stats and does not change routing. Old rows keep the retired type `hosted-harness`; it shows in stats but `route` and `add` reject it.
2. `perf.py route --type <type> --complexity <#.#>`. Add `--cycle` when a coding task ends in a staging or device run. It starts on the cheapest tier of the ladder, steps above every tier named in `--after`, and steps over tiers the log shows **weak**.
3. Spawn with `subagent_type` set to the routed tier, or run the shell command below for a non-Claude tier. Override it only with a reason the log can't see (for example, the task needs a device run the worker must design from scratch), and put that reason in the row's note. Give the worker an attempt cap for device runs.
4. **Owner default for every PR review**: spawn `merge-reviewer` on the open PR, whatever `route` returns, even at c5. It runs the current Opus model at high effort; record the row with `--model opus --effort high`, type `review`, and start its note with `owner-default review:`. The review gate accepts only this agent, and one fixed reviewer makes the review rows a measure of that reviewer.

## Cheap fan-out (owner, 2026-12-01)

Wherever 10 cheap workers can help, spawn 10 at once in place of one routed worker: 5 agy Hydrogen (`hydrogen-high`) and 5 Haiku (`haiku-medium`). It fits two shapes of work:

- **Tries**: a fast, automatic check picks the winner (a failing test to make pass, lint or type errors, a score that runs in minutes). Ten tries raise the odds that one passes.
- **Pieces**: the work splits into 10 separate pieces (searches, audits of different files, separate small fixes), one per worker.

It does not fit design work, a check that is slow or done by eye, or a task that needs one insight. Those go to `route`.

1. Ping Hydrogen (Non-Claude tiers). If agy fails its ping or is out of quota, all 10 workers are Haiku.
2. Start the Hydrogen runs in the background, each from its own worktree with its own log (Non-Claude tiers; their briefs carry agy's command rules there), with a stall limit of 0, so `run-external.sh` never stops a run for silence and only your check in step 4 decides. Start the Haiku workers as `haiku-medium` subagents with `isolation: "worktree"`. Tries share one brief; pieces get one piece each. A read-only piece says "change no files" in its brief.
3. Brief each worker to run only a light check (the one target test, lint on its files), never a test suite or a build. You run the heavy checks on the results, a few at a time, as 10 at once can run a laptop out of memory.
4. A silent worker is not a stuck one: a long test or long thinking sends no events. Watch each Hydrogen log's age (a Monitor loop); when one has been quiet for 10 minutes, look at the run's processes and CPU, then let it finish or take the work over; never restart or stop it on a timer. A Haiku subagent runs inside this session: wait for its notification.
5. Record one row per model before you act on the result, as in Recording, with the type and complexity from Dispatch step 1: `--model hydrogen --effort high` and `--model haiku --effort medium`, each with `--task "<task> [<model>]"` (so rework is charged to the model whose work was kept), `--attempts` its number of workers, `--ktok` the sum over its workers (Haiku `subagent_tokens`, agy `total_tokens`) divided by 1000 and rounded to a whole number, and a note that starts `fan-out: <n> of <its workers> passed` (`route` leaves such rows out). A DeepSeek fan-out started before this rule, still to be recorded, uses `--model deepseek --effort high` the same way. Tries: outcome `pass` when one of that model's tries passed, else `fail`. Pieces: `pass` when all its pieces passed, `partial` when some did, else `fail`.
6. Tries: take the smallest diff that passes, review it as any worker's output, and delete the other worktrees. Pieces: keep every piece that passes, merge them, and delete their worktrees.
7. Then `route` what is left, `--after hydrogen-high` (and every agy tier when agy was out), so Hydrogen does not get it again and agy and Codex still come first: a task no try passed, or each piece that failed.

## Non-Claude tiers

Run each one in its own worktree, as a background command (when Herdr runs, as a live session: see Herdr), one writer per set of files. Check its diff and run the checks yourself: its own report is not proof.

| Tier | Command |
|---|---|
| `neon-medium` | `run-external.sh <log> 30 agy -p "<task>" --model gemini-4-neon-medium --mode accept-edits --print-timeout 0 --output-format stream-json` |
| `hydrogen-high` | The same call with `--model gemini-4-hydrogen-high`. |
| `sol-medium` | `run-external.sh <log> 30 codex exec --json -m gpt-6.2-sol -c model_reasoning_effort=medium -s workspace-write -C <worktree> --ephemeral -o <reply file> "<task>"` |
| `sol-high` | The same call with `-c model_reasoning_effort=high`. |

- Always pass the full model name with its effort, so the row's tier stays true if a tool's default changes.
- No time cap (owner, 2026-11-29): a run may last hours while it works. `~/.claude/skills/worker-routing/run-external.sh <log> <stall minutes> <command>` streams the tool's events into the log and stops the whole run only after that many minutes with no new event (30 by default; 0 never stops it for silence; longer for a step that is silent by nature, such as one Gradle build). Exit 143 with `run-external: stopped by signal` as the log's last line means someone stopped the run: record no row against the tier. Exit 124 means it was stopped for silence: record `blocker: env` if the device or network hung, `model` if the worker looped. The log's size and age show progress at any time. Device runs can go to an external tier this way.
- Codex: `-s read-only` for audits and reviews of code; `-s workspace-write` lets it edit only inside `-C <worktree>`. Its last message lands in the `-o` file; Ktok is the token total of its `turn.completed` events in the log, in thousands. Ping: `codex exec -m gpt-6.2-sol -c model_reasoning_effort=medium -s workspace-write --skip-git-repo-check --ephemeral -o <file> "Run the shell command echo pong and reply with just its output" < /dev/null` must write `pong` (checked 2026-11-29).
- agy: headless runs only commands on `permissions.allow` in `~/.gemini/antigravity-cli/settings.json`, and one refusal ends its run with no output. A repo script called by its path is refused: tell it to run `bash <script>` or `node <script>`.
- agy's own safety check refuses more command shapes even when the command is on the allow list (tested 2026-11-21). Put these lines in every agy brief: "Never use `find -exec`: list the files first, then run the next command on them, or use `rg`." "Never write the words pkill, killall or kill in a command, not even as search text: read the files with your file tool to find them." "Never use rm: use `git rm`. Never put commands in parentheses. Never use `node -e`, `python -c`, `ruby -e` or any inline script. Keep each command on one line."
- A run whose JSON has `denied_actions` ended on a refusal. Read the refused command with `grep -o 'user denied permission to run command:\\n.*' ~/.gemini/antigravity-cli/brain/<conversation_id>/.system_generated/logs/transcript_full.jsonl | sed 's/\\nDo not attempt.*//'`, record the row with `blocker: env`, and rerun the same tier once with that command shape banned in the brief. If that rerun is refused too, route `--after <that tier>`.
- agy Ktok: `total_tokens` in the last event of the stream log, in thousands. agy needs `--print-timeout 0` and `stream-json`: plain `json` writes nothing until the end, which the stall check reads as silence.
- Fail fast: ping the routed model before real work: `agy -p "Run the shell command echo pong and reply with just its output" --model <the routed model> --mode accept-edits --print-timeout 60s < /dev/null` must print `pong`.
- Quota: both agy tiers share "Gemini Models" in `agy -p /quota`; when it is out, both are out. Codex out of quota or not signed in stops both `sol` tiers. Route `--after` every tier of the tool that is out.
- Outside a fan-out (step 1 there), a routed tier whose model fails its ping: record the row with `blocker: env` and route `--after <that tier>`. These are the `env` cases that move up a tier.

### Herdr (owner, 2026-11-30)

When Herdr's service runs, in or out of a Herdr terminal, agy and Codex run as live Herdr sessions that you wait on in the foreground, so no background notice is needed; otherwise, use the commands above unchanged. Before each dispatch, `hc server status` must exit 0. Claude tiers stay Agent-tool subagents either way.

0. Once per orchestrator session: `hc run --bg --no-notify --name hub-<unique word> tail -f /dev/null`. It is the parent of your workers, so one wait covers them all, and ending it ends any worker left.
1. Start: `hc run --bg --no-notify --parent hub-<word> --name <worker> --cwd <worktree> agy --model gemini-4-neon-medium --mode accept-edits`, or `... codex -m gpt-6.2-sol -c model_reasoning_effort=medium -s workspace-write -a never -C <worktree>`. Use `-s read-only` for Codex audits and reviews of code; other tiers change the model or effort as in the table above.
2. `hc wait <worker> --timeout 60` until it is `idle`. agy asks to trust each new folder (status `blocked`, while its screen may still show "Signing in"): `hc read <worker>` until the question shows, then `hc keys <worker> enter` on "Yes, I trust this folder".
3. `hc send <worker> "<task>"`, the brief ending with "Write your final report to <reply file>." A read-only Codex cannot write files: end its brief with "End with your final report." and read it as the last `last_agent_message` (a `task_complete` event) in its session file, found as for Ktok below; the screen keeps only the end of a long report. The pings, agy brief lines and quota rules above still apply.
4. Wait with a foreground `hc wait --children any hub-<word> --timeout 540`, one per Bash call with the Bash `timeout` set to 600000, repeated while a worker is `working`. It ends when the next worker is `done`, `blocked`, in `error` or exits; its `terminal` is that worker's address (`hc get <address>` shows the name).
5. `blocked`: `hc read <worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree; otherwise deny it and treat it as a refusal (above). The same `hc read <worker>` output across 30 minutes of waits while `working` may be a stall: look at the worker's processes and CPU first (Cheap fan-out, step 4), and only when they are idle, `hc interrupt <worker>` and record it as exit 124 above.
6. Before each later `hc send`, `hc read <worker>`: Codex can open a menu (rate limit, model switch) after a turn and still report `done`. Close it with `hc keys <worker> esc`.
7. Read the reply file (or the session file, for read-only Codex), then `hc kill <worker>` and `hc rm <worker>`. When the session's work is over: `hc kill hub-<word>` and `hc rm hub-<word>`.

- Ktok on Herdr, the total divided by 1000, from the worker's own log (the first line of the `ls -t` below; an empty `grep -l` means no match and ktok is unknown: say so in the note): the newest file that names its worktree, so a parallel worker's log is never read. Codex: `total_tokens` of the last `total_token_usage` in the newest `ls -t $(grep -l '"cwd":"<worktree>"' ~/.codex/sessions/*/*/*/*.jsonl)`. agy: the sum of every `input_tokens` and `output_tokens` in the newest `ls -t $(grep -l '<worktree>/' ~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl)`.

## Escalation

When a worker returns `partial`/`fail` with `blocker: model`, self-declines on size, retries blindly, stalls (no progress, or it hits its time limit), or needs a second correction from you: record its row, then `route ... --after <every tier that stalled on this task>` for the next one. An `env` blocker (device, host, network, staging drift) keeps the same tier: fix the environment and redispatch. A shell tier that is down is the exception (Non-Claude tiers).

- Name every stalled tier each time: `route` cannot see the earlier attempts. After Neon fails, `--after neon-medium` gives `sol-medium` the next try, then Hydrogen, then `sol-high`, unless the log shows one weak for such work; after all four, the ladder goes on to Claude.
- On Claude, cycle work moves from `opus-medium` to `opus-high` after one failed cycle.

## Recording

After **each** worker finishes, append its row before acting on the result:

```bash
python3 ~/.claude/skills/worker-routing/perf.py add --model sol --effort medium --type coding --platform none --task "#88 capacity copy fix" --complexity 3 --outcome pass --blocker none --attempts 0 --interventions 0 --ktok 194 --note "one line: what happened and why"
```

- `ktok`: exact `subagent_tokens` from the task-notification `<usage>`, in thousands.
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
