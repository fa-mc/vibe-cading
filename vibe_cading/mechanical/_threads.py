# SPDX-License-Identifier: Apache-2.0

"""Shared internal 45-degree FDM trapezoidal helical thread helper.

Private module shared by :class:`~vibe_cading.mechanical.enclosures.threaded_container.ThreadedContainer`
and :class:`~vibe_cading.mechanical.mounts.desk_clamp_hook.DeskClampHook`.

Kept free of public classes (so ``engine_api.json`` stays unaffected) and free
of top-level CAD kernel imports (``build123d`` / ``OCP`` load lazily inside
geometry builders via :func:`~vibe_cading._b123d_utils.require_build123d`).

Why this exists alongside :class:`~vibe_cading.mechanical.threads.ScrewThread`
-----------------------------------------------------------------------------
:meth:`~vibe_cading.mechanical.threads.ThreadSpec.fdm` uses a ``0.125 * pitch``
crest flat (``0.375 mm`` at ``3 mm`` pitch) and 1-lead tiling for general-purpose
long fasteners. Container jars and clamp thumb screws instead need symmetric
blunt crests and roots (``>= 0.45 mm``), continuous seam-free helical ribbons
with arbitrary ``phase_offset_z`` registration, conical entry/exit internal
lead-in countersinks, and radial shifts honoring both ``profile.free.radial``
and ``profile.free.axial``. Boundary sewing reuses
:func:`vibe_cading.mechanical.threads.thread._sew_faces_to_solid`.

Geometry & DfAM invariants
--------------------------
* **Support-free symmetric flanks:** default flank half-angle is ``48.0°`` from
  horizontal (``42.0°`` overhang from vertical — strictly ``<= 45°`` even after
  helical lead tilt and B-Rep tessellation), so both upright external threads
  and upright/inverted internal threaded bores print support-free on FDM.
* **Blunt crest & root flats:** minimum crest and root flat axial width is
  ``>= 0.45 mm`` (never knife-edge slivers).
* **Profile-driven clearances:** derives radial shift ``delta_r`` from
  ``resolve_profile(profile)`` honoring both ``profile.free.radial`` (normal
  and radial flank clearance) and ``profile.free.axial`` (total axial play),
  guaranteeing zero seated solid overlap (``< 1e-4 mm^3``) with positive
  helical interlocking.
* **OCCT robustness:** embeds the swept helical ridge root ``0.15–0.25 mm``
  inside the core cylinder to eliminate coincident-face boolean seams, builds
  one continuous seam-free helical ribbon, and trims entry/exit ends with clean
  conical lead-in bevels.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid

# Default flank half-angle measured from horizontal (48.0 deg -> 42.0 deg
# overhang from vertical, strictly inside the 45 deg FDM support-free limit).
FDM_TRAPEZOIDAL_FLANK_DEG: float = 48.0
# Minimum blunt crest & root flat axial width (mm; >= 1 extrusion width).
MIN_TRAPEZOIDAL_CREST_WIDTH: float = 0.45
# Nominal helical ridge root embed into host core cylinder (mm).
DEFAULT_ROOT_EMBED: float = 0.20


def _require_finite_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {value!r})")
    return fval


@dataclass(frozen=True)
class _TrapezoidalThreadDims:
    """Pure-math dimensional summary for a 45-degree FDM trapezoidal thread pair."""

    major_diameter: float
    minor_diameter: float
    pitch_diameter: float
    pitch: float
    flank_deg: float
    crest_width: float
    root_width: float
    thread_depth: float
    radial_clearance: float
    flank_normal_clearance: float
    axial_clearance: float
    radial_engagement: float
    internal_major_diameter: float
    internal_minor_diameter: float
    embed_depth: float
    profile_name: str


@dataclass(frozen=True)
class _NominalTrapezoidalDims:
    """Profile-free nominal geometry for a 45-degree FDM trapezoidal thread."""

    major_diameter: float
    minor_diameter: float
    pitch: float
    flank_deg: float
    crest_width: float
    thread_depth: float
    embed_depth: float


def _compute_nominal_trapezoidal(
    major_diameter: float,
    pitch: float,
    *,
    flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
    embed_depth: float = DEFAULT_ROOT_EMBED,
) -> _NominalTrapezoidalDims:
    """Validate and compute nominal external thread geometry without reading any profile."""
    maj = _require_finite_float("major_diameter", major_diameter)
    p = _require_finite_float("pitch", pitch)
    ang = _require_finite_float("flank_deg", flank_deg)
    emb = _require_finite_float("embed_depth", embed_depth)

    if maj <= 0.0:
        raise ValueError(f"major_diameter must be > 0 (got {maj})")
    if p <= 0.0:
        raise ValueError(f"pitch must be > 0 (got {p})")
    if not (45.0 <= ang <= 60.0):
        raise ValueError(
            f"flank_deg must be in [45.0, 60.0] for support-free <=45 deg FDM "
            f"overhang (got {ang})"
        )
    if not (0.05 <= emb <= 0.5):
        raise ValueError(f"embed_depth must be in [0.05, 0.5] mm (got {emb})")

    flat_w = max(MIN_TRAPEZOIDAL_CREST_WIDTH, 0.18 * p)
    flank_z_sum = p - 2.0 * flat_w
    if flank_z_sum <= 0.35:
        raise ValueError(
            f"pitch={p:.3f} mm is too fine for blunt >= {MIN_TRAPEZOIDAL_CREST_WIDTH:.2f} mm "
            f"crest/root flats (need pitch > {2.0 * MIN_TRAPEZOIDAL_CREST_WIDTH + 0.35:.2f} mm; "
            "coarser pitches >= 2.0 mm are required for standard FDM clearances)"
        )

    tan_a = math.tan(math.radians(ang))
    depth = 0.5 * flank_z_sum / tan_a
    minor_d = maj - 2.0 * depth
    if minor_d <= 2.0:
        raise ValueError(
            f"major_diameter={maj:.2f} mm is too small for pitch={p:.2f} mm "
            f"(derived minor_diameter={minor_d:.2f} mm <= 2.0 mm)"
        )

    # Clamp root embed so embedded flank extensions never touch adjacent turns.
    w_root = flat_w + flank_z_sum
    max_embed_pitch = (0.94 * p - w_root) / (2.0 * tan_a)
    eff_embed = min(emb, 0.25 * (0.5 * minor_d), max(0.05, max_embed_pitch))

    return _NominalTrapezoidalDims(
        major_diameter=maj,
        minor_diameter=minor_d,
        pitch=p,
        flank_deg=ang,
        crest_width=flat_w,
        thread_depth=depth,
        embed_depth=eff_embed,
    )


def compute_trapezoidal_thread(
    major_diameter: float,
    pitch: float,
    *,
    profile: ProfileSpec = None,
    flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
    embed_depth: float = DEFAULT_ROOT_EMBED,
) -> _TrapezoidalThreadDims:
    """Compute validated pure-math 45-degree FDM trapezoidal thread dimensions.

    Imports zero CAD kernels so model constructors can validate geometry and
    derive dependent radii before any B-Rep is built.
    """
    nom = _compute_nominal_trapezoidal(
        major_diameter,
        pitch,
        flank_deg=flank_deg,
        embed_depth=embed_depth,
    )
    tan_a = math.tan(math.radians(nom.flank_deg))
    sin_a = math.sin(math.radians(nom.flank_deg))

    prof: ToleranceProfile = resolve_profile(profile)
    c_rad = float(prof.free.radial)
    c_ax = float(prof.free.axial)
    if c_rad < 0.0 or c_ax < 0.0:
        raise ValueError(
            f"Profile {prof.name!r} free clearances must be >= 0 for threads "
            f"(got radial={c_rad}, axial={c_ax})"
        )

    # Pure radial shift delta_r simultaneously gives:
    # - radial crest/root clearance = delta_r >= c_rad
    # - flank-normal clearance = delta_r * sin(ang) >= c_rad
    # - total axial flank clearance = 2 * delta_r * tan(ang) >= c_ax
    # while keeping internal solid ridge crest width identically equal to flat_w.
    delta_r = max(
        c_rad / sin_a,
        0.5 * c_ax / tan_a,
    )
    if delta_r >= 0.70 * nom.thread_depth:
        raise ValueError(
            f"Profile {prof.name!r} clearance (radial={c_rad:.3f}, axial={c_ax:.3f} mm) "
            f"yields radial shift {delta_r:.3f} mm >= 70% of thread depth "
            f"({nom.thread_depth:.3f} mm) at pitch={nom.pitch:.2f} mm; "
            "use a coarser pitch or tighter profile."
        )

    return _TrapezoidalThreadDims(
        major_diameter=nom.major_diameter,
        minor_diameter=nom.minor_diameter,
        pitch_diameter=0.5 * (nom.major_diameter + nom.minor_diameter),
        pitch=nom.pitch,
        flank_deg=nom.flank_deg,
        crest_width=nom.crest_width,
        root_width=nom.crest_width,
        thread_depth=nom.thread_depth,
        radial_clearance=delta_r,
        flank_normal_clearance=delta_r * sin_a,
        axial_clearance=2.0 * delta_r * tan_a,
        radial_engagement=nom.thread_depth - delta_r,
        internal_major_diameter=nom.major_diameter + 2.0 * delta_r,
        internal_minor_diameter=nom.minor_diameter + 2.0 * delta_r,
        embed_depth=nom.embed_depth,
        profile_name=prof.name,
    )


def _build_continuous_helical_core_and_ridge(
    bd: Any,
    *,
    r_root: float,
    r_crest: float,
    pitch: float,
    flank_deg: float,
    crest_width: float,
    embed: float,
    z_lo: float,
    z_hi: float,
    phase_offset_z: float = 0.0,
) -> Solid:
    """Build a continuous seam-free helical core + embedded ridge covering ``[z_lo, z_hi]``.

    Anchors the helix start ``z_start`` at ``k * pitch + (phase_offset_z % pitch)``
    strictly below ``z_lo`` and spans an exact integer number of turns strictly
    above ``z_hi`` so helical phase matches any mating thread whose local
    ``Z = 0`` is shifted by ``phase_offset_z`` relative to this frame.
    """
    from OCP.BRepFill import BRepFill

    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.threads.thread import _sew_faces_to_solid

    tan_a = math.tan(math.radians(flank_deg))
    depth = r_crest - r_root
    dz_flank = depth * tan_a
    extra_z = embed * tan_a

    r_in = r_root - embed
    z0 = -extra_z
    z1 = dz_flank
    z2 = dz_flank + crest_width
    z3 = 2.0 * dz_flank + crest_width + extra_z

    # Exact integer-pitch + phase_mod anchor below z_lo and integer-turn span
    # above z_hi guarantee phase registration and keep ribbon end-caps at
    # theta=0 strictly outside [z_lo, z_hi].
    phase_mod = phase_offset_z % pitch
    k_bot = math.floor((z_lo - phase_mod) / pitch) - 1
    z_start = k_bot * pitch + phase_mod
    n_turns = math.ceil((z_hi - z_start) / pitch) + 1
    span = n_turns * pitch

    e0 = bd.Edge.make_helix(pitch=pitch, height=span, radius=r_in, center=(0.0, 0.0, z_start + z0))
    e1 = bd.Edge.make_helix(pitch=pitch, height=span, radius=r_crest, center=(0.0, 0.0, z_start + z1))
    e2 = bd.Edge.make_helix(pitch=pitch, height=span, radius=r_crest, center=(0.0, 0.0, z_start + z2))
    e3 = bd.Edge.make_helix(pitch=pitch, height=span, radius=r_in, center=(0.0, 0.0, z_start + z3))

    f0 = BRepFill.Face_s(e0.wrapped, e1.wrapped)
    f1 = BRepFill.Face_s(e1.wrapped, e2.wrapped)
    f2 = BRepFill.Face_s(e2.wrapped, e3.wrapped)
    f3 = BRepFill.Face_s(e3.wrapped, e0.wrapped)

    cap_bot_pts = [
        (r_in, 0.0, z_start + z0),
        (r_crest, 0.0, z_start + z1),
        (r_crest, 0.0, z_start + z2),
        (r_in, 0.0, z_start + z3),
    ]
    cap_top_pts = [(x, y, z + span) for (x, y, z) in cap_bot_pts]
    cap_bot = bd.Face(bd.Wire.make_polygon(cap_bot_pts, close=True)).wrapped
    cap_top = bd.Face(bd.Wire.make_polygon(cap_top_pts, close=True)).wrapped
    ribbon = _sew_faces_to_solid([f0, f1, f2, f3, cap_bot, cap_top], tol=1e-6)

    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    core = Solid.from_native(
        bd.Pos(0.0, 0.0, z_start - 0.5)
        * bd.Cylinder(radius=r_root, height=span + 1.0, align=align_min)
    )
    return core.union(ribbon)


def build_external_thread(
    major_diameter: float,
    pitch: float,
    length: float,
    *,
    inner_diameter: float = 0.0,
    chamfer_bottom: bool = True,
    chamfer_top: bool = True,
    bottom_stub: float = 0.0,
    top_stub: float = 0.0,
    flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
    embed_depth: float = DEFAULT_ROOT_EMBED,
) -> Solid:
    """Build a 45-degree FDM trapezoidal external helical thread on ``Z ∈ [0, length]``.

    Parameters
    ----------
    major_diameter:
        Nominal outer crest diameter (mm).
    pitch:
        Axial pitch between adjacent thread ridges (mm).
    length:
        Axial threaded length (mm, ``> 0``).
    inner_diameter:
        Optional concentric smooth bore diameter (mm) for hollow threaded necks
        (``0.0`` produces a solid core).
    chamfer_bottom, chamfer_top:
        When ``True``, apply clean ``flank_deg`` conical lead-in/lead-out
        bevels at ``Z = 0`` and/or ``Z = length`` so mating engages smoothly
        without sharp helical exit slivers. Skipped automatically if
        ``length`` is shorter than the lead-in cone height (standard usage
        always has ``length >= 2 * pitch``).
    bottom_stub, top_stub:
        Optional root-radius cylindrical extensions into ``Z ∈ [-bottom_stub, 0]``
        and/or ``Z ∈ [length, length + top_stub]`` for non-coplanar boolean
        union onto a host body.
    flank_deg:
        Symmetric flank angle from horizontal (default ``48.0°`` -> ``42.0°``
        overhang from vertical, strictly ``<= 45°``).
    embed_depth:
        Nominal helical ridge root embed into the core cylinder (mm; default ``0.20``).
    """
    from OCP.BRepCheck import BRepCheck_Analyzer

    from vibe_cading.geometry import GeometryError, Solid

    length_f = _require_finite_float("length", length)
    inner_d = _require_finite_float("inner_diameter", inner_diameter)
    bot_stub = _require_finite_float("bottom_stub", bottom_stub)
    top_stub_f = _require_finite_float("top_stub", top_stub)

    if length_f <= 0.0:
        raise ValueError(f"length must be > 0 (got {length_f})")
    if inner_d < 0.0:
        raise ValueError(f"inner_diameter must be >= 0 (got {inner_d})")
    if bot_stub < 0.0 or top_stub_f < 0.0:
        raise ValueError("bottom_stub and top_stub must be >= 0")

    # Profile-free nominal validation: external threads carry no profile
    # clearance and must never trigger an unrelated resolve_profile() read.
    dims = _compute_nominal_trapezoidal(
        major_diameter,
        pitch,
        flank_deg=flank_deg,
        embed_depth=embed_depth,
    )
    if inner_d > 0.0 and inner_d >= dims.minor_diameter - 0.8:
        raise ValueError(
            f"inner_diameter={inner_d:.2f} mm leaves < 0.4 mm wall under "
            f"thread minor_diameter={dims.minor_diameter:.2f} mm"
        )

    bd = require_build123d("mechanical._threads.build_external_thread")
    r_crest = 0.5 * dims.major_diameter
    r_root = 0.5 * dims.minor_diameter
    tan_a = math.tan(math.radians(dims.flank_deg))

    raw = _build_continuous_helical_core_and_ridge(
        bd,
        r_root=r_root,
        r_crest=r_crest,
        pitch=dims.pitch,
        flank_deg=dims.flank_deg,
        crest_width=dims.crest_width,
        embed=dims.embed_depth,
        z_lo=0.0,
        z_hi=length_f,
    )

    # Revolved clipping envelope with optional flank_deg (<= 45 deg overhang)
    # conical lead-in/out chamfers trimming thread starts cleanly to r_root.
    r_out = r_crest + 1.0
    if chamfer_bottom and chamfer_top:
        max_c = 0.42 * length_f / tan_a
    elif chamfer_bottom or chamfer_top:
        max_c = 0.82 * length_f / tan_a
    else:
        max_c = 0.0
    c_rad = min(dims.thread_depth, max_c)
    # Tiny setback inside r_root prevents tangential sliver at the core seam.
    r_end = max(0.2, r_crest - c_rad - min(0.03, 0.03 * dims.thread_depth))
    cone_h = (r_out - r_end) * tan_a

    env_pts: list[tuple[float, float]] = []
    if chamfer_bottom and cone_h < length_f:
        env_pts.extend([(0.0, 0.0), (r_end, 0.0), (r_out, cone_h)])
    else:
        env_pts.extend([(0.0, 0.0), (r_out, 0.0)])

    if chamfer_top and cone_h < length_f:
        env_pts.extend([(r_out, length_f - cone_h), (r_end, length_f), (0.0, length_f)])
    else:
        env_pts.extend([(r_out, length_f), (0.0, length_f)])

    wire = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in env_pts], close=True)
    env = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
    result = raw.intersect(env)

    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    # Add optional root-radius host-attachment stubs (overlapping interior by
    # 0.25 mm for non-coplanar OCCT union).
    stub_overlap = min(0.25, 0.4 * length_f)
    if bot_stub > 0.0:
        stub = Solid.from_native(
            bd.Pos(0.0, 0.0, -bot_stub)
            * bd.Cylinder(radius=r_root, height=bot_stub + stub_overlap, align=align_min)
        )
        result = result.union(stub)
    if top_stub_f > 0.0:
        stub = Solid.from_native(
            bd.Pos(0.0, 0.0, length_f - stub_overlap)
            * bd.Cylinder(radius=r_root, height=top_stub_f + stub_overlap, align=align_min)
        )
        result = result.union(stub)

    if inner_d > 0.0:
        z_bore_lo = -bot_stub - 1.0
        bore_h = (length_f + top_stub_f + bot_stub) + 2.0
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, z_bore_lo)
            * bd.Cylinder(radius=0.5 * inner_d, height=bore_h, align=align_min)
        )
        result = result.cut(bore)

    if result.solid_count != 1:
        raise GeometryError(
            f"build_external_thread expected solid_count == 1, got {result.solid_count}"
        )
    if not BRepCheck_Analyzer(result.to_ocp()).IsValid():
        raise GeometryError("build_external_thread failed OCCT BRepCheck_Analyzer")
    return result


def build_internal_thread_cutter(
    major_diameter: float,
    pitch: float,
    length: float,
    *,
    profile: ProfileSpec = None,
    chamfer_bottom: bool = True,
    chamfer_top: bool = True,
    entry_overcut: float = 0.5,
    exit_overcut: float = 0.5,
    through: bool = True,
    phase_offset_z: float = 0.0,
    flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
    embed_depth: float = DEFAULT_ROOT_EMBED,
) -> Solid:
    """Build a phase-registered 45-degree FDM trapezoidal internal thread bore cutter.

    Aligns identically in helical phase with :func:`build_external_thread` of
    the same ``major_diameter`` and ``pitch`` when ``phase_offset_z`` equals
    ``z_external_origin - z_internal_origin``. Clearances are derived from
    ``resolve_profile(profile)`` (both ``profile.free.radial`` and
    ``profile.free.axial``).

    Parameters
    ----------
    major_diameter:
        Nominal external thread major diameter being mated (mm).
    pitch:
        Axial pitch (mm).
    length:
        Target threaded bore length along ``Z ∈ [0, length]`` (mm, ``> 0``).
    profile:
        Manufacturing tolerance profile (resolved via :func:`resolve_profile`).
    chamfer_bottom:
        Add a ``flank_deg`` conical entry lead-in countersink at ``Z = 0``
        (trims feather-edge thread starts at the open mouth).
    chamfer_top:
        Add a ``flank_deg`` conical exit lead-in countersink at ``Z = length``
        (applied when ``through=True``).
    entry_overcut:
        Outward overcut extending below ``Z = 0`` into open air (mm, ``>= 0``).
    exit_overcut:
        Outward overcut extending above ``Z = length`` when ``through=True``
        (mm, ``>= 0``).
    through:
        When ``True``, cuts cleanly through both ``Z = 0`` and ``Z = length``;
        when ``False`` (blind threaded cavity entering from ``Z = 0``), stops
        cleanly at ``Z = length`` with a flat terminal ceiling.
    phase_offset_z:
        Axial offset ``z_ext_origin - z_int_origin`` (mm) registering helical
        phase to a mating external thread placed at a different world Z.
    """
    from OCP.BRepCheck import BRepCheck_Analyzer

    from vibe_cading.geometry import GeometryError, Solid

    length_f = _require_finite_float("length", length)
    e_ov = _require_finite_float("entry_overcut", entry_overcut)
    x_ov = _require_finite_float("exit_overcut", exit_overcut)
    phase_z = _require_finite_float("phase_offset_z", phase_offset_z)

    if length_f <= 0.0:
        raise ValueError(f"length must be > 0 (got {length_f})")
    if e_ov < 0.0 or x_ov < 0.0:
        raise ValueError("entry_overcut and exit_overcut must be >= 0")
    if not isinstance(through, bool):
        raise ValueError(f"through must be a bool (got {through!r})")

    dims = compute_trapezoidal_thread(
        major_diameter,
        pitch,
        profile=profile,
        flank_deg=flank_deg,
        embed_depth=embed_depth,
    )

    bd = require_build123d("mechanical._threads.build_internal_thread_cutter")
    r_crest_cut = 0.5 * dims.internal_major_diameter
    r_root_cut = 0.5 * dims.internal_minor_diameter

    z_lo = -e_ov
    z_hi = length_f + (x_ov if through else 0.0)

    raw = _build_continuous_helical_core_and_ridge(
        bd,
        r_root=r_root_cut,
        r_crest=r_crest_cut,
        pitch=dims.pitch,
        flank_deg=dims.flank_deg,
        crest_width=dims.crest_width,
        embed=dims.embed_depth,
        z_lo=z_lo,
        z_hi=z_hi,
        phase_offset_z=phase_z,
    )

    # Clip cleanly to [z_lo, z_hi].
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    clip = Solid.from_native(
        bd.Pos(0.0, 0.0, z_lo)
        * bd.Cylinder(radius=r_crest_cut + 1.0, height=z_hi - z_lo, align=align_min)
    )
    cutter = raw.intersect(clip)

    # Conical lead-in countersinks at open mouth(s) trim sharp helical entry
    # feather-edges and ensure smooth self-centering thread engagement.
    # Use a steeper 52-deg cone (38-deg overhang from vertical) so the
    # cone-to-helicoid intersection stays cleanly below 45-deg under tessellation.
    tan_cone = math.tan(math.radians(max(dims.flank_deg + 4.0, 52.0)))
    r_flare = r_crest_cut + min(0.30, 0.35 * dims.thread_depth)
    cone_h = min((r_flare - r_root_cut) * tan_cone, 0.35 * length_f)
    r_cone_inner = max(0.2, r_flare - cone_h / tan_cone)

    if chamfer_bottom and cone_h > 0.05:
        pts_bot = [
            (0.0, z_lo),
            (r_flare, z_lo),
            (r_flare, 0.0),
            (r_cone_inner, cone_h),
            (0.0, cone_h),
        ]
        wire_bot = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in pts_bot], close=True)
        cone_bot = Solid.from_native(bd.revolve(bd.Face(wire_bot), axis=bd.Axis.Z))
        cutter = cutter.union(cone_bot)

    if through and chamfer_top and cone_h > 0.05:
        pts_top = [
            (0.0, length_f - cone_h),
            (r_cone_inner, length_f - cone_h),
            (r_flare, length_f),
            (r_flare, z_hi),
            (0.0, z_hi),
        ]
        wire_top = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in pts_top], close=True)
        cone_top = Solid.from_native(bd.revolve(bd.Face(wire_top), axis=bd.Axis.Z))
        cutter = cutter.union(cone_top)

    if cutter.solid_count != 1:
        raise GeometryError(
            f"build_internal_thread_cutter expected solid_count == 1, got {cutter.solid_count}"
        )
    if not BRepCheck_Analyzer(cutter.to_ocp()).IsValid():
        raise GeometryError("build_internal_thread_cutter failed OCCT BRepCheck_Analyzer")
    return cutter
