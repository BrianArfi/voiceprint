# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Numbers from the corpus. Words, endings and phrases are compared with the contrast pool."""
import math
import re
from collections import Counter

from . import clean, legacy

MIN_USES, MIN_OCCASIONS, MIN_Z, PRIOR = 4, 3, 1.96, 500.0
SENTENCE = re.compile(r'[.!?\u3002\uff1f\uff01]+(?=\s|$)|\n+')
EMOJI = re.compile('[\U0001F300-\U0001FAFF\u2600-\u27BF]')
LAUGHS = {'haha': r'\b(?:a?ha){2,}h?\b', 'hehe': r'\b(?:he){2,}h?\b', 'wkwk': r'\b(?:wk){2,}w?\b',
          'lol': r'\bl+o+l+\b', 'jaja': r'\b(?:ja){2,}\b', 'kkk': r'\bk{3,}\b', 'rsrs': r'\b(?:rs){2,}\b',
          'mdr': r'\bmdr\b', '555': r'\b5{3,}\b'}
POLITE = ('please', 'pls', 'thanks', 'thank you', 'thx', 'sorry', 'tolong', 'makasih', 'terima kasih',
          'maaf', 'mohon', 'gracias', 'por favor', 'obrigado', 'merci', 'danke', 'bitte', 'grazie')
STOP = {
    'en': 'the is are you and to of it this that for have with not can what will we',
    'id': 'yang dan di ke ini itu ada ga gak ya aja sudah udah bisa nanti saya kita mau belum',
    'es': 'que el los las es por una pero como para esta muy ya hay',
    'pt': 'que uma nao n\u00e3o voc\u00ea para com isso est\u00e1 mais muito tem',
    'fr': 'le les est une pas pour vous avec je c\'est mais sur des',
    'de': 'der die das ist und nicht ich du mit ein eine auf zu wir',
    'it': 'che non il sono per una con ci ho gli della anche',
    'tr': 'bir bu ve i\u00e7in de\u011fil var ben sen \u00e7ok ama daha',
    'vi': 'l\u00e0 kh\u00f4ng c\u00f3 c\u1ee7a v\u00e0 \u0111\u01b0\u1ee3c cho t\u00f4i b\u1ea1n n\u00e0y',
    'pl': 'nie jest to si\u0119 na \u017ce jak ale czy tak',
    'nl': 'de het een niet ik je dat en van voor wel',
    'tl': 'ang ng sa mga ko mo na ako ikaw hindi po',
}
STOP = {k: frozenset(v.split()) for k, v in STOP.items()}
SCRIPTS = (('cyrillic', 0x400, 0x4FF), ('arabic', 0x600, 0x6FF), ('devanagari', 0x900, 0x97F),
           ('thai', 0xE00, 0xE7F), ('greek', 0x370, 0x3FF), ('hebrew', 0x590, 0x5FF),
           ('kana', 0x3040, 0x30FF), ('han', 0x4E00, 0x9FFF), ('hangul', 0xAC00, 0xD7AF),
           ('bengali', 0x980, 0x9FF), ('tamil', 0xB80, 0xBFF))


def sentences(text):
    """Token lists, one per sentence."""
    out = (legacy.tokens(part) for part in SENTENCE.split(legacy.URL_RE.sub(' ', text)))
    return [s for s in out if s]


def language(text):
    """(name, how sure): the number of its small words in the text, 9 for a script of its own."""
    for ch in text:
        if ord(ch) > 0x36F and ch.isalpha():
            for name, lo, hi in SCRIPTS:
                if lo <= ord(ch) <= hi:
                    return name, 9
    words = set(legacy.tokens(text))
    votes = sorted(((len(words & s), k) for k, s in STOP.items()), reverse=True)
    return (votes[0][1], votes[0][0]) if votes[0][0] and votes[0][0] > votes[1][0] else ('unknown', 0)


