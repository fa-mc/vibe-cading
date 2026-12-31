# SPDX-License-Identifier: Apache-2.0

"""Tests for opt-in 3D helical threads and expanded printable fastener sizes."""

from __future__ import annotations

import math

import pytest
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN
from OCP.gp import gp_Pnt

from tests._geom_probe import box_solid, is_valid_solid
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.nuts.metric import (
    MetricHexNut,
    MetricNylocNut,
    MetricSquareNut,
)
from vibe_cading.mechanical.screws.constants import IMPERIAL_SIZES, METRIC_SIZES
from vibe_cading.mechanical.screws.drives import TorxDrive
from vibe_cading.mechanical.screws.imperial import ImperialMachineScrew
from vibe_cading.mechanical.screws.metric import MetricMachineScrew
from vibe_cading.mechanical.screws.setscrew import SET_SCREW_SIZES, SetScrew
from vibe_cading.mechanical.threads import ThreadSpec


def _assert_kinematic_mating(
    bolt: Solid,
    female: Solid,
    spec: ThreadSpec,
    z_lo: float,
    z_hi: float,
) -> None:
    """Falsifiable station sweep: 0 seated overlap AND >0 axial pull-out overlap at +pitch/2."""
    clf_bolt = BRepClass3d_SolidClassifier(bolt.to_ocp())
    clf_female = BRepClass3d_SolidClassifier(female.to_ocp())

    r_root = 0.5 * spec.minor_diameter
    r_crest = 0.5 * spec.major_diameter
    shift_z = 0.5 * spec.pitch

    bolt_in_count = 0
    seated_hits = 0
    pullout_hits = 0

    n_z = 6
    n_th = 6
    n_r = 2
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
                clf_female.Perform(p, 1e-6)
                if clf_female.State() == TopAbs_IN:
                    seated_hits += 1
                if z + shift_z < z_hi:
                    p_pull = gp_Pnt(r * ct, r * st, z + shift_z)
                    clf_female.Perform(p_pull, 1e-6)
                    if clf_female.State() == TopAbs_IN:
                        pullout_hits += 1

    assert bolt_in_count >= 10, f"Sweep found too few bolt interior samples ({bolt_in_count})"
    assert seated_hits == 0, f"Expected 0 seated interference hits, got {seated_hits}"
    min_pullout = max(3, int(0.10 * bolt_in_count))
    assert pullout_hits >= min_pullout, (
        f"Expected >= {min_pullout} axial pull-out hits at +pitch/2 "
        f"(10% of {bolt_in_count} bolt interior samples), got {pullout_hits}"
    )


def _assert_shaft_flat_sides_clipped(
    solid: Solid,
    *,
    z_probe: float,
    pitch: float,
    y_half: float,
) -> None:
    """Sweep one full pitch along Z to confirm ``±Y`` shaft flats clip cleanly at ``±y_half``."""
    clf = BRepClass3d_SolidClassifier(solid.to_ocp())
    pos_in = 0
    neg_in = 0
    pos_out = 0
    neg_out = 0
    n_z = 12
    for i in range(n_z):
        z = z_probe + (i + 0.5) * pitch / n_z
        clf.Perform(gp_Pnt(0.0, y_half - 0.10, z), 1e-6)
        if clf.State() == TopAbs_IN:
            pos_in += 1
        clf.Perform(gp_Pnt(0.0, -(y_half - 0.10), z), 1e-6)
        if clf.State() == TopAbs_IN:
            neg_in += 1
        clf.Perform(gp_Pnt(0.0, y_half + 0.10, z), 1e-6)
        if clf.State() == TopAbs_IN:
            pos_out += 1
        clf.Perform(gp_Pnt(0.0, -(y_half + 0.10), z), 1e-6)
        if clf.State() == TopAbs_IN:
            neg_out += 1

    assert pos_in >= 1 and neg_in >= 1, (
        f"Expected solid thread crests inside ±y_half={y_half:.3f}, got +Y={pos_in}, -Y={neg_in}"
    )
    assert pos_out == 0 and neg_out == 0, (
        f"Expected shaft clipped outside ±y_half={y_half:.3f}, got +Y={pos_out}, -Y={neg_out}"
    )


# ---------------------------------------------------------------------------
# 1. Default render_threads=False backward compatibility & expanded size tables
# ---------------------------------------------------------------------------


