# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Cleaning rules for all sources."""
import re
from collections import Counter

CHAT_LIMIT = 1200
TEMPLATE_LETTERS = 40
TEMPLATE_REPEATS = 3
CONTRAST_LIMIT = 2000
LONG_FORM_CHANNELS = {'email', 'linkedin-post', 'commit', 'text'}

URL_RE = re.compile(r'<?\b(?:https?://|www\.)[^\s>|]+>?', re.I)
ONLY_PATH = re.compile(
    r'^["\']?(?:[A-Za-z]:[\\/]|~[\\/]|\.{0,2}[\\/])\S*["\']?$|^[\w.-]+(?:[\\/][\w.@-]+){2,}[\\/]?$')
COMMAND = re.compile(r'^/[A-Za-z][\w:-]*(\s.{0,200})?$')
SYSTEM_LINE = re.compile(r'^\[(Request interrupted|Pasted text|Image)[^\]]*\]$')
TOKEN_SHAPES = re.compile(
    r'\bsk-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_\w{20,}|\bxox[abpors]-[A-Za-z0-9-]{8,}'
    r'|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{30,}|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.'
    r'|-----BEGIN [A-Z ]*PRIVATE KEY-----')
SAID_SECRET = re.compile(
    r'\b(password|passwd|passcode|pwd|pin|otp|api[ _-]?key|secret|token|kata ?sandi)\b\s*'
    r'(?:is\b|[:=]|nya\b|adalah\b)\s*(?=\S*\d)\S{4,}', re.I)
URL_SECRET = re.compile(
    r'[?&](token|key|secret|sig|signature|access_token|password|auth)=[^&\s]{6,}|://[^/\s:@]+:[^/\s@]+@', re.I)
LONG_RUN = re.compile(r'[A-Za-z0-9_+=/-]{24,}')

# Marks of machine-written text: heading, bold, em-dash, a list of two lines or more.
SUSPECT = re.compile(r'(?m)^#{1,6}\s+\S|\*\*[^*\n]+\*\*|\u2014|^\s*[-*\u2022]\s+\S.*\n\s*[-*\u2022]\s+\S')


def has_secret(text):
    if TOKEN_SHAPES.search(text) or SAID_SECRET.search(text) or URL_SECRET.search(text):
        return True
    # Ids inside a plain link are not secrets, so links are left out of this rule.
    for run in LONG_RUN.findall(URL_RE.sub(' ', text)):
        if re.search(r'[A-Za-z]', run) and re.search(r'\d', run):
            return True
    return False


def why_drop(text, channel):
    """The rule that drops this message, or None."""
    t = text.strip()
    if not t:
        return 'empty'
    if t.startswith('<'):
        return 'markup'
    if '```' in t:
        return 'code'
    if URL_RE.search(t) and not URL_RE.sub('', t).strip(' \t\n.,:;!?()[]-'):
        return 'only-link'
    if '\n' not in t and ONLY_PATH.match(t):
        return 'only-path'
    if '\n' not in t and COMMAND.match(t):
        return 'command'
    if SYSTEM_LINE.match(t):
        return 'system'
    if len(t) > CHAT_LIMIT and channel not in LONG_FORM_CHANNELS:
        return 'pasted'
    if has_secret(t):
        return 'secret'
    return None


def template_key(text):
    """The first 40 letters. None for a message with fewer: "ok" is not a template."""
    letters = ''.join(c for c in text.lower() if c.isalpha())
    return letters[:TEMPLATE_LETTERS] if len(letters) >= TEMPLATE_LETTERS else None


def p75_length(rows):
    lens = sorted(len(r['text']) for r in rows)
    return lens[int(round(0.75 * (len(lens) - 1)))] if lens else 0


def clean(rows, keep_suspects=False):
    """(kept rows, Counter of what was dropped, by rule)."""
    dropped, kept = Counter(), []
    for r in rows:
        why = why_drop(r['text'], r.get('channel'))
        if why:
            dropped[why] += 1
        else:
            kept.append(r)
    keys = Counter(k for k in (template_key(r['text']) for r in kept) if k)
    out = []
    for r in kept:
        if keys.get(template_key(r['text']), 0) >= TEMPLATE_REPEATS:
            dropped['template'] += 1
        else:
            out.append(r)
    if not keep_suspects and len(out) >= 30:
        marked = [bool(SUSPECT.search(r['text'])) for r in out]
        # Only when the person almost never writes that way.
        if sum(marked) <= 0.05 * len(out):
            limit = 3 * p75_length(out)
            final = [r for r, m in zip(out, marked) if not (m and len(r['text']) > limit)]
            if len(final) < len(out):
                dropped['suspect'] += len(out) - len(final)
            out = final
    return out, dropped


def clean_contrast(rows):
    """The other side: drop code and secrets, keep the prose, cap the length."""
    out = []
    for r in rows:
        text = re.sub(r'```.*?(```|\Z)', ' ', r['text'], flags=re.S).strip()[:CONTRAST_LIMIT].strip()
        if text and not text.startswith('<') and not has_secret(text):
            out.append(dict(r, text=text))
    return out


def unique_texts(rows):
    """Exact duplicates count once for samples."""
    seen, out = set(), []
    for r in rows:
        key = ' '.join(r['text'].lower().split())
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out
