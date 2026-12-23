# SPDX-License-Identifier: Apache-2.0

"""Tests for the RC hex hub + MR85 bearing housing family.

Covers the Tests table from the design brief
``docs/design_plans/2026-08-25-rc-hex-hub-bearing_design.md``.
"""

from __future__ import annotations

import math

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from vibe_cading.geometry import Solid
from vibe_cading.print_settings import get_profile
from vibe_cading.rc.hex_hub_bearing.bearing_hex_housing import BearingHexHousing
from vibe_cading.rc.hex_hub_bearing.hex_hub_nut import HexHubNut
from vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing import HexHubWithBearing


def _cylinder(radius: float, height: float, z0: float = 0.0) -> Solid:
    ax = gp_Ax2(gp_Pnt(0.0, 0.0, z0), gp_Dir(0.0, 0.0, 1.0))
    return Solid(BRepPrimAPI_MakeCylinder(ax, radius, height).Shape())


# ── Test 1 / 2 — HexHubNut single-solid topology + bounding box ───────────

def test_hex_hub_nut_single_solid() -> None:
    nut = HexHubNut()
    assert nut.solid.solid_count == 1


def test_hex_hub_nut_bounding_box() -> None:
    nut = HexHubNut()
    bb = nut.solid.bounding_box()
    # The vertex-aligned X extent (circumdiameter) is trimmed by the
    # chamfer, which cuts the sharp hex corners; the flat-aligned Y extent
    # (across-flats, mid-edge) is untouched by a corner chamfer.
    expected_circumdia = 12.0 / math.cos(math.radians(30)) - nut.hex_chamfer
    assert bb.xlen == pytest.approx(expected_circumdia, abs=1e-6)
    assert bb.ylen == pytest.approx(12.0, abs=1e-6)
    assert bb.zlen == pytest.approx(6.0, abs=1e-6)


# ── Test 3 — HexHubNut bore reflects `free` fit grade, not bare nominal ───

def test_hex_hub_nut_bore_is_free_fit() -> None:
    prof = get_profile()
    nut = HexHubNut()
    expected_radius = 6.0 / 2.0 + prof.free.radial
    assert expected_radius != pytest.approx(3.0), (
        "test is not falsifiable if free.radial resolves to 0.0"
    )
    assert nut._bore_dia / 2.0 == pytest.approx(expected_radius, abs=1e-9)


# ── Test 13 — hex-nut wall thickness (bore edge to nearest hex flat) ──────
# (new, D8 Round 4 — the larger 6 mm bore must not thin the wall to a
# print-failure risk; the brief's Dimension Table computes 2.85 mm on
# fdm_standard: hex inradius (across_flats / 2 = 6.0 mm) minus printed bore
# radius (6.30 / 2 = 3.15 mm).)

def test_hex_hub_nut_wall_thickness_not_thin() -> None:
    prof = get_profile()
    nut = HexHubNut()
    hex_inradius = nut.hex_across_flats / 2.0
    bore_radius = nut._bore_dia / 2.0
    wall = hex_inradius - bore_radius
    expected_wall = 12.0 / 2.0 - (6.0 + 2.0 * prof.free.radial) / 2.0
    assert wall == pytest.approx(expected_wall, abs=1e-9)
    # Comfortably clear of a typical multi-perimeter FDM thin-wall minimum
    # (well under 1 mm would be a real risk); this is a floor, not a bare
    # existence check -- see the design brief's D8 wall-thickness check.
    assert wall > 1.5


# ── HexHubNut hex-side bearing pocket (same MR85-2RS bearing as the shaft
# side, added alongside the existing through-bore) ─────────────────────────

def test_hex_hub_nut_bearing_pocket_admits_nominal_bearing() -> None:
    """A real 8.000 mm nominal-OD bearing cylinder, seated at the pocket's
    achievable depth, must NOT interfere with the printed pocket cavity --
    proving the printed pocket is larger than nominal, not merely equal."""
    nut = HexHubNut()
    probe = _cylinder(8.000 / 2.0, nut._pocket_depth, z0=nut.thickness - nut._pocket_depth)
    inter = nut.solid.intersect(probe)
    vol = sum(s.volume for s in inter.solids())
    assert vol == pytest.approx(0.0, abs=1e-6)


