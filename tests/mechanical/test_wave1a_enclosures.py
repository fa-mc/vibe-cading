# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for Wave 1A enclosures: ElectronicsEnclosure & GridfinityBin."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.enclosures import ElectronicsEnclosure, GridfinityBin
from vibe_cading.print_settings import FitGrade, ToleranceProfile, get_profile
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import (
    check_bridges,
    check_floating_islands,
    check_overhangs,
    check_small_holes,
)
from vibe_cading.tools.structural_check import check_cantilever_strain

_REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Lazy import / backend isolation / protocol conformance
# ---------------------------------------------------------------------------


def test_lazy_imports_and_init_load_zero_cad_kernels():
    """Importing and instantiating both Wave 1A classes loads zero CAD kernels."""
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    probe = (
        "import sys; "
        "import vibe_cading.mechanical; "
        "from vibe_cading.mechanical.enclosures import ElectronicsEnclosure, GridfinityBin; "
        "e = ElectronicsEnclosure(); "
        "g = GridfinityBin(); "
        "assert not hasattr(vibe_cading.mechanical, 'ElectronicsEnclosure'); "
        "assert not hasattr(vibe_cading.mechanical, 'GridfinityBin'); "
        "leaked = sorted(m for m in sys.modules if m == 'cadquery' or m.startswith('cadquery.') "
        "or m == 'build123d' or m.startswith('build123d.') or m == 'OCP' or m.startswith('OCP.')); "
        "assert not leaked, f'leaked kernels: {leaked}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_protocols_and_zero_required_args():
    """Both models instantiate with zero args and satisfy their protocols."""
    enc = ElectronicsEnclosure()
    assert isinstance(enc, PartProtocol)
    assert isinstance(enc, AssemblyProtocol)
    asm = enc.to_assembly()
    assert isinstance(asm, Assembly)
    pieces = enc.assembly_pieces()
    assert len(pieces) == 2
    assert [name for _, name, _ in pieces] == ["Box Base", "Lid"]
    assert [p.material_role for p in asm.parts] == ["structural", "structural"]
    assert asm.parts[1].explosion_vector == (0.0, 0.0, 1.5)
    assert isinstance(enc.solid, Solid) and enc.solid.solid_count == 2

    slide = ElectronicsEnclosure(lid_style="sliding")
    assert slide.to_assembly().parts[1].explosion_vector == (1.5, 0.0, 0.0)

    gb = GridfinityBin()
    assert isinstance(gb, PartProtocol)
    assert not isinstance(gb, AssemblyProtocol)
    assert isinstance(gb.solid, Solid) and gb.solid.solid_count == 1


def test_demo_classmethods_return_valid_assembly_pieces():
    for cls in (ElectronicsEnclosure, GridfinityBin):
        pieces = cls.demo()
        assert len(pieces) >= 1
        for solid, name, color in pieces:
            assert isinstance(solid, Solid) and not solid.is_empty
            assert isinstance(name, str) and name.strip()
            assert isinstance(color, (str, tuple))


# ---------------------------------------------------------------------------
# ElectronicsEnclosure geometry, interference, kinematics, features & DfAM
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lid_style", ["snap_fit", "screw_m3", "sliding"])
@pytest.mark.parametrize("ventilation", ["none", "hex", "slots"])
def test_enclosure_variants_single_solid_valid_and_zero_overlap(lid_style, ventilation):
    enc = ElectronicsEnclosure(
        lid_style=lid_style,
        ventilation=ventilation,
        pcb_mount=True,
        keyhole_mounts=(ventilation == "slots"),
        profile="fdm_standard",
    )
    base = enc.base_solid
    lid = enc.lid_solid
    assert base.solid_count == 1 and is_valid_solid(base)
    assert lid.solid_count == 1 and is_valid_solid(lid)

    bb = enc.solid.bounding_box()
    assert bb.xlen == pytest.approx(enc.length, abs=0.05)
    assert bb.ylen == pytest.approx(enc.width, abs=0.05)
    assert bb.zmin == pytest.approx(0.0, abs=0.02)
    assert bb.zmax == pytest.approx(enc.height, abs=0.05)

    overlap = base.intersect(lid)
    vol = 0.0 if overlap.is_empty else overlap.volume
    assert vol < 1e-4, f"Seated overlap {vol:.6f} mm3 for {lid_style}/{ventilation}"


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "resin_precise", "cnc"])
@pytest.mark.parametrize("lid_style", ["snap_fit", "screw_m3", "sliding"])
def test_enclosure_zero_overlap_across_all_profiles(profile_name, lid_style):
    enc = ElectronicsEnclosure(
        lid_style=lid_style,
        ventilation="none",
        pcb_mount=True,
        profile=profile_name,
    )
    overlap = enc.base_solid.intersect(enc.lid_solid)
    vol = 0.0 if overlap.is_empty else overlap.volume
    assert vol < 1e-4, f"{profile_name}/{lid_style} overlap {vol:.6f} mm3"


