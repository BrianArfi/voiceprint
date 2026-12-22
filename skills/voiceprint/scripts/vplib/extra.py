# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""card, rules, diff and demo."""
import calendar
import os
import re
import time

from . import check, clean, cli, store

MAX_RULES = 20
QUESTIONS = ('How do they ask for something?', 'Say no?', 'Say sorry?', 'Thank someone?', 'Give bad news?',
             'Open a message?', 'Close one?', 'When do they switch language?')
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'assets')
LABELS = {'greeting': 'open with a greeting', 'signoff': 'sign off', 'em_dash': 'use an em-dash',
          'exclamation': 'use "!"', 'double_exclamation': 'use "!!"', 'emoji': 'use emoji',
          'full_stop': 'end with a full stop', 'bold': 'use bold', 'heading': 'use headings',
          'bullets': 'use bullet lists', 'question': 'ask a question', 'starts_lower': 'start with a small letter'}


def add_parsers(sub, base):
    c = sub.add_parser('card', parents=[base], help='print the voice card')
    c.add_argument('--full', action='store_true', help='every measured habit')
    c.add_argument('--channel')
    c.add_argument('--for', dest='target', choices=('chatgpt', 'gemini', 'cursor', 'agents'))
    c.add_argument('--raw', action='store_true', help='no redaction')
    c.set_defaults(func=cmd_card)
    r = sub.add_parser('rules', parents=[base], help='rules you state yourself')
    r.add_argument('action', nargs='?', choices=('add', 'list', 'remove'))
    r.add_argument('value', nargs='?', help='the rule to add, or the number to remove')
    r.add_argument('--add', metavar='RULE')
    r.add_argument('--remove', type=int, metavar='N')
    r.add_argument('--list', action='store_true')
    r.add_argument('--kit', action='store_true', help='samples and questions, to write rules from')
    r.add_argument('--rules-from', metavar='FILE', help='read a list, for example your style guide')
    r.set_defaults(func=cmd_rules)
    d = sub.add_parser('diff', parents=[base], help='what changed in the voice')
    d.add_argument('profiles', nargs='*', metavar='PROFILE', help='two profiles, or one with --date')
    d.add_argument('--date', help='before and after YYYY-MM-DD')
    d.add_argument('--months', type=int, help='the last N months against the time before (default 6)')
    d.set_defaults(func=cmd_diff)
    m = sub.add_parser('demo', parents=[base], help='see it work on a made-up writer')
    m.add_argument('--lang', choices=('en', 'id'), default='en')
    m.set_defaults(func=cmd_demo)
    for p in (c, r, d):
        p.add_argument('--as', dest='name', default='me')
        p.add_argument('--json', action='store_true')
    m.add_argument('--json', action='store_true')


def full(profile):
    st = profile['stats']
    n = st['messages']
    out = ['Every measured habit (%s messages):' % format(n, ',')]
    out += ['  %s: %d (%d%%)' % (k.replace('_', ' '), v, round(100.0 * v / n)) for k, v in st.get('counts', {}).items()]
    out.append('  length: ' + ', '.join('%s %s' % kv for kv in st['length'].items()))
    out.append('  sentences: ' + ', '.join('%s %s' % kv for kv in st['sentences'].items()))
    for channel, part in st.get('by_channel', {}).items():
        out.append('  %s: %d messages, median %s characters' % (channel, part['n'], part['length']['median']))
    return '\n'.join(out)


def cmd_card(args, script):
    from . import card
    folder, profile = check.load(args.name, args.home, script, need=1)
    text = card.render(profile, store.read_rows(folder, store.CORPUS), store.read_rules(folder),
                       args.channel, args.raw)
    if args.target == 'chatgpt':
        lines = text.split('\n')
        while len('\n'.join(lines)) > 1500 and len(lines) > 1:
            lines.pop()
        text = '\n'.join(lines)[:1500]
    elif args.target:
        text = '## Writing voice\n\nWrite messages for this person like this.\n\n' + text
    if args.full:
        text += '\n\n' + full(profile)
    cli.emit(args, {'card': text}, text)
    return 0


