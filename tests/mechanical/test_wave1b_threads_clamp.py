# SPDX-License-Identifier: Apache-2.0

"""Comprehensive tests for FDM trapezoidal threads via ``mechanical/threads/``,
``ThreadedContainer``, and ``DeskClampHook``.
"""

from __future__ import annotations

from functools import lru_cache
import inspect
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.TopAbs import TopAbs_IN
from OCP.gp import gp_Pnt

from tests._geom_probe import SolidProbe, box_solid, is_valid_solid
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.enclosures import ThreadedContainer
from vibe_cading.mechanical.mounts import DeskClampHook
from vibe_cading.mechanical.threads import (
    FDM_TRAPEZOIDAL_FLANK_DEG,
    MIN_TRAPEZOIDAL_FLAT_WIDTH,
    ScrewThread,
    ThreadSpec,
)
from vibe_cading.print_settings import FitGrade, ToleranceProfile, track_profile_reads
from vibe_cading.protocols import AssemblyProtocol, PartProtocol
from vibe_cading.tools.dfam_check import check_bridges, check_overhangs

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _vol(s: Solid) -> float:
    return 0.0 if s.is_empty else s.volume


_COLD_BUILD_SECS: dict[int, float] = {}


@lru_cache(maxsize=None)
def _cached_threaded_container_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> ThreadedContainer:
    t0 = time.perf_counter()
    inst = ThreadedContainer(**dict(bound_items))
    _ = inst.to_assembly()
    _COLD_BUILD_SECS[id(inst)] = time.perf_counter() - t0
    return inst


def _cached_threaded_container(**kwargs: object) -> ThreadedContainer:
    """Return a module-cached ThreadedContainer keyed by live __init__ defaults."""
    bound = inspect.signature(ThreadedContainer.__init__).bind(None, **kwargs)
    bound.apply_defaults()
    items = tuple(sorted((k, v) for k, v in bound.arguments.items() if k != "self"))
    return _cached_threaded_container_keyed(items)


@lru_cache(maxsize=None)
def _cached_desk_clamp_hook_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> DeskClampHook:
    t0 = time.perf_counter()
    inst = DeskClampHook(**dict(bound_items))
    _ = inst.to_assembly()
    _COLD_BUILD_SECS[id(inst)] = time.perf_counter() - t0
    return inst


def _cached_desk_clamp_hook(**kwargs: object) -> DeskClampHook:
    """Return a module-cached DeskClampHook keyed by live __init__ defaults."""
    bound = inspect.signature(DeskClampHook.__init__).bind(None, **kwargs)
    bound.apply_defaults()
    items = tuple(sorted((k, v) for k, v in bound.arguments.items() if k != "self"))
    return _cached_desk_clamp_hook_keyed(items)


# ---------------------------------------------------------------------------
# 1. Lazy imports, empty mechanical/__init__.py & zero-kernel instantiation
# ---------------------------------------------------------------------------