def test_enclosure_snap_fit_kinematic_retention():
    """Positive control: 0 overlap when seated, > 0 retention interference on +Z pull."""
    enc = ElectronicsEnclosure(lid_style="snap_fit", ventilation="none", profile="fdm_standard")
    seated = enc.base_solid.intersect(enc.lid_solid)
    assert (0.0 if seated.is_empty else seated.volume) < 1e-4

    # Lifting along +Z forces the male barb into the female catch wall.
    for dz in (0.5, 1.0, 2.0):
        lifted = enc.base_solid.intersect(enc.lid_solid.translate((0.0, 0.0, dz)))
        assert not lifted.is_empty and lifted.volume > 1.0, (
            f"Expected positive snap-fit retention at dz={dz} mm"
        )


def test_enclosure_sliding_kinematic_retention_and_release():
    """Positive control: 0 seated overlap, > 0 on +Z lift, 0 along +X slide-out path."""
    enc = ElectronicsEnclosure(lid_style="sliding", ventilation="none", profile="fdm_standard")
    seated = enc.base_solid.intersect(enc.lid_solid)
    assert (0.0 if seated.is_empty else seated.volume) < 1e-4

    # Lifting along +Z collides with all 3 45-deg dovetail rails.
    lifted = enc.base_solid.intersect(enc.lid_solid.translate((0.0, 0.0, 0.5)))
    assert not lifted.is_empty and lifted.volume > 10.0

    # Sliding out along +X clears cleanly along the entire travel path.
    for dx in (5.0, 20.0, 50.0):
        pulled = enc.base_solid.intersect(enc.lid_solid.translate((dx, 0.0, 0.0)))
        vol = 0.0 if pulled.is_empty else pulled.volume
        assert vol < 1e-4, f"Sliding lid bound at dx={dx} mm (vol={vol:.6f})"