def read_list(path):
    """The rules in a text file: one per line, bullets and numbers removed, headings skipped."""
    with open(path, encoding='utf-8-sig') as f:
        lines = f.read().splitlines()
    out, code = [], False
    for line in lines:
        line = line.strip()
        if line.startswith('```'):
            code = not code
            continue
        if code or not line or line.startswith('#') or line.endswith(':') or set(line) <= set('-=*_| '):
            continue
        line = re.sub(r'^(?:[-*+\u2022]|\d+[.)])\s+', '', line).strip()
        if line:
            out.append(line)
    return out


def cmd_rules(args, script):
    from . import card
    folder, profile = check.load(args.name, args.home, script, need=1)
    rules = store.read_rules(folder)
    add = [args.add] if args.add else []
    remove = args.remove
    if args.action == 'add':
        add.append(args.value or '')
    elif args.action == 'remove':
        remove = int(args.value) if (args.value or '').isdigit() else 0
    if args.rules_from:
        add += read_list(args.rules_from)
    add = [' '.join(r.split())[:200] for r in add]
    if args.action == 'add' and not any(add):
        raise cli.Stop('say the rule: python "%s" rules add "never use emoji"' % script, 2)
    if args.kit:
        names = card.names_of(profile)
        rows = clean.unique_texts(store.read_rows(folder, store.CORPUS))
        out = ['Read these real messages, then add at most 8 rules with: rules add "..."']
        out += [card.sample_line(r, names, False, 110) for r in cli.varied(rows, 40)]
        out.append('Answer: ' + ' '.join(QUESTIONS))
        text = '\n'.join(out)[:6000]
        cli.emit(args, {'kit': text}, text)
        return 0
    if remove is not None:
        if not 1 <= remove <= len(rules):
            raise cli.Stop('no rule %s. See: python "%s" rules list' % (remove, script), 1)
        rules.pop(remove - 1)
    new = [r for r in dict.fromkeys(add) if r and r not in rules]
    over = max(0, len(rules) + len(new) - MAX_RULES)
    rules += new[:len(new) - over]
    if new or remove is not None:
        store.write_rules(folder, rules)
        card.write_card(folder, profile, store.read_rows(folder, store.CORPUS))
    text = '\n'.join('%d. %s' % (i, r) for i, r in enumerate(rules, 1)) or 'no rules yet'
    if over:
        text += '\n%d not added: the limit is %d rules' % (over, MAX_RULES)
    cli.emit(args, {'rules': rules, 'not_added': over}, text)
    return 0


def summary(rows):
    from . import legacy, measure
    n = len(rows)
    out = {k: 100.0 * v / n for k, v in measure.counts(rows).items()}
    length = legacy.percentile(sorted(len(r['text']) for r in rows), 50)
    words = {}
    for r in rows:
        for w in set(re.findall(r'[^\W\d_]{2,}', legacy.strip_noise(r['text']).lower())):
            words[w] = words.get(w, 0) + 1
    return length, out, {w: 100.0 * c / n for w, c in words.items() if c >= 3}


def changes(a, b):
    """At most five lines, the biggest first."""
    was, x, wx = summary(a)
    now, y, wy = summary(b)
    found = []
    if was and abs(now - was) >= 0.2 * was:
        found.append((100.0 * abs(now - was) / was, 'Messages got %s: half were under %d characters, now %d.'
                      % ('longer' if now > was else 'shorter', was, now)))
    for key, label in LABELS.items():
        if abs(y.get(key, 0) - x.get(key, 0)) >= 8:
            found.append((abs(y[key] - x[key]), 'They %s in %d%% of messages, was %d%%.'
                          % (label, round(y[key]), round(x[key]))))
    for one, two, text in ((wy, wx, 'New words'), (wx, wy, 'Words they dropped')):
        gone = sorted((w for w in one if one[w] >= 5 and two.get(w, 0) <= one[w] / 5),
                      key=lambda w: (-one[w], w))[:5]
        if gone:
            found.append((20, '%s: %s.' % (text, ', '.join('"%s"' % w for w in gone))))
    return [t for _, t in sorted(found, key=lambda f: -f[0])[:5]] or ['No clear change in these numbers.']


