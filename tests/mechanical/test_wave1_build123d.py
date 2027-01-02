# SPDX-License-Identifier: Apache-2.0

"""Regression tests for Wave 1 native ``build123d`` migration and fixed bugs."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

_WAVE1_MODULES: tuple[str, ...] = (
    "vibe_cading._b123d_utils",
    "vibe_cading.mechanical.holes",
    "vibe_cading.mechanical.bearings",
    "vibe_cading.mechanical.inserts",
    "vibe_cading.mechanical.magnets",
    "vibe_cading.mechanical.standoffs",
    "vibe_cading.mechanical.enclosures.knob",
    "vibe_cading.mechanical.enclosures.pcb_standoff",
    "vibe_cading.mechanical.enclosures.ventilation",
    "vibe_cading.mechanical.enclosures.zip_tie",
    "vibe_cading.mechanical.joints.dovetail",
    "vibe_cading.mechanical.joints.snap_fit",
)


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    return env


def test_wave1_module_imports_load_zero_cad_kernels():
    """Importing every Wave 1 module leaves cadquery, build123d, and OCP unloaded."""
    imports = "; ".join(f"__import__({m!r})" for m in _WAVE1_MODULES)
    probe = (
        f"import sys; {imports}; "
        "from vibe_cading.mechanical.bearings import Bearing; "
        "b = Bearing.mr85(); "
        "leaked = sorted(m for m in sys.modules "
        "if m == 'cadquery' or m.startswith('cadquery.') "
        "or m == 'build123d' or m.startswith('build123d.') "
        "or m == 'OCP' or m.startswith('OCP.')); "
        "assert not leaked, f'leaked: {leaked}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=_subprocess_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_wave1_all_19_classes_build_without_cadquery():
    """All 19 Wave 1 classes build cleanly even when cadquery import is blocked."""
    pytest.importorskip("build123d")
    probe = """
import sys

class _BlockCadQuery:
    def find_spec(self, fullname, path, target=None):
        if fullname == "cadquery" or fullname.startswith("cadquery."):
            raise ImportError(f"Blocked cadquery import: {fullname}")
        return None

sys.meta_path.insert(0, _BlockCadQuery())

from vibe_cading.geometry import Solid
from vibe_cading.mechanical.bearings import Bearing
from vibe_cading.mechanical.enclosures.knob import RibbedKnob
from vibe_cading.mechanical.enclosures.pcb_standoff import PcbStandoffs
from vibe_cading.mechanical.enclosures.ventilation import (
    HexVentilationGrille,
    SlottedVentilationGrille,
)
from vibe_cading.mechanical.enclosures.zip_tie import ZipTieAnchor
from vibe_cading.mechanical.holes import (
    CaptiveNutPocket,
    ClearanceHole,
    CounterboreHole,
    Keyhole,
    SlottedHole,
    TaperedHole,
    TeardropHole,
)
from vibe_cading.mechanical.inserts import HeatSetInsert
from vibe_cading.mechanical.joints.dovetail import DovetailJoint
from vibe_cading.mechanical.joints.snap_fit import CantileverSnapFit
from vibe_cading.mechanical.magnets import BarMagnet, DiscMagnet
from vibe_cading.mechanical.standoffs import HexStandoff

solids = [
    ClearanceHole(3.2, 5.0).solid,
    ClearanceHole(3.2, 5.0).to_cutter(),
    CounterboreHole(3.2, 5.0, 5.5, 3.0).solid,
    CounterboreHole(3.2, 5.0, 5.5, 3.0).to_cutter(),
    CounterboreHole(3.2, 5.0, 6.0, 2.0, head_type="cone").solid,
    CounterboreHole(3.2, 5.0, 6.0, 2.0, head_type="cone").to_cutter(),
    TeardropHole(3.2, 5.0).solid,
    TeardropHole(3.2, 5.0).to_cutter(),
    SlottedHole(3.2, 10.0, 5.0).solid,
    SlottedHole(3.2, 10.0, 5.0).to_cutter(),
    TaperedHole(5.5, 3.2, 5.0).solid,
    TaperedHole(5.5, 3.2, 5.0).to_cutter(),
    Keyhole(5.5, 3.2, 4.0, 5.0).solid,
    Keyhole(5.5, 3.2, 4.0, 5.0).to_cutter(),
    CaptiveNutPocket(5.5, 2.4).solid,
    CaptiveNutPocket(5.5, 2.4).to_cutter(),
    Bearing.f623().solid,
    Bearing.f623().outer_pocket(),
    Bearing.f623().shaft_cutter(),
    HeatSetInsert.voron("M3", through_hole=True).to_cutter(),
    DiscMagnet.d6x3().solid,
    DiscMagnet.d6x3().to_cutter(),
    BarMagnet.b10x5x2().solid,
    BarMagnet.b10x5x2().to_cutter(),
    HexStandoff.from_size("M3", 10.0, "F-F").solid,
    HexStandoff.from_size("M3", 10.0, "M-F").solid,
    HexStandoff.from_size("M3", 10.0, "M-M").solid,
    HexStandoff.from_size("M3", 10.0, "F-F").to_cutter(),
    RibbedKnob().solid,
    PcbStandoffs(positions=[(-10, -10), (10, -10), (10, 10), (-10, 10)]).solid,
    HexVentilationGrille().solid,
    HexVentilationGrille().to_cutter(),
    SlottedVentilationGrille().solid,
    SlottedVentilationGrille().to_cutter(),
    ZipTieAnchor().solid,
    DovetailJoint(4.0, 6.0, 4.0, 10.0).male(),
    DovetailJoint(4.0, 6.0, 4.0, 10.0).to_cutter(),
    CantileverSnapFit().male(),
    CantileverSnapFit().to_cutter(),
]
assert all(isinstance(s, Solid) and not s.is_empty and s.volume > 0 for s in solids)
for cls in (Bearing, HeatSetInsert, DiscMagnet, HexStandoff, HexVentilationGrille, DovetailJoint, CantileverSnapFit):
    demo_pieces = cls.demo()
    assert len(demo_pieces) >= 1 and all(isinstance(p[0], Solid) for p in demo_pieces)
