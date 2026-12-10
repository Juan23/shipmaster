Do not create, edit or delete any file: a write attempt ends your run with no output.
Do not start other agents or CLIs: no agy, codex, claude, gemini or opencode.
Never use `find -exec`: list the files first, or use `rg`.
Never write the words pkill, killall or kill in a command.
Never put commands in parentheses. Never use `node -e`, `python -c` or any inline script. Keep each command on one line.
Run only these commands, by name, never by full path: git, rg, grep, sed, cat, head, tail, ls, wc. Do not run bash, sh or the code under review.