def test_enclosure_feature_positive_controls():
    """Falsifiable probes verifying PCB standoffs, ventilation, keyholes, and M3 bosses."""
    # 1. PCB standoffs add material at pcb_positions with open pilot bores.
    no_pcb = ElectronicsEnclosure(lid_style="snap_fit", ventilation="none", pcb_mount=False)
    with_pcb = ElectronicsEnclosure(lid_style="snap_fit", ventilation="none", pcb_mount=True)
    assert with_pcb.base_solid.volume > no_pcb.base_solid.volume + 50.0
    probe_pcb = SolidProbe(with_pcb.base_solid)
    z_mid_post = with_pcb.floor_z + with_pcb._standoff_h * 0.5
    for px, py in with_pcb.pcb_positions:
        assert not probe_pcb.contains((px, py, z_mid_post)), "Standoff pilot bore missing"
        assert probe_pcb.contains((px + 2.0, py, z_mid_post)), "Standoff wall missing"

    # 2. Ventilation slots & hex actually perforate both +/-Y walls.
    for vent in ("slots", "hex"):
        vented = ElectronicsEnclosure(lid_style="snap_fit", ventilation=vent, pcb_mount=True)
        assert vented.base_solid.volume < with_pcb.base_solid.volume - 20.0
        probe_v = SolidProbe(vented.base_solid)
        # Ray along Y through center of the vent window must find open gaps through both walls.
        gaps = probe_v.ray_gaps(
            (0.0, 0.0, vented._vent_z_center),
            (0.0, 1.0, 0.0),
            -vented.width / 2.0 - 1.0,
            vented.width / 2.0 + 1.0,
        )
        # Either center ray hits a hole directly (1 continuous gap across box) or check neighbor X.
        found_through_open = any(a < -vented.width / 2.0 and b > vented.width / 2.0 for a, b in gaps)
        if not found_through_open:
            for dx in (-3.0, -1.5, 1.5, 3.0):
                g2 = probe_v.ray_gaps(
                    (dx, 0.0, vented._vent_z_center),
                    (0.0, 1.0, 0.0),
                    -vented.width / 2.0 - 1.0,
                    vented.width / 2.0 + 1.0,
                )
                if any(a < -vented.width / 2.0 and b > vented.width / 2.0 for a, b in g2):
                    found_through_open = True
                    break
        assert found_through_open, f"ventilation={vent!r} did not perforate +/-Y walls"

    # 3. Keyhole mounts cut through-slots in the bottom floor.
    kh_enc = ElectronicsEnclosure(
        lid_style="snap_fit", ventilation="none", pcb_mount=True, keyhole_mounts=True
    )
    assert kh_enc.base_solid.volume < with_pcb.base_solid.volume - 50.0
    probe_kh = SolidProbe(kh_enc.base_solid)
    for sx in (-1.0, 1.0):
        kx = sx * kh_enc._keyhole_x
        assert not probe_kh.contains((kx, -3.0, kh_enc.floor_z / 2.0)), "Keyhole head opening missing"
        assert not probe_kh.contains((kx, 3.0, kh_enc.floor_z / 2.0)), "Keyhole slot opening missing"

    # 4. screw_m3 has blind M3 heat-set insert pockets in base + counterbored through-holes in lid.
    m3 = ElectronicsEnclosure(lid_style="screw_m3", ventilation="none", profile="fdm_standard")
    probe_m3_base = SolidProbe(m3.base_solid)
    probe_m3_lid = SolidProbe(m3.lid_solid)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx, by = sx * m3._boss_x, sy * m3._boss_y
            # Inside insert cavity (2 mm below boss top) -> void; below insert floor -> solid.
            assert not probe_m3_base.contains((bx, by, m3.base_top_z - 2.0))
            assert probe_m3_base.contains((bx, by, m3.base_top_z - 6.5))
            # Lid: shaft centerline is open all the way through; counterbore annulus at r=2.3 mm
            # is open near top (height - 1.0) and solid below counterbore floor (lid_z0 + 0.5).
            assert not probe_m3_lid.contains((bx, by, m3.lid_z0 + 0.5))
            assert not probe_m3_lid.contains((bx + 2.3, by, m3.height - 1.0))
            assert probe_m3_lid.contains((bx + 2.3, by, m3.lid_z0 + 0.5))


