---
name: worker-routing
description: Route workers and media checks, record results, manage model and effort availability, and attribute rework. Use for every worker dispatch, every change a user can see or hear (also when you make it yourself), and every performance question.
---

## Decide and route

Do small or tightly coupled tasks directly. Direct work that a user can see or hear still gets the media check below. Delegate independent work when it saves time, isolates context or supplies a required independent opinion. A worker does its assigned task, without recursively orchestrating. No minimum counts. Planning may stay with Claude regardless of which harness implements.

Run from this skill directory or use its absolute path. For each worker, score the task once from 1.0 (mechanical) through 3.0 (one ticket) to 5.0 (unknown multi-platform issue). Choose the type shown by `python3 perf.py route --help`. Always specify the calling harness.

    python3 usage.py
    python3 perf.py route --type coding --complexity 3 --orchestrator claude

- `tiers.json` holds the default worker (`default_worker`) and the persistent allowlist of model-effort pairs. Remove a pair to disable it, restore to enable. `--only` narrows one dispatch. `--after` excludes all tried or unavailable tiers. Never substitute a disabled tier. Respect explicit owner choices.
- For Astra, use the codex quota verdict. Leave at least 14% of the Codex quota (owner, 2026-12-31): the verdict is skip at 14% or less, so start no new Codex task. A task that already runs may go lower, but never to less than 10%: `run-external.sh` checks every 2 minutes and stops a Codex worker at 10% or less. On skip, exclude Astra: when it is the default worker, pass `--after astra-medium` and the route gives the fallback. **Exception (owner, 2026-12-31): an Astra media check may use Codex until 0%.** This covers checks of screens, screenshots, video and sound. For `--type media-check` use the `codex-media-check` verdict, and start the run with `MEDIA_CHECK=1`, which turns off the 10% stop. `live-check.sh` sets it itself. Never set it for other work, also not for an Astra build. Exclude helium-high, neon-medium and neon-high unless agy is ok: they share its quota. A missing capability or quota is an environment issue. Re-route before dispatch if needed. The m1air is available again (owner, 2026-12-26). Read m1air.md before you start a worker there. It answers only on the same local network. If it does not answer, continue on this Mac.
- Both orchestrators also use fx505, the always-on Linux laptop, for web tests, Android builds and tests, and worker jobs (owner, 2027-01-01). Read fx505.md before dispatch. It has no iPhone simulator, no GitHub login and no access to staging or production.
- Opus Medium is the default worker under both orchestrators, also for frontend (owner, 2027-01-01). Under Claude the fallback is Opus High. Under Codex, Codex builds directly after it. Astra builds only when the owner sets `default_worker` to `astra-medium`, and only above 14% of the Codex quota; then Opus Medium is its fallback. Design, merges, device runs, harness fixes and audits never go to Astra. Below complexity 2 a Claude worker starts at Sonnet 5.6 Medium; reviews and attacks never do. Pass `--only opus-medium opus-high` for an architecture decision or a change to how money, payroll, stock or reports are calculated. Helium checks facts. Neon Medium does pre-PR reviews and attacks (owner, 2026-12-26). Neon has the smallest quota, so it never builds: it also does audits, and takes over fact checks when Helium stalls. Astra Medium takes every media check. For privileged device, merge or harness work, Codex handles it directly within granted access. Workers never access credentials, SSH, migrate or deploy.
- **Media check.** Before you call a change checked, done or ready, route every part that a user can see or hear as `--type media-check`, under either orchestrator, also when you made the change directly (owner, 2026-12-25). Only Astra Medium takes it: UI, UX, animation, video, audio, and the flow between pages or screens. Astra uses a phone app live on the simulator, on each device size the change affects, one phone at a time: see "Live phone check" below. For web, movement and sound the proof is a clip of the changed screens in use, with their scrolling and transitions, on each size. Your own screenshots help you while you build; they are not the check. This check is a mandatory independent step: with Codex at 0%, report it as not done. For a PR, also one from a cloud session, run it on the PR head before the merge review. Name the report, the run log, the checked commit, and the clip if there is one, in the merge-reviewer brief: without them the reviewer blocks the merge. Record web flows with Playwright's `recordVideo` and app movement with `xcrun simctl io booted recordVideo`, using test accounts and seed data. Launch Playwright with `ignoreDefaultArgs: ['--hide-scrollbars']`, or the clip hides every scroll bar. Both recorders save no sound: put the sound beside the clip as WAV, and let a test prove that the app plays it. Render a sound that code makes to WAV first; if you cannot, report the sound as not checked. Astra watches and listens; tests still prove that each step reached the right page. Cut the clip to the seconds that matter, ask narrow questions and require a timestamp for each answer. For a screen, always ask where each scroll bar sits, whether the content fills the window, and whether each movement is continuous: an open question misses a scroll bar in the middle of the window. Before acting on an answer, pull one cited frame with ffmpeg and look at it yourself. Take exact timing from tools, not from the model. After an Astra build, a fresh Astra run judges the clip, never the run that built it. Put only the clip and its sound files in a scratch folder and run Astra there with the read-only sandbox; `-i` adds nothing. For timing, have Astra measure the clip with ffmpeg and Python: it is fast and exact. To have it see and hear the clip itself, the brief must name its Video Understanding connector and allow the upload. The connector stores a copy of the clip with OpenAI, so allow it only for a clip with no private data.
- No eligible tier means use the orchestrator for permitted direct work or report a blocker for mandatory independent steps. Never self-approve. An explicit model override needs a reason in the row and must be enabled.
- Review means final Claude merge review only. Keep first-round complexity. Opus 5.6 Medium reviews at every complexity, then Opus 5.6 High when it stalls (owner, 2026-12-26). A disabled required reviewer blocks merge. Pre-PR is a separate type (`pre-pr`), Neon Medium via Herdr (owner, 2026-12-26), then fresh Claude. Run Helium and Neon pre-PR reviews with `run-neon.py` (see Execute), never with your own `hc run ... agy`. An interactive agy stays open until someone kills it, and run-neon.py closes it when the report arrives. Headless `agy -p` runs, such as fact checks and attack-round.sh, exit on their own; run fact checks through `run-agy-print.py`. Neon never reviews or attacks its own build: after a Neon build it is not eligible, so pass `--after neon-medium neon-high`. One bug hunt per PR (owner, 2026-12-19): both orchestrators run the attack-round skill when applicable and skip the pre-PR review. Run a pre-PR review only when the owner asks for one. When Codex orchestrates, run Claude via Herdr only for routed Opus Medium builds, PR merge reviews, and attacks and pre-PR reviews that route to a Claude tier.
- For a model stall or second correction, record the result and exclude all stalled tiers. Fix environment problems before retrying. Set a device attempt limit. Use a second opinion only for material uncertainty.

