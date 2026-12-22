# Commands

`python SKILL_DIR/scripts/voiceprint.py COMMAND --help` lists every flag. `--home DIR` or `VOICEPRINT_HOME` changes where profiles are kept (default `~/.voiceprint`). `--as NAME` picks a profile (default `me`).

| Command | What it does |
| :-- | :-- |
| `quick [PATH...]` | read, clean, measure, save, print the card |
| `learn [PATH...]` | add a source to a profile, without duplicates |
| `brief "SUBJECT" [--channel C]` | the card and the nearest real messages for one message |
| `check [FILE...]` | hold drafts against the voice: also `--text`, `--jsonl` (one draft per line, plain words or `{"text": "..."}`), `--fix`, `--diff`, `--channel`, `--max-chars N`, `--all`, `--json` |
| `card [--full] [--for TOOL] [--channel C]` | print the voice card |
| `rules add "RULE"`, `rules list`, `rules remove N` | rules the person states; they beat the numbers, at most 20 |
| `rules --kit`, `rules --rules-from FILE` | samples and questions to write rules from; read a list such as a style guide |
| `samples [--like TEXT] [--channel C] [-n 8]` | real messages, varied or nearest |
| `diff`, `diff --date 2025-09-01`, `diff --months 3`, `diff A B` | what changed over time, or between two profiles |
| `profiles` | list the saved profiles |
| `forget NAME --yes` | delete a profile |
| `demo [--lang en\|id]` | the whole flow on a made-up writer |
| `--version`, `--changelog` | version and changelog |

`check --fix` only makes changes that cannot change the meaning: it cuts filler sentences, a greeting or a sign-off the person never uses, and marks such as em-dashes or a final full stop. It does not touch code, links, addresses, quoted text or digits.

## 1.0 commands

They still work with their flags, and write `corpus.json`, `profile.json`, `voice.md` and `voice_prompt.txt` in the folder you name.

```bash
python SKILL_DIR/scripts/voiceprint.py ingest --source jsonl --path sent.jsonl --out corpus.json
python SKILL_DIR/scripts/voiceprint.py analyze corpus.json --out profile.json
python SKILL_DIR/scripts/voiceprint.py render profile.json --out-dir ./voice --name "Sam"
python SKILL_DIR/scripts/voiceprint.py check --profile profile.json --file draft.md
```

Those files hold private messages and land in the current folder: keep them out of git. New work should use `quick`.
