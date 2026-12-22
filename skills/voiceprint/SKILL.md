---
name: voiceprint
description: Makes drafts sound like the person who sends them. Measures how they write from messages they already sent, gives you a short card to follow and checks each draft. Use it first, before you ask for details, when asked to write or reply "in my voice", "like me", "pakai gaya gue", told "this sounds like AI", or given writing rules to keep such as no emoji. Not for detecting AI text or for the voice of someone who did not agree.
---

# voiceprint

Measure the writer, do not guess. `SKILL_DIR` is the folder that holds this SKILL.md. Python 3.9+, no model is called.

## Fast path

1. Once per person. Ask before reading private messages from a new place.

```bash
python SKILL_DIR/scripts/voiceprint.py quick            # prompts typed to Claude Code or Codex
python SKILL_DIR/scripts/voiceprint.py quick PATH       # an export: file, folder, zip, git repo
```

No PATH reads only Claude Code and Codex history. Messages to people are a better source: give a PATH when there is one. If it lists senders and exits 2, ask which one is the user and run the command it prints.

2. For each message, do this in one go:

```bash
python SKILL_DIR/scripts/voiceprint.py brief "what the message says"
```

Write the draft to `draft.txt` from the brief: copy the voice of its real messages, not their facts. Then:

```bash
python SKILL_DIR/scripts/voiceprint.py check draft.txt --fix
```

`--fix` prints the fixed draft on stdout (the file is not changed) and the verdict on stderr. If it still says `FIX`, rewrite the named lines and check once more. A line marked `(maybe)` is a hint: it does not fail the draft, change it only if you agree.

Exit codes: 0 done or pass, 1 error or the draft needs a fix, 2 more is needed (no profile, under 30 messages, which sender, nothing to check).

## What you get

`brief` prints a short card, this message's length limit and the closest real messages:

```text
Length: half are under 49 characters, 3 in 4 under 95.
Always: start with a small letter (100%), no full stop at the end (100%).
Never or almost never: bullet lists, bold, headings, em-dash, emoji, a greeting first, a sign-off.
This one: keep it under 95 characters (3 in 4 of theirs are).
- ok so the export is fixed, give it a poke when you can
```

`check` prints `PASS` or `FIX`, a score and one line per problem:

```text
FIX  score 19/100 (their own messages land near 80)
line 1: delete "Hi there,": no greeting (they do it in 0 of 124 messages)
```

The score compares with THIS person's messages. It is not an AI detector.

## Other jobs

| Job | Command (after `voiceprint.py`) |
| :-- | :-- |
| See it work, no data | `demo` or `demo --lang id` |
| Add another source | `learn PATH` |
| Check several drafts, one per line | `check drafts.txt --jsonl` |
| Print the card again, or for another tool | `card`, `card --for agents` (also `chatgpt`, `gemini`, `cursor`) |
| Add a rule the person states | `rules add "never use emoji"` |
| Write rules from their messages | `rules --kit` |
| A second voice | add `--as NAME` to `quick` and later commands |
| Delete a profile | `forget me --yes` (only when asked) |

## Never break

- Never build or use a voice of somebody who did not agree to it.
- Never use the score to judge another person's text.
- A pass is not permission to send. Sending needs the person's own yes.
- Never add typos, facts or promises to sound more like them.
- The profile holds private messages. Do not open, copy or commit its files; use the commands.
- `--raw` turns masking off: only when the person asks.
- Do not pass drafts an AI wrote as the person's messages. Set them aside with `quick PATH --exclude-scan DRAFT_FOLDER`.

## Read only when needed

- [references/sources.md](references/sources.md): read only when you need to get an export out of an app.
- [references/commands.md](references/commands.md): read only for a flag not shown here, or a 1.0 command.
- [references/method.md](references/method.md): read only when asked how a number or the score is made.
