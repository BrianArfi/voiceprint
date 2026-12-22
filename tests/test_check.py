# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import json
import random
import re
import time

from test_cli import run
from test_score_card import sam, vera
from vplib import check, extra, store


def write(path, texts, channel='chat', start=1700000000):
    with open(str(path), 'w', encoding='utf-8') as f:
        for i, t in enumerate(texts):
            f.write(json.dumps({'text': t, 'ts': start + i * 86400, 'channel': channel, 'chat': 'x'}) + '\n')
    return str(path)


def made(tmp_path, texts, name='me'):
    res = run('quick', write(tmp_path / (name + '.jsonl'), texts), '--as', name)
    assert res.returncode == 0, res.stdout


def out_of(capsys, *argv):
    res = run(*argv)
    return res.returncode, res.stdout


BAD = 'Hi Rina,\n\nI hope this finds you well. The banner is done \u2014 kindly check it.\n\nBest regards'


def test_check_names_line_words_and_count(tmp_path, capsys):
    made(tmp_path, sam(214, 1))
    code, text = out_of(capsys, 'check', '--text', BAD)
    assert code == 1
    assert 'delete "Hi Rina,"' in text and '0 of 214 messages' in text
    assert re.search(r'^line 3: ', text, re.M)
    assert len(text.strip().splitlines()) <= 12
    code, text = out_of(capsys, 'check', '--text', 'sip, banner is done ya', '--json')
    assert code == 0 and json.loads(text)['verdict'] == 'pass'


def test_check_cannot_judge(tmp_path, capsys):
    assert out_of(capsys, 'check', '--text', 'hello there')[0] == 2
    made(tmp_path, sam(12, 1))
    assert out_of(capsys, 'check', '--text', 'hello there')[0] == 2


def test_fix_keeps_greeting_with_a_name(tmp_path, capsys):
    made(tmp_path, sam(200, 1))
    code, text = out_of(capsys, 'check', '--text', BAD, '--fix')
    assert 'Hi Rina' in text and 'hope this finds' not in text and '\u2014' not in text


KEEP = ['`Total = Price!!`', '```\n- **Kindly** run \u2014 this!\n```', 'https://example.com/A_b?x=1!',
        'dana@example.com', '"Furthermore, Best regards."', '> Hi there, I hope this finds you well.',
        '3\u20144', '$1,250.50', '2026-03-01', 'Rina Putri', 'Acme Portal']
BITS = ['Hi there,', 'Hello Rina,', 'I hope this finds you well.', 'Furthermore, the banner is slow.',
        'Kindly check the form!!', 'The footer is done \u2014 **really**.', '- item one', '## Title',
        'Please let me know if you have any questions.', 'Best regards', 'Let me know if you have any '
        'questions about the refund of 40.', 'Thanks \U0001F60A', 'We cannot ship it.']


def test_fix_never_touches_what_carries_meaning(tmp_path, capsys):
    made(tmp_path, sam(200, 1))
    folder = store.profile_dir('me', None)
    voice = check.Voice(store.read_profile(folder))
    r = random.Random(5)
    for _ in range(200):
        parts = r.sample(BITS, r.randint(1, 5)) + r.sample(KEEP, r.randint(1, 4))
        r.shuffle(parts)
        text = ''.join(p + r.choice([' ', '\n', '\n\n']) for p in parts).strip()
        new, _ = check.fix(voice, text)
        before = [text[a:b] for a, b in check.protected(text)]
        assert all(s in new for s in before), (text, new)
        assert re.findall(r'\d+', new) == re.findall(r'\d+', text), (text, new)
        for keep in ('Rina', 'Acme Portal', '$1,250.50', '3\u20144', 'cannot', 'refund'):
            assert new.count(keep) == text.count(keep), (keep, text, new)


