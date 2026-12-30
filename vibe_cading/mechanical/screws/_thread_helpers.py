# SPDX-License-Identifier: Apache-2.0

"""Internal helpers wiring :mod:`vibe_cading.mechanical.threads` into fasteners.

Kept class-free so ``engine_api.json`` stays clean and CAD kernels import
lazily only when ``render_threads=True`` or ``fit="threaded"`` is evaluated.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.mechanical.threads.spec import ThreadSpec, _require_finite_float
from vibe_cading.print_settings import ProfileSpec, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid

_HEAD_OPENING_OVERCUT: float = 100.0


def validate_thread_kwargs(
    *,
    major_diameter: float,
    pitch: float | None,
    render_threads: bool,
    flat_sides: float = 0.0,
    external_clearance: float = 0.0,
) -> tuple[float | None, float, float]:
    """Validate fastener thread kwargs without importing CAD kernels.

    Returns ``(pitch, flat_sides, external_clearance)`` normalized as floats.
    """
    if not isinstance(render_threads, bool):
        raise ValueError(
            f"render_threads must be a bool, got {render_threads!r}"
        )

    pitch_f: float | None = None
    if pitch is not None:
        pitch_f = _require_finite_float("pitch", pitch)
        if pitch_f <= 0.0:
            raise ValueError(f"pitch must be > 0, got {pitch_f!r}")

    flat_f = _require_finite_float("flat_sides", flat_sides)
    if not (0.0 <= flat_f <= 0.35):
        raise ValueError(
            f"flat_sides must be in [0.0, 0.35], got {flat_f!r}"
        )

    ext_clr = _require_finite_float("external_clearance", external_clearance)
    if ext_clr < 0.0:
        raise ValueError(
            f"external_clearance must be >= 0, got {ext_clr!r}"
        )

    if render_threads:
        if pitch_f is None:
            raise ValueError(
                "pitch must be specified when render_threads=True"
            )
        spec = ThreadSpec(major_diameter=major_diameter, pitch=pitch_f)
        if 0.5 * spec.minor_diameter - ext_clr <= 0.1:
            raise ValueError(
                f"external_clearance must leave root radius > 0.1 mm "
                f"(minor_diameter={spec.minor_diameter:.3f} mm), got {ext_clr!r}"
            )

    return pitch_f, flat_f, ext_clr


def _make_clip_chamfer_envelope(
    bd: object,
    *,
    z_bot: float,
    z_top: float,
    r_crest: float,
    r_end: float,
    chamfer_bot: bool,
    chamfer_top: bool,
    clip_top: bool,
) -> Solid:
    """Build a revolved clipping envelope terminating at ``z_bot`` (and optionally ``z_top``)."""
    from vibe_cading.geometry import Solid

    span = z_top - z_bot
    r_out = r_crest + (min(0.5, 0.05 * span) if (chamfer_bot and chamfer_top and clip_top) else 1.0)
    cone_h = r_out - r_end

    if chamfer_bot:
        z_bot_knee = z_bot + cone_h
        bot_pts = [(0.0, z_bot), (r_end, z_bot), (r_out, z_bot_knee)]
    else:
        z_bot_knee = z_bot
        bot_pts = [(0.0, z_bot), (r_out, z_bot)]

    if clip_top and chamfer_top:
        z_top_knee = z_top - cone_h
        top_pts = [(r_out, z_top_knee), (r_end, z_top), (0.0, z_top)]
    elif clip_top:
        top_pts = [(r_out, z_top), (0.0, z_top)]
    else:
        z_lim = max(z_top + 1.0, z_bot_knee + 0.5)
        top_pts = [(r_out, z_lim), (0.0, z_lim)]

    pts = bot_pts + top_pts
    wire = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in pts], close=True)
    return Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))


def build_threaded_shaft(
    *,
    major_diameter: float,
    pitch: float,
    z_bot: float,
    z_top: float,
    chamfer_bot: bool = True,
    chamfer_top: bool = False,
    flat_sides: float = 0.0,
    external_clearance: float = 0.0,
) -> Solid:
    """Build a world-``Z=0`` phase-registered external threaded shaft on ``Z ∈ [z_bot, z_top]``.

    Anchors the underlying :class:`ScrewThread` at an integer multiple of
    ``lead`` (``z_anchor = -k * lead <= z_bot``) and translates without
    mirroring so right-hand orientation and ``Z = 0`` helical phase match
    :class:`MetricHexNut` and ``to_cutter(fit="threaded")`` for every screw
    length, while preserving ``±Y`` ``flat_sides`` alignment and 45° tip
    lead-in chamfering at ``z_bot``.
    """
    from vibe_cading.mechanical.threads import ScrewThread

    shaft_len = z_top - z_bot
    if shaft_len <= 0.0:
        raise ValueError(
            f"Threaded shaft length must be > 0, got z_bot={z_bot:.3f}, z_top={z_top:.3f}"
        )

    spec = ThreadSpec(major_diameter=major_diameter, pitch=pitch)
    lead = spec.lead

    # Snap z_anchor to an integer multiple of lead <= z_bot so phase at Z=0 is 0.
    # Tolerance 2e-5 exceeds ScrewThread's 1e-5 boundary-sewing tolerance so lengths
    # infinitesimally past a whole pitch avoid grazing an internal tile Z-seam.
    k_real = -z_bot / lead
    k_round = round(k_real)
    if abs(z_bot + k_round * lead) <= 2e-5:
        # z_bot is already an exact integer multiple of lead: zero trim needed.
        thread = ScrewThread(
            spec,
            shaft_len,
            chamfer_ends=(chamfer_bot, chamfer_top),
            flat_sides=flat_sides,
            external_clearance=external_clearance,
        )
        return thread.solid.translate((0.0, 0.0, z_bot))

    k = math.ceil(k_real)
    z_anchor = -k * lead
    # Keep z_anchor strictly below z_bot by at least 0.05 * lead to avoid near-coplanar cuts.
    if (z_bot - z_anchor) < 0.05 * lead:
        k += 1
        z_anchor = -k * lead

    depth = spec.thread_depth
    top_fits_direct = (not chamfer_top) or (depth <= 0.4 * shaft_len)
    raw = ScrewThread(
        spec,
        z_top - z_anchor,
        chamfer_ends=(False, chamfer_top and top_fits_direct),
        flat_sides=flat_sides,
        external_clearance=external_clearance,
    ).solid.translate((0.0, 0.0, z_anchor))

    r_crest = 0.5 * spec.major_diameter - external_clearance
    if chamfer_bot and chamfer_top:
        c = min(depth, 0.4 * shaft_len)
    elif chamfer_bot or chamfer_top:
        c = min(depth, 0.8 * shaft_len)
    else:
        c = 0.0
    r_end = max(0.05, r_crest - c - min(0.02 * depth, 0.02))

    bd = require_build123d("screws._thread_helpers.build_threaded_shaft")
    env = _make_clip_chamfer_envelope(
        bd,
        z_bot=z_bot,
        z_top=z_top,
        r_crest=r_crest,
        r_end=r_end,
        chamfer_bot=chamfer_bot,
        chamfer_top=chamfer_top and not top_fits_direct,
        clip_top=not top_fits_direct,
    )
    return raw.intersect(env)


def build_threaded_screw_cutter(
    *,
    major_diameter: float,
    pitch: float | None,
    length: float,
    profile: ProfileSpec = None,
    head_diameter: float | None = None,
    head_height: float = 0.0,
    head_type: str | None = None,
    head_angle: float = 90.0,
) -> Solid:
    """Build a world-``Z=0`` phase-registered threaded bore cutter (+ optional head recess).

    Shifts :meth:`ScrewThread.to_cutter` by an exact integer multiple of
    ``lead`` so helical phase matches :func:`build_threaded_shaft` and
    threaded nuts identically, and unions a :class:`CounterboreHole`-aligned
    head recess and entry overcut when *head_type* is supplied.
    """
    if pitch is None:
        raise ValueError("pitch must be specified when fit='threaded'")

    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.threads import ScrewThread

    prof = resolve_profile(profile)
    spec = ThreadSpec(major_diameter=major_diameter, pitch=pitch)
    lead = spec.lead
    k = max(1, math.ceil(length / lead))
    thread_len = k * lead

    # Shift by exact -k * lead (integer multiple of lead): spans [-(k+1)*lead, +lead]
    # with identical phase at Z=0 as ScrewThread.solid and build_threaded_shaft().
    thread_cutter = (
        ScrewThread(spec, thread_len)
        .to_cutter(profile=prof, through=True)
        .translate((0.0, 0.0, -thread_len))
    )

    if head_type is None or head_diameter is None:
        return thread_cutter

    bd = require_build123d("screws._thread_helpers.build_threaded_screw_cutter")
    align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    head_r = (head_diameter / 2.0) + max(0.0, prof.free.radial)
    z_recess = -prof.free.axial

    with bd.BuildPart() as bp:
        if head_type == "flat":
            delta_r = spec.radial_shift_for_normal_clearance(prof.free.radial)
            # Extend cone slightly inside root radius so the cone bottom edge
            # never lies tangent/coincident with the helical root cylinder.
            r_bore = max(0.1, 0.5 * spec.minor_diameter + delta_r - 0.1)
            angle_rad = math.radians(head_angle / 2.0)
            cone_h = (head_r - r_bore) / math.tan(angle_rad)
            if head_r > r_bore + 1e-9 and cone_h > 1e-9:
                with bd.Locations((0.0, 0.0, z_recess - cone_h)):
                    bd.Cone(
                        bottom_radius=r_bore,
                        top_radius=head_r,
                        height=cone_h,
                        align=align,
                    )
            with bd.Locations((0.0, 0.0, z_recess)):
                bd.Cylinder(
                    radius=head_r,
                    height=_HEAD_OPENING_OVERCUT,
                    align=align,
                )
        else:
            # Single cylinder spanning recess depth + outward opening overcut
            # matches CounterboreHole.to_cutter() with zero internal seam.
            recess_depth = max(0.0, float(head_height))
            with bd.Locations((0.0, 0.0, z_recess - recess_depth)):
                bd.Cylinder(
                    radius=head_r,
                    height=recess_depth + _HEAD_OPENING_OVERCUT,
                    align=align,
                )

    head_recess = Solid.from_native(bp)
    return thread_cutter.union(head_recess)
