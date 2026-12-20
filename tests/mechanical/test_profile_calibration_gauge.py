# SPDX-License-Identifier: Apache-2.0

"""Tests for composable calibration gauges (M3FitGauge, TechnicAxleFitGauge, ProfileCalibrationGauge)."""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from vibe_cading.geometry import Solid  # noqa: E402
from vibe_cading.mechanical.calibration import (  # noqa: E402
    M3FitGauge,
    ProfileCalibrationGauge,
    TechnicAxleFitGauge,
)
from vibe_cading.mechanical.calibration._layout import _format_sweep_value  # noqa: E402
from vibe_cading.mechanical.calibration.m3_fit_gauge import (  # noqa: E402
    DEFAULT_AXIAL_OFFSETS,
    DEFAULT_RADIAL_DIAMETERS,
    M3_SHCS_HEAD_H,
)
from vibe_cading.mechanical.calibration.technic_axle_fit_gauge import (  # noqa: E402
    DEFAULT_SLOT_OFFSETS,
    DEFAULT_SLOT_SLIP_RADIAL,
)


def test_standalone_m3_fit_gauge_geometry_and_frame():
    gauge = M3FitGauge(labels=False)
    solid = gauge.solid
    assert isinstance(solid, Solid)
    assert solid.solid_count == 1
    bb = solid.bounding_box()
    assert abs(bb.zmin) < 1e-4
    assert abs(bb.zmax - gauge.depth) < 1e-4
    assert abs((bb.xmin + bb.xmax) / 2.0) < 1e-4
    assert abs((bb.ymin + bb.ymax) / 2.0) < 1e-4
    assert abs(bb.xlen - gauge.width) < 1e-3
    assert abs(bb.ylen - gauge.length) < 1e-3
    assert gauge.radial_diameters == DEFAULT_RADIAL_DIAMETERS
    assert gauge.axial_offsets == DEFAULT_AXIAL_OFFSETS


def test_standalone_technic_axle_fit_gauge_geometry_and_frame():
    gauge = TechnicAxleFitGauge(labels=False)
    solid = gauge.solid
    assert isinstance(solid, Solid)
    assert solid.solid_count == 1
    bb = solid.bounding_box()
    assert abs(bb.zmin) < 1e-4
    assert abs(bb.zmax - gauge.depth) < 1e-4
    assert abs(bb.xlen - gauge.width) < 1e-3
    assert abs(bb.ylen - gauge.length) < 1e-3
    assert gauge.slot_offsets == DEFAULT_SLOT_OFFSETS
    assert gauge.slot_slip_radial == DEFAULT_SLOT_SLIP_RADIAL


def test_fused_composition_from_instances_strings_and_include_slot():
    """Fusing M3FitGauge + TechnicAxleFitGauge yields one monolithic block."""
    by_instances = ProfileCalibrationGauge(
        gauges=[M3FitGauge(), TechnicAxleFitGauge()], labels=False
    )
    by_shorthand = ProfileCalibrationGauge(
        gauges=("m3", "lego_axle"), labels=False
    )
    by_csv = ProfileCalibrationGauge(gauges="m3,technic_axle", labels=False)
    by_flag = ProfileCalibrationGauge(include_slot=True, labels=False)

    assert by_instances.solid.solid_count == 1
    assert by_shorthand.solid.solid_count == 1
    assert by_csv.solid.solid_count == 1
    assert by_flag.solid.solid_count == 1

    # All four ways of requesting M3 + Lego axle produce identical fused geometry.
    assert abs(by_instances.solid.volume - by_shorthand.solid.volume) < 1e-4
    assert abs(by_instances.solid.volume - by_csv.solid.volume) < 1e-4
    assert abs(by_instances.solid.volume - by_flag.solid.volume) < 1e-4

    # Default M3-only gauge matches standalone M3FitGauge volume and envelope.
    m3_only = M3FitGauge(labels=False)
    default_composed = ProfileCalibrationGauge(labels=False)
    assert abs(default_composed.solid.volume - m3_only.solid.volume) < 1e-4
    assert by_instances.length > m3_only.length
    assert abs(by_instances.width - m3_only.width) < 1e-6


def test_gauges_are_profile_independent_ast_and_runtime(monkeypatch):
    """Calibration gauges must never import or call resolve_profile/get_profile."""
    import vibe_cading.print_settings as ps

    for mod_cls in (M3FitGauge, TechnicAxleFitGauge, ProfileCalibrationGauge):
        src_path = Path(inspect.getsourcefile(mod_cls))
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "vibe_cading.print_settings":
                imported = {alias.name for alias in node.names}
                assert not (imported & {"resolve_profile", "get_profile"}), (
                    f"{src_path.name} must not import resolve_profile/get_profile"
                )

    def _boom(*_args, **_kwargs):
        raise AssertionError("Calibration gauges must never call resolve_profile/get_profile")

    # get_profile must never be consulted (TechnicAxleFitGauge passes synthetic
    # ToleranceProfile instances directly so resolve_profile never hits get_profile).
    monkeypatch.setattr(ps, "resolve_profile", _boom)
    monkeypatch.setattr(ps, "get_profile", _boom)

    assert M3FitGauge(labels=False).solid.solid_count == 1
    assert TechnicAxleFitGauge(labels=False).solid.solid_count == 1
    assert ProfileCalibrationGauge(gauges=("m3", "lego_axle"), labels=False).solid.solid_count == 1

    # Public constructor options must be positional-or-keyword so engine_api.json exposes them.
    sig = inspect.signature(ProfileCalibrationGauge.__init__)
    for param_name in (
        "gauges", "include_slot", "slot_slip_radial", "depth",
        "engrave_depth", "labels", "label_fontsize", "label_kind",
    ):
        assert sig.parameters[param_name].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_slot_slip_radial_changes_slot_geometry():
    g_tight = TechnicAxleFitGauge(
        slot_offsets=(0.05, 0.10), slot_slip_radial=0.02, labels=False
    )
    g_loose = TechnicAxleFitGauge(
        slot_offsets=(0.05, 0.10), slot_slip_radial=0.12, labels=False
    )
    # Compare cut void volume (gross chamfered block minus solid) so outer
    # width growth with tip_to_tip does not mask larger cross-slot cutouts.
    chamfer_cut = 4.0 * 0.5 * 1.0 * 1.0 * g_tight.depth
    void_tight = g_tight.width * g_tight.length * g_tight.depth - chamfer_cut - g_tight.solid.volume
    void_loose = g_loose.width * g_loose.length * g_loose.depth - chamfer_cut - g_loose.solid.volume
    assert void_loose > void_tight

    # When fused with M3FitGauge, outer envelope is fixed by M3 width so
    # looser slot_slip_radial strictly lowers net solid volume.
    fused_tight = ProfileCalibrationGauge(
        gauges=(M3FitGauge(), g_tight), labels=False
    )
    fused_loose = ProfileCalibrationGauge(
        gauges=(M3FitGauge(), g_loose), labels=False
    )
    assert abs(fused_loose.width - fused_tight.width) < 1e-6
    assert fused_loose.solid.volume < fused_tight.solid.volume