def test_hex_hub_nut_bearing_pocket_rejects_oversized_probe() -> None:
    """Positive control for the above: an oversized (8.40 mm) cylinder MUST
    show interference, proving the probe can actually detect a collision."""
    nut = HexHubNut()
    probe = _cylinder(8.40 / 2.0, nut._pocket_depth, z0=nut.thickness - nut._pocket_depth)
    inter = nut.solid.intersect(probe)
    vol = sum(s.volume for s in inter.solids())
    assert vol > 0.0


def test_hex_hub_nut_bearing_pocket_wall_thickness_not_thin() -> None:
    """Mirrors Test 13's bore wall-thickness floor, for the wider bearing
    pocket -- the bearing OD (not the narrower bore) governs the thinnest
    wall in the hub, since the pocket sits closer to the hex flats."""
    prof = get_profile()
    nut = HexHubNut()
    hex_inradius = nut.hex_across_flats / 2.0
    wall = hex_inradius - nut._pocket_dia / 2.0
    expected_wall = 12.0 / 2.0 - (8.0 + 2.0 * prof.press.radial) / 2.0
    assert wall == pytest.approx(expected_wall, abs=1e-9)
    # Comfortably clear of a typical multi-perimeter FDM thin-wall minimum.
    assert wall > 1.5


def test_hex_hub_nut_bearing_pocket_depth_clears_union_seam() -> None:
    """The blind pocket must not reach the bottom (union-seam) face -- if it
    did, the fused body's `.union()` with BearingHexHousing could produce a
    void or non-manifold seam instead of a clean flush join."""
    nut = HexHubNut()
    assert nut._pocket_depth < nut.thickness


def test_hex_hub_nut_bearing_pocket_depth_matches_freespin_formula() -> None:
    """Pins the exact depth formula (design brief D9, Round 5) -- the
    admits-nominal-bearing test above derives its own probe geometry from
    `_pocket_depth`, so it cannot fail if this formula regresses; this test
    checks the formula itself against independently-computed inputs."""
    prof = get_profile()
    nut = HexHubNut()
    expected_depth = nut.bearing_width + prof.press.axial + 0.5
    assert expected_depth != pytest.approx(nut.bearing_width), (
        "test is not falsifiable if press.axial resolves to 0.0 and the "
        "+0.5 margin were accidentally dropped"
    )
    assert nut._pocket_depth == pytest.approx(expected_depth, abs=1e-9)


def test_hex_hub_bearing_fit_configurable_and_validated() -> None:
    """Default bearing_fit is 'press'; 'free' and 'slip' are selectable and
    forwarded by HexHubWithBearing, and unknown fit names raise ValueError."""
    prof = get_profile("fdm_standard")
    fused_press = HexHubWithBearing(profile=prof)
    fused_free = HexHubWithBearing(profile=prof, bearing_fit="free")
    fused_slip = HexHubWithBearing(profile=prof, bearing_fit="slip")

    assert fused_press.hex_nut.bearing_fit == "press"
    assert fused_press.housing.bearing_fit == "press"
    assert fused_free.hex_nut.bearing_fit == "free"
    assert fused_free.housing.bearing_fit == "free"
    assert fused_slip.hex_nut.bearing_fit == "slip"
    assert fused_slip.housing.bearing_fit == "slip"
    assert fused_press.hex_nut._pocket_dia == pytest.approx(
        8.0 + 2.0 * prof.press.radial
    )
    assert fused_free.hex_nut._pocket_dia == pytest.approx(
        8.0 + 2.0 * prof.free.radial
    )
    assert fused_slip.hex_nut._pocket_dia == pytest.approx(
        8.0 + 2.0 * prof.slip.radial
    )
    # Press pocket is strictly tighter than free on fdm_standard (8.08 vs 8.30 mm)
    assert fused_press.hex_nut._pocket_dia < fused_free.hex_nut._pocket_dia
    # Through-bore stays free-fit regardless of bearing_fit
    assert fused_press.hex_nut._bore_dia == pytest.approx(
        6.0 + 2.0 * prof.free.radial
    )

    # Falsifiable B-Rep probes on actual solids (fdm_standard: press=8.08,
    # slip=8.10, free=8.30 mm): distinguish all three fit grades on both
    # BearingHexHousing and HexHubNut solids so a hardcoded fit cannot slip by.
    def _iv(solid: Solid, probe: Solid) -> float:
        return sum(s.volume for s in solid.intersect(probe).solids())

    for label, fused, lo_clear_d, hi_hit_d in [
        ("press", fused_press, 8.07, 8.09),
        ("slip", fused_slip, 8.095, 8.105),
        ("free", fused_free, 8.15, 8.31),
    ]:
        # Housing through-pocket (Z in [0, 2.5])
        assert _iv(fused.housing.solid, _cylinder(lo_clear_d / 2.0, 2.5)) == pytest.approx(
            0.0, abs=1e-6
        ), f"housing {label} should clear {lo_clear_d} mm"
        assert _iv(fused.housing.solid, _cylinder(hi_hit_d / 2.0, 2.5)) > 0.0, (
            f"housing {label} should reject {hi_hit_d} mm"
        )
        # Nut blind pocket (Z in [thickness - pocket_depth, thickness])
        p_depth = fused.hex_nut._pocket_depth
        z0 = fused.hex_nut.thickness - p_depth
        assert _iv(fused.hex_nut.solid, _cylinder(lo_clear_d / 2.0, p_depth, z0=z0)) == pytest.approx(
            0.0, abs=1e-6
        ), f"nut {label} should clear {lo_clear_d} mm"
        assert _iv(fused.hex_nut.solid, _cylinder(hi_hit_d / 2.0, p_depth, z0=z0)) > 0.0, (
            f"nut {label} should reject {hi_hit_d} mm"
        )

    with pytest.raises(ValueError, match="unknown fit"):
        HexHubNut(bearing_fit="bogus")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unknown fit"):
        BearingHexHousing(bearing_fit="bogus")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unknown fit"):
        HexHubWithBearing(bearing_fit="bogus")  # type: ignore[arg-type]


