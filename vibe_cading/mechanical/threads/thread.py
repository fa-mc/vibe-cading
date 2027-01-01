# SPDX-License-Identifier: Apache-2.0

"""Native ``build123d`` / OCCT 3D helical screw-thread generator.

Generates exact B-Rep external threads (``.solid``, ``.male()``) and
phase-registered internal thread bore cutters (``.to_cutter()``) via direct
3D-helix ruled-face tiling and boundary sewing — zero third-party thread
dependencies and zero CAD kernel imports at module load time.

Coordinate system
-----------------
* Axis along ``+Z``, centred on ``(0, 0)``, spanning ``Z ∈ [0, length]``.
* ``.male(overlap)`` extends a root-radius cylindrical stub into
  ``Z ∈ [-overlap, 0]`` (clipped by ``flat_sides`` if active) and suppresses
  the bottom ``Z = 0`` chamfer when ``overlap > 0`` while keeping the top tip
  chamfer at ``Z = length``.
* ``.to_cutter(through=True)`` spans ``Z ∈ [-lead, length + lead]``;
  ``.to_cutter(through=False)`` overcuts the entry face ``Z = 0`` into
  ``[-lead, 0]`` and terminates cleanly at ``Z = length``. Both shift by
  exactly ``-lead`` so helical phase matches ``.solid`` identically.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

from .spec import (
    FDM_TRAPEZOIDAL_FLANK_DEG,
    MIN_TRAPEZOIDAL_FLAT_WIDTH,
    ThreadClearance,
    ThreadSpec,
    _require_finite_float,
)

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid

_VALID_FITS: tuple[str, ...] = ("free", "slip")

_VALUE_DOC = {
    "ScrewThread.fit": {
        "free": (
            "Standard running/assembly thread clearance derived from "
            "profile.free.radial (default)"
        ),
        "slip": (
            "Snug low-backlash thread clearance derived from "
            "profile.slip.radial"
        ),
    },
}

_API_RELATIONS = {
    "ScrewThread": {
        "related_classes": ["ThreadSpec", "MetricMachineScrew", "MetricHexNut"],
        "mating_plane": (
            "Z=0 thread start (datum face for .male() host union and blind "
            ".to_cutter(through=False) entry); thread spans Z in [0, length]"
        ),
    },
}


def _normalize_chamfer_ends(
    chamfer_ends: bool | tuple[bool, bool],
) -> tuple[bool, bool]:
    if isinstance(chamfer_ends, bool):
        return (chamfer_ends, chamfer_ends)
    if (
        isinstance(chamfer_ends, tuple)
        and len(chamfer_ends) == 2
        and isinstance(chamfer_ends[0], bool)
        and isinstance(chamfer_ends[1], bool)
    ):
        return chamfer_ends
    raise ValueError(
        f"chamfer_ends must be a bool or (bool, bool) tuple, got {chamfer_ends!r}"
    )


def _copy_translate_z(solid: Solid, dz: float) -> Solid:
    """Return an independent translated copy of *solid* shifted by ``(0, 0, dz)``."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec

    from vibe_cading.geometry import Solid

    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(0.0, 0.0, float(dz)))
    # copy=True produces independent TShapes so adjacent tiled segments sew cleanly.
    return Solid(BRepBuilderAPI_Transform(solid.to_ocp(), trsf, True).Shape())