def test_default_render_threads_false_unchanged_and_smooth():
    m10 = MetricMachineScrew.from_size("M10", 20, head_type="socket")
    assert m10.render_threads is False
    assert m10.pitch == pytest.approx(1.5)
    s_m10 = m10.solid
    assert s_m10.solid_count == 1
    assert is_valid_solid(s_m10)
    bb = s_m10.bounding_box()
    assert bb.zmin == pytest.approx(-20.0, abs=1e-4)
    assert bb.zmax == pytest.approx(10.0, abs=1e-4)

    imp = ImperialMachineScrew.from_size("3/8-16", 20, head_type="socket")
    assert imp.render_threads is False
    assert imp.pitch == pytest.approx(25.4 / 16.0)
    s_imp = imp.solid
    assert s_imp.solid_count == 1
    assert is_valid_solid(s_imp)

    grub = SetScrew.from_size("M8", 12)
    assert grub.render_threads is False
    assert grub.pitch == pytest.approx(1.25)
    s_grub = grub.solid
    assert s_grub.solid_count == 1
    assert s_grub.volume == pytest.approx(math.pi * 4.0 * 4.0 * 12.0, rel=1e-5)

    for cls in (MetricHexNut, MetricNylocNut, MetricSquareNut):
        nut = cls.from_size("M10")
        assert nut.render_threads is False
        assert nut.pitch == pytest.approx(1.5)
        s_nut = nut.solid
        assert s_nut.solid_count == 1
        assert is_valid_solid(s_nut)


@pytest.mark.parametrize("size", ["M6", "M8", "M10", "M12"])
def test_expanded_metric_sizes_and_torx_drives(size: str):
    assert "pitch" in METRIC_SIZES[size]
    assert "pitch" in SET_SCREW_SIZES[size]
    screw = MetricMachineScrew.from_size(size, 20, head_type="socket", drive_type="torx")
    assert isinstance(screw.drive, TorxDrive)
    s = screw.solid
    assert s.solid_count == 1
    assert is_valid_solid(s)


@pytest.mark.parametrize("torx_size", ["T40", "T50", "T55"])
def test_expanded_torx_drives(torx_size: str):
    cutter = TorxDrive.from_size(torx_size).to_cutter()
    assert isinstance(cutter, Solid)
    assert cutter.solid_count == 1
    assert is_valid_solid(cutter)


# ---------------------------------------------------------------------------
# 2. Opt-in render_threads=True on Metric, Imperial, SetScrew, and Nuts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("head_type", ["socket", "flat", "pan"])
@pytest.mark.parametrize("flat_sides", [0.0, 0.12])
def test_metric_screw_render_threads_and_flat_sides(head_type: str, flat_sides: float):
    screw = MetricMachineScrew.from_size(
        "M10",
        25.0,
        head_type=head_type,
        drive_type="hex",
        render_threads=True,
        flat_sides=flat_sides,
    )
    s = screw.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(-25.0, abs=1e-4)
    expected_zmax = 0.0 if head_type == "flat" else screw.head_height
    assert bb.zmax == pytest.approx(expected_zmax, abs=1e-4)

    if flat_sides > 0.0:
        _assert_shaft_flat_sides_clipped(
            s,
            z_probe=-15.0,
            pitch=screw.pitch,
            y_half=0.5 * screw.major_diameter * (1.0 - flat_sides),
        )


@pytest.mark.parametrize("size", ["5/16-18", "3/8-16"])
@pytest.mark.parametrize("head_type", ["socket", "flat", "pan"])
def test_imperial_screw_render_threads_and_flat_sides(size: str, head_type: str):
    flat_sides = 0.12 if size == "3/8-16" else 0.0
    screw = ImperialMachineScrew.from_size(
        size,
        25.0,
        head_type=head_type,
        render_threads=True,
        flat_sides=flat_sides,
    )
    s = screw.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(-25.0, abs=1e-4)
    expected_zmax = 0.0 if head_type == "flat" else screw.head_height
    assert bb.zmax == pytest.approx(expected_zmax, abs=1e-4)

    if flat_sides > 0.0:
        _assert_shaft_flat_sides_clipped(
            s,
            z_probe=-15.0,
            pitch=screw.pitch,
            y_half=0.5 * IMPERIAL_SIZES[size]["major_dia"] * (1.0 - flat_sides),
        )


def test_set_screw_render_threads():
    grub = SetScrew.from_size("M8", 12.0, render_threads=True)
    s = grub.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(-12.0, abs=1e-4)
    assert bb.zmax == pytest.approx(0.0, abs=1e-4)
    assert bb.xmax == pytest.approx(4.0, abs=5e-3)