@pytest.mark.parametrize("lid_style", ["snap_fit", "screw_m3", "sliding"])
def test_enclosure_print_dfam_and_snap_strain(lid_style):
    """All 3 lid styles pass c1/c2/c3b/c5 support-free DfAM including default slots & hex."""
    enc_none = ElectronicsEnclosure(lid_style=lid_style, ventilation="none", profile="fdm_standard")
    for label, solid in (("base", enc_none.base_solid), ("lid_print", enc_none.lid_print_solid())):
        c1 = check_overhangs(solid)
        c2 = check_bridges(solid)
        c3b = check_small_holes(solid)
        c5 = check_floating_islands(solid)
        assert c1["ok"] and c1["non_bridge_area_mm2"] == 0.0, f"{lid_style} {label} c1: {c1}"
        assert c2["ok"], f"{lid_style} {label} c2: {c2}"
        assert c3b["ok"], f"{lid_style} {label} c3b: {c3b}"
        assert c5["ok"], f"{lid_style} {label} c5: {c5}"

    # Default ventilation="slots" must be support-free (flat horizontal bridge tops, zero C1 arcs).
    enc_slots = ElectronicsEnclosure(lid_style=lid_style, ventilation="slots", profile="fdm_standard")
    c1_slots = check_overhangs(enc_slots.base_solid)
    c2_slots = check_bridges(enc_slots.base_solid)
    assert c1_slots["ok"] and c1_slots["non_bridge_area_mm2"] == 0.0, f"{lid_style} slots c1: {c1_slots}"
    assert c2_slots["ok"], f"{lid_style} slots c2: {c2_slots}"

    if lid_style == "snap_fit":
        hex_enc = ElectronicsEnclosure(
            lid_style="snap_fit", ventilation="hex", profile="fdm_standard"
        )
        c1_hex = check_overhangs(hex_enc.base_solid)
        c2_hex = check_bridges(hex_enc.base_solid)
        assert c1_hex["ok"] and c1_hex["non_bridge_area_mm2"] == 0.0, c1_hex
        assert c2_hex["ok"], c2_hex

        # Verify SC3 bending strain (true +Z print arm_axis) meets SF >= 2.0 at default
        # height=35 mm and near-minimum valid height=22 mm.
        for h_val in (35.0, 22.0):
            e_h = ElectronicsEnclosure(
                height=h_val, lid_style="snap_fit", ventilation="none", profile="fdm_standard"
            )
            st3 = check_cantilever_strain(
                length_mm=e_h._snap_length,
                thickness_mm=1.35,
                deflection_mm=e_h._snap_hook_depth,
                width_mm=e_h._snap_width,
                profile="uniform",
                arm_axis=(0.0, 0.0, 1.0),
                eps_allow=0.015,
                safety_factor=2.0,
            )
            assert st3["strain_ok"] and st3["effective_safety_factor"] >= 2.0 - 1e-3, (
                f"height={h_val} exceeded PLA SF>=2.0 strain limit: {st3}"
            )


def test_enclosure_compact_screw_m3_keyhole_no_boss_gouge():
    """Compact screw_m3 + keyhole_mounts either rejects overlap or keeps bosses pristine."""
    for l_val, w_val in ((38.0, 26.0), (40.0, 28.0)):
        with pytest.raises(ValueError, match="corner bosses"):
            ElectronicsEnclosure(
                length=l_val,
                width=w_val,
                height=30.0,
                lid_style="screw_m3",
                ventilation="none",
                pcb_mount=False,
                keyhole_mounts=True,
                profile="fdm_standard",
            )

    # Valid compact screw_m3 + keyhole_mounts passes c2 with zero cantilever boss gouge.
    valid_kh = ElectronicsEnclosure(
        length=56.0,
        width=44.0,
        height=30.0,
        lid_style="screw_m3",
        ventilation="none",
        pcb_mount=False,
        keyhole_mounts=True,
        profile="fdm_standard",
    )
    assert valid_kh.base_solid.solid_count == 1 and is_valid_solid(valid_kh.base_solid)
    c2 = check_bridges(valid_kh.base_solid)
    assert c2["ok"], f"Unexpected boss cantilever ceiling: {c2}"


