# SPDX-License-Identifier: Apache-2.0

"""Unit and contract guards for deterministic CI sharding and optional-dep markers.

Verifies:
1. ``tests._sharding.select_shard_items`` partitions 100% of items across shards
   ``0..N-1`` (strictly disjoint, complete union, order-preserving, file-local,
   and deterministic independent of input file ordering).
2. Top heavy test files spread across distinct shards and newly added unmapped
   files balance automatically via test-count fallback.
3. Invalid ``--shard-index`` / ``--shard-count`` arguments fail loudly.
4. Every test in ``tests/`` gated on ``cadquery``, ``vtk``, or ``mcp`` carries
   the corresponding ``@pytest.mark.cadquery_vtk`` or ``@pytest.mark.mcp_sdk``
   marker so de-duplicated ``ci/test`` never leaves an optional-dependency test
   silently skipped in both CI jobs.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._sharding import (
    FILE_WEIGHT_HINTS,
    assign_files_to_shards,
    select_shard_items,
    validate_shard_args,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 1. Pure sharding partition invariants
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("shard_count", [1, 2, 4, 6, 7])
def test_shard_partition_completeness_disjointness_and_locality(shard_count: int) -> None:
    """Shards 0..N-1 form an exact, disjoint, order-preserving, file-local partition."""
    # Mix weighted real paths, unmapped/new paths, and single-item files.
    files = [
        ("tests/test_foldable_foosball.py", 18),
        ("tests/mechanical/test_wave1b_threads_clamp.py", 34),
        ("tests/mechanical/test_hinged_storage_box.py", 64),
        ("tests/test_rc_wheels.py", 71),
        ("tests/test_threads.py", 30),
        ("tests/mechanical/test_hero_models_manufacturing_intent.py", 80),
        ("tests/brand_new_unmapped_a.py", 25),
        ("tests/brand_new_unmapped_b.py", 12),
        ("tests/brand_new_single.py", 1),
    ]
    items = [f"{path}::test_{i}" for path, count in files for i in range(count)]

    seen: set[str] = set()
    file_to_shard: dict[str, int] = {}
    total_selected = 0

    for shard_idx in range(shard_count):
        selected, deselected = select_shard_items(
            items,
            key_fn=lambda nodeid: nodeid.split("::", 1)[0],
            shard_index=shard_idx,
            shard_count=shard_count,
        )
        assert len(selected) + len(deselected) == len(items)
        # Preserve original item ordering within each shard.
        positions = [items.index(x) for x in selected]
        assert positions == sorted(positions)

        # Strict disjointness across shards & file locality.
        for nodeid in selected:
            assert nodeid not in seen, f"Duplicate item {nodeid} in shard {shard_idx}"
            seen.add(nodeid)
            fpath = nodeid.split("::", 1)[0]
            if fpath in file_to_shard:
                assert file_to_shard[fpath] == shard_idx
            else:
                file_to_shard[fpath] = shard_idx
        total_selected += len(selected)

    assert total_selected == len(items)
    assert seen == set(items)


def test_sharding_is_deterministic_and_spreads_heaviest_files() -> None:
    """Heavy files land on distinct shards and assignment is order-independent."""
    real_files = sorted(
        p.relative_to(_REPO_ROOT).as_posix()
        for p in (_REPO_ROOT / "tests").rglob("test_*.py")
    )
    assert len(real_files) >= 50

    counts_forward = {p: 10 for p in real_files}
    counts_reversed = {p: 10 for p in reversed(real_files)}
    assign_fwd = assign_files_to_shards(counts_forward, shard_count=6)
    assign_rev = assign_files_to_shards(counts_reversed, shard_count=6)
    assert assign_fwd == assign_rev

    # Every file in the repo maps to a valid shard in 0..5.
    assert set(assign_fwd.keys()) == set(real_files)
    assert set(assign_fwd.values()) == set(range(6))

    # Top 6 heaviest files MUST land on 6 distinct shards.
    ranked_hints = [
        p
        for p, _w in sorted(FILE_WEIGHT_HINTS.items(), key=lambda kv: (-kv[1], kv[0]))
        if p in counts_forward
    ]
    assert len(ranked_hints) >= 6
    top6_shards = [assign_fwd[p] for p in ranked_hints[:6]]
    assert len(set(top6_shards)) == 6, (
        f"Expected top 6 heaviest files on 6 distinct shards, got {list(zip(ranked_hints[:6], top6_shards))}"
    )

    # Unmapped brand-new files get distributed across shards automatically.
    synthetic_counts = {f"tests/new_suite_{i}.py": 20 for i in range(6)}
    synth_assign = assign_files_to_shards(synthetic_counts, shard_count=3, weight_hints={})
    assert sorted(synth_assign.values()) == [0, 0, 1, 1, 2, 2]


def test_validate_shard_args_and_cli_hook_end_to_end() -> None:
    """Invalid shard args fail loudly; live pytest CLI hooks partition cleanly."""
    assert validate_shard_args(None, None) is False
    assert validate_shard_args(0, 1) is True
    assert validate_shard_args(5, 6) is True

    for bad in [(0, None), (None, 6), (0, 0), (-1, 6), (6, 6), (2, -3)]:
        with pytest.raises(ValueError):
            validate_shard_args(*bad)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)

    # CLI rejects out-of-range shard index with pytest UsageError (exit code 4).
    bad_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "--shard-index=6",
            "--shard-count=6",
            "tests/test_ci_sharding.py",
        ],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert bad_proc.returncode == 4
    assert "--shard-index" in (bad_proc.stderr + bad_proc.stdout)

    # Live CLI collection across 3 shards on 4 lightweight files partitions 100%.
    subset = [
        "tests/test_ci_sharding.py",
        "tests/mcp/test_missing_extra.py",
        "tests/tools/test_check_mcp_import_isolation.py",
        "tests/tools/test_check_license_headers.py",
    ]

    def _collect(extra_args: list[str]) -> list[str]:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", *extra_args, *subset],
            cwd=str(_REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return [
            line.strip()
            for line in proc.stdout.splitlines()
            if "::" in line and not line.startswith("=")
        ]

    baseline = _collect([])
    assert len(baseline) >= 8

    shard_lists = [
        _collect([f"--shard-index={i}", "--shard-count=3"]) for i in range(3)
    ]
    union_items: list[str] = []
    for sl in shard_lists:
        assert not (set(union_items) & set(sl)), "Live CLI shards overlapped!"
        union_items.extend(sl)
    assert set(union_items) == set(baseline)
    assert len(union_items) == len(baseline)


# ---------------------------------------------------------------------------
# 2. Optional-dependency marker completeness guard (AST + positive control)
# ---------------------------------------------------------------------------


def _marker_names_from_expr(expr: ast.expr) -> set[str]:
    """Extract pytest marker names from a decorator or ``pytestmark`` AST node."""
    names: set[str] = set()
    if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        for elt in expr.elts:
            names.update(_marker_names_from_expr(elt))
        return names
    if isinstance(expr, ast.Call):
        return _marker_names_from_expr(expr.func)
    if (
        isinstance(expr, ast.Attribute)
        and isinstance(expr.value, ast.Attribute)
        and expr.value.attr == "mark"
    ):
        names.add(expr.attr)
    return names


def _opt_dep_requirements_in_node(node: ast.AST) -> set[str]:
    """Return required CI markers ('cadquery_vtk', 'mcp_sdk') referenced by ``node``.

    Detects:
    - ``pytest.importorskip("cadquery" | "vtk" | "mcp")`` and bare ``importorskip(...)``
    - ``find_spec("cadquery" | "vtk" | "mcp")`` (excluding ``assert find_spec(...) is None``
      absence guards such as ``test_zero_cadquery_ci_guard``)
    - ``try: import cadquery/vtk/mcp ... except ...: pytest.skip(...)`` (or bare ``skip(...)``)
    """
    required: set[str] = set()

    def _pkg_to_marker(pkg: str) -> str | None:
        root = pkg.split(".", 1)[0]
        if root in ("cadquery", "vtk"):
            return "cadquery_vtk"
        if root == "mcp":
            return "mcp_sdk"
        return None

    def _is_call_named(call: ast.Call, name: str) -> bool:
        if isinstance(call.func, ast.Name) and call.func.id == name:
            return True
        if isinstance(call.func, ast.Attribute) and call.func.attr == name:
            return True
        return False

    # Collect `assert ... find_spec(...) is None` nodes so zero-dep absence assertions
    # (which assert cadquery is NOT installed) do not false-positive.
    absence_find_specs: set[int] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assert) and isinstance(sub.test, ast.Compare):
            cmp = sub.test
            if (
                len(cmp.ops) == 1
                and isinstance(cmp.ops[0], ast.Is)
                and len(cmp.comparators) == 1
                and isinstance(cmp.comparators[0], ast.Constant)
                and cmp.comparators[0].value is None
                and isinstance(cmp.left, ast.Call)
                and _is_call_named(cmp.left, "find_spec")
            ):
                absence_find_specs.add(id(cmp.left))

    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            if (
                _is_call_named(sub, "importorskip")
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
            ):
                marker = _pkg_to_marker(sub.args[0].value)
                if marker is not None:
                    required.add(marker)
            elif (
                _is_call_named(sub, "find_spec")
                and id(sub) not in absence_find_specs
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
            ):
                marker = _pkg_to_marker(sub.args[0].value)
                if marker is not None:
                    required.add(marker)
        elif isinstance(sub, ast.Try):
            # Check for `try: import cadquery/vtk/mcp ... except ...: pytest.skip(...)`
            skips_in_handler = any(
                isinstance(n, ast.Call) and _is_call_named(n, "skip")
                for handler in sub.handlers
                for n in ast.walk(handler)
            )
            if not skips_in_handler:
                continue
            for body_node in sub.body:
                for n in ast.walk(body_node):
                    if isinstance(n, ast.Import):
                        for alias in n.names:
                            marker = _pkg_to_marker(alias.name)
                            if marker is not None:
                                required.add(marker)
                    elif isinstance(n, ast.ImportFrom) and n.module:
                        marker = _pkg_to_marker(n.module)
                        if marker is not None:
                            required.add(marker)

    return required


def _find_unmarked_optional_dep_tests(source: str, rel_path: str) -> list[str]:
    """Return violations where a cadquery/vtk/mcp-gated test lacks its CI marker."""
    tree = ast.parse(source, filename=rel_path)

    module_marks: set[str] = set()
    module_required: set[str] = set()
    # Map helper / fixture functions defined at module scope to their direct requirements
    # and intra-module helper calls so `importorskip` inside fixtures/helpers propagates.
    helper_reqs: dict[str, set[str]] = {}
    helper_calls: dict[str, set[str]] = {}
    fixture_names: set[str] = set()

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for tgt in stmt.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "pytestmark":
                    module_marks.update(_marker_names_from_expr(stmt.value))
            module_required.update(_opt_dep_requirements_in_node(stmt))
        elif isinstance(stmt, ast.Expr):
            module_required.update(_opt_dep_requirements_in_node(stmt))
        elif isinstance(stmt, ast.Try):
            module_required.update(_opt_dep_requirements_in_node(stmt))
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and not stmt.name.startswith("test_"):
            helper_reqs[stmt.name] = _opt_dep_requirements_in_node(stmt)
            called = {
                n.func.id
                for n in ast.walk(stmt)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            }
            helper_calls[stmt.name] = called
            for dec in stmt.decorator_list:
                if (
                    isinstance(dec, ast.Attribute) and dec.attr == "fixture"
                ) or (
                    isinstance(dec, ast.Call)
                    and (
                        (isinstance(dec.func, ast.Attribute) and dec.func.attr == "fixture")
                        or (isinstance(dec.func, ast.Name) and dec.func.id == "fixture")
                    )
                ) or (isinstance(dec, ast.Name) and dec.id == "fixture"):
                    fixture_names.add(stmt.name)

    # Fixed-point propagation across helper/fixture call graph.
    changed = True
    while changed:
        changed = False
        for hname, callees in helper_calls.items():
            for callee in callees:
                extra = helper_reqs.get(callee, set()) - helper_reqs[hname]
                if extra:
                    helper_reqs[hname].update(extra)
                    changed = True

    violations: list[str] = []
    for req_mark in sorted(module_required):
        if req_mark not in module_marks:
            violations.append(f"{rel_path}: module-level gate missing pytestmark={req_mark}")

    def _visit_fn(fn: ast.FunctionDef | ast.AsyncFunctionDef, inherited_marks: set[str]) -> None:
        if not fn.name.startswith("test_"):
            return
        fn_marks = set(inherited_marks)
        for dec in fn.decorator_list:
            fn_marks.update(_marker_names_from_expr(dec))

        needed = set(_opt_dep_requirements_in_node(fn))
        # Propagate requirements from called intra-module helpers & requested fixtures.
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                needed.update(helper_reqs.get(sub.func.id, set()))
        for arg in fn.args.args + fn.args.kwonlyargs:
            if arg.arg in fixture_names:
                needed.update(helper_reqs.get(arg.arg, set()))

        # Allow per-parameter marking (e.g., test_topology.py wraps backend=="cadquery"
        # entries in pytest.param(..., marks=pytest.mark.cadquery_vtk)).
        param_marks: set[str] = set()
        for dec in fn.decorator_list:
            if isinstance(dec, ast.Call) and "parametrize" in _marker_names_from_expr(dec):
                for sub in ast.walk(dec):
                    if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Attribute):
                        if sub.value.attr == "mark":
                            param_marks.add(sub.attr)

        for req_mark in sorted(needed):
            if req_mark not in fn_marks and req_mark not in param_marks:
                violations.append(f"{rel_path}::{fn.name} missing @pytest.mark.{req_mark}")

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _visit_fn(stmt, module_marks)
        elif isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
            cls_marks = set(module_marks)
            for dec in stmt.decorator_list:
                cls_marks.update(_marker_names_from_expr(dec))
            for item in stmt.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _visit_fn(item, cls_marks)

    return violations


# Explicit carve-out for multi-backend availability assertions that call
# `_backend_available()` (which probes both `cadquery` and `build123d`) to
# assert at least one backend exists rather than gating/skipping on CadQuery.
_MULTI_BACKEND_AVAILABILITY_TESTS: frozenset[str] = frozenset(
    {
        "tests/test_topology.py::test_at_least_one_topology_backend_available",
    }
)


def test_all_optional_dep_tests_carry_ci_markers_with_positive_controls() -> None:
    """Every cadquery/vtk/mcp-gated test carries its CI marker (with positive controls)."""
    # Positive controls: unmarked tests across all gating idioms MUST be caught.
    synthetic_bad = (
        "import importlib.util, pytest\n"
        "from pytest import importorskip\n"
        "def _helper_cq():\n"
        "    return pytest.importorskip('cadquery')\n"
        "@pytest.fixture\n"
        "def vtk_fix():\n"
        "    return pytest.importorskip('vtk')\n"
        "def test_unmarked_cq():\n"
        "    pytest.importorskip('cadquery')\n"
        "def test_unmarked_bare_importorskip():\n"
        "    importorskip('cadquery')\n"
        "def test_unmarked_vtk():\n"
        "    pytest.importorskip('vtk')\n"
        "def test_unmarked_cq_find_spec():\n"
        "    if importlib.util.find_spec('cadquery') is not None: pass\n"
        "def test_unmarked_vtk_probe():\n"
        "    if importlib.util.find_spec('vtk') is not None: pass\n"
        "def test_unmarked_try_skip():\n"
        "    try:\n"
        "        import cadquery\n"
        "    except ImportError:\n"
        "        pytest.skip('no cq')\n"
        "def test_unmarked_helper():\n"
        "    _helper_cq()\n"
        "def test_unmarked_fixture(vtk_fix):\n"
        "    assert vtk_fix is not None\n"
        "def test_unmarked_mcp():\n"
        "    pytest.importorskip('mcp')\n"
    )
    bad_hits = _find_unmarked_optional_dep_tests(synthetic_bad, "tests/_synthetic.py")
    assert len(bad_hits) == 9, f"Positive control failed ({len(bad_hits)}): {bad_hits}"

    # Positive control for module-level assigned importorskip (`cq = pytest.importorskip(...)`).
    mod_bad = "import pytest\ncq = pytest.importorskip('cadquery')\ndef test_x(): pass\n"
    mod_hits = _find_unmarked_optional_dep_tests(mod_bad, "tests/_synthetic_mod.py")
    assert len(mod_hits) == 1, f"Module-level positive control failed: {mod_hits}"

    # Scan the real test tree.
    real_violations: list[str] = []
    for py in sorted((_REPO_ROOT / "tests").rglob("test_*.py")):
        rel = py.relative_to(_REPO_ROOT).as_posix()
        for v in _find_unmarked_optional_dep_tests(py.read_text(encoding="utf-8"), rel):
            node = v.split(" ", 1)[0]
            if node not in _MULTI_BACKEND_AVAILABILITY_TESTS:
                real_violations.append(v)
    assert not real_violations, (
        "Optional-dependency tests missing CI markers (would be skipped in both CI jobs):\n"
        + "\n".join(real_violations)
    )


def test_runtime_unmarked_optional_skip_guard() -> None:
    """conftest runtime backstop fails unmarked cadquery/vtk/mcp skips in zero-CadQuery CI."""
    from tests.conftest import _check_unmarked_optional_skip

    # Positive controls: unmarked skips for cadquery, vtk, or mcp MUST produce an error.
    assert _check_unmarked_optional_skip(
        "Skipped: could not import 'cadquery': No module named 'cadquery'",
        has_cq_vtk_mark=False,
        has_mcp_mark=False,
    ) is not None
    assert _check_unmarked_optional_skip(
        "Skipped: could not import 'vtk': No module named 'vtk'",
        has_cq_vtk_mark=False,
        has_mcp_mark=False,
    ) is not None
    assert _check_unmarked_optional_skip(
        "Skipped: could not import 'mcp': No module named 'mcp'",
        has_cq_vtk_mark=False,
        has_mcp_mark=False,
    ) is not None
    assert _check_unmarked_optional_skip(
        "Skipped: backend 'cadquery' not available in this environment",
        has_cq_vtk_mark=False,
        has_mcp_mark=False,
    ) is not None

    # Marked tests and unrelated skips pass cleanly.
    assert _check_unmarked_optional_skip(
        "Skipped: could not import 'cadquery'",
        has_cq_vtk_mark=True,
        has_mcp_mark=False,
    ) is None
    assert _check_unmarked_optional_skip(
        "Skipped: could not import 'mcp'",
        has_cq_vtk_mark=False,
        has_mcp_mark=True,
    ) is None
    assert _check_unmarked_optional_skip(
        "Skipped: snapshot regenerated",
        has_cq_vtk_mark=False,
        has_mcp_mark=False,
    ) is None
