# SPDX-License-Identifier: Apache-2.0

"""Tests for vibe_cading.mechanical.threads (ThreadSpec + ScrewThread)."""

from __future__ import annotations

from functools import lru_cache
import math
import time

import pytest
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN
from OCP.gp import gp_Pnt

from tests._geom_probe import box_solid, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.threads import (
    FDM_TRAPEZOIDAL_FLANK_DEG,
    ISO_METRIC_THREADS,
    MIN_TRAPEZOIDAL_FLAT_WIDTH,
    UTS_THREADS,
    ScrewThread,
    ThreadClearance,
    ThreadSpec,
)
from vibe_cading.print_settings import FitGrade, ToleranceProfile
from vibe_cading.protocols import CutterProtocol, JointProtocol, PartProtocol
from vibe_cading.tools.dfam_check import check_overhangs


@lru_cache(maxsize=None)
def _cached_iso_m10_9() -> ScrewThread:
    return ScrewThread.from_iso("M10", length=9.0)


@lru_cache(maxsize=None)
def _cached_fdm_20_12() -> ScrewThread:
    return ScrewThread.from_fdm(20.0, length=12.0, pitch=3.0)


def _analytic_unchamfered_volume(spec: ThreadSpec, length: float) -> float:
    """Exact volume of an unchamfered full-round thread via Cavalieri's principle."""
    r_c = 0.5 * spec.major_diameter
    r_r = 0.5 * spec.minor_diameter
    flank_ratio = 1.0 - spec.crest_flat_ratio - spec.root_flat_ratio
    mean_r2 = (
        (flank_ratio / 3.0) * (r_r * r_r + r_r * r_c + r_c * r_c)
        + spec.crest_flat_ratio * r_c * r_c
        + spec.root_flat_ratio * r_r * r_r
    )
    return math.pi * mean_r2 * length


def _assert_kinematic_mating(
    bolt: Solid,
    nut: Solid,
    spec: ThreadSpec,
    z_lo: float,
    z_hi: float,
) -> None:
    """Falsifiable station sweep: 0 seated interference AND >0 interference at +pitch/2."""
    clf_bolt = BRepClass3d_SolidClassifier(bolt.to_ocp())
    clf_nut = BRepClass3d_SolidClassifier(nut.to_ocp())

    r_root = 0.5 * spec.minor_diameter
    r_crest = 0.5 * spec.major_diameter
    shift_z = 0.5 * spec.pitch

    bolt_in_count = 0
    seated_hits = 0
    pullout_hits = 0

    n_z = 8
    n_th = 6
    n_r = 3
    for iz in range(n_z):
        z = z_lo + (iz + 0.5) * (z_hi - z_lo) / n_z
        for ith in range(n_th):
            th = 2.0 * math.pi * ith / n_th
            ct, st = math.cos(th), math.sin(th)
            for ir in range(n_r):
                r = r_root + (ir + 0.5) * (r_crest - r_root) / n_r
                p = gp_Pnt(r * ct, r * st, z)
                clf_bolt.Perform(p, 1e-6)
                if clf_bolt.State() != TopAbs_IN:
                    continue
                bolt_in_count += 1
                clf_nut.Perform(p, 1e-6)
                if clf_nut.State() == TopAbs_IN:
                    seated_hits += 1
                if z + shift_z < z_hi:
                    p_pull = gp_Pnt(r * ct, r * st, z + shift_z)
                    clf_nut.Perform(p_pull, 1e-6)
                    if clf_nut.State() == TopAbs_IN:
                        pullout_hits += 1

    assert bolt_in_count > 10, f"Sweep found too few bolt interior samples ({bolt_in_count})"
    assert seated_hits == 0, f"Expected 0 seated interference hits, got {seated_hits}"
    min_pullout = max(4, int(0.10 * bolt_in_count))
    assert pullout_hits >= min_pullout, (
        f"Expected >= {min_pullout} axial pull-out hits at +pitch/2 "
        f"(10% of {bolt_in_count} bolt interior samples), got {pullout_hits}"
    )


# ---------------------------------------------------------------------------
# 1. Pure-math ThreadSpec tests
# ---------------------------------------------------------------------------


