# SPDX-License-Identifier: Apache-2.0

"""Parametric desk-edge C-clamp hook with 45-degree FDM trapezoidal thumb screw.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``) returning named colored pieces ``"Clamp Body"`` and
``"Thumb Screw"`` with a clean axial ``-Z`` unscrewing explosion vector on
``"Thumb Screw"``.

Coordinate system
-----------------
* Symmetric in Y about ``Y = 0`` (clamp body spans
  ``Y ∈ [-clamp_width / 2, +clamp_width / 2]``).
* ``X = 0``: inner vertical desk-edge abutment face of the C-clamp spine.
  * Upper and lower clamp jaws extend in ``-X`` to ``X = -jaw_depth``.
  * The C-clamp spine occupies ``X ∈ [0, spine_thickness]``.
  * The outward hanger (``"headphone"``, ``"hook"``, or ``"cable_comb"``)
    projects in ``+X`` from ``X = spine_thickness`` to
    ``X = spine_thickness + hook_depth``.
* ``Z = 0``: flat exterior bottom face of the lower clamp jaw.
  * Lower jaw spans ``Z ∈ [0, lower_jaw_thickness]`` with a coaxial vertical
    internal 45-degree FDM trapezoidal threaded bore at ``(screw_x, 0)``.
  * Jaw opening clears ``desk_thickness_mm`` with generous clamping-pad and
    screw-travel margin; upper jaw rests flush on top of the desk at
    ``Z = upper_jaw_inner_z``.
  * ``"Thumb Screw"`` threads upward through the lower jaw so its flat
    non-marring top clamping pad seats cleanly against the underside of a
    ``desk_thickness_mm`` desk (``Z = upper_jaw_inner_z - desk_thickness_mm``).
* Print orientations:
  * :meth:`clamp_print_solid` lays ``"Clamp Body"`` flat on its ``-Y`` side on
    ``Z = 0`` so continuous XY perimeters wrap around the C-frame and hook for
    maximum bending strength (the vertical threaded bore runs horizontally in
    print orientation, an accepted ``OH3`` deviation at coarse trapezoidal
    pitch).
  * :meth:`screw_print_solid` stands ``"Thumb Screw"`` upright on its flat
    ribbed thumb-wheel base on ``Z = 0`` for 100% support-free printing.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
    BodySelector,
    BodySpec,
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialExclusion,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    ServiceEnvironment,
    StructuralIntent,
)
from vibe_cading.mechanical._intent_helpers import (
    bbox_tuple,
    fdm_slicing_hints,
    functional_material_intent,
    r6,
    tolerance_contract_from_profile,
)
from vibe_cading.mechanical.threads import (
    FDM_TRAPEZOIDAL_FLANK_DEG,
    ScrewThread,
    ThreadClearance,
    ThreadSpec,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Assembly, Solid
    from vibe_cading.protocols import AssemblyPiece

_VALID_HOOK_STYLES: tuple[str, ...] = ("headphone", "hook", "cable_comb")

_MIN_DESK_THICKNESS: float = 5.0
_MAX_DESK_THICKNESS: float = 150.0
_MIN_CLAMP_WIDTH: float = 18.0
_MIN_HOOK_DEPTH: float = 18.0

_VALUE_DOC = {
    "DeskClampHook.hook_style": {
        "headphone": (
            "Wide curved saddle cradle with gentle radius and raised front "
            "retaining lip for headphone headbands (default)"
        ),
        "hook": (
            "Sturdy rounded J-hook with anti-snag rounded tip for bags, "
            "cables, or accessories"
        ),
        "cable_comb": (
            "Horizontal multi-slot cable organizer comb projecting from the "
            "desk edge with retaining throats for 4-6 mm USB/power cables"
        ),
    },
}

_API_RELATIONS = {
    "DeskClampHook": {
        "assembly_members": [],
        "related_classes": [
            "vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket",
            "vibe_cading.mechanical.enclosures.cable_clip.CableClip",
            "vibe_cading.mechanical.enclosures.knob.RibbedKnob",
            "vibe_cading.mechanical.threads.spec.ThreadSpec",
            "vibe_cading.mechanical.threads.thread.ScrewThread",
        ],
        "mating_plane": (
            "Symmetric about Y=0; Clamp Body lower jaw bottom on Z=0 and "
            "inner desk-edge spine on X=0 (jaws in -X, hook in +X); Thumb "
            "Screw threads vertically along +Z through the lower jaw bore"
        ),
    },
}


def _require_positive_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive finite number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return fval


class DeskClampHook:
    """Parametric desk-edge C-clamp hanger assembly with printed thumb screw.

    Composes a heavy-duty C-clamp body (continuous XY perimeter framing when
    printed on its side) with a 45-degree FDM trapezoidal vertical threaded
    bore in the lower jaw, a matching ribbed thumb screw with flat top clamping
    pad, and three selectable desk-edge hanger attachments (``"headphone"``,
    ``"hook"``, or ``"cable_comb"``).

    Parameters
    ----------
    desk_thickness_mm:
        Nominal desk thickness in mm (``5.0 <= desk_thickness_mm <= 150.0``;
        default ``28.0``). The C-clamp jaw opening automatically adds clamping
        pad height plus screw-travel margin so the clamp fits smoothly over
        the desk edge and tightens firmly.
    clamp_width:
        C-clamp extrusion width along the desk edge (``Y``) in mm
        (``>= 18.0``; default ``28.0``).
    hook_depth:
        Outward horizontal projection of the headphone cradle, J-hook, or
        cable comb beyond the clamp spine (``+X``) in mm (``>= 18.0``;
        default ``45.0``).
    hook_style:
        Desk-edge hanger attachment style: ``"headphone"`` (default),
        ``"hook"``, or ``"cable_comb"``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        desk_thickness_mm: float = 28.0,
        clamp_width: float = 28.0,
        hook_depth: float = 45.0,
        hook_style: Literal["headphone", "hook", "cable_comb"] = "headphone",
        profile: ProfileSpec = None,
    ) -> None:
        desk_t = _require_positive_float("desk_thickness_mm", desk_thickness_mm)
        width = _require_positive_float("clamp_width", clamp_width)
        depth = _require_positive_float("hook_depth", hook_depth)

        if desk_t < _MIN_DESK_THICKNESS or desk_t > _MAX_DESK_THICKNESS:
            raise ValueError(
                f"desk_thickness_mm must be in [{_MIN_DESK_THICKNESS}, "
                f"{_MAX_DESK_THICKNESS}] mm (got {desk_t})"
            )
        if width < _MIN_CLAMP_WIDTH:
            raise ValueError(
                f"clamp_width must be >= {_MIN_CLAMP_WIDTH} mm to accommodate "
                f"the threaded lower-jaw bore and side walls (got {width})"
            )
        if depth < _MIN_HOOK_DEPTH:
            raise ValueError(
                f"hook_depth must be >= {_MIN_HOOK_DEPTH} mm (got {depth})"
            )
        if hook_style not in _VALID_HOOK_STYLES:
            raise ValueError(
                f"hook_style must be one of {_VALID_HOOK_STYLES} "
                f"(got {hook_style!r})"
            )

        prof = resolve_profile(profile)

        # Thread sizing scaled cleanly to clamp_width while guaranteeing >= 2.2 mm
        # solid side wall on both ±Y cheeks of the lower jaw bore.
        thread_pitch = 3.0 if width >= 22.0 else 2.5
        thread_major_d = min(16.0, max(10.0, round(0.50 * width, 1)))
        thread_spec = ThreadSpec.fdm_trapezoidal(thread_major_d, thread_pitch)
        thread_dims = thread_spec.clearance(prof, include_axial=True)
        r_int_major = 0.5 * thread_dims.internal_major_diameter
        side_wall = 0.5 * width - r_int_major
        if side_wall < 2.2:
            raise ValueError(
                f"clamp_width={width:.2f} mm leaves insufficient side wall "
                f"({side_wall:.2f} mm < 2.2 mm) around internal thread bore "
                f"(OD {thread_dims.internal_major_diameter:.2f} mm) under "
                f"profile {prof.name!r}"
            )

        # Structural C-frame dimensions.
        spine_t = max(9.5, min(14.0, 0.36 * width))
        upper_jaw_t = max(8.0, min(12.0, 0.30 * width))
        lower_jaw_t = max(10.5, 4.0 * thread_pitch)  # 4 full turns in lower jaw

        # Pad + travel margin above desk_thickness_mm so jaw clears the desk edge.
        pad_h = 2.5
        travel_margin = max(8.0, min(16.0, 0.25 * desk_t))
        jaw_opening = desk_t + pad_h + travel_margin

        # Generous inner C-frame corner fillets (SC2) clear of the threaded bore.
        r_inner_fillet = min(4.5, 0.20 * jaw_opening, 0.45 * spine_t)

        # Ribbed thumb wheel diameter & position (always clear of spine X >= 0).
        wheel_d = min(width, max(20.0, thread_major_d + 10.0))
        wheel_r = 0.5 * wheel_d
        wheel_h = 10.0

        min_screw_abs_x = max(
            r_inner_fillet + r_int_major + 4.0,
            wheel_r + 2.5,
        )
        screw_x = -round(min_screw_abs_x * 2.0) / 2.0
        jaw_depth = max(28.0, abs(screw_x) + r_int_major + 5.5)

        z_upper_inner = lower_jaw_t + jaw_opening
        z_clamp_top = z_upper_inner + upper_jaw_t

        # Assembled Thumb Screw pose: flat top clamping pad contacts desk
        # underside Z = z_upper_inner - desk_t.
        z_pad_top = z_upper_inner - desk_t
        z_pad_bot = z_pad_top - pad_h
        under_jaw_travel = max(8.0, min(16.0, 0.35 * desk_t))
        z_shaft_bot = -under_jaw_travel
        z_wheel_bot = z_shaft_bot - wheel_h
        shaft_thread_len = z_pad_bot - z_shaft_bot

        # Cable comb slot count (4-6 mm USB/power cables) with sturdy outer
        # end guards clearing the entry V-funnel by >= 3.5 mm.
        comb_bay_w = 6.0
        comb_throat_w = 4.0
        comb_finger_w = 3.6
        comb_pitch = comb_bay_w + comb_finger_w
        comb_root_margin = 5.0
        comb_tip_margin = 5.0
        if hook_style == "cable_comb":
            usable_comb = depth - comb_root_margin - comb_tip_margin
            comb_slots = max(1, int((usable_comb + comb_finger_w) // comb_pitch))
        else:
            comb_slots = 0

        self.desk_thickness_mm: float = desk_t
        self.clamp_width: float = width
        self.hook_depth: float = depth
        self.hook_style: Literal["headphone", "hook", "cable_comb"] = hook_style
        self._profile: ToleranceProfile = prof

        # Pure-math derived dimensions.
        self.thread_spec: ThreadSpec = thread_spec
        self.thread_dims: ThreadClearance = thread_dims
        self.thread_major_diameter: float = thread_spec.major_diameter
        self.thread_minor_diameter: float = thread_spec.minor_diameter
        self.thread_pitch: float = thread_spec.pitch
        self.spine_thickness: float = spine_t
        self.upper_jaw_thickness: float = upper_jaw_t
        self.lower_jaw_thickness: float = lower_jaw_t
        self.jaw_opening: float = jaw_opening
        self.jaw_depth: float = jaw_depth
        self.inner_fillet_radius: float = r_inner_fillet
        self.screw_x: float = screw_x
        self.upper_jaw_inner_z: float = z_upper_inner
        self.clamp_top_z: float = z_clamp_top
        self.pad_diameter: float = thread_dims.minor_diameter - 0.1
        self.pad_height: float = pad_h
        self.pad_top_z: float = z_pad_top
        self.shaft_z_min: float = z_shaft_bot
        self.shaft_z_max: float = z_pad_bot
        self.shaft_thread_length: float = shaft_thread_len
        self.wheel_diameter: float = wheel_d
        self.wheel_height: float = wheel_h
        self.wheel_z_min: float = z_wheel_bot
        self.comb_slot_count: int = comb_slots
        self._comb_bay_w: float = comb_bay_w
        self._comb_throat_w: float = comb_throat_w
        self._comb_pitch: float = comb_pitch

        self._clamp_solid: Solid | None = None
        self._screw_solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this clamp hook."""
        return self._profile

    def _build_c_frame(self) -> Solid:
        """Build the continuous-perimeter rounded C-clamp body (before hook & bore)."""
        bd = require_build123d("DeskClampHook")
        from vibe_cading.geometry import Solid

        jd = self.jaw_depth
        st = self.spine_thickness
        lt = self.lower_jaw_thickness
        ui = self.upper_jaw_inner_z
        ct = self.clamp_top_z
        rf = self.inner_fillet_radius
        r_outer_spine = min(4.0, 0.45 * st, 0.45 * lt)
        r_jaw_tip_u = min(3.5, 0.42 * self.upper_jaw_thickness)
        r_jaw_tip_l = min(3.5, 0.42 * self.lower_jaw_thickness)

        pts_xz = [
            (-jd, 0.0),
            (st, 0.0),
            (st, ct),
            (-jd, ct),
            (-jd, ui),
            (0.0, ui),
            (0.0, lt),
            (-jd, lt),
        ]
        with bd.BuildSketch(bd.Plane.XZ) as sk:
            bd.Polygon(*pts_xz, align=None)
            inner_v = [
                v
                for v in sk.vertices()
                if abs(v.X) < 1e-4 and (abs(v.Y - lt) < 1e-4 or abs(v.Y - ui) < 1e-4)
            ]
            if inner_v and rf >= 0.5:
                bd.fillet(inner_v, radius=rf)

            tip_u = [
                v
                for v in sk.vertices()
                if abs(v.X + jd) < 1e-4 and (abs(v.Y - ui) < 1e-4 or abs(v.Y - ct) < 1e-4)
            ]
            if tip_u and r_jaw_tip_u >= 0.5:
                bd.fillet(tip_u, radius=r_jaw_tip_u)

            tip_l = [
                v
                for v in sk.vertices()
                if abs(v.X + jd) < 1e-4 and (abs(v.Y) < 1e-4 or abs(v.Y - lt) < 1e-4)
            ]
            if tip_l and r_jaw_tip_l >= 0.5:
                bd.fillet(tip_l, radius=r_jaw_tip_l)

            # Soften outer spine corners only when the hook doesn't flush-join them.
            outer_corners = []
            if self.hook_style != "cable_comb":
                outer_corners.extend(
                    v
                    for v in sk.vertices()
                    if abs(v.X - st) < 1e-4 and abs(v.Y - ct) < 1e-4
                )
            if self.hook_style == "cable_comb":
                outer_corners.extend(
                    v
                    for v in sk.vertices()
                    if abs(v.X - st) < 1e-4 and abs(v.Y) < 1e-4
                )
            if outer_corners and r_outer_spine >= 0.5:
                bd.fillet(outer_corners, radius=r_outer_spine)

        with bd.BuildPart() as bp:
            bd.extrude(sk.sketch, amount=self.clamp_width / 2.0, both=True)
        return Solid.from_native(bp)

    def _build_headphone_cradle(self) -> Solid:
        """Build curved headphone headband saddle with raised front retaining lip."""
        bd = require_build123d("DeskClampHook")
        from vibe_cading.geometry import Solid

        st = self.spine_thickness
        hd = self.hook_depth
        x_embed = st - 2.0
        x_tip = st + hd

        # Sleek full-width cantilevered saddle sitting on the lower half of the
        # spine so headphones hang naturally below the desk with a sturdy,
        # un-pinched continuous underside sweep and zero side steps.
        arm_t = max(8.0, min(10.5, 0.28 * self.clamp_width + 1.0))
        lip_w = min(8.0, max(5.5, 0.17 * hd))
        z_dip = min(3.8, 0.085 * hd)
        lip_rise = min(14.0, max(9.0, 0.30 * hd))

        # Keep saddle low point well above Z = 0 for a sturdy cantilevered
        # cross-section across the full cradle span.
        z_saddle_low = max(arm_t + 1.5, min(self.lower_jaw_thickness + 2.0, 0.35 * self.clamp_top_z))
        z_saddle_base = z_saddle_low + z_dip
        z_lip_top = z_saddle_base + lip_rise
        x_lip_in = x_tip - lip_w
        x_saddle_mid = 0.5 * (st + x_lip_in)
        z_root_top = min(self.clamp_top_z - 4.0, z_saddle_base + 12.0)

        # Smooth structural underside curve staying generously thick all the
        # way into the curved front retaining lip.
        z_under_mid = max(1.5, z_saddle_low - arm_t)
        z_front_knee = z_saddle_low - 0.5 * arm_t + 2.0
        r_lip_top = 0.5 * lip_w
        r_root_fillet = min(6.0, 0.45 * (z_root_top - z_saddle_base), 0.30 * (x_lip_in - st))
        r_lip_in_fillet = min(3.5, 0.40 * lip_rise, 0.25 * (x_lip_in - st))
        r_front_bot = min(7.0, 0.85 * arm_t, 0.45 * (z_lip_top - r_lip_top - z_front_knee))

        with bd.BuildSketch(bd.Plane.XZ) as sk:
            with bd.BuildLine():
                bd.Line((x_embed, 0.0), (st, 0.0))
                bd.ThreePointArc(
                    (st, 0.0),
                    (x_saddle_mid, z_under_mid),
                    (x_tip, z_front_knee),
                )
                bd.Line((x_tip, z_front_knee), (x_tip, z_lip_top - r_lip_top))
                bd.ThreePointArc(
                    (x_tip, z_lip_top - r_lip_top),
                    (x_tip - r_lip_top, z_lip_top),
                    (x_lip_in, z_lip_top - r_lip_top),
                )
                bd.Line((x_lip_in, z_lip_top - r_lip_top), (x_lip_in, z_saddle_base))
                bd.ThreePointArc(
                    (x_lip_in, z_saddle_base),
                    (x_saddle_mid, z_saddle_low),
                    (st, z_saddle_base),
                )
                bd.Line((st, z_saddle_base), (st, z_root_top))
                bd.Line((st, z_root_top), (x_embed, z_root_top))
                bd.Line((x_embed, z_root_top), (x_embed, 0.0))
            bd.make_face()
            # Re-query sk.vertices() before each fillet so earlier fillets do
            # not invalidate vertex handles on the rebuilt sketch face.
            for tx, tz, rad in (
                (st, z_saddle_base, r_root_fillet),
                (x_lip_in, z_saddle_base, r_lip_in_fillet),
                (x_tip, z_front_knee, r_front_bot),
            ):
                if rad >= 0.6:
                    matches = [
                        v
                        for v in sk.vertices()
                        if abs(v.X - tx) < 1e-3 and abs(v.Y - tz) < 1e-3
                    ]
                    if matches:
                        bd.fillet(matches, radius=rad)

        with bd.BuildPart() as bp:
            bd.extrude(sk.sketch, amount=self.clamp_width / 2.0, both=True)
        return Solid.from_native(bp)

    def _build_j_hook(self) -> Solid:
        """Build sturdy rounded J-hook with anti-snag tip in the XZ print plane."""
        bd = require_build123d("DeskClampHook")
        from vibe_cading.geometry import Solid

        st = self.spine_thickness
        hd = self.hook_depth
        x_embed = st - 2.0
        x_tip = st + hd

        arm_t = max(7.5, min(10.0, 0.28 * self.clamp_width))
        r_tip = 0.5 * arm_t
        # Cap bowl radius so the vertical straight tip wall stays >= 2.0 mm
        # below clamp_top_z - 4.0 even on thin desks paired with very deep hooks
        # (the horizontal bottom reach absorbs any extra hook_depth cleanly).
        max_r_inner_h = self.clamp_top_z - 4.0 - arm_t - r_tip - 2.0
        r_inner = max(5.0, min(0.5 * (hd - arm_t), 0.38 * hd, max_r_inner_h))
        r_outer = r_inner + arm_t
        x_bowl_c = x_tip - r_outer
        z_bowl_c = r_outer  # Keeps hook bottom flush at Z = 0!
        z_tip_top = min(self.clamp_top_z - 4.0, z_bowl_c + max(10.0, 0.35 * hd))
        z_root_top = min(
            self.clamp_top_z - 2.0,
            max(arm_t + 6.0, z_bowl_c + max(12.0, 0.45 * hd)),
        )

        # Horizontal straight reach from spine into the concentric quarter-circle J-bowl.
        x_bowl_start = max(st, x_bowl_c)
        s45 = math.sqrt(0.5)

        with bd.BuildSketch(bd.Plane.XZ) as sk:
            with bd.BuildLine():
                # Spine anchor bottom -> flat bottom reach -> concentric outer J-bowl arc
                bd.Line((x_embed, 0.0), (x_bowl_start, 0.0))
                bd.ThreePointArc(
                    (x_bowl_start, 0.0),
                    (x_bowl_c + r_outer * s45, z_bowl_c - r_outer * s45),
                    (x_tip, z_bowl_c),
                )
                # Outer vertical tip wall -> full-round anti-snag semicircular bulb tip
                bd.Line((x_tip, z_bowl_c), (x_tip, z_tip_top - r_tip))
                bd.ThreePointArc(
                    (x_tip, z_tip_top - r_tip),
                    (x_tip - r_tip, z_tip_top),
                    (x_tip - arm_t, z_tip_top - r_tip),
                )
                # Inner vertical tip wall -> concentric inner quarter-circle J-bowl
                bd.Line((x_tip - arm_t, z_tip_top - r_tip), (x_bowl_c + r_inner, z_bowl_c))
                bd.ThreePointArc(
                    (x_bowl_c + r_inner, z_bowl_c),
                    (x_bowl_c + r_inner * s45, z_bowl_c - r_inner * s45),
                    (x_bowl_start, arm_t),
                )
                # Inner horizontal floor back to spine + blended upper gusset
                if x_bowl_start > st + 1e-4:
                    bd.Line((x_bowl_start, arm_t), (st, arm_t))
                bd.Line((st, arm_t), (st, z_root_top))
                bd.Line((st, z_root_top), (x_embed, z_root_top))
                bd.Line((x_embed, z_root_top), (x_embed, 0.0))
            bd.make_face()
            root_v = [
                v
                for v in sk.vertices()
                if abs(v.X - st) < 1e-4 and abs(v.Y - arm_t) < 1e-4
            ]
            if root_v:
                r_fil = min(5.0, 0.45 * (z_root_top - arm_t), 0.85 * max(0.0, x_bowl_start - st))
                if r_fil >= 0.8:
                    bd.fillet(root_v, radius=r_fil)

        with bd.BuildPart() as bp:
            bd.extrude(sk.sketch, amount=self.clamp_width / 2.0, both=True)
        return Solid.from_native(bp)

    def _build_cable_comb(self) -> Solid:
        """Build horizontal multi-slot desk-edge cable organizer comb."""
        bd = require_build123d("DeskClampHook")
        from vibe_cading.geometry import Solid

        st = self.spine_thickness
        hd = self.hook_depth
        ct = self.clamp_top_z
        comb_t = max(8.0, min(10.0, self.upper_jaw_thickness))
        z_comb_bot = ct - comb_t
        x_embed = st - 2.0
        x_tip = st + hd

        # Compute cable bay Y depth first so the underside stiffening gusset
        # sits strictly under the solid -Y backing bar (never sliced by slots!).
        n_slots = self.comb_slot_count
        bay_r = 0.5 * self._comb_bay_w            # 3.0 mm (Ø6.0 mm bay for 4-6 mm cables)
        throat_h = 0.5 * self._comb_throat_w      # 2.0 mm (4.0 mm retaining throat)
        flare_h = 0.5 * (self._comb_bay_w + 0.8)  # 3.4 mm entry lead-in V-funnel
        tan_a = math.tan(math.radians(FDM_TRAPEZOIDAL_FLANK_DEG))

        half_w = 0.5 * self.clamp_width
        slot_depth = min(13.0, 0.50 * self.clamp_width)
        y_entry = half_w
        y_overcut = half_w + 2.0

        dy_funnel = (flare_h - throat_h) * tan_a
        dy_throat = 1.1
        dy_pinch = (bay_r - throat_h) * tan_a
        y_funnel_in = y_entry - dy_funnel
        y_throat_in = y_funnel_in - dy_throat
        y_bay_front = y_throat_in - dy_pinch
        y_bay_center = min(y_bay_front - 0.8, y_entry - slot_depth + bay_r)
        y_bay_center = max(y_bay_center, -half_w + max(6.0, 0.35 * self.clamp_width) + bay_r)
        # Solid backing bar Y span on the -Y side strictly clear of all cable bays.
        y_backing_hi = y_bay_center - bay_r - 0.8
        backing_w = y_backing_hi - (-half_w)

        r_tip_edge = min(2.5, 0.30 * comb_t)
        with bd.BuildSketch(bd.Plane.XZ) as plate_sk:
            pts = [
                (x_embed, z_comb_bot),
                (x_tip, z_comb_bot),
                (x_tip, ct),
                (x_embed, ct),
            ]
            bd.Polygon(*pts, align=None)
            tip_v = [
                v
                for v in plate_sk.vertices()
                if abs(v.X - x_tip) < 1e-4 and (abs(v.Y - ct) < 1e-4 or abs(v.Y - z_comb_bot) < 1e-4)
            ]
            if tip_v and r_tip_edge >= 0.5:
                bd.fillet(tip_v, radius=r_tip_edge)

        with bd.BuildPart() as plate_bp:
            bd.extrude(plate_sk.sketch, amount=self.clamp_width / 2.0, both=True)
        comb = Solid.from_native(plate_bp)

        # Continuous underside structural gusset confined strictly to the solid
        # -Y backing bar (prints dead-flat on -Y bed, never notched by slots).
        gusset_x = min(0.55 * hd, 22.0)
        gusset_z = min(16.0, max(6.0, z_comb_bot - self.lower_jaw_thickness - 2.0))
        if backing_w >= 4.0 and gusset_z >= 4.0:
            # Plane.XZ has normal -Y; offset(+half_w) places sketch on Y = -half_w,
            # and extruding by -backing_w sweeps from Y = -half_w to Y = y_backing_hi.
            with bd.BuildSketch(bd.Plane.XZ.offset(half_w)) as gus_sk:
                bd.Polygon(
                    (x_embed, z_comb_bot - gusset_z),
                    (st, z_comb_bot - gusset_z),
                    (st + gusset_x, z_comb_bot),
                    (st + gusset_x, z_comb_bot + 1.0),
                    (x_embed, z_comb_bot + 1.0),
                    align=None,
                )
            with bd.BuildPart() as gus_bp:
                bd.extrude(gus_sk.sketch, amount=-backing_w)
            comb = comb.union(Solid.from_native(gus_bp))

        # Cut parametric retaining cable slots vertically through the comb plate,
        # entering from the +Y edge so in -Y side-print orientation every slot
        # opens upward along +Z_print with <= 42.0 deg overhangs (0.0 mm^2 C1).
        total_span = (n_slots - 1) * self._comb_pitch
        x_center = st + 0.5 * hd
        x_first = x_center - 0.5 * total_span

        z_cut_lo = z_comb_bot - 1.0
        z_cut_h = comb_t + 2.0

        for idx in range(n_slots):
            xc = x_first + idx * self._comb_pitch
            with bd.BuildSketch(bd.Plane.XY.offset(z_cut_lo)) as slot_sk:
                with bd.Locations((xc, y_bay_center)):
                    bd.Circle(bay_r)
                slot_poly = [
                    (xc - bay_r, y_bay_center),
                    (xc + bay_r, y_bay_center),
                    (xc + bay_r, y_bay_front),
                    (xc + throat_h, y_throat_in),
                    (xc + throat_h, y_funnel_in),
                    (xc + flare_h, y_entry),
                    (xc + flare_h, y_overcut),
                    (xc - flare_h, y_overcut),
                    (xc - flare_h, y_entry),
                    (xc - throat_h, y_funnel_in),
                    (xc - throat_h, y_throat_in),
                    (xc - bay_r, y_bay_front),
                ]
                bd.Polygon(*slot_poly, align=None)
            with bd.BuildPart() as slot_bp:
                bd.extrude(slot_sk.sketch, amount=z_cut_h)
            comb = comb.cut(Solid.from_native(slot_bp))

        return comb

    def _build_clamp_body(self) -> Solid:
        """Build monolithic ``Clamp Body`` with hook attachment & threaded bore."""
        frame = self._build_c_frame()
        if self.hook_style == "headphone":
            attachment = self._build_headphone_cradle()
        elif self.hook_style == "hook":
            attachment = self._build_j_hook()
        else:
            attachment = self._build_cable_comb()

        body = frame.union(attachment)

        # Cut vertical phase-registered 45-degree FDM trapezoidal internal
        # threaded bore straight through the lower jaw at (screw_x, 0).
        bore_cutter = (
            ScrewThread(
                self.thread_spec,
                self.lower_jaw_thickness,
                profile=self._profile,
                continuous=True,
            )
            .to_cutter(
                through=True,
                include_axial=True,
                chamfer_ends=(True, True),
                phase_offset_z=self.shaft_z_min,
                entry_overcut=0.6,
                exit_overcut=0.6,
            )
            .translate((self.screw_x, 0.0, 0.0))
        )

        body = body.cut(bore_cutter)
        assert body.solid_count == 1, (
            f"DeskClampHook Clamp Body expected 1 solid, got {body.solid_count}"
        )
        return body

    def _build_thumb_screw(self) -> Solid:
        """Build monolithic ``Thumb Screw`` (ribbed wheel + threaded shaft + clamping pad)."""
        bd = require_build123d("DeskClampHook")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.enclosures.knob import RibbedKnob

        r_pad = 0.5 * self.pad_diameter
        r_root = 0.5 * self.thread_minor_diameter
        wh = self.wheel_height

        # 1. Gripping thumb wheel reusing RibbedKnob flipped so its solid flat
        #    bottom rests at wheel_z_min and its shallow shaft bore opens upward
        #    into the threaded shaft (completely filled by the shaft stub).
        rib_count = max(18, min(32, round(math.pi * self.wheel_diameter / 3.4)))
        knob_bore_d = max(3.0, min(6.0, self.thread_minor_diameter - 3.0))
        knob_raw = RibbedKnob(
            diameter=self.wheel_diameter,
            height=wh,
            rib_count=rib_count,
            rib_depth=0.85,
            shaft_diameter=knob_bore_d,
            shaft_depth=0.45 * wh,
            d_shaft_flat_depth=0.0,
        ).solid
        # Flip 180 deg around X so solid flat end lies at Z = 0 and bore opens +Z.
        knob = knob_raw.rotate("X", 180.0, origin=(0.0, 0.0, 0.0)).translate(
            (0.0, 0.0, wh + self.wheel_z_min)
        )

        # 2. External 45-degree FDM trapezoidal threaded shaft with root stub
        #    embedded deeply into the solid thumb wheel core.
        stub_depth = 0.65 * wh
        shaft = (
            ScrewThread(
                self.thread_spec,
                self.shaft_thread_length,
                chamfer_ends=(False, True),
                continuous=True,
            )
            .male(overlap=stub_depth)
            .translate((0.0, 0.0, self.shaft_z_min))
        )

        # 3. Flat non-marring top clamping pad (diameter <= thread minor so the
        #    monolithic screw threads cleanly up through the lower jaw bore).
        c_pad = min(0.5, 0.25 * self.pad_height)
        pad_embed = 0.5
        pad_pts = [
            (0.0, self.shaft_z_max - pad_embed),
            (r_pad, self.shaft_z_max - pad_embed),
            (r_pad, self.pad_top_z - c_pad),
            (r_pad - c_pad, self.pad_top_z),
            (0.0, self.pad_top_z),
        ]
        pad_wire = bd.Wire.make_polygon(
            [(r, 0.0, z) for (r, z) in pad_pts], close=True
        )
        pad = Solid.from_native(bd.revolve(bd.Face(pad_wire), axis=bd.Axis.Z))

        # Optional smooth collar fillet transition at wheel-to-shaft junction
        # (kept strictly inside r_root + 0.8 <= wheel inner radius).
        collar_h = min(1.0, 0.25 * abs(self.shaft_z_min))
        if collar_h >= 0.4:
            collar_pts = [
                (0.0, self.shaft_z_min - 1.0),
                (r_root + collar_h, self.shaft_z_min - 1.0),
                (r_root + collar_h, self.shaft_z_min),
                (r_root, self.shaft_z_min + collar_h),
                (0.0, self.shaft_z_min + collar_h),
            ]
            c_wire = bd.Wire.make_polygon(
                [(r, 0.0, z) for (r, z) in collar_pts], close=True
            )
            collar = Solid.from_native(bd.revolve(bd.Face(c_wire), axis=bd.Axis.Z))
            screw = knob.union(collar).union(shaft).union(pad)
        else:
            screw = knob.union(shaft).union(pad)

        screw = screw.translate((self.screw_x, 0.0, 0.0))
        assert screw.solid_count == 1, (
            f"DeskClampHook Thumb Screw expected 1 solid, got {screw.solid_count}"
        )
        return screw

    def _ensure_built(self) -> None:
        if self._clamp_solid is None or self._screw_solid is None:
            self._clamp_solid = self._build_clamp_body()
            self._screw_solid = self._build_thumb_screw()

    @property
    def clamp_solid(self) -> Solid:
        """Monolithic ``Clamp Body`` solid in assembled pose (``solid_count == 1``)."""
        self._ensure_built()
        assert self._clamp_solid is not None
        return self._clamp_solid

    @property
    def screw_solid(self) -> Solid:
        """Monolithic ``Thumb Screw`` solid in assembled clamping pose (``solid_count == 1``)."""
        self._ensure_built()
        assert self._screw_solid is not None
        return self._screw_solid

    def clamp_print_solid(self) -> Solid:
        """Return ``Clamp Body`` laid flat on its ``-Y`` side on ``Z = 0`` for printing."""
        # Rotate +90 deg about X so assembled Y -> +Z_print (z' = +y), placing
        # the solid flat -Y side on the print bed and opening cable-comb slots +Z.
        laid = self.clamp_solid.rotate("X", 90.0, origin=(0.0, 0.0, 0.0))
        bb = laid.bounding_box()
        return laid.translate((0.0, 0.0, -bb.zmin))

    def screw_print_solid(self) -> Solid:
        """Return ``Thumb Screw`` upright on its flat thumb-wheel bottom on ``Z = 0``."""
        s = self.screw_solid
        bb = s.bounding_box()
        return s.translate((-self.screw_x, 0.0, -bb.zmin))

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of ``Clamp Body`` and ``Thumb Screw``."""
        from vibe_cading.geometry import Assembly

        asm = Assembly(name="DeskClampHook")
        asm.add(
            self.clamp_solid,
            name="Clamp Body",
            color="slategray",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.screw_solid,
            name="Thumb Screw",
            color="goldenrod",
            explosion_vector=(0.0, 0.0, -1.5),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for ``Clamp Body`` and ``Thumb Screw``."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Multi-body compound combining ``Clamp Body`` and ``Thumb Screw`` without fusing them."""
        return self.to_assembly().solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this desk clamp hook."""
        prof = self.tolerance
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        bodies = (
            BodySpec(id="clamp_body", name="Clamp Body", role="structural"),
            BodySpec(id="thumb_screw", name="Thumb Screw", role="structural"),
        )

        thread_constraints = (
            FeatureConstraint(
                rule="fine_layers",
                value=0.16,
                strength="prefer",
                reason="0.12-0.16 mm layer height produces smooth 42-degree trapezoidal clamping threads.",
            ),
            FeatureConstraint(
                rule="no_seam",
                strength="must",
                reason="Z-seam bumps on thread flanks cause binding and rough thumb-screw action.",
            ),
            FeatureConstraint(
                rule="no_supports",
                strength="must",
                reason="Coarse 42-degree FDM trapezoidal threads must stay completely free of slicer supports.",
            ),
            FeatureConstraint(
                rule="precise_wall",
                strength="must",
                reason="Preserves profile.free.radial clearance for smooth thumb-screw tightening.",
            ),
            FeatureConstraint(
                rule="extra_perimeters",
                strength="must",
                reason="Extra wall loops reinforce thread roots against sustained desk-clamping preload.",
            ),
        )

        features: list[FeatureIntent] = [
            FeatureIntent(
                id="clamp_jaw_thread_bore",
                label="Lower clamp jaw internal 45-degree FDM trapezoidal thread bore",
                kind="thread",
                fit_grade="free",
                selector=CylinderSelector(
                    origin_mm=(r6(self.screw_x), 0.0, 0.0),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=r6(0.5 * self.thread_dims.internal_major_diameter),
                    length_mm=r6(self.lower_jaw_thickness),
                ),
                constraints=thread_constraints,
            ),
            FeatureIntent(
                id="thumb_screw_external_thread",
                label="Thumb Screw external 45-degree FDM trapezoidal thread shaft",
                kind="thread",
                fit_grade="free",
                selector=CylinderSelector(
                    origin_mm=(r6(self.screw_x), 0.0, r6(self.shaft_z_min)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=r6(0.5 * self.thread_major_diameter),
                    length_mm=r6(self.shaft_thread_length),
                ),
                constraints=thread_constraints,
            ),
            FeatureIntent(
                id="c_frame_spine_zone",
                label="C-clamp spine and inner jaw stress path",
                kind="mating_plane",
                fit_grade="nominal",
                selector=BBoxSelector(
                    min_mm=(0.0, r6(-0.5 * self.clamp_width), 0.0),
                    max_mm=(
                        r6(self.spine_thickness),
                        r6(0.5 * self.clamp_width),
                        r6(self.clamp_top_z),
                    ),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="extra_perimeters",
                        strength="must",
                        reason=(
                            "Continuous XY perimeters through the C-frame spine carry sustained "
                            "jaw clamping preload and cantilevered hook bending (ST1, ST6)."
                        ),
                    ),
                ),
            ),
        ]

        if self.hook_style == "cable_comb":
            comb_t = max(8.0, min(10.0, self.upper_jaw_thickness))
            features.append(
                FeatureIntent(
                    id="cable_comb_slots",
                    label="Desk-edge multi-slot cable organizer comb",
                    kind="mating_slot",
                    fit_grade="free",
                    selector=BBoxSelector(
                        min_mm=(
                            r6(self.spine_thickness),
                            r6(-0.5 * self.clamp_width),
                            r6(self.clamp_top_z - comb_t),
                        ),
                        max_mm=(
                            r6(self.spine_thickness + self.hook_depth),
                            r6(0.5 * self.clamp_width),
                            r6(self.clamp_top_z),
                        ),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Maintains 4.0 mm retaining throat width for 4-6 mm USB/power cables.",
                        ),
                    ),
                )
            )

        return ManufacturingIntent(
            part=PartIdentity(
                name=f"desk_clamp_hook_{self.hook_style}",
                title=f"Desk Clamp Hook ({self.hook_style}, {self.desk_thickness_mm:g} mm desk)",
                summary=(
                    f"Two-piece desk-edge C-clamp ({self.hook_style} attachment for "
                    f"{self.desk_thickness_mm:g} mm desk) with 45-degree FDM trapezoidal thumb screw."
                ),
                tags=(
                    "desk-clamp",
                    "c-clamp",
                    "hook",
                    self.hook_style,
                    "threaded",
                ),
                bodies=bodies,
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=2,
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.16,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=40.0,
                load_type="sustained_clamp",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=False,
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason=(
                            "Open-frame friendly choice (HDT @ 1.8 MPa 60-68 C -> 45 C MC1 "
                            "ceiling) that resists sustained C-clamp preload creep better "
                            "than PLA and carries cantilevered hook loads without brittle fracture."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT3",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "Stiff, low-creep engineering option (HDT @ 1.8 MPa 80-90 C -> "
                            "65 C MC1 ceiling) for heavy sustained desk-clamp loads "
                            "(enclosure + fume ventilation required, MAT6)."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT3,MAT6",
                    ),
                ),
                excluded=(
                    MaterialExclusion(
                        family="PLA",
                        strength="avoid",
                        reason="Standard PLA cold-flows and loses grip over time under sustained desk C-clamp preload (MAT2).",
                        rule_ref="material-selection:MAT2",
                    ),
                ),
                drying_recommended=True,
            ),
            orientation=OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        strength="avoid",
                        reason=(
                            "Assembled reference pose (Clamp Body + vertical Thumb Screw) "
                            "cannot print support-free as a rigid unit; split bodies before "
                            "slicing — lay Clamp Body flat on its -Y side face "
                            "(clamp_print_solid(), up_axis=(0, 1, 0)) for continuous XY "
                            "C-frame perimeters, and print Thumb Screw upright on its flat "
                            "wheel bottom (screw_print_solid(), up_axis=(0, 0, 1)) for "
                            "0.0 mm^2 overhangs."
                        ),
                        rule_ref="dfam-fdm:O1,O2,S1",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=3.0,
                min_wall_thickness_mm=2.25,
                min_wall_loops=5,
                min_top_bottom_thickness_mm=1.2,
                min_infill_pct=35.0,
                preferred_infill_patterns=("gyroid", "cubic"),
                load_cases=(
                    LoadCase(
                        label="c_frame_desk_clamp_preload",
                        kind="clamp_preload",
                        axis=(0.0, 0.0, 1.0),
                        duty="sustained_clamp",
                        reason="Thumb screw exerts sustained vertical preload opening the C-clamp jaws and bending the spine.",
                        rule_ref="structural-integrity:ST1,ST5",
                    ),
                    LoadCase(
                        label="hanger_cantilever_bending",
                        kind="bending",
                        axis=(1.0, 0.0, 0.0),
                        duty="static",
                        reason=(
                            f"Suspended weight on the {self.hook_style} attachment bends the "
                            "outward hanger arm along its X longitudinal fibers (continuous "
                            "XY perimeters in clamp_print_solid() side-print pose)."
                        ),
                        rule_ref="structural-integrity:ST1",
                    ),
                    LoadCase(
                        label="thumb_screw_tightening_torque",
                        kind="torsion",
                        axis=(0.0, 0.0, 1.0),
                        duty="cyclic",
                        reason=(
                            "Hand torque tightens the monolithic thumb screw coaxially "
                            "around +Z through the lower jaw bore (accepted "
                            "structural-integrity:ST12 trade-off because concentric threads "
                            "print coaxially with +Z via screw_print_solid(), mitigated by "
                            ">=5 wall loops and 50% infill)."
                        ),
                        rule_ref="structural-integrity:ST8,ST12",
                    ),
                ),
                reinforced_regions=(
                    ReinforcedRegion(
                        label="c_frame_spine_and_jaws",
                        selector=BodySelector("Clamp Body"),
                        requirement=RegionRequirement(
                            min_wall_loops=6,
                            min_infill_pct=40.0,
                        ),
                        reason="Extra continuous XY perimeters around the C-frame spine resist sustained clamp preload and bending.",
                        strength="must",
                    ),
                    ReinforcedRegion(
                        label="thumb_screw_shaft_and_knob",
                        selector=BodySelector("Thumb Screw"),
                        requirement=RegionRequirement(
                            min_wall_loops=5,
                            min_infill_pct=50.0,
                        ),
                        reason="High wall count strengthens the threaded shaft against tightening torsion and axial load.",
                        strength="must",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.16, max_mm=0.20),
                include_supports=False,
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=(
                    "Split Clamp Body (lay flat on -Y via clamp_print_solid() for continuous "
                    "XY C-frame perimeters and 0.0 mm^2 non-bore overhangs) and Thumb Screw "
                    "(upright on Z=0 via screw_print_solid() for 0.0 mm^2 overhangs) before slicing."
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.mounts.desk_clamp_hook.DeskClampHook",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready desk clamp hook assembly demo."""
        clamp = cls(**kwargs)
        return clamp.assembly_pieces()
