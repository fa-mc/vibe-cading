# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.bearings.PillowBlockMount``."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.bearings import PillowBlockMount
from vibe_cading.mechanical.screws.metric import MetricMachineScrew
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing bearings subpackage and instantiating PillowBlockMount loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.bearings import "
        "Bearing, PillowBlockMount, MR85_ID, MR85_OD, MR85_W; "
        "assert (MR85_ID, MR85_OD, MR85_W) == (5.0, 8.0, 2.5); "
        "m = PillowBlockMount(); "
        "assert m.bearing_code == '608'; "
        "assert m.mount_style == 'pillow'; "
        "assert m.bolt_size == 'M4'; "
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


def test_default_construction_protocols_and_assembly_explosion() -> None:
    """Zero-arg PillowBlockMount() satisfies PartProtocol + AssemblyProtocol with clean explosion."""
    m = PillowBlockMount(profile="fdm_standard")
    assert isinstance(m, PartProtocol)
    assert isinstance(m, AssemblyProtocol)

    asm = m.to_assembly()
    assert isinstance(asm, Assembly)
    assert [p.name for p in asm.parts] == ["Housing", "Bearing"]
    assert asm.parts[0].explosion_vector == (0.0, 0.0, 0.0)
    assert asm.parts[1].explosion_vector == (0.0, 1.0, 0.0)

    pieces = m.assembly_pieces()
    assert len(pieces) == 2
    assert [name for _, name, _ in pieces] == ["Housing", "Bearing"]

    # Compound .solid carries both un-fused bodies.
    assert m.solid.solid_count == 2
    assert m.housing_solid.solid_count == 1
    assert m.bearing_solid.solid_count == 1

    # Exploding moves Bearing outward along +Y without moving Housing.
    exploded = asm.explode(12.0)
    h0_bb = asm.parts[0].solid.bounding_box()
    h1_bb = exploded.parts[0].solid.bounding_box()
    b0_bb = asm.parts[1].solid.bounding_box()
    b1_bb = exploded.parts[1].solid.bounding_box()
    assert abs(h1_bb.ymin - h0_bb.ymin) < 1e-6
    assert abs((b1_bb.ymin - b0_bb.ymin) - 12.0) < 1e-4

    # Flange style explodes Bearing upward along +Z.
    flange = PillowBlockMount(mount_style="flange", profile="fdm_standard")
    f_asm = flange.to_assembly()
    assert f_asm.parts[1].explosion_vector == (0.0, 0.0, 1.0)
    f_exp = f_asm.explode(10.0)
    assert abs(
        (f_exp.parts[1].solid.bounding_box().zmin - f_asm.parts[1].solid.bounding_box().zmin)
        - 10.0
    ) < 1e-4


@pytest.mark.parametrize("bearing_code", ["608", "625", "MR85", "6000"])
@pytest.mark.parametrize("mount_style", ["pillow", "flange"])
@pytest.mark.parametrize("bolt_size", ["M3", "M4", "M5"])
def test_all_variants_zero_interference_with_positive_controls(
    bearing_code: str,
    mount_style: str,
    bolt_size: str,
) -> None:
    """Every 4x2x3 variant builds valid solids with 0 seated interference and positive controls."""
    m = PillowBlockMount(
        bearing_code=bearing_code,  # type: ignore[arg-type]
        mount_style=mount_style,  # type: ignore[arg-type]
        bolt_size=bolt_size,  # type: ignore[arg-type]
        profile="fdm_standard",
    )
    housing = m.housing_solid
    bearing = m.bearing_solid

    assert housing.solid_count == 1
    assert bearing.solid_count == 1
    assert is_valid_solid(housing)
    assert is_valid_solid(bearing)

    # Flat mounting bottom sits on Z = 0.
    bb = housing.bounding_box()
    assert abs(bb.zmin) < 1e-4

    # Seated assembly: strictly zero interference (< 1e-4 mm^3).
    seated_iv = housing.intersect(bearing).volume
    assert seated_iv < 1e-4, (
        f"Unexpected interference on ({bearing_code}, {mount_style}, {bolt_size}): "
        f"{seated_iv:.6f} mm^3"
    )

    # Positive control 1 (radial): shifting bearing sideways by +0.5 mm hits pocket wall.
    radial_iv = housing.intersect(bearing.translate((0.5, 0.0, 0.0))).volume
    assert radial_iv > 1e-2, (
        f"Radial positive control failed on ({bearing_code}, {mount_style}, {bolt_size}): "
        f"{radial_iv:.6f} mm^3"
    )

    # Positive control 2 (axial stop): pushing bearing 0.5 mm deeper into housing hits retention lip.
    stop_shift = (0.0, -0.5, 0.0) if mount_style == "pillow" else (0.0, 0.0, -0.5)
    stop_iv = housing.intersect(bearing.translate(stop_shift)).volume
    assert stop_iv > 1e-2, (
        f"Axial retention-stop positive control failed on ({bearing_code}, {mount_style}, "
        f"{bolt_size}): {stop_iv:.6f} mm^3"
    )