def test_lazy_imports_and_init_load_zero_cad_kernels() -> None:
    """Importing threads, ThreadedContainer, and DeskClampHook loads zero CAD kernels."""
    probe = (
        "import sys; "
        "import vibe_cading.mechanical; "
        "from vibe_cading.mechanical.threads import ThreadSpec, ScrewThread; "
        "from vibe_cading.mechanical.enclosures import ThreadedContainer; "
        "from vibe_cading.mechanical.mounts import DeskClampHook; "
        "assert not hasattr(vibe_cading.mechanical, 'ThreadedContainer'); "
        "assert not hasattr(vibe_cading.mechanical, 'DeskClampHook'); "
        "spec = ThreadSpec.fdm_trapezoidal(30.0, 3.0); "
        "d = spec.clearance(profile='fdm_standard', include_axial=True); "
        "assert d.crest_width >= 0.45; "
        "th = ScrewThread(spec, 12.0); "
        "assert th.length == 12.0; "
        "tc = ThreadedContainer(); "
        "dc = DeskClampHook(); "
        "assert tc.outer_diameter == 55.0; "
        "assert dc.hook_style == 'headphone'; "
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


# ---------------------------------------------------------------------------
# 2. Unified 45-degree FDM trapezoidal thread engine (mechanical/threads/)
# ---------------------------------------------------------------------------


def test_trapezoidal_thread_pure_math_and_profile_clearances() -> None:
    """ThreadSpec.fdm_trapezoidal enforces >= 0.45 mm crests, <= 45 deg overhang, and profile scaling."""
    spec = ThreadSpec.fdm_trapezoidal(30.0, 3.0)
    d_cnc = spec.clearance(profile="cnc", include_axial=True)
    d_resin = spec.clearance(profile="resin_precise", include_axial=True)
    d_fdm = spec.clearance(profile="fdm_standard", include_axial=True)
    d_petg = spec.clearance(profile="petg", include_axial=True)

    assert spec.lower_flank_deg == pytest.approx(FDM_TRAPEZOIDAL_FLANK_DEG)
    assert spec.upper_flank_deg == pytest.approx(FDM_TRAPEZOIDAL_FLANK_DEG)
    assert 90.0 - spec.lower_flank_deg <= 45.0

    for dims, min_eng_ratio in (
        (d_cnc, 0.90),
        (d_resin, 0.85),
        (d_fdm, 0.65),
        (d_petg, 0.60),
    ):
        assert dims.crest_width >= MIN_TRAPEZOIDAL_FLAT_WIDTH
        assert dims.root_width >= MIN_TRAPEZOIDAL_FLAT_WIDTH
        assert dims.radial_engagement > min_eng_ratio * dims.thread_depth
        assert dims.internal_major_diameter > dims.major_diameter
        assert dims.internal_minor_diameter > dims.minor_diameter

    assert d_cnc.radial_clearance < d_resin.radial_clearance < d_fdm.radial_clearance < d_petg.radial_clearance

    # Explicit axial-dominant custom profile increases delta_r to honor free.axial.
    axial_heavy = ToleranceProfile(
        name="custom_axial",
        process="fdm",
        free=FitGrade(radial=0.05, axial=0.50),
        slip=FitGrade(radial=0.03, axial=0.20),
        press=FitGrade(radial=0.02, axial=0.10),
    )
    d_ax = spec.clearance(profile=axial_heavy, include_axial=True)
    assert d_ax.axial_clearance >= 0.50 - 1e-9
    assert d_ax.radial_clearance > d_resin.radial_clearance
    # Without include_axial, only radial clearance is applied.
    d_rad_only = spec.clearance(profile=axial_heavy, include_axial=False)
    assert d_rad_only.radial_clearance == pytest.approx(d_resin.radial_clearance, rel=1e-12)


def test_trapezoidal_thread_validation() -> None:
    with pytest.raises(ValueError, match="major_diameter"):
        ThreadSpec.fdm_trapezoidal(-5.0, 3.0)
    with pytest.raises(ValueError, match="pitch"):
        ThreadSpec.fdm_trapezoidal(20.0, 0.0)
    with pytest.raises(ValueError, match="too fine"):
        ThreadSpec.fdm_trapezoidal(20.0, 1.0)
    with pytest.raises(ValueError, match="flank_deg"):
        ThreadSpec.fdm_trapezoidal(20.0, 3.0, flank_deg=30.0)
    with pytest.raises(ValueError, match="min_flat_width"):
        ThreadSpec.fdm_trapezoidal(20.0, 3.0, min_flat_width=0.0)
    with pytest.raises(ValueError, match="minor_diameter"):
        ThreadSpec.fdm_trapezoidal(3.0, 3.0)
    with pytest.raises(ValueError, match="75%"):
        loose = ToleranceProfile(
            name="ultra_loose",
            process="fdm",
            free=FitGrade(radial=0.80, axial=0.80),
            slip=FitGrade(radial=0.20, axial=0.20),
            press=FitGrade(radial=0.10, axial=0.10),
        )
        ThreadSpec.fdm_trapezoidal(20.0, 2.5).clearance(profile=loose, include_axial=True)
    with pytest.raises(ValueError, match="length"):
        ScrewThread.from_fdm_trapezoidal(20.0, 0.0, pitch=3.0)
    with pytest.raises(ValueError, match="through"):
        ScrewThread.from_fdm_trapezoidal(20.0, 10.0, pitch=3.0).to_cutter(
            through="yes"  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="chamfer_bottom"):
        ScrewThread.from_fdm_trapezoidal(20.0, 10.0, pitch=3.0).male(
            overlap=1.0, chamfer_bottom="yes"  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="continuous"):
        ScrewThread.from_fdm_trapezoidal(
            20.0, 10.0, pitch=3.0, continuous="yes"  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="entry_overcut"):
        ScrewThread.from_fdm_trapezoidal(20.0, 10.0, pitch=3.0).to_cutter(
            entry_overcut=-0.5
        )
    with pytest.raises(ValueError, match="exit_overcut"):
        ScrewThread.from_fdm_trapezoidal(20.0, 10.0, pitch=3.0).to_cutter(
            exit_overcut=-0.5
        )


def test_trapezoidal_thread_mating_positive_controls_and_dfam() -> None:
    """External + internal threads have 0 seated overlap, >0 on axial/radial shift, and 0 C1."""
    major_d = 24.0
    pitch = 3.0
    length = 12.0
    thread = ScrewThread.from_fdm_trapezoidal(
        major_d, length, pitch=pitch, chamfer_ends=(True, True)
    )
    dims = thread.clearance(profile="fdm_standard", include_axial=True)

    t0 = time.perf_counter()
    ext = thread.solid
    cutter = thread.to_cutter(
        profile="fdm_standard",
        through=True,
        include_axial=True,
        chamfer_ends=(True, True),
        entry_overcut=0.5,
        exit_overcut=0.5,
    )
    nut = box_solid(34.0, 34.0, length).cut(cutter)
    elapsed = time.perf_counter() - t0

    assert ext.solid_count == 1 and is_valid_solid(ext)
    assert nut.solid_count == 1 and is_valid_solid(nut)
    assert elapsed < 60.0, f"Thread pair build took unexpectedly long: {elapsed:.2f}s"

    # Seated overlap must be strictly < 1e-4 mm^3.
    assert _vol(ext.intersect(nut)) < 1e-4

    # Positive control 1: axial shift by pitch / 2 slams flanks together.
    axial_ov = _vol(ext.translate((0.0, 0.0, 0.5 * pitch)).intersect(nut))
    assert axial_ov > 40.0, f"Expected large axial interlock overlap, got {axial_ov:.2f} mm^3"

    # Positive control 2: radial shift > clearance slams ridges into bore wall.
    rad_ov = _vol(ext.translate((0.0, dims.radial_clearance + 0.5, 0.0)).intersect(nut))
    assert rad_ov > 20.0, f"Expected large radial interlock overlap, got {rad_ov:.2f} mm^3"

    # Positive measurable radial clearance via B-Rep point classifier at mid-height.
    clf_ext = BRepClass3d_SolidClassifier(ext.to_ocp())
    clf_nut = BRepClass3d_SolidClassifier(nut.to_ocp())
    z_mid = 0.5 * length
    r_ext_max = 0.0
    r_nut_min = 999.0
    r_lo = 0.5 * dims.minor_diameter - 0.1
    r_hi = 0.5 * dims.internal_major_diameter + 0.1
    for i in range(60):
        r = r_lo + (r_hi - r_lo) * i / 59.0
        p = gp_Pnt(0.0, r, z_mid)
        clf_ext.Perform(p, 1e-6)
        if clf_ext.State() == TopAbs_IN:
            r_ext_max = max(r_ext_max, r)
        clf_nut.Perform(p, 1e-6)
        if clf_nut.State() == TopAbs_IN:
            r_nut_min = min(r_nut_min, r)
    measured_gap = r_nut_min - r_ext_max
    assert measured_gap > 0.10, f"Expected positive measurable clearance, got {measured_gap:.3f} mm"
    assert measured_gap == pytest.approx(dims.radial_clearance, abs=0.06)

    # Support-free FDM check: 0.0 mm^2 C1 overhangs on external thread, and
    # <= 0.05 mm^2 concave-sagitta BRepMesh cusp noise on through-chamfered nut
    # (exact analytic flank angle is 42.0 deg <= 45 deg everywhere).
    assert check_overhangs(ext)["ok"] is True
    c1_nut = check_overhangs(nut)
    assert c1_nut["non_bridge_area_mm2"] < 0.05, f"Unexpected nut C1 overhang: {c1_nut}"
    assert check_bridges(nut)["ok"] is True


def test_trapezoidal_thread_blind_and_phase_offset() -> None:
    """Blind cutter leaves solid floor and phase_offset_z aligns arbitrary Z origins."""
    major_d = 22.0
    pitch = 3.0
    z_ext = 2.35  # Non-integer multiple of pitch
    # External thread spans Z in [2.35, 11.35], strictly inside the 12.0 mm blind bore.
    ext = ScrewThread.from_fdm_trapezoidal(major_d, 9.0, pitch=pitch).solid.translate(
        (0.0, 0.0, z_ext)
    )

    # Blind cavity starting at Z = 0, stopping at Z = 12.0 inside a 15 mm block.
    cutter = ScrewThread.from_fdm_trapezoidal(major_d, 12.0, pitch=pitch).to_cutter(
        profile="fdm_standard",
        through=False,
        include_axial=True,
        chamfer_ends=(True, False),
        phase_offset_z=z_ext,
        entry_overcut=0.5,
    )
    block = box_solid(32.0, 32.0, 15.0).cut(cutter)
    assert block.solid_count == 1 and is_valid_solid(block)

    # Solid blind floor at Z = 13.5 remains intact.
    clf = BRepClass3d_SolidClassifier(block.to_ocp())
    clf.Perform(gp_Pnt(0.0, 0.0, 13.5), 1e-6)
    assert clf.State() == TopAbs_IN

    # Phase-registered mating: 0 seated overlap, >0 on axial shift.
    assert _vol(ext.intersect(block)) < 1e-4
    assert _vol(ext.translate((0.0, 0.0, 0.5 * pitch)).intersect(block)) > 30.0


def test_external_thread_male_chamfer_bottom_and_stubs() -> None:
    """male(overlap, chamfer_bottom=True) stays single valid solid with 0 C1 overhang."""
    neck = ScrewThread.from_fdm_trapezoidal(36.0, 9.0, pitch=3.0).male(
        overlap=2.0, chamfer_bottom=True
    )
    assert neck.solid_count == 1 and is_valid_solid(neck)
    bb = neck.bounding_box()
    assert bb.zmin == pytest.approx(-2.0, abs=1e-4)
    assert bb.zmax == pytest.approx(9.0, abs=1e-4)
    c1 = check_overhangs(neck.translate((0.0, 0.0, 2.0)))
    assert c1["ok"] is True and c1["non_bridge_area_mm2"] == 0.0


# ---------------------------------------------------------------------------
# 3. ThreadedContainer tests
# ---------------------------------------------------------------------------


def test_threaded_container_protocols_assembly_explosion_and_demo() -> None:
    """Zero-arg ThreadedContainer satisfies protocols, exposes explosion vector & demo."""
    tc = _cached_threaded_container(profile="fdm_standard")
    assert isinstance(tc, PartProtocol)
    assert isinstance(tc, AssemblyProtocol)

    asm = tc.to_assembly()
    elapsed = _COLD_BUILD_SECS[id(tc)]
    assert isinstance(asm, Assembly)
    assert [p.name for p in asm.parts] == ["Jar Body", "Screw Lid"]
    assert asm.parts[0].explosion_vector == (0.0, 0.0, 0.0)
    assert asm.parts[1].explosion_vector[0] == 0.0
    assert asm.parts[1].explosion_vector[1] == 0.0
    assert asm.parts[1].explosion_vector[2] > 0.0
    assert tc.solid.solid_count == 2
    assert elapsed < 60.0, f"ThreadedContainer default build too slow: {elapsed:.2f}s"

    # Exploding lifts Screw Lid vertically along +Z without moving Jar Body.
    exp = asm.explode(15.0)
    assert exp.parts[0].solid.bounding_box().zmin == pytest.approx(
        asm.parts[0].solid.bounding_box().zmin, abs=1e-4
    )
    vz = asm.parts[1].explosion_vector[2]
    assert (
        exp.parts[1].solid.bounding_box().zmin - asm.parts[1].solid.bounding_box().zmin
    ) == pytest.approx(15.0 * vz, abs=1e-3)

    # Compact tessellation check.
    _, jar_tris = tc.jar_solid.tessellate()
    _, lid_tris = tc.lid_solid.tessellate()
    assert len(jar_tris) < 15000
    assert len(lid_tris) < 15000

    # demo() classmethod returns 2 valid colored pieces.
    demo_pieces = ThreadedContainer.demo(knurled_lid=False, profile="fdm_standard")
    assert len(demo_pieces) == 2
    assert [n for _, n, _ in demo_pieces] == ["Jar Body", "Screw Lid"]


@pytest.mark.parametrize(
    ("label", "kwargs"),
    [
        ("default_knurled", {"profile": "fdm_standard"}),
        ("smooth_lid", {"knurled_lid": False, "profile": "fdm_standard"}),
        (
            "compact_fine",
            {
                "outer_diameter": 40.0,
                "height": 48.0,
                "wall_thickness": 2.0,
                "thread_pitch": 2.5,
                "knurled_lid": True,
                "profile": "fdm_standard",
            },
        ),
        (
            "large_coarse_petg",
            {
                "outer_diameter": 72.0,
                "height": 85.0,
                "wall_thickness": 2.8,
                "thread_pitch": 4.0,
                "knurled_lid": True,
                "profile": "petg",
            },
        ),
        ("cnc_tight", {"knurled_lid": False, "profile": "cnc"}),
        ("resin_precise", {"knurled_lid": False, "profile": "resin_precise"}),
    ],
)
def test_threaded_container_variants_validity_overlap_and_positive_controls(
    label: str, kwargs: dict
) -> None:
    """Every ThreadedContainer variant is flush, single-solid per piece, 0 seated overlap & interlocking."""
    tc = _cached_threaded_container(**kwargs)
    jar = tc.jar_solid
    lid = tc.lid_solid

    assert jar.solid_count == 1 and is_valid_solid(jar), label
    assert lid.solid_count == 1 and is_valid_solid(lid), label

    # Flush outer silhouette & exact overall dimensions.
    jbb = jar.bounding_box()
    lbb = lid.bounding_box()
    abb = tc.solid.bounding_box()
    assert jbb.zmin == pytest.approx(0.0, abs=1e-4)
    assert lbb.zmax == pytest.approx(tc.height, abs=1e-3)
    assert abb.xlen == pytest.approx(tc.outer_diameter, abs=0.15)
    assert abb.ylen == pytest.approx(tc.outer_diameter, abs=0.15)
    assert abs(jbb.xlen - tc.outer_diameter) < 0.05
    assert lbb.xlen <= tc.outer_diameter + 0.05

    # Seated overlap strictly < 1e-4 mm^3.
    assert _vol(jar.intersect(lid)) < 1e-4, f"{label}: non-zero seated overlap"

    # Axial (+pitch/2) and radial (> clearance) positive controls prove helical interlock.
    ax_ov = _vol(jar.intersect(lid.translate((0.0, 0.0, 0.5 * tc.thread_pitch))))
    assert ax_ov > 40.0, f"{label}: weak axial interlock ({ax_ov:.2f} mm^3)"
    rad_ov = _vol(
        jar.intersect(lid.translate((0.0, tc.thread_dims.radial_clearance + 0.5, 0.0)))
    )
    assert rad_ov > 30.0, f"{label}: weak radial interlock ({rad_ov:.2f} mm^3)"


def test_threaded_container_support_free_dfam() -> None:
    """Both Jar Body upright and Screw Lid inverted print 100% support-free (0.0 mm^2 C1)."""
    for knurled in (True, False):
        tc = _cached_threaded_container(knurled_lid=knurled, profile="fdm_standard")
        c1_jar = check_overhangs(tc.jar_solid)
        c2_jar = check_bridges(tc.jar_solid)
        assert c1_jar["ok"] is True and c1_jar["non_bridge_area_mm2"] == 0.0
        assert c2_jar["ok"] is True

        lid_p = tc.lid_print_solid()
        assert lid_p.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
        c1_lid = check_overhangs(lid_p)
        c2_lid = check_bridges(lid_p)
        assert c1_lid["ok"] is True and c1_lid["non_bridge_area_mm2"] == 0.0
        assert c2_lid["ok"] is True


def test_threaded_container_min_wall_lid_rim_thickness() -> None:
    """At minimum wall_thickness=1.2 mm, exterior bevel caps cleanly so lid rim stays >= 0.85 mm."""
    for knurled in (False, True):
        tc = ThreadedContainer(wall_thickness=1.2, knurled_lid=knurled, profile="fdm_standard")
        lid = tc.lid_solid
        assert lid.solid_count == 1 and is_valid_solid(lid)
        assert _vol(tc.jar_solid.intersect(lid)) < 1e-4
        probe = SolidProbe(lid)
        z_rim = tc.lid_z_min + 0.05
        # Sample radial ray along +X from center through rim wall.
        ivs = probe.ray_intervals((0.0, 0.0, z_rim), (1.0, 0.0, 0.0), 0.0, tc.outer_radius + 1.0)
        assert len(ivs) == 1
        rim_w = ivs[0][1] - ivs[0][0]
        assert rim_w >= 0.85, f"knurled={knurled}: rim wall too thin ({rim_w:.3f} mm < 0.85 mm)"


def test_threaded_container_validation() -> None:
    with pytest.raises(ValueError, match="outer_diameter"):
        ThreadedContainer(outer_diameter=0.0)
    with pytest.raises(ValueError, match="height"):
        ThreadedContainer(height=-10.0)
    with pytest.raises(ValueError, match="wall_thickness"):
        ThreadedContainer(wall_thickness=0.8)
    with pytest.raises(ValueError, match="too fine"):
        ThreadedContainer(thread_pitch=1.0)
    with pytest.raises(ValueError, match="knurled_lid"):
        ThreadedContainer(knurled_lid="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="too small|neck inner radius"):
        ThreadedContainer(outer_diameter=16.0, wall_thickness=3.0)
    with pytest.raises(ValueError, match="height=.*too short"):
        ThreadedContainer(height=15.0)


# ---------------------------------------------------------------------------
# 4. DeskClampHook tests
# ---------------------------------------------------------------------------


def test_desk_clamp_hook_protocols_assembly_explosion_and_demo() -> None:
    """Zero-arg DeskClampHook satisfies protocols, exposes -Z screw explosion & demo."""
    dc = _cached_desk_clamp_hook(profile="fdm_standard")
    assert isinstance(dc, PartProtocol)
    assert isinstance(dc, AssemblyProtocol)

    asm = dc.to_assembly()
    elapsed = _COLD_BUILD_SECS[id(dc)]
    assert isinstance(asm, Assembly)
    assert [p.name for p in asm.parts] == ["Clamp Body", "Thumb Screw"]
    assert asm.parts[0].explosion_vector == (0.0, 0.0, 0.0)
    assert asm.parts[1].explosion_vector[0] == 0.0
    assert asm.parts[1].explosion_vector[1] == 0.0
    assert asm.parts[1].explosion_vector[2] < 0.0
    assert dc.solid.solid_count == 2
    assert elapsed < 60.0, f"DeskClampHook default build too slow: {elapsed:.2f}s"

    # Exploding unscrews Thumb Screw along -Z without moving Clamp Body.
    exp = asm.explode(12.0)
    assert exp.parts[0].solid.bounding_box().zmin == pytest.approx(
        asm.parts[0].solid.bounding_box().zmin, abs=1e-4
    )
    vz = asm.parts[1].explosion_vector[2]
    assert (
        exp.parts[1].solid.bounding_box().zmin - asm.parts[1].solid.bounding_box().zmin
    ) == pytest.approx(12.0 * vz, abs=1e-3)

    # Jaw clears desk_thickness_mm with pad + travel margin; pad passes through bore;
    # thumb wheel clears spine X >= 0.
    assert dc.jaw_opening >= dc.desk_thickness_mm + dc.pad_height + 8.0 - 1e-6
    assert dc.pad_diameter < dc.thread_dims.internal_minor_diameter
    assert dc.screw_x + 0.5 * dc.wheel_diameter < -1.0

    # demo() returns 2 valid colored pieces.
    demo_pieces = DeskClampHook.demo(hook_style="hook", profile="fdm_standard")
    assert len(demo_pieces) == 2
    assert [n for _, n, _ in demo_pieces] == ["Clamp Body", "Thumb Screw"]


@pytest.mark.parametrize("hook_style", ["headphone", "hook", "cable_comb"])
def test_desk_clamp_hook_all_styles_validity_overlap_and_positive_controls(
    hook_style: str,
) -> None:
    """All 3 hook_style variants have valid single solids, 0 overlap, and helical interlock."""
    dc = _cached_desk_clamp_hook(
        hook_style=hook_style,
        profile="fdm_standard",
    )
    clamp = dc.clamp_solid
    screw = dc.screw_solid

    assert clamp.solid_count == 1 and is_valid_solid(clamp), hook_style
    assert screw.solid_count == 1 and is_valid_solid(screw), hook_style

    cbb = clamp.bounding_box()
    assert cbb.zmin == pytest.approx(0.0, abs=1e-3)
    assert cbb.ylen == pytest.approx(dc.clamp_width, abs=0.05)
    assert cbb.xmax == pytest.approx(dc.spine_thickness + dc.hook_depth, abs=0.1)

    # Seated overlap strictly < 1e-4 mm^3.
    assert _vol(clamp.intersect(screw)) < 1e-4, f"{hook_style}: seated overlap"

    # Axial (+pitch/2) and radial (> clearance) positive controls prove helical interlock.
    ax_ov = _vol(clamp.intersect(screw.translate((0.0, 0.0, 0.5 * dc.thread_pitch))))
    assert ax_ov > 30.0, f"{hook_style}: weak axial interlock ({ax_ov:.2f} mm^3)"
    rad_ov = _vol(
        clamp.intersect(screw.translate((0.0, dc.thread_dims.radial_clearance + 0.6, 0.0)))
    )
    assert rad_ov > 20.0, f"{hook_style}: weak radial interlock ({rad_ov:.2f} mm^3)"


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "resin_precise", "cnc"])
def test_desk_clamp_hook_zero_overlap_across_profiles(profile_name: str) -> None:
    dc = _cached_desk_clamp_hook(hook_style="hook", profile=profile_name)
    assert dc.clamp_solid.solid_count == 1 and dc.screw_solid.solid_count == 1
    assert _vol(dc.clamp_solid.intersect(dc.screw_solid)) < 1e-4
    assert (
        _vol(dc.clamp_solid.intersect(dc.screw_solid.translate((0.0, 0.0, 0.5 * dc.thread_pitch))))
        > 30.0
    )


