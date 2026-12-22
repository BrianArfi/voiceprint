# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Tiny made-up sources. Sam is the user, Dana and Rio are made-up colleagues."""
import json
import os


def put(root, name, text):
    path = os.path.join(str(root), name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return path


def jl(rows):
    return ''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows)


def claude_line(kind, content, **extra):
    o = {'parentUuid': None, 'isSidechain': False, 'type': kind, 'sessionId': 's1',
         'timestamp': '2026-03-02T10:00:00.000Z', 'message': {'role': kind, 'content': content}}
    o.update(extra)
    return o


def claude_code(root):
    put(root, 'demo-project/s1.jsonl', jl([
        claude_line('user', 'can you fix the header ya'),
        claude_line('assistant', [{'type': 'text', 'text': 'I have updated the header component for you.'}]),
        claude_line('user', [{'type': 'tool_result', 'content': 'ok'}]),
        claude_line('user', 'injected meta text', isMeta=True),
        claude_line('user', 'side chain text', isSidechain=True),
        claude_line('user', 'summary of the past', isCompactSummary=True),
        claude_line('user', 'system prompt text', promptSource='system'),
        claude_line('user', [{'type': 'text', 'text': 'and the footer too'}]),
    ]))


def codex(root):
    put(root, '2026/03/02/rollout-1.jsonl', jl([
        {'type': 'session_meta', 'payload': {'id': 'x'}},
        {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'run the tests please'}},
        {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                                              'content': [{'type': 'input_text', 'text': 'run the tests please'}]}},
        {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant',
                                              'content': [{'type': 'output_text', 'text': 'All tests passed.'}]}},
    ]))


def claude_export(root):
    put(root, 'conversations.json', json.dumps([{'uuid': 'c1', 'chat_messages': [
        {'sender': 'human', 'text': 'help me word this', 'created_at': '2026-01-05T08:00:00Z'},
        {'sender': 'assistant', 'text': 'Certainly, here is a draft.', 'created_at': '2026-01-05T08:00:05Z'}]}]))


def chatgpt(root):
    def node(role, text, t):
        return {'message': {'author': {'role': role}, 'create_time': t, 'content': {'parts': [text]}}}
    put(root, 'conversations.json', json.dumps([{'title': 't', 'mapping': {
        'a': node('user', 'what is a good title', 1767600000),
        'b': node('assistant', 'Here are some options.', 1767600001),
        'c': {'message': None}}}]))


def slack(root):
    put(root, 'users.json', json.dumps([{'id': 'U1', 'name': 'sam', 'real_name': 'Sam Lee'},
                                        {'id': 'U2', 'name': 'dana', 'real_name': 'Dana Cruz'}]))
    put(root, 'general/2026-03-02.json', json.dumps([
        {'user': 'U1', 'ts': '1772445600.1', 'text': '<@U2> is it live yet?'},
        {'user': 'U2', 'ts': '1772445601.1', 'text': 'Yes, it went out this morning.'},
        {'user': 'U1', 'ts': '1772445602.1', 'subtype': 'channel_join', 'text': 'joined'}]))


def whatsapp(root, name='WhatsApp Chat with Dana.txt', other='Dana'):
    put(root, name,
        '02/03/2026, 10:00 - Messages and calls are end-to-end encrypted.\n'
        '02/03/2026, 10:01 - Sam: did you see the plan?\n'
        '02/03/2026, 10:02 - %s: yes I did\n'
        '14/03/2026, 10:03 - Sam: ok good\nsee you then\n'
        '14/03/2026, 10:04 - Sam: <Media omitted>\n' % other)


def telegram(root):
    put(root, 'result.json', json.dumps({'name': 'Dana', 'messages': [
        {'type': 'message', 'from': 'Sam', 'from_id': 'user1', 'date_unixtime': '1772445600',
         'text': ['send it to ', {'type': 'link', 'text': 'the team'}]},
        {'type': 'message', 'from': 'Dana', 'from_id': 'user2', 'date_unixtime': '1772445601', 'text': 'sent'},
        {'type': 'service', 'from': 'Sam', 'text': ''}]}))


