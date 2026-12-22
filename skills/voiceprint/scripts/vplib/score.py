# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""The style score: how sure are we that this person wrote a text (0 to 100).

Average log ratio of word unigrams and character 2 to 4-grams, the person's messages
against assistant messages, add-0.3 smoothing. The person's own scores come from
5-fold cross fitting, never from the text's own fold. No random numbers.
"""
import math
import os
import re
import zlib
from collections import Counter

MIN_OWN, MIN_UNIQUE, MIN_CHARS = 60, 30, 8
KEEP = 30000
SMOOTH = 0.3
FOLDS = 5
BUCKETS = (40, 120, 400)
BUCKET_MIN = 20
MAX_OWN = 3000
OWN_AT, ASSISTANT_AT = 80.0, 10.0       # where the two medians land
CONTRAST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'assets', 'contrast')
WORDS = re.compile(r'\w+|[^\w\s]')


def shipped():
    """The made-up assistant messages that ship with the skill, as rows."""
    rows = []
    for lang in ('en', 'id'):
        with open(os.path.join(CONTRAST_DIR, lang + '.txt'), encoding='utf-8') as f:
            rows += [{'text': line.strip(), 'ts': 0, 'channel': 'assistant', 'chat': lang, 'who': 'assistant'}
                     for line in f if line.strip()]
    return rows


def grams(text):
    x = ' ' + re.sub(r'\s+', ' ', text.strip()) + ' '
    g = ['w:' + w for w in WORDS.findall(x.lower())]
    for n in (2, 3, 4):
        g += [x[i:i + n] for i in range(len(x) - n + 1)]
    return g


def _fold(text):
    return zlib.crc32(' '.join(text.lower().split()).encode('utf-8')) % FOLDS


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


def bucket(n):
    return sum(n >= edge for edge in BUCKETS)


def _weights(own, own_n, other, other_n, keys, vocab):
    a, b = own_n + SMOOTH * vocab, other_n + SMOOTH * vocab
    base = math.log(b / a)
    return {k: math.log((own.get(k, 0) + SMOOTH) / (other.get(k, 0) + SMOOTH)) + base for k in keys}, base


def raw(weights, default, gs):
    get = weights.get
    return sum(get(g, default) for g in gs) / len(gs) if gs else default


def _cross(docs):
    """The grams of each fold, and of all. A fold is trained on the total minus itself."""
    folds = [Counter() for _ in range(FOLDS)]
    for fold, gs in docs:
        folds[fold].update(gs)
    total = Counter()
    for c in folds:
        total.update(c)
    return folds, total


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


def train(own_texts, assistant_texts):
    """(model, None) or (None, why there is no score)."""
    own = [t for t in own_texts if len(t.strip()) >= MIN_CHARS][-MAX_OWN:]
    different = len({t.lower() for t in own})
    if len(own_texts) < MIN_OWN or different < MIN_UNIQUE:
        return None, 'too few own messages (%d, %d different ones; %d and %d needed)' % (
            len(own_texts), different, MIN_OWN, MIN_UNIQUE)
    # Assistant pieces cut to the lengths the person writes, in a fixed order.
    lengths = sorted(len(t) for t in own)
    pieces = [cut(t, lengths[(i * 7919) % len(lengths)]) for i, t in enumerate(assistant_texts)]
    pieces = [p for p in pieces + list(assistant_texts) if len(p) >= MIN_CHARS]
    texts = [own, pieces]
    docs = [[(_fold(t), grams(t)) for t in side] for side in texts]
    crossed = [_cross(d) for d in docs]
    totals = [c[1] for c in crossed]
    sizes = [sum(t.values()) for t in totals]
    vocab = len(totals[0].keys() | totals[1].keys())
    held = [[], []]
    for fold in range(FOLDS):
        mine, theirs = crossed[0][0][fold], crossed[1][0][fold]
        keys = mine.keys() | theirs.keys()
        a = {k: totals[0].get(k, 0) - mine.get(k, 0) for k in keys}
        b = {k: totals[1].get(k, 0) - theirs.get(k, 0) for k in keys}
        weights, base = _weights(a, sizes[0] - sum(mine.values()), b, sizes[1] - sum(theirs.values()), keys, vocab)
        for side in (0, 1):
            for (f, gs), text in zip(docs[side], texts[side]):
                if f == fold:
                    held[side].append((bucket(len(text)), raw(weights, base, gs)))
    everyone = [sorted(v for _, v in held[s]) for s in (0, 1)]
    overall = _line(everyone[0], everyone[1])
    if overall is None:
        return None, 'their messages cannot be told apart from assistant text'
    lines, p5, p20 = [], [], []
    for k in range(len(BUCKETS) + 1):
        a, b = (sorted(v for bk, v in held[s] if bk == k) for s in (0, 1))
        line = (_line(a, b) if len(a) >= BUCKET_MIN and len(b) >= BUCKET_MIN else None) or overall
        marks = sorted(to_scale(v, line) for v in (a if len(a) >= BUCKET_MIN else everyone[0]))
        lines.append([round(line[0], 6), round(line[1], 6)])
        p5.append(_quantile(marks, 0.05))
        p20.append(_quantile(marks, 0.20))
    keys = totals[0].keys() | totals[1].keys()
    weights, base = _weights(totals[0], sizes[0], totals[1], sizes[1], keys, vocab)
    strongest = sorted(keys, key=lambda k: (-abs(weights[k] - base) * math.sqrt(totals[0][k] + totals[1][k]), k))
    medians = [_quantile(sorted(to_scale(v, lines[b]) for b, v in held[s]), 0.5) for s in (0, 1)]
    return {'default': round(base, 5), 'lines': lines, 'p5': p5, 'p20': p20,
            'own_median': medians[0], 'assistant_median': medians[1], 'trained_on': len(own),
            'weights': {k: round(weights[k], 3) for k in strongest[:KEEP]}}, None


def score(model, text):
    """0 to 100, or None when the text is too short to judge."""
    text = text.strip()
    if not model or len(text) < MIN_CHARS:
        return None
    return to_scale(raw(model['weights'], model['default'], grams(text)), model['lines'][bucket(len(text))])


def verdict(model, text, value):
    """'fail' below their own 5th percentile, 'note' below the 20th, else None."""
    k = bucket(len(text.strip()))
    if value < model['p5'][k]:
        return 'fail'
    return 'note' if value < model['p20'][k] else None


def odd_words(model, text, known, top=3):
    """Words of the draft that read most like assistant text and that they never use."""
    out, seen = [], set()
    for word in re.findall(r'[^\W\d_]{4,}', text):
        low = word.lower()
        weight = model['weights'].get('w:' + low)
        if low not in seen and low not in known and weight is not None and weight < model['default'] - 0.7:
            out.append((weight, word))
        seen.add(low)
    return [w for _, w in sorted(out)[:top]]
