# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""quick, learn, profiles, forget, samples."""
import argparse
import json
import math
import os
import re
from collections import Counter

from . import __version__, clean, legacy, store

NEXT_BEST = 'a WhatsApp or Slack export'


class Stop(Exception):
    def __init__(self, text, code=1):
        Exception.__init__(self, text)
        self.code = code


def _command(script, cmd, args, extra=''):
    paths = ''.join(' "%s"' % p for p in args.paths)
    name = '' if args.name == 'me' else ' --as %s' % args.name
    keep = ' --home "%s"' % args.home if args.home else ''
    return 'python "%s" %s%s%s%s%s' % (script, cmd, paths, name, keep, extra)


def no_profile(name, script):
    return 'no profile "%s". Run: python "%s" quick PATH%s\nPATH is a chat export, a mail file or a folder of ' \
           'texts they wrote. Without PATH it reads their own prompts to coding agents: ask them first.' % (
               name, script, '' if name == 'me' else ' --as ' + name)


def emit(args, data, text):
    print(json.dumps(data, ensure_ascii=False, separators=(',', ':')) if args.json else text)


def _collect(args, me):
    """(kinds, rows) from the given paths, or from local sources when there is none."""
    from . import sources
    kinds, rows = [], []
    if not args.paths:
        found = sources.local_sources()
        if not found:
            raise Stop('no local source found. Give a path: quick <export file, folder or zip>', 2)
        for kind, folder, items in found:
            print('using %s in %s' % (kind, folder))
            kinds.append(kind)
            rows += sources.READERS[kind](items, me)
        return kinds, rows
    for path in args.paths:
        if path == 'slack':                    # the live token source of 1.0
            old = argparse.Namespace(token=None, max_pages=15)
            kinds.append('slack')
            rows += [sources.row(sources._slack_text(m['text'], {}), m['ts'], 'slack', m['venue'] or '', 'me', True)
                     for m in legacy.ingest_slack(old)]
            continue
        k, r = sources.read_path(path, me)
        kinds += k
        rows += r
    return kinds, rows


FROM_SCRIPTS = 'prompts from scripts'


def build(args, script):
    from . import card, measure, score, sources
    cmd = args.cmd
    folder = store.profile_dir(args.name, args.home)
    old = store.read_profile(folder)
    if cmd == 'learn' and not old:
        raise Stop('no profile "%s" yet. Start with: %s' % (args.name, _command(script, 'quick', args)), 2)
    known = list((old or {}).get('me') or [])
    me = sources.Typed(args.me) if args.me else known
    try:
        kinds, rows = _collect(args, me)
    except sources.NeedMe as e:
        lines = ['no sender is called %s. ' % ' or '.join('"%s"' % m for m in args.me) if args.me else '']
        lines[0] += str(e)
        lines += ['  %6d  %s' % (n, s) for s, n in e.senders.most_common(20)]
        if len(e.senders) > 20:
            lines.append('  and %d more' % (len(e.senders) - 20))
        lines.append('run: ' + _command(script, cmd, args, ' --me "%s"' % e.hint) + (
            '  (--me can be repeated)' if len(args.paths) > 1 else ''))
        raise Stop('\n'.join(lines), 2)
    if not any(r['mine'] for r in rows):
        raise Stop('no message of yours in %s%s' % (
            ', '.join(args.paths) or ', '.join(kinds),
            '. The profile "%s" stays as it was (%d messages)' % (args.name, old['stats']['messages'])
            if old else ''), 2)

    scripted = sum(1 for r in rows if r['mine'] and r.get('auto'))
    if args.keep_automated:
        scripted = 0
    else:
        rows = [r for r in rows if not r.get('auto')]
    for r in rows:
        r.pop('auto', None)

    mine = [r for r in rows if r['mine']]
    mine_chats = {(r['channel'], r['chat']) for r in mine}
    other = clean.clean_contrast([r for r in rows if not r['mine']
                                  and (r['channel'], r['chat']) in mine_chats])
    ai = 0
    if args.exclude_scan:
        missing = [d for d in args.exclude_scan if not os.path.isdir(d)]
        if missing:
            raise Stop('--exclude-scan paths do not exist: %s' % ', '.join(missing))
        legacy.flag_ai_drafted(mine, args.exclude_scan, 9)
        ai = sum(1 for r in mine if r.get('ai_drafted') is True)
        mine = [r for r in mine if r.get('ai_drafted') is not True]

    before = store.read_rows(folder, store.CORPUS)
    merged = store.merge(before, mine)
    kept, dropped = clean.clean(merged, args.keep_suspects)
    if ai:
        dropped['ai-drafted'] = ai
    if scripted:
        dropped[FROM_SCRIPTS] = scripted
    if not kept:
        raise Stop('no message of yours is left after cleaning (%s)%s' % (dict(dropped), (
            '. --keep-automated keeps prompts from scripts' if scripted else '')), 2)
    contrast = store.merge(store.read_rows(folder, store.CONTRAST), other)[-2 * sources.LIMIT_OTHER:]

    store.ensure(args.name, args.home)
    store.write_rows(folder, store.CORPUS, kept)
    store.write_rows(folder, store.CONTRAST, contrast)
    all_kinds = sorted(set(kinds) | set((old or {}).get('sources') or []))
    names = set((old or {}).get('names') or [])
    names.update(r['who'] for r in rows if r['who'] not in ('me', 'assistant') and r['who'])
    used_me = {m for m in known + list(me) if m} | {r['who'] for r in rows if r['mine'] and r['who'] != 'me'}
    stats = measure.measure(kept, contrast or score.shipped())
    model, off = train_score(kept, contrast, stats)
    store.write_score(folder, model)
    summary = {'off': off} if off else {k: model[k] for k in ('trained_on', 'own_median', 'assistant_median')}
    store.write_profile(folder, {'version': __version__, 'name': args.name, 'me': sorted(used_me),
                                 'names': sorted(names), 'sources': all_kinds, 'score': summary,
                                 'stats': stats})
    text = card.write_card(folder, store.read_profile(folder), kept)
    report(args, script, folder, all_kinds, kept, contrast, dropped, stats, summary, text,
           len(kept) - len(before) if old else None)
    return 0


