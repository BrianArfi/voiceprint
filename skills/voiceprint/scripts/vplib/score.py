# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""The style score: how sure are we that this person wrote a text (0 to 100).

One model per contrast: the shipped assistant messages always, in the person's own mix of
languages, and their own assistant history when there is enough of it. The score is the lower of
the two. A model is one logistic line over the average log ratio of word unigrams and character 2
to 4-grams (add-0.3 smoothing, cross-fitted in 5 folds) plus 15 habits of how a text is put
together. No random numbers.
"""
import json
import math
import os
import re
from collections import Counter
from operator import mul

from . import measure

MIN_OWN, MIN_UNIQUE, MIN_CHARS = 60, 30, 8
KEEP = 30000                            # gram weights stored per model
SMOOTH = 0.3
FOLDS = 5
MAX_OWN, MAX_PIECES = 3000, 1500
MIN_HISTORY = 200                       # assistant pieces before their history is a contrast of its own
FEW = 20                                # shipped pieces of a language the person hardly writes
RIDGE, STEPS = 1.0, 7
OWN_AT, ASSISTANT_AT = 80.0, 10.0       # where the two medians land
FAIL_AT, NOTE_AT = 55, 70          # the highest a score can be and still fail, or get a note
CONTRAST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'assets', 'contrast')
WORDS = re.compile(r'\w+|[^\w\s]')
SENT = re.compile(r'(?<=[.!?])\s+|\n+')
DASHED = re.compile('[\u2013\u2014]| - ')
MARKUP = re.compile(r'[*_`#]|^\s*[-\u2022] ', re.M)
DOUBLED = re.compile(r'\.\.|\?\?|!!')


def shipped(own=()):
    """The made-up assistant messages that ship with the skill, as rows. With the person's own texts: in their
    own mix of the two languages. With all of both, the score learns "English is not them" for somebody who
    writes Indonesian most days, and flags the English they do write."""
    rows = {}
    for lang in ('en', 'id'):
        with open(os.path.join(CONTRAST_DIR, lang + '.jsonl'), encoding='utf-8') as f:
            rows[lang] = [{'text': json.loads(line)['text'], 'ts': 0, 'channel': 'assistant', 'chat': lang,
                           'who': 'assistant'} for line in f if line.strip()]
    told = Counter(measure.language(t)[0] for t in own)
    most = max(told[lang] for lang in rows)
    if most:
        for lang, part in rows.items():
            n = min(len(part), max(FEW, len(part) * told[lang] // most))
            rows[lang] = [part[i * len(part) // n] for i in range(n)]
    return rows['en'] + rows['id']


def grams(text):
    x = ' ' + re.sub(r'\s+', ' ', text.strip()) + ' '
    g = ['w:' + w for w in WORDS.findall(x.lower())]
    for n in (2, 3, 4):
        g += [x[i:i + n] for i in range(len(x) - n + 1)]
    return g


def habits(text):
    """15 numbers on how a text starts, ends and is laid out."""
    t = text.strip() or ' '
    s = [x for x in SENT.split(t) if x.strip()] or [t]
    n, w = len(t), max(1, len(t.split()))
    letters = [c for c in (x.strip()[:1] for x in s) if c.isalpha()]
    return [float(t[0].isupper()), float(t[-1] == '.'), float(t[-1] == '!'), float(t[-1] == '?'),
            float(t[-1].isalnum()), sum(c.isupper() for c in letters) / max(1, len(letters)),
            min(3.0, 30.0 * t.count(',') / n), float(bool(DASHED.search(t))), float('!' in t),
            float(bool(measure.GREETING.search(t))), float(bool(measure.THANKS.search(t))),
            min(3.0, w / len(s) / 10.0), float('\n' in t), float(bool(MARKUP.search(t))),
            float(bool(DOUBLED.search(t)))]


def cut(text, limit):
    """Whole sentences up to about this length: assistant pieces of matched length."""
    out = ''
    for s in re.split(r'(?<=[.!?])\s+|\n+', text):
        if out and len(out) + len(s) > limit:
            break
        out = (out + ' ' + s).strip()
    if len(out) > 1.5 * limit:
        out = out[:max(limit, 12)].rsplit(' ', 1)[0]
    return out


def raw(weights, default, gs):
    get = weights.get
    return sum(get(g, default) for g in gs) / len(gs) if gs else default


def _quantile(values, q):
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))] if values else 0.0


def _line(own, other):
    """(mid, scale) of a logistic curve that puts the two medians where they belong, or None."""
    hi, lo = _quantile(own, 0.5), _quantile(other, 0.5)
    if hi - lo <= 1e-9:
        return None
    up = math.log(OWN_AT / (100 - OWN_AT))
    scale = (hi - lo) / (up - math.log(ASSISTANT_AT / (100 - ASSISTANT_AT)))
    return [hi - up * scale, scale]


def to_scale(value, line):
    z = max(-30.0, min(30.0, (value - line[0]) / line[1]))
    return int(round(100.0 / (1.0 + math.exp(-z))))


def _fit(rows, labels, weight):
    """Logistic regression, small ridge (not on the intercept), Newton steps."""
    n, total = len(rows[0]), len(labels)
    beta = [0.0] * n
    for _ in range(STEPS):
        hess = [[RIDGE / total if i == j and i else 0.0 for j in range(n)] for i in range(n)]
        grad = [-(RIDGE / total) * beta[i] if i else 0.0 for i in range(n)]
        for x, label, c in zip(rows, labels, weight):
            z = max(-30.0, min(30.0, sum(map(mul, beta, x))))
            p = 1 / (1 + math.exp(-z))
            r, h = c * (label - p), c * p * (1 - p)
            for i in range(n):
                xi = x[i]
                if not xi:
                    continue
                grad[i] += r * xi
                hi, line = h * xi, hess[i]
                for j in range(i, n):
                    line[j] += hi * x[j]
        for i in range(n):
            for j in range(i):
                hess[i][j] = hess[j][i]
            hess[i][i] += 1e-9
        a = [line + [g] for line, g in zip(hess, grad)]
        for i in range(n):
            p = max(range(i, n), key=lambda q: abs(a[q][i]))
            a[i], a[p] = a[p], a[i]
            for q in range(n):
                if q != i and a[i][i]:
                    f = a[q][i] / a[i][i]
                    if f:
                        a[q] = [u - f * v for u, v in zip(a[q], a[i])]
        beta = [beta[i] + a[i][n] / a[i][i] for i in range(n)]
    return beta


def _side(texts):
    """What one set of texts counts: per text, per fold and in all."""
    docs = [Counter(grams(t)) for t in texts]
    folds = [Counter() for _ in range(FOLDS)]
    for i, q in enumerate(docs):
        folds[i % FOLDS].update(q)
    total = Counter()
    for c in folds:
        total.update(c)
    sizes = [sum(c.values()) for c in folds]
    step = max(1, len(docs) // MAX_PIECES)
    at = range(0, len(docs), step)
    return {'docs': docs, 'folds': folds, 'total': total, 'n': sum(sizes), 'fold_n': sizes, 'at': at,
            'habits': [habits(texts[i]) for i in at]}


def _ratio(a, na, b, nb, keys, vocab):
    """log ratio per gram, and the ratio of a gram neither side has."""
    base = math.log((nb + SMOOTH * vocab) / (na + SMOOTH * vocab))
    get_a, get_b, log = a.get, b.get, math.log
    return {k: log((get_a(k, 0) + SMOOTH) / (get_b(k, 0) + SMOOTH)) + base for k in keys}, base


def _model(name, mine, theirs):
    """(model, own values, contrast values), or None when the two cannot be told apart."""
    vocab = len(mine['total'].keys() | theirs['total'].keys())
    values = [[0.0] * len(mine['at']), [0.0] * len(theirs['at'])]
    for fold in range(FOLDS):
        keys = mine['folds'][fold].keys() | theirs['folds'][fold].keys()
        held = [{k: s['total'].get(k, 0) - s['folds'][fold].get(k, 0) for k in keys} for s in (mine, theirs)]
        weights, _ = _ratio(held[0], mine['n'] - mine['fold_n'][fold],
                            held[1], theirs['n'] - theirs['fold_n'][fold], keys, vocab)
        for out, s in zip(values, (mine, theirs)):
            for j, i in enumerate(s['at']):
                if i % FOLDS == fold:
                    q = s['docs'][i]
                    out[j] = sum(z * weights[k] for k, z in q.items()) / max(1, sum(q.values()))
    rows, labels, weight = [], [], []
    for label, s, out in ((1, mine, values[0]), (0, theirs, values[1])):
        rows += [[1.0, v] + h for v, h in zip(out, s['habits'])]
        labels += [label] * len(out)
        weight += [0.5 / len(out)] * len(out)
    beta = _fit(rows, labels, weight)
    logits = [sum(map(mul, beta, x)) for x in rows]
    own, other = logits[:len(values[0])], logits[len(values[0]):]
    line = _line(sorted(own), sorted(other))
    if line is None:
        return None
    a, b = mine['total'], theirs['total']
    weights, base = _ratio(a, mine['n'], b, theirs['n'], a.keys() | b.keys(), vocab)
    strongest = sorted(weights, key=lambda k: (-abs(weights[k] - base) * math.sqrt(a[k] + b[k]), k))
    return ({'contrast': name, 'b': [round(x, 5) for x in beta], 'default': round(base, 5),
             'line': [round(x, 6) for x in line],
             'weights': {k: round(weights[k], 2) for k in strongest[:KEEP]}}, own, other)


def train(own_texts, history=()):
    """(model, None) or (None, why there is no score). history: the person's own assistant answers."""
    own = [t for t in own_texts if len(t.strip()) >= MIN_CHARS][-MAX_OWN:]
    different = len({t.lower() for t in own})
    if len(own_texts) < MIN_OWN or different < MIN_UNIQUE:
        return None, 'too few own messages (%d, %d different ones; %d and %d needed)' % (
            len(own_texts), different, MIN_OWN, MIN_UNIQUE)
    lengths = sorted(len(t) for t in own)
    mine = _side(own)
    built = []
    for name, texts, least in (('shipped', [r['text'] for r in shipped(own)], 1),
                               ('history', list(history), MIN_HISTORY)):
        if len(texts) < least:
            continue
        if len(texts) > MAX_PIECES:
            texts = [texts[i * len(texts) // MAX_PIECES] for i in range(MAX_PIECES)]
        # Assistant pieces cut to the lengths the person writes, in a fixed order.
        pieces = [cut(t, lengths[(i * 7919) % len(lengths)]) for i, t in enumerate(texts)]
        pieces = [p for p in pieces if len(p) >= MIN_CHARS]
        if len(pieces) >= least:
            made = _model(name, mine, _side(pieces))
            if made:
                built.append(made)
    if not built:
        return None, 'their messages cannot be told apart from assistant text'
    # Every model saw the same own messages, so the lower of the scores is per message.
    marks = sorted(map(min, zip(*[[to_scale(v, m['line']) for v in own_values] for m, own_values, _ in built])))
    first, _, other = built[0]
    return {'models': [m for m, _, _ in built], 'p5': _quantile(marks, 0.05), 'p20': _quantile(marks, 0.20),
            'own_median': _quantile(marks, 0.5),
            'assistant_median': _quantile(sorted(to_scale(v, first['line']) for v in other), 0.5),
            'trained_on': len(own)}, None


def _judged(model, text):
    """[(score, model)] of each contrast."""
    gs, shape = grams(text), habits(text)
    return [(to_scale(sum(map(mul, m['b'], [1.0, raw(m['weights'], m['default'], gs)] + shape)), m['line']), m)
            for m in model['models']]


def score(model, text):
    """0 to 100, or None when the text is too short to judge."""
    text = text.strip()
    if not model or 'models' not in model or len(text) < MIN_CHARS:
        return None
    return min(v for v, _ in _judged(model, text))


def verdict(model, text, value):
    """'fail' below their own 5th percentile, 'note' below the 20th, else None. Somebody who always writes
    the same way has a 5th percentile near their middle; above FAIL_AT a text is still closer to them."""
    if value < min(model['p5'], FAIL_AT):
        return 'fail'
    return 'note' if value < min(model['p20'], NOTE_AT) else None


def odd_words(model, text, known, top=3):
    """Words of the draft that read most like assistant text and that they never use."""
    lowest = min(_judged(model, text.strip()), key=lambda r: r[0])[1]
    out, seen = [], set()
    for word in re.findall(r'[^\W\d_]{4,}', text):
        low = word.lower()
        weight = lowest['weights'].get('w:' + low)
        if low not in seen and low not in known and weight is not None and weight < lowest['default'] - 0.7:
            out.append((weight, word))
        seen.add(low)
    return [w for _, w in sorted(out)[:top]]
