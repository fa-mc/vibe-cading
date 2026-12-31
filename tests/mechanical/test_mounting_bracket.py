# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.mounts.MountingBracket``."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.mounts import MountingBracket
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing mounts subpackage and instantiating MountingBracket loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.mounts import MountingBracket; "
        "b = MountingBracket(); "
        "assert b.bolt_size == 'M4'; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in ('cadquery', 'build123d', 'OCP'))); "
        "assert not leaked, f'leaked kernels: {leaked}'"
    )
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_default_construction_and_protocols() -> None:
    """Zero-arg MountingBracket() satisfies PartProtocol (non-Assembly) with exact bbox."""
    b = MountingBracket(profile="fdm_standard")
    assert isinstance(b, PartProtocol)
    assert not isinstance(b, AssemblyProtocol)

    s = b.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert abs(bb.xmin - 0.0) < 1e-4
    assert abs(bb.xmax - 40.0) < 1e-4
    assert abs(bb.ymin - (-15.0)) < 1e-4
    assert abs(bb.ymax - 15.0) < 1e-4
    assert abs(bb.zmin - 0.0) < 1e-4
    assert abs(bb.zmax - 40.0) < 1e-4


@pytest.mark.parametrize("gusset_style", ["side_ribs", "center_rib", "none"])
@pytest.mark.parametrize("bolt_size", ["M3", "M4", "M5"])
@pytest.mark.parametrize("holes_per_leg", [1, 2])
@pytest.mark.parametrize("slotted", [False, True])
@pytest.mark.parametrize("counterbore", [False, True])
def test_all_valid_variant_combinations_single_solid(
    gusset_style: str,
    bolt_size: str,
    holes_per_leg: int,
    slotted: bool,
    counterbore: bool,
) -> None:
    """Every valid (gusset_style, bolt_size, holes_per_leg, slotted, counterbore) builds 1 valid solid."""
    if gusset_style == "center_rib" and holes_per_leg % 2 == 1:
        with pytest.raises(ValueError, match="center_rib"):
            MountingBracket(
                gusset_style=gusset_style,  # type: ignore[arg-type]
                bolt_size=bolt_size,  # type: ignore[arg-type]
                holes_per_leg=holes_per_leg,
                slotted=slotted,
                counterbore=counterbore,
                profile="fdm_standard",
            )
        return

    b = MountingBracket(
        gusset_style=gusset_style,  # type: ignore[arg-type]
        bolt_size=bolt_size,  # type: ignore[arg-type]
        holes_per_leg=holes_per_leg,
        slotted=slotted,
        counterbore=counterbore,
        profile="fdm_standard",
    )
    s = b.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)
    assert s.volume > 0.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"gusset_style": "side_ribs", "bolt_size": "M4", "slotted": False, "counterbore": False},
        {"gusset_style": "center_rib", "bolt_size": "M4", "slotted": False, "counterbore": True},
        {"gusset_style": "none", "bolt_size": "M5", "slotted": True, "counterbore": False},
    ],
)
def test_holes_clear_through_with_positive_control(kwargs: dict) -> None:
    """Positive-control B-Rep ray probes verify all holes clear completely through both legs."""
    b = MountingBracket(profile="fdm_standard", **kwargs)
    probe = SolidProbe(b.solid)

    # Positive control: solid plate near leg outer tip (well clear of holes).
    ctrl_a = probe.ray_intervals((b.leg_a - 2.0, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, 10.0)
    assert len(ctrl_a) == 1 and abs((ctrl_a[0][1] - ctrl_a[0][0]) - b.thickness) < 1e-2
    ctrl_b = probe.ray_intervals((-2.0, 0.0, b.leg_b - 2.0), (1.0, 0.0, 0.0), 0.0, 10.0)
    assert len(ctrl_b) == 1 and abs((ctrl_b[0][1] - ctrl_b[0][0]) - b.thickness) < 1e-2

    # Every hole center on Leg A must be completely clear along Z.
    for hy in b.hole_ys:
        ivs_a = probe.ray_intervals((b.hole_x, hy, -2.0), (0.0, 0.0, 1.0), 0.0, b.thickness + 4.0)
        assert ivs_a == [], f"Leg A hole at y={hy} blocked: {ivs_a}"

        # Every hole center on Leg B must be completely clear along X.
        ivs_b = probe.ray_intervals((-2.0, hy, b.hole_z), (1.0, 0.0, 0.0), 0.0, b.thickness + 4.0)
        assert ivs_b == [], f"Leg B hole at y={hy} blocked: {ivs_b}"


def test_slotted_holes_elongate_along_leg_axes() -> None:
    """Slotted holes open along X on Leg A and along Z on Leg B, bounded by solid ends."""
    b = MountingBracket(slotted=True, bolt_size="M4", profile="fdm_standard")
    probe = SolidProbe(b.solid)
    hy = b.hole_ys[0]

    # Inside slot travel (2 mm off center along leg axis): open through-void.
    assert probe.ray_intervals((b.hole_x + 2.0, hy, -1.0), (0.0, 0.0, 1.0), 0.0, b.thickness + 2.0) == []
    assert probe.ray_intervals((b.hole_x - 2.0, hy, -1.0), (0.0, 0.0, 1.0), 0.0, b.thickness + 2.0) == []
    assert probe.ray_intervals((-1.0, hy, b.hole_z + 2.0), (1.0, 0.0, 0.0), 0.0, b.thickness + 2.0) == []
    assert probe.ray_intervals((-1.0, hy, b.hole_z - 2.0), (1.0, 0.0, 0.0), 0.0, b.thickness + 2.0) == []

    # Just beyond slot tips: solid material present (positive control).
    half_slot = b.slot_length_a / 2.0
    assert probe.contains((b.hole_x + half_slot + 1.5, hy, b.thickness / 2.0))
    assert probe.contains((b.thickness / 2.0, hy, b.hole_z + b.slot_length_b / 2.0 + 1.5))


@pytest.mark.parametrize("bolt_size", ["M3", "M4", "M5"])
def test_counterbore_recess_and_bearing_floor(bolt_size: str) -> None:
    """Counterbore opens on the inner leg face while preserving a solid bearing floor."""
    b = MountingBracket(
        bolt_size=bolt_size,  # type: ignore[arg-type]
        counterbore=True,
        profile="fdm_standard",
    )
    probe = SolidProbe(b.solid)
    prof = b.tolerance
    spec = METRIC_SIZES[bolt_size]
    r_bore = float(spec["clearance"]) / 2.0 + prof.free.radial
    r_head = float(spec["socket_head_dia"]) / 2.0 + prof.free.radial
    r_annulus = 0.5 * (r_bore + r_head)

    hy = b.hole_ys[0]
    # Leg A: inner face Z=thickness has open counterbore recess; bottom Z=0.5 has solid floor.
    assert not probe.contains((b.hole_x + r_annulus, hy, b.thickness - 0.5))
    assert probe.contains((b.hole_x + r_annulus, hy, 0.5))

    # Leg B: inner face X=thickness has open counterbore recess; back X=0.5 has solid floor.
    assert not probe.contains((b.thickness - 0.5, hy, b.hole_z + r_annulus))
    assert probe.contains((0.5, hy, b.hole_z + r_annulus))


def test_gusset_styles_geometry_and_positive_controls() -> None:
    """Side ribs, center rib, and none place gusset material in the exact expected zones."""
    b_side = MountingBracket(gusset_style="side_ribs", profile="fdm_standard")
    b_center = MountingBracket(gusset_style="center_rib", profile="fdm_standard")
    b_none = MountingBracket(gusset_style="none", profile="fdm_standard")

    p_side = SolidProbe(b_side.solid)
    p_center = SolidProbe(b_center.solid)
    p_none = SolidProbe(b_none.solid)

    # Probe point inside the gusset triangle (away from plates and inner bend fillet).
    px = b_side.thickness + 6.0
    pz = b_side.thickness + 6.0
    y_edge = b_side.width / 2.0 - 1.0

    # side_ribs: solid at ±y_edge, void at Y=0.
    assert p_side.contains((px, y_edge, pz))
    assert p_side.contains((px, -y_edge, pz))
    assert not p_side.contains((px, 0.0, pz))

    # center_rib: solid at Y=0, void at ±y_edge.
    assert p_center.contains((px, 0.0, pz))
    assert not p_center.contains((px, y_edge, pz))
    assert not p_center.contains((px, -y_edge, pz))

    # none: void at both Y=0 and ±y_edge.
    assert not p_none.contains((px, 0.0, pz))
    assert not p_none.contains((px, y_edge, pz))

    # Volume ordering: side_ribs (2 ribs) > center_rib (1 rib) > none (0 ribs).
    assert b_side.solid.volume > b_center.solid.volume > b_none.solid.volume


def test_bolt_size_and_profile_sensitivity() -> None:
    """Larger bolt sizes and looser profiles remove strictly more material."""
    v_m3 = MountingBracket(bolt_size="M3", profile="fdm_standard").solid.volume
    v_m4 = MountingBracket(bolt_size="M4", profile="fdm_standard").solid.volume
    v_m5 = MountingBracket(bolt_size="M5", profile="fdm_standard").solid.volume
    assert v_m3 > v_m4 > v_m5

    v_cnc = MountingBracket(bolt_size="M4", profile="cnc").solid.volume
    v_fdm = MountingBracket(bolt_size="M4", profile="fdm_standard").solid.volume
    assert v_cnc > v_fdm


def test_asymmetric_legs_and_higher_hole_counts() -> None:
    """Asymmetric legs and 3–4 holes per leg build cleanly with single-solid topology."""
    for kwargs in [
        {"leg_a": 60.0, "leg_b": 30.0, "width": 30.0, "holes_per_leg": 2},
        {"leg_a": 45.0, "leg_b": 45.0, "width": 50.0, "gusset_style": "side_ribs", "holes_per_leg": 3},
        {"leg_a": 45.0, "leg_b": 45.0, "width": 55.0, "gusset_style": "center_rib", "holes_per_leg": 4},
        {"leg_a": 40.0, "leg_b": 40.0, "width": 45.0, "gusset_style": "none", "holes_per_leg": 3},
    ]:
        b = MountingBracket(profile="fdm_standard", **kwargs)
        assert b.solid.solid_count == 1
        assert is_valid_solid(b.solid)
        assert len(b.hole_ys) == kwargs["holes_per_leg"]


def test_demo_returns_valid_assembly_pieces() -> None:
    """MountingBracket.demo() returns a valid viewer-ready piece list."""
    pieces = MountingBracket.demo(profile="fdm_standard")
    assert len(pieces) == 1
    solid, name, color = pieces[0]
    assert isinstance(solid, Solid)
    assert solid.solid_count == 1
    assert name == "MountingBracket"
    assert isinstance(color, str) and color


@pytest.mark.parametrize("gusset_style", ["side_ribs", "center_rib", "none"])
def test_dfam_upright_zero_planar_overhangs_and_valid_walls(gusset_style: str) -> None:
    """Upright on Z=0, all gusset styles pass topology, C2, C3, C3b, C4, and C5 with 0 planar ceilings."""
    b = MountingBracket(gusset_style=gusset_style, profile="fdm_standard")  # type: ignore[arg-type]
    rep = run_dfam_check(b.solid)
    checks = rep["checks"]
    for key in ("topology", "c2", "c3", "c3b", "c4", "c5"):
        assert checks[key]["ok"], f"{gusset_style} failed DFAM {key}: {checks[key]}"
    assert checks["c1"]["horizontal_ceiling_area_mm2"] == 0.0


def test_counterbore_exact_boundary_thickness_under_cnc() -> None:
    """thickness=2.4 mm under cnc (free.axial=0.0) meets the 0.8 mm counterbore floor without FP cliff."""
    b = MountingBracket(thickness=2.4, bolt_size="M3", counterbore=True, profile="cnc")
    assert b.solid.solid_count == 1
    assert abs(b.counterbore_depth - 0.8) < 1e-6


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width": 30.0, "gusset_style": "side_ribs", "bolt_size": "M4", "holes_per_leg": 2},
        {"width": 30.0, "gusset_style": "side_ribs", "bolt_size": "M5", "holes_per_leg": 2},
        {"width": 30.0, "gusset_style": "side_ribs", "bolt_size": "M5", "holes_per_leg": 2, "slotted": True},
        {"width": 30.0, "gusset_style": "center_rib", "bolt_size": "M5", "holes_per_leg": 2},
        {"width": 24.0, "gusset_style": "side_ribs", "bolt_size": "M4", "holes_per_leg": 2},
        {"width": 24.0, "gusset_style": "center_rib", "bolt_size": "M4", "holes_per_leg": 2},
    ],
)
def test_iso_socket_head_bolts_clear_gusset_ribs(kwargs: dict) -> None:
    """Nominal MetricMachineScrew socket heads seated on Leg A have zero rib clash."""
    from vibe_cading.mechanical.screws.metric import MetricMachineScrew

    b = MountingBracket(profile="fdm_standard", **kwargs)
    screw = MetricMachineScrew.from_size(
        b.bolt_size, length=12.0, head_type="socket"
    ).solid
    for hy in b.hole_ys:
        seated = screw.translate((b.hole_x, hy, b.thickness))
        iv = b.solid.intersect(seated).volume
        assert iv < 1e-4, f"Socket head clashed with rib for {kwargs} at y={hy}: {iv:.4f} mm^3"


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"gusset_style": "center_rib", "holes_per_leg": 1},
        {"gusset_style": "center_rib", "holes_per_leg": 3},
        {"gusset_style": "side_ribs", "width": 10.0, "bolt_size": "M4", "holes_per_leg": 1},
        {"gusset_style": "side_ribs", "width": 12.0, "bolt_size": "M5", "holes_per_leg": 1},
        {"gusset_style": "side_ribs", "width": 20.0, "bolt_size": "M4", "holes_per_leg": 2},
        {"gusset_style": "side_ribs", "width": 20.0, "bolt_size": "M4", "holes_per_leg": 2, "slotted": True},
        {"gusset_style": "side_ribs", "width": 22.0, "bolt_size": "M5", "holes_per_leg": 2},
        {"gusset_style": "center_rib", "width": 18.0, "bolt_size": "M4", "holes_per_leg": 2},
        {"gusset_style": "center_rib", "width": 20.0, "bolt_size": "M5", "holes_per_leg": 2},
        {"gusset_style": "none", "width": 8.0, "bolt_size": "M5", "holes_per_leg": 2},
        {"leg_a": 10.0, "thickness": 5.0, "bolt_size": "M4"},
        {"leg_b": 10.0, "thickness": 5.0, "bolt_size": "M4"},
        {"leg_a": 16.0, "thickness": 5.0, "bolt_size": "M5", "slotted": True},
        {"thickness": 1.5},
        {"thickness": 2.2, "counterbore": True},
        {"gusset_style": "diagonal"},
        {"bolt_size": "M6"},
        {"holes_per_leg": 0},
        {"holes_per_leg": True},
        {"leg_a": -10.0},
        {"width": 0.0},
    ],
)
def test_invalid_parameters_raise_value_error(bad_kwargs: dict) -> None:
    """Impossible dimensions, rib collisions, and invalid enums raise ValueError."""
    with pytest.raises(ValueError):
        MountingBracket(profile="fdm_standard", **bad_kwargs)
