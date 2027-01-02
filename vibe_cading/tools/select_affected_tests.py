#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pure-stdlib AST import-graph affected-test selector and dynamic CI shard planner.

Determines which pytest modules must run for a set of changed repository paths
(or a git revision range ``--base .. --head``), with zero third-party
dependencies and zero CAD kernel imports.

Design principles
-----------------
1. **Conservative by default:** any change to shared core runtime, geometry,
   design, tooling, MCP, packaging, CI workflows, test infrastructure, deleted
   or renamed Python modules, syntax-broken Python files, unmapped non-doc
   files, or scheduled / manually dispatched runs falls back to ``mode = "full"``
   (all 6 shards + ``ci/test`` + examples).
2. **PEP 562 lazy-export precision:** parses ``_LAZY_EXPORTS`` / ``_EXPORTS``
   dict literals in package ``__init__.py`` files (and skips ``if TYPE_CHECKING:``
   blocks) so ``from vibe_cading.mechanical.enclosures import HingedStorageBox``
   traces directly to ``hinged_storage_box.py`` without pulling in unrelated
   sibling test suites. Wildcard or unmapped package imports fall back
   conservatively to all submodules of that package.
3. **String-target & config tracking:** scans non-docstring string literals and
   subprocess import snippets in ``tests/`` for ``vibe_cading.*`` / ``parts.*``
   targets, plus ``build.toml`` presets -> ``tests/test_topology.py`` and active
   ``[[component]]`` entries in ``reference_contracts.toml``.
4. **Dynamic shard sizing:** estimates worker-second cost from
   ``FILE_WEIGHT_HINTS`` in ``tests/_sharding.py`` (plus AST test counts for
   unmapped files) to allocate 1 shard for lightweight leaf-model PRs, scale up
   to 6 shards for larger affected subsets, and never allocate more shards than
   selected test files.

Note: all module-level helper types are ``_``-prefixed so ``engine_api.json``
stays unaffected.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import math
import re
import subprocess
import tomllib
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]

# Source trees parsed into the static AST import graph.
_SCAN_ROOTS: tuple[str, ...] = ("vibe_cading", "parts", "examples", "tests")
_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {"__pycache__", "tmp", ".worktrees", ".git", ".claude", "experiments"}
)

# Full-suite shard count and dynamic scaling thresholds (worker-seconds).
FULL_SHARD_COUNT: int = 6
SINGLE_SHARD_WEIGHT_CEILING: float = 300.0
TARGET_WEIGHT_PER_SHARD: float = 250.0
_DEFAULT_WEIGHT_PER_TEST: float = 0.35

# Fast core contract sanity tests always included when ``mode == "affected"``.
CORE_CONTRACT_TESTS: tuple[str, ...] = (
    "tests/test_ci_sharding.py",
    "tests/test_select_affected_tests.py",
    "tests/test_protocols.py",
    "tests/test_tolerance_profile.py",
    "tests/test_imports.py",
    "tests/tools/test_demo_colors.py",
    "tests/tools/test_engine_api_allowed_values.py",
    "tests/tools/test_engine_api_schema_1_4.py",
    "tests/design/test_intent.py",
)

# Core shared runtime, contract, tooling, packaging, CI, and test-infra paths
# whose modification conservatively triggers the full 6-way test suite.
_FULL_TRIGGER_EXACT: frozenset[str] = frozenset(
    {
        "vibe_cading/__init__.py",
        "vibe_cading/_b123d_utils.py",
        "vibe_cading/_env.py",
        "vibe_cading/_user_config.py",
        "vibe_cading/protocols.py",
        "vibe_cading/print_settings.py",
        "vibe_cading/print_profiles.json",
        "pyproject.toml",
        "hatch_build.py",
        "pytest.ini",
        "tests/conftest.py",
        "tests/_sharding.py",
        "print_profiles.json.example",
        "reference_contracts.toml",
        "build.toml",
    }
)

_FULL_TRIGGER_PREFIXES: tuple[str, ...] = (
    "vibe_cading/geometry/",
    "vibe_cading/design/",
    "vibe_cading/tools/",
    "vibe_cading/mcp/",
    ".github/workflows/",
)

_FULL_TRIGGER_GLOBS: tuple[str, ...] = ("requirements*.txt",)

# Non-doc data files whose exact test consumers are known statically.
_STATIC_DATA_CONSUMERS: Mapping[str, tuple[str, ...]] = {
    "vibe_cading/engine_api.json": (
        "tests/test_imports.py",
        "tests/tools/test_engine_api_allowed_values.py",
        "tests/tools/test_engine_api_schema_1_4.py",
        "tests/mcp/test_tools.py",
    ),
    "tests/mcp/tool_contract_snapshot.json": (
        "tests/mcp/test_tool_contract_snapshot.py",
    ),
}

# Documentation and metadata-only paths that execute no model/runtime code.
_DOC_META_PREFIXES: tuple[str, ...] = (
    "docs/",
    "vibe/",
    "assets/",
)

_DOC_META_EXACT: frozenset[str] = frozenset(
    {
        "CHANGELOG.md",
        "CONTRIBUTING.md",
        "LICENSE",
        "LICENSE-FAQ.md",
        "NOTICE",
        "README.md",
        "AGENTS.md",
        "TODO.md",
        ".flake8",
        ".gitignore",
        ".dockerignore",
        ".env.example",
        "experiments/.gitkeep",
    }
)

# Regex matching repo module/class dotted targets in test string literals.
_DOTTED_TARGET_RE = re.compile(
    r"\b((?:vibe_cading|parts)(?:\.[A-Za-z_][A-Za-z0-9_]*)+)\b"
)

_ZERO_SHA = "0" * 40


@dataclass(frozen=True)
class _ModuleInfo:
    """Static AST summary for a single scanned Python file."""

    rel_path: str
    module: str
    is_package: bool
    lazy_exports: dict[str, tuple[str, str]]
    defined_names: frozenset[str]
    test_func_count: int
    ci_markers: frozenset[str]
    parse_error: bool = False


@dataclass(frozen=True)
class _ImportGraph:
    """Directed static dependency graph across scanned repo Python files."""

    # rel_path -> set of repo-relative .py paths it depends on
    deps: dict[str, set[str]]
    # rel_path -> set of repo-relative .py paths that depend on it
    reverse_deps: dict[str, set[str]]
    # dotted module name -> repo-relative .py path
    module_to_path: dict[str, str]
    # repo-relative .py path -> _ModuleInfo
    modules: dict[str, _ModuleInfo]
    # sorted repo-relative paths of all tests/**/test_*.py files
    all_test_files: tuple[str, ...]
    # sorted repo-relative paths of all examples/*.py files
    example_files: tuple[str, ...]
    # set of repo-relative paths that failed ast.parse
    parse_error_files: frozenset[str]


