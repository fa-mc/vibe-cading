# SPDX-License-Identifier: Apache-2.0

"""TechnicPinHole — profile-aware bore-diameter regression net.

Pins the post-2026-05-26 refactor contract: the round pin-hole bore
follows ``profile.<fit>.radial`` (default ``fit="slip"``), mirroring
``TechnicAxleHole``'s shape.  The 27-leaf-float T9b snapshot in
``tests/test_tolerance_profile.py`` pins the ``_FALLBACK_PROFILES``
data; *this* test file pins the consumer plumbing — independent
regression surfaces, deliberately.

A regression that flips the default ``fit`` (e.g. ``"slip"`` →
``"press"``) silently tightens every printed pin hole library-wide;
the per-grade matrix in :func:`test_pin_hole_consumes_slip_radial`
fails loudly when that happens.
"""

import math

import pytest

from tests._geom_probe import SolidProbe, box_solid, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DEPTH,
    TECHNIC_PIN_CB_DIAMETER,
    TECHNIC_PIN_TEARDROP_CAP_OFFSET,
    TechnicPinHole,
    _VALUE_DOC,
)
from vibe_cading.print_settings import get_profile
from vibe_cading.tools.dfam_check import run_dfam_check


# ── Pinned per-profile bore-diameter matrix (load-bearing snapshot) ──────────
#
# These three values are the contract a default-``fit`` regression would
# violate.  Pre-computed against live ``_FALLBACK_PROFILES.<profile>.slip.radial``:
#
#   fdm_standard.slip.radial = 0.05  →  4.80 + 2 * 0.05 = 4.90 mm
#   resin_precise.slip.radial = 0.03 →  4.80 + 2 * 0.03 = 4.86 mm
#   cnc.slip.radial = 0.01           →  4.80 + 2 * 0.01 = 4.82 mm
#
# A default ``fit="free"`` regression would resolve to 5.10/4.90/4.84 on
# fdm_standard/resin_precise/cnc; a ``fit="press"`` regression resolves
# to 4.88/4.84/4.80.  Either fails this matrix loudly.
_PINNED_SLIP_BORE: dict[str, float] = {
    "fdm_standard":  4.90,
    "resin_precise": 4.86,
    "cnc":           4.82,
}


# ── 1. Per-profile bore snapshot (FR1, FR3) ──────────────────────────────────


@pytest.mark.parametrize("profile_name", list(_PINNED_SLIP_BORE.keys()))
def test_pin_hole_consumes_slip_radial(profile_name: str) -> None:
    """Default-path bore = PIN_HOLE_DIAMETER + 2 * profile.slip.radial.

    Pins the per-shipped-profile matrix and acts as the default-fit
    regression net: a flip from ``"slip"`` to any other grade fails this
    test on every profile.
    """
    profile = get_profile(profile_name)
    expected = PIN_HOLE_DIAMETER + 2 * profile.slip.radial
    cutter = TechnicPinHole(depth=8.0, profile=profile)

    assert math.isclose(cutter.diameter, expected, abs_tol=1e-9), (
        f"{profile_name}: expected default-fit bore {expected:.4f} mm, "
        f"got {cutter.diameter:.4f} mm"
    )
    # Defense-in-depth: also assert the pinned snapshot value.  If
    # _FALLBACK_PROFILES drifts, T9b in tests/test_tolerance_profile.py
    # fires first; this assertion catches the rare case where T9b is
    # also updated but the consumer formula regresses simultaneously.
    assert math.isclose(cutter.diameter, _PINNED_SLIP_BORE[profile_name], abs_tol=1e-9), (
        f"{profile_name}: pinned-bore snapshot mismatch — "
        f"expected {_PINNED_SLIP_BORE[profile_name]:.4f} mm, got {cutter.diameter:.4f} mm"
    )


# ── 2. fit= grade selector (FR2) ─────────────────────────────────────────────


@pytest.mark.parametrize("fit", ["free", "slip", "press"])
def test_pin_hole_fit_grade_selector(fit: str) -> None:
    """fit= kwarg selects the FitGrade off the resolved profile."""
    profile = get_profile("fdm_standard")
    expected = PIN_HOLE_DIAMETER + 2 * getattr(profile, fit).radial
    cutter = TechnicPinHole(depth=8.0, fit=fit, profile=profile)

    assert math.isclose(cutter.diameter, expected, abs_tol=1e-9), (
        f"fit={fit!r}: expected bore {expected:.4f} mm, "
        f"got {cutter.diameter:.4f} mm"
    )


# ── 3. Explicit diameter= bypasses profile widening (FR6 / Q1) ───────────────


