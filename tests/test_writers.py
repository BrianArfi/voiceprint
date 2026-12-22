# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Five made-up writers. Each profile must put its own held-out texts above the others'."""
import json
import os
import random
from collections import Counter

from test_score_card import auc
from vplib import score

THINGS = ('cache header invoice banner form login footer menu search signup report build server ticket '
          'button chart filter table upload queue export layout').split()

# Each writer: openings, middles, endings, joiner. They differ in length, punctuation, words and line breaks.
WRITERS = {
    'terse': (['', '', 'hmm ', 'ok ', 'btw '],
              ['{a} is done', '{a} broke again', 'checking the {a}', 'is {a} live?', 'can you poke the {a}',
               '{a} looks off', 'gonna test {a} now'],
              ['', ' ya', ' lol', ' rn', ' pls'], ' '),
    'formal': (['Good morning. ', 'Dear team, ', 'For your information, ', 'Following our meeting, ', ''],
               ['The {a} has been reviewed and approved.', 'Could you please send me the {a} figures?',
                'I will prepare the {a} summary by Friday.', 'We should discuss the {a} before proceeding.',
                'The revised {a} is attached for your consideration.'],
               [' Kind regards.', ' Thank you in advance.', ' Please advise.', ''], ' '),
    'loud': (['OMG ', 'Yesss ', 'Heyyy ', 'Woohoo ', ''],
             ['the {a} is SO good now!!', 'we totally shipped the {a}!', 'who broke my lovely {a}??',
              'the {a} team rocks!!!', 'I need coffee before touching the {a}!'],
             [' \U0001F389', ' \U0001F602\U0001F602', ' <3', ' :D', ''], ' '),
    'lists': (['Update:', 'Status today:', 'Notes:', 'Where we are:'],
              ['- {a}: done\n- {b}: blocked', '- {a} / waiting on review\n- {b} / next',
               '- fix {a}\n- ship {b}\n- close the ticket', '- {a}: 2 bugs left\n- {b}: fine'],
              ['\nNext: {a}.', '\nETA Friday.', '', '\nNo blockers.'], '\n'),
    'rambling': (['so I was looking at the {a} this morning and ', 'honestly, I think ',
                  'just a thought, but maybe ', 'not sure if this makes sense, though '],
                 ['the way we handle the {a} is kind of weird, because the {b} depends on it',
                  'we could probably move the {a} next to the {b}, which would save everyone some clicking',
                  'the {a} works fine until somebody opens the {b}, and then it all gets a bit strange'],
                 ['... what do you think?', '... happy to be wrong here.', ', but I might be missing something.',
                  '... anyway, no rush at all.'], ''),
}

ASSISTANT = [
    'I hope you are doing well. I wanted to share a brief update regarding the {a}.',
    'Thank you for reaching out. I would be happy to assist you with the {a}.',
    'Please let me know if you have any questions about the {a} or the {b}.',
    'Great question! There are several factors to consider when evaluating the {a}.',
    'Certainly. Here is an overview of the current status of the {a}.',
    'I am writing to follow up on our previous discussion about the {a}.',
    'Additionally, it is important to ensure that the {b} remains aligned with expectations.',
    'We appreciate your patience while we work to resolve the issue with the {a}.',
]


def write(name, n, seed):
    r = random.Random(seed)
    openings, middles, endings, join = WRITERS[name]
    out = []
    for _ in range(n):
        words = {'a': r.choice(THINGS), 'b': r.choice(THINGS)}
        parts = [r.choice(openings), r.choice(middles), r.choice(endings)]
        text = join.join(p for p in parts if p) if join == '\n' else ''.join(parts)
        out.append(text.format(**words).strip())
    return out


