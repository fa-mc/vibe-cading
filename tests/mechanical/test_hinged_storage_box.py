# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for ``vibe_cading.mechanical.enclosures.HingedStorageBox``."""

from __future__ import annotations

from functools import lru_cache
import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._geom_probe import SolidProbe, is_valid_solid
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.enclosures import HingedStorageBox
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import run_dfam_check

_REPO_ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=None)
def _cached_box_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> HingedStorageBox:
    return HingedStorageBox(**dict(bound_items))


def _cached_box(**kwargs: object) -> HingedStorageBox:
    """Return a module-cached HingedStorageBox keyed by live __init__ defaults."""
    bound = inspect.signature(HingedStorageBox.__init__).bind(None, **kwargs)
    bound.apply_defaults()
    items = tuple(sorted((k, v) for k, v in bound.arguments.items() if k != "self"))
    return _cached_box_keyed(items)


def test_lazy_import_and_instantiation_zero_kernels() -> None:
    """Importing HingedStorageBox and instantiating it loads zero CAD kernels."""
    probe = (
        "import sys; "
        "from vibe_cading.mechanical.enclosures import HingedStorageBox; "
        "box = HingedStorageBox(); "
        "assert box.latch_type == 'snap'; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in ('cadquery', 'build123d', 'OCP'))); "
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


def test_default_protocols_and_assembly_contract() -> None:
    """Zero-arg HingedStorageBox() satisfies PartProtocol and AssemblyProtocol."""
    box = _cached_box(profile="fdm_standard")
    assert isinstance(box, PartProtocol)
    assert isinstance(box, AssemblyProtocol)

    asm = box.to_assembly()
    assert isinstance(asm, Assembly)
    pieces = box.assembly_pieces()
    assert [name for _, name, _ in pieces] == ["Base", "Lid"]
    assert pieces[0][2] != pieces[1][2]  # distinct colors

    assert box.base_solid.solid_count == 1
    assert box.lid_solid.solid_count == 1
    assert is_valid_solid(box.base_solid)
    assert is_valid_solid(box.lid_solid)

    # .solid is a 2-body compound (Base + Lid never fused together).
    comp = box.solid
    assert isinstance(comp, Solid)
    assert comp.solid_count == 2


@pytest.mark.parametrize("latch_type", ["snap", "magnet"])
def test_closed_and_print_flat_zero_interference_and_coplanar_bottom(
    latch_type: str,
) -> None:
    """Both open_angle=0.0 and open_angle=180.0 have < 1e-4 mm^3 Base/Lid intersection;
    180.0 lays Base and Lid coplanar on Z = 0.0 for print-in-place printing.
    """
    closed = _cached_box(
        latch_type=latch_type,
        open_angle=0.0,
        profile="fdm_standard",
    )
    assert closed.base_solid.solid_count == 1
    assert closed.lid_solid.solid_count == 1
    assert closed.base_solid.intersect(closed.lid_solid).volume < 1e-4

    # Closed outer height matches base_height + lid_height.
    bb_closed = closed.solid.bounding_box()
    assert abs(bb_closed.zmin - 0.0) < 1e-4
    assert abs(bb_closed.zmax - (closed.base_height + closed.lid_height)) < 1e-4

    flat = _cached_box(
        latch_type=latch_type,
        open_angle=180.0,
        profile="fdm_standard",
    )
    assert flat.base_solid.solid_count == 1
    assert flat.lid_solid.solid_count == 1
    assert flat.base_solid.intersect(flat.lid_solid).volume < 1e-4

    bb_base = flat.base_solid.bounding_box()
    bb_lid = flat.lid_solid.bounding_box()
    assert abs(bb_base.zmin - 0.0) < 1e-4, f"Base not on Z=0: {bb_base.zmin}"
    assert abs(bb_lid.zmin - 0.0) < 1e-4, f"Lid not coplanar on Z=0: {bb_lid.zmin}"

    # Positive control: both Base and open Lid have solid bed-contact floors at Z = 0.5 mm.
    p_base = SolidProbe(flat.base_solid)
    p_lid = SolidProbe(flat.lid_solid)
    assert p_base.contains((0.0, 0.0, 0.5))
    lid_center_y = 2.0 * flat.y_pivot - 0.0
    assert p_lid.contains((0.0, lid_center_y, 0.5))


def test_snap_xy_strain_within_pla_limit() -> None:
    """Symmetric tapered dual-arm XY clasp achieves SF >= 2.0 on default box and
    stays within strict <= 1.0% L_eff / <= 1.45% inboard on compact boxes;
    independently verifies the analytical taper strain coefficient via quadrature.
    """
    from vibe_cading.mechanical.enclosures.hinged_storage_box import (
        _SNAP_SPRING_TIP_THICKNESS,
        _tapered_cantilever_strain_coeff,
    )

    # Independent midpoint quadrature verification of _tapered_cantilever_strain_coeff.
    for t_tip, t_root in ((0.95, 1.10), (0.95, 1.35), (1.0, 2.0), (1.35, 1.35)):
        r = t_tip / t_root
        n = 4000
        dxi = 1.0 / n
        quad = sum(
            ((i + 0.5) * dxi) ** 2 / ((r + (1.0 - r) * (i + 0.5) * dxi) ** 3) * dxi
            for i in range(n)
        )
        expected_c = 1.0 / (2.0 * quad) if r >= 0.5 else (r / (1.0 - r)) / (
            (2.0 * r) ** 2 * 2.0 * quad
        )
        got_c = _tapered_cantilever_strain_coeff(t_tip, t_root)
        assert abs(got_c - expected_c) < 1e-5, (t_tip, t_root, got_c, expected_c)

    default_box = _cached_box(latch_type="snap", profile="fdm_standard")
    compact_box = _cached_box(
        length=40.0, width=40.0, base_height=10.0, lid_height=6.0,
        latch_type="snap", profile="fdm_standard",
    )
    assert default_box.snap_clasp_mode == "symmetric"
    assert compact_box.snap_clasp_mode == "symmetric"
    assert default_box.snap_effective_arm >= 13.5
    assert compact_box.snap_effective_arm >= 11.5
    # Default box achieves SF >= 2.0 on PLA 1.5% (< 0.75% L_eff, < 0.90% inboard).
    assert default_box.snap_spring_strain < 0.0075
    assert default_box.snap_inboard_strain < 0.0090
    # Compact 40x40 box stays <= 1.0% L_eff and <= 1.25% inboard (independently recomputed).
    assert compact_box.snap_spring_strain <= 0.010
    coeff_c = _tapered_cantilever_strain_coeff(
        _SNAP_SPRING_TIP_THICKNESS, compact_box.snap_spring_root_thickness
    )
    recomp_inboard = (
        coeff_c
        * compact_box.snap_spring_root_thickness
        * compact_box.snap_peak_deflection
        / (compact_box.snap_inboard_arm ** 2)
    )
    assert abs(recomp_inboard - compact_box.snap_inboard_strain) < 1e-9
    assert recomp_inboard < 0.0125


@pytest.mark.parametrize(
    "length,width,base_h,lid_h",
    [
        (36.0, 40.0, 15.0, 12.0),
        (40.0, 40.0, 15.0, 15.0),
        (40.0, 40.0, 10.0, 15.0),
        (31.5, 22.0, 15.0, 12.0),
    ],
)
def test_short_length_snap_backward_compatibility_boundary(
    length: float, width: float, base_h: float, lid_h: float
) -> None:
    """Short-length snap boxes that built before the redesign still build cleanly
    with zero seated interference, positive opening retention, and support-free
    coplanar print-flat bed.
    """
    closed = _cached_box(
        length=length, width=width, base_height=base_h, lid_height=lid_h,
        latch_type="snap", open_angle=0.0, profile="fdm_standard",
    )
    assert closed.snap_spring_strain <= 0.010
    assert closed.snap_inboard_strain <= 0.0145
    assert closed.base_solid.solid_count == 1
    assert closed.lid_solid.solid_count == 1
    assert closed.base_solid.intersect(closed.lid_solid).volume < 1e-4

    # Positive kinematic barb retention on opening (one build per angle).
    open_vols: list[float] = []
    for ang in (1.0, 2.0, 3.0):
        opened = _cached_box(
            length=length, width=width, base_height=base_h, lid_height=lid_h,
            latch_type="snap", open_angle=ang, profile="fdm_standard",
        )
        open_vols.append(opened.base_solid.intersect(opened.lid_solid).volume)
    assert max(open_vols) > 1.0

    # Coplanar print-flat bottom at 180 deg with zero collision and zero non-hinge overhangs.
    flat = _cached_box(
        length=length, width=width, base_height=base_h, lid_height=lid_h,
        latch_type="snap", open_angle=180.0, profile="fdm_standard",
    )
    assert flat.base_solid.intersect(flat.lid_solid).volume < 1e-4
    assert abs(flat.base_solid.bounding_box().zmin) < 1e-4
    assert abs(flat.lid_solid.bounding_box().zmin) < 1e-4
    for psolid in (flat.base_solid, flat.lid_solid):
        rep = run_dfam_check(psolid, checks=("topology", "c1", "c2", "c3", "c5"))
        assert rep["checks"]["c2"]["ok"]
        assert rep["checks"]["c3"]["ok"]
        assert rep["checks"]["c5"]["ok"]
        assert rep["checks"]["c1"]["horizontal_ceiling_area_mm2"] == 0.0
        assert rep["checks"]["c1"]["non_bridge_area_mm2"] < 12.0


def test_rear_hinge_corbels_sleek_and_clean_outer_envelope() -> None:
    """Rear hinge stays strictly within the cylindrical barrel silhouette across
    both default and steep-corbel asymmetric/compact regimes.
    """
    box = _cached_box(latch_type="snap", open_angle=0.0, profile="fdm_standard")
    bb_base = box.base_solid.bounding_box()
    bb_lid = box.lid_solid.bounding_box()
    y_barrel_back = box.y_pivot - box.knuckle_diameter / 2.0

    # Nothing protrudes behind the cylindrical hinge barrel.
    assert bb_base.ymin >= y_barrel_back - 0.05
    assert bb_lid.ymin >= y_barrel_back - 0.05

    p_base = SolidProbe(box.base_solid)
    p_lid = SolidProbe(box.lid_solid)

    # Lid top face (near Z = total_closed_height) has zero protruding hinge tabs behind y_rear.
    for x in (-20.0, -10.0, 0.0, 10.0, 20.0):
        assert not p_lid.contains((x, box.y_rear - 1.0, box.total_closed_height - 1.0))
        assert not p_lid.contains((x, box.y_pivot, box.total_closed_height - 1.0))
        # Base lower rear wall (near Z = 1.0 mm) has zero clunky hinge towers behind y_rear.
        assert not p_base.contains((x, box.y_rear - 1.0, 1.0))
        assert not p_base.contains((x, box.y_pivot, 1.0))

    # Positive control: Base even center corbel and Lid odd corbel ARE solid near the barrel.
    assert p_base.contains((0.0, box.y_rear - 2.0, box.z_pivot - 2.0))
    assert p_lid.contains((13.0, box.y_rear - 2.0, box.z_pivot + 2.0))

    # Steep-corbel asymmetric (40/6) and compact (40x40 10/6) variants also stay
    # strictly within the cylindrical barrel silhouette (zero tabs behind barrel).
    for kw in (
        {"base_height": 40.0, "lid_height": 6.0},
        {"length": 40.0, "width": 40.0, "base_height": 10.0, "lid_height": 6.0},
    ):
        var = _cached_box(latch_type="snap", open_angle=0.0, profile="fdm_standard", **kw)
        y_var_back = var.y_pivot - var.knuckle_diameter / 2.0
        assert var.base_solid.bounding_box().ymin >= y_var_back - 0.05
        assert var.lid_solid.bounding_box().ymin >= y_var_back - 0.05
        # Even when Lid's steep corbel reaches Z = total_closed_height on 40/6,
        # it stays strictly tucked in front of y_pivot (never behind the barrel axis).
        pv_lid = SolidProbe(var.lid_solid)
        assert not pv_lid.contains((10.0, var.y_pivot - 0.5, var.total_closed_height - 0.5))


def test_front_snap_clasp_strict_x_symmetry_and_clean_silhouette() -> None:
    """Front snap clasp is centered, mirror-symmetric about X = 0, and provides
    a projecting Lid thumb-lift ledge proud of Base's outer clasp bar.
    """
    box = _cached_box(latch_type="snap", open_angle=0.0, profile="fdm_standard")
    p_base = SolidProbe(box.base_solid)
    p_lid = SolidProbe(box.lid_solid)

    y_clasp_mid = box.y_front + box.snap_back_gap + 2.4 + 0.90 + box.snap_clearance + 0.45
    y_clasp_outer = box.y_front + box.snap_back_gap + 2.4 + 0.90 + box.snap_clearance + 0.95
    y_tongue = box.y_front + box.snap_back_gap + 1.2

    # Centered Lid tongue is solid at X=0 and clear outside its half-width;
    # Lid top face above the chamfered thumb tab is clean (no full-height post).
    assert p_lid.contains((0.0, y_tongue, box.base_rim_z - 1.5))
    assert not p_lid.contains((4.0, y_tongue, box.base_rim_z - 1.5))
    assert not p_lid.contains((-4.0, y_tongue, box.base_rim_z - 1.5))
    assert not p_lid.contains((0.0, y_tongue, box.total_closed_height - 1.0))

    # Ergonomic thumb-lift lip projects >= 1.4 mm proud of Base's outer clasp bar.
    assert not p_base.contains((0.0, y_clasp_outer + 0.5, box.base_rim_z - 0.5))
    assert p_lid.contains((0.0, y_clasp_outer + 1.4, box.lid_rim_z + 0.5))
    assert box.lid_solid.bounding_box().ymax >= box.base_solid.bounding_box().ymax + 1.5

    # Base split slot is open at X=0; positive controls prove both flexing arms
    # and anchor pillars exist, and both halves are mirror-symmetric about X=0.
    assert not p_base.contains((0.0, y_clasp_mid, box.base_rim_z - 2.0))
    assert p_base.contains((8.0, y_clasp_mid, box.base_rim_z - 2.0))
    assert p_base.contains((-8.0, y_clasp_mid, box.base_rim_z - 2.0))
    x_anchor_mid = 0.5 * box.snap_clasp_width - 1.0
    assert p_base.contains((x_anchor_mid, box.y_front + 2.0, box.base_rim_z - 4.0))
    assert p_base.contains((-x_anchor_mid, box.y_front + 2.0, box.base_rim_z - 4.0))
    for x in (1.5, 4.0, 8.0, 12.0, 15.0):
        for z in (1.0, 8.0, 15.0, 21.0, 23.5):
            pos_hit = p_base.contains((x, y_clasp_mid, z))
            neg_hit = p_base.contains((-x, y_clasp_mid, z))
            assert pos_hit == neg_hit, f"Base clasp X-asymmetry at |x|={x}, z={z}"
        # Lid thumb tab symmetry above lid_rim_z.
        lid_pos = p_lid.contains((x, y_clasp_outer + 0.8, box.lid_rim_z + 0.6))
        lid_neg = p_lid.contains((-x, y_clasp_outer + 0.8, box.lid_rim_z + 0.6))
        assert lid_pos == lid_neg, f"Lid thumb tab X-asymmetry at |x|={x}"

    # Base clasp underside stays clear above Z = 0 near center (arched underside).
    for x in (-10.0, -5.0, 0.0, 5.0, 10.0):
        assert not p_base.contains((x, y_clasp_mid, 1.0))


def test_full_arc_hinge_interference_sweep() -> None:
    """Zero Base/Lid collision across open_angle = 0, 15, 35, 60, 90, 120, 150, 180."""
    for ang in (0.0, 15.0, 35.0, 60.0, 90.0, 120.0, 150.0, 180.0):
        box = _cached_box(latch_type="snap", open_angle=ang, profile="fdm_standard")
        assert box.base_solid.solid_count == 1
        assert box.lid_solid.solid_count == 1
        iv = box.base_solid.intersect(box.lid_solid).volume
        assert iv < 1e-4, f"Collision at open_angle={ang}: {iv:.6f} mm^3"


def test_hinge_conical_pins_interlock_with_axial_clearance() -> None:
    """Pivot-axis ray probe proves Base conical pins engage > 2 mm inside Lid knuckles."""
    box = _cached_box(latch_type="magnet", open_angle=0.0, profile="fdm_standard")
    assert box.base_solid.intersect(box.lid_solid).volume < 1e-4

    pb_base = SolidProbe(box.base_solid)
    pb_lid = SolidProbe(box.lid_solid)
    x_base = [
        (-40.0 + a, -40.0 + b)
        for a, b in pb_base.ray_intervals((-40.0, box.y_pivot, box.z_pivot), (1.0, 0.0, 0.0), 0.0, 80.0)
    ]
    x_lid = [
        (-40.0 + a, -40.0 + b)
        for a, b in pb_lid.ray_intervals((-40.0, box.y_pivot, box.z_pivot), (1.0, 0.0, 0.0), 0.0, 80.0)
    ]
    assert len(x_base) == 3 and len(x_lid) == 2
    # Center Base knuckle spans ~[-6.44, +6.44] nominal; conical pins extend it > 2 mm each side.
    assert x_base[1][1] > 8.5 and x_base[1][0] < -8.5
    # Positive axial clearance at r = 0 between pin tips and Lid socket ceilings.
    assert x_lid[1][0] - x_base[1][1] > 0.05
    # Strong radial pull-apart mechanical interlock.
    assert box.base_solid.intersect(box.lid_solid.translate((0.0, 0.0, 1.5))).volume > 20.0


@pytest.mark.parametrize(
    "length,width,base_h,lid_h",
    [
        (100.0, 70.0, 25.0, 15.0),
        (100.0, 70.0, 20.0, 20.0),
        (100.0, 70.0, 15.0, 25.0),
        (100.0, 70.0, 35.0, 8.0),
        (100.0, 70.0, 40.0, 6.0),
        (40.0, 40.0, 10.0, 6.0),
        (60.0, 35.0, 25.0, 8.0),
        (75.0, 45.0, 12.0, 25.0),
    ],
)
def test_snap_latch_kinematic_retention_and_no_rigid_wall_binding(
    length: float, width: float, base_h: float, lid_h: float
) -> None:
    """Snap latch has ~0 seated interference at 0 deg, positive barb-only retention
    along 1..3 deg with zero rigid-wall binding, and ~0 interference from 8..180 deg.
    """
    seated = _cached_box(
        length=length, width=width, base_height=base_h, lid_height=lid_h,
        latch_type="snap", open_angle=0.0, profile="fdm_standard",
    )
    assert seated.base_solid.intersect(seated.lid_solid).volume < 1e-4

    arc_volumes: list[float] = []
    for ang in (1.0, 2.0, 3.0):
        box = _cached_box(
            length=length, width=width, base_height=base_h, lid_height=lid_h,
            latch_type="snap", open_angle=ang, profile="fdm_standard",
        )
        inter = box.base_solid.intersect(box.lid_solid)
        arc_volumes.append(inter.volume)
        if inter.volume > 1e-4:
            # Interference must be strictly at the barb/catch lip (well outboard
            # of Base's rigid front wall y_front — never rigid-shaft binding).
            assert inter.bounding_box().ymin > box.y_front + 0.25, (
                f"Rigid front-wall binding at ({length}x{width} {base_h}/{lid_h}) ang={ang}: "
                f"ymin={inter.bounding_box().ymin:.3f} vs y_front={box.y_front:.3f}"
            )
    assert max(arc_volumes) > 1.0, (
        f"Snap latch shows insufficient barb retention at ({length}x{width} {base_h}/{lid_h}): {arc_volumes}"
    )

    # Past snap disengagement through print-flat: zero collision.
    for ang in (8.0, 15.0, 90.0, 180.0):
        box = _cached_box(
            length=length, width=width, base_height=base_h, lid_height=lid_h,
            latch_type="snap", open_angle=ang, profile="fdm_standard",
        )
        iv = box.base_solid.intersect(box.lid_solid).volume
        assert iv < 1e-4, f"Collision at ({length}x{width} {base_h}/{lid_h}) open_angle={ang}: {iv:.6f} mm^3"


@pytest.mark.parametrize(
    "base_h,lid_h,latch_type",
    [
        (25.0, 15.0, "snap"),
        (40.0, 20.0, "snap"),  # tall base entering z_at_anchor >= 0 spring trim branch
        (10.0, 6.0, "snap"),
        (25.0, 15.0, "magnet"),
        (8.0, 6.0, "magnet"),
    ],
)
def test_print_flat_dfam_zero_cantilevers_and_zero_planar_overhangs(
    base_h: float, lid_h: float, latch_type: str
) -> None:
    """At open_angle=180.0, alternating tangent corbels and exact-45° ramps pass C2/C3/C5
    with zero horizontal ceilings and zero planar >45° overhangs across all heights.
    """
    box = _cached_box(
        base_height=base_h,
        lid_height=lid_h,
        latch_type=latch_type,
        open_angle=180.0,
        profile="fdm_standard",
    )
    for pname, psolid in [("Base", box.base_solid), ("Lid", box.lid_solid)]:
        rep = run_dfam_check(psolid, checks=("topology", "c1", "c2", "c3", "c5"))
        c1 = rep["checks"]["c1"]
        c2 = rep["checks"]["c2"]
        c3 = rep["checks"]["c3"]
        c5 = rep["checks"]["c5"]
        assert c2["ok"], f"{pname} ({base_h}/{lid_h} {latch_type}) failed C2: {c2}"
        assert c3["ok"], f"{pname} ({base_h}/{lid_h} {latch_type}) failed C3: {c3}"
        assert c5["ok"], f"{pname} ({base_h}/{lid_h} {latch_type}) failed C5: {c5}"
        assert c1["horizontal_ceiling_area_mm2"] == 0.0, (
            f"{pname} ({base_h}/{lid_h} {latch_type}) has horizontal ceilings: {c1}"
        )
        # Only tiny native PrintInPlaceHinge conical pin/socket micro-facets (< 12 mm^2)
        # remain; any flattened boss/bridge ramp would exceed 50 mm^2.
        assert c1["non_bridge_area_mm2"] < 12.0, (
            f"{pname} ({base_h}/{lid_h} {latch_type}) has non-hinge overhang: {c1}"
        )


def test_magnet_latch_full_arc_clearance_and_coaxial_pockets() -> None:
    """Magnet latch clears cleanly across 0..180 deg and forms coaxial 6x2 mm pockets."""
    for ang in (0.0, 5.0, 45.0, 90.0, 180.0):
        box = _cached_box(latch_type="magnet", open_angle=ang, profile="fdm_standard")
        assert box.base_solid.solid_count == 1
        assert box.lid_solid.solid_count == 1
        assert box.base_solid.intersect(box.lid_solid).volume < 1e-4

    closed = _cached_box(latch_type="magnet", open_angle=0.0, profile="fdm_standard")
    assert len(closed.magnet_xs) == 2  # default length=100 gets symmetric pair

    p_base = SolidProbe(closed.base_solid)
    p_lid = SolidProbe(closed.lid_solid)
    y_mag = closed.y_front + closed.magnet_pocket_radius
    mag_depth = closed.magnet_pocket_depth

    for mx in closed.magnet_xs:
        # Base pocket: open void inside pocket, solid floor below pocket, solid boss rim.
        assert not p_base.contains((mx, y_mag, closed.base_rim_z - 1.0))
        assert p_base.contains((mx, y_mag, closed.base_rim_z - mag_depth - 0.8))
        assert p_base.contains((mx, y_mag + closed.magnet_pocket_radius + 0.8, closed.base_rim_z - 1.0))

        # Lid pocket: open void inside pocket, solid roof above pocket, solid boss rim.
        assert not p_lid.contains((mx, y_mag, closed.lid_rim_z + 1.0))
        assert p_lid.contains((mx, y_mag, closed.lid_rim_z + mag_depth + 0.8))
        assert p_lid.contains((mx, y_mag + closed.magnet_pocket_radius + 0.8, closed.lid_rim_z + 1.0))

    # Compact length uses 1 centered magnet boss.
    compact = HingedStorageBox(
        length=48.0, width=45.0, latch_type="magnet", open_angle=0.0, profile="fdm_standard"
    )
    assert compact.magnet_xs == (0.0,)
    assert compact.base_solid.solid_count == 1
    assert compact.lid_solid.solid_count == 1
    assert compact.base_solid.intersect(compact.lid_solid).volume < 1e-4


@pytest.mark.parametrize("div_x,div_y", [(0, 0), (1, 0), (0, 1), (2, 1), (1, 2)])
def test_internal_dividers_geometry_and_rim_clearance(div_x: int, div_y: int) -> None:
    """Internal dividers partition Base cleanly and terminate below the mating rim."""
    box = _cached_box(dividers_x=div_x, dividers_y=div_y, profile="fdm_standard")
    assert box.base_solid.solid_count == 1
    assert is_valid_solid(box.base_solid)

    probe = SolidProbe(box.base_solid)
    z_mid = box.floor_thickness + 5.0
    z_near_rim = box.base_rim_z - 0.2

    if div_x == 1 and div_y == 0:
        assert probe.contains((0.0, 0.0, z_mid))
        assert not probe.contains((0.0, 0.0, z_near_rim))
        assert not probe.contains((15.0, 0.0, z_mid))
    elif div_x == 0 and div_y == 0:
        assert not probe.contains((0.0, 0.0, z_mid))
    elif div_x == 0 and div_y == 1:
        assert probe.contains((0.0, 0.0, z_mid))
        assert not probe.contains((0.0, 0.0, z_near_rim))
        assert not probe.contains((0.0, 15.0, z_mid))
    elif div_x == 2 and div_y == 1:
        # Equal-compartment check along X (offset Y=10 avoids Y=0 divider):
        # all 3 compartments must match box.compartment_x within 0.02 mm.
        gaps = probe.ray_gaps((-50.0, 10.0, z_mid), (1.0, 0.0, 0.0), 0.0, 100.0)
        interior_gaps = [b - a for a, b in gaps if a > 1.0 and b < 99.0]
        assert len(interior_gaps) == 3
        for span in interior_gaps:
            assert abs(span - box.compartment_x) < 0.02, (span, box.compartment_x)


@pytest.mark.parametrize(
    "base_h,lid_h,latch_type",
    [
        (25.0, 15.0, "snap"),
        (20.0, 20.0, "snap"),
        (15.0, 25.0, "snap"),
        (25.0, 15.0, "magnet"),
        (20.0, 20.0, "magnet"),
        (15.0, 25.0, "magnet"),
    ],
)
def test_height_regimes_closed_and_flat(
    base_h: float, lid_h: float, latch_type: str
) -> None:
    """base_height > lid_height, ==, and < all close and open flat coplanar with zero clash."""
    for ang in (0.0, 180.0):
        box = _cached_box(
            base_height=base_h,
            lid_height=lid_h,
            latch_type=latch_type,
            open_angle=ang,
            profile="fdm_standard",
        )
        assert box.base_solid.solid_count == 1
        assert box.lid_solid.solid_count == 1
        assert box.base_solid.intersect(box.lid_solid).volume < 1e-4
        if ang == 180.0:
            assert abs(box.base_solid.bounding_box().zmin) < 1e-4
            assert abs(box.lid_solid.bounding_box().zmin) < 1e-4


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "cnc"])
def test_profile_sensitivity(profile_name: str) -> None:
    """Box honors ToleranceProfile clearances without Base/Lid interference."""
    box = _cached_box(latch_type="snap", open_angle=0.0, profile=profile_name)
    assert box.base_solid.solid_count == 1
    assert box.lid_solid.solid_count == 1
    assert box.base_solid.intersect(box.lid_solid).volume < 1e-4


