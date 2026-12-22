# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""The profile store: ~/.voiceprint/<profile>/ (VOICEPRINT_HOME or --home change it).

Never the current folder, so a private corpus cannot be committed by accident.
"""
import json
import os
import re
from collections import Counter

CORPUS, CONTRAST, PROFILE, RULES, CARD = ('corpus.jsonl', 'contrast.jsonl', 'profile.json',
                                          'rules.md', 'card.md')
SCORE = 'score.json'
FILES = (CORPUS, CONTRAST, PROFILE, RULES, CARD, SCORE)
FIELDS = ('text', 'ts', 'channel', 'chat', 'who')


def home(override=None):
    return os.path.abspath(os.path.expanduser(
        override or os.environ.get('VOICEPRINT_HOME') or os.path.join('~', '.voiceprint')))


def valid_name(name):
    return bool(re.match(r'^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$', name or ''))


def profile_dir(name, override=None):
    if not valid_name(name):
        raise ValueError('a profile name is letters, digits, "-", "_" or ".": %r' % name)
    return os.path.join(home(override), name)


def _private(path, mode):
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def ensure(name, override=None):
    folder = profile_dir(name, override)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    _private(home(override), 0o700)
    _private(folder, 0o700)
    return folder


def write_text(path, text):
    """Atomic, private, LF line ends."""
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, path)


def read_rows(folder, filename):
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def write_rows(folder, filename, rows):
    write_text(os.path.join(folder, filename), ''.join(
        json.dumps({k: r.get(k) for k in FIELDS}, ensure_ascii=False) + '\n' for r in rows))


def read_profile(folder):
    path = os.path.join(folder, PROFILE)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write_profile(folder, data):
    write_text(os.path.join(folder, PROFILE), json.dumps(data, ensure_ascii=False, indent=1) + '\n')


def key(r):
    return (' '.join(r['text'].split()), round(r.get('ts') or 0), r.get('channel'), r.get('chat'))


def merge(old, new):
    """Old rows plus the new ones, without duplicates.

    The same message twice inside one export is two real messages. The same export
    read twice adds nothing: each key keeps the larger of its two counts.
    """
    have = Counter(key(r) for r in old)
    seen, out = Counter(), list(old)
    for r in new:
        k = key(r)
        seen[k] += 1
        if seen[k] > have[k]:
            out.append(r)
    out.sort(key=lambda r: r.get('ts') or 0)
    return out


def list_profiles(override=None):
    root = home(override)
    if not os.path.isdir(root):
        return []
    return [n for n in sorted(os.listdir(root))
            if valid_name(n) and os.path.exists(os.path.join(root, n, PROFILE))]


def forget(name, override=None):
    """Delete the files this tool wrote. Anything else in the folder stays."""
    folder = profile_dir(name, override)
    if not os.path.isdir(folder):
        return False
    for filename in FILES:
        for path in (os.path.join(folder, filename), os.path.join(folder, filename + '.tmp')):
            if os.path.isfile(path):
                os.remove(path)
    try:
        os.rmdir(folder)
    except OSError:
        pass
    return True


def read_score(folder):
    path = os.path.join(folder, SCORE)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write_score(folder, model):
    """The score model, or none: an old one must not outlive the corpus it was made from."""
    path = os.path.join(folder, SCORE)
    if model:
        write_text(path, json.dumps(model, ensure_ascii=False, separators=(',', ':')))
    elif os.path.exists(path):
        os.remove(path)


def read_rules(folder):
    path = os.path.join(folder, RULES)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [line[2:].strip() for line in f if line.startswith('- ')]


def write_rules(folder, rules):
    write_text(os.path.join(folder, RULES), ''.join('- %s\n' % r for r in rules))