# ── Test 4 — BearingHexHousing single-solid topology ──────────────────────

def test_bearing_hex_housing_single_solid() -> None:
    housing = BearingHexHousing()
    assert housing.solid.solid_count == 1


# ── Test 7 — Falsifiable clearance: nominal bearing OD fits, oversized doesn't

def test_bearing_hex_housing_pocket_admits_nominal_bearing() -> None:
    """A real 8.000 mm nominal-OD bearing cylinder must NOT interfere with
    the printed pocket cavity -- proving the printed bore is larger than
    nominal, not merely equal to it."""
    housing = BearingHexHousing().solid
    nominal = _cylinder(8.000 / 2.0, 2.5)
    inter = housing.intersect(nominal)
    vol = sum(s.volume for s in inter.solids())
    assert vol == pytest.approx(0.0, abs=1e-6)


def test_bearing_hex_housing_pocket_rejects_oversized_probe() -> None:
    """Positive control for the above: an oversized (8.40 mm) cylinder MUST
    show interference, proving the probe can actually detect a collision
    (clears the default ``press`` grade's 8.08 mm as well as ``free``'s
    8.30 mm on ``fdm_standard``)."""
    housing = BearingHexHousing().solid
    oversized = _cylinder(8.40 / 2.0, 2.5)
    inter = housing.intersect(oversized)
    vol = sum(s.volume for s in inter.solids())
    assert vol > 0.0


# ── Test 9 / 10 — HexHubWithBearing fused single-solid + bounding box ─────

def test_hex_hub_with_bearing_single_solid() -> None:
    fused = HexHubWithBearing()
    assert fused.solid.solid_count == 1, (
        "HexHubWithBearing: union between HexHubNut and BearingHexHousing "
        "did not produce a single contiguous body"
    )


def test_hex_hub_with_bearing_bounding_box_height() -> None:
    fused = HexHubWithBearing()
    bb = fused.solid.bounding_box()
    expected_height = (
        fused.hex_nut.thickness + fused.housing.bearing_width - fused.overlap_eps
    )
    assert bb.zlen == pytest.approx(expected_height, abs=1e-6)
    assert bb.zmin == pytest.approx(
        -(fused.housing.bearing_width - fused.overlap_eps), abs=1e-6
    )
    assert bb.zmax == pytest.approx(fused.hex_nut.thickness, abs=1e-6)


def test_hex_hub_with_bearing_forwards_bearing_dims_to_both_parts() -> None:
    """Regression guard (TL review follow-up, Round 5): both sub-components
    must seat the *same* bearing -- if `HexHubWithBearing` stopped forwarding
    `bearing_od`/`bearing_width` to `HexHubNut`, only the visual-contract
    freshness check would catch it indirectly; this pins the wiring directly."""
    fused = HexHubWithBearing(bearing_od=9.0, bearing_width=3.0)
    assert fused.hex_nut.bearing_od == pytest.approx(9.0)
    assert fused.hex_nut.bearing_width == pytest.approx(3.0)
    assert fused.housing.bearing_od == pytest.approx(9.0)
    assert fused.housing.bearing_width == pytest.approx(3.0)


