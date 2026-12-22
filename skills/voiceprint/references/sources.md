# Sources

The source is detected from the file names and the first bytes. No flag is needed. Run `quick PATH` the first time, `learn PATH` to add more. `python SKILL_DIR/scripts/voiceprint.py quick --help` shows the flags.

| Source | How to get it | Give as PATH |
| :-- | :-- | :-- |
| Claude Code | nothing to do | none (reads `~/.claude/projects`, or `CLAUDE_CONFIG_DIR`) |
| Codex | nothing to do | none (reads `~/.codex/sessions`, or `CODEX_HOME`) |
| Claude.ai, ChatGPT | export your data in settings | the zip or `conversations.json` |
| Slack export | a workspace export | the zip or folder; `--me "Your Name"` |
| Slack live search | a user token (`xoxp-`) in `SLACK_USER_TOKEN` | the word `slack` |
| WhatsApp | open a chat, Export chat, without media | the `.txt` or `.zip`, or a folder of them |
| Telegram Desktop | Export chat history, JSON | `result.json` |
| Discord | request your data package | the zip or `messages` folder |
| Instagram, Messenger | download your information, JSON | the zip or folder with `message_1.json` |
| Email | mbox or `.eml` files | the file or folder; `--me you@example.com` |
| LinkedIn | get a copy of your data | `messages.csv` or `Shares.csv` |
| X | download your archive | the zip or folder |
| Git commit messages | a local repository | the repository folder |
| Plain text | your own posts or messages | `.txt`, `.md`, `.jsonl` (`{"text": ...}`), `.csv` with a `text` column |

In a `.txt` file a blank line separates two messages.

## Which sender is you

In an export with several people, the tool picks the one sender who is in every chat, when there are two chats or more. Otherwise it lists the senders and exits 2. Run it again with `--me "Name"`, written exactly as in the export.

## Limits

Claude Code and Codex: the newest files first, at most 3,000 of your messages, 15 seconds each (up to 60 while fewer than 300 of your messages are found). Text that an app put into a prompt is cut off: `[some-tag] ... [/some-tag]` blocks, handoffs, notes from other chats. Prompts typed by scripts are set aside (`--keep-automated` keeps them).

The live Slack search is the only network call. It asks `slack.com` for your own messages (`from:<@you>`), at most 15 pages of 100.

`--exclude-scan DIR` drops messages whose first words are found in a file under `DIR` (drafts an AI wrote for you).
