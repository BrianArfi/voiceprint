# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Read every source. A source is found by names and first bytes, never by a flag.

Every reader yields {"text","ts","channel","chat","who","mine"}. Rows with mine=False are
the other people's (or the assistant's) messages: they go to the contrast pool.
"""
import csv
import io
import json
import os
import re
import subprocess
import tempfile
import time
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime, timezone

HEAD = 4096
LIMIT_MINE = 3000
LIMIT_OTHER = 5000
LIMIT_SECONDS = 15.0
ENOUGH, LIMIT_SLOW = 300, 60.0          # huge files or a busy disk: more time while there are fewer of your messages
# The last two sit inside a Claude Code project folder and hold what tools and helper agents wrote.
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'tool-results', 'subagents'}
AGENT_SOURCES = ('claude-code', 'codex')


class SourceError(Exception):
    """An expected problem, said in one or two lines."""


class NeedMe(SourceError):
    """We cannot tell which sender is the user."""

    def __init__(self, source, senders, hint='NAME'):
        SourceError.__init__(self, 'which sender are you in this %s export?' % source)
        self.source = source
        self.senders = Counter(senders)
        self.hint = hint


def row(text, ts, channel, chat, who, mine):
    return {'text': text, 'ts': ts, 'channel': channel, 'chat': chat, 'who': who, 'mine': mine}


class Item:
    """One file, on disk or inside a zip."""

    def __init__(self, name, path=None, archive=None, label=''):
        self.name = name                      # posix path relative to the source root
        self.base = name.rsplit('/', 1)[-1]
        self.low = self.base.lower()
        self.path, self.archive, self.label = path, archive, label

    def open(self):
        if self.archive is not None:
            return self.archive.open(self.name)
        return open(self.path, 'rb')

    def read(self, size=-1):
        with self.open() as f:
            return f.read(size)

    def text(self):
        return self.read().decode('utf-8-sig', errors='replace')

    def json(self):
        try:
            return json.loads(self.text())
        except ValueError:
            return None

    def stem(self):
        return os.path.splitext(self.base)[0]

    def parent(self):
        """Name of the folder that holds the file, or None."""
        parts = self.name.split('/')
        return parts[-2] if len(parts) > 1 else None


def walk(path):
    """Items of a file, a folder or a .zip."""
    label = os.path.splitext(os.path.basename(os.path.abspath(path)))[0]
    if os.path.isdir(path):
        out = []
        for dirpath, dirs, files in os.walk(path):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, path).replace(os.sep, '/')
                out.append(Item(rel, path=full, label=label))
        return out
    if path.lower().endswith('.zip'):
        try:
            z = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError):
            raise SourceError('%s is not a readable zip file' % path)
        return [Item(n, archive=z, label=label) for n in sorted(z.namelist()) if not n.endswith('/')]
    return [Item(os.path.basename(path), path=os.path.abspath(path), label=label)]


# -- time -------------------------------------------------------------------

def epoch(value):
    """Seconds since 1970 from a number or a date string. 0.0 when unknown."""
    if value is None or value == '':
        return 0.0
    if isinstance(value, (int, float)):
        return float(value) / 1000.0 if value > 1e11 else float(value)
    s = str(value).strip()
    try:
        return epoch(float(s))
    except ValueError:
        pass
    s = re.sub(r'\s+UTC$', '+00:00', s)
    s = re.sub(r'Z$', '+00:00', s)
    s = re.sub(r'(\.\d{6})\d+', r'\1', s)
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ('%a %b %d %H:%M:%S %z %Y', '%m/%d/%y, %I:%M %p', '%Y-%m-%d %H:%M:%S %z'):
            try:
                d = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        else:
            return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


# -- who is the user --------------------------------------------------------

class Typed(list):
    """Names given with --me. A source that has none of them is a question, never a guess."""


def pick_me(source, rows, me, hint='NAME'):
    """Set mine on rows that carry a sender name. me is a list of names or ids.

    Without me, the user is the one sender who is in every chat, when there are
    two chats or more. Anything else is a question for the user.
    """
    if not rows:
        return rows
    senders = Counter(r['who'] for r in rows)
    wanted = {m.strip().lower() for m in (me or []) if m and m.strip()}
    found = {s for s in senders if s.strip().lower() in wanted}
    if not found and not (isinstance(me, Typed) and me):
        chats = {}
        for r in rows:
            chats.setdefault(r['chat'], set()).add(r['who'])
        if len(chats) >= 2:
            everywhere = set.intersection(*chats.values())
            if len(everywhere) == 1:
                found = everywhere
    if not found:
        raise NeedMe(source, senders, hint)
    for r in rows:
        r['mine'] = r['who'] in found
    return rows


# -- agent transcripts ------------------------------------------------------

def _blocks(content, kinds=('text',)):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ''
    return '\n'.join(b.get('text', '') for b in content
                     if isinstance(b, dict) and b.get('type') in kinds)


class _Budget:
    def __init__(self):
        self.mine = self.other = 0
        self.start = time.monotonic()

    def late(self):
        return time.monotonic() - self.start > (LIMIT_SECONDS if self.mine >= ENOUGH else LIMIT_SLOW)

    def full(self):
        return self.mine >= LIMIT_MINE or self.late()

    def take(self, r, out):
        if r['mine']:
            if self.mine >= LIMIT_MINE:
                return
            self.mine += 1
        else:
            if self.other >= LIMIT_OTHER:
                return
            self.other += 1
        out.append(r)


def _newest_first(items):
    def age(i):
        try:
            return -os.path.getmtime(i.path) if i.path else 0
        except OSError:
            return 0
    return sorted(items, key=age)


TEMP_DIRS = re.compile(r'^(?:/private)?(?:/tmp|/var/tmp|/var/folders)(?:/|$)|/appdata/local/temp(?:/|$)'
                       r'|^[a-z]:/(?:windows/)?temp(?:/|$)')


def in_temp(cwd):
    """True when a session ran in a temporary folder, on this computer or the one that wrote it."""
    path = cwd.replace('\\', '/').lower().rstrip('/')
    if not path:
        return False
    here = tempfile.gettempdir().replace('\\', '/').lower().rstrip('/')
    return path == here or path.startswith(here + '/') or bool(TEMP_DIRS.search(path))


# Apps built on an agent put text of their own into the prompt: a [some-tag] ... [/some-tag] block, a handoff that
# opens with [some-tag v1 ...] and ends at a "new message" heading, "[some-tag 2/3] go on", a [session-note] at the end.
APP_END = re.compile(r'\[/([a-z]+(?:-[a-z]+)+)\]')
APP_NOTE = re.compile(r'^\[(?:session-note\] from |[a-z]+(?:-[a-z]+)+ (?:v\d|\d+/\d)[^\]\n]*\](?:\s|$))', re.M)
NEW_MESSAGE = re.compile(r'^(?:#+ +)?(?:my )?new message:?[ \t]*$', re.M | re.I)


def typed(text):
    """The part of a prompt that the person typed, or '' when an app wrote all of it."""
    left = text.strip()
    tags = list(dict.fromkeys(APP_END.findall(left)))
    for tag in tags:
        left = re.sub(r'(?ms)^\[%s(?![\w-])[^\]\n]*\].*?\[/%s\]' % (tag, tag), '', left).strip()
    if APP_NOTE.match(left):
        parts = NEW_MESSAGE.split(left)
        left = parts[-1] if len(parts) > 1 else ''
    elif tags and NEW_MESSAGE.match(left):
        left = NEW_MESSAGE.sub('', left, count=1)
    note = APP_NOTE.search(left)
    return (left[:note.start()] if note else left).strip()


def read_claude_code(items, me):
    """Rows of real chats. Rows of sessions a script started carry 'auto', and cost no budget."""
    out, budget, scripted = [], _Budget(), 0
    for it in _newest_first(items):
        if budget.full():
            break
        chat, found, entry, cwd = it.stem(), [], '', ''
        with it.open() as f:
            for n, raw in enumerate(f):
                if n % 500 == 499 and budget.late():
                    break
                # Files are huge: look at the bytes before parsing the line.
                if b'"type":"user"' in raw or b'"type": "user"' in raw:
                    if b'"tool_result"' in raw:
                        continue
                elif not (budget.other < LIMIT_OTHER and
                          (b'"type":"assistant"' in raw or b'"type": "assistant"' in raw)):
                    continue
                try:
                    o = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(o, dict) or o.get('type') not in ('user', 'assistant'):
                    continue
                if o.get('isMeta') or o.get('isSidechain') or o.get('isCompactSummary') \
                        or o.get('promptSource') == 'system':
                    continue
                entry = entry or str(o.get('entrypoint') or '')
                cwd = cwd or str(o.get('cwd') or '')
                content = (o.get('message') or {}).get('content')
                if isinstance(content, list) and any(
                        isinstance(b, dict) and b.get('type') == 'tool_result' for b in content):
                    continue
                mine = o['type'] == 'user'
                text = typed(_blocks(content)) if mine else _blocks(content).strip()
                if not text:
                    continue
                found.append(row(text, epoch(o.get('timestamp')), 'claude-code', chat,
                                 'me' if mine else 'assistant', mine))
        # Apps built on Claude Code are 'sdk' too: only a session with one prompt is a script.
        prompts = {r['text'] for r in found if r['mine']}
        if in_temp(cwd) or (entry.startswith('sdk') and len(prompts) < 2):
            for r in found:
                if scripted < LIMIT_MINE:
                    scripted += r['mine']
                    out.append(dict(r, auto=True))
        else:
            for r in found:
                budget.take(r, out)
    return out


def read_codex(items, me):
    out, budget = [], _Budget()
    for it in _newest_first(items):
        if budget.full():
            break
        chat = it.stem()
        events, responses, assistant = [], [], []
        with it.open() as f:
            for raw in f:
                if b'user_message' not in raw and b'"role"' not in raw:
                    continue
                try:
                    o = json.loads(raw)
                except ValueError:
                    continue
                p = o.get('payload') if isinstance(o.get('payload'), dict) else o
                ts = epoch(o.get('timestamp'))
                if p.get('type') == 'user_message':
                    events.append((str(p.get('message') or '').strip(), ts))
                elif p.get('role') in ('user', 'assistant'):
                    text = _blocks(p.get('content'), ('text', 'input_text', 'output_text')).strip()
                    (responses if p['role'] == 'user' else assistant).append((text, ts))
        # The same prompt is often logged both ways: use one of them.
        for text, ts in events or responses:
            text = typed(text)
            if text:
                budget.take(row(text, ts, 'codex', chat, 'me', True), out)
        for text, ts in assistant:
            if text:
                budget.take(row(text, ts, 'codex', chat, 'assistant', False), out)
    return out


# -- chat assistants' exports -----------------------------------------------

def read_claude_export(items, me):
    out = []
    for it in items:
        for n, conv in enumerate(it.json() or []):
            chat = str(conv.get('uuid') or conv.get('name') or n)
            for m in conv.get('chat_messages') or []:
                text = (m.get('text') or _blocks(m.get('content'))).strip()
                mine = m.get('sender') == 'human'
                if text:
                    out.append(row(text, epoch(m.get('created_at')), 'claude.ai', chat,
                                   'me' if mine else 'assistant', mine))
    return out


def read_chatgpt(items, me):
    out = []
    for it in items:
        for n, conv in enumerate(it.json() or []):
            chat = str(conv.get('conversation_id') or conv.get('id') or conv.get('title') or n)
            for node in (conv.get('mapping') or {}).values():
                m = (node or {}).get('message') or {}
                role = (m.get('author') or {}).get('role')
                if role not in ('user', 'assistant') \
                        or (m.get('metadata') or {}).get('is_visually_hidden_from_conversation'):
                    continue
                parts = (m.get('content') or {}).get('parts') or []
                text = '\n'.join(p for p in parts if isinstance(p, str)).strip()
                if text:
                    out.append(row(text, epoch(m.get('create_time')), 'chatgpt', chat,
                                   'me' if role == 'user' else 'assistant', role == 'user'))
    out.sort(key=lambda r: r['ts'])
    return out


# -- team and personal chats ------------------------------------------------

def _slack_text(text, names):
    def entity(m):
        body, _, label = m.group(1).partition('|')
        if body.startswith('@'):
            return '@' + (label or names.get(body[1:], 'someone'))
        if body.startswith('#'):
            return '#' + (label or 'channel')
        if body.startswith('!'):
            return '@' + (label or body[1:].split('^')[0])
        return body
    text = re.sub(r'<([^<>]*)>', entity, text)
    return text.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')


def read_slack_export(items, me):
    names, users = {}, []
    for it in items:
        if it.low == 'users.json':
            users = it.json() or []
    wanted = {m.strip().lower() for m in (me or [])}
    mine = set()
    for u in users:
        profile = u.get('profile') or {}
        names[u.get('id')] = profile.get('real_name') or u.get('real_name') or u.get('name') or ''
        forms = (u.get('id'), u.get('name'), u.get('real_name'),
                 profile.get('display_name'), profile.get('real_name'))
        if wanted & {f.lower() for f in forms if f}:
            mine.add(u.get('id'))
    out, senders = [], Counter()
    for it in items:
        if not re.match(r'^\d{4}-\d{2}-\d{2}\.json$', it.base):
            continue
        chat = it.parent() or it.label
        for m in it.json() or []:
            if not isinstance(m, dict) or m.get('subtype') or not m.get('user'):
                continue
            uid = m['user']
            if uid.lower() in wanted:
                mine.add(uid)
            who = names.get(uid) or uid
            senders[who] += 1
            text = _slack_text(m.get('text') or '', names).strip()
            if text:
                out.append(row(text, epoch(m.get('ts')), 'slack', chat, who, uid))
    if not mine:
        raise NeedMe('slack', senders, 'NAME_OR_USER_ID')
    for r in out:
        r['mine'] = r['mine'] in mine
    return out


WA_BRACKET = re.compile(r'^\[(?P<stamp>\d[^\]]{5,40})\]\s*(?P<who>[^:]{1,60}):\s?(?P<text>.*)$')
WA_DASH = re.compile(
    r'^(?P<stamp>\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4},?\s+\d{1,2}[:.]\d{2}(?::\d{2})?(?:\s?[APap]\.?\s?[Mm]\.?)?)'
    r'\s+-\s+(?P<rest>.*)$')
WA_MEDIA = re.compile(r'^<[^>]{0,40}(omitted|tidak disertakan|omitido)>$|'
                      r'^(image|video|audio|sticker|document|GIF|Contact card) omitted$|'
                      r'^<attached: .*>$|^(This message was deleted|Pesan ini telah dihapus)\.?$|'
                      r'^(You deleted this message|null)\.?$', re.I)


def _wa_stamp(stamp):
    nums = re.findall(r'\d+', stamp)[:6]
    if len(nums) < 5:
        return None
    half = re.search(r'([ap])\.?\s?m', stamp, re.I)
    return [int(n) for n in nums] + [0] * (6 - len(nums)), half and half.group(1).lower()


def _wa_time(stamp, month_first):
    if not stamp:
        return 0.0
    (a, b, c, hour, minute, second), half = stamp
    if a > 31:                                    # year first
        year, month, day = a, b, c
    else:
        day, month, year = (b, a, c) if month_first else (a, b, c)
    year += 2000 if year < 100 else 0
    if half:
        hour = hour % 12 + (12 if half == 'p' else 0)
    try:
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def read_whatsapp(items, me):
    parsed = []
    for it in items:
        chat = it.label if it.low == '_chat.txt' else it.stem()
        chat = re.sub(r'^WhatsApp Chat (with |- )?', '', chat)
        current = None
        for raw in it.text().split('\n'):
            # WhatsApp uses narrow no-break spaces and direction marks.
            line = unicodedata.normalize('NFKC', raw).replace('\u200e', '').replace('\u200f', '').rstrip('\r')
            m = WA_BRACKET.match(line)
            if m:
                who, text = m.group('who'), m.group('text')
            else:
                m = WA_DASH.match(line)
                if m:
                    who, sep, text = m.group('rest').partition(':')
                    if not sep or len(who) > 60:          # a system line
                        current = None
                        continue
                    text = text[1:] if text.startswith(' ') else text
            if m:
                current = None
                if WA_MEDIA.match(text.strip()) or not text.strip():
                    continue
                text = re.sub(r'\s*<This message was edited>$', '', text)
                current = row(text, _wa_stamp(m.group('stamp')), 'whatsapp', chat, who.strip(), False)
                parsed.append(current)
            elif current is not None:
                current['text'] += '\n' + line
    stamps = [r['ts'][0] for r in parsed if r['ts']]
    month_first = any(s[1] > 12 for s in stamps) and not any(s[0] > 12 for s in stamps)
    for r in parsed:
        r['text'] = r['text'].strip()
        r['ts'] = _wa_time(r['ts'], month_first)
    return pick_me('whatsapp', parsed, me)


def read_telegram(items, me):
    out, own_ids, ids = [], {str(m).strip().lower() for m in (me or [])}, []
    for it in items:
        data = it.json() or {}
        info = data.get('personal_information') or {}
        if info.get('user_id'):
            own_ids.add('user%s' % info['user_id'])
        chats = (data.get('chats') or {}).get('list') or ([data] if 'messages' in data else [])
        for n, c in enumerate(chats):
            chat = str(c.get('name') or c.get('id') or n)
            for m in c.get('messages') or []:
                if m.get('type') != 'message' or m.get('forwarded_from'):
                    continue
                text = m.get('text')
                if isinstance(text, list):
                    text = ''.join(p if isinstance(p, str) else p.get('text', '') for p in text)
                text = (text or '').strip()
                if text:
                    ids.append(str(m.get('from_id')).lower())
                    out.append(row(text, epoch(m.get('date_unixtime') or m.get('date')), 'telegram', chat,
                                   str(m.get('from') or m.get('from_id') or ''), False))
    mine = [r['who'] for r, i in zip(out, ids) if i in own_ids]
    return pick_me('telegram', out, list(me or []) + mine)


def read_discord(items, me):
    out = []
    for it in items:
        chat = it.parent() or it.stem()
        if it.low.endswith('.json'):
            msgs = it.json() or []
        else:
            msgs = list(csv.DictReader(io.StringIO(it.text(), newline='')))
        for m in msgs:
            text = str(m.get('Contents') or '').strip()
            if text:
                out.append(row(text, epoch(m.get('Timestamp')), 'discord', chat, 'me', True))
    return out


def _latin1(s):
    """Meta exports write UTF-8 bytes as if they were Latin-1."""
    try:
        return s.encode('latin-1').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


META_NOTICE = re.compile(r'^(.{0,60} sent an attachment\.|Liked a message|Reacted .* to your message)\s*$')


def read_meta(items, me):
    out, channel = [], 'messenger'
    for it in items:
        if 'instagram' in (it.label + '/' + it.name + '/' + (it.path or '')).lower():
            channel = 'instagram'
        data = it.json() or {}
        chat = it.parent() or _latin1(str(data.get('title') or it.label))
        for m in data.get('messages') or []:
            text = _latin1(str(m.get('content') or '')).strip()
            if not text or m.get('share') or META_NOTICE.match(text):
                continue
            out.append(row(text, epoch(m.get('timestamp_ms')), channel, chat,
                           _latin1(str(m.get('sender_name') or '')), False))
    for r in out:
        r['channel'] = channel
    out.sort(key=lambda r: r['ts'])
    return pick_me(channel, out, me)


# -- email ------------------------------------------------------------------

QUOTE_STARTS = [
    r'^On .{4,200}?(\n.{0,200}?)?wrote:\s*$',
    r'^Pada .{4,200}?(\n.{0,200}?)?menulis:\s*$',
    r'^-{2,}\s*(Forwarded message|Original Message|Pesan yang diteruskan|Pesan terusan).*$',
    r'^Begin forwarded message:\s*$',
    r'^From: .+\n(Sent|Date): .+$',
    r'^-- ?$',
    r'^_{10,}\s*$',
]
QUOTE_RE = re.compile('|'.join('(?:%s)' % p for p in QUOTE_STARTS), re.M | re.I)


def email_body(text):
    """Only what the sender typed: no quotes, forwards or signature."""
    text = text.replace('\r\n', '\n')
    m = QUOTE_RE.search(text)
    if m:
        text = text[:m.start()]
    return '\n'.join(l for l in text.split('\n') if not l.lstrip().startswith('>')).strip()


def read_email(items, me):
    import email
    from email import policy
    from email.utils import getaddresses, parsedate_to_datetime
    wanted = {m.strip().lower() for m in (me or []) if '@' in m}
    out, senders, n = [], Counter(), 0
    for it in items:
        data = it.read()
        if it.low.endswith('.eml'):
            chunks = [data]
        else:
            chunks = [c for c in re.split(rb'(?m)^From [^\r\n]*\r?\n', data) if c.strip()]
        for chunk in chunks:
            msg = email.message_from_bytes(chunk, policy=policy.default)
            try:
                froms = getaddresses([str(msg.get('From', ''))])
                address = froms[0][1].lower() if froms else ''
                part = msg.get_body(preferencelist=('plain',))
                body = email_body(part.get_content()) if part else ''
                subject = re.sub(r'^\s*((re|fwd?):\s*)+', '', str(msg.get('Subject', '')), flags=re.I)
            except (ValueError, LookupError, TypeError, AttributeError):
                continue
            try:
                ts = parsedate_to_datetime(str(msg.get('Date'))).timestamp()
            except (ValueError, TypeError):
                ts = 0.0
            n += 1
            if address:
                senders[address] += 1
            if body and address:
                out.append(row(body, ts, 'email', subject or str(n),
                               froms[0][0] or address, address in wanted))
    if out and not any(r['mine'] for r in out):
        raise NeedMe('email', senders, 'ADDRESS')
    return out


# -- social exports ---------------------------------------------------------

def _csv_rows(it):
    csv.field_size_limit(10 ** 7)
    lines = it.text().split('\n')
    start = 0
    # LinkedIn sometimes puts a notes block above the header.
    for i, line in enumerate(lines[:6]):
        up = line.upper()
        if 'CONVERSATION ID' in up or 'SHARECOMMENTARY' in up:
            start = i
    return list(csv.DictReader(io.StringIO('\n'.join(lines[start:]), newline='')))


def read_linkedin_dm(items, me):
    out = []
    for it in items:
        for m in _csv_rows(it):
            m = {(k or '').upper(): v for k, v in m.items()}
            text = (m.get('CONTENT') or '').strip()
            if text:
                out.append(row(text, epoch(m.get('DATE')), 'linkedin',
                               m.get('CONVERSATION ID') or it.stem(), (m.get('FROM') or '').strip(), False))
    return pick_me('linkedin', out, me)


def read_linkedin_posts(items, me):
    out = []
    for it in items:
        for n, m in enumerate(_csv_rows(it)):
            text = (m.get('ShareCommentary') or '').replace('""', '"').strip().strip('"')
            if text:                                       # empty commentary is a repost
                out.append(row(text, epoch(m.get('Date')), 'linkedin-post', 'post-%d' % n, 'me', True))
    return out


def _ytd(it):
    text = it.text()
    try:
        return json.loads(text[text.index('=') + 1:].strip().rstrip(';'))
    except ValueError:
        return []


def read_x(items, me):
    out, dms, own_ids = [], [], []
    for it in items:
        head = it.read(200)
        if b'window.YTD.account' in head:
            own_ids += [str(a.get('account', {}).get('accountId')) for a in _ytd(it)]
        elif b'window.YTD.tweet' in head:
            for t in _ytd(it):
                t = t.get('tweet', t)
                text = (t.get('full_text') or '').strip()
                if not text or text.startswith('RT @') or t.get('retweeted_status'):
                    continue
                text = re.sub(r'^(@\w+\s+)+', '', text)
                text = text.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')
                out.append(row(text, epoch(t.get('created_at')), 'x',
                               str(t.get('id_str') or len(out)), 'me', True))
        elif b'window.YTD.direct_message' in head:
            for c in _ytd(it):
                conv = c.get('dmConversation') or {}
                for m in conv.get('messages') or []:
                    m = m.get('messageCreate')
                    if m and (m.get('text') or '').strip():
                        dms.append(row(m['text'].strip(), epoch(m.get('createdAt')), 'x-dm',
                                       conv.get('conversationId'), str(m.get('senderId')), False))
    if dms:
        out += pick_me('x', dms, list(me or []) + own_ids, 'USER_ID')
    return out


# -- git and own texts ------------------------------------------------------

def _git(repo, *args):
    try:
        res = subprocess.run(['git', '-C', repo] + list(args), capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise SourceError('git could not be run on %s' % repo)
    return res.stdout.decode('utf-8', errors='replace')


def read_git(repo, me):
    wanted = [m.lower() for m in (me or [])]
    wanted.append(_git(repo, 'config', 'user.email').strip().lower())
    log = _git(repo, 'log', '--no-merges', '-n', str(LIMIT_OTHER), '--format=%at%x1f%an%x1f%ae%x1f%B%x1e')
    out, senders = [], Counter()
    name = os.path.basename(os.path.abspath(repo))
    for rec in log.split('\x1e'):
        parts = rec.strip().split('\x1f')
        if len(parts) != 4:
            continue
        ts, who, mail, body = parts
        body = re.sub(r'(?mi)^(co-authored-by|signed-off-by|reviewed-by|change-id):.*$|^\U0001F916 Generated with.*$',
                      '', body).strip()
        mine = mail.lower() in wanted or who.lower() in wanted
        senders['%s <%s>' % (who, mail)] += 1
        if body:
            out.append(row(body, epoch(ts), 'commit', name, who, mine))
    if out and not any(r['mine'] for r in out):
        raise NeedMe('git', senders, 'ADDRESS')
    return out


def read_texts(items, me):
    out = []
    single = len(items) == 1
    for it in items:
        ext = os.path.splitext(it.low)[1]
        if ext == '.jsonl':
            for line in it.text().split('\n'):
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if isinstance(o, dict) and isinstance(o.get('text'), str) and o['text'].strip():
                    out.append(row(o['text'].strip(), epoch(o.get('ts')),
                                   str(o.get('channel') or o.get('venue') or 'text'),
                                   str(o.get('chat') or it.stem()), 'me', True))
        elif ext == '.csv':
            for o in csv.DictReader(io.StringIO(it.text(), newline='')):
                o = {(k or '').lower(): v for k, v in o.items()}
                if (o.get('text') or '').strip():
                    out.append(row(o['text'].strip(), epoch(o.get('ts') or o.get('date')),
                                   'text', it.stem(), 'me', True))
        else:
            text = it.text().replace('\r\n', '\n')
            if ext == '.md':
                chunks = [re.sub(r'\A---\n.*?\n---\n', '', text, flags=re.S)]
            else:
                chunks = re.split(r'\n\s*\n', text) if single else [text]
            for chunk in chunks:
                if chunk.strip():
                    out.append(row(chunk.strip(), 0.0, 'text', it.stem(), 'me', True))
    return out


# -- detection --------------------------------------------------------------

READERS = {
    'claude-code': read_claude_code, 'codex': read_codex, 'claude-export': read_claude_export,
    'chatgpt': read_chatgpt, 'slack-export': read_slack_export, 'whatsapp': read_whatsapp,
    'telegram': read_telegram, 'discord': read_discord, 'meta': read_meta, 'email': read_email,
    'linkedin-dm': read_linkedin_dm, 'linkedin-posts': read_linkedin_posts, 'x': read_x,
    'texts': read_texts,
}


def detect(it):
    """The source kind of one file, from its name and first bytes. None when it is not one."""
    low = it.low
    ext = os.path.splitext(low)[1]
    if ext in ('.mbox', '.eml'):
        return 'email'
    if ext not in ('.json', '.jsonl', '.csv', '.js', '.txt', '.md', ''):
        return None
    head = it.read(HEAD)
    if ext == '.jsonl':
        if re.search(rb'"type":\s*"(session_meta|event_msg|response_item|turn_context)"', head):
            return 'codex'
        if re.search(rb'"(sessionId|isSidechain|parentUuid|leafUuid)":', head) or \
                re.search(rb'"type":\s*"(queue-operation|file-history-snapshot|summary)"', head):
            return 'claude-code'
        return 'texts' if b'"text"' in head else None
    if ext == '.json':
        if low == 'conversations.json':
            head = it.read(400000)
            if b'"chat_messages"' in head:
                return 'claude-export'
            return 'chatgpt' if b'"mapping"' in head else None
        if re.match(r'^message_\d+\.json$', low):
            return 'meta'
        if low == 'messages.json' and b'"Contents"' in head:
            return 'discord'
        if low == 'users.json':
            return 'slack-export'
        if re.match(r'^\d{4}-\d{2}-\d{2}\.json$', low):
            return 'slack-export' if re.search(rb'"(user|ts)":', head) else None
        if low == 'result.json' or b'"personal_information"' in head or \
                (b'"messages"' in head and b'"from_id"' in it.read(200000)):
            return 'telegram'
        return None
    if ext == '.js':
        starts = (b'window.YTD.tweet', b'window.YTD.direct_message', b'window.YTD.account')
        return 'x' if head.lstrip().startswith(starts) else None
    if ext == '.csv':
        up = head.decode('utf-8-sig', errors='replace').upper()
        if re.search(r'^"?ID"?,"?TIMESTAMP"?,"?CONTENTS', up):
            return 'discord'
        if 'CONVERSATION ID' in up and 'CONTENT' in up:
            return 'linkedin-dm'
        if 'SHARECOMMENTARY' in up:
            return 'linkedin-posts'
        return 'texts' if re.search(r'(^|,)"?TEXT"?(,|\r|\n)', up) else None
    text = head.decode('utf-8-sig', errors='replace')
    if head.startswith(b'From ') and re.search(r'(?m)^(Subject|From|Date): ', text):
        return 'email'
    if ext == '':
        return None
    if ext == '.txt':
        lines = [unicodedata.normalize('NFKC', l).replace('\u200e', '') for l in text.split('\n')[:40]]
        if any(WA_BRACKET.match(l) or WA_DASH.match(l) for l in lines):
            return 'whatsapp'
    return 'texts'


def read_path(path, me=None):
    """(kinds, rows) for one path."""
    if not os.path.exists(path):
        raise SourceError('no such file or folder: %s' % path)
    if os.path.isdir(path) and os.path.exists(os.path.join(path, '.git')):
        return ['git'], read_git(path, me)
    groups = {}
    for it in walk(path):
        try:
            kind = detect(it)
        except (OSError, zipfile.BadZipFile, RuntimeError):
            continue
        if kind:
            groups.setdefault(kind, []).append(it)
    # An export holds READMEs and side files: plain texts count only when nothing else is there.
    if len(groups) > 1:
        groups.pop('texts', None)
    if not groups:
        raise SourceError('no messages found in %s: see references/sources.md for the formats' % path)
    rows = []
    for kind, items in sorted(groups.items()):
        rows += READERS[kind](items, me)
    return sorted(groups), rows


def local_sources(env=None):
    """Sources that need no export: (kind, folder, items)."""
    env = os.environ if env is None else env
    home = os.path.expanduser('~')
    found = []
    claude = os.path.join(env.get('CLAUDE_CONFIG_DIR') or os.path.join(home, '.claude'), 'projects')
    codex = os.path.join(env.get('CODEX_HOME') or os.path.join(home, '.codex'), 'sessions')
    if os.path.isdir(claude):
        items = []
        for project in sorted(os.listdir(claude)):
            folder = os.path.join(claude, project)
            if os.path.isdir(folder):
                items += [Item(n, path=os.path.join(folder, n)) for n in sorted(os.listdir(folder))
                          if n.endswith('.jsonl')]
        if items:
            found.append(('claude-code', claude, items))
    if os.path.isdir(codex):
        items = [i for i in walk(codex) if i.low.endswith('.jsonl')]
        if items:
            found.append(('codex', codex, items))
    return found