def train_score(kept, contrast, stats):
    """(model, None), or (None, why there is no score)."""
    from . import score
    assistant = [r['text'] for r in contrast if r.get('who') == 'assistant']
    known = [(v, k) for k, v in stats['languages'].items() if k != 'unknown']
    share, top = max(known) if known else (0, '')
    if top not in ('en', 'id', '') and share >= 30 and len(assistant) < score.MIN_HISTORY:
        return None, 'no assistant examples in their main language (%s)' % top
    return score.train([r['text'] for r in kept], assistant)


def report(args, script, folder, kinds, kept, contrast, dropped, stats, summary, card_text, new=None):
    path = os.path.join(folder, store.PROFILE)
    agent_only = set(kinds) <= {'claude-code', 'codex'}
    if args.json:
        emit(args, {'profile': args.name, 'path': path, 'sources': kinds, 'messages': len(kept),
                    'contrast': len(contrast), 'dropped': dict(dropped), 'agent_only': agent_only,
                    'length': stats['length'], 'score': summary, 'card': card_text,
                    **({} if new is None else {'new': max(new, 0)})}, '')
        return
    print('%s: %d messages of yours (%s)%s, %d from others for contrast' % (
        args.name, len(kept), ', '.join(kinds),
        '' if new is None else ', %d new' % new if new > 0 else ', nothing new this time', len(contrast)))
    rest = [(k, n) for k, n in dropped.most_common() if k != FROM_SCRIPTS]
    if rest:
        print('set aside: ' + ', '.join('%d %s' % (n, k) for k, n in rest))
    if dropped.get(FROM_SCRIPTS):
        print('%d %s set aside (--keep-automated keeps them)' % (dropped[FROM_SCRIPTS], FROM_SCRIPTS))
    print('\n%s\n' % card_text)
    if 'off' in summary:
        print('no style score: %s' % summary['off'])
    else:
        print('style score ready: your own messages land near %d, assistant text near %d' % (
            summary['own_median'], summary['assistant_median']))
    if agent_only:
        print('note: these are prompts typed to an agent, not messages to people. Best next source: %s.' % NEXT_BEST)
    if len(kept) < 30:
        print('warning: under 30 messages, too few to judge a draft')
    if stats['drift']['warn']:
        print('warning: newer messages are much longer than older ones (%d against %d). Your writing '
              'changed, or AI drafts are in the corpus.' % (stats['drift']['newer_median'], stats['drift']['older_median']))
    print('saved: %s' % path)
    print('next: python "%s" brief "what you want to say"%s' % (
        script, '' if args.name == 'me' else ' --as ' + args.name))