## Check facts

Check a claim before code, a decision or text for the owner relies on it, if it comes from outside the repo (API behaviour, price, limit, version, date) and no test or opened source proves it yet. Route it with `--type fact-check`. Pass `--after` with the tier that wrote the claim. Put all the claims of one task in one run.

Write this brief to a file. Leave out private data: the worker searches the web.

    Check each claim below against a live source. Find and open the source with your web search tool. Use `curl -sL <url>` only if that tool cannot open the page.
    Run only these commands, by name: curl, rg, grep, sed, head, tail. Keep each command on one line. No parentheses, no inline scripts. Do not create, edit or delete any file.
    For each claim answer "true", "false" or "not verified". Give the URL you opened and the words in it that decide the claim. Never answer from memory: no opened source means "not verified".
    Claims:
    1. <claim>
    End with the line: FACT CHECK DONE

Run Helium headless from an empty scratch folder, through the wrapper in this directory. For Neon add `--model gemini-4-neon-high`:

    ./run-agy-print.py "$brief_file" "$report_file"

It gives agy 15 minutes in total (owner, 2026-12-17). A run with no progress event for 5 minutes is stuck: the wrapper kills it and starts it again within the same 15 minutes. Exit 0 means the answer is in the report file. Exit 124 means the 15 minutes ran out: record a model stall. Exit 1 means agy failed or ended with no answer: record env and reroute.

A missing last line means the run failed: record env and reroute. Do not rely on a "not verified" claim. Open the source yourself before you act on a "false".

## Execute

For Astra use model gpt-6.3-astra, the routed effort and a unique scratch log. For a clip use the read-only sandbox and a scratch folder that holds only the clip and its sound files, with the log outside it. Example from this directory, in background:

    MEDIA_CHECK=1 ./run-external.sh "$log" 30 codex exec -m "$model" -c model_reasoning_effort="$effort" --sandbox read-only --skip-git-repo-check -C "$clip_folder" -o "$log.final" --json -- "$brief"

Live phone check: boot one simulator, install the build of the commit under check with test data, then run in background:

    ./live-check.sh "$simulator_udid" "$log" "$brief_file"

It lets Astra use four Maestro tools in that run only and changes no lasting setting. It takes about 2 minutes for 6 steps. A second run at the same time is refused, because Maestro's agent server drives every iPhone through one port and would control the first phone. The script tells Astra which device to use. In the brief name the app id, the test sign-in, the steps with their test ids, and what must be true. Ask for the exact values, the faults, what Astra could not check, and the window size that inspect_screen shows. Say if it may press a payment button. Tell it to use waitForAnimationToEnd before each screenshot, and to report a layout fault only if a second screenshot still shows it. It sees still pictures, so a short jump in a movement needs a clip. If a picture shows the Done bar without the number pad, the simulator has a hardware keyboard connected: tap a text field, turn the on-screen keyboard on (simulator tool `set_keyboard`, state `show`) and repeat. Proven on iPhone simulators only: on Android try it once, and use a clip if it fails. Look at each reported fault yourself before you act on it.

