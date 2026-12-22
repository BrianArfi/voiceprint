# voiceprint

**Make your AI draft messages the way you write them, and check every draft before you send it.**

For anyone who lets Claude, Codex or another agent draft chat messages and email in their name.

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Version 2.0.0](https://img.shields.io/badge/version-2.0.0-green.svg)](CHANGELOG.md)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#60-second-start)

![An agent reads 124 messages that a made-up writer, Nia, already sent, and notes that they are short, start with a small letter and have no greeting or sign-off. The request "tell the team the export is late" then ends in one short draft in that voice: the export slips to tomorrow morning, sorry, that one is on me.](docs/hero.gif)

## The problem

Nia is a made-up writer. Half of Nia's messages are under 49 characters, every one starts with a small letter, and none has a greeting or a sign-off. Nia asks an assistant to say that the export is late. The draft comes back like this:

> Hi there,
>
> I hope this email finds you well. The export slips to tomorrow morning ... sorry, that one is on me.
>
> Please let me know if you have any questions.
>
> Best regards

Only one sentence of it is something Nia would say. "Write like me" does not fix this, because nobody can describe how they write. So the model guesses.

**voiceprint does not guess.** It measures how one person really writes from messages they already sent, gives an agent a short card to follow, and holds every draft to it before it is sent. No model is called and nothing is sent anywhere, except the live Slack search with your own token, when you ask for it.

## Install

<!-- install:start -->
```text
Claude Code                   claude plugin install voiceprint --marketplace BrianArfi/voiceprint
Codex, Cursor and 40+ agents  npx skills add BrianArfi/voiceprint
claude.ai                     download voiceprint.zip from https://github.com/BrianArfi/voiceprint/releases/latest and upload it at claude.ai/customize/skills
```
<!-- install:end -->

Then say:

- "Learn how I write from this WhatsApp export."
- "Reply that the export moves to tomorrow. Write it like me."
- "This draft sounds like AI. Make it sound like me."

Your agent runs `quick` once. Then, for each message, it runs `brief "SUBJECT"`, writes the draft, runs `check FILE --fix` and uses the fixed text.

## 60 second start

Nothing to install besides Python 3.9 or newer. `demo` uses made-up writers. It does not read or save anything of yours.

```bash
git clone https://github.com/BrianArfi/voiceprint
cd voiceprint
python skills/voiceprint/scripts/voiceprint.py demo
python skills/voiceprint/scripts/voiceprint.py demo --lang id
```

The end of what `demo` prints:

```text
CHECK
FIX  score 19/100 (their own messages land near 80)
line 1: delete "Hi there,": no greeting (they do it in 0 of 124 messages)
line 7: delete "Best regards": no sign-off (they do it in 0 of 124 messages)
line 3: (maybe) delete "I hope this email finds you well.": assistant opener, not theirs
line 5: (maybe) delete "Please let me know if you have any questions.": assistant closer, not theirs
line 5: (maybe) words they do not use: "know", "hope", "there"
line 3: replace the dash with a comma or full stop (they do it in 0 of 124 messages)

AFTER check --fix, score 69
the export slips to tomorrow morning, sorry, that one is on me
```

The Indonesian writer, Dimas, goes from 13 to 86: `laporannya mundur ke besok pagi, maaf ya, salahku`.

Then your own:

```bash
python skills/voiceprint/scripts/voiceprint.py quick path/to/export   # once
python skills/voiceprint/scripts/voiceprint.py brief "the report is late"
python skills/voiceprint/scripts/voiceprint.py check draft.txt --fix
```

`check --fix` prints the fixed text and leaves your file as it is. Save the output if you want it in a file.

## What you can do

`voiceprint.py` means `python skills/voiceprint/scripts/voiceprint.py`.

| You want to | Type |
| :-- | :-- |
| Learn from your Claude Code and Codex prompts | `voiceprint.py quick` |
| Learn from a chat export, mail or your own posts | `voiceprint.py quick PATH` |
| Add a second source later | `voiceprint.py learn PATH` |
| Prepare one message | `voiceprint.py brief "the report is late"` |
| Check and clean a draft | `voiceprint.py check draft.txt --fix` |
| Check many drafts, one per line | `voiceprint.py check drafts.txt --jsonl` |
| State a rule that beats the numbers | `voiceprint.py rules add "never use emoji"` |
| Give the card to another tool | `voiceprint.py card --for chatgpt` |
| See how your writing changed | `voiceprint.py diff --months 3` |
| Keep a second voice for work mail | `voiceprint.py quick PATH --as work` |
| Delete a profile | `voiceprint.py forget me --yes` |

Where to get an export from each app: [sources](skills/voiceprint/references/sources.md). Every flag: [commands](skills/voiceprint/references/commands.md).

![A terminal runs voiceprint.py demo. The assistant draft with a greeting and a sign-off scores 19 out of 100 and gets a list of lines to fix. After check --fix it is one short lowercase line that scores 69.](docs/demo.gif)

<sub>Real output of `demo`, shortened.</sub>

## Measured

What an agent reads before it writes one message, in estimated tokens (characters / 4). Made-up writers with 300 messages each, the same messages for both versions:

| Writer | 1.0, `voice.md` | 2.0.0, `brief` |
| :-- | --: | --: |
| Short lines, no capitals | 1,468 | 256 |
| Full sentences and greetings | 1,814 | 342 |
| Long, wandering sentences | 1,500 | 472 |

Repeat it with `python tests/bench_tokens.py`. On a real profile of 963 messages the brief is about 460 tokens; `quick` took 3.7 s, `check` 0.2 s and `brief` 0.24 s.

The score, tested on one real person who writes mostly casual Indonesian. It learned from the older 70% of 1,660 typed messages and was tested on the newer 492 (23 December 2026):

| Text | Flagged, with the shipped comparison text | Flagged, with their own assistant history added |
| :-- | --: | --: |
| Their own new messages (lower is better) | 5 of 492 (1.0%) | 6 of 492 (1.2%) |
| Assistant text from their own history | 595 of 600 (99.2%) | 599 of 600 (99.8%) |
| AI drafts it never saw | 200 of 200 | 200 of 200 |

Cut at five other dates, 0.9% to 2.5% of their own messages are flagged.

This is one person, the AI drafts were made for this test, and one setting was chosen on these same messages, so expect a few more false alarms on yours. Their messages are private, so you cannot repeat this table. With five made-up writers in the tests, none of their own new messages is flagged and 100% of the AI drafts are. You can repeat that part: `python -m pytest -q tests/test_writers.py`.

A weak spot: a language you hardly ever write. A made-up writer with 380 Indonesian messages and 24 English ones got 6 of 24 new English messages flagged.

## How it works

1. **Read what was really sent.** `quick` takes your messages and sets aside code, pasted blocks, templates and anything that looks like a secret.
2. **Measure.** Length, greetings, sign-offs, punctuation, capitals, words and phrases. A score model learns your messages against assistant text.
3. **Brief.** For each message the agent gets the card, a length limit and your closest real messages.
4. **Check.** The draft is held to the numbers and your rules. Sure problems fail it, weaker hints are marked `(maybe)`. `--fix` only makes changes that cannot change the meaning.

More: [method](skills/voiceprint/references/method.md).

## What it runs, sends and keeps

- **Reads:** the files you give it. With no path, the history of Claude Code and Codex on your computer.
- **Runs:** Python scripts, standard library only. `git` only when you give it a repository.
- **Sends:** nothing. The one exception is the live Slack search (`quick slack`), which asks `slack.com` for your own messages with your token.
- **Your agent sees:** the card and a few real messages from `brief`. They go to the model your agent uses. Names of senders, phone numbers and links are masked in them, unless you pass `--raw`.
- **Keeps:** one folder per profile in `~/.voiceprint`. It holds your messages, **and messages of other people from the same chats**, kept to compare with yours. The saved messages are not masked. Do not share or commit this folder.
- **Delete:** `voiceprint.py forget me --yes`.

Details: [SECURITY.md](SECURITY.md).

## Limits

- The score compares with THIS person's messages. It is not an AI detector, and not for judging other people's texts.
- Do not build the voice of somebody who did not agree.
- The score works for English and Indonesian, needs enough messages, and gives nothing for very short text. The other checks still run.
- A name that only appears inside a message, from someone who never sent one, is not masked.
- The measurement above is one person. The live Slack search has not been run on a real workspace with this version.
- A pass is not permission to send. You still read it and say yes.

## FAQ

**Does it write the message?**
No. Your agent writes it. voiceprint gives it the facts to write from and checks the result.

**Can it tell whether a person or an AI wrote a text?**
No. It only says how close a text is to one person's own messages.

**Do I need an API key?**
No. No model is called.

**How many messages does it need?**
At least 30. The score needs more, and says so when it is off.

**Can I use my prompts to coding agents?**
Yes, `quick` with no path reads them. Messages you sent to people are a better source, so give a path when you have one.

## Coming from 1.0

`ingest`, `analyze`, `render` and `check --profile` still work with their flags. New work uses `quick`, `brief` and `check`. See the [CHANGELOG](CHANGELOG.md).

## Related skills

- [deck-visuals](https://github.com/BrianArfi/deck-visuals): write a short text file (74 lines for nine slides), get a deck that shows ideas as pictures
- [ai-prototype-kit](https://github.com/BrianArfi/ai-prototype-kit): describe screens in plain text, get a clickable prototype or a page to share
- [artifact-comments](https://github.com/BrianArfi/artifact-comments): pin comments to the exact spot on any HTML page
- [animated-readme](https://github.com/BrianArfi/animated-readme): a README people get in ten seconds, with GIFs rendered from HTML
- [gdoc-surgical](https://github.com/BrianArfi/gdoc-surgical): edit a live Google Doc without wiping other people's edits
- [id-voice-gate](https://github.com/BrianArfi/id-voice-gate): catch AI Indonesian that reads like a translation

All seven: https://github.com/BrianArfi/skills

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
