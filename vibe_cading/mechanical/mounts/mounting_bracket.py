# SPDX-License-Identifier: Apache-2.0

"""Parametric L-shaped mounting bracket with optional gusset ribs and fastener holes.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes the backend-neutral :class:`~vibe_cading.geometry.Solid` interface
satisfying :class:`~vibe_cading.protocols.PartProtocol`.

Coordinate system
-----------------
* ``(0, 0, 0)``: outer corner of the L-bracket at the Y symmetry plane.
* **Leg A** (horizontal): spans ``X ∈ [0, leg_a]``, ``Z ∈ [0, thickness]``,
  ``Y ∈ [-width / 2, +width / 2]``.  The flat bottom mounting face sits on
  ``Z = 0``; fasteners enter from the inner deck ``Z = thickness`` toward ``-Z``.
* **Leg B** (vertical): spans ``X ∈ [0, thickness]``, ``Z ∈ [0, leg_b]``,
  ``Y ∈ [-width / 2, +width / 2]``.  The flat rear mounting face sits on
  ``X = 0``; fasteners enter from the inner face ``X = thickness`` toward ``-X``.
* **Gussets**: triangular stiffening ribs spanning the inner bend between Leg A
  and Leg B with truncated tips (no razor feather edges) and upward-facing
  hypotenuses (zero planar overhangs when printed upright on ``Z = 0`` across
  all three ``gusset_style`` values; horizontal Leg B bores follow standard
  circular-hole ``OH3`` geometry).  ``gusset_style="none"`` may also be printed
  flat on ``Y = ±width / 2`` without rib overhangs for continuous-perimeter
  bending strength (still subject to ``OH3`` horizontal circular bore crowns on
  both legs); ``side_ribs`` and ``center_rib`` print upright on ``Z = 0``.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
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
    PlaneFaceSelector,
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
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid
    from vibe_cading.protocols import AssemblyPiece

_VALID_GUSSET_STYLES: tuple[str, ...] = ("side_ribs", "center_rib", "none")
_VALID_BOLT_SIZES: tuple[str, ...] = ("M3", "M4", "M5")

# Minimum structural bearing floor under a socket-head counterbore (mm).
_MIN_CBORE_FLOOR: float = 1.6
# Minimum useful counterbore recess depth (mm) when counterbore=True.
_MIN_CBORE_DEPTH: float = 0.8
# Minimum clearance between hole/head boundary and an adjacent gusset rib (mm).
_MIN_RIB_CLEARANCE: float = 0.5
_PREF_RIB_CLEARANCE: float = 1.2
# Minimum leg plate thickness (mm).
_MIN_THICKNESS: float = 2.0

_VALUE_DOC = {
    "MountingBracket.gusset_style": {
        "side_ribs": "Twin outer triangular gusset ribs flush with ±Y edges (default)",
        "center_rib": "Single central triangular gusset rib at Y=0 (requires even holes_per_leg)",
        "none": "Plain L-bracket with generous inner corner fillet and no gusset ribs",
    },
    "MountingBracket.bolt_size": {
        "M3": "ISO M3 fastener clearance / socket-head dimensions from METRIC_SIZES",
        "M4": "ISO M4 fastener clearance / socket-head dimensions from METRIC_SIZES (default)",
        "M5": "ISO M5 fastener clearance / socket-head dimensions from METRIC_SIZES",
    },
}

_API_RELATIONS = {
    "MountingBracket": {
        "mating_plane": (
            "Outer L-corner at (0, 0, 0), symmetric in Y; Leg A outer face "
            "at Z=0 (+X), Leg B outer face at X=0 (+Z)"
        ),
    },
}


def _require_positive_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return fval


def _distribute_centers(
    span_lo: float,
    span_hi: float,
    count: int,
    *,
    r_foot: float,
    min_lo: float,
    min_hi: float,
    pref_lo: float,
    pref_hi: float,
    min_gap: float,
    pref_pitch: float,
    label: str,
) -> list[float]:
    """Place ``count`` hole centers cleanly inside ``[span_lo, span_hi]``.

    Enforces hard clearances (``min_lo``, ``min_hi``, ``min_gap``) with
    ``ValueError`` on collision, and biases toward preferred structural
    margins (``pref_lo``, ``pref_hi``, ``pref_pitch``) when room permits.
    """
    c_min_hard = span_lo + min_lo + r_foot
    c_max_hard = span_hi - min_hi - r_foot

    if count == 1:
        if c_min_hard > c_max_hard + 1e-9:
            raise ValueError(
                f"{label}: insufficient span ({span_hi - span_lo:.2f} mm) for "
                f"1 hole of footprint diameter {2.0 * r_foot:.2f} mm with "
                f"required clearances ({min_lo:.2f} mm / {min_hi:.2f} mm)"
            )
        c_lo = min(c_max_hard, max(c_min_hard, span_lo + pref_lo + r_foot))
        c_hi = max(c_min_hard, min(c_max_hard, span_hi - pref_hi - r_foot))
        if c_lo <= c_hi:
            return [0.5 * (c_lo + c_hi)]
        return [0.5 * (c_min_hard + c_max_hard)]

    min_pitch = 2.0 * r_foot + min_gap
    min_center_span = (count - 1) * min_pitch
    avail_hard = c_max_hard - c_min_hard
    if avail_hard < min_center_span - 1e-9:
        raise ValueError(
            f"{label}: insufficient span ({span_hi - span_lo:.2f} mm) for "
            f"{count} holes of footprint diameter {2.0 * r_foot:.2f} mm "
            f"(need >= {min_center_span + 2.0 * r_foot + min_lo + min_hi:.2f} mm)"
        )

    c_lo_pref = min(c_max_hard, max(c_min_hard, span_lo + pref_lo + r_foot))
    c_hi_pref = max(c_min_hard, min(c_max_hard, span_hi - pref_hi - r_foot))
    target_span = (count - 1) * max(min_pitch, pref_pitch)

    if c_hi_pref - c_lo_pref >= target_span:
        lo_use, hi_use = c_lo_pref, c_hi_pref
    else:
        # Center the desired span inside the hard bounds, clamping to hard limits.
        mid = 0.5 * (c_min_hard + c_max_hard)
        half_span = 0.5 * min(avail_hard, target_span)
        lo_use = max(c_min_hard, mid - half_span)
        hi_use = min(c_max_hard, mid + half_span)
        # Re-balance if one side hit a hard limit before reaching full span.
        if hi_use - lo_use < min(avail_hard, target_span) - 1e-9:
            rem = min(avail_hard, target_span) - (hi_use - lo_use)
            lo_use = max(c_min_hard, lo_use - rem)
            hi_use = min(c_max_hard, hi_use + rem)

    step = (hi_use - lo_use) / (count - 1)
    return [lo_use + i * step for i in range(count)]


class MountingBracket:
    """Parametric L-shaped mounting bracket with gusset ribs and bolt holes.

    Parameters
    ----------
    leg_a:
        Horizontal leg length along ``+X`` from the outer corner in mm
        (default ``40.0``).
    leg_b:
        Vertical leg length along ``+Z`` from the outer corner in mm
        (default ``40.0``).
    width:
        Bracket width along ``Y`` in mm, centered at ``Y = 0`` (default ``30.0``).
    thickness:
        Plate thickness of both legs in mm (``>= 2.0``; default ``5.0``).
    gusset_style:
        Rib reinforcement style: ``"side_ribs"`` (twin outer ribs flush with
        ``±Y``), ``"center_rib"`` (single rib at ``Y = 0``, requiring even
        ``holes_per_leg``), or ``"none"`` (plain L-bracket with generous inner
        corner fillet). Default ``"side_ribs"``.
    bolt_size:
        ISO metric fastener size: ``"M3"``, ``"M4"``, or ``"M5"`` (default
        ``"M4"``). Nominal clearance and socket-head dimensions are derived
        from :data:`~vibe_cading.mechanical.screws.constants.METRIC_SIZES`.
    holes_per_leg:
        Number of mounting holes on each leg (``>= 1``; default ``2``).
    slotted:
        When ``True``, cuts adjustable oblong slots along each leg's axis using
        :class:`~vibe_cading.mechanical.holes.SlottedHole` (takes precedence
        over ``counterbore``). Default ``False``.
    counterbore:
        When ``True`` and ``slotted=False``, recesses each fastener head on the
        inner face of each leg using
        :class:`~vibe_cading.mechanical.holes.CounterboreHole` (capped to keep
        a safe structural bearing floor under the bolt head). Default ``False``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        leg_a: float = 40.0,
        leg_b: float = 40.0,
        width: float = 30.0,
        thickness: float = 5.0,
        gusset_style: Literal["side_ribs", "center_rib", "none"] = "side_ribs",
        bolt_size: Literal["M3", "M4", "M5"] = "M4",
        holes_per_leg: int = 2,
        slotted: bool = False,
        counterbore: bool = False,
        profile: ProfileSpec = None,
    ) -> None:
        leg_a_f = _require_positive_float("leg_a", leg_a)
        leg_b_f = _require_positive_float("leg_b", leg_b)
        width_f = _require_positive_float("width", width)
        thickness_f = _require_positive_float("thickness", thickness)

        if thickness_f < _MIN_THICKNESS:
            raise ValueError(
                f"thickness must be >= {_MIN_THICKNESS} mm (got {thickness_f})"
            )
        if gusset_style not in _VALID_GUSSET_STYLES:
            raise ValueError(
                f"gusset_style must be one of {_VALID_GUSSET_STYLES} "
                f"(got {gusset_style!r})"
            )
        if bolt_size not in _VALID_BOLT_SIZES:
            raise ValueError(
                f"bolt_size must be one of {_VALID_BOLT_SIZES} "
                f"(got {bolt_size!r})"
            )
        if (
            isinstance(holes_per_leg, bool)
            or not isinstance(holes_per_leg, int)
            or holes_per_leg < 1
        ):
            raise ValueError(
                f"holes_per_leg must be an integer >= 1 (got {holes_per_leg!r})"
            )
        if not isinstance(slotted, bool):
            raise ValueError(f"slotted must be a bool (got {slotted!r})")
        if not isinstance(counterbore, bool):
            raise ValueError(f"counterbore must be a bool (got {counterbore!r})")

        prof = resolve_profile(profile)
        bolt_spec = METRIC_SIZES[bolt_size]
        clearance_dia = float(bolt_spec["clearance"])
        head_dia = float(bolt_spec["socket_head_dia"])
        head_h = float(bolt_spec["socket_head_h"])

        r_bore = clearance_dia / 2.0 + prof.free.radial
        d_bore = 2.0 * r_bore
        use_cbore = counterbore and not slotted
        r_head = head_dia / 2.0 + max(0.0, prof.free.radial)
        r_foot = r_head if use_cbore else r_bore

        cbore_depth = 0.0
        if use_cbore:
            max_cbore_depth = thickness_f - _MIN_CBORE_FLOOR - prof.free.axial
            if max_cbore_depth < _MIN_CBORE_DEPTH - 1e-9:
                raise ValueError(
                    f"thickness={thickness_f:.2f} mm is too thin for a "
                    f"{bolt_size} counterbore with a >= {_MIN_CBORE_FLOOR:.1f} mm "
                    f"bearing floor under profile {prof.name!r} "
                    f"(free.axial={prof.free.axial:.2f} mm)"
                )
            cbore_depth = min(head_h, max_cbore_depth)

        avail_a = leg_a_f - thickness_f
        avail_b = leg_b_f - thickness_f
        if avail_a <= 0.0 or avail_b <= 0.0:
            raise ValueError(
                f"leg_a ({leg_a_f}) and leg_b ({leg_b_f}) must exceed "
                f"thickness ({thickness_f})"
            )

        # Inner corner bend fillet — generous (r/t = 0.8) on un-gusseted
        # brackets and r/t = 0.5 on gusseted brackets to relieve the primary
        # L-bend stress concentration.
        if gusset_style == "none":
            r_inner = min(0.8 * thickness_f, 0.25 * min(avail_a, avail_b))
            rib_thickness = 0.0
        else:
            r_inner = min(0.5 * thickness_f, 0.20 * min(avail_a, avail_b))
            rib_thickness = max(2.0, min(thickness_f * 0.6, width_f * 0.12))

        # Flat seating deck on each leg beyond thickness + inner bend fillet.
        deck_a = leg_a_f - (thickness_f + r_inner)
        deck_b = leg_b_f - (thickness_f + r_inner)
        min_leg_margin = max(1.5, 0.5 * d_bore)

        if slotted:
            min_slot_len = d_bore + 2.0
            min_deck = min_slot_len + 2.0 * min_leg_margin
            if deck_a < min_deck - 1e-9:
                raise ValueError(
                    f"leg_a={leg_a_f:.2f} mm leaves only {deck_a:.2f} mm clear "
                    f"deck (need >= {min_deck:.2f} mm for slotted {bolt_size})"
                )
            if deck_b < min_deck - 1e-9:
                raise ValueError(
                    f"leg_b={leg_b_f:.2f} mm leaves only {deck_b:.2f} mm clear "
                    f"deck (need >= {min_deck:.2f} mm for slotted {bolt_size})"
                )
            target_slot = max(d_bore * 2.2, d_bore + 5.0)
            slot_length_a = min(target_slot, deck_a - 2.0 * min_leg_margin)
            slot_length_b = min(target_slot, deck_b - 2.0 * min_leg_margin)
        else:
            min_deck = 2.0 * r_foot + 2.0 * min_leg_margin
            if deck_a < min_deck - 1e-9:
                raise ValueError(
                    f"leg_a={leg_a_f:.2f} mm leaves only {deck_a:.2f} mm clear "
                    f"deck (need >= {min_deck:.2f} mm for {bolt_size})"
                )
            if deck_b < min_deck - 1e-9:
                raise ValueError(
                    f"leg_b={leg_b_f:.2f} mm leaves only {deck_b:.2f} mm clear "
                    f"deck (need >= {min_deck:.2f} mm for {bolt_size})"
                )
            slot_length_a = 0.0
            slot_length_b = 0.0

        hole_x = thickness_f + r_inner + 0.5 * deck_a
        hole_z = thickness_f + r_inner + 0.5 * deck_b

        # Gusset rib reach along each leg (snapped to 0.2 mm layer grid).
        gusset_reach_a = (
            round((thickness_f + 0.78 * avail_a) / 0.2) * 0.2
            if gusset_style != "none"
            else 0.0
        )
        gusset_reach_b = (
            round((thickness_f + 0.78 * avail_b) / 0.2) * 0.2
            if gusset_style != "none"
            else 0.0
        )

        # Compute collision-free Y coordinates of holes across ``width``.
        min_edge_wall = max(1.2, 0.4 * d_bore)
        # Preferred outer edge clearance keeps bore-to-edge ligament >= 1.15*d_bore.
        pref_outer_margin = max(min_edge_wall, 1.15 * d_bore - (r_foot - r_bore))
        # Always reserve ISO socket-head clearance against gusset ribs and
        # adjacent bolt heads even when counterbore=False or slotted=True.
        head_extra = max(0.0, r_head - r_foot)
        min_rib_margin = _MIN_RIB_CLEARANCE + head_extra
        pref_rib_margin = max(min_rib_margin, _PREF_RIB_CLEARANCE + head_extra)
        min_hole_gap = max(1.5, 0.5 * d_bore, 2.0 * head_extra + 0.5)
        pref_pitch = max(3.0 * d_bore, 2.0 * r_head + 1.0)

        if gusset_style == "center_rib":
            if holes_per_leg % 2 == 1:
                raise ValueError(
                    f"gusset_style='center_rib' with odd holes_per_leg={holes_per_leg} "
                    "would place a center hole at Y=0 colliding with the center rib; "
                    "use an even holes_per_leg or gusset_style='side_ribs'/'none'"
                )
            half_count = holes_per_leg // 2
            span_lo = rib_thickness / 2.0
            span_hi = width_f / 2.0
            # Keep first hole far enough from Y=0 to prefer >= 3*d_bore pitch across rib.
            pref_lo_center = max(
                pref_rib_margin,
                0.5 * pref_pitch - r_foot - span_lo,
            )
            pos_ys = _distribute_centers(
                span_lo,
                span_hi,
                half_count,
                r_foot=r_foot,
                min_lo=min_rib_margin,
                min_hi=min_edge_wall,
                pref_lo=pref_lo_center,
                pref_hi=pref_outer_margin,
                min_gap=min_hole_gap,
                pref_pitch=pref_pitch,
                label="MountingBracket(center_rib)",
            )
            hole_ys = [-y for y in reversed(pos_ys)] + pos_ys
        elif gusset_style == "side_ribs":
            span_lo = -width_f / 2.0 + rib_thickness
            span_hi = width_f / 2.0 - rib_thickness
            # Outer plate edge is at ±width/2 (rib_thickness further out than rib face).
            pref_rib_side = max(
                pref_rib_margin,
                pref_outer_margin - rib_thickness,
            )
            hole_ys = _distribute_centers(
                span_lo,
                span_hi,
                holes_per_leg,
                r_foot=r_foot,
                min_lo=min_rib_margin,
                min_hi=min_rib_margin,
                pref_lo=pref_rib_side,
                pref_hi=pref_rib_side,
                min_gap=min_hole_gap,
                pref_pitch=pref_pitch,
                label="MountingBracket(side_ribs)",
            )
        else:
            hole_ys = _distribute_centers(
                -width_f / 2.0,
                width_f / 2.0,
                holes_per_leg,
                r_foot=r_foot,
                min_lo=min_edge_wall,
                min_hi=min_edge_wall,
                pref_lo=pref_outer_margin,
                pref_hi=pref_outer_margin,
                min_gap=min_hole_gap,
                pref_pitch=pref_pitch,
                label="MountingBracket(none)",
            )

        self.leg_a: float = leg_a_f
        self.leg_b: float = leg_b_f
        self.width: float = width_f
        self.thickness: float = thickness_f
        self.gusset_style: Literal["side_ribs", "center_rib", "none"] = gusset_style
        self.bolt_size: Literal["M3", "M4", "M5"] = bolt_size
        self.holes_per_leg: int = holes_per_leg
        self.slotted: bool = slotted
        self.counterbore: bool = counterbore
        # Snapshot resolved profile so precomputed hole layout and lazy cutters stay locked.
        self._profile: ToleranceProfile = prof

        # Derived kernel-free geometry attributes.
        self.clearance_diameter: float = clearance_dia
        self.head_diameter: float = head_dia
        self.counterbore_depth: float = cbore_depth
        self.inner_fillet_radius: float = r_inner
        self.rib_thickness: float = rib_thickness
        self.gusset_reach_a: float = gusset_reach_a
        self.gusset_reach_b: float = gusset_reach_b
        self.hole_x: float = hole_x
        self.hole_z: float = hole_z
        self.hole_ys: tuple[float, ...] = tuple(hole_ys)
        self.slot_length_a: float = slot_length_a
        self.slot_length_b: float = slot_length_b

        self._solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this bracket instance."""
        return self._profile

    @property
    def solid(self) -> Solid:
        """Lazy-built cached backend-neutral :class:`Solid` (``solid_count == 1``)."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _build_gusset_rib(self, y_center: float) -> Solid:
        """Build one truncated triangular gusset rib centered at ``y_center``."""
        bd = require_build123d("MountingBracket")
        from vibe_cading.geometry import Solid

        t = self.thickness
        embed = min(0.5, t * 0.25)
        avail_min = min(self.leg_a - t, self.leg_b - t)
        rib_tip = min(1.5, max(0.8, 0.1 * avail_min))

        # Plane.XZ has local X = +X, local Y = +Z, normal = -Y.
        pts = [
            (t - embed, t - embed),
            (self.gusset_reach_a, t - embed),
            (self.gusset_reach_a, t + rib_tip),
            (t + rib_tip, self.gusset_reach_b),
            (t - embed, self.gusset_reach_b),
        ]
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=self.rib_thickness / 2.0, both=True)
        rib = Solid.from_native(bp)
        if abs(y_center) > 1e-9:
            rib = rib.translate((0.0, y_center, 0.0))
        return rib

    def _make_hole_cutter(self, slot_length: float) -> Solid:
        """Create one bolt-hole cutter oriented along ``-Z`` from ``Z = 0``."""
        from vibe_cading.mechanical.holes import (
            ClearanceHole,
            CounterboreHole,
            SlottedHole,
        )

        prof = self.tolerance
        if self.slotted:
            return SlottedHole(
                diameter=self.clearance_diameter,
                length=slot_length,
                depth=self.thickness,
                profile=prof,
            ).to_cutter(profile=prof)
        if self.counterbore:
            return CounterboreHole(
                shaft_diameter=self.clearance_diameter,
                shaft_depth=self.thickness,
                head_diameter=self.head_diameter,
                head_depth=self.counterbore_depth,
                head_type="cylinder",
                profile=prof,
            ).to_cutter(profile=prof)
        return ClearanceHole(
            diameter=self.clearance_diameter,
            depth=self.thickness,
            profile=prof,
        ).to_cutter(profile=prof)

    def _build(self) -> Solid:
        """Build the mounting bracket natively in ``build123d``."""
        bd = require_build123d("MountingBracket")
        from vibe_cading.geometry import Solid

        t = self.thickness
        l_pts = [
            (0.0, 0.0),
            (self.leg_a, 0.0),
            (self.leg_a, t),
            (t, t),
            (t, self.leg_b),
            (0.0, self.leg_b),
        ]

        with bd.BuildSketch(bd.Plane.XZ) as l_sk:
            bd.Polygon(*l_pts, align=None)
            inner_verts = [
                v
                for v in l_sk.vertices()
                if abs(v.X - t) < 1e-4 and abs(v.Y - t) < 1e-4
            ]
            if inner_verts and self.inner_fillet_radius > 0.0:
                bd.fillet(inner_verts, radius=self.inner_fillet_radius)

        with bd.BuildPart() as bp:
            bd.extrude(l_sk.sketch, amount=self.width / 2.0, both=True)

            # Subtle tip corner fillets on the four outer free corners of the
            # legs, strictly clear of gussets and holes.
            tip_clear_a = (
                self.leg_a - self.gusset_reach_a
                if self.gusset_style != "none"
                else self.leg_a - t - self.inner_fillet_radius
            )
            tip_clear_b = (
                self.leg_b - self.gusset_reach_b
                if self.gusset_style != "none"
                else self.leg_b - t - self.inner_fillet_radius
            )
            r_tip = min(2.0, 0.12 * self.width, 0.35 * tip_clear_a, 0.35 * tip_clear_b)
            if r_tip >= 0.5:
                half_w = self.width / 2.0
                tip_edges = [
                    e
                    for e in bp.part.edges()
                    if abs(e.bounding_box().min.Y - e.bounding_box().max.Y) < 1e-4
                    and abs(abs(e.bounding_box().min.Y) - half_w) < 1e-4
                    and (
                        # Vertical Z-edges at Leg A tip (X == leg_a, Y == ±width/2)
                        (
                            abs(e.bounding_box().min.X - self.leg_a) < 1e-4
                            and abs(e.bounding_box().max.X - self.leg_a) < 1e-4
                        )
                        or (
                            # Horizontal X-edges at Leg B tip (Z == leg_b, Y == ±width/2)
                            abs(e.bounding_box().min.Z - self.leg_b) < 1e-4
                            and abs(e.bounding_box().max.Z - self.leg_b) < 1e-4
                        )
                    )
                ]
                if tip_edges:
                    bd.fillet(tip_edges, radius=r_tip)

        body = Solid.from_native(bp)

        # Fuse gusset ribs cleanly into the L-body.
        if self.gusset_style == "side_ribs":
            y_off = (self.width - self.rib_thickness) / 2.0
            body = body.union(self._build_gusset_rib(-y_off))
            body = body.union(self._build_gusset_rib(y_off))
        elif self.gusset_style == "center_rib":
            body = body.union(self._build_gusset_rib(0.0))

        # Cut bolt holes on Leg A (inner face Z = thickness, bore along -Z).
        cutter_a = self._make_hole_cutter(self.slot_length_a)
        for hy in self.hole_ys:
            body = body.cut(cutter_a.translate((self.hole_x, hy, t)))

        # Cut bolt holes on Leg B (inner face X = thickness, bore along -X).
        # Rotating the -Z cutter by +90 deg around Y maps -Z -> -X and +X -> -Z
        # so slotted holes elongate along Z (leg B's axis).
        cutter_b = self._make_hole_cutter(self.slot_length_b).rotate("Y", 90.0)
        for hy in self.hole_ys:
            body = body.cut(cutter_b.translate((t, hy, self.hole_z)))

        assert body.solid_count == 1, (
            f"MountingBracket expected 1 solid, got {body.solid_count}"
        )
        return body

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this mounting bracket."""
        prof = self.tolerance
        clr_xy = float(prof.free.radial)
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        side_bed = PlaneFaceSelector(
            point_mm=(r6(0.5 * self.thickness), r6(-0.5 * self.width), r6(0.5 * self.thickness)),
            normal=(0.0, -1.0, 0.0),
            tolerance_mm=0.1,
        )
        upright_bed = PlaneFaceSelector(
            point_mm=(r6(0.5 * self.leg_a), 0.0, 0.0),
            normal=(0.0, 0.0, -1.0),
            tolerance_mm=0.1,
        )
        if self.gusset_style == "none" and not self.slotted:
            ori_candidates: tuple[OrientationCandidate, ...] = (
                OrientationCandidate(
                    up_axis=(0.0, 1.0, 0.0),
                    bed_face=side_bed,
                    strength="must",
                    reason=(
                        "Model is exported upright (+Z); orient laid flat on its "
                        "Y=-width/2 side face before slicing so continuous XY perimeters "
                        "wrap around the 90-degree L-bend for maximum cantilever bending "
                        "strength with zero rib or slot-bridge overhangs."
                    ),
                    rule_ref="dfam-fdm:O1,S1",
                ),
            )
            support_reason = (
                "gusset_style='none' (non-slotted) prints flat on its Y=-width/2 side "
                "face with zero rib or slot-bridge overhangs and continuous XY perimeters "
                "around the L-bend (horizontal fastener bores print cleanly under "
                "inner_outer wall order)."
            )
        else:
            avoid_detail = (
                f"gusset_style={self.gusset_style!r} leaves unsupported horizontal "
                "gusset-rib ceilings in mid-air"
                if self.gusset_style != "none"
                else "slotted=True leaves long unsupported horizontal slot bridge ceilings"
            )
            ori_candidates = (
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    bed_face=upright_bed,
                    strength="must",
                    reason=(
                        "Print upright on Z=0 so "
                        + (
                            f"{self.gusset_style} gusset hypotenuses face upward and "
                            if self.gusset_style != "none"
                            else ""
                        )
                        + "fastener holes/slots print 100% support-free with zero "
                        "horizontal bridge ceilings."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
                OrientationCandidate(
                    up_axis=(0.0, 1.0, 0.0),
                    bed_face=side_bed,
                    strength="avoid",
                    reason=(
                        f"Side-printing on Y=-width/2 fails C2 because {avoid_detail}; "
                        "print upright on Z=0 (or use gusset_style='none' with "
                        "slotted=False for side-printed continuous XY L-bend perimeters)."
                    ),
                    rule_ref="dfam-fdm:O1,OH4",
                ),
            )
            support_reason = (
                f"gusset_style={self.gusset_style!r}, slotted={self.slotted} prints "
                "upright on Z=0 with zero planar overhangs (horizontal Leg B bores "
                "print cleanly under inner_outer wall order)."
            )

        r_bore = self.clearance_diameter / 2.0 + clr_xy
        use_cbore = self.counterbore and not self.slotted
        r_hole_sel = (
            self.head_diameter / 2.0 + max(0.0, clr_xy)
            if use_cbore
            else r_bore
        )
        hole_label_prefix = (
            f"{self.bolt_size} slotted"
            if self.slotted
            else (
                f"{self.bolt_size} counterbored screw"
                if use_cbore
                else f"{self.bolt_size} clearance screw"
            )
        )

        features: list[FeatureIntent] = []
        bolt_constraints = (
            FeatureConstraint(
                rule="extra_perimeters",
                strength="must",
                reason="Extra perimeters around bolt zones resist fastener bearing and clamping crush (ST4).",
            ),
            FeatureConstraint(
                rule="no_supports",
                strength="must",
                reason="Mounting bores/slots print cleanly without slicer supports under inner_outer wall order.",
            ),
            FeatureConstraint(
                rule="precise_wall",
                strength="prefer",
                reason=f"Maintains accurate {self.bolt_size} clearance and bolt-head seating geometry.",
            ),
        )

        for idx, hy in enumerate(self.hole_ys, start=1):
            if self.slotted:
                half_sa = 0.5 * self.slot_length_a
                features.append(
                    FeatureIntent(
                        id=f"leg_a_slot_{idx}",
                        label=f"Leg A {hole_label_prefix} slot #{idx}",
                        kind="mating_slot",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(r6(self.hole_x - half_sa), r6(hy - r_bore), 0.0),
                            max_mm=(r6(self.hole_x + half_sa), r6(hy + r_bore), r6(self.thickness)),
                        ),
                        constraints=bolt_constraints,
                    )
                )
            else:
                features.append(
                    FeatureIntent(
                        id=f"leg_a_screw_hole_{idx}",
                        label=f"Leg A {hole_label_prefix} hole #{idx}",
                        kind="screw_hole",
                        fit_grade="free",
                        selector=CylinderSelector(
                            origin_mm=(r6(self.hole_x), r6(hy), 0.0),
                            axis=(0.0, 0.0, 1.0),
                            radius_mm=r6(r_hole_sel),
                            length_mm=r6(self.thickness),
                        ),
                        constraints=bolt_constraints,
                    )
                )

            if self.slotted:
                half_sb = 0.5 * self.slot_length_b
                features.append(
                    FeatureIntent(
                        id=f"leg_b_slot_{idx}",
                        label=f"Leg B {hole_label_prefix} slot #{idx}",
                        kind="mating_slot",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(0.0, r6(hy - r_bore), r6(self.hole_z - half_sb)),
                            max_mm=(r6(self.thickness), r6(hy + r_bore), r6(self.hole_z + half_sb)),
                        ),
                        constraints=bolt_constraints,
                    )
                )
            else:
                features.append(
                    FeatureIntent(
                        id=f"leg_b_screw_hole_{idx}",
                        label=f"Leg B {hole_label_prefix} hole #{idx}",
                        kind="screw_hole",
                        fit_grade="free",
                        selector=CylinderSelector(
                            origin_mm=(0.0, r6(hy), r6(self.hole_z)),
                            axis=(1.0, 0.0, 0.0),
                            radius_mm=r6(r_hole_sel),
                            length_mm=r6(self.thickness),
                        ),
                        constraints=bolt_constraints,
                    )
                )

        return ManufacturingIntent(
            part=PartIdentity(
                name="mounting_bracket",
                title=(
                    f"L-Shaped Mounting Bracket ({self.leg_a:g}x{self.leg_b:g} mm, "
                    f"{self.bolt_size}, {self.gusset_style})"
                ),
                summary=(
                    f"Monolithic {self.leg_a:g} x {self.leg_b:g} x {self.width:g} mm "
                    f"L-bracket with {self.gusset_style} gussets and {self.holes_per_leg} "
                    f"{self.bolt_size} holes per leg."
                ),
                tags=(
                    "bracket",
                    "l-bracket",
                    "mount",
                    self.bolt_size.lower(),
                    self.gusset_style,
                ),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=1,
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.20,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=45.0,
                load_type="static",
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
                            "ceiling), tough and less prone to bolted-joint creep than PLA "
                            "(use metal washers under bolt heads for sustained clamp load, MAT2)."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT3",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "Low-creep, higher thermal (HDT @ 1.8 MPa 80-90 C -> 65 C MC1 "
                            "ceiling) and UV resistance for warm or outdoor mounting "
                            "(enclosure + fume ventilation required, MAT6)."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT4,MAT6",
                    ),
                ),
                excluded=(
                    MaterialExclusion(
                        family="PLA",
                        strength="avoid",
                        reason=(
                            "Unannealed PLA creeps under sustained bolted clamping preload "
                            "(MAT2) and has a low loaded thermal ceiling (33 C @ 1.8 MPa)."
                        ),
                        rule_ref="material-selection:MAT1,MAT2",
                    ),
                ),
                drying_recommended=True,
            ),
            orientation=OrientationIntent(
                candidates=ori_candidates,
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.8,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.2,
                min_infill_pct=30.0,
                preferred_infill_patterns=("gyroid", "cubic"),
                load_cases=(
                    LoadCase(
                        label="leg_a_cantilever_bending",
                        kind="bending",
                        axis=(1.0, 0.0, 0.0),
                        duty="static",
                        reason=(
                            "Cantilever bending loads horizontal Leg A along its X "
                            "longitudinal fibers (continuous XY filaments in both upright "
                            "and side-printed poses)."
                        ),
                        rule_ref="structural-integrity:ST1",
                    ),
                    LoadCase(
                        label="leg_b_cantilever_bending",
                        kind="bending",
                        axis=(0.0, 0.0, 1.0),
                        duty="static",
                        reason=(
                            "Cantilever bending loads vertical Leg B along its Z "
                            "longitudinal fibers; side-printing on Y=-width/2 rotates "
                            "these fibers strictly into XY (alpha=90 deg)."
                            if (self.gusset_style == "none" and not self.slotted)
                            else (
                                "Cantilever bending loads vertical Leg B along its Z "
                                "longitudinal fibers; accepted structural-integrity:ST12 "
                                "trade-off in upright Z=0 pose (required to avoid "
                                + (
                                    "gusset-rib"
                                    if self.gusset_style != "none"
                                    else "slot-bridge"
                                )
                                + " overhangs), mitigated by "
                                + ("gusset ribs and " if self.gusset_style != "none" else "")
                                + ">=4 wall loops (use gusset_style='none' with slotted=False "
                                "for continuous side-printed XY fibers around both legs)."
                            )
                        ),
                        rule_ref=(
                            "structural-integrity:ST1"
                            if (self.gusset_style == "none" and not self.slotted)
                            else "structural-integrity:ST1,ST12"
                        ),
                    ),
                    LoadCase(
                        label="bolt_clamp_preload",
                        kind="clamp_preload",
                        axis=(0.0, 0.0, 1.0),
                        duty="sustained_clamp",
                        reason=f"{self.bolt_size} fasteners clamp mounting legs flat against mating surfaces.",
                        rule_ref="structural-integrity:ST5",
                    ),
                ),
                reinforced_regions=(
                    ReinforcedRegion(
                        label="leg_a_bolt_zone",
                        selector=BBoxSelector(
                            min_mm=(r6(self.thickness), r6(-0.5 * self.width), 0.0),
                            max_mm=(r6(self.leg_a), r6(0.5 * self.width), r6(self.thickness)),
                        ),
                        requirement=RegionRequirement(min_wall_loops=5),
                        reason="Extra perimeters around Leg A bolt holes resist bearing and crush.",
                        strength="prefer",
                    ),
                    ReinforcedRegion(
                        label="leg_b_bolt_zone",
                        selector=BBoxSelector(
                            min_mm=(0.0, r6(-0.5 * self.width), r6(self.thickness)),
                            max_mm=(r6(self.thickness), r6(0.5 * self.width), r6(self.leg_b)),
                        ),
                        requirement=RegionRequirement(min_wall_loops=5),
                        reason="Extra perimeters around Leg B bolt holes resist bearing and crush.",
                        strength="prefer",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.16, target_mm=0.20, max_mm=0.24),
                support_reason=support_reason,
                seam_policy="rear",
                scarf_seam="forbid",
                wall_order="inner_outer",
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready demo of the mounting bracket."""
        bracket = cls(**kwargs)
        return [(bracket.solid, "MountingBracket", "steelblue")]