def discord(root):
    put(root, 'messages/c111/messages.json', json.dumps([
        {'ID': 1, 'Timestamp': '2026-03-02 10:00:00', 'Contents': 'gg that was close', 'Attachments': ''}]))
    put(root, 'messages/c222/messages.csv',
        'ID,Timestamp,Contents,Attachments\n2,2026-03-03 10:00:00+00:00,rematch tonight?,\n')


def meta(root):
    def thread(folder, other):
        broken = 'caf\u00e9 later?'.encode('utf-8').decode('latin-1')
        put(root, 'your_instagram_activity/messages/inbox/%s/message_1.json' % folder, json.dumps({
            'participants': [{'name': 'Sam'}, {'name': other}], 'title': other, 'messages': [
                {'sender_name': 'Sam', 'timestamp_ms': 1772445600000, 'content': broken},
                {'sender_name': other, 'timestamp_ms': 1772445601000, 'content': 'sure thing'}]}))
    thread('dana_1', 'Dana')
    thread('rio_2', 'Rio')


def mail(sender, body, subject='plan'):
    return ('From x@example.test Mon Mar  2 10:00:00 2026\nFrom: %s\nSubject: %s\n'
            'Date: Mon, 02 Mar 2026 10:00:00 +0000\nContent-Type: text/plain; charset=utf-8\n\n%s\n\n'
            % (sender, subject, body))


def email(root):
    put(root, 'sent.mbox',
        mail('Sam <sam@example.test>', 'Friday works for me.\n\nOn Mon, 2 Mar 2026 at 09:00, Dana wrote:\n> old words')
        + mail('Sam <sam@example.test>', 'Sudah saya cek ya.\n\nPada Sen, 2 Mar 2026 Dana menulis:\nlama')
        + mail('Sam <sam@example.test>', 'see attached\n-- \nSam Lee\nMade-up Co')
        + mail('Dana <dana@example.test>', 'Thank you for the update.'))


def linkedin(root):
    put(root, 'messages.csv', 'CONVERSATION ID,CONVERSATION TITLE,FROM,TO,DATE,CONTENT\n'
        'a,,Sam,Dana,2026-03-02 10:00:00 UTC,happy to chat next week\n'
        'a,,Dana,Sam,2026-03-02 10:01:00 UTC,great thanks\n'
        'b,,Sam,Rio,2026-03-02 10:02:00 UTC,sent you the file\n'
        'b,,Rio,Sam,2026-03-02 10:03:00 UTC,got it\n')
    put(root, 'Shares.csv', 'Date,ShareLink,ShareCommentary,SharedUrl,MediaUrl,Visibility\n'
        '2026-03-02 10:00:00,https://example.test/1,I learned one thing this week.,,,PUBLIC\n'
        '2026-03-03 10:00:00,https://example.test/2,,,,PUBLIC\n')


def x(root):
    put(root, 'data/tweets.js', 'window.YTD.tweets.part0 = ' + json.dumps([
        {'tweet': {'id_str': '1', 'full_text': 'shipping beats polishing', 'created_at': 'Mon Mar 02 10:00:00 +0000 2026'}},
        {'tweet': {'id_str': '2', 'full_text': 'RT @someone: not mine', 'created_at': 'Mon Mar 02 10:00:00 +0000 2026'}}]))
    put(root, 'data/account.js', 'window.YTD.account.part0 = [{"account":{"accountId":"77"}}]')
    put(root, 'data/direct-messages.js', 'window.YTD.direct_messages.part0 = ' + json.dumps([
        {'dmConversation': {'conversationId': '77-88', 'messages': [
            {'messageCreate': {'senderId': '77', 'text': 'loved your post', 'createdAt': '2026-03-02T10:00:00.000Z'}},
            {'messageCreate': {'senderId': '88', 'text': 'thank you', 'createdAt': '2026-03-02T10:00:01.000Z'}}]}}]))


def texts(root):
    put(root, 'posts/one.md', '---\ntitle: x\n---\nFirst post body.\n\nSecond paragraph.\n')
    put(root, 'posts/two.txt', 'Another post.\n')
    put(root, 'posts/three.jsonl', jl([{'text': 'a line post', 'ts': 1772445600}]))
    put(root, 'posts/four.csv', 'text,date\n"a csv post",2026-03-02\n')