def _is_internal_z_seam(
    face: Any,
    z_bot: float | None,
    z_top: float | None,
    *,
    tol: float = 1e-4,
) -> bool:
    """True when *face* is a horizontal planar cap on an internal tile Z-seam."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.GeomAbs import GeomAbs_Plane

    adaptor = BRepAdaptor_Surface(face)
    if adaptor.GetType() != GeomAbs_Plane:
        return False
    if abs(adaptor.Plane().Axis().Direction().Z()) < 1.0 - 1e-5:
        return False
    bb = Bnd_Box()
    BRepBndLib.AddOptimal_s(face, bb, False)
    if bb.IsVoid():
        return False
    _, _, zmin, _, _, zmax = bb.Get()
    if z_bot is not None and abs(zmin - z_bot) < tol and abs(zmax - z_bot) < tol:
        return True
    if z_top is not None and abs(zmin - z_top) < tol and abs(zmax - z_top) < tol:
        return True
    return False


def _make_chamfer_envelope(
    bd: Any,
    r_end: float,
    r_out: float,
    z_end: float,
    z_far: float,
    *,
    is_top: bool,
    cone_angle_deg: float = 45.0,
) -> Solid:
    """Build a revolved conical lead-in/lead-out chamfer clipping envelope.

    ``cone_angle_deg`` is measured from horizontal (45.0 deg by default; steeper
    on FDM profiles such as 48.0 deg -> 42.0 deg overhang from vertical).
    Overcuts past *z_end* by ``z_pad`` on the chamfered end and extends well
    past *z_far* on the non-chamfered end so tile intersections have zero
    coplanar faces.
    """
    from vibe_cading.geometry import Solid

    tan_c = math.tan(math.radians(cone_angle_deg))
    z_pad = min(0.5, 0.5 * r_end * tan_c)
    r_pad = r_end - z_pad / tan_c
    cone_h = (r_out - r_end) * tan_c
    if not is_top:
        z_knee = z_end + cone_h
        z_lim = max(z_far, z_knee + 0.5)
        pts = [
            (0.0, z_end - z_pad),
            (r_pad, z_end - z_pad),
            (r_out, z_knee),
            (r_out, z_lim),
            (0.0, z_lim),
        ]
    else:
        z_knee = z_end - cone_h
        z_lim = min(z_far, z_knee - 0.5)
        pts = [
            (0.0, z_lim),
            (r_out, z_lim),
            (r_out, z_knee),
            (r_pad, z_end + z_pad),
            (0.0, z_end + z_pad),
        ]
    wire = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in pts], close=True)
    return Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))


def _sew_faces_to_solid(faces: list[Any], *, tol: float) -> Solid:
    """Sew a closed list of OCCT faces into a single valid outward-oriented Solid."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    from vibe_cading.geometry import GeometryError, Solid

    sewer = BRepBuilderAPI_Sewing(tol)
    for face in faces:
        sewer.Add(face)
    sewer.Perform()
    sewed = sewer.SewedShape()

    shells = []
    sexp = TopExp_Explorer(sewed, TopAbs_SHELL)
    while sexp.More():
        shells.append(TopoDS.Shell_s(sexp.Current()))
        sexp.Next()
    if len(shells) != 1:
        raise GeometryError(
            f"Thread boundary sewing expected 1 closed shell, got {len(shells)}"
        )

    ms = BRepBuilderAPI_MakeSolid(shells[0])
    fixer = ShapeFix_Solid(ms.Solid())
    fixer.Perform()
    occ_solid = fixer.Solid()
    result = Solid(occ_solid)
    if result.volume < 0.0:
        occ_solid.Reverse()
        result = Solid(occ_solid)
    if result.solid_count != 1:
        raise GeometryError(
            f"Thread solid expected solid_count == 1, got {result.solid_count}"
        )
    if not BRepCheck_Analyzer(result.to_ocp()).IsValid():
        raise GeometryError("Thread solid failed OCCT BRepCheck_Analyzer validation")
    return result


def _build_helical_core_and_ribbon(
    bd: Any,
    spec: ThreadSpec,
    *,
    r_root: float,
    r_crest: float,
    z_start: float,
    span: float,
) -> Solid:
    """Build a solid cylindrical core fused with ``spec.starts`` continuous helical ribbons."""
    from OCP.BRepFill import BRepFill

    from vibe_cading.geometry import Solid

    depth = r_crest - r_root
    pitch = spec.pitch
    lead = spec.lead

    tan_lo = math.tan(math.radians(spec.lower_flank_deg))
    tan_hi = math.tan(math.radians(spec.upper_flank_deg))
    dz_lo, dz_crest, dz_hi, dz_root_gap = spec.axial_profile_offsets()
    w_root = dz_lo + dz_crest + dz_hi

    # Embed inner ridge base into the core cylinder along flank slopes so the
    # union has zero coincident faces, while clamping embedded axial width
    # <= 0.96 * pitch (or half-gap for ultra-narrow custom root flats) so
    # adjacent turns never self-intersect.
    max_extra = (0.96 * pitch - w_root) if w_root < 0.96 * pitch else 0.5 * dz_root_gap
    max_embed_slope = max_extra / (tan_lo + tan_hi)
    embed = min(0.1 * depth, r_root * 0.2, 0.15, max_embed_slope)
    extra_lo = embed * tan_lo
    extra_hi = embed * tan_hi

    r_in = r_root - embed
    z0 = -extra_lo
    z1 = dz_lo
    z2 = dz_lo + dz_crest
    z3 = w_root + extra_hi

    e0 = bd.Edge.make_helix(
        pitch=lead, height=span, radius=r_in,
        center=(0.0, 0.0, z_start + z0), lefthand=spec.lefthand,
    )
    e1 = bd.Edge.make_helix(
        pitch=lead, height=span, radius=r_crest,
        center=(0.0, 0.0, z_start + z1), lefthand=spec.lefthand,
    )
    e2 = bd.Edge.make_helix(
        pitch=lead, height=span, radius=r_crest,
        center=(0.0, 0.0, z_start + z2), lefthand=spec.lefthand,
    )
    e3 = bd.Edge.make_helix(
        pitch=lead, height=span, radius=r_in,
        center=(0.0, 0.0, z_start + z3), lefthand=spec.lefthand,
    )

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

    ribbon_solid = _sew_faces_to_solid([f0, f1, f2, f3, cap_bot, cap_top], tol=1e-6)

    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    core = Solid.from_native(
        bd.Pos(0.0, 0.0, z_start - 0.5)
        * bd.Cylinder(radius=r_root, height=span + 1.0, align=align_min)
    )
    combined = core
    for k in range(spec.starts):
        r_k = ribbon_solid if k == 0 else ribbon_solid.rotate("Z", 360.0 * k / spec.starts)
        combined = combined.union(r_k)
    return combined