leaked = [m for m in sys.modules if m == "cadquery" or m.startswith("cadquery.")]
assert not leaked, f"cadquery leaked: {leaked}"
"""
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=_subprocess_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_keyhole_geometry_probes_and_profile_clearance():
    """Fixed Keyhole produces a valid single solid with expected head/slot regions."""
    pytest.importorskip("build123d")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.holes import Keyhole

    def _probe(x: float, y: float, z: float = -2.5) -> Solid:
        return Solid(BRepPrimAPI_MakeBox(gp_Pnt(x - 0.1, y - 0.1, z - 0.1), 0.2, 0.2, 0.2).Shape())

    kh_fdm = Keyhole(head_diameter=5.5, shaft_diameter=3.2, length=4.0, depth=5.0, profile="fdm_standard")
    kh_cnc = Keyhole(head_diameter=5.5, shaft_diameter=3.2, length=4.0, depth=5.0, profile="cnc")
    s_fdm = kh_fdm.solid
    s_cnc = kh_cnc.solid

    assert s_fdm.solid_count == 1
    assert s_cnc.solid_count == 1
    assert s_fdm.volume > s_cnc.volume

    bb = s_fdm.bounding_box()
    head_r = 5.5 / 2.0 + 0.15
    shaft_r = 3.2 / 2.0 + 0.15
    assert bb.xmin == pytest.approx(-head_r, abs=1e-4)
    assert bb.xmax == pytest.approx(4.0 + shaft_r, abs=1e-4)
    assert bb.ymin == pytest.approx(-head_r, abs=1e-4)
    assert bb.ymax == pytest.approx(head_r, abs=1e-4)
    assert bb.zmin == pytest.approx(-5.0, abs=1e-4)
    assert bb.zmax == pytest.approx(0.0, abs=1e-4)

    # Positive probes: inside head bore and inside shaft slot.
    assert s_fdm.intersect(_probe(0.0, 0.0)).volume > 0.0
    assert s_fdm.intersect(_probe(4.0, 0.0)).volume > 0.0
    # Negative probe: outside narrower shaft slot wall (would be inside head radius).
    assert s_fdm.intersect(_probe(4.0, shaft_r + 0.5)).volume == pytest.approx(0.0, abs=1e-6)


def test_slotted_hole_degenerate_length_builds_valid_cylinder():
    """SlottedHole with length <= tolerance-expanded diameter falls back to a circle."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.holes import SlottedHole

    hole = SlottedHole(diameter=3.2, length=3.2, depth=5.0, profile="fdm_standard")
    s = hole.solid
    r = 3.2 / 2.0 + 0.15  # 1.75 mm
    assert s.solid_count == 1
    assert s.volume == pytest.approx(math.pi * r * r * 5.0, rel=1e-4)
    bb = s.bounding_box()
    assert bb.xmin == pytest.approx(-r, abs=1e-4)
    assert bb.xmax == pytest.approx(r, abs=1e-4)
    assert bb.ymin == pytest.approx(-r, abs=1e-4)
    assert bb.ymax == pytest.approx(r, abs=1e-4)