For an Astra build use an isolated checkout that it can edit. The sandbox cannot start a browser or simulator, so run those checks yourself. Start the brief with "You are the worker. Do this task yourself. Do not route or start workers.": Codex reads the owner's routing rules and can stop to route instead of building.

    ./run-external.sh "$log" 30 codex exec -m "$model" -c model_reasoning_effort="$effort" --sandbox workspace-write -c sandbox_workspace_write.network_access=true -C "$checkout" -o "$log.final" --json -- "$brief"

Read the report in `$log.final`. Open the log only when that file is missing or does not explain a failure, and then search it instead of printing it.

For Helium or Neon use an isolated checkout under Herdr, because headless agy cannot edit files. Write the brief to a file, use a new report path outside the checkout, and run in background:

    ./run-neon.py "$checkout" "$brief_file" "$report_file" "$tier"

It approves only edits inside the checkout and the report itself, and prints that report. On exit 2, answer the model's request as it says: approve only what the task needs, and run the same command again. A session left without progress closes after 30 to 40 minutes. If its report file exists, read it. If not, the same command starts the job again. Both models can run git and gh, so check that they made no commit or push. After a review, also check that `git status` in the checkout is clean.

Include “Do not commit.” State scope, standards to read, acceptance criteria and authority. For logic require the tdd skill before edits and evidence of the expected failure then passing test. For Claude workers use the matching Agent type. It pins the exact model version. The aliases `sonnet` and `opus` can run an older version, so for `claude -p` or Herdr pass `claude-sonnet-5-6` or `claude-opus-5-6`. These types have only file, shell and skill tools: when a task needs web search (every fact check does) or a connector, run `claude -p` with the full model ID and the routed effort. For the browser pane or a simulator tool, which `claude -p` does not have, use general-purpose without `model`: it inherits the session's model, so record that one. Review diffs and evidence. Reuse valid proof for the same inputs, revision and environment. Recheck changed, incomplete or doubtful evidence. Exit 124 means silence, classify the cause. Exit 125 means Codex reached 10%: record env, keep the work in the checkout and give the rest to the next tier that does not use Codex. Skip a cancelled 143 with the wrapper signal marker. After a sandbox refusal, record env and retry once excluding the refused operation if feasible.

The Claude worker types carry the report format below. End every other brief with it, unless this file or the task sets another one:

    An agent reads your final report. Send only these lines, in plain text. A format set by the task prompt wins.

    RESULT: the outcome in one sentence
    - file:line: what is wrong; the case that shows it; the proof; the fix
    FILES: files changed, or none
    CHECKS: command = result; command = result
    NOT VERIFIED: what you could not confirm, or none

    Write one line of at most 40 words for each finding, failure, deviation and doubt, and at most 25 words for each other line. Include every finding. What you found correct gets no line.

## Record before acting on results

Use the printed started-at value for elapsed time, or the harness duration via --wall-min. For concurrent launches use each worker's actual launch timestamp. The external runner saves elapsed seconds beside its log. Pass --events for Codex to import timing and tokens automatically or --ktok for reported usage in thousands. Leave unknown usage blank. One route and one add per worker. Keep the returned run ID.

    python3 perf.py add --type media-check --complexity 3 --model astra --effort medium --task "$task" --outcome pass --blocker none --attempts 0 --interventions 0 --started-at "$start" --events "$log" --note "$summary"
    python3 perf.py rework --task "$task" --run-id "$id" --cycles 1 --wall-min "$minutes" --note "$defect"

Use pass, partial or fail. Blocker is none, model or env. Count retries or device runs and redirects. Use --platform for device work, --escalated-from/to on handoffs. Start final review notes with “owner-default review:”. Charge later rebuilds or retests to the originating run before routing a fix. Record fixes separately. For attacks also use perf.py attack with found, real and unique counts after triage. Never edit the shared JSONL manually. Use stats on request.

Routes filter by availability, role, comparable complexity and non-environment outcomes. Rework reduces quality. Within one pool (Helium, Neon or Astra), comparable recent timings prefer fewer measured minutes per clean pass, including reported rework. This is a proxy, not end-to-end ticket duration. Sparse data keeps the eligible default. Speed never changes the Claude order. A new model version starts with no evidence: rows of the old one show in stats under its full name, such as `sonnet-5.5-high`.
