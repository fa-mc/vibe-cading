# SPDX-License-Identifier: Apache-2.0

"""Regression tests for Wave 4 native ``build123d`` migration (rc + parts)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]

_WAVE4_MODULES: tuple[str, ...] = (
    "vibe_cading.rc",
    "vibe_cading.rc.arrma_223s_esc_mount",
    "vibe_cading.rc.arrma_granite_wing_spacer",
    "vibe_cading.rc.freespin_hex_hub",
    "vibe_cading.rc.hex_hub_bearing",
    "vibe_cading.rc.hex_hub_bearing.bearing_hex_housing",
    "vibe_cading.rc.hex_hub_bearing.hex_hub_nut",
    "vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing",
    "vibe_cading.rc.servo",
    "vibe_cading.rc.servo.sg90",
    "vibe_cading.rc.wheels",
    "vibe_cading.rc.wheels._barrel_shell",
    "vibe_cading.rc.wheels.assembly",
    "vibe_cading.rc.wheels.core",
    "vibe_cading.rc.wheels.faces",
    "vibe_cading.rc.wheels.faces._common",
    "vibe_cading.rc.wheels.faces.mesh",
    "vibe_cading.rc.wheels.faces.monster_beetle",
    "vibe_cading.rc.wheels.faces.protocol",
    "vibe_cading.rc.wheels.hub",
    "vibe_cading.rc.wheels.hub_interfaces",
    "vibe_cading.rc.wheels.modular_assembly",
    "vibe_cading.rc.wheels.rim",
    "vibe_cading.rc.wheels.specs",
    "parts.arrma_vorteks_223s.motor_mount_plate",
)


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    return env


def test_wave4_module_imports_load_zero_cad_kernels():
    """Importing all 25 Wave 4 modules leaves cadquery, build123d, and OCP unloaded."""
    imports = "; ".join(f"__import__({m!r})" for m in _WAVE4_MODULES)
    probe = (
        f"import sys; {imports}; "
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


def test_wave4_all_classes_and_demos_build_without_cadquery():
    """All Wave 4 classes, helpers, assemblies, and .demo() methods build with cadquery blocked."""
    pytest.importorskip("build123d")
    probe = """
import sys
import warnings

class _BlockCadQuery:
    def find_spec(self, fullname, path, target=None):
        if fullname == "cadquery" or fullname.startswith("cadquery."):
            raise ImportError(f"Blocked cadquery import: {fullname}")
        return None

sys.meta_path.insert(0, _BlockCadQuery())

from vibe_cading.geometry import Solid
from parts.arrma_vorteks_223s.motor_mount_plate import MotorMountPlate
from vibe_cading.rc.arrma_223s_esc_mount import Arrma223sEscMount
from vibe_cading.rc.arrma_granite_wing_spacer import ArrmaGraniteWingSpacer
from vibe_cading.rc.freespin_hex_hub import FreespinHexHub
from vibe_cading.rc.hex_hub_bearing.bearing_hex_housing import BearingHexHousing
from vibe_cading.rc.hex_hub_bearing.hex_hub_nut import HexHubNut
from vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing import HexHubWithBearing
from vibe_cading.rc.servo.sg90 import Sg90Servo
from vibe_cading.rc.wheels import (
    Basher5BoltInterface,
    Basher6BoltInterface,
    MeshFaceplate,
    ModularRcWheel,
    MonsterBeetleFace,
    MonsterBeetleFaceplate,
    RcWheel,
    SlwInterface,
    WheelCore,
    WheelHub,
    WheelRim,
    assemble,
    assemble_modular,
)

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always", DeprecationWarning)
    freespin = FreespinHexHub()
assert any(issubclass(w.category, DeprecationWarning) for w in caught), (
    "FreespinHexHub must continue emitting DeprecationWarning"
)