def test_desk_clamp_hook_custom_desk_thickness_and_width() -> None:
    """Thin/thick desks and narrow/wide clamps build cleanly with zero seated overlap."""
    for kwargs in (
        {"desk_thickness_mm": 12.0, "clamp_width": 20.0, "hook_depth": 30.0, "hook_style": "hook"},
        {"desk_thickness_mm": 45.0, "clamp_width": 34.0, "hook_depth": 55.0, "hook_style": "headphone"},
        {"desk_thickness_mm": 22.0, "clamp_width": 24.0, "hook_depth": 52.0, "hook_style": "cable_comb"},
    ):
        dc = DeskClampHook(profile="fdm_standard", **kwargs)
        assert dc.clamp_solid.solid_count == 1 and is_valid_solid(dc.clamp_solid)
        assert dc.screw_solid.solid_count == 1 and is_valid_solid(dc.screw_solid)
        assert _vol(dc.clamp_solid.intersect(dc.screw_solid)) < 1e-4
        assert (
            dc.upper_jaw_inner_z - dc.pad_top_z
        ) == pytest.approx(dc.desk_thickness_mm, abs=1e-4)


@pytest.mark.parametrize(
    ("desk_t", "width", "depth"),
    [
        (5.0, 18.0, 18.0),
        (5.0, 28.0, 60.0),
        (18.0, 28.0, 95.0),
        (28.0, 28.0, 120.0),
    ],
)
def test_desk_clamp_j_hook_extreme_thin_desk_and_deep_hook_regression(
    desk_t: float,
    width: float,
    depth: float,
) -> None:
    """Regression: thin desks with deep J-hooks cap bowl radius safely instead of self-intersecting."""
    dc = DeskClampHook(
        desk_thickness_mm=desk_t,
        clamp_width=width,
        hook_depth=depth,
        hook_style="hook",
        profile="fdm_standard",
    )
    clamp = dc.clamp_solid
    assert clamp.solid_count == 1 and is_valid_solid(clamp)
    bb = clamp.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-3)
    assert bb.xmax == pytest.approx(dc.spine_thickness + depth, abs=0.1)


