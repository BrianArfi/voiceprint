# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import os
import subprocess
import tempfile
import zipfile

import pytest

import fx
from test_cli import run
from vplib import sources


def read(path, me=None):
    kinds, rows = sources.read_path(str(path), me)
    return kinds, [r['text'] for r in rows if r['mine']], [r['text'] for r in rows if not r['mine']]


def test_claude_code(tmp_path):
    fx.claude_code(tmp_path)
    kinds, mine, other = read(tmp_path)
    assert kinds == ['claude-code']
    assert mine == ['can you fix the header ya', 'and the footer too']
    assert other == ['I have updated the header component for you.']


def test_codex_counts_a_prompt_once(tmp_path):
    fx.codex(tmp_path)
    assert read(tmp_path) == (['codex'], ['run the tests please'], ['All tests passed.'])


def test_claude_export(tmp_path):
    fx.claude_export(tmp_path)
    assert read(tmp_path) == (['claude-export'], ['help me word this'], ['Certainly, here is a draft.'])


def test_chatgpt_zip(tmp_path):
    fx.chatgpt(tmp_path)
    fx.put(tmp_path, 'readme.txt', 'about this export')
    z = tmp_path / 'export.zip'
    with zipfile.ZipFile(str(z), 'w') as out:
        out.write(str(tmp_path / 'conversations.json'), 'conversations.json')
        out.write(str(tmp_path / 'readme.txt'), 'readme.txt')
    assert read(z) == (['chatgpt'], ['what is a good title'], ['Here are some options.'])


def test_slack_export(tmp_path):
    fx.slack(tmp_path)
    kinds, mine, other = read(tmp_path, ['sam'])
    assert kinds == ['slack-export']
    assert mine == ['@Dana Cruz is it live yet?']
    assert other == ['Yes, it went out this morning.']
    with pytest.raises(sources.NeedMe) as e:
        sources.read_path(str(tmp_path))
    assert e.value.senders['Sam Lee'] == 1


def test_whatsapp_one_chat_asks_who(tmp_path):
    fx.whatsapp(tmp_path)
    with pytest.raises(sources.NeedMe) as e:
        sources.read_path(str(tmp_path / 'WhatsApp Chat with Dana.txt'))
    assert dict(e.value.senders) == {'Sam': 2, 'Dana': 1}
    kinds, rows = sources.read_path(str(tmp_path), ['sam'])
    assert kinds == ['whatsapp']
    assert [r['text'] for r in rows if r['mine']] == ['did you see the plan?', 'ok good\nsee you then']
    assert rows[0]['chat'] == 'Dana'
    assert rows[2]['ts'] - rows[0]['ts'] > 11 * 86400     # day first


def test_whatsapp_two_chats_finds_the_user(tmp_path):
    fx.whatsapp(tmp_path)
    fx.whatsapp(tmp_path, 'WhatsApp Chat with Rio.txt', 'Rio')
    assert len(read(tmp_path)[1]) == 4


def test_whatsapp_zip_takes_the_chat_name_from_the_zip(tmp_path):
    fx.whatsapp(tmp_path, '_chat.txt')
    z = tmp_path / 'WhatsApp Chat - Dana.zip'
    with zipfile.ZipFile(str(z), 'w') as out:
        out.write(str(tmp_path / '_chat.txt'), '_chat.txt')
    assert sources.read_path(str(z), ['Sam'])[1][0]['chat'] == 'Dana'


def test_telegram(tmp_path):
    fx.telegram(tmp_path)
    assert read(tmp_path / 'result.json', ['Sam']) == (['telegram'], ['send it to the team'], ['sent'])


def test_discord_json_and_csv(tmp_path):
    fx.discord(tmp_path)
    assert read(tmp_path) == (['discord'], ['gg that was close', 'rematch tonight?'], [])


def test_instagram_repairs_text(tmp_path):
    fx.meta(tmp_path)
    kinds, rows = sources.read_path(str(tmp_path))
    mine = [r for r in rows if r['mine']]
    assert kinds == ['meta'] and mine[0]['channel'] == 'instagram'
    assert mine[0]['text'] == 'caf\u00e9 later?'


def test_email_drops_quotes_and_signatures(tmp_path):
    fx.email(tmp_path)
    kinds, mine, other = read(tmp_path / 'sent.mbox', ['sam@example.test'])
    assert kinds == ['email']
    assert mine == ['Friday works for me.', 'Sudah saya cek ya.', 'see attached']
    assert other == ['Thank you for the update.']
    with pytest.raises(sources.NeedMe):
        sources.read_path(str(tmp_path / 'sent.mbox'))