@dataclass(frozen=True)
class _SelectionPlan:
    """Result of affected-test selection and dynamic shard sizing."""

    mode: str  # "full" | "affected" | "skip"
    reason: str
    event: str
    changed_files: tuple[str, ...]
    deleted_files: tuple[str, ...]
    test_files: tuple[str, ...]
    shard_count: int
    shards: tuple[int, ...]
    estimated_weight: float
    run_cadquery_test: bool
    run_examples: bool

    def to_dict(self) -> dict[str, Any]:
        matrix_shards = list(self.shards) if self.shards else [0]
        return {
            "mode": self.mode,
            "reason": self.reason,
            "event": self.event,
            "changed_files": list(self.changed_files),
            "deleted_files": list(self.deleted_files),
            "test_files": list(self.test_files),
            "test_file_count": len(self.test_files),
            "shard_count": self.shard_count,
            "shards": list(self.shards),
            "shards_json": json.dumps(list(self.shards)),
            "matrix_shards_json": json.dumps(matrix_shards),
            "estimated_weight": round(self.estimated_weight, 2),
            "run_cadquery_test": self.run_cadquery_test,
            "run_examples": self.run_examples,
        }


# ---------------------------------------------------------------------------
# Path normalization & classification helpers
# ---------------------------------------------------------------------------


def _normalize_rel_path(path: str) -> str:
    cleaned = path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _path_to_module(rel_path: str) -> tuple[str, bool]:
    """Convert repo-relative POSIX ``.py`` path to ``(dotted_module, is_package)``."""
    p = Path(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        return ".".join(parts[:-1]), True
    return ".".join(parts), False


def _is_test_file(rel_path: str) -> bool:
    if not rel_path.startswith("tests/") or not rel_path.endswith(".py"):
        return False
    return Path(rel_path).name.startswith("test_")


def _is_doc_or_meta_file(rel_path: str) -> bool:
    if rel_path in _DOC_META_EXACT:
        return True
    if rel_path.startswith(_DOC_META_PREFIXES):
        return True
    if rel_path.endswith(".md"):
        return True
    if Path(rel_path).name.startswith("LICENSE"):
        return True
    return False


def _is_full_suite_trigger(rel_path: str) -> bool:
    if rel_path in _FULL_TRIGGER_EXACT:
        return True
    # Any conftest.py anywhere under tests/ (root or nested) is implicitly
    # loaded by pytest across its directory subtree.
    if rel_path.startswith("tests/") and Path(rel_path).name == "conftest.py":
        return True
    if rel_path.startswith(_FULL_TRIGGER_PREFIXES):
        return True
    for pat in _FULL_TRIGGER_GLOBS:
        if fnmatch.fnmatch(rel_path, pat):
            return True
    return False


def _discover_test_files(repo_root: Path) -> tuple[str, ...]:
    """Fast filesystem glob of ``tests/**/test_*.py`` (no AST parsing)."""
    tests_dir = repo_root / "tests"
    if not tests_dir.is_dir():
        return ()
    found: list[str] = []
    for path in sorted(tests_dir.rglob("test_*.py")):
        rel_parts = path.relative_to(repo_root).parts
        if any(part in _SKIP_DIR_NAMES for part in rel_parts):
            continue
        found.append(path.relative_to(repo_root).as_posix())
    return tuple(found)


# ---------------------------------------------------------------------------
# Weight hints loader (pure AST read of tests/_sharding.py)
# ---------------------------------------------------------------------------


def load_weight_hints(repo_root: Path = _REPO_ROOT) -> tuple[dict[str, float], float]:
    """Load ``(FILE_WEIGHT_HINTS, DEFAULT_WEIGHT_PER_TEST)`` from ``tests/_sharding.py``.

    Uses pure ``ast.literal_eval`` so it works against arbitrary ``repo_root``
    checkouts (including synthetic test trees) without importing ``tests``.
    """
    sharding_path = repo_root / "tests" / "_sharding.py"
    if not sharding_path.is_file():
        return {}, _DEFAULT_WEIGHT_PER_TEST
    try:
        tree = ast.parse(
            sharding_path.read_text(encoding="utf-8"),
            filename=str(sharding_path),
        )
    except (OSError, SyntaxError):
        return {}, _DEFAULT_WEIGHT_PER_TEST

    hints: dict[str, float] = {}
    default_per_test = _DEFAULT_WEIGHT_PER_TEST
    for stmt in tree.body:
        name: str | None = None
        value: ast.expr | None = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            if isinstance(stmt.targets[0], ast.Name):
                name = stmt.targets[0].id
                value = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            name = stmt.target.id
            value = stmt.value
        if name is None or value is None:
            continue
        if name == "FILE_WEIGHT_HINTS":
            try:
                parsed = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                continue
            if isinstance(parsed, dict):
                hints = {
                    str(k): float(v)
                    for k, v in parsed.items()
                    if isinstance(k, str) and isinstance(v, (int, float))
                }
        elif name == "DEFAULT_WEIGHT_PER_TEST":
            try:
                parsed_f = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                continue
            if isinstance(parsed_f, (int, float)):
                default_per_test = float(parsed_f)
    return hints, default_per_test


# ---------------------------------------------------------------------------
# AST extraction helpers (TYPE_CHECKING-aware, PEP 562 _LAZY_EXPORTS/_EXPORTS)
# ---------------------------------------------------------------------------


def _is_type_checking_expr(expr: ast.expr) -> bool:
    """True when *expr* checks ``TYPE_CHECKING`` or ``<mod>.TYPE_CHECKING``."""
    if isinstance(expr, ast.Name) and expr.id == "TYPE_CHECKING":
        return True
    if isinstance(expr, ast.Attribute) and expr.attr == "TYPE_CHECKING":
        return True
    return False


def _is_not_type_checking_expr(expr: ast.expr) -> bool:
    return (
        isinstance(expr, ast.UnaryOp)
        and isinstance(expr.op, ast.Not)
        and _is_type_checking_expr(expr.operand)
    )


def _iter_runtime_stmts(body: Sequence[ast.stmt]) -> Iterable[ast.stmt]:
    """Yield statements reachable at runtime without descending into expressions.

    Skips ``if TYPE_CHECKING:`` bodies (keeping their ``else:`` branch) and
    handles ``if not TYPE_CHECKING:`` symmetrically. Descending only into
    statement lists avoids walking hundreds of thousands of expression nodes
    when scanning imports.
    """
    stack: list[Sequence[ast.stmt]] = [body]
    while stack:
        stmts = stack.pop()
        for stmt in stmts:
            yield stmt
            if isinstance(stmt, ast.If):
                if _is_type_checking_expr(stmt.test):
                    if stmt.orelse:
                        stack.append(stmt.orelse)
                elif _is_not_type_checking_expr(stmt.test):
                    if stmt.body:
                        stack.append(stmt.body)
                else:
                    if stmt.orelse:
                        stack.append(stmt.orelse)
                    if stmt.body:
                        stack.append(stmt.body)
            elif isinstance(
                stmt,
                (
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                    ast.With,
                    ast.AsyncWith,
                ),
            ):
                if stmt.body:
                    stack.append(stmt.body)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                if stmt.orelse:
                    stack.append(stmt.orelse)
                if stmt.body:
                    stack.append(stmt.body)
            elif isinstance(stmt, (ast.Try, ast.TryStar)):
                if stmt.finalbody:
                    stack.append(stmt.finalbody)
                if stmt.orelse:
                    stack.append(stmt.orelse)
                for handler in reversed(stmt.handlers):
                    if handler.body:
                        stack.append(handler.body)
                if stmt.body:
                    stack.append(stmt.body)
            elif isinstance(stmt, ast.Match):
                for case in reversed(stmt.cases):
                    if case.body:
                        stack.append(case.body)


def _iter_runtime_nodes(root: ast.AST) -> Iterable[ast.AST]:
    """Yield all AST nodes reachable at runtime, skipping ``if TYPE_CHECKING:``."""
    stack: list[ast.AST] = [root]
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, ast.If):
            if _is_type_checking_expr(node.test):
                stack.extend(reversed(node.orelse))
                continue
            if _is_not_type_checking_expr(node.test):
                stack.extend(reversed(node.body))
                continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def _extract_lazy_exports(tree: ast.Module) -> dict[str, tuple[str, str]]:
    """Parse top-level ``_LAZY_EXPORTS`` / ``_EXPORTS`` dict literals."""
    exports: dict[str, tuple[str, str]] = {}
    for stmt in tree.body:
        target_name: str | None = None
        value: ast.expr | None = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            if isinstance(stmt.targets[0], ast.Name):
                target_name = stmt.targets[0].id
                value = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target_name = stmt.target.id
            value = stmt.value
        if target_name not in ("_LAZY_EXPORTS", "_EXPORTS") or value is None:
            continue
        if not isinstance(value, ast.Dict):
            continue
        for k_node, v_node in zip(value.keys, value.values):
            if not (isinstance(k_node, ast.Constant) and isinstance(k_node.value, str)):
                continue
            if not (
                isinstance(v_node, (ast.Tuple, ast.List))
                and len(v_node.elts) == 2
                and isinstance(v_node.elts[0], ast.Constant)
                and isinstance(v_node.elts[0].value, str)
                and isinstance(v_node.elts[1], ast.Constant)
                and isinstance(v_node.elts[1].value, str)
            ):
                continue
            exports[k_node.value] = (v_node.elts[0].value, v_node.elts[1].value)
    return exports


