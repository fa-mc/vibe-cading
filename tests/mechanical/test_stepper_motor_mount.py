# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.mounts.StepperMotorMount``."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.mounts import StepperMotorMount
from vibe_cading.mechanical.screws.metric import MetricMachineScrew
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing StepperMotorMount and instantiating it loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.mounts import StepperMotorMount; "
        "m = StepperMotorMount(); "
        "assert m.motor_size == 'NEMA17'; "
        "assert m.mount_style == 'l_bracket'; "
        "assert m.thickness == 5.0; "
        "assert m.slotted_mount is True; "
        "assert m.gussets is True; "
        "leaked = sorted(mod for mod in sys.modules "
        "if any(mod == r or mod.startswith(r + '.') for r in ('cadquery', 'build123d', 'OCP'))); "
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


def test_default_construction_protocols_and_nema_dimensions() -> None:
    """Zero-arg StepperMotorMount() satisfies PartProtocol (non-Assembly) and authentic NEMA specs."""
    m = StepperMotorMount(profile="fdm_standard")
    assert isinstance(m, PartProtocol)
    assert not isinstance(m, AssemblyProtocol)

    s = m.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)
    assert abs(s.bounding_box().zmin) < 1e-4

    # Authentic NEMA nominal dimensions across all three frame sizes.
    expected = {
        "NEMA14": (35.2, 26.0, 22.0, "M3"),
        "NEMA17": (42.3, 31.0, 22.0, "M3"),
        "NEMA23": (56.4, 47.14, 38.1, "M5"),
    }
    for motor_size, (fp, bs, pilot, m_bolt) in expected.items():
        inst = StepperMotorMount(motor_size=motor_size, profile="fdm_standard")  # type: ignore[arg-type]
        assert inst.faceplate_size == pytest.approx(fp)
        assert inst.bolt_spacing == pytest.approx(bs)
        assert inst.pilot_diameter == pytest.approx(pilot)
        assert inst.motor_bolt_size == m_bolt


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
@pytest.mark.parametrize("mount_style", ["l_bracket", "faceplate"])
@pytest.mark.parametrize("slotted_mount", [True, False])
@pytest.mark.parametrize("gussets", [True, False])
def test_all_24_variants_single_solid_and_flat_bottom(
    motor_size: str,
    mount_style: str,
    slotted_mount: bool,
    gussets: bool,
) -> None:
    """All 24 combinations build monolithic valid solids flat on Z = 0."""
    m = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style=mount_style,  # type: ignore[arg-type]
        slotted_mount=slotted_mount,
        gussets=gussets,
        profile="fdm_standard",
    )
    s = m.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)
    assert s.volume > 0.0
    assert abs(s.bounding_box().zmin) < 1e-4


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
@pytest.mark.parametrize("slotted_mount", [True, False])
def test_l_bracket_holes_clear_through_with_positive_controls(
    motor_size: str,
    slotted_mount: bool,
) -> None:
    """B-Rep ray probes confirm pilot bore, 4 motor holes, and base slots/holes pierce through."""
    m = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style="l_bracket",
        slotted_mount=slotted_mount,
        gussets=True,
        profile="fdm_standard",
    )
    probe = SolidProbe(m.solid)
    t = m.thickness
    zc = m.motor_center_z
    half_bs = m.bolt_spacing / 2.0

    # Positive control: solid vertical faceplate between pilot edge and top edge.
    z_solid_fp = zc + m.pilot_diameter / 2.0 + 3.0
    ctrl_fp = probe.ray_intervals((-2.0, 0.0, z_solid_fp), (1.0, 0.0, 0.0), 0.0, t + 4.0)
    assert len(ctrl_fp) == 1 and abs((ctrl_fp[0][1] - ctrl_fp[0][0]) - t) < 1e-2

    # Positive control: solid horizontal base center at Y = 0.
    x_mid = 0.5 * (m.base_hole_xs[0] + m.base_hole_xs[1])
    ctrl_base = probe.ray_intervals((x_mid, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0)
    assert len(ctrl_base) == 1 and abs((ctrl_base[0][1] - ctrl_base[0][0]) - t) < 1e-2

    # 1. NEMA pilot bore completely open along X.
    assert probe.ray_intervals((-2.0, 0.0, zc), (1.0, 0.0, 0.0), 0.0, t + 4.0) == []

    # 2. All 4 NEMA motor mounting holes completely open along X.
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            assert probe.ray_intervals(
                (-2.0, sy * half_bs, zc + sz * half_bs), (1.0, 0.0, 0.0), 0.0, t + 4.0
            ) == []

    # 3. Base mounting holes / slots completely open along Z.
    for sy in (-1.0, 1.0):
        by = sy * m.base_hole_y
        for bx in m.base_hole_xs:
            assert probe.ray_intervals((bx, by, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0) == []
        # Midpoint between front and rear centers is open iff slotted_mount=True.
        mid_ivs = probe.ray_intervals((x_mid, by, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0)
        if slotted_mount:
            assert mid_ivs == []
        else:
            assert len(mid_ivs) == 1 and abs((mid_ivs[0][1] - mid_ivs[0][0]) - t) < 1e-2


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
@pytest.mark.parametrize("slotted_mount", [True, False])
def test_faceplate_holes_slots_and_motor_slide_kinematics(
    motor_size: str,
    slotted_mount: bool,
) -> None:
    """Faceplate pilot, 4 motor holes/slots, and 4 frame holes pierce through & slide coherently."""
    m = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style="faceplate",
        slotted_mount=slotted_mount,
        profile="fdm_standard",
    )
    probe = SolidProbe(m.solid)
    t = m.thickness
    half_bs = m.bolt_spacing / 2.0

    # Positive control: solid plate between pilot and top edge.
    y_solid = m.plate_width / 2.0 - 2.0
    ctrl = probe.ray_intervals((0.0, y_solid, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0)
    assert len(ctrl) == 1 and abs((ctrl[0][1] - ctrl[0][0]) - t) < 1e-2

    # 1. Pilot cutout center clear along Z.
    assert probe.ray_intervals((0.0, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0) == []

    # 2. All 4 motor bolt centers + 4 frame corner holes clear along Z.
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            assert probe.ray_intervals(
                (sx * half_bs, sy * half_bs, -2.0), (0.0, 0.0, 1.0), 0.0, t + 4.0
            ) == []
            assert probe.ray_intervals(
                (sx * m.frame_hole_x, sy * m.frame_hole_y, -2.0),
                (0.0, 0.0, 1.0),
                0.0,
                t + 4.0,
            ) == []

    # 3. Slotted faceplate: coherent slide travel along X for BOTH pilot boss and all 4 motor screws,
    #    retaining radial profile clearance all the way to both ends of faceplate_slot_travel.
    if slotted_mount:
        import build123d as bd

        half_travel = 0.5 * m.faceplate_slot_travel
        clr_probe = 0.5 * m.tolerance.free.radial
        pilot_cyl = Solid.from_native(
            bd.Cylinder(
                radius=m.pilot_diameter / 2.0 + clr_probe,
                height=t + 2.0,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.CENTER),
            )
        ).translate((0.0, 0.0, t / 2.0))
        motor_screw = MetricMachineScrew.from_size(
            m.motor_bolt_size, length=t + 4.0, head_type="socket"
        ).solid

        for dx in (-half_travel, 0.0, half_travel):
            assert m.solid.intersect(pilot_cyl.translate((dx, 0.0, 0.0))).volume < 1e-4
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    posed = motor_screw.translate((sx * half_bs + dx, sy * half_bs, t))
                    assert m.solid.intersect(posed).volume < 1e-4

        # Positive control: sliding 2 mm past end of slot collides with solid plate.
        assert m.solid.intersect(pilot_cyl.translate((half_travel + 2.0, 0.0, 0.0))).volume > 1.0


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
def test_l_bracket_gussets_present_and_zero_bolt_head_collision(motor_size: str) -> None:
    """Gussets occupy outer ±Y ribs, clear all motor + base socket heads, and are a no-op on faceplate."""
    m_gus = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style="l_bracket",
        gussets=True,
        profile="fdm_standard",
    )
    m_no = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style="l_bracket",
        gussets=False,
        profile="fdm_standard",
    )
    assert m_gus.solid.volume > m_no.solid.volume

    # Positive control: probe inside outer gusset triangle is solid with gussets=True, void at Y=0.
    p_gus = SolidProbe(m_gus.solid)
    px = m_gus.thickness + 6.0
    pz = m_gus.thickness + 8.0
    y_rib = m_gus.width / 2.0 - m_gus.rib_thickness / 2.0
    assert p_gus.contains((px, y_rib, pz))
    assert p_gus.contains((px, -y_rib, pz))
    assert not p_gus.contains((px, 0.0, pz))

    # ISO socket heads on all 4 motor holes (inner +X face) and base slot ends (+Z deck) have 0 clash.
    m_screw = MetricMachineScrew.from_size(
        m_gus.motor_bolt_size, length=12.0, head_type="socket"
    ).solid.rotate("Y", 90.0)
    half_bs = m_gus.bolt_spacing / 2.0
    for sy in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            posed = m_screw.translate((m_gus.thickness, sy * half_bs, m_gus.motor_center_z + sz * half_bs))
            iv = m_gus.solid.intersect(posed).volume
            assert iv < 1e-4, f"{motor_size} motor bolt clashed with gusset/bend: {iv:.4f} mm^3"

    b_screw = MetricMachineScrew.from_size(
        m_gus.base_bolt_size, length=12.0, head_type="socket"
    ).solid
    for bx in m_gus.base_hole_xs:
        for sy in (-1.0, 1.0):
            posed = b_screw.translate((bx, sy * m_gus.base_hole_y, m_gus.thickness))
            iv = m_gus.solid.intersect(posed).volume
            assert iv < 1e-4, f"{motor_size} base bolt clashed with gusset/bend: {iv:.4f} mm^3"

    # Faceplate cleanly ignores gussets=True vs False.
    fp_t = StepperMotorMount(motor_size=motor_size, mount_style="faceplate", gussets=True, profile="fdm_standard")  # type: ignore[arg-type]
    fp_f = StepperMotorMount(motor_size=motor_size, mount_style="faceplate", gussets=False, profile="fdm_standard")  # type: ignore[arg-type]
    assert fp_t.solid.volume == pytest.approx(fp_f.solid.volume, rel=1e-6)


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
@pytest.mark.parametrize("thickness", [2.0, 3.0, 5.0])
@pytest.mark.parametrize("gussets", [True, False])
def test_l_bracket_motor_and_base_screws_never_collide(
    motor_size: str,
    thickness: float,
    gussets: bool,
) -> None:
    """Seated motor socket heads and base socket heads have zero screw-to-screw interference."""
    m = StepperMotorMount(
        motor_size=motor_size,  # type: ignore[arg-type]
        mount_style="l_bracket",
        thickness=thickness,
        slotted_mount=False,
        gussets=gussets,
        profile="fdm_standard",
    )
    m_screw = MetricMachineScrew.from_size(
        m.motor_bolt_size, length=12.0, head_type="socket"
    ).solid.rotate("Y", 90.0)
    b_screw = MetricMachineScrew.from_size(
        m.base_bolt_size, length=12.0, head_type="socket"
    ).solid
    half_bs = m.bolt_spacing / 2.0

    # Pose all 4 motor screws and all 4 base screws and verify zero pairwise head overlap.
    motor_posed = [
        m_screw.translate((m.thickness, sy * half_bs, m.motor_center_z + sz * half_bs))
        for sy in (-1.0, 1.0)
        for sz in (-1.0, 1.0)
    ]
    base_posed = [
        b_screw.translate((bx, sy * m.base_hole_y, m.thickness))
        for bx in m.base_hole_xs
        for sy in (-1.0, 1.0)
    ]
    for ms in motor_posed:
        assert m.solid.intersect(ms).volume < 1e-4
    for bs in base_posed:
        assert m.solid.intersect(bs).volume < 1e-4
    for ms in motor_posed:
        for bs in base_posed:
            iv = ms.intersect(bs).volume
            assert iv < 1e-4, (
                f"Motor-vs-base screw head clash on ({motor_size}, t={thickness}, gus={gussets}): "
                f"{iv:.4f} mm^3"
            )

    # Positive control: placing a base screw inside the lower motor head zone DOES collide.
    lower_motor = m_screw.translate((m.thickness, half_bs, m.motor_center_z - half_bs))
    shifted_base = b_screw.translate(
        (m.thickness + 1.0, half_bs, m.motor_center_z - half_bs - 2.0)
    )
    assert lower_motor.intersect(shifted_base).volume > 1e-1


def test_thickness_and_profile_sensitivity() -> None:
    """Thicker plates increase volume; CNC and FDM share nominal hole centers while FDM cuts wider bores."""
    v_thin = StepperMotorMount(thickness=3.0, profile="fdm_standard").solid.volume
    v_std = StepperMotorMount(thickness=5.0, profile="fdm_standard").solid.volume
    v_thick = StepperMotorMount(thickness=8.0, profile="fdm_standard").solid.volume
    assert v_thin < v_std < v_thick

    fp_cnc = StepperMotorMount(mount_style="faceplate", profile="cnc")
    fp_fdm = StepperMotorMount(mount_style="faceplate", profile="fdm_standard")
    assert fp_cnc.frame_hole_x == pytest.approx(fp_fdm.frame_hole_x)
    assert fp_cnc.frame_hole_y == pytest.approx(fp_fdm.frame_hole_y)
    assert fp_cnc.solid.volume > fp_fdm.solid.volume

    lb_cnc = StepperMotorMount(mount_style="l_bracket", profile="cnc")
    lb_fdm = StepperMotorMount(mount_style="l_bracket", profile="fdm_standard")
    assert lb_cnc.motor_center_z == pytest.approx(lb_fdm.motor_center_z)
    assert lb_cnc.base_hole_xs == pytest.approx(lb_fdm.base_hole_xs)
    assert lb_cnc.base_hole_y == pytest.approx(lb_fdm.base_hole_y)
    assert lb_cnc.solid.volume > lb_fdm.solid.volume


@pytest.mark.parametrize("motor_size", ["NEMA14", "NEMA17", "NEMA23"])
def test_dfam_printability_faceplate_and_l_bracket(motor_size: str) -> None:
    """Faceplates pass all DFAM checks; L-brackets pass topology/C2/C3/C3b/C4/C5 with 0 planar ceilings."""
    fp = StepperMotorMount(motor_size=motor_size, mount_style="faceplate", profile="fdm_standard")  # type: ignore[arg-type]
    rep_fp = run_dfam_check(fp.solid)
    assert rep_fp["ok"], f"faceplate {motor_size} failed DFAM: {rep_fp['checks']}"
    assert rep_fp["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0

    lb = StepperMotorMount(motor_size=motor_size, mount_style="l_bracket", profile="fdm_standard")  # type: ignore[arg-type]
    rep_lb = run_dfam_check(lb.solid)
    for key in ("topology", "c2", "c3", "c3b", "c4", "c5"):
        assert rep_lb["checks"][key]["ok"], (
            f"l_bracket {motor_size} failed DFAM {key}: {rep_lb['checks'][key]}"
        )
    assert rep_lb["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0
    # Every C1 overhang region must be strictly the accepted OH3 horizontal NEMA bore cylinders.
    c1_types = {r["type"] for r in rep_lb["checks"]["c1"]["regions"]}
    assert c1_types <= {"CYLINDER"}, f"unexpected C1 overhang types: {c1_types}"


def test_demo_returns_valid_assembly_piece() -> None:
    """StepperMotorMount.demo() returns a viewer-ready piece list."""
    pieces = StepperMotorMount.demo(profile="fdm_standard")
    assert len(pieces) == 1
    solid, name, color = pieces[0]
    assert isinstance(solid, Solid) and solid.solid_count == 1
    assert name == "StepperMotorMount"
    assert isinstance(color, str) and color


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"motor_size": "NEMA34"},
        {"mount_style": "cage"},
        {"thickness": 1.5},
        {"thickness": 0.0},
        {"thickness": -4.0},
        {"thickness": float("nan")},
        {"thickness": float("inf")},
        {"thickness": True},
        {"slotted_mount": 1},
        {"gussets": "yes"},
    ],
)
def test_invalid_parameters_raise_value_error(bad_kwargs: dict) -> None:
    """Invalid NEMA sizes, styles, thicknesses, and non-bool flags raise ValueError."""
    with pytest.raises(ValueError):
        StepperMotorMount(profile="fdm_standard", **bad_kwargs)
