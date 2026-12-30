# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for profile shift (8T+), ``InternalRingGear``, and ``PlanetaryGearbox``.

Covers:
1. Zero-kernel lazy import & instantiation across ``gears`` modules.
2. ISO 21771 / DIN 3960 profile shift, topland truncation, operating center
   distance, warning vs. hard ``ValueError`` validation, and 8T+ support on
   ``Gear`` / ``SpurGear`` / ``HelicalGear`` / ``BevelGear``.
3. ``InternalRingGear`` geometry, both ``r_a >= r_b`` and ``r_a < r_b`` stub
   branches, polar monotonicity, profile-shift root truncation, tolerance
   profiles, and validation.
4. ``PlanetaryGearbox`` protocols, named/colored pieces, explosion vectors,
   kinematic ratios, exact matched operating center distance ``a'_sp == a'_pr``,
   simultaneous multi-planet phasing, zero pairwise interference across tooth
   counts / planet counts (3/4/5) / profiles, falsifiable positive-control
   interference checks, carrier pin/bore clearances, DfAM & structural checks,
   and invalid-parameter guards.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.gears import (
    BevelGear,
    Gear,
    HelicalGear,
    HexBore,
    InternalRingGear,
    KeyedBore,
    PlanetaryGearbox,
    SpurGear,
)
from vibe_cading.mechanical.gears.base import _inv_involute, _involute_fn
from vibe_cading.print_settings import get_profile
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check
from vibe_cading.tools.structural_check import run_structural_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _assert_polar_monotonic_ccw(pts: list[tuple[float, float]]) -> None:
    """Assert every consecutive 2D point advances CCW without retrograde hooks."""
    prev_th: float | None = None
    for idx, (x, y) in enumerate(pts):
        th = math.degrees(math.atan2(y, x))
        while prev_th is not None and th - prev_th < -180.0:
            th += 360.0
        while prev_th is not None and th - prev_th > 180.0:
            th -= 360.0
        if prev_th is not None:
            assert th - prev_th >= -0.01, (
                f"Retrograde polar jump at index {idx}: {prev_th:.3f}° -> {th:.3f}°"
            )
        prev_th = th


def _max_pairwise_overlap(pieces: list[tuple[Solid, str, object]]) -> tuple[float, str]:
    max_ov = 0.0
    worst = ""
    for i in range(len(pieces)):
        for j in range(i + 1, len(pieces)):
            ov = pieces[i][0].intersect(pieces[j][0]).volume
            if ov > max_ov:
                max_ov = ov
                worst = f"{pieces[i][1]} vs {pieces[j][1]}"
    return max_ov, worst


# ---------------------------------------------------------------------------
# 1. Zero-kernel lazy import & instantiation
# ---------------------------------------------------------------------------