@pytest.mark.parametrize(
    ("cls", "size"),
    [
        (MetricHexNut, "M10"),
        (MetricHexNut, "M12"),
        (MetricNylocNut, "M10"),
        (MetricNylocNut, "M12"),
        (MetricSquareNut, "M8"),
        (MetricSquareNut, "M10"),
    ],
)
def test_metric_nuts_render_threads(cls, size: str):
    nut = cls.from_size(size, render_threads=True, thread_profile="fdm_standard")
    s = nut.solid
    assert isinstance(s, Solid)
    assert s.solid_count == 1
    assert is_valid_solid(s)

    bb = s.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(nut.thickness, abs=1e-4)


# ---------------------------------------------------------------------------
# 3. Falsifiable bolt-in-nut kinematic mating checks (seated vs +pitch/2)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def _m10_bolts() -> dict[float, Solid]:
    # length=20.0 is intentionally NOT an integer multiple of pitch=1.5 to verify
    # world Z=0 phase registration across arbitrary bolt lengths.
    return {
        fs: MetricMachineScrew.from_size(
            "M10", 20.0, head_type="socket", render_threads=True, flat_sides=fs
        ).solid
        for fs in (0.0, 0.12)
    }


@pytest.fixture(scope="module")
def _m10_nuts() -> dict[type, tuple[float, Solid]]:
    return {
        cls: (
            nut := cls.from_size("M10", render_threads=True, thread_profile="fdm_standard")
        ).thickness
        and (nut.thickness, nut.solid)
        for cls in (MetricHexNut, MetricNylocNut, MetricSquareNut)
    }


@pytest.mark.parametrize("nut_cls", [MetricHexNut, MetricNylocNut, MetricSquareNut])
@pytest.mark.parametrize("flat_sides", [0.0, 0.12])
def test_bolt_in_nut_kinematic_mating(
    nut_cls, flat_sides: float, _m10_bolts: dict[float, Solid], _m10_nuts: dict[type, tuple[float, Solid]]
):
    bolt = _m10_bolts[flat_sides]
    thickness, nut_solid = _m10_nuts[nut_cls]
    # Position nut on shaft at an exact integer multiple of pitch (Z = -10 * 1.5 = -15.0)
    z_nut = -15.0
    nut = nut_solid.translate((0.0, 0.0, z_nut))
    spec = ThreadSpec.iso_metric("M10")

    margin = 1.0
    _assert_kinematic_mating(bolt, nut, spec, z_nut + margin, z_nut + thickness - margin)


# ---------------------------------------------------------------------------
# 4. to_cutter(fit="threaded") plate-cut & kinematic mating checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("head_type", ["socket", "flat"])
def test_metric_screw_threaded_cutter_kinematic_mating(head_type: str):
    screw = MetricMachineScrew.from_size("M10", 20.0, head_type=head_type, render_threads=True)
    cutter = screw.to_cutter(profile="fdm_standard", fit="threaded")
    plate = box_solid(32.0, 32.0, 20.0, center=(0.0, 0.0, -20.0))
    threaded_plate = plate.cut(cutter)

    assert threaded_plate.solid_count == 1
    assert is_valid_solid(threaded_plate)

    # Probe the threaded shaft engagement zone below the counterbore / countersink recess.
    z_hi = -11.0 if head_type == "socket" else -7.0
    _assert_kinematic_mating(
        screw.solid,
        threaded_plate,
        ThreadSpec.iso_metric("M10"),
        -19.0,
        z_hi,
    )


def test_imperial_screw_threaded_cutter_kinematic_mating():
    screw = ImperialMachineScrew.from_size("3/8-16", 20.0, head_type="socket", render_threads=True)
    cutter = screw.to_cutter(profile="fdm_standard", fit="threaded")
    plate = box_solid(30.0, 30.0, 20.0, center=(0.0, 0.0, -20.0))
    threaded_plate = plate.cut(cutter)

    assert threaded_plate.solid_count == 1
    assert is_valid_solid(threaded_plate)

    _assert_kinematic_mating(
        screw.solid,
        threaded_plate,
        ThreadSpec.uts("3/8-16"),
        -19.0,
        -10.5,
    )


def test_set_screw_threaded_cutter_kinematic_mating():
    grub = SetScrew.from_size("M8", 12.0, render_threads=True)
    cutter = grub.to_cutter(profile="fdm_standard", fit="threaded")
    plate = box_solid(24.0, 24.0, 12.0, center=(0.0, 0.0, -12.0))
    threaded_plate = plate.cut(cutter)

    assert threaded_plate.solid_count == 1
    assert is_valid_solid(threaded_plate)

    _assert_kinematic_mating(
        grub.solid,
        threaded_plate,
        ThreadSpec.iso_metric("M8"),
        -11.0,
        -1.0,
    )


# ---------------------------------------------------------------------------
# 5. Printability guard & validation error checks
# ---------------------------------------------------------------------------