# ── Fused-body bearing-seat clearance (TL review follow-up) ───────────────
#
# Test 7 above only probes the *standalone* BearingHexHousing, where the
# pocket is a plain through-cut and the nominal-OD check is trivially
# satisfied. The actual printed deliverable is the *fused* HexHubWithBearing,
# where HexHubNut's own solid caps the pocket at global Z = 0 rather than at
# the housing's own (translated) nominal top plane at Z = overlap_eps -- so
# the real, usable seating depth is `bearing_width - overlap_eps`, not
# `bearing_width`. Below print resolution (0.02mm on fdm_standard) and an
# inherent consequence of the overlap-epsilon boolean-robustness technique
# (see module docstring / BearingHexHousing docstring), not a defect -- but
# it must be *characterized*, not silently assumed away by only testing the
# standalone part.

def test_hex_hub_with_bearing_fused_pocket_admits_bearing_at_achievable_depth() -> None:
    """A nominal 8.000mm-OD bearing, seated flush against the fused body's
    *actual* open face and sized to the *achievable* depth
    (`bearing_width - overlap_eps`), must show zero interference -- this is
    the true usable seating depth of the printed part."""
    fused = HexHubWithBearing()
    achievable_depth = fused.housing.bearing_width - fused.overlap_eps
    z0 = -achievable_depth
    probe = _cylinder(8.000 / 2.0, achievable_depth, z0=z0)
    inter = fused.solid.intersect(probe)
    vol = sum(s.volume for s in inter.solids())
    assert vol == pytest.approx(0.0, abs=1e-6)


def test_hex_hub_with_bearing_fused_pocket_nominal_width_bearing_is_bounded_proud() -> None:
    """Positive control + regression guard for the above: a nominal
    8.000mm x 2.500mm bearing (the bearing's own true dimensions, not the
    achievable depth) seated flush against the open face MUST show
    interference -- it does NOT sit fully flush in the fused body, per the
    module docstring's overlap-epsilon tradeoff. The interference volume
    must be bounded near the expected `overlap_eps`-thin proud slice, so a
    future change that grows this gap unexpectedly larger fails loudly
    instead of silently."""
    fused = HexHubWithBearing()
    bearing_width = fused.housing.bearing_width
    achievable_depth = bearing_width - fused.overlap_eps
    z0 = -achievable_depth
    probe = _cylinder(8.000 / 2.0, bearing_width, z0=z0)
    inter = fused.solid.intersect(probe)
    vol = sum(s.volume for s in inter.solids())
    assert vol > 0.0, (
        "expected the nominal-width bearing to sit proud by overlap_eps in "
        "the fused body -- if this is now 0.0, the known cosmetic gap may "
        "have been fixed; update this test's docstring/assertions instead "
        "of leaving a stale positive-control expectation"
    )
    # A loose ceiling rather than an exact formula: the true cross-section
    # at this Z-slice is a thin annulus (bounded by the nut's own bore,
    # itself widened by its Z=0 edge chamfer) far smaller than a full
    # bearing-OD disc -- computing that exactly would couple this test to
    # unrelated chamfer geometry. The full-disc volume is a safe, generous
    # upper bound: this only fails if the proud gap grows far past a single
    # `overlap_eps` sliver.
    full_disc_ceiling = math.pi * (8.000 / 2.0) ** 2 * fused.overlap_eps
    assert vol < full_disc_ceiling


# ── Compliant flat ribs + support-free transitions ───────────────────────