def test_lazy_import_and_instantiation_load_zero_cad_kernels() -> None:
    """Importing gears package and instantiating Ring & Planetary loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.gears import InternalRingGear, PlanetaryGearbox, SpurGear; "
        "g8 = SpurGear(module=1.0, teeth=8, face_width=5.0, profile_shift=0.53); "
        "ring = InternalRingGear(); "
        "gb = PlanetaryGearbox(); "
        "assert gb.ring_teeth == 36 and gb.gear_ratio == 4.0; "
        "assert g8.tip_radius > g8.pitch_radius > g8.root_radius > 0.0; "
        "assert ring.outer_radius > ring.root_radius > ring.tip_radius > 0.0; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in ('cadquery', 'build123d', 'OCP'))); "
        "assert not leaked, f'leaked kernels: {leaked}'"
    )
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


# ---------------------------------------------------------------------------
# 2. Profile shift & 8T+ support on Gear / SpurGear / HelicalGear / BevelGear
# ---------------------------------------------------------------------------


def test_8t_shifted_spur_gear_builds_cleanly_with_topland_truncation() -> None:
    """8T pinion with profile_shift=0.53 builds cleanly with zero undercut warning & flat tips."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        g8 = SpurGear(
            module=1.0, teeth=8, face_width=5.0, bore=3.0, profile_shift=0.53
        )

    assert not [w for w in caught if issubclass(w.category, UserWarning)]
    assert g8.profile_shift == pytest.approx(0.53)
    assert g8.pitch_radius == pytest.approx(4.0)
    assert g8.root_radius == pytest.approx(4.0 - (1.25 - 0.53) * 1.0)
    # Full nominal tip (4.0 + 1.53 = 5.53) would pinch < 0.25*m; truncation caps it.
    assert g8.pitch_radius < g8.tip_radius < 5.53

    # Verify post-truncation circular topland thickness s_a >= 0.25 * m (within float eps).
    phi = math.radians(20.0)
    psi_b = (
        math.pi / 16.0
        + 2.0 * 0.53 * math.tan(phi) / 8.0
        + _involute_fn(phi)
    )
    alpha_a = math.acos(g8.base_radius / g8.tip_radius)
    s_a = 2.0 * g8.tip_radius * (psi_b - _involute_fn(alpha_a))
    assert s_a >= 0.25 * g8.module - 1e-6

    pts = Gear.gear_blank_with_teeth_2d(1.0, 8, profile_shift=0.53)
    _assert_polar_monotonic_ccw(pts)
    flank = Gear.involute_tooth_profile_2d(1.0, 8, profile_shift=0.53)
    assert len(flank) == 32
    assert math.isclose(math.hypot(*flank[-1]), g8.tip_radius, abs_tol=1e-6)

    assert g8.solid.solid_count == 1
    assert is_valid_solid(g8.solid)
    bb = g8.solid.bounding_box()
    assert math.isclose(bb.zmin, 0.0, abs_tol=1e-5)
    assert math.isclose(bb.zmax, 5.0, abs_tol=1e-5)