def test_pin_hole_explicit_diameter_bypasses_profile() -> None:
    """An explicit ``diameter=`` value wins as-is — no profile widening."""
    cutter = TechnicPinHole(depth=8.0, diameter=5.0, profile=get_profile("fdm_standard"))
    assert cutter.diameter == 5.0, (
        f"Explicit diameter=5.0 must win as-is; got {cutter.diameter}"
    )


# ── 4. .standard() forwards fit + profile kwargs (FR5) ───────────────────────


def test_pin_hole_standard_forwards_profile() -> None:
    """``TechnicPinHole.standard(depth, profile=...)`` flows profile through.

    Without this forwarding, a caller asking for the standard pin hole on
    a non-default profile would have to duplicate every ``.standard()``
    default just to pass ``profile=``.
    """
    cutter = TechnicPinHole.standard(depth=8.0, profile="resin_precise")
    expected = PIN_HOLE_DIAMETER + 2 * get_profile("resin_precise").slip.radial
    assert math.isclose(cutter.diameter, expected, abs_tol=1e-9), (
        f".standard() must forward profile=; expected {expected:.4f} mm, "
        f"got {cutter.diameter:.4f} mm"
    )
    # Same value as the pinned snapshot row for resin_precise.
    assert math.isclose(cutter.diameter, _PINNED_SLIP_BORE["resin_precise"], abs_tol=1e-9)


# ── 5. counterbore_ends — which rims are flanged ─────────────────────────────