def test_iso_metric_table_and_iso_68_1_depth():
    expected_keys = {
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8",
        "M10", "M12", "M14", "M16", "M20", "M24",
    }
    assert set(ISO_METRIC_THREADS) == expected_keys

    for key, (major, pitch) in ISO_METRIC_THREADS.items():
        spec = ThreadSpec.iso_metric(key)
        assert spec.major_diameter == pytest.approx(major)
        assert spec.pitch == pytest.approx(pitch)
        assert spec.included_angle_deg == pytest.approx(60.0)
        # Exact ISO 68-1 height: (5/8) * H where H = (sqrt(3)/2) * P
        expected_depth = (5.0 / 8.0) * (math.sqrt(3.0) / 2.0) * pitch
        assert spec.thread_depth == pytest.approx(expected_depth, rel=1e-12)
        assert spec.minor_diameter == pytest.approx(major - 2.0 * expected_depth, rel=1e-12)
        assert spec.pitch_diameter == pytest.approx(
            0.5 * (major + spec.minor_diameter), rel=1e-12
        )
        assert sum(spec.axial_profile_offsets()) == pytest.approx(pitch, rel=1e-12)


def test_iso_metric_parsing_variants():
    s1 = ThreadSpec.iso_metric("m10x1.25")
    assert s1.major_diameter == pytest.approx(10.0)
    assert s1.pitch == pytest.approx(1.25)

    s2 = ThreadSpec.iso_metric("M10×1.5")
    assert s2 == ThreadSpec.iso_metric("M10")

    s3 = ThreadSpec.iso_metric("M10", pitch=1.25)
    assert s3 == s1

    s4 = ThreadSpec.iso_metric("M18x1.5", starts=2, lefthand=True)
    assert s4.major_diameter == pytest.approx(18.0)
    assert s4.pitch == pytest.approx(1.5)
    assert s4.lead == pytest.approx(3.0)
    assert s4.lefthand is True

    with pytest.raises(ValueError, match="Conflicting pitches"):
        ThreadSpec.iso_metric("M10x1.25", pitch=1.5)
    with pytest.raises(ValueError, match="Unknown coarse ISO"):
        ThreadSpec.iso_metric("M18")
    with pytest.raises(ValueError, match="Invalid ISO metric"):
        ThreadSpec.iso_metric("10mm")


def test_uts_table_and_parsing():
    expected_keys = {
        "4-40", "6-32", "8-32", "10-24", "1/4-20", "5/16-18", "3/8-16", "1/2-13",
    }
    assert set(UTS_THREADS) == expected_keys

    s = ThreadSpec.uts("3/8-16")
    assert s.major_diameter == pytest.approx(9.525, rel=1e-6)
    assert s.pitch == pytest.approx(25.4 / 16.0, rel=1e-12)
    assert ThreadSpec.uts('3/8"-16') == s
    assert ThreadSpec.uts("3/8-16 UNC") == s
    assert ThreadSpec.uts("#4-40") == ThreadSpec.uts("4-40")

    with pytest.raises(ValueError, match="Unknown UTS"):
        ThreadSpec.uts("7/16-14")


