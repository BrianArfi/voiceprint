# python-ok: public skill, runs on strangers' machines with no build step; plugin directories reject binaries
"""Every test runs with a temp home: the tool never sees the real user's files."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'skills', 'voiceprint', 'scripts')
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)


@pytest.fixture(autouse=True)
def sandbox_home(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    for name, sub in (('HOME', ''), ('USERPROFILE', ''), ('VOICEPRINT_HOME', '.voiceprint'),
                      ('CLAUDE_CONFIG_DIR', '.claude'), ('CODEX_HOME', '.codex')):
        monkeypatch.setenv(name, str(home / sub) if sub else str(home))
    monkeypatch.delenv('SLACK_USER_TOKEN', raising=False)
    return home