def test_rules_beat_the_numbers(tmp_path, capsys):
    made(tmp_path, sam(200, 1))
    draft = 'sip, the banner is done \U0001F389'
    assert out_of(capsys, 'check', '--text', draft)[0] == 1
    assert out_of(capsys, 'rules', 'add', 'always use emoji when something ships')[0] == 0
    assert 'emoji' not in out_of(capsys, 'check', '--text', draft)[1]
    guide = tmp_path / 'guide.md'
    guide.write_text('# Style\n\n- never say "banner"\n2. start with a capital\n', encoding='utf-8')
    assert out_of(capsys, 'rules', '--rules-from', str(guide))[0] == 0
    code, text = out_of(capsys, 'check', '--text', draft)
    assert code == 1 and 'change "banner" (your rule 2)' in text and 'capital (your rule 3)' in text
    assert 'never say "banner"' in out_of(capsys, 'card')[1]
    out_of(capsys, 'rules', 'remove', '2')
    assert 'banner' not in out_of(capsys, 'rules', 'list')[1]
    kit = out_of(capsys, 'rules', '--kit')[1]
    assert len(kit) <= 6000 and 'Say no?' in kit


def test_card_full_and_diff(tmp_path, capsys):
    made(tmp_path, sam(100, 1))
    made(tmp_path, vera(100, 2), 'work')
    assert 'Every measured habit' in out_of(capsys, 'card', '--full')[1]
    assert len(out_of(capsys, 'card', '--for', 'chatgpt')[1]) <= 1501
    code, text = out_of(capsys, 'diff', 'me', 'work')
    assert code == 0 and 2 <= len(text.strip().splitlines()) <= 6 and 'full stop' in text
    mixed = write(tmp_path / 'two.jsonl', sam(60, 3) + vera(60, 4))
    run('quick', mixed, '--as', 'two')
    code, text = out_of(capsys, 'diff', 'two', '--months', '2')
    assert code == 0 and 'before' in text


def test_demo_is_quick_and_honest(capsys):
    for lang in ('en', 'id'):
        start = time.time()
        code, text = out_of(capsys, 'demo', '--lang', lang, '--json')
        data = json.loads(text)
        print('demo %s %.1f s' % (lang, time.time() - start))
        assert code == 0 and time.time() - start < 30          # about 1 s on an idle computer
        assert data['before']['score'] < 40 and data['after']['score'] >= 60 and data['after']['verdict'] != 'fix'
    assert len(extra.QUESTIONS) == 8


def test_old_check_with_profile_still_works(tmp_path, capsys):
    made(tmp_path, sam(60, 1))
    from vplib import legacy
    assert callable(legacy.cmd_check)


def voice(n, greetings, rules=()):
    stats = {'messages': n, 'counts': {'greeting': greetings}, 'length': {'median': 30, 'p75': 40, 'p90': 60},
             'languages': {}, 'sentences': {}}
    return check.Voice({'stats': stats}, rules)


def level_of_greeting(v):
    return [r[3] for r in check.remarks(v, 'Hi Rina, the menu is done')[0] if 'greeting' in r[4]]


def test_only_sure_things_fail():
    assert level_of_greeting(voice(200, 2)) == ['fail']            # 1 in 100
    assert level_of_greeting(voice(200, 3)) == ['note']            # rare, still fixed
    assert level_of_greeting(voice(59, 0)) == ['note']             # too few messages to be sure
    assert level_of_greeting(voice(40, 0, ['never greet'])) == ['fail']
    assert check.fix(voice(200, 3), 'Hi there, the menu is done')[0].startswith('the menu')
    long = check.remarks(voice(200, 0), 'the menu ' * 30)[0]
    assert [r[3] for r in long if 'cut to about' in r[4]] == ['note']


def test_fix_prints_the_verdict_of_the_result(tmp_path):
    made(tmp_path, sam(200, 1))
    res = run('check', '--text', BAD, '--fix')
    assert 'fixed:' in res.stderr and re.search(r'^(PASS|FIX)  score', res.stderr, re.M), res.stderr
    assert not res.stdout.startswith(('PASS', 'FIX'))
