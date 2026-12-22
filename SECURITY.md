# Security

## What the scripts can touch

- **Network:** none, except when you ask for your own Slack messages (`quick slack` with your
  own `SLACK_USER_TOKEN`, or `ingest --source slack`). Then the script calls `slack.com` only.
  There is no server of this project, no telemetry, and no model is called.
- **What it reads:** the files and folders you give it. With no path, `quick` reads the
  history of Claude Code and Codex on your computer.
- **What it saves:** profiles in `~/.voiceprint` (or `--home`, `VOICEPRINT_HOME`). A profile holds
  private text: your messages, and messages of others from the same chats, kept for comparison.
  The saved messages are not masked. `forget NAME --yes` deletes a profile.
- **1.0 commands:** `ingest`, `analyze` and `render` write files with private messages in the
  folder you name. Keep them out of git.
- **Other programs:** `git`, only when you give it a git repository to read.

## Report a problem

Use GitHub's private report: the **Security** tab of this repository, then
**Report a vulnerability**. Please do not open a public issue, and do not attach
tokens, message exports or profile files.