def cmd_diff(args, script):
    names = (args.profiles or [args.name])[:2]
    sides, hidden = [], set()
    for name in names:
        folder, profile = check.load(name, args.home, script, need=1)
        sides.append(store.read_rows(folder, store.CORPUS))
        hidden.update(p.lower() for n in profile.get('names', []) + profile.get('me', []) for p in n.split())
    if len(names) == 2:
        a, b = sides
        label = '%s (%d messages) to %s (%d)' % (names[0], len(a), names[1], len(b))
    else:
        rows = [r for r in sides[0] if r.get('ts')]
        cut = 0
        if args.date:
            cut = calendar.timegm(time.strptime(args.date, '%Y-%m-%d'))
        elif rows:
            cut = max(r['ts'] for r in rows) - (args.months or 6) * 30.4 * 86400
        a, b = [r for r in rows if r['ts'] < cut], [r for r in rows if r['ts'] >= cut]
        if len(a) < 20 or len(b) < 20:
            raise cli.Stop('not enough dated messages on both sides (%d before, %d after, 20 each needed). '
                           'Try --date YYYY-MM-DD or --months N.' % (len(a), len(b)), 2)
        label = 'before %s (%d messages) to after (%d)' % (
            time.strftime('%Y-%m-%d', time.gmtime(cut)), len(a), len(b))
    a, b = ([dict(r, text=' '.join(w for w in r['text'].split(' ') if w.strip('.,!?@').lower() not in hidden))
             for r in side] for side in (a, b))
    lines = changes(a, b)
    cli.emit(args, {'compared': label, 'changes': lines}, '\n'.join([label] + lines))
    return 0


def cmd_demo(args, script):
    """quick, brief and check on the shipped made-up writer, in a temp folder."""
    import contextlib
    import io
    import tempfile
    with open(os.path.join(ASSETS, 'demo-draft-%s.txt' % args.lang), encoding='utf-8') as f:
        draft = f.read().strip()
    subject = {'en': 'the export is late, will send it tomorrow', 'id': 'laporan telat, dikirim besok'}[args.lang]
    who = {'en': 'nia', 'id': 'dimas'}[args.lang]
    with tempfile.TemporaryDirectory() as home:
        def run(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(list(argv) + ['--home', home], '', script)
            if code:
                raise cli.Stop(out.getvalue() or 'demo failed', 1)
            return out.getvalue().strip()
        run('quick', os.path.join(ASSETS, 'demo-%s.jsonl' % args.lang), '--as', who)
        brief = run('brief', subject, '--as', who)
        folder, profile = check.load(who, home, script)
        v, model = check.Voice(profile), store.read_score(folder)
        fixed = check.fix(v, draft)[0]
        before, after = check.judge(v, model, draft), check.judge(v, model, fixed)
        found = check.report(before, model, False, False)
    if args.json:
        cli.emit(args, {'draft': draft, 'before': before, 'fixed': fixed, 'after': after, 'brief': brief}, '')
        return 0
    print('A made-up writer, %d messages. Nothing of yours is read or saved.\n' % profile['stats']['messages'])
    lines = brief.split('\n')
    head = next((i for i, x in enumerate(lines) if x.startswith('Closest real')), len(lines) - 1) + 4
    print('WHAT AN AGENT READS FIRST (brief "%s")\n%s\n' % (subject, '\n'.join(lines[:head])))
    print('ASSISTANT DRAFT, score %s\n%s\n' % (before['score'], draft))
    print('CHECK\n%s\n' % found)
    print('AFTER check --fix, score %s\n%s\n' % (after['score'], fixed))
    print('Now your own: python "%s" quick PATH   (a chat export, a mail file or a folder of your texts)' % script)
    return 0
