# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import os

from vplib import store


def r(text, ts=1.0, chat='a'):
    return {'text': text, 'ts': ts, 'channel': 'slack', 'chat': chat, 'who': 'Sam'}


def test_home_order(sandbox_home, tmp_path, monkeypatch):
    assert store.home() == str(sandbox_home / '.voiceprint')
    assert store.home(str(tmp_path / 'x')) == str(tmp_path / 'x')
    monkeypatch.delenv('VOICEPRINT_HOME')
    assert store.home() == str(sandbox_home / '.voiceprint')


def test_merge_adds_nothing_twice():
    export = [r('ok'), r('ok'), r('bye', 2.0)]
    once = store.merge([], export)
    assert len(once) == 3
    assert len(store.merge(once, export)) == 3
    assert len(store.merge(once, export + [r('new', 3.0)])) == 4


def test_round_trip_and_forget(sandbox_home):
    folder = store.ensure('me')
    store.write_rows(folder, store.CORPUS, [r('hi \u00e9')])
    store.write_profile(folder, {'name': 'me'})
    assert store.read_rows(folder, store.CORPUS)[0]['text'] == 'hi \u00e9'
    assert store.list_profiles() == ['me']
    with open(os.path.join(folder, 'mine.txt'), 'w') as f:
        f.write('not ours')
    assert store.forget('me')
    assert os.listdir(folder) == ['mine.txt']
    assert store.list_profiles() == []


def test_bad_names():
    for name in ('..', '.', 'a/b', '', '..\\x'):
        assert not store.valid_name(name)