def test_fdm_trapezoidal_buttress_and_clearance_math():
    fdm = ThreadSpec.fdm(20.0, pitch=3.0)
    assert fdm.lower_flank_deg == pytest.approx(47.5)
    assert fdm.upper_flank_deg == pytest.approx(47.5)
    assert 90.0 - fdm.lower_flank_deg == pytest.approx(42.5)
    assert fdm.included_angle_deg == pytest.approx(95.0)
    assert fdm.radial_shift_for_normal_clearance(0.15) == pytest.approx(
        0.15 / math.sin(math.radians(47.5)), rel=1e-12
    )

    tr30 = ThreadSpec.trapezoidal(16.0, pitch=4.0)
    assert tr30.included_angle_deg == pytest.approx(30.0)
    assert tr30.thread_depth == pytest.approx(2.0, rel=1e-12)
    assert tr30.crest_flat_ratio == pytest.approx(0.3660254, abs=1e-6)
    assert tr30.root_flat_ratio == pytest.approx(0.3660254, abs=1e-6)
    assert tr30.minor_diameter == pytest.approx(12.0, rel=1e-12)

    acme = ThreadSpec.trapezoidal(16.0, pitch=4.0, flank_angle_deg=29.0)
    assert acme.thread_depth == pytest.approx(2.0, rel=1e-12)
    assert acme.crest_flat_ratio == pytest.approx(0.37069, abs=1e-4)

    butt = ThreadSpec.buttress(20.0, pitch=4.0)
    assert butt.lower_flank_deg == pytest.approx(47.5)
    assert butt.upper_flank_deg == pytest.approx(7.0)
    dz_lo, dz_c, dz_hi, dz_r = butt.axial_profile_offsets()
    assert dz_lo > dz_hi
    assert dz_lo + dz_c + dz_hi + dz_r == pytest.approx(4.0, rel=1e-12)
    assert butt.radial_shift_for_normal_clearance(0.10) == pytest.approx(
        0.10 / math.sin(math.radians(7.0)), rel=1e-12
    )

    iso = ThreadSpec.iso_metric("M10")
    assert iso.radial_shift_for_normal_clearance(0.15) == pytest.approx(0.30, rel=1e-12)
    assert iso.lead_angle_deg == pytest.approx(
        math.degrees(math.atan(1.5 / (math.pi * iso.pitch_diameter))), rel=1e-12
    )

    fdm_trap = ThreadSpec.fdm_trapezoidal(30.0, 3.0)
    assert fdm_trap.lower_flank_deg == pytest.approx(FDM_TRAPEZOIDAL_FLANK_DEG)
    assert fdm_trap.upper_flank_deg == pytest.approx(FDM_TRAPEZOIDAL_FLANK_DEG)
    assert fdm_trap.crest_width >= MIN_TRAPEZOIDAL_FLAT_WIDTH
    assert fdm_trap.root_width == pytest.approx(fdm_trap.crest_width, rel=1e-12)
    assert fdm_trap.crest_width == pytest.approx(max(0.45, 0.18 * 3.0), rel=1e-12)

    # Dual radial + axial clearance helper
    assert fdm_trap.radial_shift_for_clearance(0.15, 0.0) == pytest.approx(
        fdm_trap.radial_shift_for_normal_clearance(0.15), rel=1e-12
    )
    ax_shift = fdm_trap.radial_shift_for_clearance(0.05, 0.50)
    expected_ax = 0.50 / (2.0 * math.tan(math.radians(FDM_TRAPEZOIDAL_FLANK_DEG)))
    assert ax_shift == pytest.approx(expected_ax, rel=1e-12)

    axial_heavy = ToleranceProfile(
        name="custom_axial",
        process="fdm",
        free=FitGrade(radial=0.05, axial=0.50),
        slip=FitGrade(radial=0.03, axial=0.20),
        press=FitGrade(radial=0.02, axial=0.10),
    )
    clr = fdm_trap.clearance(axial_heavy, include_axial=True)
    assert isinstance(clr, ThreadClearance)
    assert clr.profile_name == "custom_axial"
    assert clr.radial_clearance == pytest.approx(expected_ax, rel=1e-12)
    assert clr.axial_clearance >= 0.50 - 1e-9
    assert clr.internal_major_diameter == pytest.approx(30.0 + 2.0 * expected_ax, rel=1e-12)
    assert clr.internal_minor_diameter == pytest.approx(
        fdm_trap.minor_diameter + 2.0 * expected_ax, rel=1e-12
    )
    clr_rad_only = fdm_trap.clearance(axial_heavy, include_axial=False)
    assert clr_rad_only.radial_clearance == pytest.approx(
        fdm_trap.radial_shift_for_normal_clearance(0.05), rel=1e-12
    )


