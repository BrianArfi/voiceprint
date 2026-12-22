# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
import os
import subprocess
import tempfile
import time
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


def session(folder, name, prompts, entry='cli', cwd='/srv/sam/work'):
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
    assert sources.in_temp('D:\\people\\sam\\AppData\\Local\\Temp\\x') and not sources.in_temp('/srv/sam/temp-app')


def test_quick_sets_script_prompts_aside(tmp_path):
    scripted_history(tmp_path / 'history')
    args = ('quick', str(tmp_path / 'history'), '--home', str(tmp_path / 'vp'))
    out = run(*args)
    assert out.returncode == 0, out.stdout + out.stderr
    assert '3 prompts from scripts set aside' in out.stdout and '4 messages of yours' in out.stdout
    kept = run(*(args + ('--keep-automated', '--as', 'all')))
    assert '7 messages of yours' in kept.stdout and 'from scripts' not in kept.stdout


APP_PROMPTS = [
    # a block before what was typed, two blocks and a label, a block after it
    ('[team-context v1 id=7]\nThe app wrote this.\n[/team-context]\n\nis the menu live yet', 'is the menu live yet'),
    ('[team-context]\na\n[/team-context]\n[past-chat]\nb\n[/past-chat]\nNew message:\nship it then ya',
     'ship it then ya'),
    ('move the button\n\n[open-tasks]\n1. something\n[/open-tasks]', 'move the button'),
    # a handoff has no closing tag: only what follows the last label was typed
    ('[chat-handoff v1 part=2]\nNew message:\nan old one\n\n## My new message\n\nkeep the old footer ya',
     'keep the old footer ya'),
    # a note from another chat after the message
    ('the form is too long\n[session-note] from "Menu work"\nThe app wrote this too.', 'the form is too long'),
    # the app wrote all of it
    ('[auto-continue 2/3] Go on with the plan.', ''),
    ('[chat-handoff v1 part=2]\nThe summary.', ''),
    ('[team-context]\nThe app wrote this.\n[/team-context]', ''),
    # a person typed all of it
    ('[draft] send this to Dana', '[draft] send this to Dana'),
    ('[in-progress] the menu\n[follow-up with Dana] the footer',
     '[in-progress] the menu\n[follow-up with Dana] the footer'),
    ('[sub-task 1] the menu\n[sub-task 2] the footer', '[sub-task 1] the menu\n[sub-task 2] the footer'),
    ('[ ] fix the menu\n[x] fix the footer', '[ ] fix the menu\n[x] fix the footer'),
    ('[the-plan](https://example.test) is out', '[the-plan](https://example.test) is out'),
    ('what does [session-note] from mean', 'what does [session-note] from mean'),
    ('New message:\nwhere do I type it', 'New message:\nwhere do I type it'),
]


def test_what_an_app_puts_around_a_prompt_is_not_typed():
    for prompt, own in APP_PROMPTS:
        assert sources.typed(prompt) == own, prompt
    log = 'why is this slow\n' + '[vite-plugin] transformed a file\n' * 20000 + '[/usr/bin]'
    start = time.monotonic()
    assert sources.typed(log) == log and time.monotonic() - start < 5


def test_app_text_stays_out_of_both_agent_histories(tmp_path):
    prompts = [p for p, _ in APP_PROMPTS]
    want = [own for _, own in APP_PROMPTS if own]
    rows = [fx.claude_line('user', p) for p in prompts]
    fx.put(tmp_path, 'claude/s1.jsonl', fx.jl(rows + [fx.claude_line('assistant', [
        {'type': 'text', 'text': '[build-log] is the tag an assistant may use.'}])]))
    kinds, mine, other = read(tmp_path / 'claude')
    assert (kinds, mine) == (['claude-code'], want)
    assert other == ['[build-log] is the tag an assistant may use.']
    fx.put(tmp_path, 'codex/rollout-1.jsonl', fx.jl([{'type': 'session_meta', 'payload': {'id': 'x'}}] + [
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': p}} for p in prompts]))
    assert read(tmp_path / 'codex')[:2] == (['codex'], want)


def test_files_that_tools_and_helpers_left_in_a_project_are_not_read(tmp_path):
    fx.claude_code(tmp_path)
    fx.whatsapp(tmp_path, 'demo-project/s1/tool-results/toolu_1.txt')
    fx.put(tmp_path, 'demo-project/s1/subagents/agent-1.jsonl', fx.jl([
        fx.claude_line('user', 'Read these ten files and list the titles.')]))
    kinds, mine, _ = read(tmp_path)
    assert (kinds, mine) == (['claude-code'], ['can you fix the header ya', 'and the footer too'])


def test_a_slow_disk_gets_more_time_until_there_is_enough(tmp_path, monkeypatch):
    for i in range(4):
        session(tmp_path, 'chat-%d' % i, ['first of %d ya' % i, 'second of %d ya' % i])
    monkeypatch.setattr(sources, 'LIMIT_SECONDS', -1.0)
    assert len(read(tmp_path)[1]) == 8
    monkeypatch.setattr(sources, 'ENOUGH', 3)
    assert len(read(tmp_path)[1]) == 4
    monkeypatch.setattr(sources, 'LIMIT_SLOW', -1.0)
    assert read(tmp_path)[1] == []
