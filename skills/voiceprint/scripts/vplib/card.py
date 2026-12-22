# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""The voice card and the brief. Only lines the data supports."""
import os
import time

from . import clean, cli, legacy, store

CARD_TOKENS, BRIEF_TOKENS = 450, 650
LANGS = {'en': 'English', 'id': 'Indonesian', 'es': 'Spanish', 'pt': 'Portuguese', 'fr': 'French',
         'de': 'German', 'it': 'Italian', 'tr': 'Turkish', 'vi': 'Vietnamese', 'pl': 'Polish',
         'nl': 'Dutch', 'tl': 'Tagalog'}


def language_shares(stats):
    """Shares among the messages whose language could be told."""
    known = {k: v for k, v in stats.get('languages', {}).items() if k != 'unknown'}
    total = sum(known.values())
    if total < 20:
        return []
    out = [(k, int(round(100 * v / total))) for k, v in known.items()]
    return sorted([kv for kv in out if kv[1] >= 5], key=lambda kv: -kv[1])[:3]


def chars_per_token(stats):
    return 3 if dict(language_shares(stats)).get('id', 0) >= 40 else 4


def _span(stats):
    first = [s['first'] for s in stats['sources'].values() if s.get('first')]
    last = [s['last'] for s in stats['sources'].values() if s.get('last')]
    if not first:
        return ''
    a, b = (time.strftime('%B %Y', time.gmtime(t)) for t in (min(first), max(last)))
    return ', %s' % (a if a == b else '%s to %s' % (a, b))


def head(profile, names, rules):
    """Every card line above the real messages."""
    st = profile['stats']
    n, h, length = st['messages'], st['habits'], st['length']
    who = 'HOW THEY WRITE' if profile['name'] == 'me' else 'HOW %s WRITES' % profile['name'].upper()
    out = ['%s. Measured from %s of their own messages (%s%s).' % (
        who, format(n, ','), ', '.join(profile['sources']), _span(st))]
    out.append('Length: half are under %d characters, 3 in 4 under %d.' % (length['median'] + 1, length['p75'] + 1))
    if rules:
        out.append('Their own rules (these beat the numbers below):')
        out += ['%d. %s' % (i + 1, r) for i, r in enumerate(rules)]
    if n < 30:
        out.append('Only %d messages: too few to state habits. Copy the real messages.' % n)
        return out
    if st['sentences'].get('per_message_p75', 0) <= 1:
        out.append('One thought per message: 3 in 4 are a single sentence.')
    always, often, never = [], [], []
    caps = st['capitals']
    for key, text in (('starts_lower', 'start with a small letter'), ('starts_capital', 'start with a capital')):
        share = caps.get(key, 0)
        if share >= 85:
            always.append('%s (%d%%)' % (text, round(share)))
        elif share >= 55:
            often.append('%s (%d%%)' % (text, round(share)))
    if h['full_stop'] <= 10:
        always.append('no full stop at the end (%d%%)' % round(100 - h['full_stop']))
    elif h['full_stop'] >= 85:
        always.append('end with a full stop (%d%%)' % round(h['full_stop']))
    if h['question'] >= 20:
        often.append('ask a question (%d%%)' % round(h['question']))
    for e in st['theirs']['endings'][:2]:
        share = 100.0 * e['uses'] / n
        if share >= 8 and cli.redact(e['text'], names) == e['text']:
            often.append('end a sentence with "%s" (%d%%)' % (e['text'], min(99, round(share))))
    for name, share in list(st['laughter'].items())[:2]:
        if share >= 5:
            often.append('laugh as "%s" (%d%%)' % (name, round(share)))
    if h['emoji'] >= 15 and st['emoji']:
        often.append('use emoji (%d%%): %s' % (round(h['emoji']), ' '.join(st['emoji'][:5])))
    if n >= 50:
        for key, text in (('bullets', 'bullet lists'), ('bold', 'bold'), ('heading', 'headings'),
                          ('em_dash', 'em-dash'), ('double_exclamation', 'two exclamation marks'),
                          ('exclamation', 'exclamation marks'), ('emoji', 'emoji'),
                          ('greeting', 'a greeting first'), ('signoff', 'a sign-off')):
            if h[key] <= 2 and not (key == 'double_exclamation' and h['exclamation'] <= 2):
                never.append(text)
    for label, items in (('Always', always), ('Often', often)):
        if items:
            out.append('%s: %s.' % (label, ', '.join(items)))
    if never:
        out.append('Never or almost never: %s.' % ', '.join(never))
    for label, key, cap in (('Their words', 'words', 8), ('Their phrases', 'phrases', 4)):
        items = ['"%s"' % i['text'] for i in st['theirs'][key]
                 if cli.redact(i['text'], names) == i['text']][:cap]
        if items:
            out.append('%s: %s.' % (label, ', '.join(items)))
    opens = ['"%s"' % o['opener'] for o in st['openers']
             if o['pct'] >= 3 and o['count'] >= 3 and cli.redact(o['opener'], names) == o['opener']][:4]
    if opens:
        out.append('Often open with: %s.' % ', '.join(opens))
    langs = language_shares(st)
    if langs:
        out.append('Languages: %s.' % ', '.join('%s %d%%' % (LANGS.get(k, k), v) for k, v in langs))
    return out