def test_thread_spec_and_screw_thread_validation():
    with pytest.raises(ValueError, match="major_diameter"):
        ThreadSpec(0.0, 1.0)
    with pytest.raises(ValueError, match="pitch"):
        ThreadSpec(10.0, -1.0)
    with pytest.raises(ValueError, match="starts"):
        ThreadSpec(10.0, 1.5, starts=0)
    with pytest.raises(ValueError, match="starts"):
        ThreadSpec(10.0, 1.5, starts=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="lower_flank_deg"):
        ThreadSpec(10.0, 1.5, lower_flank_deg=0.0)
    with pytest.raises(ValueError, match="upper_flank_deg"):
        ThreadSpec(10.0, 1.5, upper_flank_deg=89.0)
    with pytest.raises(ValueError, match="crest_flat_ratio"):
        ThreadSpec(10.0, 1.5, crest_flat_ratio=0.0)
    with pytest.raises(ValueError, match="root_flat_ratio"):
        ThreadSpec(10.0, 1.5, root_flat_ratio=0.0)
    with pytest.raises(ValueError, match="0.99"):
        ThreadSpec(10.0, 1.5, crest_flat_ratio=0.5, root_flat_ratio=0.5)
    with pytest.raises(ValueError, match="minor_diameter"):
        ThreadSpec(1.0, 1.5)
    with pytest.raises(ValueError, match="flank_angle_deg"):
        ThreadSpec.trapezoidal(16.0, 4.0, flank_angle_deg=90.0)
    with pytest.raises(ValueError, match="normal_clearance"):
        ThreadSpec.iso_metric("M10").radial_shift_for_normal_clearance(-0.05)

    spec = ThreadSpec.iso_metric("M10")
    with pytest.raises(TypeError, match="ThreadSpec"):
        ScrewThread("M10", 10.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="length"):
        ScrewThread(spec, 0.0)
    with pytest.raises(ValueError, match="fit"):
        ScrewThread(spec, 10.0, fit="press")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="chamfer_ends"):
        ScrewThread(spec, 10.0, chamfer_ends=(True,))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="flat_sides"):
        ScrewThread(spec, 10.0, flat_sides=0.40)
    with pytest.raises(ValueError, match="external_clearance"):
        ScrewThread(spec, 10.0, external_clearance=-0.1)
    with pytest.raises(ValueError, match="external_clearance"):
        ScrewThread(spec, 10.0, external_clearance=4.5)
    with pytest.raises(ValueError, match="overlap"):
        ScrewThread(spec, 10.0).male(overlap=-0.5)
    with pytest.raises(ValueError, match="axial_clearance"):
        spec.radial_shift_for_clearance(0.1, -0.05)
    with pytest.raises(ValueError, match="include_axial"):
        spec.clearance("fdm_standard", include_axial="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="continuous"):
        ScrewThread(spec, 10.0, continuous="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="entry_overcut"):
        ScrewThread(spec, 10.0).to_cutter(entry_overcut=-0.1)
    with pytest.raises(ValueError, match="exit_overcut"):
        ScrewThread(spec, 10.0).to_cutter(exit_overcut=-0.1)


# ---------------------------------------------------------------------------
# 2. Geometry, topology, analytic volume, flat_sides & male() tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "length"),
    [
        (ThreadSpec.iso_metric("M10"), 10.0),
        (ThreadSpec.fdm(20.0, pitch=3.0), 13.5),
        (ThreadSpec.buttress(20.0, pitch=4.0), 14.0),
        (ThreadSpec.trapezoidal(16.0, pitch=4.0), 12.0),
        (ThreadSpec.iso_metric("M12", pitch=1.5, starts=2), 9.0),
    ],
)
def test_unchamfered_volume_matches_analytic_and_is_valid(spec: ThreadSpec, length: float):
    th = ScrewThread(spec, length, chamfer_ends=False)
    s = th.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(length, abs=1e-4)
    assert bb.xmax == pytest.approx(0.5 * spec.major_diameter, abs=5e-3)

    expected_vol = _analytic_unchamfered_volume(spec, length)
    rel_err = abs(s.volume - expected_vol) / expected_vol
    assert rel_err < 0.005, f"Volume err {rel_err:.5%} (actual={s.volume}, expected={expected_vol})"


def test_short_sub_lead_and_asymmetric_chamfer_ends():
    th_short = ScrewThread.from_iso("M10", length=1.0, chamfer_ends=(True, False))
    s_short = th_short.solid
    assert s_short.solid_count == 1
    assert is_valid_solid(s_short)
    bb = s_short.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(1.0, abs=1e-4)

    th_clr = ScrewThread.from_iso("M10", length=6.0, external_clearance=0.2)
    bb_clr = th_clr.solid.bounding_box()
    assert bb_clr.xmax == pytest.approx(4.8, abs=5e-3)


@pytest.mark.parametrize("flat_sides", [0.0, 0.12, 0.22])
def test_flat_sides_and_male_host_union(flat_sides: float):
    th = (
        _cached_iso_m10_9()
        if flat_sides == 0.0
        else ScrewThread.from_iso("M10", length=9.0, flat_sides=flat_sides)
    )
    s = th.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)
    bb = s.bounding_box()
    expected_y = 5.0 * (1.0 - flat_sides)
    assert bb.ymin == pytest.approx(-expected_y, abs=2e-3)
    assert bb.ymax == pytest.approx(expected_y, abs=2e-3)

    # overlap=0 returns same bounds as .solid
    m0 = th.male(overlap=0.0)
    assert m0.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)

    # overlap=1.5 extends root stub into [-1.5, 0] with flush flat_sides
    m = th.male(overlap=1.5)
    assert m.solid_count == 1
    assert is_valid_solid(m)
    mbb = m.bounding_box()
    assert mbb.zmin == pytest.approx(-1.5, abs=1e-4)
    assert mbb.zmax == pytest.approx(9.0, abs=1e-4)
    assert mbb.ymin >= -expected_y - 2e-3
    assert mbb.ymax <= expected_y + 2e-3

    # Clean union onto host flange sitting in Z in [-4, 0]
    host = box_solid(16.0, 16.0, 4.0, center=(0.0, 0.0, -4.0))
    fused = host.union(m)
    assert fused.solid_count == 1
    assert is_valid_solid(fused)


