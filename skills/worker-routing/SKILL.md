---
name: worker-routing
description: Select and record workers, manage model and effort availability, and attribute rework. Use for every worker dispatch and performance question.
---

## Decide and route

Do small or tightly coupled tasks directly. Delegate independent work when it saves time, isolates context or supplies a required independent opinion. A worker does its assigned task, without recursively orchestrating. No minimum counts. Planning may stay with Claude regardless of which harness implements.

Run from this skill directory or use its absolute path. For each worker, score the task once from 1.0 (mechanical) through 3.0 (one ticket) to 5.0 (unknown multi-platform issue). Choose the type shown by `python3 perf.py route --help`. Always specify the calling harness.

    python3 usage.py
    python3 perf.py route --type coding --complexity 3 --orchestrator codex

- `tiers.json` is the persistent allowlist of model-effort pairs. Remove a pair to disable it, restore to enable. `--only` narrows one dispatch. `--after` excludes all tried or unavailable tiers. Never substitute a disabled tier. Respect explicit owner choices.
- For Codex workers (Sol or Astra), use the Sol quota verdict. On small, restrict them to complexity below 2.5. On skip, exclude all Codex workers. Exclude neon-medium and neon-high unless agy is ok. A missing capability or quota is an environment issue. Re-route before dispatch if needed. For m1air requests read m1air.md.
- Ordinary builds spend the Neon quota first, then Sol. Claude orchestration falls back to Claude workers last. Design and frontend under Claude use Claude. Under Codex, frontend uses Astra. Under Claude, pass `--only opus-medium opus-high opus-xhigh` for an architecture decision or a change to how money, payroll, stock or reports are calculated. For privileged device, merge or harness work, Codex handles it directly within granted access. Workers never access credentials, SSH, migrate or deploy.
- No eligible tier means use the orchestrator for permitted direct work or report a blocker for mandatory independent steps. Never self-approve. An explicit model override needs a reason in the row and must be enabled.
- Review means final Claude merge review only. Keep first-round complexity. Below 3 use Sonnet high, otherwise Opus medium. A disabled required reviewer blocks merge. Pre-PR is a separate type (`pre-pr`), Neon via Herdr then fresh Sol. Another model than the builder does the pre-PR review and the attack: after a Neon build, Neon is not eligible, so pass `--after neon-medium neon-high`. Codex skips attacks. Under Claude use the attack-round skill when applicable. Run Claude via Herdr only for PR merge reviews when Codex orchestrates.
- For a model stall or second correction, record the result and exclude all stalled tiers. Fix environment problems before retrying. Set a device attempt limit. Use a second opinion only for material uncertainty.

## Execute

For Sol or Astra use an isolated checkout for edits, read-only sandbox for audits, and a unique scratch log. Use the routed model (sol = gpt-6.2-sol, astra = gpt-6.3-astra) and effort. Example from this directory, in background:

    ./run-external.sh "$log" 30 codex exec -m "$model" -c model_reasoning_effort="$effort" --sandbox workspace-write -c sandbox_workspace_write.network_access=true -C "$checkout" --json -- "$brief"

For Neon use an isolated checkout under Herdr, because headless agy cannot edit files. Write the brief to a file, use a new report path outside the checkout, and run in background:

    ./run-neon.py "$checkout" "$brief_file" "$report_file" "$effort"

It approves edits inside the checkout only and prints Neon's report. On exit 2, answer Neon's request as it says: approve only what the task needs, and run the same command again. Neon can run git and gh, so check that it made no commit or push.

Include “Do not commit.” State scope, standards to read, acceptance criteria and authority. For logic require the tdd skill before edits and evidence of the expected failure then passing test. For Claude workers use the matching Agent type. Review diffs and evidence. Reuse valid proof for the same inputs, revision and environment. Recheck changed, incomplete or doubtful evidence. Exit 124 means silence, classify the cause. Skip a cancelled 143 with the wrapper signal marker. After a sandbox refusal, record env and retry once excluding the refused operation if feasible.

## Record before acting on results

Use the printed started-at value for elapsed time, or the harness duration via --wall-min. For concurrent launches use each worker's actual launch timestamp. The external runner saves elapsed seconds beside its log. Pass --events for Codex to import timing and tokens automatically or --ktok for reported usage in thousands. Leave unknown usage blank. One route and one add per worker. Keep the returned run ID.

    python3 perf.py add --type coding --complexity 3 --model sol --effort medium --task "$task" --outcome pass --blocker none --attempts 0 --interventions 0 --started-at "$start" --events "$log" --note "$summary"
    python3 perf.py rework --task "$task" --run-id "$id" --cycles 1 --wall-min "$minutes" --note "$defect"

Use pass, partial or fail. Blocker is none, model or env. Count retries or device runs and redirects. Use --platform for device work, --escalated-from/to on handoffs. Start final review notes with “owner-default review:”. Charge later rebuilds or retests to the originating run before routing a fix. Record fixes separately. For attacks also use perf.py attack with found, real and unique counts after triage. Never edit the shared JSONL manually. Use stats on request.

Routes filter by availability, role, comparable complexity and non-environment outcomes. Rework reduces quality. Within one quota pool (Neon, Sol or Claude), comparable recent timings prefer fewer measured minutes per clean pass, including reported rework. This is a proxy, not end-to-end ticket duration. Sparse data keeps the eligible default.
