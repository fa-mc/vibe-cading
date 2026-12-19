# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Private helpers for resolving the user-config directory across checkouts and worktrees.

Stdlib-only (no CAD kernel, no MCP SDK, no subprocess calls) and defines zero
public classes so ``engine_api.json`` stays untouched.
"""

from __future__ import annotations

import os
from pathlib import Path


def primary_checkout_root(repo_root: Path) -> Path:
    """Return the primary git checkout root when *repo_root* is a linked worktree.

    Parses ``<repo_root>/.git`` (``gitdir: ...``) and ``<gitdir>/commondir`` in
    pure stdlib without spawning ``git``. Relative ``commondir`` values (e.g.
    ``../..``) are resolved with ``.resolve()`` before checking
    ``common_git_dir.name == ".git"``. Falls back to *repo_root* for normal
    clones, non-git installs, submodules, or unexpected layouts.
    """
    dot_git = repo_root / ".git"
    if not dot_git.is_file():
        return repo_root

    try:
        content = dot_git.read_text(encoding="utf-8")
    except OSError:
        return repo_root

    gitdir_str: str | None = None
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith("gitdir:"):
            gitdir_str = line[len("gitdir:"):].strip()
            break
    if not gitdir_str:
        return repo_root

    gitdir = Path(gitdir_str)
    if not gitdir.is_absolute():
        gitdir = repo_root / gitdir
    gitdir = gitdir.resolve()

    commondir_file = gitdir / "commondir"
    if not commondir_file.is_file():
        return repo_root

    try:
        commondir_str = commondir_file.read_text(encoding="utf-8").strip()
    except OSError:
        return repo_root
    if not commondir_str:
        return repo_root

    common_git_dir = Path(commondir_str)
    if not common_git_dir.is_absolute():
        common_git_dir = gitdir / common_git_dir
    common_git_dir = common_git_dir.resolve()

    if common_git_dir.name == ".git":
        return common_git_dir.parent
    return repo_root


def xdg_user_config_dir() -> Path | None:
    """Return ``${XDG_CONFIG_HOME:-~/.config}/vibe-cading`` per the XDG Base Dir spec.

    Relative ``XDG_CONFIG_HOME`` values are ignored and fall back to
    ``~/.config``. Returns ``None`` if the home directory cannot be resolved.
    """
    xdg_config = os.getenv("XDG_CONFIG_HOME")
    if xdg_config and Path(xdg_config).is_absolute():
        config_base = Path(xdg_config)
    else:
        try:
            config_base = Path.home() / ".config"
        except (RuntimeError, OSError):
            return None
    return config_base / "vibe-cading"


def resolve_user_config_dir(repo_root: Path) -> Path | None:
    """Resolve the active non-secret user-config directory.

    Precedence:
    1. Non-empty ``VIBE_USER_CONFIG_DIR`` env var (returned verbatim, even if
       nonexistent, so tests and contract checks can isolate cleanly).
    2. ``<primary_checkout_root>/local`` when inside a git checkout or source
       tree (``primary / ".git"`` or ``primary / "pyproject.toml"`` exists).
    3. XDG fallback (``xdg_user_config_dir()``) for wheel-only installs outside
       a repository checkout.
    """
    env_dir = os.getenv("VIBE_USER_CONFIG_DIR")
    if env_dir:
        return Path(env_dir)

    primary = primary_checkout_root(repo_root)
    if (primary / ".git").exists() or (primary / "pyproject.toml").exists():
        return primary / "local"

    return xdg_user_config_dir()