def test_each_of_five_writers_is_told_apart():
    assistant = [p.format(a=a, b=b) for p in ASSISTANT for a, b in zip(THINGS[:10], THINGS[10:20])]
    texts = {name: write(name, 220, i) for i, name in enumerate(WRITERS)}
    against_writers, against_assistant = [], []
    for name, own in texts.items():
        model, off = score.train(own[:150])
        assert off is None, (name, off)
        mine = [score.score(model, t) for t in own[150:]]
        mine = [v for v in mine if v is not None]
        assert len(mine) >= 50, name
        for other, theirs in texts.items():
            if other != name:
                values = [v for v in (score.score(model, t) for t in theirs[150:]) if v is not None]
                against_writers.append(auc(mine, values))
                assert against_writers[-1] > 0.75, (name, other, against_writers[-1])
        against_assistant.append(auc(mine, [score.score(model, t) for t in assistant]))
    assert sum(against_writers) / len(against_writers) > 0.9, against_writers
    assert sum(against_assistant) / len(against_assistant) > 0.9, against_assistant
    print('writers %.3f (lowest %.3f), assistant %.3f (lowest %.3f)' % (
        sum(against_writers) / len(against_writers), min(against_writers),
        sum(against_assistant) / len(against_assistant), min(against_assistant)))


SAID = ['the {a} is done', 'i checked the {a} and the {b}', 'can you look at the {a}', 'the {a} will be late',
        'we need to talk about the {b}', 'i will send the {a} tomorrow', 'the {b} is still broken']
STYLES = {
    'lower': lambda s: s,
    'proper': lambda s: s[0].upper() + s[1:] + '.',
    'loud': lambda s: s[0].upper() + s[1:] + '!!',
    'greeter': lambda s: 'Hi all,\n\n' + s + '\n\nthanks',
    'dashed': lambda s: s.replace(' the ', ' \u2014 the ', 1) + ' ...',
}


def test_same_words_different_habits():
    texts = {}
    for i, (name, style) in enumerate(STYLES.items()):
        r = random.Random(i)
        texts[name] = [style(r.choice(SAID).format(a=r.choice(THINGS), b=r.choice(THINGS))) for _ in range(220)]
    results = []
    for name, own in texts.items():
        model, off = score.train(own[:150])
        assert off is None, (name, off)
        mine = [score.score(model, t) for t in own[150:]]
        results += [auc(mine, [score.score(model, t) for t in other[150:]])
                    for n, other in texts.items() if n != name]
    print('same words: %.3f (lowest %.3f)' % (sum(results) / len(results), min(results)))
    assert sum(results) / len(results) > 0.9, results