def test_desk_clamp_hook_style_geometry_probes() -> None:
    """B-Rep probes confirm cable comb retaining bays, headphone lip, and hook cavity."""
    # Cable comb has >= 4 open vertical slots at default hook_depth=45 mm.
    cc = _cached_desk_clamp_hook(hook_style="cable_comb", profile="fdm_standard")
    assert cc.comb_slot_count >= 4
    probe_cc = SolidProbe(cc.clamp_solid)
    # Ray along +X through the open cable bay zone (+Y side of comb top plate)
    # must cross solid fingers separated by open bays (multiple intervals).
    z_mid_comb = cc.clamp_top_z - 0.5 * cc.upper_jaw_thickness
    y_bay_line = 0.5 * cc.clamp_width - 5.0
    ivs = probe_cc.ray_intervals(
        (cc.spine_thickness + 1.0, y_bay_line, z_mid_comb),
        (1.0, 0.0, 0.0),
        0.0,
        cc.hook_depth,
    )
    assert len(ivs) >= cc.comb_slot_count, (
        f"Expected >= {cc.comb_slot_count} separated comb finger intervals, got {ivs}"
    )

    # Headphone cradle has open air directly above saddle mid while front lip rises higher.
    hp = _cached_desk_clamp_hook(hook_style="headphone", profile="fdm_standard")
    probe_hp = SolidProbe(hp.clamp_solid)
    x_mid = hp.spine_thickness + 0.45 * hp.hook_depth
    x_lip = hp.spine_thickness + hp.hook_depth - 3.5
    mid_z_ivs = probe_hp.ray_intervals((x_mid, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, 60.0)
    lip_z_ivs = probe_hp.ray_intervals((x_lip, 0.0, -2.0), (0.0, 0.0, 1.0), 0.0, 60.0)
    assert mid_z_ivs and lip_z_ivs
    assert lip_z_ivs[-1][1] > mid_z_ivs[-1][1] + 8.0


def test_desk_clamp_hook_dfam_print_orientations() -> None:
    """Thumb Screw prints 100% support-free; Clamp Body side-print has 0 non-bore overhangs."""
    c1_areas: dict[str, float] = {}
    for style in ("headphone", "hook", "cable_comb"):
        dc = _cached_desk_clamp_hook(hook_style=style, profile="fdm_standard")
        clamp_p = dc.clamp_print_solid()
        assert clamp_p.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
        assert check_bridges(clamp_p)["ok"] is True

        c1_c = check_overhangs(clamp_p)
        c1_areas[style] = c1_c["non_bridge_area_mm2"]
        # Every overhang region on side-printed Clamp Body belongs solely to the
        # horizontal lower-jaw threaded bore crown around x == screw_x.
        for reg in c1_c["regions"]:
            assert abs(reg["center"]["x"] - dc.screw_x) < 0.5 * dc.thread_dims.internal_major_diameter + 1.0, (
                f"{style}: unexpected non-bore overhang region {reg}"
            )

    # Identical bore-only C1 area across all 3 styles proves 0.0 mm^2 overhangs
    # on C-frame, headphone saddle, J-hook, AND cable comb; pin the accepted
    # ~92.4 mm^2 OH3 horizontal bore-crown area against regressions.
    assert c1_areas["hook"] < 100.0, f"Unexpected bore C1 overhang regression: {c1_areas['hook']:.2f} mm^2"
    assert c1_areas["headphone"] == pytest.approx(c1_areas["hook"], abs=1e-3)
    assert c1_areas["cable_comb"] == pytest.approx(c1_areas["hook"], abs=1e-3)

    # Thumb Screw prints upright on its flat ribbed thumb wheel with 0.0 mm^2 overhangs.
    screw_p = _cached_desk_clamp_hook(profile="fdm_standard").screw_print_solid()
    assert screw_p.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    c1_s = check_overhangs(screw_p)
    assert c1_s["ok"] is True and c1_s["non_bridge_area_mm2"] == 0.0
    assert check_bridges(screw_p)["ok"] is True


def test_desk_clamp_hook_validation() -> None:
    with pytest.raises(ValueError, match="desk_thickness_mm"):
        DeskClampHook(desk_thickness_mm=2.0)
    with pytest.raises(ValueError, match="desk_thickness_mm"):
        DeskClampHook(desk_thickness_mm=200.0)
    with pytest.raises(ValueError, match="clamp_width"):
        DeskClampHook(clamp_width=12.0)
    with pytest.raises(ValueError, match="hook_depth"):
        DeskClampHook(hook_depth=10.0)
    with pytest.raises(ValueError, match="hook_style"):
        DeskClampHook(hook_style="clip")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="positive finite"):
        DeskClampHook(desk_thickness_mm=True)  # type: ignore[arg-type]
    assert FDM_TRAPEZOIDAL_FLANK_DEG >= 45.0


