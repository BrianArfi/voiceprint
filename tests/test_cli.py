# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import json
import os
import subprocess
import sys

import fx
from conftest import HERE, SCRIPTS
from vplib import measure

SCRIPT = os.path.join(SCRIPTS, 'voiceprint.py')
OLD = os.path.join(HERE, 'fixtures', 'voiceprint_v1.py')


def run(*args, script=SCRIPT):
    return subprocess.run([sys.executable, script] + list(args), capture_output=True,
                          text=True, encoding='utf-8', timeout=60)


def corpus(tmp_path):
    """Sam: short, lowercase, ends on "ya". One sentence is sent again and again."""
    things = ['cache', 'header', 'invoice', 'banner', 'form', 'login', 'footer', 'menu']
    rows = [{'ts': 1700000000 + i * 90000, 'text': 'can you check the %s ya' % things[i % 8] + ' ok' * (i // 8 % 3)}
            for i in range(48)]
    rows += [{'ts': 1710000000 + i * 90000, 'text': 'is this live yet?'} for i in range(12)]
    rows += [{'ts': 1720000000 + i, 'text': 'rollback went to staging'} for i in range(2)]
    return fx.put(tmp_path, 'sent.jsonl', fx.jl(rows))


def test_quick_does_it_all_in_one_command(tmp_path, sandbox_home):
    path = corpus(tmp_path)
    assert run('quick', path, script=OLD).returncode != 0       # 1.0 had no such command
    r = run('quick', path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert '62 messages of yours' in r.stdout
    saved = sandbox_home / '.voiceprint' / 'me' / 'profile.json'
    assert str(saved) in r.stdout and saved.exists()
    again = run('learn', path, '--json')
    assert json.loads(again.stdout)['messages'] == 62


def test_quick_without_a_path_reads_local_sources(sandbox_home):
    fx.claude_code(sandbox_home / '.claude' / 'projects')
    r = run('quick')
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'using claude-code' in r.stdout and 'prompts typed to an agent' in r.stdout
    assert run('quick', '--as', 'x', '--home', str(sandbox_home / 'h2')).returncode == 0
    assert (sandbox_home / 'h2' / 'x' / 'corpus.jsonl').exists()


def test_quick_asks_who_you_are(tmp_path):
    fx.whatsapp(tmp_path)
    r = run('quick', str(tmp_path))
    assert r.returncode == 2 and 'Dana' in r.stdout and '--me "NAME"' in r.stdout
    assert run('quick', str(tmp_path), '--me', 'Sam').returncode == 0


def test_a_wrong_name_or_an_empty_file_is_never_a_success(tmp_path):
    chat = fx.whatsapp(tmp_path)
    store = str(tmp_path / 'store')
    assert run('quick', str(tmp_path), '--me', 'Sam', '--home', store).returncode == 0
    typo = run('learn', str(tmp_path), '--me', 'Samm', '--home', store)
    assert typo.returncode == 2 and 'no sender is called "Samm"' in typo.stdout and 'Dana' in typo.stdout, chat
    empty = fx.put(tmp_path, 'empty.txt', '')
    none = run('learn', empty, '--home', store)
    assert none.returncode == 2 and 'stays as it was' in none.stdout
    listed = json.loads(run('profiles', '--json', '--home', store).stdout)
    assert 'texts' not in json.dumps(listed)
    again = run('learn', str(tmp_path), '--home', store)
    assert again.returncode == 0 and 'nothing new this time' in again.stdout


def test_the_first_command_is_asked_for_with_a_path(tmp_path):
    r = run('brief', 'late export', '--home', str(tmp_path))
    assert r.returncode == 2 and 'quick PATH' in r.stdout and 'ask them first' in r.stdout


def test_check_reads_one_draft_per_line(tmp_path):
    assert run('quick', corpus(tmp_path), '--as', 'sam').returncode == 0
    path = fx.put(tmp_path, 'drafts.txt', 'can you check the form ya\n\n"is this live yet?"\n{"text": "is this live ya"}\n')
    r = run('check', path, '--jsonl', '--as', 'sam', '--json')
    assert len(json.loads(r.stdout)['drafts']) == 3, r.stdout + r.stderr
    for bad, says in (('{"text": ', 'line 1 is not valid JSON'), ('{"body": "x"}', 'line 1 has no "text"')):
        r = run('check', fx.put(tmp_path, 'bad.txt', bad), '--jsonl', '--as', 'sam')
        assert r.returncode == 2 and says in r.stdout
    huge = run('check', '--text', 'can you check the form ya ' * 400, '--as', 'sam', '--json')
    assert json.loads(huge.stdout)['verdict'] == 'fix'


def test_learn_profiles_samples_forget(tmp_path):
    assert run('learn', corpus(tmp_path)).returncode == 2
    assert run('quick', corpus(tmp_path), '--as', 'sam').returncode == 0
    assert 'sam: 62 messages' in run('profiles').stdout
    lines = run('samples', '--as', 'sam', '-n', '8').stdout.strip().split('\n')
    assert len(lines) == len(set(lines)) == 8                    # never the same message twice
    assert 'invoice' in run('samples', '--as', 'sam', '--like', 'the invoice', '-n', '1').stdout
    assert run('forget', 'sam').returncode == 2
    assert run('forget', 'sam', '--yes').returncode == 0
    assert 'no profiles' in run('profiles').stdout


def test_samples_hide_names_and_numbers(tmp_path):
    path = fx.put(tmp_path, 'a.jsonl', fx.jl([{'text': 'mail dana@example.test or call +62 812 0000 1111, '
                                               'see https://example.test/x'}]))
    assert run('quick', path).returncode == 0
    out = run('samples').stdout
    assert '[name]' in out and '[phone]' in out and '[link]' in out and 'example' not in out


def rows(texts):
    return [{'text': t, 'ts': 1700000000 + i * 90000, 'chat': 'c', 'channel': 'slack'} for i, t in enumerate(texts)]


def test_rare_words_are_not_tics_and_phrases_do_not_overlap():
    own = rows(['is this live yet ya'] * 3 + ['is this live yet now ya'] * 3 + ['ok ya'] * 40
               + ['rollback went to staging', 'clear the cache'])
    other = rows(['Certainly, I have completed the requested update for you.'] * 50)
    found = measure.theirs(own, other, cap=99)
    endings = [e['text'] for e in found['endings']]
    assert 'ya' in endings and 'staging' not in endings and 'cache' not in endings
    phrases = [p['text'] for p in found['phrases']]
    assert not [(a, b) for a in phrases for b in phrases if a != b and ' %s ' % a in ' %s ' % b]
    assert any('is this live yet' in p for p in phrases)


def test_one_shared_word_is_not_a_language():
    assert measure.languages(['les', 'les jam 7', 'mau ikut ga']) == {'id': 1, 'unknown': 2}
    assert measure.languages(['le train est en retard', 'les amis', '\u043f\u0440\u0438\u0432\u0435\u0442'])['fr'] == 2


def test_shape_and_long_form():
    s = measure.measure(rows(['haha oke ya', 'Can you check this?', 'wkwk udah bisa', 'thanks.']), [])
    assert s['final']['none'] == 50.0 and s['laughter'] == {'haha': 25.0, 'wkwk': 25.0}
    assert s['languages']['id'] >= 25.0 and s['long_form'] is None
    long = measure.long_form(rows([('I wrote this line.\n\nAnd then another one? ' * 20)]))
    assert long['texts'] == 1 and long['questions_per_1000_words'] > 0
