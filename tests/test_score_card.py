# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import random

import fx
from test_cli import run
from vplib import score

THINGS = 'cache header invoice banner form login footer menu search signup report build'.split()


def sam(n, seed):
    r = random.Random(seed)
    pat = ['can you check the %s ya', 'is the %s live yet?', 'sip, %s is done', 'hmm the %s is still broken',
           'i will look at the %s later', 'ok so the %s is slow, gonna test it', 'btw the %s looks off']
    return [r.choice(pat) % r.choice(THINGS) + r.choice(['', ' today', ' ya', ' lol', ' on my side'])
            for _ in range(n)]


def vera(n, seed):
    r = random.Random(seed)
    pat = ['Good morning. The %s has been reviewed.', 'Could you please send me the %s figures?',
           'I will prepare the %s summary by Friday.', 'Thank you. The %s is approved.',
           'Regarding the %s, we should meet first.']
    return [r.choice(pat) % r.choice(THINGS) + r.choice(['', ' Kind regards.', ' Many thanks.', ' Please advise.'])
            for _ in range(n)]


def auc(a, b):
    return sum((x > y) + 0.5 * (x == y) for x in a for y in b) / float(len(a) * len(b))


def test_held_out_messages_of_two_writers():
    assistant = [r['text'] for r in score.shipped()]
    a, b = sam(200, 1), vera(200, 2)
    model, off = score.train(a[:140], assistant)
    assert off is None
    mine = [score.score(model, t) for t in a[140:]]
    assert auc(mine, [score.score(model, t) for t in b[140:]]) > 0.9
    assert model['own_median'] >= 70 and model['assistant_median'] < 20
    assert sorted(mine)[len(mine) // 2] >= 60
    assert score.train(a[:140], assistant)[0] == model           # deterministic
    assert score.train(a[:59], assistant)[0] is None


def test_card_and_brief_are_stable_small_and_private(tmp_path, sandbox_home):
    rows = [{'ts': 1700000000 + i * 90000, 'text': t} for i, t in enumerate(sam(150, 3))]
    rows.append({'ts': 1700000000, 'text': 'mail me at sam@example.com or +62 812 0000 1111 about the cache'})
    path = fx.put(tmp_path, 'sent.jsonl', fx.jl(rows))
    first = run('quick', path)
    assert first.returncode == 0, first.stdout + first.stderr
    card = sandbox_home / '.voiceprint' / 'me' / 'card.md'
    text = card.read_text(encoding='utf-8')
    assert 'HOW THEY WRITE' in first.stdout and 'style score ready' in first.stdout
    assert len(text) <= 700 * 4
    run('learn', path)
    assert card.read_text(encoding='utf-8') == text
    brief = run('brief', 'email me about the cache')
    assert brief.returncode == 0, brief.stdout + brief.stderr
    assert len(brief.stdout) <= 900 * 4
    assert 6 <= sum(line.startswith('- ') for line in brief.stdout.splitlines()) <= 8
    for out in (text, brief.stdout):
        assert 'example.com' not in out and '812' not in out