# ---------------------------------------------------------------------------
# 5. Profile-read purity & true helical unscrewing kinematics
# ---------------------------------------------------------------------------


def test_single_profile_read_tracking_no_spurious_cnc() -> None:
    """Building ThreadedContainer & DeskClampHook logs ONLY the requested profile."""
    with track_profile_reads() as tc_reads:
        tc = ThreadedContainer(knurled_lid=False, profile="petg")
        _ = tc.jar_solid
        _ = tc.lid_solid
    assert tc_reads, "Expected at least one profile read for ThreadedContainer"
    assert {p.name for p in tc_reads} == {"petg"}, (
        f"Spurious extra profiles read during ThreadedContainer build: "
        f"{sorted({p.name for p in tc_reads})}"
    )

    with track_profile_reads() as dc_reads:
        dc = DeskClampHook(hook_style="hook", profile="petg")
        _ = dc.clamp_solid
        _ = dc.screw_solid
    assert dc_reads, "Expected at least one profile read for DeskClampHook"
    assert {p.name for p in dc_reads} == {"petg"}, (
        f"Spurious extra profiles read during DeskClampHook build: "
        f"{sorted({p.name for p in dc_reads})}"
    )


def test_true_helical_unscrewing_and_wrong_hand_collision() -> None:
    """Right-hand helical unscrewing has 0 interference; wrong-hand turn collides."""
    # 1. ThreadedContainer: right-hand lid unscrews by (+theta, +dz = pitch * theta / 360).
    tc = _cached_threaded_container(knurled_lid=False, profile="fdm_standard")
    jar = tc.jar_solid
    lid = tc.lid_solid
    for deg in (90.0, 270.0, 540.0):
        dz = tc.thread_pitch * (deg / 360.0)
        unscrewed = lid.rotate("Z", deg).translate((0.0, 0.0, dz))
        assert _vol(jar.intersect(unscrewed)) < 1e-4, f"Jar/Lid helical collision at {deg} deg"
    # Wrong-hand positive control: turning -90 deg while lifting +pitch/4 creates
    # a 180-deg (half-pitch) phase mismatch and jams the threads.
    wrong_lid = lid.rotate("Z", -90.0).translate((0.0, 0.0, 0.25 * tc.thread_pitch))
    assert _vol(jar.intersect(wrong_lid)) > 40.0

    # 2. DeskClampHook: right-hand thumb screw unscrews downward (-theta around screw_x, -dz).
    dc = _cached_desk_clamp_hook(hook_style="hook", profile="fdm_standard")
    clamp = dc.clamp_solid
    screw = dc.screw_solid
    origin = (dc.screw_x, 0.0, 0.0)
    for deg in (90.0, 270.0, 540.0):
        dz = -dc.thread_pitch * (deg / 360.0)
        unscrewed = screw.rotate("Z", -deg, origin=origin).translate((0.0, 0.0, dz))
        assert _vol(clamp.intersect(unscrewed)) < 1e-4, f"Clamp/Screw helical collision at {deg} deg"
    # Wrong-hand positive control: turning +90 deg while moving -pitch/4 jams threads.
    wrong_screw = screw.rotate("Z", 90.0, origin=origin).translate(
        (0.0, 0.0, -0.25 * dc.thread_pitch)
    )
    assert _vol(clamp.intersect(wrong_screw)) > 30.0