# ---------------------------------------------------------------------------
# 3. Falsifiable kinematic mating tests (seated vs +pitch/2 axial pull-out)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "thread_factory"),
    [
        pytest.param("iso_m10", _cached_iso_m10_9, id="iso_m10"),
        pytest.param(
            "uts_3_8_16",
            lambda: ScrewThread.from_uts("3/8-16", length=9.525),
            id="uts_3_8_16",
        ),
        pytest.param("fdm95_m20", _cached_fdm_20_12, id="fdm95_m20"),
        pytest.param(
            "two_start_m12",
            lambda: ScrewThread.from_iso("M12", length=12.0, pitch=1.5, starts=2),
            id="two_start_m12",
        ),
        pytest.param(
            "lefthand_m10",
            lambda: ScrewThread.from_iso("M10", length=9.0, lefthand=True),
            id="lefthand_m10",
        ),
        pytest.param(
            "buttress_m20",
            lambda: ScrewThread(ThreadSpec.buttress(20.0, pitch=4.0), length=16.0),
            id="buttress_m20",
        ),
    ],
)
def test_kinematic_mating_seated_vs_pullout(label: str, thread_factory):
    thread = thread_factory()
    bolt = thread.solid
    cutter = thread.to_cutter(profile="fdm_standard")
    nut_w = thread.spec.major_diameter + 10.0
    nut_blank = box_solid(nut_w, nut_w, thread.length)
    nut = nut_blank.cut(cutter)

    assert nut.solid_count == 1, f"{label}: nut split into {nut.solid_count} solids"
    assert is_valid_solid(nut), f"{label}: nut failed BRepCheck"

    margin = max(0.5, thread.spec.thread_depth)
    _assert_kinematic_mating(bolt, nut, thread.spec, margin, thread.length - margin)


def test_blind_threaded_hole_cutter():
    thread = _cached_iso_m10_9()
    cutter = thread.to_cutter(profile="fdm_standard", through=False)
    cbb = cutter.bounding_box()
    assert cbb.zmin == pytest.approx(-thread.spec.lead, abs=1e-4)
    assert cbb.zmax == pytest.approx(thread.length, abs=1e-4)

    block = box_solid(20.0, 20.0, thread.length + 5.0)
    part = block.cut(cutter)
    assert part.solid_count == 1
    assert is_valid_solid(part)

    clf = BRepClass3d_SolidClassifier(part.to_ocp())
    # Entry at Z = 0.5 must be open bore
    clf.Perform(gp_Pnt(0.0, 0.0, 0.5), 1e-6)
    assert clf.State() != TopAbs_IN
    # Blind floor at Z = length + 2.5 must remain solid
    clf.Perform(gp_Pnt(0.0, 0.0, thread.length + 2.5), 1e-6)
    assert clf.State() == TopAbs_IN

    _assert_kinematic_mating(thread.solid, part, thread.spec, 1.0, thread.length - 1.0)


# ---------------------------------------------------------------------------
# 4. ToleranceProfile clearances, precedence & safety guard
# ---------------------------------------------------------------------------