def test_fine_stage_sweeps_and_three_dp_formatting():
    g = ProfileCalibrationGauge.fine_stage(
        radial_centers=(2.85, 3.30),
        axial_center=0.20,
        slot_center=0.10,
        step=0.025,
        half_span=1,
        labels=False,
    )
    assert len(g.gauges) == 2
    m3, axle = g.gauges
    assert isinstance(m3, M3FitGauge)
    assert isinstance(axle, TechnicAxleFitGauge)
    assert m3.radial_diameters == (2.825, 2.85, 2.875, 3.275, 3.3, 3.325)
    assert m3.axial_offsets == (0.0, 0.2, 0.4)
    assert axle.slot_offsets == (0.075, 0.1, 0.125)
    assert g.solid.solid_count == 1
    assert _format_sweep_value(2.775, True) == "2.775"
    assert _format_sweep_value(2.80, False) == "2.80"

    # Deep axial sweep forwards explicit depth= to child M3FitGauge cleanly.
    deep = ProfileCalibrationGauge.fine_stage(
        axial_center=4.5, depth=12.0, half_span=1, labels=False
    )
    assert deep.depth == 12.0
    assert deep.solid.solid_count == 1


def test_bold_engraved_labels_cut_material_and_stay_single_solid():
    no_lbl = M3FitGauge(
        radial_diameters=(3.00, 3.20), axial_offsets=(0.00, 0.20), labels=False
    ).solid
    bold_lbl = M3FitGauge(
        radial_diameters=(3.00, 3.20),
        axial_offsets=(0.00, 0.20),
        labels=True,
        label_kind="bold",
        label_fontsize=4.2,
    ).solid
    assert bold_lbl.solid_count == 1
    assert bold_lbl.volume < no_lbl.volume

    # Full default fused M3 + Lego axle block builds cleanly with bold labels enabled.
    full_labeled = ProfileCalibrationGauge(gauges=("m3", "lego_axle"), labels=True)
    assert full_labeled.solid.solid_count == 1


def test_demo_returns_three_non_overlapping_assembly_pieces():
    pieces = ProfileCalibrationGauge.demo(slot_slip_radial=0.10, labels=False)
    assert len(pieces) == 3
    names = [name for _, name, _ in pieces]
    assert names == ["M3FitGauge", "Fused (M3 + Lego Axle)", "TechnicAxleFitGauge"]
    for solid, _, _ in pieces:
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1
    # Verify non-overlapping X intervals.
    bbs = sorted((s.bounding_box() for s, _, _ in pieces), key=lambda b: b.xmin)
    assert bbs[0].xmax < bbs[1].xmin
    assert bbs[1].xmax < bbs[2].xmin


def test_validation_rejects_bad_inputs():
    with pytest.raises(ValueError):
        M3FitGauge(radial_diameters=(), labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(axial_offsets=(-0.1,), labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(depth=M3_SHCS_HEAD_H + 0.4 + 0.5, axial_offsets=(0.4,), labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(radial_pitch=2.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(radial_diameters=(3.0,), radial_pitch=0.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(axial_pitch=5.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(axial_offsets=(0.2,), axial_pitch=1.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(axial_offsets=(0.2,), axial_pitch=-5.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(label_fontsize=0.0, labels=False)
    with pytest.raises(ValueError):
        M3FitGauge(label_kind="thin", labels=False)
    with pytest.raises(ValueError):
        TechnicAxleFitGauge(slot_offsets=(), labels=False)
    with pytest.raises(ValueError):
        TechnicAxleFitGauge(slot_offsets=(-0.05,), labels=False)
    with pytest.raises(ValueError):
        TechnicAxleFitGauge(slot_pitch=3.0, labels=False)
    with pytest.raises(ValueError):
        TechnicAxleFitGauge(slot_offsets=(0.1,), slot_pitch=1.0, labels=False)
    with pytest.raises(ValueError):
        TechnicAxleFitGauge(slot_offsets=(0.1,), slot_pitch=-5.0, labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(gauges=(), labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(gauges=("unknown_gauge",), labels=False)
    with pytest.raises(ValueError):
        ProfileCalibrationGauge(gauges=("m3",), include_slot=True, labels=False)
    with pytest.raises(TypeError):
        ProfileCalibrationGauge(gauges=(123,), labels=False)  # type: ignore[arg-type]
