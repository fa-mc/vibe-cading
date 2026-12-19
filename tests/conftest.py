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
    """Isolate tests from host ``local/``, XDG, and ``.env`` user-config overrides.

    Sets ``VIBE_PRINT_PROFILES_USER_PATH`` and ``VIBE_PRESETS_PATH`` to ``""``
    rather than deleting them so ``vibe_cading._env.load_env_file()``
    (``os.environ.setdefault``) cannot re-inject paths from a developer's
    ``.env``. Individual tests can still override any variable via
    ``monkeypatch``.
    """
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "_isolated_xdg"))
    monkeypatch.setenv("VIBE_USER_CONFIG_DIR", str(tmp_path / "_isolated_local"))
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", "")
    monkeypatch.setenv("VIBE_PRESETS_PATH", "")