def test_counterbore_zero_head_depth_builds_cleanly():
    """CounterboreHole with head_depth=0.0 skips the cylinder head body without crashing."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.holes import CounterboreHole

    cb = CounterboreHole(
        shaft_diameter=3.2,
        shaft_depth=5.0,
        head_diameter=5.5,
        head_depth=0.0,
        head_type="cylinder",
        profile="fdm_standard",
    )
    solid = cb.solid
    cutter = cb.to_cutter()
    shaft_r = 3.2 / 2.0 + 0.15
    assert solid.solid_count == 1
    assert cutter.solid_count == 1
    assert solid.volume == pytest.approx(math.pi * shaft_r ** 2 * 5.0, rel=1e-4)
    assert cutter.volume > 0.0


def test_slotted_ventilation_grille_vertical_slots_single_solid():
    """SlottedVentilationGrille emits 7 vertical Y-axis slots and cuts a single solid plate."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.enclosures.ventilation import SlottedVentilationGrille

    grille = SlottedVentilationGrille()
    plate = grille.solid
    cutter = grille.to_cutter()

    assert plate.solid_count == 1
    assert 0.0 < plate.volume < 50.0 * 50.0 * 2.0
    assert cutter.solid_count == 7
    bb = cutter.bounding_box()
    assert bb.ymin == pytest.approx(-20.0, abs=1e-4)
    assert bb.ymax == pytest.approx(20.0, abs=1e-4)
    assert bb.xmin == pytest.approx(-19.5, abs=1e-4)
    assert bb.xmax == pytest.approx(19.5, abs=1e-4)


def test_design_build_infers_build123d_backend_when_already_loaded():
    """_infer_legacy_backend detects _b123d_utils modules as 'build123d'."""
    pytest.importorskip("build123d")
    import build123d  # noqa: F401
    from vibe_cading.mechanical.holes import ClearanceHole
    from vibe_cading.tools.design_build import _infer_legacy_backend

    assert (
        _infer_legacy_backend(ClearanceHole, before_cq=True, before_b123d=True)
        == "build123d"
    )


@pytest.mark.cadquery_vtk
def test_design_build_infers_cadquery_for_mixed_model_calling_wave1(monkeypatch, tmp_path):
    """CadQuery consumer models calling Wave 1 build123d helpers remain tagged 'cadquery'."""
    pytest.importorskip("cadquery")
    pytest.importorskip("build123d")
    import importlib

    mod_dir = tmp_path / "cq_mixed_mods"
    mod_dir.mkdir()
    mod_name = "_test_cq_mixed_wave1_mod"
    (mod_dir / f"{mod_name}.py").write_text(
        "import cadquery as cq\n"
        "from vibe_cading.geometry import Solid\n"
        "from vibe_cading.mechanical.inserts import HeatSetInsert\n\n"
        "class MixedCqModel:\n"
        "    def __init__(self):\n"
        "        body = Solid.from_native(cq.Workplane('XY').box(12.0, 12.0, 8.0))\n"
        "        cutter = HeatSetInsert.voron('M3').to_cutter()\n"
        "        self._solid = body.cut(cutter)\n"
        "    @property\n"
        "    def solid(self) -> Solid:\n"
        "        return self._solid\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        mod = importlib.import_module(mod_name)
        MixedCqModel = mod.MixedCqModel

        from vibe_cading.tools.design_build import _infer_legacy_backend

        # Trigger lazy build123d load via HeatSetInsert.to_cutter() inside MixedCqModel.
        MixedCqModel()
        assert (
            _infer_legacy_backend(MixedCqModel, before_cq=False, before_b123d=False)
            == "cadquery"
        )
        assert (
            _infer_legacy_backend(MixedCqModel, before_cq=True, before_b123d=False)
            == "cadquery"
        )
    finally:
        sys.modules.pop(mod_name, None)


def test_require_build123d_install_hints(monkeypatch):
    """require_build123d emits non-clobbering dual-backend hint when cadquery-ocp is present."""
    from vibe_cading import _b123d_utils

    # Setting sys.modules["build123d"] = None forces ImportError even if cached.
    monkeypatch.setitem(sys.modules, "build123d", None)

    monkeypatch.setattr(_b123d_utils, "_cadquery_ocp_present", lambda: True)
    with pytest.raises(ImportError) as exc_cq:
        _b123d_utils.require_build123d("TestModel")
    msg_cq = str(exc_cq.value)
    assert "--no-deps build123d==0.12.0" in msg_cq
    assert "requirements-ci-build123d-deps.txt" in msg_cq
    assert "pip install 'build123d>=0.12,<1.0'" not in msg_cq

    monkeypatch.setattr(_b123d_utils, "_cadquery_ocp_present", lambda: False)
    with pytest.raises(ImportError) as exc_clean:
        _b123d_utils.require_build123d("TestModel")
    assert "pip install 'build123d>=0.12,<1.0'" in str(exc_clean.value)