def test_linkedin(tmp_path):
    fx.linkedin(tmp_path)
    kinds, mine, other = read(tmp_path)
    assert kinds == ['linkedin-dm', 'linkedin-posts']
    assert mine == ['happy to chat next week', 'sent you the file', 'I learned one thing this week.']
    assert other == ['great thanks', 'got it']


def test_x_skips_reposts(tmp_path):
    fx.x(tmp_path)
    kinds, mine, other = read(tmp_path)
    assert kinds == ['x']
    assert sorted(mine) == ['loved your post', 'shipping beats polishing']
    assert other == ['thank you']


def test_git(tmp_path):
    repo = str(tmp_path / 'repo')

    def git(*args, who='Sam <sam@example.test>'):
        name, mail = who[:-1].split(' <')
        subprocess.run(['git', '-C', repo, '-c', 'user.name=' + name, '-c', 'user.email=' + mail,
                        '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=.nohooks'] + list(args),
                       check=True, capture_output=True, timeout=30)
    subprocess.run(['git', 'init', '-q', repo], check=True, timeout=30)
    git('commit', '--allow-empty', '-qm', 'fix the date bug\n\nCo-Authored-By: Bot <b@example.test>')
    git('commit', '--allow-empty', '-qm', 'update readme', who='Dana <dana@example.test>')
    assert read(repo, ['sam@example.test']) == (['git'], ['fix the date bug'], ['update readme'])


def test_own_texts(tmp_path):
    fx.texts(tmp_path)
    kinds, mine, _ = read(tmp_path / 'posts')
    assert kinds == ['texts']
    assert sorted(mine) == sorted(['First post body.\n\nSecond paragraph.\n'.strip(), 'Another post.',
                                   'a line post', 'a csv post'])


def test_local_sources_use_the_config_dirs(sandbox_home):
    assert sources.local_sources() == []
    fx.claude_code(sandbox_home / '.claude' / 'projects')
    fx.codex(sandbox_home / '.codex' / 'sessions')
    assert [k for k, _, _ in sources.local_sources()] == ['claude-code', 'codex']


def test_nothing_found(tmp_path):
    fx.put(tmp_path, 'a/x.bin', 'zz')
    with pytest.raises(sources.SourceError):
        sources.read_path(str(tmp_path / 'a'))


def session(folder, name, prompts, entry='cli', cwd='/home/sam/work'):
    rows = []
    for i, text in enumerate(prompts):
        head = {'sessionId': name, 'entrypoint': entry, 'cwd': cwd, 'timestamp': '2026-03-0%dT10:00:00Z' % (i + 1)}
        rows.append(dict(head, type='user', message={'role': 'user', 'content': text}))
        rows.append(dict(head, type='assistant', message={'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'Certainly, I have done that for you.'}]}))
    fx.put(folder, name + '.jsonl', fx.jl(rows))


def scripted_history(folder):
    session(folder, 'chat', ['please fix the header ya', 'and the footer too ya'])
    session(folder, 'one-shot', ['Summarize the attached report in five bullets.'], 'sdk-cli')
    session(folder, 'app', ['is the menu fixed yet', 'ok ship the menu then'], 'sdk-ts')
    session(folder, 'temp', ['Review this diff and list problems.', 'Now print JSON only.'],
            'cli', os.path.join(tempfile.gettempdir(), 'job-1'))


def test_claude_code_marks_script_sessions(tmp_path):
    scripted_history(tmp_path)
    rows = sources.read_path(str(tmp_path))[1]
    real = sorted(r['text'] for r in rows if r['mine'] and not r.get('auto'))
    assert real == ['and the footer too ya', 'is the menu fixed yet', 'ok ship the menu then',
                    'please fix the header ya']
    assert sum(1 for r in rows if r['mine'] and r.get('auto')) == 3
    assert sources.in_temp('D:\\people\\sam\\AppData\\Local\\Temp\\x') and not sources.in_temp('/home/sam/temp-app')


def test_quick_sets_script_prompts_aside(tmp_path):
    scripted_history(tmp_path / 'history')
    args = ('quick', str(tmp_path / 'history'), '--home', str(tmp_path / 'vp'))
    out = run(*args)
    assert out.returncode == 0, out.stdout + out.stderr
    assert '3 prompts from scripts set aside' in out.stdout and '4 messages of yours' in out.stdout
    kept = run(*(args + ('--keep-automated', '--as', 'all')))
    assert '7 messages of yours' in kept.stdout and 'from scripts' not in kept.stdout

