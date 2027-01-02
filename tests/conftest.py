"""Pytest test-collection scaffolding and deterministic CI sharding hook.

Ensures the repo root is on ``sys.path`` so tests can import
``vibe_cading.*`` and ``parts.*`` regardless of pytest invocation cwd, and
exposes ``--shard-index`` / ``--shard-count`` for balanced file-level CI
matrix sharding.
"""

import os
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tests._sharding import select_shard_items, validate_shard_args  # noqa: E402


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("sharding", "Deterministic CI test sharding")
    group.addoption(
        "--shard-index",
        action="store",
        type=int,
        default=None,
        help="0-based CI shard index (requires --shard-count).",
    )
    group.addoption(
        "--shard-count",
        action="store",
        type=int,
        default=None,
        help="Total number of CI shards (requires --shard-index).",
    )


def pytest_configure(config: pytest.Config) -> None:
    shard_index = config.getoption("--shard-index")
    shard_count = config.getoption("--shard-count")
    try:
        validate_shard_args(shard_index, shard_count)
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc


def _item_rel_path(item: pytest.Item) -> str:
    try:
        return Path(item.path).resolve().relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return item.nodeid.split("::", 1)[0]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    shard_index = config.getoption("--shard-index")
    shard_count = config.getoption("--shard-count")
    if shard_index is None or shard_count is None:
        return

    selected, deselected = select_shard_items(
        items,
        key_fn=_item_rel_path,
        shard_index=shard_index,
        shard_count=shard_count,
    )
    if deselected:
        items[:] = selected
        config.hook.pytest_deselected(items=deselected)


_SKIP_CQ_VTK_RE = re.compile(r"\b(cadquery|vtk)\b", re.IGNORECASE)
_SKIP_MCP_RE = re.compile(r"\bmcp\b", re.IGNORECASE)


def _check_unmarked_optional_skip(
    reason: str,
    *,
    has_cq_vtk_mark: bool,
    has_mcp_mark: bool,
) -> str | None:
    """Return an error message if a zero-CadQuery CI skip lacks its required marker."""
    if _SKIP_CQ_VTK_RE.search(reason) and not has_cq_vtk_mark:
        return (
            "Test skipped due to missing CadQuery/VTK in VIBE_EXPECT_NO_CADQUERY=1 "
            f"without @pytest.mark.cadquery_vtk (skip reason: {reason!r}). "
            "Add @pytest.mark.cadquery_vtk so ci/test runs it."
        )
    if _SKIP_MCP_RE.search(reason) and not has_mcp_mark:
        return (
            "Test skipped due to missing mcp SDK in VIBE_EXPECT_NO_CADQUERY=1 "
            f"without @pytest.mark.mcp_sdk (skip reason: {reason!r}). "
            "Add @pytest.mark.mcp_sdk so ci/test runs it."
        )
    return None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[object]):
    outcome = yield
    if os.environ.get("VIBE_EXPECT_NO_CADQUERY") != "1":
        return
    report = outcome.get_result()
    if report.when not in ("setup", "call") or not report.skipped:
        return
    # Skip `xfail` (wasxfail) and check only real skips.
    if hasattr(report, "wasxfail"):
        return
    reason = ""
    if isinstance(report.longrepr, tuple) and len(report.longrepr) >= 3:
        reason = str(report.longrepr[2])
    else:
        reason = str(report.longrepr or "")
    err = _check_unmarked_optional_skip(
        reason,
        has_cq_vtk_mark=item.get_closest_marker("cadquery_vtk") is not None,
        has_mcp_mark=item.get_closest_marker("mcp_sdk") is not None,
    )
    if err is not None:
        report.outcome = "failed"
        report.longrepr = err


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