def test_flag_rates_on_unseen_drafts():
    """Own held-out messages stay unflagged, AI drafts on other subjects do not."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'ai-drafts-test.json')
    with open(path, encoding='utf-8') as f:
        drafts = json.load(f)
    for i, name in enumerate(WRITERS):
        texts = write(name, 600, i)
        model, off = score.train(texts[:420])
        assert off is None, (name, off)

        def flagged(items):
            values = [(t, score.score(model, t)) for t in items]
            values = [(t, v) for t, v in values if v is not None]
            return 100.0 * sum(score.verdict(model, t, v) == 'fail' for t, v in values) / len(values)

        own = flagged(texts[420:])
        rates = {lang: flagged([d['text'] for d in drafts if d['lang'] == lang]) for lang in ('English', 'Indonesian')}
        others = {other: flagged(write(other, 100, 50)) for other in WRITERS if other != name}
        print('%-8s own flagged %.0f%%, AI drafts flagged en %.0f%% id %.0f%%, other writers %s' % (
            name, own, rates['English'], rates['Indonesian'],
            ' '.join('%s %.0f%%' % (k, v) for k, v in others.items())))
        assert own <= 12, (name, own)
        assert min(rates.values()) >= 85, (name, rates)


def lines(text):
    return [p.strip() for p in text.replace('\n', '/').split('/')]


# Somebody who writes Indonesian most days and English now and then. The English to judge has other sentences than
# the English to learn from.
MOSTLY = lines("""{a} udah beres belum / coba cek {a} nya dong / {a} masih error nih / gw ganti {a} dulu ya
tolong rapiin {a} sama {b} / kenapa {a} jadi lambat gini / yang {a} biarin aja / lanjut {b} abis itu
kayaknya {a} belum ke-save deh / jangan ubah {b} dulu / ini {a} dari mana ya / eh {a} nya kok ilang
bikin {a} versi pendeknya / oke gas {a} / besok aja {b} nya / gw gak ngerti bagian {a} / lo udah tes {a} di hp?
warna {a} nya kurang pas / sip, {b} udah oke / pindahin {a} ke atas {b} / hapus aja {a} yang lama
berapa lama {a} kelar / ada yang aneh di {a} / bales dulu yang {b} / itu {a} siapa yang pegang
mau {a} yang simpel aja / cek lagi {a}, masih salah angkanya / udah, {b} segitu cukup / kirimin link {a} nya
gimana {a} kemarin / kalo {a} error lagi kabarin / ganti judul {a} / kok {a} sama {b} beda
gw lagi di jalan, {b} nanti malem / simpen dulu {a} nya / yang kedua aja {a} nya / tambahin {b} di bawah
ulang {a} dari awal / bener gak {a} nya gini / itu aja dulu""")
NOW_AND_THEN = lines("""is the menu fixed yet / make the footer smaller pls / looks off on mobile / ok ship it
did you test it / why did the build fail / can you check the login again / use the second one
add a search box on top / keep it short / no need for the banner / what is left to do / try again with the new file
the chart is empty / put the price first / do not touch the header / send me the link when done
still broken on my phone / remove the shadow / and the form too / which one is faster / go with option b
the title is too long / show me the list first""")
OTHER_ENGLISH = lines("""can you move the table up a bit / why is the queue so slow / use the old layout instead
i want it in blue / drop the filter and keep the tabs / this text is too long, cut it
merge it once the tests are green / what happened to the icons / put the button back where it was
how much does it cost per month / stop, that is the wrong folder / the numbers do not add up
write it in plain words / open the page and check / one more thing, the date is wrong / is this the latest version
split it into two files / we can do that later / fix the typo in the second line / the video has no sound
where do i find the report / leave the rest as it is / explain it to me first / ask me before you delete anything""")


def fill(patterns, n, seed):
    r = random.Random(seed)
    return [r.choice(patterns).format(a=r.choice(THINGS), b=r.choice(THINGS)) for _ in range(n)]


def test_the_language_somebody_seldom_writes(monkeypatch):
    """Their own English is flagged half as often when the shipped messages come in their mix of languages."""
    own = fill(MOSTLY, 380, 1) + NOW_AND_THEN
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'ai-drafts-test.json')
    with open(path, encoding='utf-8') as f:
        drafts = json.load(f)

    def rates():
        model, off = score.train(own)
        assert off is None, off
        out = []
        for items in (fill(MOSTLY, 100, 3), OTHER_ENGLISH, [d['text'] for d in drafts]):
            values = [(t, score.score(model, t)) for t in items]
            out.append(sum(v is not None and score.verdict(model, t, v) == 'fail' for t, v in values) / len(items))
        return out

    indonesian, english, ai = rates()
    all_of_both = score.shipped()
    monkeypatch.setattr(score, 'shipped', lambda own=(): all_of_both)
    before = rates()[1]
    print('own Indonesian %.0f%%, own English %.0f%% (%.0f%% with all of both languages), AI drafts %.0f%%' % (
        100 * indonesian, 100 * english, 100 * before, 100 * ai))
    assert indonesian <= 0.05 and ai >= 0.95
    assert english <= 0.6 * before


def test_the_shipped_messages_follow_the_mix_of_the_writer():
    def count(own):
        return Counter(r['chat'] for r in score.shipped(own))
    full = count(())
    assert count(['hola, el menu ya funciona']) == full
    mostly = count(fill(MOSTLY, 95, 1) + NOW_AND_THEN[:5])
    assert mostly['id'] == full['id'] and score.FEW <= mostly['en'] < full['en'] / 8
    both = count(fill(MOSTLY, 40, 1) + OTHER_ENGLISH)      # short Indonesian is harder to tell
    assert min(both[k] / full[k] for k in full) > 0.7