sg90 = Sg90Servo()
single_solids = [
    sg90.solid,
    sg90.to_cutter(),
    freespin.solid,
    BearingHexHousing().solid,
    HexHubNut().solid,
    HexHubWithBearing().solid,
    Arrma223sEscMount().solid,
    ArrmaGraniteWingSpacer(profile="fdm_standard").solid,
    MotorMountPlate().solid,
    WheelHub(profile="fdm_standard").solid,
    WheelRim(profile="fdm_standard").solid,
    WheelCore(profile="fdm_standard").solid,
    MonsterBeetleFace(profile="fdm_standard").solid,
    MonsterBeetleFaceplate(profile="fdm_standard").solid,
    MeshFaceplate(profile="fdm_standard").solid,
]
for iface in (Basher6BoltInterface(), Basher5BoltInterface(), SlwInterface()):
    single_solids.extend([
        iface.build_hub_body(6.0),
        iface.build_hub_interlock(),
        iface.build_barrel_pocket_cutter(profile="fdm_standard"),
        iface.build_barrel_boss_ring(6.0, profile="fdm_standard"),
    ])

for s in single_solids:
    assert isinstance(s, Solid), type(s)
    assert s.solid_count == 1
    assert s.volume > 0.0

rc_w = RcWheel(profile="fdm_standard")
assert isinstance(rc_w.solid, Solid) and rc_w.solid.solid_count == 2
mod_w = ModularRcWheel(profile="fdm_standard")
assert isinstance(mod_w.solid, Solid) and mod_w.solid.solid_count == 3

for pieces, expected_len in (
    (WheelHub.demo(profile="fdm_standard"), 3),
    (MeshFaceplate.demo(profile="fdm_standard"), 3),
    (assemble(profile="fdm_standard"), 2),
    (assemble_modular(profile="fdm_standard"), 3),
):
    assert len(pieces) == expected_len
    for piece, _label, _color in pieces:
        assert isinstance(piece, Solid)
        assert piece.solid_count == 1
        assert piece.volume > 0.0

leaked = sorted(m for m in sys.modules if m == "cadquery" or m.startswith("cadquery."))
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


def test_design_build_infers_build123d_for_all_wave4_classes():
    """_infer_legacy_backend detects every Wave 4 model class as 'build123d'."""
    pytest.importorskip("build123d")
    import build123d  # noqa: F401
    from parts.arrma_vorteks_223s.motor_mount_plate import MotorMountPlate
    from vibe_cading.rc.arrma_223s_esc_mount import Arrma223sEscMount
    from vibe_cading.rc.arrma_granite_wing_spacer import ArrmaGraniteWingSpacer
    from vibe_cading.rc.freespin_hex_hub import FreespinHexHub
    from vibe_cading.rc.hex_hub_bearing.bearing_hex_housing import BearingHexHousing
    from vibe_cading.rc.hex_hub_bearing.hex_hub_nut import HexHubNut
    from vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing import HexHubWithBearing
    from vibe_cading.rc.servo.sg90 import Sg90Servo
    from vibe_cading.rc.wheels import (
        MeshFaceplate,
        ModularRcWheel,
        MonsterBeetleFace,
        MonsterBeetleFaceplate,
        RcWheel,
        WheelCore,
        WheelHub,
        WheelRim,
    )
    from vibe_cading.tools.design_build import _infer_legacy_backend

    for cls in (
        Sg90Servo,
        FreespinHexHub,
        BearingHexHousing,
        HexHubNut,
        HexHubWithBearing,
        Arrma223sEscMount,
        ArrmaGraniteWingSpacer,
        MotorMountPlate,
        WheelHub,
        WheelRim,
        WheelCore,
        MonsterBeetleFace,
        MonsterBeetleFaceplate,
        MeshFaceplate,
        RcWheel,
        ModularRcWheel,
    ):
        assert (
            _infer_legacy_backend(cls, before_cq=True, before_b123d=True) == "build123d"
        ), cls.__name__