@pytest.mark.parametrize("width", [202.0, 220.0])
@pytest.mark.parametrize("ventilation", ["slots", "hex"])
def test_enclosure_wide_side_wall_ventilation_pierces_both_walls(width, ventilation):
    """Wide enclosures (width >= 200 mm) perforate both +/-Y walls cleanly with no blind pockets."""
    enc = ElectronicsEnclosure(
        length=120.0,
        width=width,
        height=35.0,
        lid_style="snap_fit",
        ventilation=ventilation,
        pcb_mount=False,
        profile="fdm_standard",
    )
    base = enc.base_solid
    assert base.solid_count == 1 and is_valid_solid(base)
    probe = SolidProbe(base)
    half_y = width / 2.0
    # Verify a single ray along Y pierces cleanly all the way across both -Y and +Y walls.
    pierced_both = False
    for dx in (0.0, -2.5, 2.5, -1.5, 1.5):
        gaps = probe.ray_gaps(
            (dx, 0.0, enc._vent_z_center),
            (0.0, 1.0, 0.0),
            -half_y - 1.0,
            half_y + 1.0,
        )
        if any(a < -half_y and b > half_y for a, b in gaps):
            pierced_both = True
            break
    assert pierced_both, f"width={width} ventilation={ventilation!r} failed to pierce both +/-Y walls"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lid_style": "magnetic"},
        {"ventilation": "mesh"},
        {"wall_thickness": 0.8},
        {"length": -10.0},
        {"width": float("nan")},
        {"height": True},
        {"pcb_mount": "yes"},
        {"keyhole_mounts": 1},
        {"length": 15.0, "width": 15.0},
        {"height": 10.0, "lid_style": "snap_fit"},
        {"height": 18.0, "lid_style": "snap_fit", "ventilation": "none", "pcb_mount": False},
        {"height": 20.0, "lid_style": "snap_fit", "ventilation": "none", "pcb_mount": False},
        {"height": 10.0, "lid_style": "screw_m3"},
        {"height": 10.0, "lid_style": "sliding"},
        {"length": 20.0, "width": 20.0, "lid_style": "screw_m3", "ventilation": "none", "pcb_mount": False},
        {"length": 25.0, "width": 25.0, "lid_style": "snap_fit", "ventilation": "none", "pcb_mount": True},
        {"length": 35.0, "width": 25.0, "lid_style": "snap_fit", "ventilation": "none", "pcb_mount": False, "keyhole_mounts": True},
        {"length": 35.0, "width": 35.0, "height": 18.0, "lid_style": "snap_fit", "ventilation": "hex", "pcb_mount": True},
    ],
)
def test_enclosure_invalid_parameters_raise_value_error(kwargs):
    with pytest.raises(ValueError):
        ElectronicsEnclosure(**kwargs)


# ---------------------------------------------------------------------------
# GridfinityBin geometry, stacking, features, DfAM & validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(units_x=2, units_y=1, height_units=3),
        dict(units_x=1, units_y=1, height_units=1, dividers_x=0, dividers_y=0),
        dict(units_x=1, units_y=1, height_units=2, dividers_x=1, dividers_y=1),
        dict(units_x=3, units_y=2, height_units=4, dividers_x=2, dividers_y=1),
        dict(units_x=2, units_y=2, height_units=3, stacking_lip=False, magnet_holes=False, finger_scoop=False, label_tab=False),
        dict(units_x=2, units_y=1, height_units=6, dividers_x=3, dividers_y=0, stacking_lip=True, magnet_holes=False, finger_scoop=True, label_tab=False),
        dict(units_x=1, units_y=2, height_units=3, dividers_x=0, dividers_y=2, stacking_lip=False, magnet_holes=True, finger_scoop=False, label_tab=True),
    ],
)
def test_gridfinity_combinations_monolithic_and_accurate_dimensions(kwargs):
    gb = GridfinityBin(**kwargs)
    solid = gb.solid
    assert solid.solid_count == 1 and is_valid_solid(solid)

    bb = solid.bounding_box()
    expected_x = 42.0 * gb.units_x - 0.5
    expected_y = 42.0 * gb.units_y - 0.5
    assert bb.xlen == pytest.approx(expected_x, abs=0.05)
    assert bb.ylen == pytest.approx(expected_y, abs=0.05)
    assert bb.zmin == pytest.approx(0.0, abs=0.02)
    assert bb.zmax == pytest.approx(gb.total_height, abs=0.05)


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "resin_precise", "cnc"])
def test_gridfinity_stacking_clearance_and_lateral_retention(profile_name):
    """Stacked bins seat with 0 overlap at Z=body_height and resist lateral shift."""
    gb = GridfinityBin(
        units_x=2,
        units_y=1,
        height_units=3,
        dividers_x=1,
        stacking_lip=True,
        label_tab=True,
        finger_scoop=True,
        profile=profile_name,
    )
    upper_seated = gb.solid.translate((0.0, 0.0, gb.body_height))
    seated_ov = gb.solid.intersect(upper_seated)
    seated_vol = 0.0 if seated_ov.is_empty else seated_ov.volume
    assert seated_vol < 1e-4, f"Stacking overlap {seated_vol:.6f} mm3 under {profile_name}"

    # Lateral shift by 1.0 mm must collide with the stacking lip.
    upper_shifted = gb.solid.translate((1.0, 0.0, gb.body_height))
    lat_ov = gb.solid.intersect(upper_shifted)
    assert not lat_ov.is_empty and lat_ov.volume > 10.0


