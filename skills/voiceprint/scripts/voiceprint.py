#!/usr/bin/env python3
# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""voiceprint: measure how a person writes, from messages they already sent.

    quick [PATH...]     find the source, read, clean, measure, save the profile
    learn [PATH...]     add a source to a profile
    profiles            list the saved profiles
    forget NAME --yes   delete a profile
    samples             print real messages, varied or nearest to a text
    brief "SUBJECT"     what to read before writing one message
    check [FILE]        hold a draft against the voice (--fix, --diff, --json)
    card                print the voice card again (--full for every habit)
    rules add|list|remove   rules you state yourself; they beat the numbers
    diff A B            what changed between two profiles, or before and after a date
    demo                see it work on a made-up writer, no setup

The 1.0 commands still work: ingest, analyze, render, check --profile.
Data lives in ~/.voiceprint (VOICEPRINT_HOME or --home change it).
Exit codes: 0 done, 1 error, 2 cannot go on without more from you.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from vplib import __version__  # noqa: E402
from vplib.legacy import CHANGELOG_PATH, write_json  # noqa: E402,F401

OLD = ('ingest', 'analyze', 'render')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if '--version' in argv or '--changelog' in argv or (argv and argv[0] in OLD) or (
            argv[:1] == ['check'] and any(a.split('=')[0] == '--profile' for a in argv)):
        from vplib import legacy
        return legacy.main(argv)
    try:
        from vplib import cli
    except ImportError:
        print(__doc__)
        return 0 if argv[:1] in ([], ['-h'], ['--help']) else 1
    return cli.main(argv, __doc__, os.path.abspath(__file__))


if __name__ == '__main__':
    sys.exit(main())