def test_profile_clearance_ordering_and_precedence():
    th = ScrewThread.from_iso("M10", length=6.0, profile="resin_precise")
    v_cnc = th.to_cutter(profile="cnc").volume
    v_resin_default = th.to_cutter().volume  # inherits constructor profile="resin_precise"
    v_fdm_slip = th.to_cutter(profile="fdm_standard", fit="slip").volume
    v_fdm_free = th.to_cutter(profile="fdm_standard", fit="free").volume

    assert v_cnc < v_resin_default < v_fdm_free
    assert v_fdm_slip == pytest.approx(v_resin_default, rel=1e-4)
    assert v_fdm_slip < v_fdm_free


def test_clearance_safety_guard_blocks_unprintable_tiny_fdm_thread():
    m3 = ScrewThread.from_iso("M3", length=5.0)
    with pytest.raises(ValueError, match="75%"):
        m3.to_cutter(profile="fdm_standard", fit="free")

    # Finer CNC profile succeeds cleanly on the exact same M3x0.5 thread
    cnc_cutter = m3.to_cutter(profile="cnc", fit="free")
    assert cnc_cutter.solid_count == 1
    assert is_valid_solid(cnc_cutter)


# ---------------------------------------------------------------------------
# 5. DfAM C1 overhang tests (positive control + FDM-safe profiles)
# ---------------------------------------------------------------------------


def test_dfam_c1_overhang_positive_control_and_fdm_safe():
    # Positive control: ISO 60 deg has 60 deg downward flanks -> MUST fail C1
    iso = _cached_iso_m10_9().solid
    c1_iso = check_overhangs(iso)
    assert c1_iso["ok"] is False
    assert c1_iso["non_bridge_area_mm2"] > 50.0

    # FDM 95 deg (42.5 deg flank overhang) -> MUST pass C1 with 0.0 mm2 overhang
    fdm = _cached_fdm_20_12().solid
    c1_fdm = check_overhangs(fdm)
    assert c1_fdm["ok"] is True
    assert c1_fdm["non_bridge_area_mm2"] == 0.0

    # Buttress 47.5/7 deg -> external upright passes C1 with 0.0 mm2 overhang,
    # and cut nut flipped 180 deg also passes C1 with 0.0 mm2 overhang
    butt_th = ScrewThread(ThreadSpec.buttress(20.0, pitch=4.0), length=12.0)
    c1_butt = check_overhangs(butt_th.solid)
    assert c1_butt["ok"] is True
    assert c1_butt["non_bridge_area_mm2"] == 0.0
    butt_nut = box_solid(30.0, 30.0, 12.0).cut(
        butt_th.to_cutter(profile="fdm_standard", fit="slip")
    )
    butt_nut_flipped = butt_nut.rotate("X", 180.0).translate((0.0, 0.0, 12.0))
    c1_butt_nut = check_overhangs(butt_nut_flipped)
    assert c1_butt_nut["ok"] is True
    assert c1_butt_nut["non_bridge_area_mm2"] == 0.0


# ---------------------------------------------------------------------------
# 6. Long 40-turn flat-print bolt performance & validity smoke test
# ---------------------------------------------------------------------------


def test_40_turn_chamfered_flat_bolt_fast_and_valid():
    t0 = time.perf_counter()
    bolt = ScrewThread.from_iso("M10", length=60.0, flat_sides=0.12).solid
    elapsed = time.perf_counter() - t0

    assert bolt.solid_count == 1
    assert is_valid_solid(bolt)
    bb = bolt.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(60.0, abs=1e-4)
    assert bb.ymin == pytest.approx(-4.4, abs=2e-3)
    assert bb.ymax == pytest.approx(4.4, abs=2e-3)
    assert elapsed < 20.0, f"40-turn bolt took unexpectedly long: {elapsed:.2f}s"


