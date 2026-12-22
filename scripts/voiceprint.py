#!/usr/bin/env python3
# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Forwarder: the script lives in skills/voiceprint/scripts/voiceprint.py."""
import importlib.util
import os
import sys

_REAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skills',
                     'voiceprint', 'scripts', 'voiceprint.py')
_spec = importlib.util.spec_from_file_location('voiceprint_skill', _REAL)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith('__') or k == '__version__'})

if __name__ == '__main__':
    sys.exit(_mod.main())
