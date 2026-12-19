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

#!/usr/bin/env python3
"""Two-layer guard keeping CAD kernel backends out of backend-neutral surfaces.

Enforces two invariants across all backend-agnostic modules:

**Layer A — static AST guard.** Parses every scanned file and rejects any
``import cadquery`` / ``from cadquery ...`` / ``import build123d`` /
``from build123d ...`` statement (top-level or local), except function-local
outward interop converters (``to_cadquery``, ``to_build123d``) inside
``vibe_cading/geometry/_interop.py``.

**Layer B — clean-subprocess runtime check.** Imports every backend-neutral
public module in a fresh Python interpreter and asserts zero ``cadquery``,
``build123d``, or ``OCP`` modules appear in ``sys.modules``, and asserts bare
``import vibe_cading`` leaves ``vibe_cading.print_settings`` and
``vibe_cading.geometry`` unloaded.

Note: deliberately defines zero classes so ``engine_api.json`` stays unaffected.
"""

from __future__ import annotations

import ast
import os
import pathlib
import subprocess
import sys

_FORBIDDEN_BACKENDS: tuple[str, ...] = ("cadquery", "build123d")
_FORBIDDEN_RUNTIME_ROOTS: tuple[str, ...] = ("cadquery", "build123d", "OCP")

_SINGLE_FILES: tuple[str, ...] = (
    "vibe_cading/__init__.py",
    "vibe_cading/_user_config.py",
    "vibe_cading/protocols.py",
    "vibe_cading/print_settings.py",
    "vibe_cading/mechanical/protocols.py",
    "vibe_cading/mechanical/screws/__init__.py",
    "vibe_cading/mechanical/screws/constants.py",
    "vibe_cading/mechanical/screws/protocol.py",
    "vibe_cading/mechanical/nuts/__init__.py",
    "vibe_cading/mechanical/nuts/protocol.py",
    "vibe_cading/mechanical/joints/__init__.py",
    "vibe_cading/mechanical/joints/protocol.py",
    "vibe_cading/mechanical/gears/__init__.py",
    "vibe_cading/mechanical/gears/base.py",
    "vibe_cading/mechanical/enclosures/__init__.py",
    "vibe_cading/rc/wheels/__init__.py",
    "vibe_cading/rc/wheels/faces/__init__.py",
    "vibe_cading/rc/wheels/faces/protocol.py",
)

_SCAN_DIRS: tuple[str, ...] = (
    "vibe_cading/geometry",
    "vibe_cading/tools",
    "vibe_cading/mcp",
)

_ALLOW_LOCAL_BY_RELPATH: dict[str, frozenset[str]] = {
    "vibe_cading/geometry/_interop.py": frozenset({"to_cadquery", "to_build123d"}),
}

LAYER_B_MODULES: tuple[str, ...] = (
    "vibe_cading",
    "vibe_cading._user_config",
    "vibe_cading.geometry",
    "vibe_cading.protocols",
    "vibe_cading.print_settings",
    "vibe_cading.mechanical.protocols",
    "vibe_cading.mechanical.screws.constants",
    "vibe_cading.mechanical.screws.protocol",
    "vibe_cading.mechanical.nuts.protocol",
    "vibe_cading.mechanical.joints.protocol",
    "vibe_cading.mechanical.gears.base",
    "vibe_cading.mechanical.enclosures.cable_clip",
    "vibe_cading.rc.wheels.hub_interfaces",
    "vibe_cading.rc.wheels.faces.protocol",
    "vibe_cading.tools.model_loader",
    "vibe_cading.tools.presets",
    "vibe_cading.tools.export",
    "vibe_cading.tools.preview",
    "vibe_cading.tools.dfam_check",
    "vibe_cading.tools.render_png",
    "vibe_cading.tools.render_3d",
    "vibe_cading.tools.step_primitives",
    "vibe_cading.mcp.tools",
)

# Backwards-compatible alias kept for callers importing the PR 1 constant name.
PR1_LAYER_B_MODULES = LAYER_B_MODULES


def _matches_prefix(name: str | None, prefixes: tuple[str, ...]) -> str | None:
    if not name:
        return None
    for prefix in prefixes:
        if name == prefix or name.startswith(prefix + "."):
            return prefix
    return None


def _scan_node_for_imports(
    node: ast.AST,
    *,
    display_path: str,
    allow_local_funcs: frozenset[str],
    violations: list[str],
) -> None:
    if isinstance(node, ast.Import):
        for alias in node.names:
            mod = _matches_prefix(alias.name, _FORBIDDEN_BACKENDS)
            if mod is not None:
                violations.append(
                    f"{display_path}:{node.lineno}: forbidden import {alias.name}"
                )
        return

    if isinstance(node, ast.ImportFrom):
        if node.level == 0:
            mod = _matches_prefix(node.module, _FORBIDDEN_BACKENDS)
            if mod is not None:
                violations.append(
                    f"{display_path}:{node.lineno}: forbidden import {node.module}"
                )
        return

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if node.name in allow_local_funcs:
            return

    for child in ast.iter_child_nodes(node):
        _scan_node_for_imports(
            child,
            display_path=display_path,
            allow_local_funcs=frozenset(),
            violations=violations,
        )