@pytest.mark.parametrize("bearing_code", ["608", "625", "MR85", "6000"])
def test_pillow_shaft_bore_stop_lip_and_mounting_slots(bearing_code: str) -> None:
    """B-Rep ray probes verify outer-race shoulder, inner-race clearance, and mounting slots on pillow."""
    m = PillowBlockMount(bearing_code=bearing_code, mount_style="pillow", profile="fdm_standard")
    probe = SolidProbe(m.housing_solid)
    z_c = m.shaft_height
    y_span = m.base_depth + 4.0
    r_id = m.bearing.inner_diameter / 2.0
    r_od = m.bearing.outer_diameter / 2.0

    # 1. Shaft centerline AND inner-race radius are completely open through the rear lip.
    assert probe.ray_intervals((0.0, -y_span, z_c), (0.0, 1.0, 0.0), 0.0, 2.0 * y_span) == []
    r_inner_race = r_id + 0.35 * (r_od - r_id)
    assert probe.ray_intervals((r_inner_race, -y_span, z_c), (0.0, 1.0, 0.0), 0.0, 2.0 * y_span) == []

    # 2. Retention shoulder at outer-race radius blocks axial pass-through (positive control).
    r_outer_race = r_od - 0.3
    shoulder_ivs = probe.ray_intervals(
        (r_outer_race, -y_span, z_c), (0.0, 1.0, 0.0), 0.0, 2.0 * y_span
    )
    assert len(shoulder_ivs) == 1
    assert (shoulder_ivs[0][1] - shoulder_ivs[0][0]) == pytest.approx(m.lip_thickness, abs=0.05)

    # 3. Mounting slots on ±X pierce completely through the base foot (and solid positive control).
    for sign in (-1.0, 1.0):
        bx = sign * m.bolt_x
        assert probe.ray_intervals((bx, 0.0, -1.0), (0.0, 0.0, 1.0), 0.0, m.base_thickness + 2.0) == []
        # Slot travel 0.8 mm off-center along X is also open.
        assert probe.ray_intervals(
            (bx + 0.8, 0.0, -1.0), (0.0, 0.0, 1.0), 0.0, m.base_thickness + 2.0
        ) == []
        # Positive control: solid base foot just outboard of the slot near outer edge.
        x_solid = sign * (m.base_length / 2.0 - 1.5)
        assert probe.contains((x_solid, 0.0, m.base_thickness / 2.0))