def test_continuous_phase_offset_and_custom_overcuts_mating():
    """Continuous seam-free ScrewThread supports multi-start, lefthand, flat_sides, phase_offset_z, and custom overcuts."""
    z_off = 1.73
    for spec in (
        ThreadSpec.fdm_trapezoidal(24.0, 3.0),
        ThreadSpec.fdm_trapezoidal(24.0, 2.5, starts=2, lefthand=True),
    ):
        ext_th = ScrewThread(spec, 9.0, chamfer_ends=(True, True), continuous=True)
        ext = ext_th.solid.translate((0.0, 0.0, z_off))
        assert ext.solid_count == 1 and is_valid_solid(ext)

        cutter = ScrewThread(spec, 12.0, continuous=True).to_cutter(
            profile="fdm_standard",
            through=True,
            include_axial=True,
            chamfer_ends=(True, True),
            phase_offset_z=z_off,
            entry_overcut=0.5,
            exit_overcut=0.5,
        )
        cbb = cutter.bounding_box()
        assert cbb.zmin == pytest.approx(-0.5, abs=1e-4)
        assert cbb.zmax == pytest.approx(12.5, abs=1e-4)

        nut = box_solid(34.0, 34.0, 12.0).cut(cutter)
        assert nut.solid_count == 1 and is_valid_solid(nut)
        _assert_kinematic_mating(ext, nut, spec, z_off + 1.0, z_off + 8.0)

    # Continuous mode with flat_sides + entry_overcut=0.0 edge case
    flat_c = ScrewThread.from_fdm_trapezoidal(
        20.0, 9.0, pitch=3.0, flat_sides=0.12, continuous=True
    ).solid
    assert flat_c.solid_count == 1 and is_valid_solid(flat_c)
    assert flat_c.bounding_box().ymax == pytest.approx(10.0 * 0.88, abs=2e-3)

    zero_ov_cutter = ScrewThread.from_fdm_trapezoidal(20.0, 9.0, pitch=3.0).to_cutter(
        profile="fdm_standard",
        through=True,
        chamfer_ends=(True, True),
        entry_overcut=0.0,
        exit_overcut=0.0,
    )
    assert zero_ov_cutter.solid_count == 1 and is_valid_solid(zero_ov_cutter)
    zbb = zero_ov_cutter.bounding_box()
    assert zbb.zmin == pytest.approx(0.0, abs=1e-4)
    assert zbb.zmax == pytest.approx(9.0, abs=1e-4)

    # Explicit chamfer_bottom override is honored even when overlap == 0.0
    th_ch = ScrewThread.from_fdm_trapezoidal(20.0, 9.0, pitch=3.0, chamfer_ends=(True, True))
    m_ch_true = th_ch.male(overlap=0.0, chamfer_bottom=True)
    m_ch_false = th_ch.male(overlap=0.0, chamfer_bottom=False)
    assert m_ch_false.solid_count == 1 and is_valid_solid(m_ch_false)
    assert m_ch_false.volume > m_ch_true.volume + 1.0


@pytest.mark.parametrize("length", [8.0, 9.0, 13.7])
def test_continuous_swapped_buttress_phased_matches_tiled_and_mates(length: float):
    """Regression: continuous=True sequential end-chamfering on swapped-flank buttress never corrupts volume."""
    spec = ThreadSpec.buttress(20.0, 4.0, lower_flank_deg=7.0, upper_flank_deg=47.5)
    ph = 1.1
    cont_th = ScrewThread(spec, length, continuous=True, phase_offset_z=ph)
    tiled = ScrewThread(spec, length, continuous=False, phase_offset_z=ph).solid
    cont = cont_th.solid
    unchamf = ScrewThread(
        spec, length, chamfer_ends=False, continuous=True, phase_offset_z=ph
    ).solid

    assert cont.solid_count == 1 and is_valid_solid(cont)
    assert cont.volume < unchamf.volume
    assert cont.volume == pytest.approx(tiled.volume, rel=1e-3)

    if length == 8.0:
        cutter = cont_th.to_cutter(profile="fdm_standard", fit="slip")
        nut = box_solid(30.0, 30.0, length).cut(cutter)
        assert nut.solid_count == 1 and is_valid_solid(nut)
        assert (cont.intersect(nut).volume if not cont.intersect(nut).is_empty else 0.0) < 1e-4
        _assert_kinematic_mating(cont, nut, spec, 1.5, length - 1.5)


# ---------------------------------------------------------------------------
# 7. Protocol conformance & demo() smoke test
# ---------------------------------------------------------------------------


def test_protocols_and_demo():
    th = ScrewThread.from_iso("M10", length=12.0)
    assert isinstance(th, PartProtocol)
    assert isinstance(th, CutterProtocol)
    assert isinstance(th, JointProtocol)

    pieces = ScrewThread.demo()
    assert len(pieces) == 4
    names = set()
    for solid, name, color in pieces:
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1
        assert is_valid_solid(solid)
        assert isinstance(name, str) and name
        assert color
        names.add(name)
    assert len(names) == 4
