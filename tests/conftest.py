"""Pytest test-collection scaffolding.

Ensures the repo root is on ``sys.path`` so tests can import
``vibe_cading.*`` and ``parts.*`` regardless of pytest invocation cwd.
"""

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


@pytest.fixture(autouse=True)
def _isolate_user_profile_env(tmp_path, monkeypatch):
    """Isolate tests from host XDG / env user-profile overrides.

    Prevents a developer's machine-wide
    ``~/.config/vibe-cading/print_profiles_user.json`` or ambient
    ``VIBE_PRINT_PROFILES_USER_PATH`` from leaking into unrelated tests.
    Individual tests can still override either variable via ``monkeypatch``.
    """
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "_isolated_xdg"))
    monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)