def _adaptive_volume(solid: Solid, *, eps: float = 1e-3) -> float:
    """Compute solid volume with adaptive quadrature (avoids aliasing on multi-turn BSpline helicoids)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid.to_ocp(), props, eps)
    return float(props.Mass())


def _build_thread_solid(
    spec: ThreadSpec,
    length: float,
    *,
    r_root: float,
    r_crest: float,
    chamfer_bot: bool,
    chamfer_top: bool,
    flat_sides: float,
    phase_offset_z: float = 0.0,
    continuous: bool = False,
) -> Solid:
    """Build an exact 3D helical thread solid spanning ``Z ∈ [0, length]``."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    from vibe_cading.geometry import GeometryError, Solid

    bd = require_build123d("ScrewThread")
    depth = r_crest - r_root
    lead = spec.lead
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

    # Lead-in/out chamfer geometry (at least 45 deg from horizontal, matching
    # steeper FDM flank angles so downward cones stay strictly <= 45 deg
    # overhang). Small radial setback inside r_root avoids core-seam tangency.
    bot_cone_deg = max(45.0, spec.lower_flank_deg)
    top_cone_deg = max(45.0, spec.upper_flank_deg)
    tan_bot_c = math.tan(math.radians(bot_cone_deg))
    tan_top_c = math.tan(math.radians(top_cone_deg))
    if chamfer_bot and chamfer_top:
        c = min(depth, 0.4 * length / max(tan_bot_c, tan_top_c))
    elif chamfer_bot:
        c = min(depth, 0.8 * length / tan_bot_c)
    elif chamfer_top:
        c = min(depth, 0.8 * length / tan_top_c)
    else:
        c = 0.0
    r_end = max(0.05, r_crest - c - min(0.02 * depth, 0.02))
    r_out = r_crest + 1.0

    phase_mod = phase_offset_z % lead

    if continuous:
        # Build one continuous seam-free helical ribbon spanning strictly past
        # [0, length] with zero internal Z-seams (eliminates tile-seam BRepMesh
        # artifacts and keeps downstream jar/clamp booleans compact and fast).
        k_bot = math.floor((0.0 - phase_mod) / lead) - 1
        z_start = k_bot * lead + phase_mod
        n_turns = math.ceil((length - z_start) / lead) + 1
        span = n_turns * lead

        combined = _build_helical_core_and_ribbon(
            bd,
            spec,
            r_root=r_root,
            r_crest=r_crest,
            z_start=z_start,
            span=span,
        )

        # Clip cleanly to a plain [0, length] cylinder first, then apply each
        # lead-in/lead-out chamfer envelope sequentially (each envelope overcuts
        # past its chamfered end to eliminate coplanar cap+cone degeneracies on
        # steep asymmetric flanks).
        clip = Solid.from_native(
            bd.Cylinder(radius=r_out, height=length, align=align_min)
        )
        res = combined.intersect(clip)
        if chamfer_bot or chamfer_top:
            unchamfered_vol = _adaptive_volume(res)
            if chamfer_bot:
                res = res.intersect(
                    _make_chamfer_envelope(
                        bd, r_end, r_out, 0.0, length + 1.0,
                        is_top=False, cone_angle_deg=bot_cone_deg,
                    )
                )
            if chamfer_top:
                res = res.intersect(
                    _make_chamfer_envelope(
                        bd, r_end, r_out, length, -1.0,
                        is_top=True, cone_angle_deg=top_cone_deg,
                    )
                )
            chamfered_vol = _adaptive_volume(res)
            if chamfered_vol > unchamfered_vol * 1.002 + 1e-3:
                raise GeometryError(
                    f"Chamfered thread volume ({chamfered_vol:.3f} mm^3) exceeded "
                    f"unchamfered volume ({unchamfered_vol:.3f} mm^3)"
                )

        if flat_sides > 0.0:
            y_half = r_crest * (1.0 - flat_sides)
            flat_box = Solid.from_native(
                bd.Pos(0.0, 0.0, -0.5)
                * bd.Box(
                    2.0 * (r_crest + 1.0), 2.0 * y_half, length + 1.0, align=align_min
                )
            )
            res = res.intersect(flat_box)

        if res.solid_count != 1:
            raise GeometryError(
                f"Thread solid expected solid_count == 1, got {res.solid_count}"
            )
        if not BRepCheck_Analyzer(res.to_ocp()).IsValid():
            raise GeometryError("Thread solid failed OCCT BRepCheck_Analyzer validation")
        return res

    # Tiled mode: anchor 3-lead (or 4-lead if phased) ribbon strictly outside
    # [0, lead], clip to a 1-lead tile, duplicate, and boundary-sew.
    if phase_mod == 0.0:
        span = 3.0 * lead
        z_start = -lead
    else:
        span = 4.0 * lead
        z_start = -2.0 * lead + phase_mod

    combined = _build_helical_core_and_ribbon(
        bd,
        spec,
        r_root=r_root,
        r_crest=r_crest,
        z_start=z_start,
        span=span,
    )

    clip_tile = Solid.from_native(
        bd.Cylinder(radius=r_crest + 1.0, height=lead, align=align_min)
    )
    tile = combined.intersect(clip_tile)

    # Apply flat_sides on the 1-lead tile BEFORE tiling & sewing so long bolts
    # pay only a single boolean cost.
    if flat_sides > 0.0:
        y_half = r_crest * (1.0 - flat_sides)
        flat_box = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.5)
            * bd.Box(2.0 * (r_crest + 1.0), 2.0 * y_half, lead + 1.0, align=align_min)
        )
        tile = tile.intersect(flat_box)

    # Partition [0, length] into full 1-lead tiles + optional fractional tail.
    # Snap sub-50-nm tails (within sewing tolerance 1e-5) so ultra-thin sliver
    # tiles never collapse during boundary sewing.
    n_full = int(length // lead)
    rem = length - n_full * lead
    if rem < 5e-5 and n_full > 0:
        rem = 0.0
    elif lead - rem < 5e-5:
        n_full += 1
        rem = 0.0

    chamfer_span_bot = (r_crest - r_end) * tan_bot_c
    chamfer_span_top = (r_crest - r_end) * tan_top_c

    segments: list[tuple[Solid, float, float]] = []
    for i in range(n_full):
        z_a = i * lead
        z_b = (i + 1) * lead
        seg = tile if i == 0 else _copy_translate_z(tile, z_a)
        segments.append((seg, z_a, z_b))
    if rem > 0.0:
        z_a = n_full * lead
        z_b = length
        # Overcut below Z=0 by 0.5 mm so the clip cuts ONLY at Z=rem.
        tail_clip = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.5)
            * bd.Cylinder(radius=r_crest + 1.0, height=rem + 0.5, align=align_min)
        )
        tail = tile.intersect(tail_clip)
        if z_a > 0.0:
            tail = _copy_translate_z(tail, z_a)
        segments.append((tail, z_a, z_b))

    # Intersect ONLY tiles overlapping the bottom/top chamfer zones BEFORE sewing.
    chamfered_segments: list[tuple[Solid, float, float]] = []
    for seg, z_a, z_b in segments:
        if chamfer_bot and z_a < chamfer_span_bot + 1e-5:
            env_bot = _make_chamfer_envelope(
                bd, r_end, r_out, 0.0, z_b + 1.0, is_top=False,
                cone_angle_deg=bot_cone_deg,
            )
            seg = seg.intersect(env_bot)
        if chamfer_top and z_b > length - chamfer_span_top - 1e-5:
            env_top = _make_chamfer_envelope(
                bd, r_end, r_out, length, z_a - 1.0, is_top=True,
                cone_angle_deg=top_cone_deg,
            )
            seg = seg.intersect(env_top)
        chamfered_segments.append((seg, z_a, z_b))

    if len(chamfered_segments) == 1:
        res = chamfered_segments[0][0]
        if res.solid_count != 1:
            raise GeometryError(
                f"Thread solid expected solid_count == 1, got {res.solid_count}"
            )
        if not BRepCheck_Analyzer(res.to_ocp()).IsValid():
            raise GeometryError("Thread solid failed OCCT BRepCheck_Analyzer validation")
        return res

    # Boundary-sew tiled segments, dropping internal horizontal planar Z-seam caps.
    faces: list[Any] = []
    n_seg = len(chamfered_segments)
    for idx, (seg, z_a, z_b) in enumerate(chamfered_segments):
        z_bot = z_a if idx > 0 else None
        z_top = z_b if idx < n_seg - 1 else None
        seam_tol = min(1e-4, 0.25 * (z_b - z_a))
        fexp = TopExp_Explorer(seg.to_ocp(), TopAbs_FACE)
        while fexp.More():
            face = TopoDS.Face_s(fexp.Current())
            fexp.Next()
            if _is_internal_z_seam(face, z_bot, z_top, tol=seam_tol):
                continue
            faces.append(face)

    return _sew_faces_to_solid(faces, tol=1e-5)