# -- samples ----------------------------------------------------------------

def redact(text, names):
    text = clean.URL_RE.sub('[link]', text)
    text = re.sub(r'\b[\w.+-]+@[\w-]+\.[\w.-]+\b', '[name]', text)
    text = re.sub(r'(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)', '[phone]', text)
    text = re.sub(r'\d{6,}', '[number]', text)
    parts = set()
    for name in names:
        parts.add(name)
        parts.update(p for p in name.split() if len(p) >= 3)
    for part in sorted(parts, key=len, reverse=True):
        text = re.sub(r'(?i)(?<!\w)@?%s(?!\w)' % re.escape(part), '[name]', text)
    return text


def nearest(rows, query, channel, n):
    """BM25 over the corpus, the same channel first."""
    docs = [legacy.tokens(r['text']) for r in rows]
    avg = sum(map(len, docs)) / float(len(docs) or 1) or 1.0
    df = Counter(w for d in docs for w in set(d))
    scored = []
    for r, d in zip(rows, docs):
        tf = Counter(d)
        score = sum(math.log(1 + (len(docs) - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * 2.2
                    / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg))
                    for w in set(legacy.tokens(query)) if tf[w])
        if score:
            scored.append((bool(channel) and r.get('channel') == channel, score, len(scored), r))
    return [r for _, _, _, r in sorted(scored, key=lambda s: s[:3], reverse=True)[:n]]


def varied(rows, n):
    """Different length bands, openers, question or not. The newer half first."""
    if not rows:
        return []
    cut = legacy.percentile(sorted(r.get('ts') or 0 for r in rows), 50)
    order = sorted(rows, key=lambda r: (r.get('ts') or 0) < cut)
    lens = sorted(len(r['text']) for r in rows)
    edges = [legacy.percentile(lens, p) for p in (25, 50, 75, 90)]
    buckets = {}
    for r in order:
        band = sum(len(r['text']) > e for e in edges)
        if len(r['text']) <= max(edges[-1], 1) * 2:
            buckets.setdefault((band, '?' in r['text']), []).append(r)
    out, openers = [], set()
    while len(out) < n and any(buckets.values()):
        for k in sorted(buckets):
            while buckets[k]:
                r = buckets[k].pop(0)
                opener = ' '.join(legacy.tokens(r['text'])[:1])
                if opener not in openers or len(openers) >= n:
                    openers.add(opener)
                    out.append(r)
                    break
            if len(out) >= n:
                break
        else:
            openers.clear()
    return out


def cmd_samples(args, script):
    folder = store.profile_dir(args.name, args.home)
    profile = store.read_profile(folder)
    if not profile:
        raise Stop(no_profile(args.name, script), 2)
    rows = clean.unique_texts(store.read_rows(folder, store.CORPUS))
    if args.channel and not args.like:
        rows = [r for r in rows if r.get('channel') == args.channel]
    picked = nearest(rows, args.like, args.channel, args.n) if args.like else varied(rows, args.n)
    names = [] if args.raw else profile.get('names', []) + profile.get('me', [])
    texts = [r['text'] if args.raw else redact(r['text'], names) for r in picked]
    if args.json:
        print(json.dumps({'samples': texts}, ensure_ascii=False, separators=(',', ':')))
    elif not texts:
        print('no message matches')
    else:
        print('\n'.join('- ' + t.replace('\n', ' / ') for t in texts))
    return 0


def cmd_profiles(args, script):
    out = []
    for name in store.list_profiles(args.home):
        p = store.read_profile(store.profile_dir(name, args.home))
        out.append({'name': name, 'messages': p['stats']['messages'], 'sources': p['sources']})
    if args.json:
        print(json.dumps({'home': store.home(args.home), 'profiles': out}, separators=(',', ':')))
    elif not out:
        print('no profiles in %s. Start with: python "%s" quick PATH' % (store.home(args.home), script))
    else:
        for p in out[:20]:
            print('%s: %d messages (%s)' % (p['name'], p['messages'], ', '.join(p['sources'])))
        if len(out) > 20:
            print('and %d more' % (len(out) - 20))
    return 0