def test_hex_hub_compliant_ribs_and_support_free_forwarding() -> None:
    """rib_protrusion adds 6 lobes extending Y-extent by 2*rib_protrusion,
    HexHubWithBearing forwards rib_protrusion/rib_radius/support_free,
    ribs never intrude into the bearing pocket or through-bore, and
    support_free=True preserves the top bearing-pocket entry chamfer."""
    fused_std = HexHubWithBearing(
        hex_across_flats=12.1,
        hex_chamfer=0.3,
        profile="fdm_standard",
        rib_protrusion=0.15,
        rib_radius=1.2,
        support_free=False,
    )
    fused_sf = HexHubWithBearing(
        hex_across_flats=12.1,
        hex_chamfer=0.3,
        profile="fdm_standard",
        rib_protrusion=0.15,
        rib_radius=1.2,
        support_free=True,
    )

    def _iv(solid: Solid, probe: Solid) -> float:
        return sum(s.volume for s in solid.intersect(probe).solids())

    for fused, expected_sf in [(fused_std, False), (fused_sf, True)]:
        assert fused.solid.solid_count == 1
        assert fused.hex_nut.rib_protrusion == pytest.approx(0.15)
        assert fused.hex_nut.rib_radius == pytest.approx(1.2)
        assert fused.hex_nut.support_free is expected_sf
        bb = fused.solid.bounding_box()
        # Y-aligned flats carry opposite ribs -> exact 12.1 + 2*0.15 = 12.40 mm
        assert bb.ylen == pytest.approx(12.1 + 2.0 * 0.15, abs=1e-4)

        # Falsifiable bearing-pocket clearance: ribs must NOT intrude into
        # the 8.08 mm press-fit pocket (8.07 clears, 8.09 interferes).
        p_depth = fused.hex_nut._pocket_depth
        z0 = fused.hex_nut.thickness - p_depth
        assert _iv(fused.solid, _cylinder(8.07 / 2.0, p_depth, z0=z0)) == pytest.approx(
            0.0, abs=1e-6
        )
        assert _iv(fused.solid, _cylinder(8.09 / 2.0, p_depth, z0=z0)) > 0.0

        # Falsifiable top pocket entry chamfer check: at Z = 5.95 mm (inside
        # the 0.30 mm chamfer), an 8.30 mm probe clears the chamfered lip.
        assert _iv(fused.solid, _cylinder(8.30 / 2.0, 0.05, z0=5.95)) == pytest.approx(
            0.0, abs=1e-6
        )

    # Falsifiable support_free internal-cone check: at Z = 0.20 mm (just above
    # the housing seam), a 7.2 mm dia probe clears the 45-deg cone on
    # support_free=True, whereas it hits the 6.3 mm bore wall on support_free=False.
    probe = _cylinder(7.2 / 2.0, 0.10, z0=0.20)
    assert _iv(fused_sf.solid, probe) == pytest.approx(0.0, abs=1e-6)
    assert _iv(fused_std.solid, probe) > 0.0


    # Large valid rib_radius (well above the ~15.4 mm unclipped corner-bevel
    # threshold) must stay clipped strictly inside the chamfered flat and
    # never widen the vertex-aligned X extent in either mode.
    for sf in (False, True):
        base_no_rib = HexHubNut(
            hex_across_flats=12.0,
            hex_chamfer=0.5,
            profile="fdm_standard",
            support_free=sf,
        )
        large_rib = HexHubNut(
            hex_across_flats=12.0,
            hex_chamfer=0.5,
            profile="fdm_standard",
            rib_protrusion=0.15,
            rib_radius=25.0,
            support_free=sf,
        )
        assert large_rib.solid.bounding_box().xlen == pytest.approx(
            base_no_rib.solid.bounding_box().xlen, abs=1e-4
        )
        assert large_rib.solid.bounding_box().ylen == pytest.approx(
            12.0 + 2.0 * 0.15, abs=1e-4
        )


def test_hex_hub_rib_validation() -> None:
    with pytest.raises(ValueError, match="rib_protrusion"):
        HexHubNut(rib_protrusion=-0.1)
    with pytest.raises(ValueError, match="rib_radius"):
        HexHubNut(rib_protrusion=0.2, rib_radius=0.25)
    with pytest.raises(ValueError, match="chamfered hex flat half-width"):
        HexHubNut(hex_across_flats=12.0, hex_chamfer=0.5, rib_protrusion=0.15, rib_radius=30.0)
    with pytest.raises(ValueError, match="insufficient flat height"):
        HexHubNut(thickness=4.2, hex_chamfer=0.5, rib_protrusion=1.6, rib_radius=2.0)
    with pytest.raises(ValueError, match="support_free bottom taper height"):
        HexHubNut(hex_across_flats=20.0, thickness=4.0, support_free=True)
    with pytest.raises(ValueError, match="housing_od >= 12.0"):
        HexHubWithBearing(housing_od=10.0, support_free=True)
