# SPDX-License-Identifier: Apache-2.0

"""Unit, synthetic-graph, and live-repo tests for ``select_affected_tests.py``.

Verifies:
1. Leaf-model edits on the real repository (``hinged_storage_box.py``,
   ``belts/pulley.py``, ``parts/foldable_foosball/foosball.py``) select exact
   affected suites + fast core contract tests without pulling in unrelated
   heavy suites (proving PEP 562 ``_LAZY_EXPORTS`` / ``_EXPORTS`` precision and
   ``if TYPE_CHECKING:`` isolation).
2. Transitive helper edits (``vibe_cading/mechanical/threads/spec.py``)
   propagate cleanly to direct and multi-hop downstream suites.
3. Core runtime / packaging / CI / test-infra edits, deleted Python modules,
   syntax errors, unmapped non-doc files, ``schedule`` / ``workflow_dispatch``,
   and missing/invalid git base refs conservatively trigger ``mode == "full"``
   with 6 shards and ``run_cadquery_test == True``.
4. Doc/meta-only edits return ``mode == "skip"`` on ``push`` to ``main`` and
   fast 1-shard core sanity on ``pull_request``.
5. Dynamic shard sizing allocates 1 shard for lightweight leaf PRs, scales for
   heavy affected sets, caps shards at ``len(test_files)``, and emits 6 shards
   for ``full``.
6. Synthetic AST edge cases: relative imports, ``*`` wildcard & unmapped
   package-attribute conservative fanout, bound package attribute access,
   string-referenced CLI/loader targets, docstring non-pollution,
   ``@pytest.mark.cadquery_vtk`` / ``@pytest.mark.mcp_sdk`` detection,
   ``--github-output`` formatting, and git three-dot rename/delete detection.
7. Live ``.github/workflows/ci.yml`` wires ``plan``, dynamic matrix sharding,
   nightly schedule, and ``notify-nightly-failure`` cleanly.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.tools import select_affected_tests as SAT

_REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def repo_graph():
    """Build the real repository AST import graph once for this test module."""
    return SAT.build_import_graph(_REPO_ROOT)


# ---------------------------------------------------------------------------
# 1. Real-repository precision & transitive closure checks
# ---------------------------------------------------------------------------


def test_leaf_hinged_storage_box_precision(repo_graph) -> None:
    """Editing hinged_storage_box.py runs box + intent + core, NOT unrelated siblings."""
    plan = SAT.select_affected_tests(
        ["vibe_cading/mechanical/enclosures/hinged_storage_box.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "affected"
    assert "tests/mechanical/test_hinged_storage_box.py" in plan.test_files
    assert "tests/mechanical/test_hero_models_manufacturing_intent.py" in plan.test_files
    for core in SAT.CORE_CONTRACT_TESTS:
        if core in repo_graph.modules:
            assert core in plan.test_files

    # PEP 562 _LAZY_EXPORTS precision: unrelated heavy suites & sibling enclosures excluded.
    for unrelated in (
        "tests/test_foldable_foosball.py",
        "tests/test_rc_wheels.py",
        "tests/mechanical/test_wave1a_enclosures.py",
        "tests/mechanical/test_wave1b_threads_clamp.py",
        "tests/mechanical/test_planetary_gearbox.py",
    ):
        assert unrelated not in plan.test_files

    assert plan.run_cadquery_test is False
    assert plan.run_examples is False
    assert 1 <= plan.shard_count < SAT.FULL_SHARD_COUNT
    assert list(plan.shards) == list(range(plan.shard_count))


def test_leaf_belts_pulley_precision(repo_graph) -> None:
    """Editing mechanical/belts/pulley.py traces through _EXPORTS to belt & Technic belt tests."""
    plan = SAT.select_affected_tests(
        ["vibe_cading/mechanical/belts/pulley.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "affected"
    assert "tests/mechanical/test_belts.py" in plan.test_files
    assert "tests/test_technic_belt_drive.py" in plan.test_files
    assert "tests/test_diff_pulley_42124.py" in plan.test_files
    assert "tests/test_foldable_foosball.py" not in plan.test_files
    assert "tests/mechanical/test_hinged_storage_box.py" not in plan.test_files
    assert plan.shard_count == 1
    assert plan.shards == (0,)
    assert plan.run_cadquery_test is False


def test_leaf_foldable_foosball_precision(repo_graph) -> None:
    """Editing parts/foldable_foosball/foosball.py selects foosball + core on 1 shard."""
    plan = SAT.select_affected_tests(
        ["parts/foldable_foosball/foosball.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "affected"
    assert "tests/test_foldable_foosball.py" in plan.test_files
    assert "tests/mechanical/test_hinged_storage_box.py" not in plan.test_files
    assert "tests/test_rc_wheels.py" not in plan.test_files
    assert plan.shard_count == 1
    assert plan.shards == (0,)
    assert plan.run_cadquery_test is False


def test_leaf_mounting_bracket_single_shard(repo_graph) -> None:
    """Editing a lightweight leaf model runs on 1 shard without unrelated mount tests."""
    plan = SAT.select_affected_tests(
        ["vibe_cading/mechanical/mounts/mounting_bracket.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "affected"
    assert "tests/mechanical/test_mounting_bracket.py" in plan.test_files
    assert "tests/mechanical/test_hero_models_manufacturing_intent.py" in plan.test_files
    assert "tests/mechanical/test_stepper_motor_mount.py" not in plan.test_files
    assert "tests/mechanical/test_device_stand.py" not in plan.test_files
    assert plan.shard_count == 1
    assert plan.estimated_weight <= SAT.SINGLE_SHARD_WEIGHT_CEILING


def test_transitive_threads_spec_propagation(repo_graph) -> None:
    """Editing mechanical/threads/spec.py propagates to thread, fastener, and wave1b suites."""
    plan = SAT.select_affected_tests(
        ["vibe_cading/mechanical/threads/spec.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "affected"
    for expected in (
        "tests/test_threads.py",
        "tests/mechanical/test_fastener_threads.py",
        "tests/mechanical/test_wave1b_threads_clamp.py",
        "tests/mechanical/test_metric_nut.py",
    ):
        assert expected in plan.test_files
    assert "tests/test_foldable_foosball.py" not in plan.test_files
    assert "tests/test_rc_wheels.py" not in plan.test_files
    assert plan.shard_count >= 2


# ---------------------------------------------------------------------------
# 2. Conservative full-suite fallbacks & doc-only handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "vibe_cading/geometry/solid.py",
        "vibe_cading/print_settings.py",
        "vibe_cading/protocols.py",
        "vibe_cading/_b123d_utils.py",
        "vibe_cading/design/intent.py",
        "vibe_cading/tools/export.py",
        "vibe_cading/mcp/tools.py",
        ".github/workflows/ci.yml",
        "tests/conftest.py",
        "tests/_sharding.py",
        "pyproject.toml",
        "requirements-ci-build123d.txt",
        "reference_contracts.toml",
        "build.toml",
    ],
)
def test_core_and_infra_edits_trigger_full_suite(path: str, repo_graph) -> None:
    plan = SAT.select_affected_tests(
        [path],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "full"
    assert plan.shard_count == SAT.FULL_SHARD_COUNT
    assert plan.shards == (0, 1, 2, 3, 4, 5)
    assert plan.run_cadquery_test is True
    assert plan.run_examples is True
    assert plan.test_files == repo_graph.all_test_files


def test_deleted_python_file_triggers_full_suite(repo_graph) -> None:
    # Explicit deleted_files list (as emitted by git diff --name-status).
    plan_deleted = SAT.select_affected_tests(
        [],
        deleted_files=["vibe_cading/mechanical/enclosures/old_box.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan_deleted.mode == "full"
    assert plan_deleted.reason.startswith("deleted_python:")
    assert plan_deleted.shard_count == SAT.FULL_SHARD_COUNT

    # Missing-on-disk .py path passed directly via changed_files.
    plan_missing = SAT.select_affected_tests(
        ["vibe_cading/mechanical/enclosures/does_not_exist_anymore.py"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan_missing.mode == "full"
    assert plan_missing.reason.startswith("deleted_python:")


def test_unmapped_non_doc_file_triggers_full_suite(repo_graph) -> None:
    plan = SAT.select_affected_tests(
        ["docker/Dockerfile"],
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "full"
    assert plan.reason == "unmapped_file:docker/Dockerfile"


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_schedule_and_workflow_dispatch_force_full(event: str, repo_graph) -> None:
    plan = SAT.select_affected_tests(
        ["README.md"],
        event=event,
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert plan.mode == "full"
    assert plan.reason == f"event:{event}"
    assert plan.shard_count == SAT.FULL_SHARD_COUNT
    assert plan.run_cadquery_test is True
    assert plan.run_examples is True


def test_doc_only_push_skips_and_pr_runs_fast_core_sanity(repo_graph) -> None:
    doc_files = ["README.md", "docs/threads.md", "vibe/INSTRUCTIONS.md", "CHANGELOG.md"]

    push_plan = SAT.select_affected_tests(
        doc_files,
        event="push",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert push_plan.mode == "skip"
    assert push_plan.shard_count == 0
    assert push_plan.shards == ()
    assert push_plan.test_files == ()
    assert push_plan.run_cadquery_test is False
    assert push_plan.run_examples is False
    # matrix_shards_json stays non-empty so GitHub Actions matrix never fails parsing.
    assert push_plan.to_dict()["matrix_shards_json"] == "[0]"

    pr_plan = SAT.select_affected_tests(
        doc_files,
        event="pull_request",
        repo_root=_REPO_ROOT,
        graph=repo_graph,
    )
    assert pr_plan.mode == "affected"
    assert pr_plan.shard_count == 1
    assert pr_plan.shards == (0,)
    assert pr_plan.run_cadquery_test is False
    assert "tests/tools/test_check_doc_links.py" in pr_plan.test_files
    assert "tests/test_ci_sharding.py" in pr_plan.test_files
    assert len(pr_plan.test_files) <= len(SAT.CORE_CONTRACT_TESTS) + 1


# ---------------------------------------------------------------------------
# 3. Dynamic shard sizing invariants
# ---------------------------------------------------------------------------


def test_compute_shard_count_boundaries() -> None:
    assert SAT.compute_shard_count("skip", 0.0, 0) == 0
    assert SAT.compute_shard_count("full", 10.0, 1) == SAT.FULL_SHARD_COUNT
    assert SAT.compute_shard_count("affected", 100.0, 5) == 1
    assert SAT.compute_shard_count("affected", 300.0, 5) == 1
    # Above 300s scales up, capped at 6 and capped at num_test_files (prevents empty shard exit-5).
    assert SAT.compute_shard_count("affected", 301.0, 5) == 2
    assert SAT.compute_shard_count("affected", 550.0, 5) == 3
    assert SAT.compute_shard_count("affected", 2500.0, 10) == SAT.FULL_SHARD_COUNT
    assert SAT.compute_shard_count("affected", 1000.0, 2) == 2
    assert SAT.compute_shard_count("affected", 450.0, 1) == 1


# ---------------------------------------------------------------------------
# 4. Synthetic repo AST edge cases (imports, PEP 562, strings, markers, git)
# ---------------------------------------------------------------------------


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_synthetic_repo(tmp_path: Path) -> Path:
    _write(tmp_path, "vibe_cading/__init__.py", "")
    _write(
        tmp_path,
        "vibe_cading/pkg/__init__.py",
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from .alpha import Alpha\n"
        "    from .beta import Beta\n"
        "CONST_VAL = 42\n"
        "_LAZY_EXPORTS = {\n"
        "    'Alpha': ('.alpha', 'Alpha'),\n"
        "    'Beta': ('.beta', 'Beta'),\n"
        "}\n",
    )
    _write(tmp_path, "vibe_cading/pkg/helper.py", "def h(): return 1\n")
    _write(
        tmp_path,
        "vibe_cading/pkg/alpha.py",
        "from .helper import h\nclass Alpha: pass\n",
    )
    _write(tmp_path, "vibe_cading/pkg/beta.py", "class Beta: pass\n")
    _write(tmp_path, "vibe_cading/pkg/gamma.py", "class Gamma: pass\n")

    # Test importing only Alpha via lazy package __init__.py
    _write(
        tmp_path,
        "tests/test_alpha.py",
        "from vibe_cading.pkg import Alpha\n"
        "def test_a(): assert Alpha is not None\n",
    )
    # Test importing Beta via string target (CLI/loader style) + docstring mentioning Alpha
    _write(
        tmp_path,
        "tests/test_beta_str.py",
        '"""Unrelated docstring mentioning vibe_cading.pkg.alpha.Alpha."""\n'
        'TARGET = "vibe_cading.pkg.Beta"\n'
        "def test_b(): assert TARGET\n",
    )
    # Test using wildcard import -> must conservatively match all pkg submodules
    _write(
        tmp_path,
        "tests/test_star.py",
        "from vibe_cading.pkg import *  # noqa\n"
        "def test_star(): pass\n",
    )
    # Test importing only CONST_VAL defined directly in __init__.py
    _write(
        tmp_path,
        "tests/test_const.py",
        "from vibe_cading.pkg import CONST_VAL\n"
        "def test_const(): assert CONST_VAL == 42\n",
    )
    # Test referencing gamma with @pytest.mark.cadquery_vtk
    _write(
        tmp_path,
        "tests/test_gamma_vtk.py",
        "import pytest\n"
        "import vibe_cading.pkg as pkg_mod\n"
        "@pytest.mark.cadquery_vtk\n"
        "def test_gamma(): return pkg_mod.gamma\n",
    )
    # Example script importing alpha
    _write(
        tmp_path,
        "examples/ex_alpha.py",
        "from vibe_cading.pkg import Alpha\n",
    )
    return tmp_path


def test_synthetic_lazy_exports_strings_docstrings_and_wildcards(tmp_path: Path) -> None:
    repo = _build_synthetic_repo(tmp_path)

    # Editing helper.py -> alpha.py -> test_alpha.py + test_star.py + ex_alpha.py;
    # MUST NOT select test_beta_str.py (docstring ignored) or test_const.py or test_gamma_vtk.py.
    plan_helper = SAT.select_affected_tests(
        ["vibe_cading/pkg/helper.py"],
        event="pull_request",
        repo_root=repo,
    )
    assert plan_helper.mode == "affected"
    assert set(plan_helper.test_files) == {"tests/test_alpha.py", "tests/test_star.py"}
    assert plan_helper.run_examples is True
    assert plan_helper.run_cadquery_test is False

    # Editing beta.py -> string target in test_beta_str.py + test_star.py; NOT test_alpha.py.
    plan_beta = SAT.select_affected_tests(
        ["vibe_cading/pkg/beta.py"],
        event="pull_request",
        repo_root=repo,
    )
    assert set(plan_beta.test_files) == {"tests/test_beta_str.py", "tests/test_star.py"}
    assert plan_beta.run_examples is False
    assert plan_beta.run_cadquery_test is False

    # Editing gamma.py -> bound package access `pkg_mod.gamma` in test_gamma_vtk.py -> sets run_cadquery_test!
    plan_gamma = SAT.select_affected_tests(
        ["vibe_cading/pkg/gamma.py"],
        event="pull_request",
        repo_root=repo,
    )
    assert "tests/test_gamma_vtk.py" in plan_gamma.test_files
    assert plan_gamma.run_cadquery_test is True

    # Editing pkg/__init__.py -> every consumer of pkg runs including test_const.py.
    plan_init = SAT.select_affected_tests(
        ["vibe_cading/pkg/__init__.py"],
        event="pull_request",
        repo_root=repo,
    )
    assert set(plan_init.test_files) == {
        "tests/test_alpha.py",
        "tests/test_beta_str.py",
        "tests/test_star.py",
        "tests/test_const.py",
        "tests/test_gamma_vtk.py",
    }


def test_synthetic_syntax_error_falls_back_to_full(tmp_path: Path) -> None:
    repo = _build_synthetic_repo(tmp_path)
    _write(repo, "vibe_cading/pkg/alpha.py", "def broken(:\n")
    plan = SAT.select_affected_tests(
        ["vibe_cading/pkg/alpha.py"],
        event="pull_request",
        repo_root=repo,
    )
    assert plan.mode == "full"
    assert plan.reason == "syntax_error:vibe_cading/pkg/alpha.py"


def test_synthetic_git_diff_and_cli_outputs(tmp_path: Path) -> None:
    repo = _build_synthetic_repo(tmp_path)

    def _git(*args: str) -> str:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    _git("init")
    _git("config", "user.email", "ci-test@example.com")
    _git("config", "user.name", "CI Test")
    _git("add", ".")
    _git("commit", "-m", "base")
    base_sha = _git("rev-parse", "HEAD")

    # Commit 1: edit beta.py only -> CLI --base/--head + --github-output + --json.
    _write(repo, "vibe_cading/pkg/beta.py", "class Beta:\n    x = 2\n")
    _git("add", "vibe_cading/pkg/beta.py")
    _git("commit", "-m", "edit beta")
    head_edit = _git("rev-parse", "HEAD")

    gh_out = tmp_path / "gh_output.txt"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_REPO_ROOT)
    proc = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "vibe_cading" / "tools" / "select_affected_tests.py"),
            "--repo-root",
            str(repo),
            "--base",
            base_sha,
            "--head",
            head_edit,
            "--event",
            "pull_request",
            "--github-output",
            str(gh_out),
            "--json",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["mode"] == "affected"
    assert set(payload["test_files"]) == {"tests/test_beta_str.py", "tests/test_star.py"}
    assert payload["shard_count"] == 1
    assert payload["shards_json"] == "[0]"

    out_kv = dict(
        line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines()
    )
    assert out_kv["mode"] == "affected"
    assert out_kv["shard_count"] == "1"
    assert out_kv["matrix_shards_json"] == "[0]"
    assert json.loads(out_kv["test_files_json"]) == payload["test_files"]
    assert out_kv["run_cadquery_test"] == "false"

    # Commit 2: rename/delete a Python module -> must trigger full via --no-renames.
    _git("mv", "vibe_cading/pkg/beta.py", "vibe_cading/pkg/beta_renamed.py")
    _git("commit", "-m", "rename beta")
    head_rename = _git("rev-parse", "HEAD")

    proc_ren = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "vibe_cading" / "tools" / "select_affected_tests.py"),
            "--repo-root",
            str(repo),
            "--base",
            head_edit,
            "--head",
            head_rename,
            "--event",
            "pull_request",
            "--json",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    ren_payload = json.loads(proc_ren.stdout)
    assert ren_payload["mode"] == "full"
    assert ren_payload["reason"].startswith("deleted_python:")

    # Zero SHA base ref -> conservative full fallback.
    proc_zero = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "vibe_cading" / "tools" / "select_affected_tests.py"),
            "--repo-root",
            str(repo),
            "--base",
            "0" * 40,
            "--head",
            head_rename,
            "--event",
            "push",
            "--json",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    zero_payload = json.loads(proc_zero.stdout)
    assert zero_payload["mode"] == "full"
    assert zero_payload["reason"] == "missing_or_invalid_base_ref"


# ---------------------------------------------------------------------------
# 5. CI workflow wiring sanity guard
# ---------------------------------------------------------------------------


def test_ci_workflow_wires_plan_dynamic_sharding_and_nightly_owner() -> None:
    """Confirm .github/workflows/ci.yml exposes plan, dynamic shards, schedule, and Rule 7 owner."""
    ci_text = (_REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for required_snippet in (
        'cron: "0 9 * * *"',
        "workflow_dispatch:",
        "ready_for_review",
        "vibe_cading/tools/select_affected_tests.py",
        "fromJSON(needs.plan.outputs.matrix_shards_json)",
        "needs.plan.outputs.run_cadquery_test == 'true'",
        "needs.plan.outputs.mode != 'skip'",
        "notify-nightly-failure:",
        "failure() && github.event_name == 'schedule'",
        "issues: write",
        "[CI] Nightly full test suite failing",
    ):
        assert required_snippet in ci_text, f"Missing expected CI workflow clause: {required_snippet}"