def cmd_forget(args, script):
    folder = store.profile_dir(args.profile, args.home)
    if not os.path.isdir(folder):
        raise Stop('no profile "%s"' % args.profile, 2)
    if not args.yes:
        raise Stop('this deletes %s. To do it: python "%s" forget %s --yes' % (folder, script, args.profile), 2)
    store.forget(args.profile, args.home)
    print('deleted profile %s' % args.profile)
    return 0


def cmd_brief(args, script):
    from . import card
    return card.cmd_brief(args, script)


def parser(doc):
    base = argparse.ArgumentParser(add_help=False)
    base.add_argument('--home', help='profile store (default ~/.voiceprint)')
    p = argparse.ArgumentParser(prog='voiceprint', description=doc,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    for name, helptext in (('quick', 'find the source, read, clean, measure, save'),
                           ('learn', 'add a source to a profile')):
        c = sub.add_parser(name, parents=[base], help=helptext)
        c.add_argument('paths', nargs='*', metavar='PATH', help='file, folder, zip, git repo, or "slack"')
        c.add_argument('--me', action='append', help='your name, address or id in the export')
        c.add_argument('--as', dest='name', default='me', help='profile name')
        c.add_argument('--exclude-scan', nargs='+', metavar='DIR', help='folders with AI drafts')
        c.add_argument('--keep-suspects', action='store_true', help='keep messages that look machine-written')
        c.add_argument('--keep-automated', action='store_true', help='keep prompts that scripts typed')
        c.add_argument('--json', action='store_true')
        c.set_defaults(func=build)
    c = sub.add_parser('samples', parents=[base], help='real messages, varied or nearest')
    c.add_argument('--like', metavar='TEXT')
    c.add_argument('--channel')
    c.add_argument('-n', type=int, default=8)
    c.add_argument('--as', dest='name', default='me')
    c.add_argument('--raw', action='store_true', help='no redaction')
    c.add_argument('--json', action='store_true')
    c.set_defaults(func=cmd_samples)
    c = sub.add_parser('profiles', parents=[base], help='list profiles')
    c.add_argument('--json', action='store_true')
    c.set_defaults(func=cmd_profiles)
    c = sub.add_parser('forget', parents=[base], help='delete a profile')
    c.add_argument('profile')
    c.add_argument('--yes', action='store_true')
    c.set_defaults(func=cmd_forget)
    c = sub.add_parser('brief', parents=[base], help='what to read before writing one message')
    c.add_argument('subject', help='what you want to say')
    c.add_argument('--channel')
    c.add_argument('--as', dest='name', default='me')
    c.add_argument('--raw', action='store_true', help='no redaction')
    c.add_argument('--json', action='store_true')
    c.set_defaults(func=cmd_brief)
    from . import check, extra
    extra.add_parsers(sub, base)
    c = sub.add_parser('check', parents=[base], help='hold a draft against the voice')
    c.add_argument('files', nargs='*', metavar='FILE', help='draft files (default: stdin)')
    c.add_argument('--file', action='append', default=[], dest='files_flag', help=argparse.SUPPRESS)
    c.add_argument('--text')
    c.add_argument('--jsonl', action='store_true', help='one draft per line, plain words or {"text": "..."}')
    c.add_argument('--as', dest='name', default='me')
    c.add_argument('--channel')
    c.add_argument('--fix', action='store_true', help='print the draft with the mechanical fixes')
    c.add_argument('--diff', action='store_true', help='show what --fix changes')
    c.add_argument('--max-chars', type=int)
    c.add_argument('--all', action='store_true', help='every remark')
    c.add_argument('--json', action='store_true')
    c.set_defaults(func=check.cmd_check)
    return p


def main(argv, doc, script):
    args = parser(doc).parse_args(argv)
    if getattr(args, 'files_flag', None):
        args.files = args.files + args.files_flag
    try:
        return args.func(args, script)
    except Stop as e:
        print(str(e))
        return e.code
    except Exception as e:
        from . import sources
        if not isinstance(e, (sources.SourceError, ValueError, OSError)):
            raise
        print('voiceprint: %s' % e)
        return 1