def test_gridfinity_feature_positive_controls():
    """Falsifiable probes for base feet, magnets, dividers, finger scoop, and label tab."""
    prof = get_profile("fdm_standard")

    # 1. Magnet pockets: 4 per cell at +/-13 mm pitch, exact DiscMagnet.d6x2 volume delta.
    no_mag = GridfinityBin(units_x=2, units_y=1, height_units=3, magnet_holes=False, profile=prof)
    with_mag = GridfinityBin(units_x=2, units_y=1, height_units=3, magnet_holes=True, profile=prof)
    r_mag = 3.0 + prof.slip.radial
    h_mag = 2.0 + prof.slip.axial
    expected_mag_vol = 8 * math.pi * (r_mag ** 2) * h_mag
    assert (no_mag.solid.volume - with_mag.solid.volume) == pytest.approx(expected_mag_vol, rel=0.02)

    probe = SolidProbe(with_mag.solid)
    for cx in (-21.0, 21.0):
        for sx in (-13.0, 13.0):
            for sy in (-13.0, 13.0):
                assert not probe.contains((cx + sx, sy, 1.0)), "Magnet pocket missing"
                assert probe.contains((cx + sx, sy, 4.0)), "Magnet pocket pierced floor"
        # Stepped 45-deg foot profile check: Z=0.05 sole is 35.6 mm (+/-17.8 mm),
        # so x=cx+19.5 is void at Z=0.05 but solid at Z=4.8.
        assert not probe.contains((cx + 19.5, 0.0, 0.1))
        assert probe.contains((cx + 19.5, 0.0, 5.0))

    # 2. Dividers: solid at X=0 in a 2x1 bin with dividers_x=1, open in compartment centers.
    div_bin = GridfinityBin(
        units_x=2, units_y=1, height_units=3, dividers_x=1, dividers_y=0,
        finger_scoop=False, label_tab=False,
    )
    probe_div = SolidProbe(div_bin.solid)
    assert probe_div.contains((0.0, 0.0, 12.0)), "X divider missing at X=0"
    assert not probe_div.contains((-20.0, 0.0, 12.0)), "Left compartment blocked"
    assert not probe_div.contains((20.0, 0.0, 12.0)), "Right compartment blocked"

    # 3. Finger scoop adds concave solid material at front (-Y) bottom floor corner.
    bare = GridfinityBin(
        units_x=2, units_y=1, height_units=3, finger_scoop=False, label_tab=False
    )
    scoop_only = GridfinityBin(
        units_x=2, units_y=1, height_units=3, finger_scoop=True, label_tab=False
    )
    assert scoop_only.solid.volume > bare.solid.volume + 500.0
    probe_sc = SolidProbe(scoop_only.solid)
    y_front_corner = -scoop_only.inner_y / 2.0 + 1.5
    assert probe_sc.contains((0.0, y_front_corner, scoop_only.floor_z + 1.5))
    assert not SolidProbe(bare.solid).contains((0.0, y_front_corner, bare.floor_z + 1.5))

    # 4. Label tab adds 45-deg angled shelf along rear (+Y) top wall.
    tab_only = GridfinityBin(
        units_x=2, units_y=1, height_units=3, finger_scoop=False, label_tab=True
    )
    assert tab_only.solid.volume > bare.solid.volume + 1000.0
    probe_tab = SolidProbe(tab_only.solid)
    y_tab_mid = tab_only.inner_y / 2.0 - 5.0
    assert probe_tab.contains((0.0, y_tab_mid, tab_only.body_height - 1.0))
    assert not SolidProbe(bare.solid).contains((0.0, y_tab_mid, bare.body_height - 1.0))


