# Changelog

All notable changes to voiceprint are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

`python scripts/voiceprint.py --changelog` lists the versions below;
`--changelog full` prints this file.

## [2.0.0] - 2026-12-22

### Added
- `quick`: reads, cleans, measures and saves a profile in one step, then prints a short voice card. It reads Claude Code and Codex history (without the text that apps put into a prompt), chat exports, mail, git commits and your own files.
- `brief "SUBJECT"`: the card, the length limit and the closest real messages for one message.
- A score that compares a draft with this person's messages. It is not an AI detector.
- `check --fix`, `--diff`, `--jsonl`, `--channel`, `--max-chars` and `--json`.
- `card`, `rules`, `samples`, `diff`, `learn`, `profiles`, `forget` and `demo` (English and Indonesian).
- `--version` prints the version, and `--changelog` prints this changelog.
- Plugin manifests, evals and repository tests.

### Changed
- The skill moved to `skills/voiceprint/`. `scripts/voiceprint.py` stays at the root as a forwarder.
- New work: use `quick`, `brief` and `check` instead of `ingest`, `analyze`, `render`. The old commands keep their flags.
- `check` now fails a draft only on sure things. Weaker hints are marked `(maybe)` and do not fail it. `check --profile` behaves as in 1.0.
- A profile is private files in `~/.voiceprint`, not files in the current folder. `--keep-automated` keeps prompts that scripts typed, which are now set aside.
- A contrast file can be `.jsonl`, so a piece can hold line breaks. The card is at most 450 tokens and the brief at most 650.
- A profile made by an unreleased 2.0 build needs `quick` or `learn` again to get its score.
- The licence is Apache-2.0 (1.0 was MIT).

### Fixed
- The scan for AI-drafted messages needed `grep`. Without it, nothing was found and no drafted message was set aside, with no error. It now reads the files itself.
- A draft that is nearer to the person's messages than to assistant text no longer fails on the score.
- A missing Slack token now says what to set.

## [1.0.0] - 2026-09-21
<!-- source: git commit f53eb12 "voiceprint: measure how you actually write, then hold drafts to it" (2026-09-21 20:14 +0700), the initial and only commit. No git tag or GitHub release exists; 1.0.0 labels this first public cut. -->

### Added
- `ingest`: pulls your own sent messages from live Slack, a Slack workspace export, a WhatsApp chat export, JSONL or plain text into a corpus.
- `--exclude-scan`: drops messages an AI drafted for you before anything is counted.
- `analyze`: measures length distribution, structural habits, sentence-ending words by lift, openers and repeated phrases, and warns when the recent half of the corpus looks different.
- `render`: writes `voice.md` and `voice_prompt.txt`.
- `check`: holds a draft against the profile and exits 1 on a draft that is too long, a habit you do not have, or assistant filler.
- Standard library only. `SKILL.md` for agent harnesses, regression tests in `tests/test_voiceprint.py`, MIT license.

[2.0.0]: https://github.com/BrianArfi/voiceprint/compare/f53eb12...v2.0.0
[1.0.0]: https://github.com/BrianArfi/voiceprint/commit/f53eb12
