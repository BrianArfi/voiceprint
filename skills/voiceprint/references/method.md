# How it measures

## Cleaning

Before counting, it sets aside: text that starts with `<`, code blocks, lines that are only a link, path or slash command, pasted blocks over 1,200 characters in chat sources, templates sent three times or more, text that an app put into a prompt (blocks like `[some-tag] ... [/some-tag]`, handoffs, notes from other chats), anything that looks like a secret (the whole message is dropped), and long machine-looking messages from a person who almost never writes that way (`--keep-suspects` keeps them).

## The card

Only lines the data supports: length, habits with their share, words and phrases they use more than others, openers, languages, and a few real messages. Under 30 messages it states no habits and `check` will not judge. The card is at most 450 tokens, the brief at most 650 (characters / 4, or / 3 for mostly Indonesian).

## The check

Two kinds of remark. A sure one fails the draft (for example a habit they have in at most 1 message in 100, over 60 messages or more, or a stated rule). The others are marked `(maybe)`.

## The score

A small logistic model per contrast, over word choice and 15 writing habits. It learns the person's messages against made-up assistant text that ships with the skill (English and Indonesian, in the mix this person writes, so that a language they seldom use is not taken for an assistant), and also against the assistant's own replies when the source has them. The lower score wins. It is out of 100 and only means "close to this person's messages" or "not". Very short text gets no score. In another main language with no assistant replies in the source there is no score, and the other checks still run.

It is not an AI detector. A person can write stiffly, and a model can imitate someone well.

## Masking

`brief`, `samples`, `card` and the rules kit mask links, email addresses, phone numbers, long numbers and the sender names found in the export. A name that only appears inside a message can stay. The saved `corpus.jsonl` is not masked.
