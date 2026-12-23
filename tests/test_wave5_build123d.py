# SPDX-License-Identifier: Apache-2.0

"""Regression tests for Wave 5 native ``build123d`` migration (lego_adapters)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]

_WAVE5_MODULES: tuple[str, ...] = (
    "vibe_cading.lego_adapters",
    "vibe_cading.lego_adapters._wall_helpers",
    "vibe_cading.lego_adapters.axle_hex_hub",
    "vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter",
    "vibe_cading.lego_adapters.axle_hex_hub.compression_collet",
    "vibe_cading.lego_adapters.axle_hex_hub.hex_insert_hub",
    "vibe_cading.lego_adapters.axle_to_pin_bore_adapter",
    "vibe_cading.lego_adapters.poweredup_hub",
    "vibe_cading.lego_adapters.poweredup_hub.assembly",
    "vibe_cading.lego_adapters.poweredup_hub.battery_tray",
    "vibe_cading.lego_adapters.poweredup_hub.battery_tray_cap",
    "vibe_cading.lego_adapters.poweredup_hub.cover",
    "vibe_cading.lego_adapters.poweredup_hub.housing",
    "vibe_cading.lego_adapters.poweredup_hub.latch_geometry",
    "vibe_cading.lego_adapters.servos.cam_utils",
    "vibe_cading.lego_adapters.servos.sg90.servo_mount",
    "vibe_cading.lego_adapters.servos.sg90.servo_mount_half",
    "vibe_cading.lego_adapters.servos.shaft",
    "vibe_cading.lego_adapters.servos.shaft_body",
    "vibe_cading.lego_adapters.servos.shaft_crown",
    "vibe_cading.lego_adapters.servos.shaft_with_saver",
    "vibe_cading.lego_adapters.servos.spring_seat_washer",
    "vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve",
    "vibe_cading.lego_adapters.technic_pin_hole_bushing",
)


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    return env


def test_wave5_module_imports_load_zero_cad_kernels():
    """Importing all 24 Wave 5 modules leaves cadquery, build123d, and OCP unloaded."""
    imports = "; ".join(f"__import__({m!r})" for m in _WAVE5_MODULES)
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


def test_wave5_all_classes_cutters_demos_and_assembly_build_without_cadquery():
    """All Wave 5 classes, cutters, cam_utils, demos, and assembly build with cadquery blocked."""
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
from vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter import AxleHexHubAdapter
from vibe_cading.lego_adapters.axle_hex_hub.compression_collet import AxleCompressionCollet
from vibe_cading.lego_adapters.axle_hex_hub.hex_insert_hub import HexInsertHub
from vibe_cading.lego_adapters.axle_to_pin_bore_adapter import AxleToPinBoreAdapter
from vibe_cading.lego_adapters.poweredup_hub.assembly import assemble
from vibe_cading.lego_adapters.poweredup_hub.battery_tray import PoweredUpHubBatteryTray
from vibe_cading.lego_adapters.poweredup_hub.battery_tray_cap import PoweredUpHubBatteryTrayCap
from vibe_cading.lego_adapters.poweredup_hub.cover import PoweredUpHubCover
from vibe_cading.lego_adapters.poweredup_hub.housing import PoweredUpHubHousing
from vibe_cading.lego_adapters.servos.cam_utils import (
    CAM_LIFT,
    CAM_R_INNER,
    CAM_R_OUTER,
    cut_sinusoidal_cam,
)
from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
    ServoMountAssembly,
    ServoMountBase,
    ServoMountClamp,
    ServoMountOnePiece,
)
from vibe_cading.lego_adapters.servos.sg90.servo_mount_half import ServoCase
from vibe_cading.lego_adapters.servos.shaft import Shaft
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import assemble as assemble_saver
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve import (
    TechnicAxleToBearingSleeve,
)
from vibe_cading.lego_adapters.technic_pin_hole_bushing import TechnicPinHoleBushing

import build123d as bd
from tests._geom_probe import is_valid_solid

cam_blank = Solid.from_native(
    bd.Cylinder(radius=CAM_R_OUTER, height=6.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
)
shaft = Shaft()
single_solids = [
    AxleToPinBoreAdapter().solid,
    TechnicAxleToBearingSleeve(bearing_id=5.0, length=2.5, flange_od=7.0, flange_thickness=0.8).solid,
    TechnicPinHoleBushing(profile="fdm_standard").solid,
    HexInsertHub(profile="fdm_standard").solid,
    AxleCompressionCollet(profile="fdm_standard").solid,
    AxleHexHubAdapter(profile="fdm_standard").solid,
    cut_sinusoidal_cam(cam_blank, 6.0, CAM_R_INNER, CAM_R_OUTER, CAM_LIFT, profile="sinusoidal"),
    cut_sinusoidal_cam(cam_blank, 6.0, CAM_R_INNER, CAM_R_OUTER, CAM_LIFT, profile="v-shape"),
    cut_sinusoidal_cam(cam_blank, 6.0, CAM_R_INNER, CAM_R_OUTER, CAM_LIFT, profile="linear-smoothed"),
    cut_sinusoidal_cam(cam_blank, 6.0, CAM_R_INNER, CAM_R_OUTER, CAM_LIFT, profile="rounded-v"),
    shaft.solid,
    shaft.to_cutter(profile="fdm_standard"),
    ShaftCrown(servo_profile="SG90").solid,
    ShaftCrown(servo_profile="SPMSA370").solid,
    ShaftBody().solid,
    SpringSeatWasher().solid,
    ServoCase().solid,
    ServoMountBase().solid,
    ServoMountClamp().solid,
    ServoMountOnePiece().solid,
    ServoMountOnePiece().assembled_solid(),
    PoweredUpHubBatteryTrayCap(profile="fdm_standard").solid,
    PoweredUpHubBatteryTray(profile="fdm_standard").solid,
    PoweredUpHubCover(profile="fdm_standard").solid,
    PoweredUpHubHousing(profile="fdm_standard").solid,
]
for s in single_solids:
    assert isinstance(s, Solid), type(s)
    assert s.solid_count == 1
    assert s.volume > 0.0
    assert is_valid_solid(s)

mount_asm = ServoMountAssembly().solid
assert isinstance(mount_asm, Solid) and mount_asm.solid_count == 2 and mount_asm.volume > 0.0

for pieces, expected_len in (
    (ServoMountBase.demo(), 2),
    (ServoMountOnePiece.demo(), 1),
    (assemble(profile="fdm_standard"), 4),
    (assemble_saver(profile="fdm_standard"), 3),
    (assemble_saver(profile="fdm_standard", include_mount=True, mount_style="one_piece"), 4),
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


def test_design_build_infers_build123d_for_all_wave5_classes():
    """_infer_legacy_backend detects every Wave 5 model class as 'build123d'."""
    pytest.importorskip("build123d")
    import build123d  # noqa: F401
    from vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter import AxleHexHubAdapter
    from vibe_cading.lego_adapters.axle_hex_hub.compression_collet import AxleCompressionCollet
    from vibe_cading.lego_adapters.axle_hex_hub.hex_insert_hub import HexInsertHub
    from vibe_cading.lego_adapters.axle_to_pin_bore_adapter import AxleToPinBoreAdapter
    from vibe_cading.lego_adapters.poweredup_hub.battery_tray import PoweredUpHubBatteryTray
    from vibe_cading.lego_adapters.poweredup_hub.battery_tray_cap import PoweredUpHubBatteryTrayCap
    from vibe_cading.lego_adapters.poweredup_hub.cover import PoweredUpHubCover
    from vibe_cading.lego_adapters.poweredup_hub.housing import PoweredUpHubHousing
    from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
        ServoMountAssembly,
        ServoMountBase,
        ServoMountClamp,
        ServoMountOnePiece,
    )
    from vibe_cading.lego_adapters.servos.sg90.servo_mount_half import ServoCase
    from vibe_cading.lego_adapters.servos.shaft import Shaft
    from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
    from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
    from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
    from vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve import (
        TechnicAxleToBearingSleeve,
    )
    from vibe_cading.lego_adapters.technic_pin_hole_bushing import TechnicPinHoleBushing
    from vibe_cading.tools.design_build import _infer_legacy_backend

    for cls in (
        AxleToPinBoreAdapter,
        TechnicAxleToBearingSleeve,
        TechnicPinHoleBushing,
        HexInsertHub,
        AxleCompressionCollet,
        AxleHexHubAdapter,
        Shaft,
        ShaftCrown,
        ShaftBody,
        SpringSeatWasher,
        ServoCase,
        ServoMountBase,
        ServoMountClamp,
        ServoMountAssembly,
        ServoMountOnePiece,
        PoweredUpHubBatteryTrayCap,
        PoweredUpHubBatteryTray,
        PoweredUpHubCover,
        PoweredUpHubHousing,
    ):
        assert (
            _infer_legacy_backend(cls, before_cq=True, before_b123d=True) == "build123d"
        ), cls.__name__