def test_gridfinity_default_passes_dfam():
    gb = GridfinityBin(units_x=2, units_y=1, height_units=3, profile="fdm_standard")
    c1 = check_overhangs(gb.solid)
    c2 = check_bridges(gb.solid)
    c3b = check_small_holes(gb.solid)
    c5 = check_floating_islands(gb.solid)
    assert c1["ok"] and c1["non_bridge_area_mm2"] == 0.0, c1
    assert c2["ok"], c2
    assert c3b["ok"], c3b
    assert c5["ok"], c5


@pytest.mark.parametrize("profile_name", ["resin_precise", "cnc", "fdm_standard"])
def test_gridfinity_1u_lip_ramp_stays_45_deg_under_tight_profiles(profile_name):
    """1U stacking-lip underside stays <= 45 deg even for low-clearance profiles."""
    gb = GridfinityBin(units_x=1, units_y=1, height_units=1, profile=profile_name)
    c1 = check_overhangs(gb.solid)
    assert c1["ok"] and c1["non_bridge_area_mm2"] == 0.0, f"{profile_name} 1U c1: {c1}"


def test_gridfinity_gravity_seated_stacking_under_loose_profile():
    """Gravity-seated upper bin (Z = body_height - clr_lip) clears dividers & label tab."""
    loose_fdm = ToleranceProfile(
        name="loose_fdm_test",
        process="fdm",
        free=FitGrade(radial=0.30, axial=0.30),
        slip=FitGrade(radial=0.15, axial=0.25),
        press=FitGrade(radial=0.05, axial=0.20),
    )
    for hu in (1, 3):
        gb = GridfinityBin(
            units_x=1,
            units_y=1,
            height_units=hu,
            dividers_x=1,
            stacking_lip=True,
            label_tab=True,
            profile=loose_fdm,
        )
        # Upper bin descends onto the 45-deg lip bevels down to Z = body_height - clr_lip.
        upper_gravity = gb.solid.translate((0.0, 0.0, gb.body_height - gb._clr_lip + 0.02))
        ov = gb.solid.intersect(upper_gravity)
        vol = 0.0 if ov.is_empty else ov.volume
        assert vol < 1e-4, f"Gravity-seated {hu}U overlap {vol:.6f} mm3 under loose profile"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"units_x": 0},
        {"units_y": -1},
        {"height_units": 0},
        {"dividers_x": -1},
        {"dividers_y": -2},
        {"units_x": True},
        {"units_y": 1.5},
        {"stacking_lip": 1},
        {"magnet_holes": "yes"},
        {"finger_scoop": None},
        {"label_tab": 0},
        {"units_x": 1, "dividers_x": 10},
        {"units_y": 1, "dividers_y": 10},
    ],
)
def test_gridfinity_invalid_parameters_raise_value_error(kwargs):
    with pytest.raises(ValueError):
        GridfinityBin(**kwargs)
