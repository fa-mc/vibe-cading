# SPDX-License-Identifier: Apache-2.0

"""Regression tests for Wave 3 native ``build123d`` migration (lego + calibration)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]

_WAVE3_MODULES: tuple[str, ...] = (
    "vibe_cading.lego",
    "vibe_cading.lego.block",
    "vibe_cading.lego.cutters",
    "vibe_cading.lego.cutters.hole_mouth_selector",
    "vibe_cading.lego.cutters.technic_axle_hole",
    "vibe_cading.lego.cutters.technic_pin_hole",
    "vibe_cading.lego.gears.gear_28t",
    "vibe_cading.lego.technic_axle",
    "vibe_cading.lego.technic_beam",
    "vibe_cading.lego.technic_beam_perp",
    "vibe_cading.lego.technic_l_liftarm",
    "vibe_cading.mechanical.calibration",
    "vibe_cading.mechanical.calibration._layout",
    "vibe_cading.mechanical.calibration.m3_fit_gauge",
    "vibe_cading.mechanical.calibration.technic_axle_fit_gauge",
    "vibe_cading.mechanical.calibration.profile_calibration_gauge",
)


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    return env


def test_wave3_module_imports_and_lazy_instantiation_load_zero_cad_kernels():
    """Importing all 16 Wave 3 modules and lazy instances loads zero CAD kernels."""
    imports = "; ".join(f"__import__({m!r})" for m in _WAVE3_MODULES)
    probe = (
        f"import sys; {imports}; "
        "from vibe_cading.lego.technic_axle import TechnicAxle; "
        "from vibe_cading.mechanical.calibration import ("
        "    M3FitGauge, ProfileCalibrationGauge, TechnicAxleFitGauge"
        "); "
        "ax = TechnicAxle(studs=None); "
        "m3 = M3FitGauge(); "
        "ta = TechnicAxleFitGauge(); "
        "pc = ProfileCalibrationGauge(); "
        "assert ax.length is None; "
        "assert m3.width > 0.0 and ta.width > 0.0 and pc.width > 0.0; "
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


def test_wave3_all_classes_and_demos_build_without_cadquery():
    """All Wave 3 classes and .demo() methods build cleanly with cadquery blocked."""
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
from vibe_cading.lego.block import LegoBlock
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
from vibe_cading.lego.gears.gear_28t import LegoGear28T
from vibe_cading.lego.technic_axle import TechnicAxle
from vibe_cading.lego.technic_beam import LegoTechnicBeam
from vibe_cading.lego.technic_beam_perp import PerpendicularHolesLiftarm
from vibe_cading.lego.technic_l_liftarm import LegoTechnicLLiftarm
from vibe_cading.mechanical.calibration import (
    M3FitGauge,
    ProfileCalibrationGauge,
    TechnicAxleFitGauge,
)

solids = [
    LegoBlock.brick(2, 3).solid,
    LegoBlock.plate(2, 3).solid,
    LegoBlock.tile(2, 3).solid,
    LegoBlock.brick(1, 4).solid,
    TechnicAxle(studs=4).solid,
    TechnicAxleHole(8.0).to_cutter(),
    TechnicAxleHole(8.0, convex_radius=0.2, concave_radius=0.3).to_cutter(),
    TechnicPinHole.standard(8.0).to_cutter(),
    TechnicPinHole.standard(8.0, counterbore_ends="entry").to_cutter(),
    TechnicPinHole.standard(8.0, counterbore_ends="none").to_cutter(),
    LegoGear28T().solid,
    LegoTechnicBeam(1).solid,
    LegoTechnicBeam(5).solid,
    PerpendicularHolesLiftarm(5).solid,
    PerpendicularHolesLiftarm(1, ["perp"]).solid,
    PerpendicularHolesLiftarm(3, ["main", "none", "main"], thickness=8.0).solid,
    LegoTechnicLLiftarm(3, 5).solid,
    M3FitGauge(labels=False).solid,
    M3FitGauge(labels=True).solid,
    TechnicAxleFitGauge(labels=False).solid,
    ProfileCalibrationGauge(include_slot=True, labels=False).solid,
]
for s in solids:
    assert isinstance(s, Solid), type(s)
    assert s.solid_count == 1
    assert s.volume > 0.0

for cls in (
    LegoBlock,
    TechnicAxleHole,
    TechnicPinHole,
    LegoTechnicBeam,
    PerpendicularHolesLiftarm,
    LegoTechnicLLiftarm,
    ProfileCalibrationGauge,
):
    pieces = cls.demo()
    assert len(pieces) >= 1, f"{cls.__name__}.demo() returned empty"
    for piece, _label, _color in pieces:
        assert isinstance(piece, Solid)
        assert piece.solid_count == 1
        assert piece.volume > 0.0
"""
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=_subprocess_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_design_build_infers_build123d_for_all_wave3_classes():
    """_infer_legacy_backend detects every Wave 3 model class as 'build123d'."""
    pytest.importorskip("build123d")
    import build123d  # noqa: F401
    from vibe_cading.lego.block import LegoBlock
    from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
    from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
    from vibe_cading.lego.gears.gear_28t import LegoGear28T
    from vibe_cading.lego.technic_axle import TechnicAxle
    from vibe_cading.lego.technic_beam import LegoTechnicBeam
    from vibe_cading.lego.technic_beam_perp import PerpendicularHolesLiftarm
    from vibe_cading.lego.technic_l_liftarm import LegoTechnicLLiftarm
    from vibe_cading.mechanical.calibration import (
        M3FitGauge,
        ProfileCalibrationGauge,
        TechnicAxleFitGauge,
    )
    from vibe_cading.tools.design_build import _infer_legacy_backend

    for cls in (
        LegoBlock,
        TechnicAxle,
        TechnicAxleHole,
        TechnicPinHole,
        LegoGear28T,
        LegoTechnicBeam,
        PerpendicularHolesLiftarm,
        LegoTechnicLLiftarm,
        M3FitGauge,
        TechnicAxleFitGauge,
        ProfileCalibrationGauge,
    ):
        assert (
            _infer_legacy_backend(cls, before_cq=True, before_b123d=True) == "build123d"
        ), cls.__name__