def _rim_radius_at(cutter: TechnicPinHole, z: float) -> float:
    """Outer radius of the cutter solid at height ``z``."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    slab = Solid(
        BRepPrimAPI_MakeBox(
            gp_Pnt(-20.0, -20.0, z - 0.01),
            gp_Pnt(20.0, 20.0, z + 0.01),
        ).Shape()
    )
    sl = cutter.to_cutter().intersect(slab)
    return sl.bounding_box().xlen / 2.0


def test_counterbore_ends_default_is_both_and_unchanged() -> None:
    """The default must stay the through-hole shape, byte-for-byte.

    Every pre-existing caller relies on it; a changed default would silently
    reshape holes across the whole repo.
    """
    cb_r = TechnicPinHole.DEFAULT_CB_DIAMETER / 2
    c = TechnicPinHole.standard(depth=8.0)
    assert c.counterbore_ends == "both"
    assert math.isclose(_rim_radius_at(c, 0.5), cb_r, abs_tol=0.05)
    assert math.isclose(_rim_radius_at(c, 7.5), cb_r, abs_tol=0.05)


def test_counterbore_ends_entry_flanges_only_the_mouth() -> None:
    """``"entry"`` is the blind-hole shape (LDraw ``connhol3``).

    Falsifier: if the far counterbore were still cut, the reading at the deep
    end would be the counterbore radius rather than the bore radius. That is
    exactly the defect this option exists to remove — a Ø6.2 flange hollowing
    out the material immediately behind a blind hole's floor.
    """
    c = TechnicPinHole.standard(depth=8.0, counterbore_ends="entry")
    cb_r = TechnicPinHole.DEFAULT_CB_DIAMETER / 2
    assert math.isclose(_rim_radius_at(c, 0.5), cb_r, abs_tol=0.05), (
        "the entry rim must still be counterbored"
    )
    assert math.isclose(_rim_radius_at(c, 7.5), c.diameter / 2, abs_tol=0.05), (
        "the deep end must be the plain bore, not a counterbore"
    )


def test_counterbore_ends_none_is_a_plain_bore() -> None:
    c = TechnicPinHole.standard(depth=8.0, counterbore_ends="none")
    for z in (0.5, 4.0, 7.5):
        assert math.isclose(_rim_radius_at(c, z), c.diameter / 2, abs_tol=0.05)


def test_counterbore_ends_rejects_an_unknown_token() -> None:
    with pytest.raises(ValueError, match="counterbore_ends"):
        TechnicPinHole(depth=8.0, counterbore_ends="top")


# ── 6. Opt-in FDM printability: counterbore_chamfer & teardrop ───────────────


def test_fdm_options_default_equivalence_and_value_doc() -> None:
    """Default options match explicit 'none' byte-for-byte / volume-identically; _VALUE_DOC keys match."""
    default_h = TechnicPinHole.standard(depth=8.0, profile="fdm_standard")
    explicit_none = TechnicPinHole.standard(
        depth=8.0,
        profile="fdm_standard",
        counterbore_chamfer="none",
        teardrop="none",
    )
    assert default_h.counterbore_chamfer == "none"
    assert default_h.teardrop == "none"
    assert default_h.teardrop_cap_offset == pytest.approx(TECHNIC_PIN_TEARDROP_CAP_OFFSET)
    assert default_h.to_cutter().volume == pytest.approx(explicit_none.to_cutter().volume, rel=1e-12)
    assert default_h.to_cutter().cut(explicit_none.to_cutter()).volume == pytest.approx(0.0, abs=1e-9)
    assert explicit_none.to_cutter().cut(default_h.to_cutter()).volume == pytest.approx(0.0, abs=1e-9)

    # _VALUE_DOC entries stay aligned with allowed Literal tokens (engine_api R8b).
    assert set(_VALUE_DOC["TechnicPinHole.counterbore_chamfer"]) == {
        "none", "entry", "far", "both",
    }
    assert set(_VALUE_DOC["TechnicPinHole.teardrop"]) == {
        "none", "pointed", "truncated",
    }


@pytest.mark.parametrize("chamfer", ["entry", "far", "both"])
def test_counterbore_chamfer_geometry_and_exact_45deg_cone(chamfer: str) -> None:
    """45 deg internal cone(s) preserve full 1.0 mm counterbore seats and exact radius slope."""
    h = TechnicPinHole.standard(
        depth=8.0,
        profile="fdm_standard",
        counterbore_ends="both",
        counterbore_chamfer=chamfer,
    )
    sol = h.to_cutter()
    assert sol.solid_count == 1 and is_valid_solid(sol)

    r_cb = TECHNIC_PIN_CB_DIAMETER / 2.0  # 3.10
    r_b = h.diameter / 2.0                # 2.45
    cb = TECHNIC_PIN_CB_DEPTH             # 1.00
    cone_h = r_cb - r_b                   # 0.65
    probe = SolidProbe(sol)

    def _r_at(z: float) -> float:
        ivs = probe.ray_intervals((0.0, 0.0, z), (1.0, 0.0, 0.0), 0.0, 5.0)
        assert len(ivs) == 1
        return ivs[0][1]

    # Full 1.0 mm cylindrical counterbores remain intact at both ends.
    assert _r_at(0.50) == pytest.approx(r_cb, abs=1e-3)
    assert _r_at(0.99) == pytest.approx(r_cb, abs=1e-3)
    assert _r_at(7.01) == pytest.approx(r_cb, abs=1e-3)
    assert _r_at(7.50) == pytest.approx(r_cb, abs=1e-3)
    # Mid-bore stays exact bore radius.
    assert _r_at(4.00) == pytest.approx(r_b, abs=1e-3)

    # Entry transition (Z = 1.00 .. 1.65): 45 deg cone iff chamfer in ("entry", "both").
    z_entry_mid = cb + 0.5 * cone_h
    if chamfer in ("entry", "both"):
        assert _r_at(z_entry_mid) == pytest.approx(r_cb - 0.5 * cone_h, abs=1e-3)
        assert _r_at(cb + cone_h + 0.05) == pytest.approx(r_b, abs=1e-3)
    else:
        assert _r_at(cb + 0.05) == pytest.approx(r_b, abs=1e-3)

    # Far transition (Z = 6.35 .. 7.00): 45 deg cone iff chamfer in ("far", "both").
    z_far_mid = (8.0 - cb) - 0.5 * cone_h
    if chamfer in ("far", "both"):
        assert _r_at(z_far_mid) == pytest.approx(r_cb - 0.5 * cone_h, abs=1e-3)
        assert _r_at(8.0 - cb - cone_h - 0.05) == pytest.approx(r_b, abs=1e-3)
    else:
        assert _r_at(8.0 - cb - 0.05) == pytest.approx(r_b, abs=1e-3)

    # Analytic volume matches cylinder + counterbores + 45 deg frustum(s).
    v_base = TechnicPinHole.standard(depth=8.0, profile="fdm_standard").to_cutter().volume
    v_cone_extra = (math.pi * cone_h / 3.0) * (r_cb**2 + r_cb * r_b + r_b**2) - math.pi * r_b**2 * cone_h
    n_cones = 2 if chamfer == "both" else 1
    assert sol.volume == pytest.approx(v_base + n_cones * v_cone_extra, rel=1e-4)


def test_counterbore_chamfer_entry_only_blind_hole() -> None:
    """``counterbore_ends='entry', counterbore_chamfer='entry'`` builds cleanly."""
    h = TechnicPinHole.standard(
        depth=8.0,
        profile="fdm_standard",
        counterbore_ends="entry",
        counterbore_chamfer="entry",
    )
    sol = h.to_cutter()
    assert sol.solid_count == 1 and is_valid_solid(sol)
    probe = SolidProbe(sol)
    assert probe.ray_intervals((0.0, 0.0, 0.5), (1.0, 0.0, 0.0), 0.0, 5.0)[0][1] == pytest.approx(3.10, abs=1e-3)
    assert probe.ray_intervals((0.0, 0.0, 1.3), (1.0, 0.0, 0.0), 0.0, 5.0)[0][1] == pytest.approx(2.80, abs=1e-3)
    assert probe.ray_intervals((0.0, 0.0, 7.5), (1.0, 0.0, 0.0), 0.0, 5.0)[0][1] == pytest.approx(h.diameter / 2.0, abs=1e-3)


def test_counterbore_chamfer_validation_errors() -> None:
    """Invalid counterbore_chamfer tokens, missing CBs, or colliding cones raise ValueError."""
    with pytest.raises(ValueError, match="counterbore_chamfer"):
        TechnicPinHole(depth=8.0, counterbore_chamfer="top")
    with pytest.raises(ValueError, match="active counterbore"):
        TechnicPinHole(depth=8.0, counterbore_depth=0.0, counterbore_chamfer="entry")
    with pytest.raises(ValueError, match="active counterbore"):
        TechnicPinHole(depth=8.0, counterbore_ends="none", counterbore_chamfer="entry")
    with pytest.raises(ValueError, match="far counterbore"):
        TechnicPinHole(depth=8.0, counterbore_ends="entry", counterbore_chamfer="far")
    with pytest.raises(ValueError, match="far counterbore"):
        TechnicPinHole(depth=8.0, counterbore_ends="entry", counterbore_chamfer="both")
    with pytest.raises(ValueError, match="counterbore_diameter"):
        TechnicPinHole(depth=8.0, diameter=6.2, counterbore_diameter=6.2, counterbore_chamfer="entry")
    with pytest.raises(ValueError, match="axial bore span"):
        # avail_span = 3.0 - 2.0 = 1.0 < 2 * 0.65 = 1.30
        TechnicPinHole.standard(depth=3.0, profile="fdm_standard", counterbore_chamfer="both")
    with pytest.raises(ValueError, match="axial bore span"):
        # avail_span = 2.5 - 2.0 = 0.5 < 0.65
        TechnicPinHole.standard(depth=2.5, profile="fdm_standard", counterbore_chamfer="entry")


@pytest.mark.parametrize("mode", ["pointed", "truncated"])
def test_teardrop_geometry_apex_clearance_and_cap_width(mode: str) -> None:
    """Teardrop apex points along +Y, encloses 100% of nominal circle r, and has exact cap width."""
    cap_offset = 0.20
    h = TechnicPinHole.standard(
        depth=8.0,
        profile="fdm_standard",
        counterbore_ends="both",
        teardrop=mode,
        teardrop_cap_offset=cap_offset,
    )
    sol = h.to_cutter()
    assert sol.solid_count == 1 and is_valid_solid(sol)
    probe = SolidProbe(sol)

    for z, r in ((0.5, TECHNIC_PIN_CB_DIAMETER / 2.0), (4.0, h.diameter / 2.0), (7.5, TECHNIC_PIN_CB_DIAMETER / 2.0)):
        # Bottom (-Y) and horizontal (±X) directions match nominal circle radius r.
        for d in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)):
            ivs = probe.ray_intervals((0.0, 0.0, z), d, 0.0, 6.0)
            assert ivs[0][1] == pytest.approx(r, abs=1e-3)

        # +Y apex reaches r*sqrt(2) (pointed) or r + cap_offset (truncated).
        y_top = probe.ray_intervals((0.0, 0.0, z), (0.0, 1.0, 0.0), 0.0, 6.0)[0][1]
        if mode == "pointed":
            assert y_top == pytest.approx(r * math.sqrt(2.0), abs=1e-3)
        else:
            expected_y_cap = r + cap_offset
            expected_u_cap = r * (math.sqrt(2.0) - 1.0) - cap_offset
            assert y_top == pytest.approx(expected_y_cap, abs=1e-3)
            # Measure truncated flat-cap half-width just below y_cap.
            x_cap_half = probe.ray_intervals(
                (0.0, expected_y_cap - 0.01, z), (1.0, 0.0, 0.0), 0.0, 4.0
            )[0][1]
            assert x_cap_half == pytest.approx(expected_u_cap + 0.01, abs=1e-3)

        # 100% clearance of full nominal circle of radius r across all angles.
        for deg in range(0, 360, 15):
            ang = math.radians(deg)
            assert probe.contains(((r - 0.01) * math.cos(ang), (r - 0.01) * math.sin(ang), z))


def test_teardrop_validation_and_mutual_exclusion_errors() -> None:
    """Invalid teardrop tokens, out-of-range cap offsets, and chamfer+teardrop combos raise ValueError."""
    with pytest.raises(ValueError, match="teardrop"):
        TechnicPinHole(depth=8.0, teardrop="flat")
    with pytest.raises(ValueError, match="teardrop_cap_offset"):
        TechnicPinHole.standard(depth=8.0, teardrop="truncated", teardrop_cap_offset=0.0)
    with pytest.raises(ValueError, match="teardrop_cap_offset"):
        TechnicPinHole.standard(depth=8.0, teardrop="truncated", teardrop_cap_offset=-0.1)
    with pytest.raises(ValueError, match="teardrop_cap_offset"):
        TechnicPinHole.standard(depth=8.0, teardrop="truncated", teardrop_cap_offset=True)
    with pytest.raises(ValueError, match="teardrop_cap_offset"):
        # Exceeds r_bore * (sqrt(2) - 1) ≈ 1.015 mm
        TechnicPinHole.standard(depth=8.0, profile="fdm_standard", teardrop="truncated", teardrop_cap_offset=1.05)
    with pytest.raises(ValueError, match="cannot be combined"):
        TechnicPinHole.standard(depth=8.0, counterbore_chamfer="entry", teardrop="truncated")
    with pytest.raises(ValueError, match="cannot be combined"):
        TechnicPinHole.standard(depth=8.0, counterbore_chamfer="far", teardrop="pointed")


def test_dfam_block_with_chamfer_and_horizontal_truncated_teardrop() -> None:
    """DfAM check passes C1=0 and C2 ok=True on FDM pin-hole blocks, with positive controls."""
    # 1. Vertical bed-opening counterbore: positive control ("none" fails C2) vs "entry" (passes).
    blk_v = box_solid(14.0, 14.0, 8.0, centered=(True, True, False))
    plain_v = blk_v.cut(
        TechnicPinHole.standard(depth=8.0, profile="fdm_standard", counterbore_chamfer="none").to_cutter()
    )
    rep_plain_v = run_dfam_check(plain_v, checks=["c1", "c2"])
    assert not rep_plain_v["checks"]["c2"]["ok"], "Positive control: plain bed-opening CB must fail C2"

    chamf_v = blk_v.cut(
        TechnicPinHole.standard(depth=8.0, profile="fdm_standard", counterbore_chamfer="entry").to_cutter()
    )
    rep_chamf_v = run_dfam_check(chamf_v, checks=["topology", "c1", "c2", "c5"])
    assert rep_chamf_v["checks"]["topology"]["ok"]
    assert rep_chamf_v["checks"]["c1"]["ok"]
    assert rep_chamf_v["checks"]["c1"]["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert rep_chamf_v["checks"]["c2"]["ok"]
    assert rep_chamf_v["checks"]["c2"]["failed_count"] == 0
    assert rep_chamf_v["checks"]["c5"]["ok"]

    # 2. Horizontal pin hole: positive control ("none" fails C1) vs "truncated" (+Y -> +Z UP, passes C1 & C2).
    blk_h = box_solid(8.0, 14.0, 14.0, centered=(True, True, False))
    plain_h_cutter = (
        TechnicPinHole.standard(depth=8.02, profile="fdm_standard", teardrop="none")
        .to_cutter()
        .rotate("Z", 90.0)
        .rotate("Y", 90.0)
        .translate((-4.0, 0.0, 7.0))
    )
    rep_plain_h = run_dfam_check(blk_h.cut(plain_h_cutter), checks=["c1"])
    assert rep_plain_h["checks"]["c1"]["non_bridge_area_mm2"] > 1.0, (
        "Positive control: round horizontal bore must trigger C1 cylinder overhang"
    )

    td_h_cutter = (
        TechnicPinHole.standard(depth=8.02, profile="fdm_standard", teardrop="truncated")
        .to_cutter()
        .rotate("Z", 90.0)
        .rotate("Y", 90.0)
        .translate((-4.0, 0.0, 7.0))
    )
    rep_td_h = run_dfam_check(blk_h.cut(td_h_cutter), checks=["topology", "c1", "c2", "c5"])
    assert rep_td_h["checks"]["topology"]["ok"]
    assert rep_td_h["checks"]["c1"]["ok"]
    assert rep_td_h["checks"]["c1"]["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-6)
    assert rep_td_h["checks"]["c2"]["ok"]
    assert rep_td_h["checks"]["c2"]["failed_count"] == 0
    assert rep_td_h["checks"]["c5"]["ok"]
