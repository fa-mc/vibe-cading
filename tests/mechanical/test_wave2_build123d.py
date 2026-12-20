# SPDX-License-Identifier: Apache-2.0

"""Regression tests for Wave 2 native ``build123d`` migration and fixed bugs."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

_WAVE2_MODULES: tuple[str, ...] = (
    "vibe_cading.mechanical.screws.drives",
    "vibe_cading.mechanical.screws.metric",
    "vibe_cading.mechanical.screws.imperial",
    "vibe_cading.mechanical.screws.plastics",
    "vibe_cading.mechanical.screws.setscrew",
    "vibe_cading.mechanical.screws.wood",
    "vibe_cading.mechanical.nuts.metric",
    "vibe_cading.mechanical.nuts.tnut",
    "vibe_cading.mechanical.hinge",
    "vibe_cading.mechanical.gears.spur",
    "vibe_cading.mechanical.gears.helical",
    "vibe_cading.mechanical.gears.bevel",
    "vibe_cading.mechanical.gears.rack",
)


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    return env


def test_wave2_module_imports_and_lazy_gears_load_zero_cad_kernels():
    """Importing all 13 Wave 2 modules and instantiating gears loads zero CAD kernels."""
    imports = "; ".join(f"__import__({m!r})" for m in _WAVE2_MODULES)
    probe = (
        f"import sys; {imports}; "
        "from vibe_cading.mechanical.gears.spur import SpurGear; "
        "from vibe_cading.mechanical.gears.helical import HelicalGear; "
        "from vibe_cading.mechanical.gears.bevel import BevelGear; "
        "from vibe_cading.mechanical.gears.rack import RackGear; "
        "sg = SpurGear(2.0, 20, 8.0, 5.0); "
        "hg = HelicalGear(1.5, 18, 12.0, 30.0, 5.0); "
        "bg = BevelGear(2.0, 20, 20, 6.0, 5.0); "
        "rg = RackGear(2.0, 50.0, 10.0, 5.0); "
        "assert sg.pitch_radius == 20.0; "
        "assert hg.crossed_center_distance_to(hg) > 0.0; "
        "assert bg.pitch_apex_z > 0.0; "
        "assert rg.length == 50.0; "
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


def test_wave2_all_classes_and_demos_build_without_cadquery():
    """All Wave 2 classes and .demo() methods build cleanly with cadquery blocked."""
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
from vibe_cading.mechanical.gears.bevel import BevelGear
from vibe_cading.mechanical.gears.helical import HelicalGear
from vibe_cading.mechanical.gears.rack import RackGear
from vibe_cading.mechanical.gears.spur import SpurGear
from vibe_cading.mechanical.hinge import PrintInPlaceHinge
from vibe_cading.mechanical.nuts.metric import (
    MetricHexNut,
    MetricNylocNut,
    MetricSquareNut,
)
from vibe_cading.mechanical.nuts.tnut import TNut
from vibe_cading.mechanical.screws.drives import (
    HexDrive,
    PhillipsDrive,
    SlottedDrive,
    TorxDrive,
)
from vibe_cading.mechanical.screws.imperial import ImperialMachineScrew
from vibe_cading.mechanical.screws.metric import MetricMachineScrew
from vibe_cading.mechanical.screws.plastics import PlasticsScrew
from vibe_cading.mechanical.screws.setscrew import SetScrew
from vibe_cading.mechanical.screws.wood import WoodScrew

solids = [
    HexDrive(2.5, 1.5).to_cutter(),
    SlottedDrive(4.0, 1.0, 1.0).to_cutter(),
    PhillipsDrive.from_size("PH1").to_cutter(),
    TorxDrive.from_size("T10").to_cutter(),
    MetricMachineScrew.from_size("M3", 10, "socket", "hex").solid,
    MetricMachineScrew.from_size("M3", 10, "flat", "phillips").solid,
    MetricMachineScrew.from_size("M3", 10, "pan", "torx").solid,
    MetricMachineScrew.from_size("M3", 10, "socket", "slotted").solid,
    MetricMachineScrew.from_size("M3", 10).to_cutter("fdm_standard", "clearance"),
    ImperialMachineScrew.from_size("4-40", 12.7, "socket").solid,
    ImperialMachineScrew.from_size("4-40", 12.7, "flat").solid,
    ImperialMachineScrew.from_size("4-40", 12.7, "pan").solid,
    ImperialMachineScrew.from_size("4-40", 12.7, "socket").to_cutter(),
    PlasticsScrew.from_size("M3", 10, "pan").solid,
    PlasticsScrew.from_size("M3", 10, "flat").solid,
    PlasticsScrew.from_size("M3", 10, "pan").to_cutter(),
    SetScrew.from_size("M3", 6).solid,
    SetScrew.from_size("M3", 6).to_cutter(),
    WoodScrew("#6", 16.0, "flat").solid,
    WoodScrew("#6", 16.0, "pan").solid,
    WoodScrew("#6", 16.0, "flat").to_cutter(),
    MetricHexNut.from_size("M3").solid,
    MetricHexNut.from_size("M3").to_cutter(fit="captive"),
    MetricHexNut.from_size("M3").to_cutter(fit="press"),
    MetricHexNut.from_size("M3").to_captive_slot(10.0),
    MetricNylocNut.from_size("M3").solid,
    MetricNylocNut.from_size("M3").to_cutter(),
    MetricSquareNut.from_size("M3").solid,
    MetricSquareNut.from_size("M3").to_cutter(),
    MetricSquareNut.from_size("M3").to_captive_slot(10.0),
    TNut.from_size("M4").solid,
    TNut.from_size("M4").to_cutter(),
    TNut.from_size("M4").to_captive_slot(15.0),
    PrintInPlaceHinge().solid,
    SpurGear(2.0, 20, 8.0, 5.0).solid,
    HelicalGear(1.5, 18, 12.0, 30.0, 5.0).solid,
    HelicalGear(1.5, 18, 12.0, -30.0, None).solid,
    HelicalGear(1.5, 18, 12.0, 30.0, 5.0, double_helix=True).solid,
    BevelGear(2.0, 20, 20, 6.0, 5.0).solid,
    RackGear(2.0, 50.0, 10.0, 5.0).solid,
]
for s in solids:
    assert isinstance(s, Solid), type(s)
    assert s.solid_count >= 1
    assert s.volume > 0.0

for cls in (
    MetricMachineScrew,
    PlasticsScrew,
    SetScrew,
    MetricHexNut,
    TNut,
    PrintInPlaceHinge,
    SpurGear,
    HelicalGear,
    BevelGear,
    RackGear,
):
    pieces = cls.demo()
    assert len(pieces) >= 1, f"{cls.__name__}.demo() returned empty"
    for piece, _label, _color in pieces:
        assert isinstance(piece, Solid)
        assert piece.solid_count >= 1
        assert piece.volume > 0.0

hinge_pieces = PrintInPlaceHinge.demo()
assert len(hinge_pieces) == 1
assert hinge_pieces[0][0].solid_count == 2
"""
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=_subprocess_env(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_design_build_infers_build123d_for_wave2_classes():
    """_infer_legacy_backend detects migrated Wave 2 classes as 'build123d'."""
    pytest.importorskip("build123d")
    import build123d  # noqa: F401
    from vibe_cading.mechanical.gears.bevel import BevelGear
    from vibe_cading.mechanical.gears.helical import HelicalGear
    from vibe_cading.mechanical.gears.rack import RackGear
    from vibe_cading.mechanical.gears.spur import SpurGear
    from vibe_cading.mechanical.hinge import PrintInPlaceHinge
    from vibe_cading.mechanical.nuts.metric import MetricHexNut
    from vibe_cading.mechanical.nuts.tnut import TNut
    from vibe_cading.mechanical.screws.metric import MetricMachineScrew
    from vibe_cading.tools.design_build import _infer_legacy_backend

    for cls in (
        MetricMachineScrew,
        MetricHexNut,
        TNut,
        PrintInPlaceHinge,
        SpurGear,
        HelicalGear,
        BevelGear,
        RackGear,
    ):
        assert (
            _infer_legacy_backend(cls, before_cq=True, before_b123d=True) == "build123d"
        ), cls.__name__


def test_helical_gear_zero_helix_angle_matches_spur_gear():
    """HelicalGear(helix_angle=0.0) falls back to straight extrusion matching SpurGear."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.gears.helical import HelicalGear
    from vibe_cading.mechanical.gears.spur import SpurGear

    hg = HelicalGear(module=1.5, teeth=18, face_width=10.0, helix_angle=0.0, bore=5.0)
    sg = SpurGear(module=1.5, teeth=18, face_width=10.0, bore=5.0)
    assert hg.solid.solid_count == 1
    assert math.isclose(hg.solid.volume, sg.solid.volume, rel_tol=1e-6, abs_tol=1e-4)
    bb_h = hg.solid.bounding_box()
    bb_s = sg.solid.bounding_box()
    for k in ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"):
        assert math.isclose(getattr(bb_h, k), getattr(bb_s, k), abs_tol=1e-5)


def test_rack_gear_extrudes_positive_z_full_face_width():
    """RackGear extrudes along +Z [0, face_width] even though its 2D wire is CW."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.gears.rack import RackGear

    rack = RackGear(module=2.0, length=50.0, face_width=10.0, thickness=5.0)
    bb = rack.solid.bounding_box()
    assert rack.solid.solid_count == 1
    assert math.isclose(bb.zmin, 0.0, abs_tol=1e-6)
    assert math.isclose(bb.zmax, 10.0, abs_tol=1e-6)
    assert math.isclose(rack.solid.volume, 3684.541287, rel_tol=1e-5, abs_tol=1e-2)
