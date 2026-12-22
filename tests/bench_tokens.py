# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""What an agent reads before it writes one message: version 1.0 against this one, on the same messages.

    python tests/bench_tokens.py

Offline, with the made-up writers of test_writers.py. Tokens are an estimate:
characters / 4, not a model's tokenizer. SKILL.md is not counted on either side.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skills', 'voiceprint', 'scripts')]
from test_writers import WRITERS, write  # noqa: E402

OLD = os.path.join(HERE, 'fixtures', 'voiceprint_v1.py')
NEW = os.path.join(HERE, '..', 'skills', 'voiceprint', 'scripts', 'voiceprint.py')


def run(folder, script, *argv):
    env = dict(os.environ, VOICEPRINT_HOME=os.path.join(folder, 'home'), PYTHONUTF8='1')
    done = subprocess.run([sys.executable, os.path.abspath(script)] + list(argv), cwd=folder, env=env, timeout=120,
                          capture_output=True, encoding='utf-8')
    if done.returncode:
        raise SystemExit('%s: exit %d\n%s' % (argv[0], done.returncode, done.stderr))
    return done.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--messages', type=int, default=300)
    args = ap.parse_args()
    print('%-10s %18s %18s %8s' % ('writer', '1.0, voice.md', 'now, brief', 'less'))
    for seed, name in enumerate(WRITERS):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'sent.jsonl'), 'w', encoding='utf-8') as f:
                for i, text in enumerate(write(name, args.messages, seed)):
                    f.write(json.dumps({'id': i, 'ts': 1700000000 + 3600 * i, 'text': text}) + '\n')
            run(folder, OLD, 'ingest', '--source', 'jsonl', '--path', 'sent.jsonl', '--out', 'corpus.json')
            run(folder, OLD, 'analyze', 'corpus.json', '--out', 'profile.json')
            run(folder, OLD, 'render', 'profile.json')
            with open(os.path.join(folder, 'voice.md'), encoding='utf-8') as f:
                old = len(f.read()) // 4
            run(folder, NEW, 'quick', 'sent.jsonl')
            now = len(run(folder, NEW, 'brief', 'the report is late, can we move the review to Friday?')) // 4
        print('%-10s %18d %18d %7.1fx' % (name, old, now, old / now))


if __name__ == '__main__':
    main()