def names_of(profile):
    return profile.get('names', []) + profile.get('me', [])


def sample_line(row, names, raw, limit=160):
    text = row['text'] if raw else cli.redact(row['text'], names)
    text = ' / '.join(p.strip() for p in text.splitlines() if p.strip())
    return '- ' + (text if len(text) <= limit else text[:limit].rsplit(' ', 1)[0] + ' ...')


def render(profile, rows, rules, channel=None, raw=False):
    """The card, under CARD_TOKENS. Real messages go first when it is too long."""
    names = [] if raw else names_of(profile)
    lines = head(profile, names, rules)
    pool = clean.unique_texts(rows)
    if channel:
        pool = [r for r in pool if r.get('channel') == channel] or pool
    samples = [sample_line(r, names, raw) for r in cli.varied(pool, 6)]
    limit = (CARD_TOKENS - 1) * chars_per_token(profile['stats'])

    def text():
        return '\n'.join(lines + (['Real messages:'] + samples if samples else []))
    while samples and len(text()) > limit:
        samples.pop()
    return text()[:limit]


def brief(profile, rows, rules, subject, channel=None, raw=False):
    """The card lines plus the 6 to 8 nearest real messages for this subject."""
    names = [] if raw else names_of(profile)
    budget = (BRIEF_TOKENS - 1) * chars_per_token(profile['stats'])
    pool = clean.unique_texts(rows)
    here = [r for r in pool if r.get('channel') == channel] if channel else []
    picked = cli.nearest(pool, subject, channel, 8)
    if len(picked) < 6:
        have = {r['text'] for r in picked}
        picked += [r for r in cli.varied(here or pool, 8) if r['text'] not in have][:6 - len(picked)]
    use_channel = len(here) >= 20
    lens = sorted(len(r['text']) for r in (here if use_channel else rows))
    out = ['\n'.join(head(profile, names, rules))[:budget - 600],
           'This one%s: keep it under %d characters (3 in 4 of theirs are).' % (
               ' (%s)' % channel if use_channel else '', legacy.percentile(lens, 75) + 1),
           'Closest real messages (copy the voice, not the facts):']
    size = len('\n'.join(out))
    for r in picked[:8]:
        line = sample_line(r, names, raw)
        if size + len(line) + 1 > budget:
            break
        out.append(line)
        size += len(line) + 1
    return '\n'.join(out)


def write_card(folder, profile, rows):
    text = render(profile, rows, store.read_rules(folder))
    store.write_text(os.path.join(folder, store.CARD), text + '\n')
    return text


def cmd_brief(args, script):
    folder = store.profile_dir(args.name, args.home)
    profile = store.read_profile(folder)
    if not profile or 'habits' not in profile.get('stats', {}):
        raise cli.Stop(cli.no_profile(args.name, script), 2)
    text = brief(profile, store.read_rows(folder, store.CORPUS), store.read_rules(folder),
                 args.subject, args.channel, args.raw)
    cli.emit(args, {'brief': text}, text)
    return 0
