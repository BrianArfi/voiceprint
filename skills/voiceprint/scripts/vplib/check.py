# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Hold a draft against the profile, and apply the fixes that cannot change its meaning.

A fix is an edit (start, end, new text). An edit that touches a protected span (code,
link, address, quoted text) or changes a digit is refused.
"""
import json
import os
import re
import sys

from . import cli, measure, score, store

PROTECTED = re.compile(r'```.*?(?:```|\Z)|`[^`\n]*`|(?:https?://|www\.)\S+|<[^>\n]+>|[\w.+-]+@[\w-]+\.[\w.-]+'
                       r'|"[^"\n]*"|\u201c[^\u201d\n]*\u201d|(?m:^[ \t]*>[^\n]*)', re.S)
RARE, COMMON = 2.0, 80.0
SURE, SURE_FROM = 1.0, 60     # 'fail' on a habit: at most 1 in 100 of this many messages or more
DECOR = ('\U0001F60A\U0001F642\U0001F600\U0001F603\U0001F604\U0001F601\U0001F609\U0001F389\U0001F680\u2728'
         '\U0001F64F\U0001F525\U0001F4AA\U0001F31F')
HARMLESS = frozenset('at all well this email message finds you today and the your day weekend week great a an '
                     'doing soon back from me us too here there ahead rest of nice good one in good health '
                     'saya kami jika bila apabila kalau ada pertanyaan kendala lebih lanjut lainnya lain hal yang perlu '
                     'dibantu anda bapak ibu dalam keadaan baik sehat selalu nya kapan saja melalui pesan ini dan'.split())
# after a greeting these are not a person's name
ANYONE = frozenset('there all team everyone guys folks tim semua semuanya teman-teman teman rekan-rekan rekan '
                   'kak bapak ibu bapak/ibu'.split())
NEG = re.compile(r"(?i)\b(no|never|not|don'?t|do not|avoid|without|jangan|tanpa|gak|nggak)\b")
TOPICS = (('emoji', r'emoji'), ('lower', r'small letters?|lower ?case|huruf kecil'),
          ('capital', r'capital|upper ?case|huruf besar|kapital'), ('em_dash', r'dash'),
          ('greeting', r'greet|salam pembuka|\bsapaan\b'), ('signoff', r'sign[- ]?off|closing line|penutup'),
          ('exclamation', r'exclamation|tanda seru'), ('full_stop', r'full stop|\bperiod\b|titik'),
          ('bold', r'\bbold\b'), ('heading', r'heading'), ('bullets', r'bullet'))
# key, pattern, what to change
STRUCTURE = (('em_dash', r'\u2014| \u2013 ', 'replace the dash with a comma or full stop'),
             ('bullets', r'(?m)^[ \t]*[-*\u2022][ \t]+(?=\S)', 'write plain lines, not a bullet list'),
             ('bold', r'\*\*[^*\n]+\*\*', 'remove the ** bold marks'),
             ('heading', r'(?m)^#{1,6}[ \t]+(?=\S)', 'remove the heading marks'),
             ('double_exclamation', r'!!+', 'use one mark at most, not "!!"'),
             ('exclamation', r'!(?!=)', 'no "!": use a full stop or nothing'),
             ('emoji', measure.EMOJI.pattern, 'delete the emoji'))


def protected(text):
    return [m.span() for m in PROTECTED.finditer(text)]


def masked(text):
    """The draft with protected characters blanked: same length, same lines."""
    out = list(text)
    for a, b in protected(text):
        out[a:b] = ['\n' if c == '\n' else '\x00' for c in text[a:b]]
    return ''.join(out)


def line_of(text, pos):
    return text.count('\n', 0, pos) + 1


def stated(rules):
    """What the stated rules say: {topic: ('never' or 'always', number)} and banned phrases."""
    modes, banned = {}, []
    for n, rule in enumerate(rules, 1):
        neg = bool(NEG.search(rule))
        if neg:
            banned += [(p, n) for p in re.findall(r'["\u201c]([^"\u201d]+)["\u201d]', rule)]
        for topic, pattern in TOPICS:
            if re.search('(?i)' + pattern, rule):
                mode = 'never' if neg else 'always'
                if topic == 'lower':
                    topic, mode = 'capital', 'always' if neg else 'never'
                modes[topic] = (mode, n)
    return modes, banned


class Voice(object):
    """The numbers of one profile (or one channel of it) with the stated rules on top."""

    def __init__(self, profile, rules=(), channel=None):
        st = profile['stats']
        part = st.get('by_channel', {}).get(channel) if channel else None
        self.st = st
        self.n = part['n'] if part else st['messages']
        self.counts = part['counts'] if part else st.get('counts', {})
        self.length = part['length'] if part else st['length']
        self.names = {p.lower() for name in profile.get('names', []) + profile.get('me', []) for p in name.split()}
        self.lower_words = set(st.get('lower_words', []))
        self.modes, self.banned = stated(rules)
        self.fillers = fillers(st)

    def pct(self, key):
        return 100.0 * self.counts.get(key, 0) / self.n if self.n else 0.0

    def of(self, key):
        return '%d of %s messages' % (self.counts.get(key, 0), format(self.n, ','))

    def never(self, key):
        """(True, why) when this habit is not theirs."""
        topic = 'exclamation' if key == 'double_exclamation' else key
        if topic in self.modes:
            mode, n = self.modes[topic]
            return mode == 'never', 'your rule %d' % n
        return self.n >= 30 and self.pct(key) <= RARE, 'they do it in %s' % self.of(key)

    def level(self, topic, key=None):
        """'fail' for a stated rule, or for what they do in at most 1 of 100 messages. Else 'note'."""
        if topic in self.modes:
            return 'fail'
        sure = self.n >= SURE_FROM and self.pct(key or topic) <= SURE
        return 'fail' if sure else 'note'

    def common_word(self, word):
        """An everyday word, so a capital on it is not part of a name. Indonesian endings do not count."""
        word = word.lower()
        stem = re.sub(r'(?<=\w{4})(?:nya|ku|mu)$', '', word)
        return word not in self.names and (word in self.lower_words or stem in self.lower_words
                                           or word in self.fillers.get('starters', []))

    def case(self):
        """('lower', 'capital' or None, why) for the first letter."""
        if 'capital' in self.modes:
            mode, n = self.modes['capital']
            return ('capital' if mode == 'always' else 'lower'), 'your rule %d' % n
        for key, name in (('starts_lower', 'lower'), ('starts_capital', 'capital')):
            if self.n >= 30 and self.pct(key) >= COMMON:
                return name, 'they start that way in %s' % self.of(key)
        return None, ''

    def no_full_stop(self):
        if 'full_stop' in self.modes:
            mode, n = self.modes['full_stop']
            return mode == 'never', 'your rule %d' % n
        return (self.n >= 30 and self.pct('full_stop') <= 10,
                'they end with one in %s' % self.of('full_stop'))


def fillers(st):
    with open(os.path.join(score.CONTRAST_DIR, '..', 'fillers.json'), encoding='utf-8') as f:
        data = json.load(f)
    langs = {'en'} | {k for k, v in st.get('languages', {}).items() if v >= 0.05 * st['messages']}
    out = {}
    for lang in sorted(langs & set(data)):
        for kind, items in data[lang].items():
            out.setdefault(kind, []).extend(items)
    return out


def sentence_spans(mask):
    """(start, end) of every sentence, without leading space."""
    for m in re.finditer(r'[^\s.!?][^\n]*?(?:[.!?]+(?=\s|$)|(?=\n)|$)', mask):
        yield m.span()


def filler_sentences(v, mask):
    """(start, end, kind, safe to delete) for filler openers and closers."""
    for a, b in sentence_spans(mask):
        sent = mask[a:b]
        for kind in ('openers', 'closers'):
            hit = next((m for m in (re.match('(?i)(?:%s)(?!\\w)' % p, sent)
                                    for p in v.fillers.get(kind, [])) if m), None)
            if hit:
                words = re.findall(r'[^\W_]+', sent[hit.end():].lower())
                safe = ('?' not in sent and '\x00' not in sent and not re.search(r'\d', sent)
                        and all(w in HARMLESS for w in words)
                        and not any(w in v.names for w in re.findall(r'\w+', sent.lower())))
                yield a, b, kind[:-1], safe
                break


def greeting_of(mask):
    """(start, end) of a greeting at the very start, with the name after it."""
    m = measure.GREETING.match(mask)
    if not m:
        return None
    tail = re.compile(r'[^\n,.!?:]{0,30}?(?:[,!:]|\.(?=\s|$)|(?=\n)|$)').match(mask, m.end())
    return m.start(1), tail.end() if tail else m.end()


def signoff_of(mask):
    m = measure.SIGNOFF.search(mask)
    if not m:
        return None
    return m.start(2), len(mask.rstrip())


def remarks(v, text, model=None):
    """[(group, weight, line, 'fail' or 'note', words)] and the score (or None)."""
    mask, out = masked(text), []

    def add(group, weight, pos, kind, words):
        out.append((group, weight, line_of(text, max(pos, 0)), kind, words))

    def quote(a, b):
        s = ' '.join(text[a:b].split())
        return '"%s"' % (s if len(s) <= 50 else s[:47] + '...')

    greet = greeting_of(mask)
    never, why = v.never('greeting')
    if greet and never:
        add('diff', 9, greet[0], v.level('greeting'), 'delete %s: no greeting (%s)' % (quote(*greet), why))
    sign = signoff_of(mask)
    never, why = v.never('signoff')
    if sign and never:
        add('diff', 8, sign[0], v.level('signoff'), 'delete %s: no sign-off (%s)' % (quote(*sign), why))
    for a, b, kind, _ in filler_sentences(v, mask):
        add('diff', 7, a, 'note', 'delete %s: assistant %s, not theirs' % (quote(a, b), kind))
    for phrase, n in v.banned:
        m = re.search(r'(?i)(?<!\w)%s(?!\w)' % re.escape(phrase), mask)
        if m:
            add('diff', 10, m.start(), 'fail', 'change "%s" (your rule %d)' % (m.group(0), n))
    for phrase in v.fillers.get('phrases', []):
        m = re.search(r'(?i)(?<!\w)%s(?!\w)' % re.escape(phrase), mask)
        if m and not any(w in v.lower_words for w in phrase.split() if len(w) > 4):
            add('diff', 4, m.start(), 'note', 'cut or swap "%s": assistant word' % m.group(0))
    p90 = v.length.get('p90') or v.length.get('p75') or 0
    size = len(text.strip())
    if v.n >= 30 and size > max(1.5 * p90, 80):
        huge = size > 3 * max(v.length.get('max') or 0, 2000)       # three times the longest thing they ever wrote
        add('diff', 10 if huge else 6, 0, 'fail' if huge else 'note', 'cut to about %d characters (now %d; 9 in 10 of theirs are under %d)' % (
            max(v.length.get('p75', p90), 40), size, p90 + 1))
    usual = v.st.get('sentences', {}).get('words_median') or 0
    longest = max(sentence_spans(mask), key=lambda s: len(mask[s[0]:s[1]].split()), default=None)
    if usual and longest and v.n >= 30:
        a, b = longest
        words = len(mask[a:b].split())
        if words > max(2 * usual, usual + 10):
            start = ' '.join(text[a:b].split()[:3])
            add('diff', 5, a, 'note', 'split the sentence starting "%s": %d words, theirs are about %d' % (
                start, words, round(usual)))
    for key, pattern, edit in STRUCTURE:
        never, why = v.never(key)
        m = re.search(pattern, mask)
        if m and never and not (key == 'exclamation' and any('one mark' in r[4] for r in out)):
            add('mech', 5, m.start(), v.level('exclamation' if key == 'double_exclamation' else key, key),
                '%s (%s)' % (edit, why))
    case, why = v.case()
    start = greet[1] if greet and v.never('greeting')[0] else 0
    m = re.compile(r'[^\W\d_]+').search(mask, start)
    if case and m and not mask[start:m.start()].strip(' \n,.!:*#-'):
        word = m.group(0)
        if case == 'lower' and word[0].isupper() and word != 'I' and not word.isupper() \
                and v.common_word(word):
            add('mech', 4, m.start(), v.level('capital', 'starts_capital'),
                'start "%s" with a small letter (%s)' % (word, why))
        elif case == 'capital' and word[0].islower() and (len(word) == 1 or word[1:].islower()):
            add('mech', 4, m.start(), v.level('capital', 'starts_lower'),
                'start "%s" with a capital (%s)' % (word, why))
    never, why = v.no_full_stop()
    end = len(mask.rstrip())
    if never and end > 1 and mask[end - 1] == '.' and mask[end - 2] != '.':
        add('mech', 3, end - 1, v.level('full_stop'), 'drop the last full stop (%s)' % why)

    value = score.score(model, text) if model else None
    if value is not None:
        word = score.verdict(model, text, value)
        odd = score.odd_words(model, mask, v.lower_words | v.names) if word else []
        if odd:
            add('diff', 3, mask.find(odd[0]), 'note', 'words they do not use: %s' % ', '.join(
                '"%s"' % w for w in odd))
        if word == 'fail' and not any(r[3] == 'fail' for r in out):
            add('diff', 2, 0, 'fail', 'reads less like them than 19 in 20 of their messages: say it their way')
    out.sort(key=lambda r: (r[3] != 'fail', -r[1], r[2]))
    return out, value


# -- fix --------------------------------------------------------------------

def apply(text, edits):
    """Apply (start, end, new) edits that touch nothing protected and no digit. Right to left."""
    spans, last = protected(text), len(text) + 1
    for a, b, new in sorted(edits, reverse=True):
        if b > last or any(a < q and p < max(b, a + 1) for p, q in spans):
            continue
        if re.sub(r'\D', '', text[a:b]) != re.sub(r'\D', '', new):
            continue
        text, last = text[:a] + new + text[b:], a
    return text


def cut_span(text, a, b):
    """The edit that removes text[a:b] and the space it leaves behind."""
    after = len(text) - len(text[b:].lstrip(' \t'))
    if a == 0 or text[a - 1] == '\n':
        if after >= len(text) or text[after] == '\n':
            after = len(text) - len(text[after:].lstrip())
        if after >= len(text):
            a = len(text[:a].rstrip())
    elif after >= len(text) or text[after] == '\n':
        a = len(text[:a].rstrip(' \t'))
    return a, after, ''


def _dashes(mask):
    edits = []
    for m in re.finditer(r'[ \t]*(?:\u2014|(?<= )\u2013(?= ))[ \t]*', mask):
        before, after = mask[m.start() - 1:m.start()], mask[m.end():m.end() + 1]
        if before.isdigit() and after.isdigit():
            continue
        edge = before in ('', '\n', ',', '.', ';', ':', '!', '?') or after in ('', '\n')
        edits.append((m.start(), m.end(), '' if edge else ', '))
    return edits


def _structure_edits(key, pattern, mask):
    if key == 'em_dash':
        return _dashes(mask)
    if key == 'exclamation':
        return [(m.start(), m.end(), '.') for m in re.finditer(r'(?<![!?])!+(?![!=?\w])', mask)]
    if key == 'emoji':
        return [(m.start(), m.end(), '') for m in re.finditer(r'[ \t]*[%s]\ufe0f?' % DECOR, mask)]
    found = list(re.finditer(pattern, mask))
    if key == 'bold':
        return [e for m in found for e in ((m.start(), m.start() + 2, ''), (m.end() - 2, m.end(), ''))]
    return [(m.start(), m.end(), '!' if key == 'double_exclamation' else '') for m in found]


def fix(v, text):
    """(new text, [what was done])."""
    done = []
    box = [text]

    def step(name, edits):
        new = apply(box[0], edits)
        if new != box[0]:
            box[0] = new
            done.append(name)

    for _ in range(3):
        step('cut filler sentence', [cut_span(box[0], a, b)
                                     for a, b, _, safe in filler_sentences(v, masked(box[0])) if safe])
    mask = masked(box[0])
    greet = greeting_of(mask)
    if greet and v.never('greeting')[0]:
        said = mask[greet[0]:greet[1]]
        rest = said[measure.GREETING.match(said).end():].strip(' ,.!:').lower()
        if not rest or rest in ANYONE or all(w in ANYONE for w in rest.split()):
            step('cut greeting', [cut_span(box[0], *greet)])
    mask = masked(box[0])
    sign = signoff_of(mask)
    if sign and v.never('signoff')[0] and '\n' not in mask[sign[0]:sign[1]]:
        step('cut sign-off', [cut_span(box[0], *sign)])
    step('cut filler word', [(m.start(), m.end(), '') for m in re.finditer(
        r'(?i)\b(?:furthermore|moreover|additionally),[ \t]*', masked(box[0]))])
    step('kindly to please', [(m.start(1), m.end(1), ('P' if m.group(1)[0] == 'K' else 'p') + 'lease')
                              for m in re.finditer(r'(?i)(?:\A|[.!?]\s+|\n)(kindly)\b(?= [a-z])', masked(box[0]))])
    for key, pattern, _ in STRUCTURE:
        if v.never(key)[0]:
            step(key.replace('_', '-'), _structure_edits(key, pattern, masked(box[0])))
    case, _ = v.case()
    mask = masked(box[0])
    m = re.search(r'[^\W\d_]+', mask)
    if case and m and not mask[:m.start()].strip(' \n') and not greeting_of(mask):
        word, known = m.group(0), v.fillers.get('starters', [])
        if case == 'lower' and word.istitle() and len(word) > 1 and v.common_word(word):
            step('small first letter', [(m.start(), m.start() + 1, word[0].lower())])
        elif case == 'capital' and word.islower() and word in known:
            step('capital first letter', [(m.start(), m.start() + 1, word[0].upper())])
    if v.no_full_stop()[0]:
        mask = masked(box[0])
        end = len(mask.rstrip())
        if end > 1 and mask[end - 1] == '.' and mask[end - 2] != '.':
            step('final full stop', [(end - 1, end, '')])
    return box[0], list(dict.fromkeys(done))


# -- command ----------------------------------------------------------------

def load(name, home, script, need=30):
    folder = store.profile_dir(name, home)
    profile = store.read_profile(folder)
    if not profile or 'habits' not in profile.get('stats', {}):
        raise cli.Stop(cli.no_profile(name, script), 2)
    if profile['stats']['messages'] < need:
        raise cli.Stop('only %d messages in "%s", %d needed to judge. Add more: python "%s" learn PATH' % (
            profile['stats']['messages'], name, need, script), 2)
    return folder, profile


def one_line(line, n):
    """A draft on its own line: plain words, a JSON string, or {"text": "..."}."""
    try:
        value = json.loads(line)
    except ValueError:
        if line.startswith('{'):
            raise cli.Stop('line %d is not valid JSON. One draft per line: plain words, or {"text": "..."}' % n, 2)
        return line
    if isinstance(value, dict):
        if not isinstance(value.get('text'), str):
            raise cli.Stop('line %d has no "text". One draft per line: plain words, or {"text": "..."}' % n, 2)
        return value['text']
    return value if isinstance(value, str) else line


def drafts(args):
    if args.text is not None:
        texts = [args.text]
    elif args.files:
        texts = []
        for path in args.files:
            with open(path, encoding='utf-8-sig') as f:
                texts.append(f.read())
    else:
        texts = [sys.stdin.buffer.read().decode('utf-8-sig')]
    if args.jsonl:
        texts = [one_line(line.strip(), n) for t in texts for n, line in enumerate(t.splitlines(), 1) if line.strip()]
    texts = [t.replace('\r\n', '\n').strip() for t in texts]
    if not any(texts):
        raise cli.Stop('nothing to check: give a file, --text "..." or pipe the draft in', 2)
    return texts


def judge(v, model, text, max_chars=None):
    found, value = remarks(v, text, model)
    if max_chars and len(text) > max_chars:
        found.insert(0, ('diff', 11, 1, 'fail', 'cut to %d characters (now %d)' % (max_chars, len(text))))
    return {'verdict': 'fix' if any(r[3] == 'fail' for r in found) else 'pass', 'score': value,
            'remarks': [{'line': r[2], 'level': r[3], 'group': r[0], 'text': r[4]} for r in found]}


def report(result, model, show_all, fixable):
    head = result['verdict'].upper()
    if result['score'] is not None:
        head += '  score %d/100 (their own messages land near %d)' % (result['score'], model['own_median'])
    else:
        head += '  no score (%s)' % ('text too short' if model else 'no style model for this profile')
    rows = result['remarks']
    shown = rows if show_all else [r for r in rows if r['group'] == 'diff'][:5] + \
        [r for r in rows if r['group'] == 'mech'][:4]
    out = [head] + ['line %d: %s%s' % (r['line'], '' if r['level'] == 'fail' else '(maybe) ', r['text'])
                    for r in shown]
    if len(rows) > len(shown):
        out.append('and %d more, --all to see them' % (len(rows) - len(shown)))
    if fixable:
        out.append('mechanical fixes: run again with --fix --diff')
    return '\n'.join(out)


def cmd_check(args, script):
    folder, profile = load(args.name, args.home, script)
    v = Voice(profile, store.read_rules(folder), args.channel)
    model = store.read_score(folder)
    texts = drafts(args)
    if args.fix or args.diff:
        fixed = [fix(v, t) for t in texts]
        new = [f[0] for f in fixed]
        done = list(dict.fromkeys(d for f in fixed for d in f[1]))
        results = [judge(v, model, t, args.max_chars) for t in new]
        code = 1 if any(r['verdict'] == 'fix' for r in results) else 0
        if args.json:
            cli.emit(args, {'fixed': done, 'drafts': [dict(r, text=t) for r, t in zip(results, new)]}, '')
            return code
        if args.diff:
            import difflib
            for a, b in zip(texts, new):
                for line in difflib.unified_diff(a.split('\n'), b.split('\n'), 'draft', 'fixed', lineterm='', n=0):
                    print(line)
        else:
            print('\n'.join(new))
        sys.stderr.write('fixed: %s\n' % (', '.join(done) or 'nothing'))
        # The verdict of the result, on stderr so that stdout stays the draft.
        if len(results) == 1:
            sys.stderr.write(report(results[0], model, args.all, False) + '\n')
        else:
            sys.stderr.write('%d drafts, %d still to fix: run check on the result to see them\n' % (
                len(results), sum(r['verdict'] == 'fix' for r in results)))
        return code
    results = [judge(v, model, t, args.max_chars) for t in texts]
    if args.json:
        cli.emit(args, results[0] if len(results) == 1 and not args.jsonl else {'drafts': results}, '')
    elif len(results) == 1 and not args.jsonl:
        print(report(results[0], model, args.all, fix(v, texts[0])[0] != texts[0]))
    else:
        bad = [(i, r) for i, r in enumerate(results, 1) if r['verdict'] == 'fix']
        print('%d drafts, %d to fix' % (len(results), len(bad)))
        for i, r in bad[:None if args.all else 10]:
            print('draft %d, score %s: %s' % (i, r['score'], r['remarks'][0]['text']))
        if len(bad) > 10 and not args.all:
            print('and %d more, --all to see them' % (len(bad) - 10))
    return 1 if any(r['verdict'] == 'fix' for r in results) else 0
