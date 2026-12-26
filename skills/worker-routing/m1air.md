# Workers on the m1air (owner, 2026-12-07)

**Offline until further notice (owner, 2026-12-14).** Run all work on this Mac until the owner says the m1air is back.

When the owner asks to use the m1 or m1air, run Claude workers there as Herdr sessions in place of Agent-tool subagents (tested 2026-12-07). Before each dispatch, `hc server status` must exit 0.

- Check that `hc exec --on m1air 'command -v claude node'` prints both paths. If one is missing, check `hc exec --on m1air 'hc server status'`. If it shows `"live":0`, restart Herdr with `ssh m1air 'zsh -lc "hc server stop; hc server start"'` to restore its login PATH. If there are live terminals, tell the owner. A restart ends those sessions.
- For Sol or Astra, `ssh m1air 'zsh -lc "command -v codex"'` must print a path. Their command uses this shell.
- Paths there start with `/Users/Juan`; the SKC clone is `/Users/Juan/Projects/source`. Make the worktree there with `hc exec --on m1air '<git command>'`.
- Start: `hc run --bg --no-notify --no-parent --on m1air --name <worker> --cwd <worktree> claude --model <claude-sonnet-5-6|claude-opus-5-6> --effort <effort>`. Address the worker as `m1air/<worker>`. A terminal here cannot parent an m1air worker, and `hc wait --children` does not reach the m1air.
- `hc wait m1air/<worker> --timeout 60` until it is `idle`. Close a start dialog with `hc keys m1air/<worker> esc`. Before each later `hc send`, `hc read m1air/<worker>`: a menu can stay open after a turn while it reports `done`.
- `hc send m1air/<worker> "<task>"`, the brief ending with "Write your final report to /Users/Juan/Projects/worker-replies/<worker>.md." Make the folder with `hc exec --on m1air 'mkdir -p /Users/Juan/Projects/worker-replies'`.
- Wait with `hc wait m1air/<worker> --timeout 540` in a foreground Bash call with the Bash `timeout` set to 600000, repeated while it is `working`. `blocked`: `hc read m1air/<worker>` and answer the dialog. Approve a command only when the task needs it and it stays in the worktree.
- Read the reply with `hc file read --on m1air <path>`. At the end, `hc kill m1air/<worker>` and `hc rm m1air/<worker>`.
- For Sol or Astra, follow these steps. For Sol, use `gpt-6.2-sol` as the model in step 2.
  1. For a media check, put only the clip and its sound files in a folder on the m1air. For a build, make a worktree there, and in step 2 use it in place of `<clip folder>` and `--sandbox workspace-write -c sandbox_workspace_write.network_access=true` in place of `--sandbox read-only --skip-git-repo-check`. Write the brief to a file here. Copy it to the m1air with `scp <brief file> m1air:/Volumes/ExternalSSD/claude-work/<worker>-brief.md`.
  2. Start this Bash call here in the background. With `-tt`, stopping the call here also stops the run on the m1air.

     ```bash
     ssh -tt m1air "zsh -lc 'test -s /Volumes/ExternalSSD/claude-work/<worker>-brief.md && cd <clip folder> && ~/.claude/skills/worker-routing/run-external.sh /Volumes/ExternalSSD/claude-work/<worker>.log 30 codex exec -m gpt-6.3-astra -c model_reasoning_effort=<effort> --sandbox read-only --skip-git-repo-check -C <clip folder> -o /Volumes/ExternalSSD/claude-work/<worker>.final.md --json -- \"\$(cat /Volumes/ExternalSSD/claude-work/<worker>-brief.md)\"'"
     ```

  3. When the call ends, read the report with `ssh m1air 'cat /Volumes/ExternalSSD/claude-work/<worker>.final.md'`. Sol or Astra ktok is the sum of `input_tokens` and `output_tokens` over the `turn.completed` events in the log, in thousands: `grep` only those lines.
- For Helium or Neon, run `run-neon.py` on the m1air, because it uses the Herdr there. It closes agy at the end. Never start agy there with `hc run`.
  1. Make the reply folder as above. Copy the brief with `scp <brief file> m1air:/Users/Juan/Projects/worker-replies/<worker>-brief.md`.
  2. Start this Bash call here in the background. It prints the report.

     ```bash
     ssh m1air "zsh -lc '~/.claude/skills/worker-routing/run-neon.py <worktree> /Users/Juan/Projects/worker-replies/<worker>-brief.md /Users/Juan/Projects/worker-replies/<worker>.md <neon-medium|neon-high|helium-high>'"
     ```

  3. On exit 2, follow the message it prints, with `m1air/<name>` in place of `<name>` in each `hc` command, then run the call again.
- PR reviews stay here as `merge-reviewer`.
- Bring the code back: push the worker's branch from the m1air with `hc exec --on m1air 'git -C <worktree> push -u origin <branch>'`, then fetch it here and check it as usual.
- For Claude workers on the m1air, say in the note that ktok is unknown. Get Sol or Astra ktok from its log.
