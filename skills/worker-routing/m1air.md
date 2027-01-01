# Workers on the m1air (owner, 2026-12-07)

The M1 Air is available for automatic routing under both Codex and Claude. No separate machine request is needed. Keep the existing worker permissions, model selection and quota checks.

Before dispatch, run `hc server status` and `hc exec --on m1air 'hostname; command -v claude node codex'`. Verify the selected tool, repository and revision. If a prerequisite is missing, route to the M5. The m1air answers only on the same local network, because the Tailscale rules give it no access. Do not change those rules. Use Herdr sessions for authorized remote Claude workers.

## One folder for each job (owner, 2026-12-26)

The m1air has no external disk. A job leaves only simulators, which later jobs use again, and its lines in the shared settings and history files of the tools.

- Start each job with `ssh m1air '~/.claude/skills/worker-routing/m1-job.sh new <worker> [<repo> <ref>]'`. It prints `<job>`, which is `/Users/Juan/Projects/m1-jobs/<worker>`. With a repo, the code is in `<job>/wt` on the branch `m1/<worker>`. Use only small letters, digits and `-` in `<worker>`.
- Put the brief, clips, log and report in `<job>`. The commands below load `<job>/env`, which keeps temporary files and the npm and Gradle caches in `<job>`.
- Say in each brief: "Write files only in this job's folder. Give xcodebuild `-derivedDataPath $TMPDIR/DerivedData`. Use a simulator that exists. Shut it down when you finish."
- End each job, also one that failed: push its branch, read its report and its ktok, close its session, copy each file you must keep to this Mac, then run `ssh m1air '~/.claude/skills/worker-routing/m1-job.sh end <worker>'`. It also deletes the session records that Claude and agy keep of the job. Exit 3 means that work is not on the remote and nothing was removed. For a `LEFT` line, remove what it names. Push it, or ask the owner before you discard it.
- `new` also removes each job that had no file change for 24 hours. It prints `KEPT` for one with work that is not on the remote. Tell the owner about it.

## Run a worker

- Check that `hc exec --on m1air 'command -v claude node'` prints both paths. If one is missing, check `hc exec --on m1air 'hc server status'`. If it shows `"live":0`, restart Herdr with `ssh m1air 'zsh -lc "hc server stop; hc server start"'` to restore its login PATH. If there are live terminals, tell the owner. A restart ends those sessions.
- For Astra, `ssh m1air 'zsh -lc "command -v codex"'` must print a path. The Astra command uses this shell.
- Paths there start with `/Users/Juan`; the JJ clone is `/Users/Juan/Projects/jj` and the SKC clone is `/Users/Juan/Projects/source`. Fetch there with `hc exec --on m1air 'git -C <repo> fetch origin'` before `m1-job.sh new`.
- Start: `hc run --bg --no-notify --no-parent --on m1air --name <worker> --cwd <job>/wt zsh -lc '. <job>/env && exec claude --model <claude-sonnet-5-6|claude-opus-5-6> --effort <effort>'`. Address the worker as `m1air/<worker>`. A terminal here cannot parent an m1air worker, and `hc wait --children` does not reach the m1air.
- `hc wait m1air/<worker> --timeout 60` until it is `idle`. Close a start dialog with `hc keys m1air/<worker> esc`. Before each later `hc send`, `hc read m1air/<worker>`: a menu can stay open after a turn while it reports `done`.
- `hc send m1air/<worker> "<task>"`, the brief ending with "Write your final report to <job>/report.md."
- Wait with `hc wait m1air/<worker> --timeout 540` in a foreground Bash call with the Bash `timeout` set to 600000, repeated while it is `working`. `blocked`: `hc read m1air/<worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree.
- Read the reply with `hc file read --on m1air <job>/report.md`. At the end, `hc kill m1air/<worker>` and `hc rm m1air/<worker>`, then end the job.
- For Astra, follow these steps.
  1. For a media check, put only the clip and its sound files in `<job>/clip`. For a build, in step 2 use `<job>/wt` in place of `<job>/clip` and `--sandbox workspace-write -c sandbox_workspace_write.network_access=true` in place of `--sandbox read-only --skip-git-repo-check`, and leave out `MEDIA_CHECK=1`. Write the brief to a file here. Copy it to the m1air with `scp <brief file> m1air:<job>/brief.md`.
  2. Start this Bash call here in the background. With `-tt`, stopping the call here also stops the run on the m1air.

     ```bash
     ssh -tt m1air "zsh -lc 'test -s <job>/brief.md && . <job>/env && cd <job>/clip && MEDIA_CHECK=1 ~/.claude/skills/worker-routing/run-external.sh <job>/log 30 codex exec --ephemeral -m gpt-6.3-astra -c model_reasoning_effort=<effort> --sandbox read-only --skip-git-repo-check -C <job>/clip -o <job>/report.md --json -- \"\$(cat <job>/brief.md)\"'"
     ```

  3. When the call ends, read the report with `ssh m1air 'cat <job>/report.md'`. Astra ktok is the sum of `input_tokens` and `output_tokens` over the `turn.completed` events in the log, in thousands: `grep` only those lines.
- For Helium or Neon, run `run-neon.py` on the m1air, because it uses the Herdr there. It closes agy at the end. Never start agy there with `hc run`.
  1. Copy the brief with `scp <brief file> m1air:<job>/brief.md`.
  2. Start this Bash call here in the background. It prints the report.

     ```bash
     ssh m1air "zsh -lc '~/.claude/skills/worker-routing/run-neon.py <job>/wt <job>/brief.md <job>/report.md <neon-medium|neon-high|helium-high>'"
     ```

  3. On exit 2, follow the message it prints, with `m1air/<name>` in place of `<name>` in each `hc` command, then run the call again.
- PR reviews stay here as `merge-reviewer`.
- Bring the code back: push the worker's branch from the m1air with `hc exec --on m1air 'git -C <job>/wt push origin HEAD:refs/heads/<branch>'`, then fetch it here and check it as usual.
- For Claude workers on the m1air, say in the note that ktok is unknown. Get Astra ktok from its log.