@pytest.mark.parametrize("bearing_code", ["608", "625", "MR85", "6000"])
def test_flange_shaft_bore_stop_lip_and_bolt_holes(bearing_code: str) -> None:
    """B-Rep ray probes verify outer-race shoulder, inner-race clearance, and ear holes on flange."""
    m = PillowBlockMount(bearing_code=bearing_code, mount_style="flange", profile="fdm_standard")
    probe = SolidProbe(m.housing_solid)
    z_top = m.housing_height + 4.0
    r_id = m.bearing.inner_diameter / 2.0
    r_od = m.bearing.outer_diameter / 2.0

    # 1. Shaft axis AND inner-race radius are completely clear through bottom lip.
    assert probe.ray_intervals((0.0, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, z_top) == []
    r_inner_race = r_id + 0.35 * (r_od - r_id)
    assert probe.ray_intervals((r_inner_race, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, z_top) == []

    # 2. Retention shoulder at outer-race radius blocks Z pass-through cleanly.
    r_outer_race = r_od - 0.3
    shoulder_ivs = probe.ray_intervals((r_outer_race, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, z_top)
    assert len(shoulder_ivs) == 1
    assert (shoulder_ivs[0][1] - shoulder_ivs[0][0]) == pytest.approx(m.lip_thickness, abs=0.05)

    # 3. Symmetric bolt holes on ±X ears clear completely through flange plate.
    for sign in (-1.0, 1.0):
        bx = sign * m.bolt_x
        assert probe.ray_intervals(
            (bx, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, m.base_thickness + 4.0
        ) == []
        # Positive control: solid ear outboard of the hole.
        assert probe.contains((sign * (m.base_length / 2.0 - 1.5), 0.0, m.base_thickness / 2.0))


@pytest.mark.parametrize("bearing_code", ["608", "625", "MR85", "6000"])
@pytest.mark.parametrize("mount_style", ["pillow", "flange"])
@pytest.mark.parametrize("profile_name", ["cnc", "fdm_standard", "petg"])
def test_rotating_shaft_and_inner_race_clear_retention_lip(
    bearing_code: str,
    mount_style: str,
    profile_name: str,
) -> None:
    """Offset rotating shaft and pushed inner race never touch the retention lip; outer race stops."""
    import build123d as bd

    m = PillowBlockMount(
        bearing_code=bearing_code,  # type: ignore[arg-type]
        mount_style=mount_style,  # type: ignore[arg-type]
        profile=profile_name,
    )
    housing = m.housing_solid
    r_id = m.bearing.inner_diameter / 2.0
    r_od = m.bearing.outer_diameter / 2.0
    w_brg = m.bearing.thickness

    def _pose(local_solid: Solid) -> Solid:
        if mount_style == "pillow":
            y_stop = -m.boss_depth / 2.0 + m.lip_thickness
            return local_solid.rotate("X", -90.0).translate((0.0, y_stop, m.shaft_height))
        return local_solid.translate((0.0, 0.0, m.lip_thickness))

    # 1. Rotating shaft offset 0.50 mm radially clears the housing completely across all profiles.
    shaft_len = m.boss_depth + 10.0
    shaft_local = Solid.from_native(
        bd.Pos(0.0, 0.0, -m.lip_thickness - 5.0)
        * bd.Cylinder(
            radius=r_id,
            height=shaft_len,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
    )
    assert housing.intersect(_pose(shaft_local).translate((0.50, 0.0, 0.0))).volume < 1e-4

    # Positive control: offsetting the shaft past the lip bore wall causes real interference.
    far_offset = (m.lip_bore_radius - r_id) + 0.50
    assert housing.intersect(_pose(shaft_local).translate((far_offset, 0.0, 0.0))).volume > 1e-2

    # 2. Inner-race ring (inner 35% of radial section) pushed 0.10 mm into stop has 0 contact.
    r_inner_band = r_id + 0.35 * (r_od - r_id)
    with bd.BuildPart() as bp_ir:
        with bd.BuildSketch(bd.Plane.XY):
            bd.Circle(r_inner_band)
            bd.Circle(r_id, mode=bd.Mode.SUBTRACT)
        bd.extrude(amount=w_brg)
    inner_race_pushed = _pose(Solid.from_native(bp_ir).translate((0.0, 0.0, -0.10)))
    assert housing.intersect(inner_race_pushed).volume < 1e-4

    # Positive control: outer-race ring pushed 0.10 mm into stop hits the outer-race shoulder.
    r_outer_band = r_od - 0.35
    with bd.BuildPart() as bp_or:
        with bd.BuildSketch(bd.Plane.XY):
            bd.Circle(r_od)
            bd.Circle(r_outer_band, mode=bd.Mode.SUBTRACT)
        bd.extrude(amount=w_brg)
    outer_race_pushed = _pose(Solid.from_native(bp_or).translate((0.0, 0.0, -0.10)))
    assert housing.intersect(outer_race_pushed).volume > 1e-2


@pytest.mark.parametrize("bearing_code", ["608", "625", "MR85", "6000"])
@pytest.mark.parametrize("mount_style", ["pillow", "flange"])
@pytest.mark.parametrize("bolt_size", ["M3", "M4", "M5"])
def test_socket_head_bolts_seat_without_housing_clash(
    bearing_code: str,
    mount_style: str,
    bolt_size: str,
) -> None:
    """ISO socket-head bolts seated on the mounting deck clear the boss/web across all 4x2x3 variants."""
    m = PillowBlockMount(
        bearing_code=bearing_code,  # type: ignore[arg-type]
        mount_style=mount_style,  # type: ignore[arg-type]
        bolt_size=bolt_size,  # type: ignore[arg-type]
        profile="fdm_standard",
    )
    screw = MetricMachineScrew.from_size(bolt_size, length=12.0, head_type="socket").solid
    offsets = (
        (-0.5 * m.slot_travel, 0.0, 0.5 * m.slot_travel)
        if mount_style == "pillow"
        else (0.0,)
    )
    for sign in (-1.0, 1.0):
        for dx in offsets:
            posed = screw.translate((sign * m.bolt_x + dx, 0.0, m.base_thickness))
            iv = m.housing_solid.intersect(posed).volume
            assert iv < 1e-4, (
                f"Bolt clash on ({bearing_code}, {mount_style}, {bolt_size}) at "
                f"x={sign * m.bolt_x + dx:.2f}: {iv:.4f} mm^3"
            )


def test_shaft_height_variants_and_cli_numeric_bearing_code() -> None:
    """Low/tall shaft heights work without deck nick; flange ignores height; CLI int code works."""
    low = PillowBlockMount(bearing_code="608", shaft_height=14.6, bolt_size="M5", profile="fdm_standard")
    high = PillowBlockMount(bearing_code="608", shaft_height=36.0, profile="fdm_standard")
    assert low.housing_solid.solid_count == 1
    assert high.housing_solid.solid_count == 1
    assert low.housing_solid.intersect(low.bearing_solid).volume < 1e-4
    assert high.housing_solid.intersect(high.bearing_solid).volume < 1e-4
    assert high.housing_solid.bounding_box().zmax > low.housing_solid.bounding_box().zmax + 20.0

    # At low shaft_height with a wider M5 base foot, the entry chamfer must not nick the front deck.
    low_probe = SolidProbe(low.housing_solid)
    y_deck_front = low.boss_depth / 2.0 + 0.5
    deck_ivs = low_probe.ray_intervals((0.0, y_deck_front, -1.0), (0.0, 0.0, 1.0), 0.0, low.base_thickness + 2.0)
    assert len(deck_ivs) == 1
    assert (deck_ivs[0][1] - deck_ivs[0][0]) == pytest.approx(low.base_thickness, abs=1e-3)

    # Flange ignores shaft_height geometrically while accepting valid positive floats.
    f1 = PillowBlockMount(mount_style="flange", shaft_height=10.0, profile="fdm_standard")
    f2 = PillowBlockMount(mount_style="flange", shaft_height=45.0, profile="fdm_standard")
    assert f1.housing_solid.volume == pytest.approx(f2.housing_solid.volume, rel=1e-6)

    # CLI --params auto-cast (int 6000) normalizes to "6000".
    m_int = PillowBlockMount(bearing_code=6000, profile="fdm_standard")  # type: ignore[arg-type]
    assert m_int.bearing_code == "6000"
    assert m_int.bearing.outer_diameter == pytest.approx(26.0)


@pytest.mark.parametrize("profile_name", ["cnc", "fdm_standard", "petg"])
def test_profile_sensitivity_and_zero_interference(profile_name: str) -> None:
    """Pocket radius follows press.radial while mounting bolt pitch stays profile-invariant."""
    m = PillowBlockMount(bearing_code="608", profile=profile_name)
    assert m.housing_solid.intersect(m.bearing_solid).volume < 1e-4

    m_cnc = PillowBlockMount(bearing_code="608", profile="cnc")
    m_fdm = PillowBlockMount(bearing_code="608", profile="fdm_standard")
    m_petg = PillowBlockMount(bearing_code="608", profile="petg")
    assert m_petg.pocket_radius > m_fdm.pocket_radius > m_cnc.pocket_radius
    # Drop-in mounting pitch stays identical across CNC and FDM profiles (default & low shaft_height).
    assert m_cnc.bolt_pitch == pytest.approx(m_fdm.bolt_pitch, abs=1e-9)
    assert m_cnc.bolt_pitch == pytest.approx(m_petg.bolt_pitch, abs=1e-9)
    low_cnc = PillowBlockMount(bearing_code="MR85", shaft_height=7.5, profile="cnc")
    low_petg = PillowBlockMount(bearing_code="MR85", shaft_height=7.5, profile="petg")
    assert low_cnc.bolt_pitch == pytest.approx(low_petg.bolt_pitch, abs=1e-9)


def test_dfam_printability_pillow_and_flange() -> None:
    """Flange passes all DFAM checks cleanly; pillow passes C2/C3/C3b/C4/C5 with 0 planar ceilings."""
    for code in ("608", "6000"):
        flange = PillowBlockMount(bearing_code=code, mount_style="flange", profile="fdm_standard")  # type: ignore[arg-type]
        rep_f = run_dfam_check(flange.housing_solid)
        assert rep_f["ok"], f"flange {code} failed DFAM: {rep_f['checks']}"
        assert rep_f["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0

        pillow = PillowBlockMount(bearing_code=code, mount_style="pillow", profile="fdm_standard")  # type: ignore[arg-type]
        rep_p = run_dfam_check(pillow.housing_solid)
        for key in ("topology", "c2", "c3", "c3b", "c4", "c5"):
            assert rep_p["checks"][key]["ok"], f"pillow {code} failed DFAM {key}: {rep_p['checks'][key]}"
        assert rep_p["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0
        # Every C1 overhang region must be strictly the accepted OH3 horizontal bore / chamfer.
        c1_types = {r["type"] for r in rep_p["checks"]["c1"]["regions"]}
        assert c1_types <= {"CYLINDER", "CONE"}, f"unexpected C1 overhang types: {c1_types}"


def test_demo_returns_two_valid_pieces() -> None:
    """PillowBlockMount.demo() returns ordered Housing and Bearing pieces."""
    pieces = PillowBlockMount.demo(profile="fdm_standard")
    assert len(pieces) == 2
    assert [name for _, name, _ in pieces] == ["Housing", "Bearing"]
    for s, _, color in pieces:
        assert isinstance(s, Solid) and s.solid_count == 1
        assert isinstance(color, str) and color


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"bearing_code": "6201"},
        {"bearing_code": True},
        {"bearing_code": 608.0},
        {"mount_style": "vertical"},
        {"bolt_size": "M6"},
        {"shaft_height": 0.0},
        {"shaft_height": -10.0},
        {"shaft_height": float("nan")},
        {"shaft_height": float("inf")},
        {"shaft_height": True},
        {"mount_style": "flange", "shaft_height": -5.0},
        {"mount_style": "flange", "shaft_height": 0.0},
        {"bearing_code": "608", "mount_style": "pillow", "shaft_height": 12.0},
        {"bearing_code": "6000", "mount_style": "pillow", "shaft_height": 15.0},
        {"bearing_code": "MR85", "mount_style": "pillow", "shaft_height": 6.0},
    ],
)
def test_invalid_parameters_raise_value_error(bad_kwargs: dict) -> None:
    """Invalid bearing codes, mount styles, bolt sizes, and shaft heights raise ValueError."""
    with pytest.raises(ValueError):
        PillowBlockMount(profile="fdm_standard", **bad_kwargs)