def _extract_defined_top_level_names(tree: ast.Module) -> frozenset[str]:
    """Collect names directly bound at module top-level (skipping TYPE_CHECKING)."""
    names: set[str] = set()

    def _collect_stmts(stmts: Sequence[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(stmt.name)
            elif isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name):
                        names.add(tgt.id)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                names.add(stmt.target.id)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    bound = alias.asname or alias.name.split(".", 1)[0]
                    names.add(bound)
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    if alias.name != "*":
                        names.add(alias.asname or alias.name)
            elif isinstance(stmt, ast.If):
                if _is_type_checking_expr(stmt.test):
                    _collect_stmts(stmt.orelse)
                elif _is_not_type_checking_expr(stmt.test):
                    _collect_stmts(stmt.body)
                else:
                    _collect_stmts(stmt.body)
                    _collect_stmts(stmt.orelse)
            elif isinstance(stmt, ast.Try):
                _collect_stmts(stmt.body)
                for handler in stmt.handlers:
                    _collect_stmts(handler.body)
                _collect_stmts(stmt.orelse)
                _collect_stmts(stmt.finalbody)

    _collect_stmts(tree.body)
    return frozenset(names)


def _count_test_functions(tree: ast.Module) -> int:
    """Estimate collected test count in a test module from top-level/class ``def test_*``."""
    count = 0
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name.startswith("test_"):
                count += 1
        elif isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
            for item in stmt.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name.startswith("test_"):
                        count += 1
    return count


def _extract_ci_markers(tree: ast.Module, source: str) -> frozenset[str]:
    """Detect ``cadquery_vtk`` / ``mcp_sdk`` pytest marks in a test AST."""
    if "cadquery_vtk" not in source and "mcp_sdk" not in source:
        return frozenset()
    found: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr in ("cadquery_vtk", "mcp_sdk")
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "mark"
        ):
            found.add(node.attr)
    return frozenset(found)


def _resolve_relative_module(
    current_module: str,
    is_package: bool,
    level: int,
    rel_module: str | None,
) -> str | None:
    """Resolve a Python relative import to an absolute dotted module name."""
    if level <= 0:
        return rel_module
    pkg_parts = current_module.split(".") if is_package else current_module.split(".")[:-1]
    strip = level - 1
    if strip > len(pkg_parts):
        return None
    anchor = pkg_parts[: len(pkg_parts) - strip] if strip else pkg_parts
    if rel_module:
        return ".".join(anchor + rel_module.split("."))
    return ".".join(anchor) if anchor else None


def _resolve_export_target_module(pkg_module: str, mod_spec: str) -> str | None:
    """Resolve a relative or absolute module path inside ``_LAZY_EXPORTS`` / ``_EXPORTS``."""
    if not mod_spec:
        return None
    if not mod_spec.startswith("."):
        return mod_spec
    dots = len(mod_spec) - len(mod_spec.lstrip("."))
    rest = mod_spec[dots:] or None
    return _resolve_relative_module(pkg_module, True, dots, rest)


# ---------------------------------------------------------------------------
# Import graph construction
# ---------------------------------------------------------------------------