def check_file_ast(
    path: pathlib.Path,
    *,
    allow_local_funcs: frozenset[str] = frozenset(),
    repo_root: pathlib.Path | None = None,
) -> list[str]:
    """Return formatted AST violation lines for *path*."""
    display = str(path.relative_to(repo_root)) if repo_root is not None else str(path)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=display)
    except SyntaxError as exc:  # pragma: no cover
        return [f"{display}:{exc.lineno or 0}: syntax error {exc.msg}"]

    violations: list[str] = []
    if isinstance(tree, ast.Module):
        for stmt in tree.body:
            _scan_node_for_imports(
                stmt,
                display_path=display,
                allow_local_funcs=allow_local_funcs,
                violations=violations,
            )
    return violations


def collect_scanned_files(repo_root: pathlib.Path) -> list[pathlib.Path]:
    """Return the ordered list of files covered by Layer A in *repo_root*."""
    files: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    for rel in _SINGLE_FILES:
        candidate = repo_root / rel
        if candidate.exists() and candidate not in seen:
            seen.add(candidate)
            files.append(candidate)

    for rel_dir in _SCAN_DIRS:
        base = repo_root / rel_dir
        if not base.exists():
            continue
        for candidate in sorted(base.rglob("*.py")):
            if "__pycache__" in candidate.parts or "tmp" in candidate.parts:
                continue
            if candidate not in seen:
                seen.add(candidate)
                files.append(candidate)

    return files


def find_ast_violations(
    repo_root: pathlib.Path,
    extra_files: list[pathlib.Path] | None = None,
) -> list[str]:
    """Run Layer A across all scanned files (plus any *extra_files*)."""
    violations: list[str] = []
    all_files = collect_scanned_files(repo_root)
    if extra_files:
        all_files.extend(extra_files)

    for path in all_files:
        try:
            rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
        allow_funcs = _ALLOW_LOCAL_BY_RELPATH.get(rel, frozenset())
        base_root = repo_root if path.is_relative_to(repo_root) else None
        violations.extend(
            check_file_ast(path, allow_local_funcs=allow_funcs, repo_root=base_root)
        )
    return violations


def run_layer_b(
    repo_root: pathlib.Path | None = None,
    modules: tuple[str, ...] = LAYER_B_MODULES,
) -> tuple[int, str]:
    """Verify clean subprocess imports load zero backend or OCCT modules."""
    root = repo_root or pathlib.Path(__file__).resolve().parent.parent.parent
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing_pp}" if existing_pp else str(root)

    # 1. Bare import vibe_cading must not eagerly pull print_settings (load_env_file) or geometry.
    bare_probe = (
        "import sys; import vibe_cading; "
        "eager = sorted(m for m in sys.modules "
        "if m == 'vibe_cading.print_settings' or m.startswith('vibe_cading.print_settings.') "
        "or m == 'vibe_cading.geometry' or m.startswith('vibe_cading.geometry.')); "
        "print('EAGER:' + ','.join(eager)); "
        "sys.exit(1 if eager else 0)"
    )
    proc_bare = subprocess.run(
        [sys.executable, "-c", bare_probe],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
    )

    # 2. All Layer B modules must leave cadquery / build123d / OCP unloaded.
    import_stmts = "; ".join(f"__import__({m!r})" for m in modules)
    mod_probe = (
        f"import sys; {import_stmts}; "
        f"roots = {_FORBIDDEN_RUNTIME_ROOTS!r}; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in roots)); "
        "print('LEAKED:' + ','.join(leaked)); "
        "sys.exit(1 if leaked else 0)"
    )
    proc_mods = subprocess.run(
        [sys.executable, "-c", mod_probe],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
    )

    combined = "\n".join(
        part.strip()
        for part in (
            proc_bare.stdout,
            proc_bare.stderr,
            proc_mods.stdout,
            proc_mods.stderr,
        )
        if part.strip()
    )
    rc = 0 if (proc_bare.returncode == 0 and proc_mods.returncode == 0) else 1
    return rc, combined


def main() -> int:
    repo_root = pathlib.Path(__file__).resolve().parent.parent.parent
    rc = 0

    violations = find_ast_violations(repo_root)
    if violations:
        print("Layer A FAILED — forbidden CAD kernel import(s) found:")
        for line in violations:
            print(line)
        rc = 1
    else:
        print("Layer A OK: zero forbidden cadquery/build123d imports in scanned files.")

    b_rc, b_out = run_layer_b(repo_root)
    if b_rc != 0:
        print("Layer B FAILED — clean subprocess imported forbidden backend/OCCT modules:")
        if b_out:
            print(b_out)
        rc = 1
    else:
        print("Layer B OK: clean subprocess imports load zero cadquery, build123d, or OCP modules.")

    return rc


if __name__ == "__main__":
    sys.exit(main())
