"""Tests for ProfileCalibrationGauge (all-in-one M3 calibration block)."""

from __future__ import annotations

import pytest

from vibe_cading.geometry import Solid
from vibe_cading.mechanical.calibration import ProfileCalibrationGauge
from vibe_cading.mechanical.calibration.profile_calibration_gauge import (
    DEFAULT_AXIAL_OFFSETS,
    DEFAULT_RADIAL_DIAMETERS,
    DEFAULT_SLOT_OFFSETS,
    M3_SHCS_HEAD_H,
)


def _point_inside_solid(solid: Solid, x: float, y: float, z: float) -> bool:
    """Return True if point (x, y, z) lies strictly inside *solid*."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt

    classifier = BRepClass3d_SolidClassifier(solid.to_ocp(), gp_Pnt(x, y, z), 1e-6)
    return classifier.State() == TopAbs_IN


def test_default_gauge_topology_and_envelope():
    """Default 16-hole (2x8) + 4-axial block is a single solid with expected bbox.

    Falsifier: broken boolean cuts split the solid or miscompute the 2x8 layout.
    """
    gauge = ProfileCalibrationGauge(labels=False)
    solid = gauge.solid
    assert isinstance(solid, Solid)
    assert solid.solid_count == 1
    bb = solid.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(8.0, abs=1e-4)
    assert bb.xlen == pytest.approx(101.55, abs=1e-2)
    assert bb.ylen == pytest.approx(54.0, abs=1e-2)
    assert len(gauge.radial_diameters) == 16
    assert len(gauge.axial_offsets) == 4
    assert gauge.radial_diameters == DEFAULT_RADIAL_DIAMETERS
    assert gauge.axial_offsets == DEFAULT_AXIAL_OFFSETS
    assert gauge.include_slot is False
    assert gauge.slot_slip_radial is None


def test_axial_counterbore_floors_and_top_entry_direction():
    """Each axial counterbore opens upward (+Z) with exact floor Z = depth - (3.0 + ax).

    Falsifier: extruding the counterbore upward into air (cad-pitfalls recess
    direction bug) leaves solid material above floor_z inside the head annulus.
    """
    gauge = ProfileCalibrationGauge(labels=False)
    solid = gauge.solid
    xs = gauge._axial_xs
    y = gauge._axial_row_y
    # Annulus radius between shaft bore (r=1.90) and head bore (r=3.05):
    annulus_dx = 2.45

    for x, ax in zip(xs, gauge.axial_offsets):
        floor_z = gauge.depth - (M3_SHCS_HEAD_H + ax)
        # Just above the counterbore floor inside the head annulus -> VOID
        assert not _point_inside_solid(solid, x + annulus_dx, y, floor_z + 0.05), (
            f"Expected void above counterbore floor Z={floor_z} for axial={ax}"
        )
        # Just below the counterbore floor inside the head annulus -> SOLID
        assert _point_inside_solid(solid, x + annulus_dx, y, floor_z - 0.05), (
            f"Expected solid below counterbore floor Z={floor_z} for axial={ax}"
        )
        # Center of shaft bore -> VOID through full height
        assert not _point_inside_solid(solid, x, y, 1.0)


def test_gauge_is_universal_and_profile_independent(monkeypatch):
    """Both default and include_slot=True gauges never call resolve_profile().

    Falsifier: importing or calling print_settings.resolve_profile raises
    AssertionError immediately on construction.
    """
    import vibe_cading.print_settings as ps_mod

    def _forbid_resolve(*args, **kwargs):
        raise AssertionError(
            "ProfileCalibrationGauge must be universal and never call resolve_profile()"
        )

    monkeypatch.setattr(ps_mod, "resolve_profile", _forbid_resolve)
    monkeypatch.setenv("PRINT_PROFILE", "petg")
    g_default = ProfileCalibrationGauge(labels=False)
    g_slot = ProfileCalibrationGauge(include_slot=True, labels=False)
    assert g_default.solid.solid_count == 1
    assert g_default.slot_slip_radial is None
    assert g_slot.solid.solid_count == 1
    assert g_slot.slot_slip_radial == pytest.approx(0.05)


def test_include_slot_adds_cross_row_and_honors_slip_radial():
    """include_slot=True adds Row 3 (Y=71 mm) and responds to slot_slip_radial.

    Falsifier: ignoring include_slot or hardcoding slip_radial produces identical
    envelope or volume across distinct slot_slip_radial values.
    """
    g_tight = ProfileCalibrationGauge(
        include_slot=True, slot_slip_radial=0.02, labels=False
    )
    g_loose = ProfileCalibrationGauge(
        include_slot=True, slot_slip_radial=0.12, labels=False
    )
    assert g_tight.solid.solid_count == 1
    assert g_loose.solid.solid_count == 1
    assert g_tight.solid.bounding_box().ylen == pytest.approx(71.0, abs=1e-2)
    assert g_tight.slot_offsets == DEFAULT_SLOT_OFFSETS
    # Wider cross-slots remove more volume than tighter ones.
    assert g_loose.solid.volume < g_tight.solid.volume - 5.0


def test_fine_stage_deduplicates_and_builds():
    """fine_stage() deduplicates sweeps, aligns axial to 0.20 mm, and builds cleanly.

    Falsifier: duplicate/unsorted centers produce duplicate overlapping cuts or
    off-grid Stage 2 axial defaults.
    """
    g = ProfileCalibrationGauge.fine_stage(
        radial_centers=(2.90, 3.00),
        axial_center=0.20,
        slot_center=0.05,
        step=0.05,
        half_span=2,
        slot_slip_radial=0.05,
        labels=False,
    )
    assert g.radial_diameters == (2.80, 2.85, 2.90, 2.95, 3.00, 3.05, 3.10)
    assert g.axial_offsets == (0.0, 0.2, 0.4, 0.6)
    assert g.include_slot is True
    assert g.slot_offsets == (0.0, 0.05, 0.1, 0.15)
    assert g.solid.solid_count == 1


def test_labelled_build_produces_single_solid():
    """Smoke-test default labels=True engraving produces a valid single solid."""
    g = ProfileCalibrationGauge(
        radial_diameters=(2.90, 3.00, 3.20),
        axial_offsets=(0.00, 0.20),
        labels=True,
    )
    assert g.solid.solid_count == 1


def test_bold_labels_remove_more_volume_than_legacy_regular():
    """Default bold 4.2 mm labels cut more than both regular 4.2 mm and legacy 2.4 mm.

    Falsifier: dropping ``label_kind='bold'`` leaves cut volume equal to
    ``regular_42_cut`` (failing the 1.3x weight check), and keeping legacy
    2.4 mm font size fails the 4.0x combined size+weight check.
    """
    base_vol = ProfileCalibrationGauge(
        radial_diameters=(3.00, 3.20),
        axial_offsets=(0.00,),
        labels=False,
    ).solid.volume
    legacy_vol = ProfileCalibrationGauge(
        radial_diameters=(3.00, 3.20),
        axial_offsets=(0.00,),
        labels=True,
        label_fontsize=2.4,
        label_kind="regular",
    ).solid.volume
    regular_42_vol = ProfileCalibrationGauge(
        radial_diameters=(3.00, 3.20),
        axial_offsets=(0.00,),
        labels=True,
        label_fontsize=4.2,
        label_kind="regular",
    ).solid.volume
    bold_vol = ProfileCalibrationGauge(
        radial_diameters=(3.00, 3.20),
        axial_offsets=(0.00,),
        labels=True,
    ).solid.volume
    legacy_cut = base_vol - legacy_vol
    regular_42_cut = base_vol - regular_42_vol
    bold_cut = base_vol - bold_vol
    assert bold_cut > regular_42_cut * 1.3
    assert bold_cut > legacy_cut * 4.0


def test_three_dp_labels_cap_fontsize_and_build():
    """3-dp labels cap font size at 3.2 mm so adjacent Stage 2 labels stay separated.

    Falsifier: removing the ``_LABEL_FONTSIZE_3DP_CAP`` clamp makes the 4.2 mm
    build cut noticeably more volume than the explicit 3.2 mm build.
    """
    g_capped = ProfileCalibrationGauge(
        radial_diameters=(2.975, 3.000),
        axial_offsets=(0.00,),
        labels=True,
        label_fontsize=4.2,
    )
    g_explicit = ProfileCalibrationGauge(
        radial_diameters=(2.975, 3.000),
        axial_offsets=(0.00,),
        labels=True,
        label_fontsize=3.2,
    )
    assert g_capped.solid.solid_count == 1
    assert g_explicit.solid.solid_count == 1
    assert g_capped.solid.volume == pytest.approx(g_explicit.solid.volume, rel=1e-6)


def test_validation_rejects_invalid_inputs():
    """Invalid parameters fail loudly with ValueError."""
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(radial_diameters=(), labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(axial_offsets=(-0.1,), labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(depth=3.5, axial_offsets=(0.4,), labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(radial_pitch=2.0, labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(axial_pitch=5.0, labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(
            include_slot=True, slot_slip_radial=0.05, slot_pitch=4.0, labels=False
        )
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(label_fontsize=0.0, labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(label_kind="thin", labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge.fine_stage(radial_centers=(3.0,), step=0.0)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge.fine_stage(radial_centers=(3.0,), axial_step=0.0)


def test_label_formatting_switches_to_3dp_for_fine_steps():
    """Sub-0.01 mm steps (e.g. 0.025 mm) format at 3 dp instead of rounding."""
    assert ProfileCalibrationGauge._format_sweep_value(2.775, True) == "2.775"
    assert ProfileCalibrationGauge._format_sweep_value(2.80, False) == "2.80"
