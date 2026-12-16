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

"""Positive-control and negative-control tests for :mod:`vibe_cading.tools.check_backend_isolation`."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from vibe_cading.tools import check_backend_isolation as CBI

_REPO_ROOT = Path(__file__).resolve().parents[1]


def test_clean_repo_passes_layer_a_and_layer_b():
    assert CBI.find_ast_violations(_REPO_ROOT) == []
    b_rc, b_out = CBI.run_layer_b(_REPO_ROOT)
    assert b_rc == 0, b_out
    assert CBI.main() == 0


def test_pr2_expanded_layer_a_and_layer_b_coverage():
    scanned = {
        p.resolve().relative_to(_REPO_ROOT.resolve()).as_posix()
        for p in CBI.collect_scanned_files(_REPO_ROOT)
    }
    expected_pr2_layer_a = (
        "vibe_cading/mechanical/screws/constants.py",
        "vibe_cading/mechanical/gears/__init__.py",
        "vibe_cading/mechanical/gears/base.py",
        "vibe_cading/mechanical/enclosures/__init__.py",
        "vibe_cading/rc/wheels/__init__.py",
        "vibe_cading/rc/wheels/faces/__init__.py",
        "vibe_cading/rc/wheels/faces/protocol.py",
    )
    for rel_path in expected_pr2_layer_a:
        assert rel_path in scanned, f"{rel_path} missing from Layer A scanned files"

    expected_pr2_layer_b = (
        "vibe_cading.mechanical.screws.constants",
        "vibe_cading.mechanical.gears.base",
        "vibe_cading.mechanical.enclosures.cable_clip",
        "vibe_cading.rc.wheels.hub_interfaces",
        "vibe_cading.rc.wheels.faces.protocol",
    )
    for mod in expected_pr2_layer_b:
        assert mod in CBI.LAYER_B_MODULES, f"{mod} missing from LAYER_B_MODULES"

    rc, out = CBI.run_layer_b(_REPO_ROOT, modules=expected_pr2_layer_b)
    assert rc == 0, out


def test_layer_a_rejects_planted_backend_import(tmp_path):
    bad_file = tmp_path / "planted_cq.py"
    bad_file.write_text(
        "def helper():\n    import cadquery\n    return cadquery\n",
        encoding="utf-8",
    )
    violations = CBI.find_ast_violations(_REPO_ROOT, extra_files=[bad_file])
    assert any(f"{bad_file}:2: forbidden import cadquery" in v for v in violations)

    bad_bd = tmp_path / "planted_bd.py"
    bad_bd.write_text(
        "from build123d import Box\n",
        encoding="utf-8",
    )
    bd_violations = CBI.find_ast_violations(_REPO_ROOT, extra_files=[bad_bd])
    assert any(f"{bad_bd}:1: forbidden import build123d" in v for v in bd_violations)


def test_layer_a_interop_allowlist_only_permits_specific_outward_functions(tmp_path):
    mock_interop = tmp_path / "_interop.py"
    allow = frozenset({"to_cadquery", "to_build123d"})

    # Allowed inside outward converter functions only.
    mock_interop.write_text(
        "def to_cadquery(shape):\n"
        "    import cadquery as cq\n"
        "    return cq\n\n"
        "def to_build123d(shape):\n"
        "    import build123d as bd\n"
        "    return bd\n",
        encoding="utf-8",
    )
    assert CBI.check_file_ast(mock_interop, allow_local_funcs=allow) == []

    # Top-level import or import inside extract_ocp_shape MUST fail.
    mock_interop.write_text(
        "import cadquery\n\n"
        "def extract_ocp_shape(obj):\n"
        "    from build123d import Shape\n"
        "    return obj\n",
        encoding="utf-8",
    )
    bad = CBI.check_file_ast(mock_interop, allow_local_funcs=allow)
    assert len(bad) == 2
    assert any(":1: forbidden import cadquery" in line for line in bad)
    assert any(":4: forbidden import build123d" in line for line in bad)


def test_layer_b_rejects_leaking_module(tmp_path):
    pkg = tmp_path / "vibe_cading"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")

    (tmp_path / "leaker_ocp.py").write_text("import OCP.gp\n", encoding="utf-8")
    rc_ocp, out_ocp = CBI.run_layer_b(repo_root=tmp_path, modules=("leaker_ocp",))
    assert rc_ocp == 1
    assert "LEAKED:" in out_ocp
    assert "OCP" in out_ocp

    (tmp_path / "leaker_cq.py").write_text("import cadquery\n", encoding="utf-8")
    rc_cq, out_cq = CBI.run_layer_b(repo_root=tmp_path, modules=("leaker_cq",))
    assert rc_cq == 1
    assert "cadquery" in out_cq


def test_bare_import_vibe_cading_does_not_load_print_settings_or_backends():
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    probe = (
        "import sys; import vibe_cading; "
        "bad = [m for m in sys.modules if m.startswith(("
        "'cadquery', 'build123d', 'OCP', "
        "'vibe_cading.print_settings', 'vibe_cading.geometry'))]; "
        "assert not bad, f'unexpectedly loaded: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