def build_import_graph(repo_root: Path = _REPO_ROOT) -> _ImportGraph:
    """Parse all Python files under scanned roots and build the static import graph."""
    repo_root = repo_root.resolve()
    py_files: list[str] = []
    for root_name in _SCAN_ROOTS:
        root_dir = repo_root / root_name
        if not root_dir.is_dir():
            continue
        for path in sorted(root_dir.rglob("*.py")):
            rel_parts = path.relative_to(repo_root).parts
            if any(part in _SKIP_DIR_NAMES for part in rel_parts):
                continue
            py_files.append(path.relative_to(repo_root).as_posix())

    # Pass 1: parse ASTs and index modules, packages, and lazy export tables.
    trees: dict[str, ast.Module] = {}
    sources: dict[str, str] = {}
    modules: dict[str, _ModuleInfo] = {}
    module_to_path: dict[str, str] = {}
    parse_errors: set[str] = set()

    for rel_path in py_files:
        mod_name, is_pkg = _path_to_module(rel_path)
        full_path = repo_root / rel_path
        try:
            source = full_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=rel_path)
        except (OSError, SyntaxError):
            parse_errors.add(rel_path)
            modules[rel_path] = _ModuleInfo(
                rel_path=rel_path,
                module=mod_name,
                is_package=is_pkg,
                lazy_exports={},
                defined_names=frozenset(),
                test_func_count=0,
                ci_markers=frozenset(),
                parse_error=True,
            )
            module_to_path[mod_name] = rel_path
            continue

        trees[rel_path] = tree
        sources[rel_path] = source
        lazy_exports = _extract_lazy_exports(tree) if is_pkg else {}
        defined_names = _extract_defined_top_level_names(tree) if is_pkg else frozenset()
        test_count = _count_test_functions(tree) if _is_test_file(rel_path) else 0
        markers = _extract_ci_markers(tree, source) if _is_test_file(rel_path) else frozenset()
        modules[rel_path] = _ModuleInfo(
            rel_path=rel_path,
            module=mod_name,
            is_package=is_pkg,
            lazy_exports=lazy_exports,
            defined_names=defined_names,
            test_func_count=test_count,
            ci_markers=markers,
        )
        module_to_path[mod_name] = rel_path

    # Precompute package -> all submodule rel_paths for conservative fallback.
    package_submodules: dict[str, set[str]] = {}
    for mod_name, rel_path in module_to_path.items():
        parts = mod_name.split(".")
        for depth in range(1, len(parts)):
            ancestor = ".".join(parts[:depth])
            if ancestor in module_to_path and modules[module_to_path[ancestor]].is_package:
                package_submodules.setdefault(ancestor, set()).add(rel_path)

    def _add_with_ancestors(target_mod: str, dest: set[str]) -> bool:
        """Add ``target_mod`` and its ancestor package ``__init__.py`` paths to *dest*."""
        target_path = module_to_path.get(target_mod)
        if target_path is None:
            return False
        dest.add(target_path)
        parts = target_mod.split(".")
        for depth in range(1, len(parts)):
            anc_mod = ".".join(parts[:depth])
            anc_path = module_to_path.get(anc_mod)
            if anc_path is not None and modules[anc_path].is_package:
                dest.add(anc_path)
        return True

    def _resolve_symbol_from_module(
        target_mod: str,
        symbol: str,
        dest: set[str],
        _seen: set[tuple[str, str]] | None = None,
    ) -> None:
        """Resolve ``from <target_mod> import <symbol>`` with PEP 562 precision."""
        seen = _seen if _seen is not None else set()
        key = (target_mod, symbol)
        if key in seen:
            return
        seen.add(key)

        target_path = module_to_path.get(target_mod)
        if target_path is None:
            # Namespace package without __init__.py: check if target_mod.symbol is a module.
            sub_mod = f"{target_mod}.{symbol}" if symbol != "*" else ""
            if sub_mod and sub_mod in module_to_path:
                _add_with_ancestors(sub_mod, dest)
            return

        _add_with_ancestors(target_mod, dest)
        info = modules[target_path]
        if not info.is_package:
            return

        if symbol == "*":
            dest.update(package_submodules.get(target_mod, ()))
            return

        # 1. Direct submodule: `from pkg import submod`
        sub_mod = f"{target_mod}.{symbol}"
        if sub_mod in module_to_path:
            _add_with_ancestors(sub_mod, dest)
            return

        # 2. PEP 562 lazy export map (`_LAZY_EXPORTS` / `_EXPORTS`)
        if symbol in info.lazy_exports:
            exp_mod_spec, exp_attr = info.lazy_exports[symbol]
            resolved_mod = _resolve_export_target_module(target_mod, exp_mod_spec)
            if resolved_mod is not None:
                _resolve_symbol_from_module(resolved_mod, exp_attr, dest, seen)
            return

        # 3. Directly defined or eagerly imported at top-level of __init__.py
        if symbol in info.defined_names:
            return

        # 4. Unmapped symbol on a package (e.g., custom __getattr__): conservative fallback.
        dest.update(package_submodules.get(target_mod, ()))

    def _collect_ast_imports(
        tree: ast.Module,
        *,
        source: str,
        current_module: str,
        is_package: bool,
        dest: set[str],
    ) -> None:
        """Extract all runtime import edges from *tree* into *dest*."""
        bound_packages: dict[str, str] = {}

        # Fast statement-only pass covers Import / ImportFrom (skips all expressions).
        for stmt in _iter_runtime_stmts(tree.body):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    imported = alias.name
                    if imported in module_to_path:
                        _add_with_ancestors(imported, dest)
                        if modules[module_to_path[imported]].is_package:
                            bound_packages[alias.asname or imported] = imported
                    else:
                        parts = imported.split(".")
                        for depth in range(len(parts) - 1, 0, -1):
                            prefix = ".".join(parts[:depth])
                            if prefix in module_to_path:
                                _add_with_ancestors(prefix, dest)
                                break

            elif isinstance(stmt, ast.ImportFrom):
                base_mod = _resolve_relative_module(
                    current_module, is_package, stmt.level, stmt.module
                )
                if not base_mod:
                    continue
                for alias in stmt.names:
                    if alias.name == "*":
                        _resolve_symbol_from_module(base_mod, "*", dest)
                    else:
                        sub_mod = f"{base_mod}.{alias.name}"
                        if (
                            sub_mod in module_to_path
                            and modules[module_to_path[sub_mod]].is_package
                        ):
                            _add_with_ancestors(sub_mod, dest)
                            bound_packages[alias.asname or alias.name] = sub_mod
                        else:
                            _resolve_symbol_from_module(base_mod, alias.name, dest)

        # Expression scan ONLY when needed: bound package objects or `import_module(`.
        need_import_module = "import_module" in source
        if not bound_packages and not need_import_module:
            return

        for node in _iter_runtime_nodes(tree):
            if bound_packages and isinstance(node, ast.Attribute):
                owner_chain = _dotted_expr_name(node.value)
                if owner_chain and owner_chain in bound_packages:
                    _resolve_symbol_from_module(
                        bound_packages[owner_chain], node.attr, dest
                    )
            elif isinstance(node, ast.Call):
                if need_import_module:
                    func = node.func
                    is_import_mod = (
                        (isinstance(func, ast.Name) and func.id == "import_module")
                        or (isinstance(func, ast.Attribute) and func.attr == "import_module")
                    )
                    if (
                        is_import_mod
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        mod_arg = node.args[0].value
                        if mod_arg.startswith("."):
                            pkg_ctx = (
                                current_module
                                if is_package
                                else ".".join(current_module.split(".")[:-1])
                            )
                            resolved = _resolve_export_target_module(pkg_ctx, mod_arg)
                        else:
                            resolved = mod_arg
                        if resolved and resolved in module_to_path:
                            _add_with_ancestors(resolved, dest)
                if (
                    bound_packages
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) >= 2
                ):
                    owner_chain = _dotted_expr_name(node.args[0])
                    if owner_chain and owner_chain in bound_packages:
                        pkg_mod = bound_packages[owner_chain]
                        if (
                            isinstance(node.args[1], ast.Constant)
                            and isinstance(node.args[1].value, str)
                        ):
                            _resolve_symbol_from_module(
                                pkg_mod, node.args[1].value, dest
                            )
                        else:
                            dest.update(package_submodules.get(pkg_mod, ()))

    def _resolve_dotted_target_string(target: str, dest: set[str]) -> None:
        """Resolve a dotted string literal like ``vibe_cading.a.b.ClassName``."""
        if target in module_to_path:
            # Link the module (or package __init__.py only, without sibling fanout).
            _add_with_ancestors(target, dest)
            return
        parts = target.split(".")
        for drop in (1, 2):
            if len(parts) - drop < 2:
                break
            parent = ".".join(parts[:-drop])
            if parent in module_to_path:
                attr = parts[-drop]
                _resolve_symbol_from_module(parent, attr, dest)
                return

    def _collect_test_string_targets(
        tree: ast.Module,
        *,
        source: str,
        current_module: str,
        is_package: bool,
        dest: set[str],
    ) -> None:
        """Single-pass scan of non-docstring string targets in a test module."""
        if "vibe_cading" not in source and "parts" not in source:
            return

        _ast_type = ast.AST
        _const_type = ast.Constant
        _seq_types = (ast.Tuple, ast.List)
        _scope_types = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        _expr_type = ast.Expr

        stack: list[ast.AST] = [tree]
        while stack:
            node = stack.pop()
            if isinstance(node, _const_type):
                text = node.value
                if not isinstance(text, str):
                    continue
                if "vibe_cading" not in text and "parts" not in text:
                    continue
                if ("import " in text or "from " in text) and (
                    "vibe_cading." in text or "parts." in text
                ):
                    try:
                        snippet_tree = ast.parse(text)
                    except SyntaxError:
                        snippet_tree = None
                    if snippet_tree is not None:
                        _collect_ast_imports(
                            snippet_tree,
                            source=text,
                            current_module=current_module,
                            is_package=is_package,
                            dest=dest,
                        )
                        continue
                for match in _DOTTED_TARGET_RE.finditer(text):
                    _resolve_dotted_target_string(match.group(1), dest)
                continue

            if isinstance(node, _seq_types) and len(node.elts) >= 2:
                first, second = node.elts[0], node.elts[1]
                if (
                    isinstance(first, _const_type)
                    and isinstance(first.value, str)
                    and isinstance(second, _const_type)
                    and isinstance(second.value, str)
                    and first.value in module_to_path
                    and second.value.isidentifier()
                ):
                    _resolve_symbol_from_module(first.value, second.value, dest)

            skip_doc: ast.AST | None = None
            if isinstance(node, _scope_types):
                body = node.body
                if (
                    body
                    and isinstance(body[0], _expr_type)
                    and isinstance(body[0].value, _const_type)
                    and isinstance(body[0].value.value, str)
                ):
                    skip_doc = body[0]

            for val in node.__dict__.values():
                if isinstance(val, _ast_type):
                    if val is not skip_doc:
                        stack.append(val)
                elif isinstance(val, list):
                    for item in val:
                        if isinstance(item, _ast_type) and item is not skip_doc:
                            stack.append(item)

    # Pass 2: build forward & reverse dependency maps.
    deps: dict[str, set[str]] = {p: set() for p in py_files}
    for rel_path, tree in trees.items():
        info = modules[rel_path]
        src = sources[rel_path]
        file_deps: set[str] = set()
        _collect_ast_imports(
            tree,
            source=src,
            current_module=info.module,
            is_package=info.is_package,
            dest=file_deps,
        )
        if rel_path.startswith("tests/"):
            _collect_test_string_targets(
                tree,
                source=src,
                current_module=info.module,
                is_package=info.is_package,
                dest=file_deps,
            )
        file_deps.discard(rel_path)
        deps[rel_path] = file_deps

    # Link tests to any nested ancestor conftest.py (pytest loads ancestor
    # conftest files implicitly, so model imports inside a nested conftest
    # propagate to every test in its subtree).
    nested_conftests: dict[str, str] = {}
    for p in py_files:
        if p.startswith("tests/") and p != "tests/conftest.py" and Path(p).name == "conftest.py":
            parent_dir = Path(p).parent.as_posix()
            nested_conftests[parent_dir] = p
    if nested_conftests:
        for p in py_files:
            if not p.startswith("tests/") or p == "tests/conftest.py":
                continue
            cur_dir = Path(p).parent
            while True:
                dir_str = cur_dir.as_posix()
                cf = nested_conftests.get(dir_str)
                if cf is not None and cf != p:
                    deps[p].add(cf)
                if dir_str in ("tests", ".", ""):
                    break
                cur_dir = cur_dir.parent

    # Link build.toml public presets -> tests/test_topology.py so editing any
    # preset-referenced model triggers topology checks automatically.
    build_toml_path = repo_root / "build.toml"
    topology_test = "tests/test_topology.py"
    if build_toml_path.is_file() and topology_test in deps:
        try:
            build_data = tomllib.loads(build_toml_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            build_data = {}
        presets = build_data.get("presets", {})
        if isinstance(presets, dict):
            for preset_cfg in presets.values():
                if isinstance(preset_cfg, dict) and isinstance(preset_cfg.get("model"), str):
                    _resolve_dotted_target_string(preset_cfg["model"], deps[topology_test])

    reverse_deps: dict[str, set[str]] = {p: set() for p in py_files}
    for src_path, targets in deps.items():
        for tgt in targets:
            reverse_deps.setdefault(tgt, set()).add(src_path)

    all_tests = tuple(sorted(p for p in py_files if _is_test_file(p)))
    example_files = tuple(sorted(p for p in py_files if p.startswith("examples/")))
    return _ImportGraph(
        deps=deps,
        reverse_deps=reverse_deps,
        module_to_path=module_to_path,
        modules=modules,
        all_test_files=all_tests,
        example_files=example_files,
        parse_error_files=frozenset(parse_errors),
    )


def _dotted_expr_name(expr: ast.expr) -> str | None:
    """Reconstruct ``a.b.c`` from nested ``ast.Attribute`` / ``ast.Name`` nodes."""
    parts: list[str] = []
    cur: ast.expr = expr
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _active_reference_contract_modules(
    repo_root: Path,
    graph: _ImportGraph,
) -> set[str]:
    """Return repo-relative module paths referenced by active ``[[component]]`` rows."""
    ref_path = repo_root / "reference_contracts.toml"
    if not ref_path.is_file():
        return set()
    try:
        data = tomllib.loads(ref_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return set()
    components = data.get("component", [])
    if not isinstance(components, list):
        return set()
    out: set[str] = set()
    for row in components:
        if not isinstance(row, dict) or not isinstance(row.get("model"), str):
            continue
        model_str = row["model"]
        parts = model_str.split(".")
        for drop in (0, 1, 2):
            if len(parts) - drop < 2:
                break
            cand = ".".join(parts[: len(parts) - drop])
            if cand in graph.module_to_path:
                out.add(graph.module_to_path[cand])
                break
    return out


# ---------------------------------------------------------------------------
# Weight estimation & dynamic shard sizing
# ---------------------------------------------------------------------------


def estimate_test_weight(
    test_files: Sequence[str],
    graph: _ImportGraph | None,
    weight_hints: Mapping[str, float],
    default_per_test: float = _DEFAULT_WEIGHT_PER_TEST,
) -> float:
    """Compute total estimated worker-seconds for *test_files*."""
    total = 0.0
    for rel_path in test_files:
        if rel_path in weight_hints:
            total += float(weight_hints[rel_path])
        else:
            info = graph.modules.get(rel_path) if graph is not None else None
            n_tests = info.test_func_count if info is not None else 1
            total += max(1.0, float(n_tests) * default_per_test)
    return total


def compute_shard_count(
    mode: str,
    estimated_weight: float,
    num_test_files: int,
) -> int:
    """Determine CI matrix shard count from selection *mode*, weight, and file count."""
    if mode == "skip":
        return 0
    if mode == "full":
        return FULL_SHARD_COUNT
    if num_test_files <= 0:
        return 0
    if estimated_weight <= SINGLE_SHARD_WEIGHT_CEILING:
        return 1
    raw = min(
        FULL_SHARD_COUNT,
        max(2, math.ceil(estimated_weight / TARGET_WEIGHT_PER_SHARD)),
    )
    return max(1, min(raw, num_test_files))


# ---------------------------------------------------------------------------
# Core selection entry point
# ---------------------------------------------------------------------------


def _reverse_closure(graph: _ImportGraph, seeds: Iterable[str]) -> set[str]:
    """Compute all scanned files transitively depending on any seed path."""
    visited: set[str] = set()
    queue: deque[str] = deque()
    for seed in seeds:
        if seed in graph.modules and seed not in visited:
            visited.add(seed)
            queue.append(seed)
    while queue:
        cur = queue.popleft()
        for dependent in graph.reverse_deps.get(cur, ()):
            if dependent not in visited:
                visited.add(dependent)
                queue.append(dependent)
    return visited


def _is_pyproject_version_only_change(
    repo_root: Path,
    base: str,
    head: str = "HEAD",
) -> bool:
    """Return True iff ``pyproject.toml`` differs solely in ``[project].version``.

    Compares ``merge-base(base, head):pyproject.toml`` against
    ``head:pyproject.toml`` via stdlib ``tomllib``. Any git failure, TOML parse
    error, missing ``[project].version``, or change to any other key returns
    ``False`` so callers fall back conservatively to the full suite.
    """
    base_clean = (base or "").strip()
    head_clean = (head or "HEAD").strip() or "HEAD"
    if not base_clean or base_clean == _ZERO_SHA:
        return False

    mb_proc = subprocess.run(
        ["git", "-C", str(repo_root), "merge-base", base_clean, head_clean],
        capture_output=True,
        text=True,
    )
    if mb_proc.returncode != 0:
        return False
    merge_base = mb_proc.stdout.strip()
    if not merge_base:
        return False

    def _load_pyproject(rev: str) -> dict[str, Any] | None:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{rev}:pyproject.toml"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return None
        try:
            parsed = tomllib.loads(proc.stdout)
        except tomllib.TOMLDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None

    base_doc = _load_pyproject(merge_base)
    head_doc = _load_pyproject(head_clean)
    if base_doc is None or head_doc is None:
        return False

    base_proj = base_doc.get("project")
    head_proj = head_doc.get("project")
    if not (isinstance(base_proj, dict) and isinstance(head_proj, dict)):
        return False
    if not (
        isinstance(base_proj.get("version"), str)
        and isinstance(head_proj.get("version"), str)
    ):
        return False

    base_proj.pop("version")
    head_proj.pop("version")
    return base_doc == head_doc


def select_affected_tests(
    changed_files: Sequence[str],
    *,
    deleted_files: Sequence[str] = (),
    event: str = "pull_request",
    force_full: bool = False,
    pyproject_version_only: bool = False,
    repo_root: Path = _REPO_ROOT,
    graph: _ImportGraph | None = None,
) -> _SelectionPlan:
    """Compute the CI test-selection and sharding plan for *changed_files*."""
    repo_root = repo_root.resolve()
    norm_changed = tuple(
        sorted({_normalize_rel_path(p) for p in changed_files if p.strip()})
    )
    norm_deleted = tuple(
        sorted({_normalize_rel_path(p) for p in deleted_files if p.strip()})
    )
    weight_hints, default_per_test = load_weight_hints(repo_root)

    def _full_plan(reason: str) -> _SelectionPlan:
        all_tests = (
            graph.all_test_files if graph is not None else _discover_test_files(repo_root)
        )
        full_weight = estimate_test_weight(
            all_tests, graph, weight_hints, default_per_test
        )
        return _SelectionPlan(
            mode="full",
            reason=reason,
            event=event,
            changed_files=norm_changed,
            deleted_files=norm_deleted,
            test_files=all_tests,
            shard_count=FULL_SHARD_COUNT,
            shards=tuple(range(FULL_SHARD_COUNT)),
            estimated_weight=full_weight,
            run_cadquery_test=True,
            run_examples=True,
        )

    # 1. Explicit full triggers: scheduled nightly, manual dispatch, --force-full.
    if force_full:
        return _full_plan("force_full")
    if event in ("schedule", "workflow_dispatch"):
        return _full_plan(f"event:{event}")

    # 2. Deleted / renamed Python files -> conservative full fallback.
    deleted_py = [p for p in norm_deleted if p.endswith(".py")]
    for p in norm_changed:
        if p.endswith(".py") and not (repo_root / p).is_file():
            deleted_py.append(p)
    if deleted_py:
        return _full_plan(f"deleted_python:{deleted_py[0]}")

    # 3. Deleted non-doc files -> conservative full fallback.
    for p in norm_deleted:
        if not _is_doc_or_meta_file(p):
            return _full_plan(f"deleted_non_doc:{p}")

    # 4. Pre-graph classification so full-suite triggers and doc-only pushes
    #    return immediately without parsing the full repository AST.
    all_touched = sorted(set(norm_changed) | set(norm_deleted))
    if not all_touched:
        if event == "push":
            return _SelectionPlan(
                mode="skip",
                reason="no_changes_on_push",
                event=event,
                changed_files=norm_changed,
                deleted_files=norm_deleted,
                test_files=(),
                shard_count=0,
                shards=(),
                estimated_weight=0.0,
                run_cadquery_test=False,
                run_examples=False,
            )
        all_tests_set = set(
            graph.all_test_files if graph is not None else _discover_test_files(repo_root)
        )
        core_existing = tuple(sorted(p for p in CORE_CONTRACT_TESTS if p in all_tests_set))
        weight = estimate_test_weight(
            core_existing, graph, weight_hints, default_per_test
        )
        sc = compute_shard_count("affected", weight, len(core_existing))
        return _SelectionPlan(
            mode="affected",
            reason="no_changes_pr_core_sanity",
            event=event,
            changed_files=norm_changed,
            deleted_files=norm_deleted,
            test_files=core_existing,
            shard_count=sc,
            shards=tuple(range(sc)),
            estimated_weight=weight,
            run_cadquery_test=False,
            run_examples=False,
        )

    doc_only = True
    doc_extra_tests: set[str] = set()
    static_consumer_tests: set[str] = set()
    py_candidates: set[str] = set()

    for rel_path in norm_changed:
        if rel_path == "pyproject.toml" and pyproject_version_only:
            doc_only = False
            static_consumer_tests.add("tests/mcp/test_packaging.py")
            continue
        if _is_full_suite_trigger(rel_path):
            return _full_plan(f"full_trigger:{rel_path}")
        if _is_doc_or_meta_file(rel_path):
            if rel_path.endswith(".md") or rel_path.startswith(("docs/", "vibe/")):
                doc_extra_tests.add("tests/tools/test_check_doc_links.py")
            continue

        doc_only = False
        if rel_path in _STATIC_DATA_CONSUMERS:
            static_consumer_tests.update(_STATIC_DATA_CONSUMERS[rel_path])
            continue

        if rel_path.endswith(".py") and any(
            rel_path.startswith(f"{root}/") for root in _SCAN_ROOTS
        ):
            py_candidates.add(rel_path)
            continue

        # Any other non-doc file whose impact cannot be proven statically -> full.
        return _full_plan(f"unmapped_file:{rel_path}")

    # 5. Doc/meta-only changes: skip on push to main, run fast core sanity on PR.
    if doc_only:
        if event == "push":
            return _SelectionPlan(
                mode="skip",
                reason="doc_only_push",
                event=event,
                changed_files=norm_changed,
                deleted_files=norm_deleted,
                test_files=(),
                shard_count=0,
                shards=(),
                estimated_weight=0.0,
                run_cadquery_test=False,
                run_examples=False,
            )
        all_tests_set = set(
            graph.all_test_files if graph is not None else _discover_test_files(repo_root)
        )
        selected = tuple(
            sorted((set(CORE_CONTRACT_TESTS) | doc_extra_tests) & all_tests_set)
        )
        weight = estimate_test_weight(selected, graph, weight_hints, default_per_test)
        sc = compute_shard_count("affected", weight, len(selected))
        return _SelectionPlan(
            mode="affected",
            reason="doc_only_pr_sanity",
            event=event,
            changed_files=norm_changed,
            deleted_files=norm_deleted,
            test_files=selected,
            shard_count=sc,
            shards=tuple(range(sc)),
            estimated_weight=weight,
            run_cadquery_test=False,
            run_examples=False,
        )

    # 6. Build static import graph and compute transitive reverse closure.
    if graph is None:
        graph = build_import_graph(repo_root)

    for rel_path in sorted(py_candidates):
        if rel_path not in graph.modules:
            return _full_plan(f"unmapped_file:{rel_path}")
        if rel_path in graph.parse_error_files:
            return _full_plan(f"syntax_error:{rel_path}")

    if graph.parse_error_files:
        bad = sorted(graph.parse_error_files)[0]
        return _full_plan(f"graph_parse_error:{bad}")

    impacted = _reverse_closure(graph, py_candidates)
    selected_set: set[str] = {p for p in impacted if _is_test_file(p)}
    selected_set.update(p for p in py_candidates if _is_test_file(p))
    selected_set.update(
        p for p in (static_consumer_tests | doc_extra_tests)
        if p in graph.modules and _is_test_file(p)
    )
    selected_set.update(p for p in CORE_CONTRACT_TESTS if p in graph.modules)

    selected_tests = tuple(sorted(selected_set))
    weight = estimate_test_weight(selected_tests, graph, weight_hints, default_per_test)
    # Count files guaranteed to collect runnable tests in zero-CadQuery CI
    # (excluding optional-dep-only marked modules that may skip at module scope).
    runnable_file_count = (
        sum(
            1
            for p in selected_tests
            if p in graph.modules
            and graph.modules[p].test_func_count > 0
            and not graph.modules[p].ci_markers
        )
        or sum(
            1
            for p in selected_tests
            if p in graph.modules and graph.modules[p].test_func_count > 0
        )
        or len(selected_tests)
    )
    shard_count = compute_shard_count("affected", weight, runnable_file_count)

    # Determine whether `ci/test` (CadQuery/VTK/MCP/reference conformance) is needed.
    # Also run `ci/test` when `tests/design/test_intent.py` itself is edited because
    # `ci/test` is the only job running it under `VIBE_REQUIRE_JSONSCHEMA=1`.
    has_optional_marker = any(
        bool(graph.modules[t].ci_markers) for t in selected_tests if t in graph.modules
    )
    active_ref_mods = _active_reference_contract_modules(repo_root, graph)
    touches_ref_model = bool(impacted & active_ref_mods)
    edited_jsonschema_suite = "tests/design/test_intent.py" in norm_changed
    run_cadquery_test = (
        has_optional_marker or touches_ref_model or edited_jsonschema_suite
    )

    # Run examples smoke tests when any example or its transitive dependency changed.
    run_examples = bool(impacted & set(graph.example_files))

    return _SelectionPlan(
        mode="affected",
        reason="ast_import_graph",
        event=event,
        changed_files=norm_changed,
        deleted_files=norm_deleted,
        test_files=selected_tests,
        shard_count=shard_count,
        shards=tuple(range(shard_count)),
        estimated_weight=weight,
        run_cadquery_test=run_cadquery_test,
        run_examples=run_examples,
    )


# ---------------------------------------------------------------------------
# Git diff helper & GitHub Actions output formatting
# ---------------------------------------------------------------------------


def git_changed_files(
    repo_root: Path,
    base: str,
    head: str = "HEAD",
) -> tuple[list[str], list[str]] | None:
    """Return ``(changed_files, deleted_files)`` via ``git diff --name-status``.

    Uses three-dot ``base...head`` (merge-base to head) with ``--no-renames`` so
    renamed modules surface as explicit ``D`` + ``A`` pairs. Returns ``None`` if
    *base* is missing/all-zeros or ``git`` fails, signalling callers to fall back
    conservatively to ``mode = "full"``.
    """
    base_clean = (base or "").strip()
    head_clean = (head or "HEAD").strip() or "HEAD"
    if not base_clean or base_clean == _ZERO_SHA:
        return None
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "diff",
            "--name-status",
            "--no-renames",
            f"{base_clean}...{head_clean}",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return None

    changed: list[str] = []
    deleted: list[str] = []
    for raw_line in proc.stdout.splitlines():
        if not raw_line.strip():
            continue
        parts = raw_line.split("\t", 1)
        if len(parts) != 2:
            continue
        status, rel_path = parts[0].strip(), _normalize_rel_path(parts[1])
        if status.startswith("D"):
            deleted.append(rel_path)
        else:
            changed.append(rel_path)
    return changed, deleted


def format_github_outputs(plan: _SelectionPlan) -> str:
    """Format *plan* as ``key=value`` lines for ``$GITHUB_OUTPUT``."""
    data = plan.to_dict()
    test_files_str = " ".join(plan.test_files) if plan.mode == "affected" else ""
    test_files_json = json.dumps(list(plan.test_files) if plan.mode == "affected" else [])
    lines = [
        f"mode={data['mode']}",
        f"reason={data['reason']}",
        f"shard_count={data['shard_count']}",
        f"shards_json={data['shards_json']}",
        f"matrix_shards_json={data['matrix_shards_json']}",
        f"test_file_count={data['test_file_count']}",
        f"test_files={test_files_str}",
        f"test_files_json={test_files_json}",
        f"estimated_weight={data['estimated_weight']}",
        f"run_cadquery_test={'true' if plan.run_cadquery_test else 'false'}",
        f"run_examples={'true' if plan.run_examples else 'false'}",
    ]
    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Select affected pytest files and dynamic CI shard counts via a "
            "pure-stdlib AST static import graph."
        )
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_REPO_ROOT,
        help="Repository root directory (default: auto-detected).",
    )
    parser.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="Explicit repo-relative changed file paths (bypasses git diff).",
    )
    parser.add_argument(
        "--deleted",
        nargs="*",
        default=(),
        help="Explicit repo-relative deleted file paths (used with --files).",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Base git ref/SHA for three-dot diff (<base>...<head>).",
    )
    parser.add_argument(
        "--head",
        default="HEAD",
        help="Head git ref/SHA for three-dot diff (default: HEAD).",
    )
    parser.add_argument(
        "--event",
        choices=("pull_request", "push", "schedule", "workflow_dispatch"),
        default="pull_request",
        help="GitHub Actions event name (default: pull_request).",
    )
    parser.add_argument(
        "--force-full",
        action="store_true",
        help="Force full 6-way test suite regardless of changed files.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="emit_json",
        help="Print the selection plan as JSON to stdout.",
    )
    parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="Append GitHub Actions outputs to this file path (e.g. $GITHUB_OUTPUT).",
    )
    parser.add_argument(
        "--test-files-out",
        type=Path,
        default=None,
        help="Optional path to write newline-separated selected test files.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    repo_root = args.repo_root.resolve()

    if args.force_full or args.event in ("schedule", "workflow_dispatch"):
        plan = select_affected_tests(
            (),
            event=args.event,
            force_full=args.force_full,
            repo_root=repo_root,
        )
    elif args.files is not None:
        plan = select_affected_tests(
            args.files,
            deleted_files=args.deleted,
            event=args.event,
            repo_root=repo_root,
        )
    elif args.base is not None:
        diff_res = git_changed_files(repo_root, args.base, args.head)
        if diff_res is None:
            plan = select_affected_tests(
                (),
                event=args.event,
                force_full=True,
                repo_root=repo_root,
            )
            plan = _SelectionPlan(
                mode=plan.mode,
                reason="missing_or_invalid_base_ref",
                event=plan.event,
                changed_files=plan.changed_files,
                deleted_files=plan.deleted_files,
                test_files=plan.test_files,
                shard_count=plan.shard_count,
                shards=plan.shards,
                estimated_weight=plan.estimated_weight,
                run_cadquery_test=plan.run_cadquery_test,
                run_examples=plan.run_examples,
            )
        else:
            changed, deleted = diff_res
            pyproject_ver_only = (
                "pyproject.toml" in changed
                and _is_pyproject_version_only_change(repo_root, args.base, args.head)
            )
            plan = select_affected_tests(
                changed,
                deleted_files=deleted,
                event=args.event,
                pyproject_version_only=pyproject_ver_only,
                repo_root=repo_root,
            )
    else:
        plan = select_affected_tests(
            (),
            event=args.event,
            force_full=True,
            repo_root=repo_root,
        )

    if args.github_output is not None:
        args.github_output.parent.mkdir(parents=True, exist_ok=True)
        with args.github_output.open("a", encoding="utf-8") as fh:
            fh.write(format_github_outputs(plan))

    if args.test_files_out is not None:
        args.test_files_out.parent.mkdir(parents=True, exist_ok=True)
        args.test_files_out.write_text(
            "\n".join(plan.test_files) + ("\n" if plan.test_files else ""),
            encoding="utf-8",
        )

    if args.emit_json:
        print(json.dumps(plan.to_dict(), indent=2))
    else:
        print(
            f"mode={plan.mode} reason={plan.reason} "
            f"tests={len(plan.test_files)} shards={plan.shard_count} "
            f"weight={plan.estimated_weight:.1f}s "
            f"cadquery_test={plan.run_cadquery_test} examples={plan.run_examples}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