def test_unshifted_15t_and_fine_module_warn_instead_of_crashing() -> None:
    """Below-threshold tooth count (15T unshifted) and module < 0.8 warn but still build."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        g15 = SpurGear(module=1.0, teeth=15, face_width=6.0)
    msgs = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
    assert any("undercut" in m.lower() for m in msgs)
    assert g15.solid.solid_count == 1
    assert is_valid_solid(g15.solid)

    with warnings.catch_warnings(record=True) as caught_fine:
        warnings.simplefilter("always")
        g_fine = SpurGear(module=0.5, teeth=20, face_width=4.0)
    fine_msgs = [
        str(w.message) for w in caught_fine if issubclass(w.category, UserWarning)
    ]
    assert any("fdm" in m.lower() or "0.8" in m for m in fine_msgs)
    assert g_fine.solid.solid_count == 1


def test_large_tooth_count_root_above_base_is_polar_monotonic() -> None:
    """Gears with r_f >= r_b (e.g. 60T, 120T) stay strictly polar-monotonic."""
    for z in (60, 120):
        pts = Gear.gear_blank_with_teeth_2d(1.0, z, profile_shift=0.0)
        _assert_polar_monotonic_ccw(pts)


def test_shifted_center_distance_and_zero_interference_mesh_with_positive_control() -> None:
    """ISO 21771 operating center distance matches formula and meshes with zero overlap."""
    g1 = SpurGear(module=1.0, teeth=8, face_width=5.0, bore=3.0, profile_shift=0.53)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        g2 = SpurGear(module=1.0, teeth=16, face_width=5.0, bore=5.0, profile_shift=0.0)

    phi = math.radians(20.0)
    inv_aw = _involute_fn(phi) + 2.0 * math.tan(phi) * 0.53 / (8 + 16)
    expected_cd = (g1.pitch_radius + g2.pitch_radius) * math.cos(phi) / math.cos(
        _inv_involute(inv_aw)
    )
    cd = g1.center_distance_to(g2)
    assert math.isclose(cd, expected_cd, abs_tol=1e-9)
    assert cd > g1.pitch_radius + g2.pitch_radius

    # Exact parity when x1 + x2 == 0 (both unshifted and opposite-shifted).
    ga = SpurGear(module=1.5, teeth=20, face_width=6.0, profile_shift=0.25)
    gb = SpurGear(module=1.5, teeth=24, face_width=6.0, profile_shift=-0.25)
    assert ga.center_distance_to(gb) == ga.pitch_radius + gb.pitch_radius

    # Shifted mesh pair: zero overlap seated, large positive overlap when misphased.
    s1, s2 = g1.mesh_with(g2)
    assert s1.intersect(s2).volume < 1e-4
    s1_bad, s2_bad = g1.mesh_with(g2, phase=180.0 / g2.teeth)
    assert s1_bad.intersect(s2_bad).volume > 5.0

    # Heavily shifted unshortened spur pair warns on non-positive tip-to-root clearance.
    gh1 = SpurGear(module=1.0, teeth=20, face_width=5.0, profile_shift=0.8)
    gh2 = SpurGear(module=1.0, teeth=20, face_width=5.0, profile_shift=0.8)
    with warnings.catch_warnings(record=True) as caught_tip:
        warnings.simplefilter("always")
        gh1.mesh_with(gh2)
    assert any(
        "tip-to-root clearance" in str(w.message).lower()
        for w in caught_tip
        if issubclass(w.category, UserWarning)
    )


def test_helical_and_bevel_forward_profile_shift() -> None:
    """HelicalGear (including crossed mesh) and BevelGear cleanly forward profile_shift."""
    hg = HelicalGear(
        module=1.5, teeth=12, face_width=8.0, helix_angle=20.0, bore=4.0, profile_shift=0.35
    )
    assert hg.normal_profile_shift == pytest.approx(0.35)
    assert hg.profile_shift == pytest.approx(0.35 * math.cos(math.radians(20.0)))
    assert hg.solid.solid_count == 1
    assert is_valid_solid(hg.solid)

    # Shifted crossed-helical center distance & zero-overlap mesh (with unshifted control
    # and positive control at unshifted r1 + r2). Use n_flank=8 for fast helical B-Rep
    # boolean intersection while preserving full tooth-envelope accuracy.
    for x in (0.0, 0.2, 0.4):
        ha = HelicalGear(
            module=1.0, teeth=18, face_width=8.0, helix_angle=45.0, n_flank=8, profile_shift=x
        )
        hb = HelicalGear(
            module=1.0, teeth=18, face_width=8.0, helix_angle=45.0, n_flank=8, profile_shift=x
        )
        expected_cd = ha.pitch_radius + hb.pitch_radius + (2.0 * x) * ha.normal_module
        assert math.isclose(ha.crossed_center_distance_to(hb), expected_cd, abs_tol=1e-9)
        sa, sb = ha.crossed_mesh_with(hb)
        assert sa.intersect(sb).volume < 1e-4, f"crossed mesh overlap at x={x}"
        if x >= 0.2:
            # Positive control: pulling shifted pair back to unshifted r1 + r2 collides.
            sb_unshifted = sb.translate((-2.0 * x * ha.normal_module, 0.0, 0.0))
            assert sa.intersect(sb_unshifted).volume > 0.5, f"positive control at x={x}"

    # HelicalGear undercut warning attributes to this caller file, not helical.py / base.py.
    with warnings.catch_warnings(record=True) as caught_h:
        warnings.simplefilter("always")
        HelicalGear(module=1.0, teeth=12, face_width=6.0, helix_angle=20.0)
    h_warns = [w for w in caught_h if issubclass(w.category, UserWarning)]
    assert h_warns and Path(h_warns[0].filename).name == Path(__file__).name

    # BevelGear: balanced opposite shifts produce no mesh_with warning; unbalanced shifts warn.
    bg_pos = BevelGear(
        module=2.0, teeth=12, mate_teeth=24, face_width=5.0, bore=4.0,
        pressure_angle=25.0, profile_shift=0.35,
    )
    bg_neg = BevelGear(
        module=2.0, teeth=24, mate_teeth=12, face_width=5.0, bore=4.0,
        pressure_angle=25.0, profile_shift=-0.35,
    )
    assert bg_pos.profile_shift == pytest.approx(0.35)
    assert bg_pos.solid.solid_count == 1
    assert is_valid_solid(bg_pos.solid)
    with warnings.catch_warnings(record=True) as caught_bal:
        warnings.simplefilter("always")
        bg_pos.mesh_with(bg_neg)
    assert not [w for w in caught_bal if issubclass(w.category, UserWarning)]

    bg_unbal = BevelGear(
        module=2.0, teeth=24, mate_teeth=12, face_width=5.0, bore=4.0,
        pressure_angle=25.0, profile_shift=0.0,
    )
    with warnings.catch_warnings(record=True) as caught_unbal:
        warnings.simplefilter("always")
        bg_pos.mesh_with(bg_unbal)
    assert any(
        "unbalanced profile shifts" in str(w.message).lower()
        for w in caught_unbal
        if issubclass(w.category, UserWarning)
    )


def test_numeric_coercion_backward_compatibility() -> None:
    """Whole floats and Real/Integral numbers coerce cleanly; fractional teeth and bools fail."""
    g = SpurGear(module=1, teeth=20.0, face_width=5, bore=4)  # type: ignore[arg-type]
    assert g.teeth == 20 and isinstance(g.teeth, int)
    assert g.module == 1.0 and g.face_width == 5.0
    with pytest.raises(ValueError, match="integer"):
        SpurGear(module=1.0, teeth=20.5, face_width=5.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SpurGear(module=True, teeth=20, face_width=5.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SpurGear(module=1.0, teeth=True, face_width=5.0)  # type: ignore[arg-type]


def test_gear_hard_validation_errors() -> None:
    """Geometrically impossible gear parameters raise ValueError."""
    with pytest.raises(ValueError, match="teeth"):
        SpurGear(module=1.0, teeth=5, face_width=5.0)
    with pytest.raises(ValueError, match="module"):
        SpurGear(module=0.0, teeth=20, face_width=5.0)
    with pytest.raises(ValueError, match="face_width"):
        SpurGear(module=1.0, teeth=20, face_width=-2.0)
    # Bore encroaching on root circle (8T m=1.0 x=0.53 has root_radius=3.28 mm).
    with pytest.raises(ValueError, match="root_radius"):
        SpurGear(module=1.0, teeth=8, face_width=5.0, bore=7.0, profile_shift=0.53)
    with pytest.raises(ValueError, match="root_radius"):
        SpurGear(
            module=1.0, teeth=8, face_width=5.0, bore=HexBore(6.0), profile_shift=0.53
        )
    with pytest.raises(ValueError, match="root_radius"):
        SpurGear(
            module=1.0,
            teeth=8,
            face_width=5.0,
            bore=KeyedBore(4.0, 1.5, 1.5),
            profile_shift=0.53,
        )
    # Excessive negative shift (r_a <= r_p or r_f <= 0).
    with pytest.raises(ValueError):
        SpurGear(module=1.0, teeth=20, face_width=5.0, profile_shift=-1.2)
    with pytest.raises(ValueError):
        SpurGear(module=1.0, teeth=6, face_width=5.0, profile_shift=-2.5)


# ---------------------------------------------------------------------------
# 3. InternalRingGear
# ---------------------------------------------------------------------------


def test_internal_ring_gear_defaults_and_both_stub_branches() -> None:
    """Zero-arg InternalRingGear and r_a < r_b stub branch build valid single solids."""
    ring = InternalRingGear(profile="fdm_standard")
    assert isinstance(ring, PartProtocol)
    assert not isinstance(ring, AssemblyProtocol)
    assert ring.solid.solid_count == 1
    assert is_valid_solid(ring.solid)
    bb = ring.solid.bounding_box()
    assert math.isclose(bb.zmin, 0.0, abs_tol=1e-5)
    assert math.isclose(bb.zmax, ring.face_width, abs_tol=1e-5)
    assert math.isclose(bb.xmax, ring.outer_radius, abs_tol=1e-3)
    _assert_polar_monotonic_ccw(ring.profile_2d())

    demo_pieces = InternalRingGear.demo()
    assert len(demo_pieces) == 1
    assert demo_pieces[0][0].solid_count == 1

    # r_a < r_b stub branch (24T unshifted: r_a ~ 11.04 < r_b = 11.276).
    ring_stub = InternalRingGear(
        module=1.0, teeth=24, face_width=6.0, rim_thickness=2.5, profile="fdm_standard"
    )
    assert ring_stub.tip_radius < ring_stub.base_radius
    _assert_polar_monotonic_ccw(ring_stub.profile_2d())
    assert ring_stub.solid.solid_count == 1
    assert is_valid_solid(ring_stub.solid)

    # ToleranceProfile sensitivity: wider backlash on fdm_standard removes more material than cnc.
    ring_cnc = InternalRingGear(profile="cnc")
    assert ring.backlash > ring_cnc.backlash
    assert ring.solid.volume < ring_cnc.solid.volume


def test_internal_ring_gear_validation_errors() -> None:
    """Invalid InternalRingGear dimensions raise ValueError."""
    with pytest.raises(ValueError, match="teeth"):
        InternalRingGear(teeth=0)
    with pytest.raises(ValueError, match="rim_thickness"):
        InternalRingGear(rim_thickness=0.0)
    with pytest.raises(ValueError, match="rim_thickness"):
        InternalRingGear(rim_thickness=-1.0)
    with pytest.raises(ValueError, match="module"):
        InternalRingGear(module=0.0)
    with pytest.raises(ValueError, match="face_width"):
        InternalRingGear(face_width=0.0)
    with pytest.raises(ValueError, match="backlash"):
        InternalRingGear(backlash=-0.1)


# ---------------------------------------------------------------------------
# 4. PlanetaryGearbox — protocols, kinematics, interference & positive control
# ---------------------------------------------------------------------------


def test_planetary_default_protocols_pieces_and_kinematics() -> None:
    """Zero-arg PlanetaryGearbox() satisfies PartProtocol + AssemblyProtocol & exact kinematics."""
    gb = PlanetaryGearbox(profile="fdm_standard")
    assert isinstance(gb, PartProtocol)
    assert isinstance(gb, AssemblyProtocol)

    assert gb.ring_teeth == 36
    assert gb.gear_ratio == pytest.approx(4.0)
    assert gb.sun_planet_contact_ratio > 1.0
    assert gb.planet_ring_contact_ratio > 1.0
    # Auto profile shift kicks in for 12T (< 17T) with exact matched shift x_r = x_s + 2*x_p.
    assert gb.sun_profile_shift > 0.25
    assert gb.planet_profile_shift > 0.25
    assert gb.ring_profile_shift == pytest.approx(
        gb.sun_profile_shift + 2.0 * gb.planet_profile_shift
    )

    # Independently verify exact matched operating center distance a'_sp == a'_pr == carrier_radius.
    phi = math.radians(gb.pressure_angle)
    inv_aw_sp = _involute_fn(phi) + (
        2.0 * math.tan(phi) * (gb.sun_profile_shift + gb.planet_profile_shift)
        / (gb.sun_teeth + gb.planet_teeth)
    )
    inv_aw_pr = _involute_fn(phi) + (
        2.0 * math.tan(phi) * (gb.ring_profile_shift - gb.planet_profile_shift)
        / (gb.ring_teeth - gb.planet_teeth)
    )
    a_sp = (gb.module * (gb.sun_teeth + gb.planet_teeth) / 2.0) * math.cos(phi) / math.cos(
        _inv_involute(inv_aw_sp)
    )
    a_pr = (gb.module * (gb.ring_teeth - gb.planet_teeth) / 2.0) * math.cos(phi) / math.cos(
        _inv_involute(inv_aw_pr)
    )
    assert math.isclose(a_sp, a_pr, abs_tol=1e-12)
    assert math.isclose(a_sp, gb.carrier_radius, abs_tol=1e-12)

    asm = gb.to_assembly()
    assert isinstance(asm, Assembly)
    pieces = gb.assembly_pieces()
    expected_names = [
        "Sun Gear",
        "Planet Gear 1",
        "Planet Gear 2",
        "Planet Gear 3",
        "Ring Gear",
        "Planet Carrier",
    ]
    assert [name for _, name, _ in pieces] == expected_names
    for sol, name, _ in pieces:
        assert isinstance(sol, Solid)
        assert sol.solid_count == 1, name
        assert is_valid_solid(sol), name

    # Multi-body compound combines all 6 pieces without fusing them.
    assert gb.solid.solid_count == 6

    # Coaxial explosion vectors pull Sun up, Planets mid-up, Ring stationary, Carrier down.
    vec_by_name = {p.name: p.explosion_vector for p in asm.parts}
    assert vec_by_name["Sun Gear"][2] > vec_by_name["Planet Gear 1"][2] > 0.0
    assert vec_by_name["Ring Gear"] == (0.0, 0.0, 0.0)
    assert vec_by_name["Planet Carrier"][2] < 0.0

    # Demo returns valid named pieces.
    demo_pieces = PlanetaryGearbox.demo()
    assert [name for _, name, _ in demo_pieces] == expected_names

    # Carrier running & axial clearances match active ToleranceProfile.
    prof = get_profile("fdm_standard")
    assert gb.planet_bore_radius - gb.planet_pin_radius == pytest.approx(prof.free.radial)
    assert gb.axial_clearance == pytest.approx(prof.free.axial)

    # Probe open central coaxial bores in both Sun Gear and Planet Carrier.
    p_sun = SolidProbe(gb.sun_solid)
    p_car = SolidProbe(gb.carrier_solid)
    assert not p_sun.contains((0.0, 0.0, gb.face_width * 0.5))
    z_car_mid = -gb.axial_clearance - 0.5 * gb.carrier_plate_thickness
    assert not p_car.contains((0.0, 0.0, z_car_mid))
    # Positive control: solid material exists in both hubs outside the bore radius.
    assert p_sun.contains((gb._effective_bore_radius + 0.5, 0.0, gb.face_width * 0.5))
    assert p_car.contains((gb._effective_bore_radius + 0.5, 0.0, z_car_mid))


@pytest.mark.parametrize(
    ("label", "kwargs", "expect_shifted"),
    [
        ("default_12_12_36_N3_fdm", {"profile": "fdm_standard"}, True),
        ("default_12_12_36_N3_cnc", {"profile": "cnc"}, True),
        ("default_12_12_36_N3_petg", {"profile": "petg"}, True),
        ("12_12_36_N4", {"num_planets": 4, "profile": "fdm_standard"}, True),
        (
            "compact_8_10_28_N3",
            {
                "module": 1.25,
                "sun_teeth": 8,
                "planet_teeth": 10,
                "num_planets": 3,
                "bore_diameter": 4.0,
                "profile": "fdm_standard",
            },
            True,
        ),
        (
            "compact_8_8_24_N4",
            {
                "module": 1.0,
                "sun_teeth": 8,
                "planet_teeth": 8,
                "num_planets": 4,
                "bore_diameter": 3.0,
                "profile": "fdm_standard",
            },
            True,
        ),
        (
            "odd_9_9_27_N3",
            {
                "module": 1.25,
                "sun_teeth": 9,
                "planet_teeth": 9,
                "num_planets": 3,
                "bore_diameter": 4.0,
                "profile": "fdm_standard",
            },
            True,
        ),
        (
            "unshifted_18_18_54_N3",
            {
                "module": 1.25,
                "sun_teeth": 18,
                "planet_teeth": 18,
                "num_planets": 3,
                "bore_diameter": 6.0,
                "profile": "fdm_standard",
            },
            False,
        ),
        (
            "five_planet_15_10_35_N5",
            {
                "module": 1.25,
                "sun_teeth": 15,
                "planet_teeth": 10,
                "num_planets": 5,
                "bore_diameter": 5.0,
                "profile": "fdm_standard",
            },
            True,
        ),
    ],
)
def test_planetary_configurations_zero_pairwise_interference_and_positive_control(
    label: str, kwargs: dict, expect_shifted: bool
) -> None:
    """Every valid configuration has < 1e-4 mm^3 overlap AND fails positive control when misphased."""
    gb = PlanetaryGearbox(**kwargs)
    if expect_shifted:
        assert gb.sun_profile_shift > 0.0 or gb.planet_profile_shift > 0.0
    else:
        assert gb.sun_profile_shift == 0.0
        assert gb.planet_profile_shift == 0.0
        assert gb.ring_profile_shift == 0.0
        assert gb.carrier_radius == pytest.approx(
            gb.module * (gb.sun_teeth + gb.planet_teeth) / 2.0
        )

    pieces = gb.assembly_pieces()
    assert len(pieces) == 3 + gb.num_planets
    for sol, name, _ in pieces:
        assert sol.solid_count == 1, f"{label}: {name}"
        assert is_valid_solid(sol), f"{label}: {name}"

    max_ov, worst_pair = _max_pairwise_overlap(pieces)
    assert max_ov < 1e-4, f"{label}: overlap {max_ov:.6f} mm^3 on {worst_pair}"

    # Positive controls: misphasing sun or ring by half a pitch MUST collide with planet 1.
    sun_misphased = gb.sun_solid.rotate("Z", 180.0 / gb.sun_teeth)
    assert sun_misphased.intersect(gb.planet_solids[0]).volume > 5.0, label
    ring_misphased = gb.ring_solid.rotate("Z", 180.0 / gb.ring_teeth)
    assert ring_misphased.intersect(gb.planet_solids[0]).volume > 5.0, label


def test_planetary_positive_controls_carrier_and_radial_shift() -> None:
    """Shifting carrier axially into gears or planet radially into sun triggers overlap."""
    gb = PlanetaryGearbox(profile="fdm_standard")
    carrier_shifted = gb.carrier_solid.translate((0.0, 0.0, 2.0))
    assert carrier_shifted.intersect(gb.planet_solids[0]).volume > 5.0
    planet_inward = gb.planet_solids[0].translate((-1.5, 0.0, 0.0))
    assert planet_inward.intersect(gb.sun_solid).volume > 5.0


@pytest.mark.parametrize(
    ("label", "kwargs"),
    [
        ("default_12_12_36", {"profile": "fdm_standard"}),
        (
            "compact_8_10_28",
            {
                "module": 1.25,
                "sun_teeth": 8,
                "planet_teeth": 10,
                "num_planets": 3,
                "bore_diameter": 4.0,
                "profile": "fdm_standard",
            },
        ),
        (
            "unshifted_18_18_54",
            {
                "module": 1.25,
                "sun_teeth": 18,
                "planet_teeth": 18,
                "num_planets": 3,
                "bore_diameter": 6.0,
                "profile": "fdm_standard",
            },
        ),
    ],
)
def test_planetary_rolling_kinematics_over_full_tooth_pitch(
    label: str, kwargs: dict
) -> None:
    """Rolling the planetary train across a full sun tooth pitch stays interference-free."""
    gb = PlanetaryGearbox(**kwargs)
    sun0 = gb.sun_solid
    ring = gb.ring_solid
    # Canonical planet centered at origin (undo Planet 1's initial pose).
    phi_p0_deg = 180.0 / gb.planet_teeth + 180.0
    p_origin = (
        gb.planet_solids[0]
        .translate((-gb.carrier_radius, 0.0, 0.0))
        .rotate("Z", -phi_p0_deg)
    )

    # Sweep 6 phases covering one full sun tooth pitch (fixed ring):
    #   d_theta_sun = d_theta_c * (1 + z_r / z_s)
    #   d_phi_planet = d_theta_c * (1 - z_r / z_p)
    n_steps = 6
    full_sun_pitch_deg = 360.0 / gb.sun_teeth
    for step in range(n_steps):
        d_sun_deg = full_sun_pitch_deg * step / n_steps
        d_car_deg = d_sun_deg / gb.gear_ratio
        d_car_rad = math.radians(d_car_deg)
        d_planet_deg = d_car_deg * (1.0 - gb.ring_teeth / gb.planet_teeth)

        sun_k = sun0.rotate("Z", d_sun_deg)
        px = gb.carrier_radius * math.cos(d_car_rad)
        py = gb.carrier_radius * math.sin(d_car_rad)
        p_k = p_origin.rotate("Z", phi_p0_deg + d_planet_deg).translate((px, py, 0.0))

        assert sun_k.intersect(p_k).volume < 1e-4, f"{label} step {step}: sun-planet"
        assert p_k.intersect(ring).volume < 1e-4, f"{label} step {step}: planet-ring"


def test_planetary_low_contact_ratio_emits_warning() -> None:
    """Very small tooth counts (e.g. 8/8/24) emit a low-contact-ratio UserWarning."""
    with warnings.catch_warnings(record=True) as caught_def:
        warnings.simplefilter("always")
        PlanetaryGearbox(profile="fdm_standard")
    assert not [
        w
        for w in caught_def
        if issubclass(w.category, UserWarning) and "contact ratio" in str(w.message).lower()
    ]

    with warnings.catch_warnings(record=True) as caught_small:
        warnings.simplefilter("always")
        gb8 = PlanetaryGearbox(
            module=1.0, sun_teeth=8, planet_teeth=8, num_planets=4, bore_diameter=3.0,
            profile="fdm_standard",
        )
    assert min(gb8.sun_planet_contact_ratio, gb8.planet_ring_contact_ratio) < 1.0
    assert any(
        "contact ratio" in str(w.message).lower()
        for w in caught_small
        if issubclass(w.category, UserWarning)
    )


def test_planetary_large_sun_root_above_base_builds() -> None:
    """External gear branch with r_f >= r_b (e.g. 42T sun) builds cleanly."""
    gb = PlanetaryGearbox(
        module=1.0, sun_teeth=42, planet_teeth=18, num_planets=3, bore_diameter=8.0,
        profile="fdm_standard",
    )
    assert gb.sun_root_radius > gb.sun_pitch_radius * math.cos(math.radians(20.0))
    assert gb.sun_solid.solid_count == 1
    assert gb.sun_solid.intersect(gb.planet_solids[0]).volume < 1e-4


def test_planetary_validation_errors() -> None:
    """Invalid PlanetaryGearbox parameters raise clear ValueErrors."""
    with pytest.raises(ValueError, match="sun_teeth"):
        PlanetaryGearbox(sun_teeth=5, planet_teeth=10, num_planets=3)
    with pytest.raises(ValueError, match="planet_teeth"):
        PlanetaryGearbox(sun_teeth=10, planet_teeth=5, num_planets=3)
    with pytest.raises(ValueError, match="num_planets"):
        PlanetaryGearbox(num_planets=2)
    with pytest.raises(ValueError, match="num_planets"):
        PlanetaryGearbox(num_planets=6)
    # Assembly symmetry violation: 8 + 24 = 32 is not divisible by 3.
    with pytest.raises(ValueError, match="symmetry") as exc_info:
        PlanetaryGearbox(sun_teeth=8, planet_teeth=8, num_planets=3)
    msg = str(exc_info.value)
    assert "Nearby symmetry-valid choices" in msg and "4" in msg
    # Planet-to-planet tip collision: (10 + 40) % 5 == 0 passes symmetry, but 5x 15T planets collide.
    with pytest.raises(ValueError, match="collision"):
        PlanetaryGearbox(sun_teeth=10, planet_teeth=15, num_planets=5)
    # Bore too large for sun root circle.
    with pytest.raises(ValueError, match="bore_diameter"):
        PlanetaryGearbox(bore_diameter=12.0)
    # Non-positive module / face_width / bore_diameter.
    with pytest.raises(ValueError, match="module"):
        PlanetaryGearbox(module=0.0)
    with pytest.raises(ValueError, match="face_width"):
        PlanetaryGearbox(face_width=-4.0)
    with pytest.raises(ValueError, match="bore_diameter"):
        PlanetaryGearbox(bore_diameter=0.0)


def test_planetary_default_dfam_and_carrier_structural_checks() -> None:
    """Default gearbox pieces pass FDM DfAM (0 overhangs, 0 bridge fails) & carrier SC2/SC4."""
    gb = PlanetaryGearbox(profile="fdm_standard")
    for name, sol in (
        ("Sun Gear", gb.sun_solid),
        ("Planet Gear 1", gb.planet_solids[0]),
        ("Ring Gear", gb.ring_solid),
        ("Planet Carrier", gb.carrier_solid),
    ):
        df = run_dfam_check(sol, checks=["topology", "c1", "c2", "c3b", "c4"])
        assert df["ok"], f"{name} failed dfam_check: {df}"
        assert df["checks"]["c1"]["non_bridge_area_mm2"] == 0.0, name
        assert df["checks"]["c2"]["failed_count"] == 0, name

    df_c5 = run_dfam_check(gb.carrier_solid, checks=["c5"])
    assert df_c5["ok"]

    st_carrier = run_structural_check(gb.carrier_solid, checks=["sc2", "sc4"])
    assert st_carrier["checks"]["sc2"]["ok"], st_carrier["checks"]["sc2"]
    assert st_carrier["checks"]["sc2"]["worst_r_over_t"] >= 0.25
    assert st_carrier["checks"]["sc4"]["ok"], st_carrier["checks"]["sc4"]