def test_demo_returns_named_base_and_lid_pieces() -> None:
    """HingedStorageBox.demo() returns ordered Base and Lid pieces."""
    pieces = HingedStorageBox.demo(profile="fdm_standard")
    assert [name for _, name, _ in pieces] == ["Base", "Lid"]
    for solid, _name, _color in pieces:
        assert isinstance(solid, Solid)
        assert solid.solid_count == 1


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"latch_type": "velcro"},
        {"open_angle": -1.0},
        {"open_angle": 181.0},
        {"dividers_x": -1},
        {"dividers_y": -1},
        {"dividers_x": True},
        {"dividers_x": 30},  # compartments < 4 mm
        {"dividers_y": 20},  # compartments < 4 mm
        {"length": 20.0},
        {"length": 28.0, "latch_type": "snap"},
        {"width": 15.0},
        {"base_height": 5.0, "latch_type": "snap"},
        {"base_height": 3.0, "latch_type": "magnet"},
        {"lid_height": 3.0},
        {"length": -50.0},
        # Extreme height-difference-to-width ratios / arc deflection exceeding PLA strain.
        {"length": 50.0, "width": 22.0, "base_height": 50.0, "lid_height": 6.0, "latch_type": "snap"},
        {"length": 80.0, "width": 40.0, "base_height": 80.0, "lid_height": 6.0, "latch_type": "snap"},
        {"length": 50.0, "width": 22.0, "base_height": 10.0, "lid_height": 40.0, "latch_type": "snap"},
        {"length": 40.0, "width": 40.0, "base_height": 10.0, "lid_height": 44.0, "latch_type": "snap"},
        {"length": 60.0, "width": 25.0, "base_height": 10.0, "lid_height": 33.0, "latch_type": "snap"},
        {"length": 40.0, "width": 40.0, "base_height": 42.0, "lid_height": 8.0, "latch_type": "snap"},
        {"length": 100.0, "width": 70.0, "base_height": 55.0, "lid_height": 6.0, "latch_type": "snap"},
    ],
)
def test_invalid_parameters_raise_value_error(bad_kwargs: dict) -> None:
    """Invalid enum values, out-of-range angles, and impossible dimensions raise ValueError."""
    with pytest.raises(ValueError):
        HingedStorageBox(profile="fdm_standard", **bad_kwargs)