def test_fine_pitch_profile_guard_on_threaded_nut():
    cnc_nut = MetricHexNut.from_size("M3", render_threads=True, thread_profile="cnc").solid
    assert cnc_nut.solid_count == 1
    assert is_valid_solid(cnc_nut)

    with pytest.raises(ValueError, match="75%"):
        _ = MetricHexNut.from_size("M3", render_threads=True, thread_profile="fdm_standard").solid


def test_missing_pitch_and_invalid_thread_kwargs_raise():
    # Raw __init__ with render_threads=True and no pitch
    with pytest.raises(ValueError, match="pitch"):
        MetricMachineScrew(20, 10, 16, 10, 11, 8.5, render_threads=True)
    with pytest.raises(ValueError, match="pitch"):
        ImperialMachineScrew(20, 9.525, 14.3, 9.5, render_threads=True)
    with pytest.raises(ValueError, match="pitch"):
        SetScrew(12, 8, 9, 6.8, render_threads=True)
    with pytest.raises(ValueError, match="pitch"):
        MetricHexNut(16.0, 8.4, thread_diameter=10.0, render_threads=True)
    with pytest.raises(ValueError, match="pitch"):
        MetricSquareNut(17.0, 5.0, thread_diameter=10.0, render_threads=True)

    # Raw __init__ with fit="threaded" and no pitch
    with pytest.raises(ValueError, match="pitch"):
        MetricMachineScrew(20, 10, 16, 10, 11, 8.5).to_cutter(fit="threaded")
    with pytest.raises(ValueError, match="pitch"):
        ImperialMachineScrew(20, 9.525, 14.3, 9.5).to_cutter(fit="threaded")
    with pytest.raises(ValueError, match="pitch"):
        SetScrew(12, 8, 9, 6.8).to_cutter(fit="threaded")

    # Nut without bore diameter (thread_diameter == 0) cannot render threads
    with pytest.raises(ValueError, match="thread_diameter"):
        MetricHexNut(16.0, 8.4, thread_diameter=0.0, pitch=1.5, render_threads=True)

    # Invalid thread_fit on nuts
    with pytest.raises(ValueError, match="thread_fit"):
        MetricHexNut.from_size("M10", render_threads=True, thread_fit="press")  # type: ignore[arg-type]

    # Flat-head screw shorter than cone height with render_threads=True
    with pytest.raises(ValueError, match="cone height"):
        _ = MetricMachineScrew.from_size("M10", 4.0, head_type="flat", render_threads=True).solid
    with pytest.raises(ValueError, match="flat-head height"):
        _ = ImperialMachineScrew.from_size("3/8-16", 4.0, head_type="flat", render_threads=True).solid


def test_imperial_flat_head_82_deg_seating_and_small_metric_flat_drive_integrity():
    # Imperial 5/16-18 and 3/8-16 82-deg flat heads seat cleanly inside their own CNC countersink.
    for size in ("5/16-18", "3/8-16"):
        screw = ImperialMachineScrew.from_size(size, 20.0, head_type="flat")
        plate = box_solid(32.0, 32.0, 20.0, center=(0.0, 0.0, -20.0))
        cut_plate = plate.cut(screw.to_cutter(profile="cnc", fit="clearance"))
        assert screw.solid.intersect(cut_plate).volume == pytest.approx(0.0, abs=1e-4)

    # Small metric flat-head hex sockets stay strictly inside the cone on threaded screws
    # (zero breakthrough into thread valleys).
    for size in ("M2", "M2.5", "M3", "M5"):
        screw = MetricMachineScrew.from_size(
            size, 10.0, head_type="flat", drive_type="hex", render_threads=True
        )
        r1 = screw.head_diameter / 2.0
        r2 = screw.major_diameter / 2.0
        cone_h = (r1 - r2) / math.tan(math.radians(screw.head_angle / 2.0))
        assert screw.drive is not None
        assert screw.drive.depth < cone_h
        r_hex = screw.drive.across_flats / math.sqrt(3.0)
        r_cone_at_floor = r1 - screw.drive.depth * math.tan(math.radians(screw.head_angle / 2.0))
        assert r_hex < r_cone_at_floor - 0.1
        assert screw.solid.solid_count == 1
        assert is_valid_solid(screw.solid)

    # Near-whole-pitch lengths (both 1e-5 and 8e-5 past exact 8 * 1.25 = 10.0) build cleanly.
    for eps in (1e-5, 8e-5):
        near_whole = SetScrew.from_size("M8", 10.0 + eps, render_threads=True).solid
        assert near_whole.solid_count == 1
        assert is_valid_solid(near_whole)