class ScrewThread:
    """Parametric 3D helical screw thread and phase-registered bore cutter.

    Conforms to :class:`~vibe_cading.protocols.PartProtocol` (``.solid``),
    :class:`~vibe_cading.protocols.CutterProtocol` (``.to_cutter()``), and
    :class:`~vibe_cading.protocols.JointProtocol` (``.male()`` + ``.to_cutter()``).
    Geometry builds lazily so instantiation imports zero CAD kernels.

    Parameters
    ----------
    spec:
        Pure-math :class:`ThreadSpec` defining diameters, pitch, flank angles,
        starts, and handedness.
    length:
        Axial threaded length in mm (``> 0``). Spans ``Z ∈ [0, length]``.
    profile:
        Optional default manufacturing :class:`ToleranceProfile` (or profile
        name string) used by :meth:`to_cutter` when no call-time override is
        passed. Defaults to ``None`` (resolved via :func:`resolve_profile`).
    fit:
        Default internal thread fit grade: ``"free"`` (running clearance,
        default) or ``"slip"`` (snug low-backlash).
    chamfer_ends:
        Apply conical lead-in / lead-out chamfers at ``Z = 0`` and
        ``Z = length`` (45° from horizontal by default, steepened to
        ``max(45°, flank_deg)`` on steeper FDM flanks so downward cones stay
        ``<= 45°`` overhang). Pass a ``bool`` for both ends or a
        ``(bottom, top)`` tuple.
    flat_sides:
        Optional fraction in ``[0.0, 0.35]`` clipped symmetrically off ``±Y``
        of the crest radius (``|y| <= r_crest * (1 - flat_sides)``) to create
        bed-flat faces for strong horizontal-axis FDM bolt printing.
    external_clearance:
        Optional radial shrink applied to the external thread (mm, ``>= 0``).
        Default ``0.0`` (nominal external thread; internal clearance is carried
        by :meth:`to_cutter` via the active :class:`ToleranceProfile`).
    phase_offset_z:
        Optional axial phase offset (mm; default ``0.0``) anchoring helical
        phase 0 at ``Z = phase_offset_z`` (modulo ``spec.lead``) so mating
        threads placed at arbitrary world Z elevations register identically.
    continuous:
        When ``True``, build one continuous seam-free helical ribbon across the
        full length instead of tiling 1-lead segments. Eliminates internal
        horizontal Z-seams (preventing B-Rep mesh artifacts on large-diameter
        FDM jars/lids and accelerating downstream OCCT booleans on short-to-
        medium threads); defaults to ``False`` to preserve O(1)-boolean tiling
        speed on long multi-dozen-turn bolts.
    """

    def __init__(
        self,
        spec: ThreadSpec,
        length: float,
        *,
        profile: ProfileSpec = None,
        fit: Literal["free", "slip"] = "free",
        chamfer_ends: bool | tuple[bool, bool] = True,
        flat_sides: float = 0.0,
        external_clearance: float = 0.0,
        phase_offset_z: float = 0.0,
        continuous: bool = False,
    ) -> None:
        if not isinstance(spec, ThreadSpec):
            raise TypeError(f"spec must be a ThreadSpec, got {type(spec).__name__}")
        length_f = _require_finite_float("length", length)
        if length_f <= 0.0:
            raise ValueError(f"length must be > 0, got {length_f!r}")
        if fit not in _VALID_FITS:
            raise ValueError(f"fit must be one of {_VALID_FITS}, got {fit!r}")
        chamfers = _normalize_chamfer_ends(chamfer_ends)
        flat_f = _require_finite_float("flat_sides", flat_sides)
        if not (0.0 <= flat_f <= 0.35):
            raise ValueError(f"flat_sides must be in [0.0, 0.35], got {flat_f!r}")
        ext_clr = _require_finite_float("external_clearance", external_clearance)
        r_root_ext = 0.5 * spec.minor_diameter - ext_clr
        if ext_clr < 0.0 or r_root_ext <= 0.1:
            raise ValueError(
                f"external_clearance must be >= 0 and leave root radius > 0.1 mm "
                f"(minor_diameter={spec.minor_diameter:.3f} mm), got {ext_clr!r}"
            )
        phase_z = _require_finite_float("phase_offset_z", phase_offset_z)
        if not isinstance(continuous, bool):
            raise ValueError(f"continuous must be a bool, got {continuous!r}")

        self.spec: ThreadSpec = spec
        self.length: float = length_f
        self._profile: ProfileSpec = profile
        self.fit: Literal["free", "slip"] = fit
        self.chamfer_ends: tuple[bool, bool] = chamfers
        self.flat_sides: float = flat_f
        self.external_clearance: float = ext_clr
        self.phase_offset_z: float = phase_z
        self.continuous: bool = continuous
        self._solid_cache: Solid | None = None

    @classmethod
    def from_iso(
        cls,
        size: str,
        length: float,
        *,
        pitch: float | None = None,
        starts: int = 1,
        lefthand: bool = False,
        profile: ProfileSpec = None,
        fit: Literal["free", "slip"] = "free",
        chamfer_ends: bool | tuple[bool, bool] = True,
        flat_sides: float = 0.0,
        external_clearance: float = 0.0,
        phase_offset_z: float = 0.0,
        continuous: bool = False,
    ) -> ScrewThread:
        """Create a :class:`ScrewThread` from an ISO 68-1 metric designation (e.g. ``"M10"``)."""
        spec = ThreadSpec.iso_metric(
            size, pitch=pitch, starts=starts, lefthand=lefthand
        )
        return cls(
            spec,
            length,
            profile=profile,
            fit=fit,
            chamfer_ends=chamfer_ends,
            flat_sides=flat_sides,
            external_clearance=external_clearance,
            phase_offset_z=phase_offset_z,
            continuous=continuous,
        )

    @classmethod
    def from_uts(
        cls,
        size: str,
        length: float,
        *,
        starts: int = 1,
        lefthand: bool = False,
        profile: ProfileSpec = None,
        fit: Literal["free", "slip"] = "free",
        chamfer_ends: bool | tuple[bool, bool] = True,
        flat_sides: float = 0.0,
        external_clearance: float = 0.0,
        phase_offset_z: float = 0.0,
        continuous: bool = False,
    ) -> ScrewThread:
        """Create a :class:`ScrewThread` from a UNC designation (e.g. ``"3/8-16"``)."""
        spec = ThreadSpec.uts(size, starts=starts, lefthand=lefthand)
        return cls(
            spec,
            length,
            profile=profile,
            fit=fit,
            chamfer_ends=chamfer_ends,
            flat_sides=flat_sides,
            external_clearance=external_clearance,
            phase_offset_z=phase_offset_z,
            continuous=continuous,
        )

    @classmethod
    def from_fdm(
        cls,
        major_diameter: float,
        length: float,
        *,
        pitch: float = 3.0,
        flank_angle_deg: float = 95.0,
        starts: int = 1,
        lefthand: bool = False,
        profile: ProfileSpec = None,
        fit: Literal["free", "slip"] = "free",
        chamfer_ends: bool | tuple[bool, bool] = True,
        flat_sides: float = 0.0,
        external_clearance: float = 0.0,
        phase_offset_z: float = 0.0,
        continuous: bool = False,
    ) -> ScrewThread:
        """Create a support-free FDM 95° coarse :class:`ScrewThread`."""
        spec = ThreadSpec.fdm(
            major_diameter,
            pitch=pitch,
            flank_angle_deg=flank_angle_deg,
            starts=starts,
            lefthand=lefthand,
        )
        return cls(
            spec,
            length,
            profile=profile,
            fit=fit,
            chamfer_ends=chamfer_ends,
            flat_sides=flat_sides,
            external_clearance=external_clearance,
            phase_offset_z=phase_offset_z,
            continuous=continuous,
        )

    @classmethod
    def from_fdm_trapezoidal(
        cls,
        major_diameter: float,
        length: float,
        *,
        pitch: float = 3.0,
        flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
        min_flat_width: float = MIN_TRAPEZOIDAL_FLAT_WIDTH,
        starts: int = 1,
        lefthand: bool = False,
        profile: ProfileSpec = None,
        fit: Literal["free", "slip"] = "free",
        chamfer_ends: bool | tuple[bool, bool] = True,
        flat_sides: float = 0.0,
        external_clearance: float = 0.0,
        phase_offset_z: float = 0.0,
        continuous: bool = True,
    ) -> ScrewThread:
        """Create a support-free blunt-crest FDM trapezoidal :class:`ScrewThread`.

        Defaults to ``continuous=True`` (seam-free helical ribbon) so printed
        jars, caps, and clamp thumb screws avoid tile-seam mesh artifacts and
        keep downstream OCCT booleans fast and compact.
        """
        spec = ThreadSpec.fdm_trapezoidal(
            major_diameter,
            pitch=pitch,
            flank_deg=flank_deg,
            min_flat_width=min_flat_width,
            starts=starts,
            lefthand=lefthand,
        )
        return cls(
            spec,
            length,
            profile=profile,
            fit=fit,
            chamfer_ends=chamfer_ends,
            flat_sides=flat_sides,
            external_clearance=external_clearance,
            phase_offset_z=phase_offset_z,
            continuous=continuous,
        )

    def clearance(
        self,
        profile: ProfileSpec = None,
        *,
        fit: Literal["free", "slip"] | None = None,
        include_axial: bool = False,
    ) -> ThreadClearance:
        """Resolve mating internal-thread clearance summary via two-tier profile precedence."""
        effective_fit = self.fit if fit is None else fit
        resolved_profile = self._profile if profile is None else profile
        return self.spec.clearance(
            resolved_profile,
            fit=effective_fit,
            include_axial=include_axial,
        )

    @property
    def solid(self) -> Solid:
        """Return the external helical thread solid spanning ``Z ∈ [0, length]``."""
        if self._solid_cache is None:
            r_crest = 0.5 * self.spec.major_diameter - self.external_clearance
            r_root = 0.5 * self.spec.minor_diameter - self.external_clearance
            self._solid_cache = _build_thread_solid(
                self.spec,
                self.length,
                r_root=r_root,
                r_crest=r_crest,
                chamfer_bot=self.chamfer_ends[0],
                chamfer_top=self.chamfer_ends[1],
                flat_sides=self.flat_sides,
                phase_offset_z=self.phase_offset_z,
                continuous=self.continuous,
            )
        return self._solid_cache

    def male(
        self,
        overlap: float = 1.0,
        *,
        chamfer_bottom: bool | None = None,
    ) -> Solid:
        """Return the external thread prepared for boolean union onto a host at ``Z = 0``.

        When ``overlap > 0``, extends a root-radius cylindrical attachment stub
        into ``Z ∈ [-overlap, 0]`` (clipped by ``flat_sides`` if active so a
        flat-printed bolt face remains flush). By default (``chamfer_bottom=None``)
        suppresses the bottom chamfer at ``Z = 0`` when ``overlap > 0`` (or
        inherits ``self.chamfer_ends[0]`` when ``overlap == 0``) while preserving
        the top tip chamfer at ``Z = length``; pass an explicit ``bool`` for
        ``chamfer_bottom`` to override (e.g. ``chamfer_bottom=True`` above an
        exposed smooth neck collar).
        """
        ov = _require_finite_float("overlap", overlap)
        if ov < 0.0:
            raise ValueError(f"overlap must be >= 0, got {ov!r}")
        if chamfer_bottom is not None and not isinstance(chamfer_bottom, bool):
            raise ValueError(
                f"chamfer_bottom must be a bool or None, got {chamfer_bottom!r}"
            )
        r_crest = 0.5 * self.spec.major_diameter - self.external_clearance
        r_root = 0.5 * self.spec.minor_diameter - self.external_clearance

        if ov == 0.0:
            eff_bot = self.chamfer_ends[0] if chamfer_bottom is None else chamfer_bottom
            if eff_bot == self.chamfer_ends[0]:
                return self.solid
            return _build_thread_solid(
                self.spec,
                self.length,
                r_root=r_root,
                r_crest=r_crest,
                chamfer_bot=eff_bot,
                chamfer_top=self.chamfer_ends[1],
                flat_sides=self.flat_sides,
                phase_offset_z=self.phase_offset_z,
                continuous=self.continuous,
            )

        from OCP.BRepCheck import BRepCheck_Analyzer

        from vibe_cading.geometry import GeometryError, Solid

        bd = require_build123d("ScrewThread.male")
        eff_bot = False if chamfer_bottom is None else chamfer_bottom

        body = _build_thread_solid(
            self.spec,
            self.length,
            r_root=r_root,
            r_crest=r_crest,
            chamfer_bot=eff_bot,
            chamfer_top=self.chamfer_ends[1],
            flat_sides=self.flat_sides,
            phase_offset_z=self.phase_offset_z,
            continuous=self.continuous,
        )

        # Positive interior overlap into +Z avoids coplanar cap contact at Z=0.
        stub_top = min(0.2, 0.5 * self.length)
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        stub = Solid.from_native(
            bd.Pos(0.0, 0.0, -ov)
            * bd.Cylinder(radius=r_root, height=ov + stub_top, align=align_min)
        )
        if self.flat_sides > 0.0:
            y_half = r_crest * (1.0 - self.flat_sides)
            flat_box = Solid.from_native(
                bd.Pos(0.0, 0.0, -ov - 0.5)
                * bd.Box(
                    2.0 * (r_crest + 1.0),
                    2.0 * y_half,
                    ov + stub_top + 1.0,
                    align=align_min,
                )
            )
            stub = stub.intersect(flat_box)

        fused = body.union(stub)
        if fused.solid_count != 1:
            raise GeometryError(
                f"ScrewThread.male expected solid_count == 1, got {fused.solid_count}"
            )
        if not BRepCheck_Analyzer(fused.to_ocp()).IsValid():
            raise GeometryError("ScrewThread.male failed OCCT BRepCheck_Analyzer")
        return fused

    def to_cutter(
        self,
        profile: ProfileSpec = None,
        *,
        fit: Literal["free", "slip"] | None = None,
        through: bool = True,
        include_axial: bool = False,
        chamfer_ends: bool | tuple[bool, bool] = False,
        phase_offset_z: float | None = None,
        entry_overcut: float | None = None,
        exit_overcut: float | None = None,
    ) -> Solid:
        """Return a phase-registered internal thread bore cutter.

        Resolves clearance via two-tier precedence (call-time ``profile`` >
        constructor ``profile`` > active global ``PRINT_PROFILE`` /
        ``"fdm_standard"``) via :meth:`clearance`. When ``include_axial=True``,
        also enforces ``grade.axial`` total axial flank play.

        Raises :class:`ValueError` if ``delta_r >= 0.75 * spec.thread_depth``
        (clearance too large relative to pitch for meaningful thread engagement).

        When ``through=True`` (default), the cutter spans
        ``Z ∈ [-entry_overcut, length + exit_overcut]`` (defaulting both
        overcuts to ``spec.lead``); when ``through=False`` (blind threaded hole
        entering from ``Z = 0``), it spans ``Z ∈ [-entry_overcut, length]``.
        Helical phase at ``Z = 0`` (or ``Z = phase_offset_z`` when supplied)
        matches :attr:`solid` identically regardless of overcut depth.
        Pass ``chamfer_ends=True`` or ``(bottom, top)`` to add conical lead-in
        countersinks at open bore mouth(s) that trim feather-edge helical starts.
        """
        if not isinstance(through, bool):
            raise ValueError(f"through must be a bool, got {through!r}")
        c_bot, c_top = _normalize_chamfer_ends(chamfer_ends)
        eff_phase = (
            self.phase_offset_z
            if phase_offset_z is None
            else _require_finite_float("phase_offset_z", phase_offset_z)
        )

        lead = self.spec.lead
        e_ov = (
            lead
            if entry_overcut is None
            else _require_finite_float("entry_overcut", entry_overcut)
        )
        x_ov = (
            lead
            if exit_overcut is None
            else _require_finite_float("exit_overcut", exit_overcut)
        )
        if e_ov < 0.0:
            raise ValueError(f"entry_overcut must be >= 0, got {e_ov!r}")
        if x_ov < 0.0:
            raise ValueError(f"exit_overcut must be >= 0, got {x_ov!r}")

        clr = self.clearance(profile, fit=fit, include_axial=include_axial)
        delta_r = clr.radial_clearance

        z_lo = -e_ov
        z_hi = self.length + (x_ov if through else 0.0)
        cutter_len = z_hi - z_lo
        r_crest = 0.5 * self.spec.major_diameter + delta_r
        r_root = 0.5 * self.spec.minor_diameter + delta_r

        raw = _build_thread_solid(
            self.spec,
            cutter_len,
            r_root=r_root,
            r_crest=r_crest,
            chamfer_bot=False,
            chamfer_top=False,
            flat_sides=0.0,
            phase_offset_z=eff_phase - z_lo,
            continuous=self.continuous,
        )
        # Translate back to [z_lo, z_hi]; phase_offset_z was pre-shifted by -z_lo
        # so world phase 0 lands identically at Z = eff_phase (mod lead).
        cutter = raw.translate((0.0, 0.0, z_lo)) if z_lo != 0.0 else raw

        if c_bot or (through and c_top):
            from OCP.BRepCheck import BRepCheck_Analyzer

            from vibe_cading.geometry import GeometryError, Solid

            bd = require_build123d("ScrewThread.to_cutter")
            min_flank = min(self.spec.lower_flank_deg, self.spec.upper_flank_deg)
            # Steeper >= 52 deg cone (<= 38 deg overhang from vertical), capped
            # at 85 deg so extreme custom flanks (> 86 deg) never invert tan().
            cone_deg = min(85.0, max(min_flank + 4.0, 52.0))
            tan_cone = math.tan(math.radians(cone_deg))
            r_flare = r_crest + min(0.30, 0.35 * self.spec.thread_depth)
            cone_h = min((r_flare - r_root) * tan_cone, 0.35 * self.length)
            r_cone_inner = max(0.05, r_flare - cone_h / tan_cone)

            if c_bot and cone_h > 0.05:
                if z_lo < -1e-6:
                    pts_bot = [
                        (0.0, z_lo),
                        (r_flare, z_lo),
                        (r_flare, 0.0),
                        (r_cone_inner, cone_h),
                        (0.0, cone_h),
                    ]
                else:
                    pts_bot = [
                        (0.0, 0.0),
                        (r_flare, 0.0),
                        (r_cone_inner, cone_h),
                        (0.0, cone_h),
                    ]
                wire_bot = bd.Wire.make_polygon(
                    [(r, 0.0, z) for (r, z) in pts_bot], close=True
                )
                cone_bot = Solid.from_native(
                    bd.revolve(bd.Face(wire_bot), axis=bd.Axis.Z)
                )
                cutter = cutter.union(cone_bot)

            if through and c_top and cone_h > 0.05:
                if z_hi > self.length + 1e-6:
                    pts_top = [
                        (0.0, self.length - cone_h),
                        (r_cone_inner, self.length - cone_h),
                        (r_flare, self.length),
                        (r_flare, z_hi),
                        (0.0, z_hi),
                    ]
                else:
                    pts_top = [
                        (0.0, self.length - cone_h),
                        (r_cone_inner, self.length - cone_h),
                        (r_flare, self.length),
                        (0.0, self.length),
                    ]
                wire_top = bd.Wire.make_polygon(
                    [(r, 0.0, z) for (r, z) in pts_top], close=True
                )
                cone_top = Solid.from_native(
                    bd.revolve(bd.Face(wire_top), axis=bd.Axis.Z)
                )
                cutter = cutter.union(cone_top)

            if cutter.solid_count != 1:
                raise GeometryError(
                    f"ScrewThread.to_cutter expected solid_count == 1, got {cutter.solid_count}"
                )
            if not BRepCheck_Analyzer(cutter.to_ocp()).IsValid():
                raise GeometryError(
                    "ScrewThread.to_cutter failed OCCT BRepCheck_Analyzer"
                )

        return cutter

    @classmethod
    def demo(cls, **kwargs: Any) -> list[AssemblyPiece]:
        """Showcase standard ISO, flat-sided print stud, FDM 95° coarse, and cut nut."""
        from vibe_cading.geometry import Solid

        bd = require_build123d("ScrewThread.demo")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        iso_stud = cls.from_iso("M10", length=18.0).solid

        flat_thread = cls.from_iso("M10", length=18.0, flat_sides=0.12)
        y_half = 0.5 * flat_thread.spec.major_diameter * (1.0 - flat_thread.flat_sides)
        # Lay flat-sided stud horizontally on its -Y bed face at Z=0.
        flat_stud = (
            flat_thread.solid.rotate("X", 90.0).translate((0.0, 9.0, y_half))
        )

        fdm_stud = cls.from_fdm(major_diameter=16.0, length=18.0, pitch=3.0).solid

        nut_thread = cls.from_iso("M10", length=12.0)
        nut_blank = Solid.from_native(bd.Box(18.0, 18.0, 12.0, align=align_min))
        nut_block = nut_blank.cut(nut_thread.to_cutter(profile="fdm_standard"))

        return [
            (iso_stud.translate((-32.0, 0.0, 0.0)), "M10x1.5 ISO Stud", "steelblue"),
            (
                flat_stud.translate((-14.0, 0.0, 0.0)),
                "M10x1.5 Flat-Sided Stud",
                "coral",
            ),
            (
                fdm_stud.translate((10.0, 0.0, 0.0)),
                "M16x3 FDM 95deg Thread",
                "seagreen",
            ),
            (
                nut_block.translate((36.0, 0.0, 0.0)),
                "M10x1.5 Cut Nut (fdm_standard)",
                "goldenrod",
            ),
        ]


__all__ = ["ScrewThread"]