def languages(texts):
    """Counter of languages. One small word in a short message proves little ("les" is French and also
    Indonesian), so a language counts only when some messages carry two of its words."""
    told = [language(t) for t in texts]
    sure = Counter(name for name, n in told if n >= 2)
    total = Counter(name for name, _ in told)
    return Counter(name if sure[name] >= max(1, 0.1 * total[name]) else 'unknown' for name, _ in told)


def _occasion(i, r):
    """A day, or a chat. A message without a date is its own occasion."""
    ts = r.get('ts') or 0
    return (int(ts // 86400), r.get('chat')) if ts > 1e8 else (i, None)


def _enough(occasions):
    return max(len({o[0] for o in occasions}), len({o[1] for o in occasions})) >= MIN_OCCASIONS


def log_odds(own, other):
    """Monroe's z score for every key of own, with a Dirichlet prior from both sides."""
    na, nb = sum(own.values()), sum(other.values())
    if not na or not nb:
        return {}
    out = {}
    for w, ya in own.items():
        yb = other.get(w, 0)
        aw = PRIOR * (ya + yb) / (na + nb)
        a, b = ya + aw, yb + aw
        ra, rb = na + PRIOR - a, nb + PRIOR - b
        if ra > 0 and rb > 0:
            out[w] = (math.log(a / ra) - math.log(b / rb)) / math.sqrt(1 / a + 1 / b)
    return out


def _grams(sents):
    """(words, endings, phrases) present in one message."""
    words, ends, phrases = set(), set(), set()
    for s in sents:
        words.update(s)
        ends.add(s[-1])
        for n in (2, 3, 4):
            phrases.update(' '.join(s[i:i + n]) for i in range(len(s) - n + 1))
    return words, ends, phrases


def _inside(short, long):
    return (' %s ' % short) in (' %s ' % long)


def _overlap(a, b):
    """Two 4-grams of one longer habit: a b c d + b c d e."""
    x, y = a.split(), b.split()
    for n in range(min(len(x), len(y)) - 1, 2, -1):
        if x[-n:] == y[:n]:
            return ' '.join(x + y[n:])
    return None


def swallow(items):
    """A longer phrase swallows the shorter ones inside it."""
    items = [dict(i) for i in items]
    merged = True
    while merged:
        merged = False
        for a in items:
            for b in items:
                joined = None if a is b else _overlap(a['text'], b['text'])
                if joined and abs(a['uses'] - b['uses']) <= 1:
                    a['text'] = joined
                    items.remove(b)
                    merged = True
                    break
            if merged:
                break
    kept = []
    for item in sorted(items, key=lambda i: (-len(i['text'].split()), -i['z'])):
        if not any(_inside(item['text'], k['text']) for k in kept):
            kept.append(item)
    return sorted(kept, key=lambda i: -i['z'])


def theirs(own, contrast, cap=3):
    """Words, sentence endings and phrases that are more theirs than the contrast pool's."""
    empty = {'words': [], 'endings': [], 'phrases': []}
    if not contrast:
        return empty
    pool = legacy.vocab_pool(own, cap)
    counts = [Counter(), Counter(), Counter()]
    seen = [{}, {}, {}]
    for i, r in enumerate(pool):
        for k, grams in enumerate(_grams(sentences(r['text']))):
            counts[k].update(grams)
            for g in grams:
                seen[k].setdefault(g, []).append(_occasion(i, r))
    other = [Counter(), Counter(), Counter()]
    for r in contrast:
        for k, grams in enumerate(_grams(sentences(r['text']))):
            other[k].update(grams)
    for k, name in enumerate(('words', 'endings', 'phrases')):
        items = [{'text': g, 'uses': counts[k][g], 'z': round(z, 2)}
                 for g, z in log_odds(counts[k], other[k]).items()
                 if z >= MIN_Z and counts[k][g] >= MIN_USES and _enough(seen[k][g])]
        if name == 'endings':       # a tic ends sentences; a topic word also sits in the middle
            items = [i for i in items if i['uses'] >= 0.5 * counts[0][i['text']]]
        if name == 'phrases':
            items = swallow(items)
        empty[name] = sorted(items, key=lambda i: (-i['z'], i['text']))[:40]
    return empty


def _median(values):
    return legacy.percentile(sorted(values), 50)


def shape(msgs):
    """Final punctuation, capitals, sentences, laughter, politeness, languages, emoji, time."""
    total = len(msgs)
    final, caps, laughs, polite, emoji = (Counter() for _ in range(5))
    langs = languages([r['text'].strip() for r in msgs])
    per_msg, words_per, spans = [], [], {}
    for r in msgs:
        t = r['text'].strip()
        low = t.lower()
        if t.endswith(('...', '\u2026')):
            final['ellipsis'] += 1
        elif t[-1:] in '.?!':
            final[{'.': 'full_stop', '?': 'question', '!': 'exclamation'}[t[-1]]] += 1
        elif EMOJI.match(t[-1:]):
            final['emoji'] += 1
        else:
            final['none'] += 1
        letters = [c for c in legacy.strip_noise(t) if c.isalpha()]
        if letters and (letters[0].isupper() or letters[0].islower()):
            caps['starts_capital' if letters[0].isupper() else 'starts_lower'] += 1
        if len(letters) > 3 and all(c.isupper() for c in letters):
            caps['all_caps'] += 1
        if re.search(r'(?<![\w\'])i(?![\w\'.])', t):
            caps['lower_i'] += 1
        sents = sentences(t)
        per_msg.append(len(sents))
        words_per += [len(s) for s in sents]
        for name, pattern in LAUGHS.items():
            if re.search(pattern, low):
                laughs[name] += 1
        for word in POLITE:
            if re.search(r'\b%s\b' % word, low):
                polite[word] += 1
        emoji.update(EMOJI.findall(t))
        emoji.update(re.findall(r'(?<!\w):[a-z0-9_+-]{2,}:(?!\w)', t))
        ts = r.get('ts') or 0
        span = spans.setdefault(r.get('channel') or 'text', {'messages': 0, 'first': None, 'last': None})
        span['messages'] += 1
        if ts > 1e8:
            span['first'] = min(span['first'] or ts, ts)
            span['last'] = max(span['last'] or ts, ts)

    def shares(c):
        return {k: legacy.pct(v, total) for k, v in c.most_common()}
    return {
        'final': shares(final), 'capitals': shares(caps), 'laughter': shares(laughs),
        'politeness': shares(polite), 'languages': shares(langs),
        'emoji': [e for e, _ in emoji.most_common(10)],
        'sentences': {'words_median': _median(words_per), 'per_message_median': _median(per_msg),
                      'per_message_p75': legacy.percentile(sorted(per_msg), 75)},
        'sources': spans,
    }


def long_form(msgs):
    """Measures for texts over 500 characters, or None."""
    docs = [r['text'] for r in msgs if len(r['text']) > 500]
    if not docs:
        return None
    words = sent_words = sent_n = questions = headed = listed = 0
    para_sents, para_words, opens, closes = [], [], Counter(), Counter()
    for t in docs:
        paras = [p for p in re.split(r'\n\s*\n', t.strip()) if p.strip()]
        for p in paras:
            s = sentences(p)
            para_sents.append(len(s))
            para_words.append(sum(map(len, s)))
        s = sentences(t)
        sent_n += len(s)
        words += sum(map(len, s))
        questions += t.count('?')
        headed += bool(re.search(r'(?m)^#{1,6}\s', t))
        listed += bool(re.search(r'(?m)^\s*(?:[-*\u2022]|\d+[.)])\s', t))
        if s:
            opens[' '.join(s[0][:3])] += 1
            closes[' '.join(s[-1][:3])] += 1
    return {
        'texts': len(docs),
        'words_per_sentence': round(words / float(sent_n or 1), 1),
        'sentences_per_paragraph': _median(para_sents),
        'paragraph_words': _median(para_words),
        'one_line_paragraphs_pct': legacy.pct(sum(1 for n in para_sents if n <= 1), len(para_sents)),
        'headings_pct': legacy.pct(headed, len(docs)),
        'lists_pct': legacy.pct(listed, len(docs)),
        'questions_per_1000_words': round(1000.0 * questions / (words or 1), 1),
        'opens': [o for o, c in opens.most_common(5) if c > 1],
        'closes': [o for o, c in closes.most_common(5) if c > 1],
    }


# The word lists for greetings, sign-offs and thanks. The habits, check and the score share them.
HELLO_WORDS = (r'hi|hello|hey|dear|halo|hai|good (morning|afternoon|evening)|selamat (pagi|siang|sore|malam)'
               r'|assalamu\S*|permisi|yth|hola|bonjour|hallo')
THANKS_WORDS = r'thanks|thank you|terima kasih|makasih|trims|best regards|regards|salam'
GREETING = re.compile(r'(?i)^\s*(' + HELLO_WORDS + r')\b')
THANKS = re.compile(r'(?i)\b(' + THANKS_WORDS + r')\b[^\n]{0,30}$')
SIGNOFF = re.compile(r'(?i)(^|\n)\s*(best regards|kind regards|warm regards|regards|sincerely|best|cheers'
                     r'|many thanks|hormat (saya|kami)|salam( hangat| sukses)?)\s*,?\s*(\n[^\n]{0,40})?\s*$')
HABITS = {
    'greeting': GREETING.pattern, 'signoff': SIGNOFF.pattern, 'em_dash': r'\u2014| \u2013 ',
    'exclamation': r'!(?!=)', 'double_exclamation': r'!!', 'emoji': EMOJI.pattern,
    'full_stop': r'(?<!\.)\.\s*$', 'bold': r'\*\*[^*\n]+\*\*', 'heading': r'(?m)^#{1,6}\s+\S',
    'bullets': r'(?m)^\s*[-*\u2022]\s+\S', 'question': r'\?',
}


def habits(msgs):
    # Percent of messages with each habit, and the words they write in lowercase.
    total = len(msgs)
    out = {k: legacy.pct(sum(1 for r in msgs if re.search(p, r['text'].strip())), total)
           for k, p in HABITS.items()}
    lower = Counter()
    for r in msgs:
        for w in legacy.strip_noise(r['text']).split()[1:]:
            w = w.strip('.,!?:;()')
            if w.isalpha() and w.islower():
                lower[w] += 1
    return out, sorted(w for w, c in lower.most_common(1500) if c > 1)


def counts(msgs):
    """How many messages have each habit, so a remark can say "2 of 214"."""
    texts = [r['text'].strip() for r in msgs]
    out = {k: sum(1 for t in texts if re.search(p, t)) for k, p in HABITS.items()}
    firsts = [re.search(r'[^\W\d_]', legacy.strip_noise(t).strip()) for t in texts]
    out['starts_lower'] = sum(1 for m in firsts if m and m.group(0).islower())
    out['starts_capital'] = sum(1 for m in firsts if m and m.group(0).isupper())
    return out


def measure(msgs, contrast):
    msgs = sorted(msgs, key=lambda r: r.get('ts') or 0)
    out = legacy.measure(msgs)
    out.update(shape(msgs))
    out['openers'] = [o for o in legacy.openers(clean.unique_texts(msgs), 10) if o['count'] > 1]
    out['theirs'] = theirs(msgs, contrast)
    out['habits'], out['lower_words'] = habits(msgs)
    out['long_form'] = long_form(msgs)
    out['counts'] = counts(msgs)
    out['by_channel'] = {}
    for channel in sorted({r.get('channel') or '' for r in msgs} - {''}):
        part = [r for r in msgs if r.get('channel') == channel]
        if len(part) >= 30:
            out['by_channel'][channel] = {'n': len(part), 'counts': counts(part),
                                          'length': legacy.measure(part)['length']}
    cut = len(msgs) // 2
    older = legacy.measure(msgs[:cut])['length']['median']
    newer = legacy.measure(msgs[cut:])['length']['median']
    out['drift'] = {'older_median': older, 'newer_median': newer,
                    'warn': bool(older and newer > older * 1.6)}
    return out
