# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import pytest

from vplib import clean


def r(text, channel='slack'):
    return {'text': text, 'channel': channel, 'chat': 'c', 'ts': 0, 'mine': True}


@pytest.mark.parametrize('text,why', [
    ('<command-name>x</command-name>', 'markup'),
    ('look\n```\ncode\n```', 'code'),
    ('https://example.test/a/b', 'only-link'),
    ('C:\\work\\notes\\a.txt', 'only-path'),
    ('src/app/main.py', 'only-path'),
    ('/compact now', 'command'),
    ('[Request interrupted by user]', 'system'),
    ('word ' * 300, 'pasted'),
    ('the key is ' + 'sk-' + 'a' * 20, 'secret'),
    ('use ' + 'a1b2c3d4' * 4, 'secret'),
    ('password is ' + 'hunter22', 'secret'),
])
def test_dropped(text, why):
    assert clean.why_drop(text, 'slack') == why


@pytest.mark.parametrize('text', [
    'is it live yet?', 'see https://example.test/d/1AbCdEfGhIjKlMnOpQrStUvWx99 ya', 'ok', 'and/or is fine',
    'internationalisationandlocalisation',
])
def test_kept(text):
    assert clean.why_drop(text, 'slack') is None


def test_long_form_channels_keep_long_text():
    assert clean.why_drop('word ' * 300, 'email') is None


def test_templates_dropped_short_repeats_kept():
    t = 'Hello team this is the weekly reminder to fill in your hours before Friday, week %d'
    kept, dropped = clean.clean([r(t % i) for i in range(3)] + [r('ok')] * 5)
    assert dropped['template'] == 3 and len(kept) == 5
    assert len(clean.unique_texts(kept)) == 1


def test_machine_written_suspects_are_set_aside():
    own = [r('can you check number %d' % i) for i in range(40)]
    pasted = r('## Summary\n\n**Status:** all good and more words follow here to make it long enough')
    kept, dropped = clean.clean(own + [pasted])
    assert dropped['suspect'] == 1 and len(kept) == 40
    assert len(clean.clean(own + [pasted], keep_suspects=True)[0]) == 41


def test_a_person_who_writes_lists_keeps_them():
    own = [r('- one item %d\n- two items' % i) for i in range(40)]
    assert len(clean.clean(own)[0]) == 40


def test_contrast_keeps_prose_without_code():
    out = clean.clean_contrast([r('Here you go.\n```\nx = 1\n```\nDone.')])
    assert 'x = 1' not in out[0]['text'] and 'Done.' in out[0]['text']
