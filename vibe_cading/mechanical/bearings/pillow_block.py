# SPDX-License-Identifier: Apache-2.0

"""Parametric pillow-block and 2-bolt oval flange bearing housings.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``) returning named colored pieces ``"Housing"`` and
``"Bearing"``.

Coordinate system
-----------------
* **Flat mounting bottom** lies on ``Z = 0``, centered in XY around ``(0, 0)``.
* ``mount_style="pillow"`` (UCP-style horizontal-axis pillow block):
  * Shaft axis runs parallel to ``Y`` through ``(0, 0, shaft_height)``.
  * Rear outer-race retention shoulder sits on the ``-Y`` face (clearing both
    the rotating shaft and inner race/shield); the press-fit bearing pocket
    opens toward ``+Y`` so the bearing presses in cleanly to a positive axial
    stop.
  * Two aligned mounting feet on ``±X`` carry oblong
    :class:`~vibe_cading.mechanical.holes.SlottedHole` slots elongated along
    ``X`` for shaft-alignment adjustment.
  * Prints upright on ``Z = 0`` with zero planar ceilings; horizontal bearing
    and shaft bores are an accepted ``OH3`` deviation (circular crowns may sag
    slightly — use light tree support inside larger pockets or lightly ream
    after printing for an exact press fit).
* ``mount_style="flange"`` (UCFL-style 2-bolt oval flange bearing housing):
  * Shaft axis runs along ``+Z`` through ``(0, 0)``.
  * Outer-race retention shoulder sits at the bottom ``Z = 0`` face (clearing
    both the rotating shaft and inner race/shield); the press-fit bearing
    pocket opens upward toward ``+Z`` for support-free printing (zero
    overhangs).
  * Two symmetric rounded bolt ears on ``±X`` carry round
    :class:`~vibe_cading.mechanical.holes.ClearanceHole` mounting bores.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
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
    PostProcessingStep,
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
    from vibe_cading.geometry import Assembly, Solid
    from vibe_cading.mechanical.bearings.bearing import Bearing
    from vibe_cading.protocols import AssemblyPiece

_VALID_BEARING_CODES: tuple[str, ...] = ("608", "625", "MR85", "6000")
_VALID_MOUNT_STYLES: tuple[str, ...] = ("pillow", "flange")
_VALID_BOLT_SIZES: tuple[str, ...] = ("M3", "M4", "M5")

# Minimum solid wall between bearing pocket bottom and Z=0 mounting face (mm).
_MIN_RING_WALL: float = 3.0
# Fixed nominal pocket radial budget used for base_thickness / bolt_pitch layout
# so mounting hole pitch remains strictly profile-invariant across shipped
# profiles even at minimum shaft_height (mm).
_NOMINAL_PRESS_RADIAL_PAD: float = 0.10
# Collar step around the raised UCFL flange boss so the root fillet sits on a
# clean, isolated circle rather than collapsing at flush tangent points (mm).
_FLANGE_BASE_COLLAR: float = 1.2

_VALUE_DOC = {
    "PillowBlockMount.bearing_code": {
        "608": "608-2RS skate bearing (8 x 22 x 7 mm, default)",
        "625": "625-2RS metric bearing (5 x 16 x 5 mm)",
        "MR85": "MR85-2RS miniature bearing (5 x 8 x 2.5 mm)",
        "6000": "6000-2RS deep-groove bearing (10 x 26 x 8 mm)",
    },
    "PillowBlockMount.mount_style": {
        "pillow": (
            "Horizontal-axis UCP pillow block with Y shaft axis at shaft_height "
            "above Z=0 and slotted ±X mounting feet (default)"
        ),
        "flange": (
            "Vertical-axis UCFL 2-bolt oval flange housing on Z=0 with upward "
            "bearing pocket and ±X bolt ears"
        ),
    },
    "PillowBlockMount.bolt_size": {
        "M3": "ISO M3 mounting fastener dimensions from METRIC_SIZES",
        "M4": "ISO M4 mounting fastener dimensions from METRIC_SIZES (default)",
        "M5": "ISO M5 mounting fastener dimensions from METRIC_SIZES",
    },
}

_API_RELATIONS = {
    "PillowBlockMount": {
        "assembly_members": [
            "vibe_cading.mechanical.bearings.bearing.Bearing",
        ],
        "related_classes": [
            "vibe_cading.mechanical.holes.ClearanceHole",
            "vibe_cading.mechanical.holes.SlottedHole",
        ],
        "mating_plane": (
            "Flat mounting base on Z=0 centered in XY; pillow style places "
            "horizontal Y-axis bearing centerline at (0, 0, shaft_height) "
            "with +Y pocket entry; flange style places vertical +Z bearing "
            "axis at (0, 0) with upward +Z pocket entry"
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


def _snap_layer(value: float, layer_h: float = 0.2) -> float:
    return round(value / layer_h) * layer_h


def _make_bearing(bearing_code: str) -> Bearing:
    from .bearing import Bearing

    factories = {
        "608": Bearing.b608,
        "625": Bearing.b625,
        "MR85": Bearing.mr85,
        "6000": Bearing.b6000,
    }
    return factories[bearing_code]()


class PillowBlockMount:
    """Parametric pillow-block or 2-bolt oval flange bearing housing assembly.

    Composes :class:`~vibe_cading.mechanical.bearings.bearing.Bearing`
    (``outer_pocket(fit="press")``) with a coaxial outer-race retention
    shoulder (whose through-bore clears both the rotating shaft and inner
    race/shield) and :class:`~vibe_cading.mechanical.holes.SlottedHole` /
    :class:`~vibe_cading.mechanical.holes.ClearanceHole` mounting fasteners
    sized from :data:`~vibe_cading.mechanical.screws.constants.METRIC_SIZES`.

    Parameters
    ----------
    bearing_code:
        Standard radial bearing preset: ``"608"`` (8×22×7 mm), ``"625"``
        (5×16×5 mm), ``"MR85"`` (5×8×2.5 mm), or ``"6000"`` (10×26×8 mm).
        Default ``"608"``.
    shaft_height:
        Shaft centerline height above the ``Z = 0`` mounting base in mm for
        ``mount_style="pillow"`` (must be finite ``> 0`` for both styles, and
        ``>= bearing_od / 2 + max(0, press.radial) + entry_chamfer + 3.0`` for
        ``"pillow"``). Ignored for geometry when ``mount_style="flange"``.
        Default ``20.0``.
    mount_style:
        Housing style: ``"pillow"`` (horizontal-axis UCP pillow block with
        shaft along ``Y``) or ``"flange"`` (vertical-axis UCFL 2-bolt oval
        flange housing with shaft along ``Z``). Default ``"pillow"``.
    bolt_size:
        ISO metric mounting fastener size: ``"M3"``, ``"M4"``, or ``"M5"``.
        Default ``"M4"``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        bearing_code: Literal["608", "625", "MR85", "6000"] = "608",
        shaft_height: float = 20.0,
        mount_style: Literal["pillow", "flange"] = "pillow",
        bolt_size: Literal["M3", "M4", "M5"] = "M4",
        profile: ProfileSpec = None,
    ) -> None:
        # Allow numeric CLI --params auto-cast (e.g. bearing_code=6000 -> "6000")
        # while still rejecting booleans, floats, and unknown codes.
        if isinstance(bearing_code, int) and not isinstance(bearing_code, bool):
            bearing_code = str(bearing_code)  # type: ignore[assignment]
        if bearing_code not in _VALID_BEARING_CODES:
            raise ValueError(
                f"bearing_code must be one of {_VALID_BEARING_CODES} "
                f"(got {bearing_code!r})"
            )
        if mount_style not in _VALID_MOUNT_STYLES:
            raise ValueError(
                f"mount_style must be one of {_VALID_MOUNT_STYLES} "
                f"(got {mount_style!r})"
            )
        if bolt_size not in _VALID_BOLT_SIZES:
            raise ValueError(
                f"bolt_size must be one of {_VALID_BOLT_SIZES} "
                f"(got {bolt_size!r})"
            )
        shaft_height_f = _require_positive_float("shaft_height", shaft_height)

        prof = resolve_profile(profile)
        bearing = _make_bearing(bearing_code)

        r_id = bearing.inner_diameter / 2.0
        r_od = bearing.outer_diameter / 2.0
        bearing_w = bearing.thickness
        r_pocket = r_od + prof.press.radial
        pocket_depth = bearing_w + prof.press.axial
        if r_pocket <= 0.0 or pocket_depth <= 0.0:
            raise ValueError(
                f"Resolved bearing pocket dimensions must be > 0 "
                f"(r_pocket={r_pocket:.3f}, pocket_depth={pocket_depth:.3f})"
            )

        entry_chamfer = min(0.4, 0.14 * bearing_w)
        min_shaft_height = (
            r_od + max(0.0, prof.press.radial) + entry_chamfer + _MIN_RING_WALL
        )
        if mount_style == "pillow" and shaft_height_f < min_shaft_height - 1e-9:
            raise ValueError(
                f"shaft_height={shaft_height_f:.2f} mm is too low for "
                f"{bearing_code} bearing (OD {bearing.outer_diameter:.1f} mm); "
                f"need >= {min_shaft_height:.2f} mm to preserve >= "
                f"{_MIN_RING_WALL:.1f} mm wall below chamfered pocket mouth"
            )

        # Bearing housing outer boss & outer-race-only retention shoulder.
        # Keep external boss radius and mounting bolt pitch strictly nominal
        # (profile-independent) so CNC and FDM prints share identical drop-in
        # mounting hole patterns, while pocket/bore cutters apply profile fit.
        # The rear/bottom lip through-bore opens cleanly inside the stationary
        # outer race (leaving an outer-race seat of <= 0.65 mm on miniature
        # MR85 and <= 2.0 mm / 30% of radial section on larger presets), so
        # neither the rotating shaft nor the rotating inner race/shield ever
        # rubs against the stationary housing.
        ring_wall = max(3.6, 0.22 * bearing.outer_diameter)
        r_boss = max(r_od + ring_wall, r_pocket + _MIN_RING_WALL)
        radial_section = r_od - r_id
        if radial_section < 3.5:
            lip_thickness = _snap_layer(max(1.6, 0.55 * bearing_w))
            lip_shelf = min(0.65, 0.43 * radial_section)
        else:
            lip_thickness = _snap_layer(max(2.0, 0.28 * bearing_w))
            lip_shelf = min(2.0, 0.30 * radial_section)
        lip_bore_radius = r_od - lip_shelf

        boss_depth = lip_thickness + pocket_depth

        # Fastener layout derived strictly from nominal METRIC_SIZES with a
        # fixed FDM-safe margin allowance so external dimensions and bolt_pitch
        # stay invariant across profiles.
        bolt_spec = METRIC_SIZES[bolt_size]
        bolt_clr = float(bolt_spec["clearance"])
        bolt_head = float(bolt_spec["socket_head_dia"])
        layout_rad_pad = 0.20
        r_bore_nom = bolt_clr / 2.0 + layout_rad_pad
        d_bore_nom = 2.0 * r_bore_nom
        r_head_nom = bolt_head / 2.0 + layout_rad_pad

        # Style-specific derived geometry.
        if mount_style == "pillow":
            target_base_h = _snap_layer(max(4.6, min(6.4, 0.35 * r_boss)))
            # Use fixed _NOMINAL_PRESS_RADIAL_PAD (clamped only if a custom
            # profile exceeds it) plus entry_chamfer so base_thickness and
            # bolt_pitch stay strictly invariant across all shipped profiles
            # AND the entry-chamfer overcut never nicks a wider base deck.
            pocket_r_budget = (
                max(r_od + _NOMINAL_PRESS_RADIAL_PAD, r_pocket) + entry_chamfer
            )
            max_clear_base_h = max(_MIN_RING_WALL, shaft_height_f - pocket_r_budget)
            base_thickness = min(target_base_h, max_clear_base_h)
            dz = shaft_height_f - base_thickness

            min_y_margin = max(2.4, 1.05 * d_bore_nom)
            min_bolt_depth = max(2.0 * r_head_nom + 3.0, d_bore_nom + 2.0 * min_y_margin)
            foot_depth = max(boss_depth, lip_thickness + bearing_w + 0.3, min_bolt_depth)

            x_web_base = r_boss + min(5.0, max(1.5, 0.30 * dz))
            d_tan = math.hypot(x_web_base, dz)
            flank_len = math.sqrt(max(1e-6, d_tan * d_tan - r_boss * r_boss))
            foot_fillet_r = min(2.4, 0.45 * base_thickness, 0.35 * flank_len)

            slot_travel = max(2.0, 0.5 * bolt_clr)
            # SlottedHole keeps overall tip-to-tip length fixed while widening
            # radius by free.radial; add 2*free.radial so center-to-center
            # travel preserves the full nominal slot_travel with radial clearance.
            slot_length = bolt_clr + slot_travel + 2.0 * max(0.0, prof.free.radial)
            half_travel = slot_travel / 2.0
            bolt_x = x_web_base + foot_fillet_r + 1.2 + r_head_nom + half_travel
            end_margin = max(2.5, 1.05 * d_bore_nom, (r_head_nom - r_bore_nom) + 1.5)
            base_half_length = max(
                bolt_x + half_travel + r_bore_nom + end_margin,
                bolt_x + half_travel + r_head_nom + 1.5,
            )
            flange_thickness = 0.0
            ear_radius = 0.0
            housing_height = shaft_height_f + r_boss
        else:
            flange_thickness = _snap_layer(max(3.2, min(5.8, 0.55 * (lip_thickness + bearing_w))))
            # Keep boss visibly proud of flange ears while keeping >= 3.2 mm flange.
            flange_thickness = min(flange_thickness, max(3.0, boss_depth - 0.8))
            ear_radius = max(r_head_nom + 2.0, r_bore_nom + max(2.4, 1.05 * d_bore_nom))
            bolt_x = r_boss + _FLANGE_BASE_COLLAR + 1.2 + r_head_nom
            base_half_length = bolt_x + ear_radius
            base_thickness = flange_thickness
            foot_depth = 2.0 * max(r_boss + _FLANGE_BASE_COLLAR, ear_radius)
            x_web_base = 0.0
            foot_fillet_r = 0.0
            slot_travel = 0.0
            slot_length = 0.0
            housing_height = boss_depth

        self.bearing_code: Literal["608", "625", "MR85", "6000"] = bearing_code
        self.shaft_height: float = shaft_height_f
        self.mount_style: Literal["pillow", "flange"] = mount_style
        self.bolt_size: Literal["M3", "M4", "M5"] = bolt_size
        self._profile: ToleranceProfile = prof
        self._bearing: Bearing = bearing

        # Derived kernel-free geometric dimensions.
        self.pocket_radius: float = r_pocket
        self.pocket_depth: float = pocket_depth
        self.boss_radius: float = r_boss
        self.boss_depth: float = boss_depth
        self.lip_thickness: float = lip_thickness
        self.lip_bore_radius: float = lip_bore_radius
        self.entry_chamfer: float = entry_chamfer
        self.bolt_clearance_diameter: float = bolt_clr
        self.bolt_head_diameter: float = bolt_head
        self.bolt_x: float = bolt_x
        self.bolt_pitch: float = 2.0 * bolt_x
        self.base_length: float = 2.0 * base_half_length
        self.base_depth: float = foot_depth
        self.base_thickness: float = base_thickness
        self.housing_height: float = housing_height
        self.slot_travel: float = slot_travel
        self.slot_length: float = slot_length
        self._x_web_base: float = x_web_base
        self._foot_fillet_r: float = foot_fillet_r
        self._ear_radius: float = ear_radius

        self._housing_solid: Solid | None = None
        self._bearing_solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this mount instance."""
        return self._profile

    @property
    def bearing(self) -> Bearing:
        """Underlying :class:`Bearing` instance composed into this assembly."""
        return self._bearing

    def _make_pocket_cutter_local(self) -> Solid:
        """Build axial bearing pocket cutter spanning local ``Z ∈ [0, pocket_depth + overcut]``.

        Composes :meth:`Bearing.outer_pocket` (``fit="press"``) with an entry-side
        overcut extension so the terminal seating stop at ``Z = 0`` stays exact
        while the entry mouth breaks cleanly into open air with zero coincident face.
        """
        prof = self._profile
        base = self._bearing.outer_pocket(profile=prof, fit="press")
        # Overlap by half the bearing width so union is strictly contiguous and
        # extends >= 0.5 * W beyond the entry face into free space.
        step = 0.5 * self._bearing.thickness
        return base.union(base.translate((0.0, 0.0, step)))

    def _make_entry_chamfer_local(self) -> Solid:
        """45-degree entry lead-in chamfer cone at local ``Z = pocket_depth``."""
        bd = require_build123d("PillowBlockMount")
        from vibe_cading.geometry import Solid

        c = self.entry_chamfer
        r_p = self.pocket_radius
        z_mouth = self.pocket_depth
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        with bd.BuildPart() as bp:
            with bd.Locations((0.0, 0.0, z_mouth - c)):
                bd.Cone(
                    bottom_radius=r_p,
                    top_radius=r_p + c,
                    height=c,
                    align=align,
                )
            with bd.Locations((0.0, 0.0, z_mouth)):
                bd.Cylinder(radius=r_p + c, height=1.0, align=align)
        return Solid.from_native(bp)

    def _make_lip_bore_cutter_local(self) -> Solid:
        """Through-bore through the rear/bottom retention lip clearing shaft & inner race.

        Extends past both sides of ``Z ∈ [-lip_thickness, 0]`` into open air
        (rear/bottom exit) and into the bearing pocket void, leaving only the
        stationary outer-race seating shoulder in contact with the bearing.
        """
        bd = require_build123d("PillowBlockMount")
        from vibe_cading.geometry import Solid

        overcut = max(2.0, self.lip_thickness)
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cyl = bd.Pos(0.0, 0.0, -(self.lip_thickness + overcut)) * bd.Cylinder(
            radius=self.lip_bore_radius,
            height=self.lip_thickness + 2.0 * overcut,
            align=align,
        )
        return Solid.from_native(cyl)

    def _build_pillow_parts(self) -> tuple[Solid, Solid]:
        """Build horizontal-axis UCP pillow-block Housing and seated Bearing."""
        bd = require_build123d("PillowBlockMount")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.holes import SlottedHole

        prof = self._profile
        r_boss = self.boss_radius
        z_c = self.shaft_height
        t_base = self.base_thickness
        x_wb = self._x_web_base
        r_f = self._foot_fillet_r
        dz = z_c - t_base

        # Exact upper-right tangent from (x_wb, t_base) to circle (0, z_c, r_boss).
        d_tan = math.hypot(x_wb, dz)
        theta_t = math.atan2(-dz, x_wb) + math.acos(r_boss / d_tan)
        tx = r_boss * math.cos(theta_t)
        tz = z_c + r_boss * math.sin(theta_t)
        x_flare = x_wb + r_f + 1.0

        # Single 2D XZ sketch for the circular boss, tangent pedestal web, and
        # concave-filleted transitions onto the flat base deck Z = base_thickness.
        with bd.BuildSketch(bd.Plane.XZ) as web_sk:
            with bd.BuildLine():
                bd.Line((-x_flare, 0.0), (x_flare, 0.0))
                bd.Line((x_flare, 0.0), (x_flare, t_base))
                bd.Line((x_flare, t_base), (x_wb, t_base))
                bd.Line((x_wb, t_base), (tx, tz))
                bd.ThreePointArc((tx, tz), (0.0, z_c + r_boss), (-tx, tz))
                bd.Line((-tx, tz), (-x_wb, t_base))
                bd.Line((-x_wb, t_base), (-x_flare, t_base))
                bd.Line((-x_flare, t_base), (-x_flare, 0.0))
            bd.make_face()
            if r_f >= 0.4:
                concave_verts = [
                    v
                    for v in web_sk.vertices()
                    if abs(abs(v.X) - x_wb) < 1e-4 and abs(v.Y - t_base) < 1e-4
                ]
                if concave_verts:
                    bd.fillet(concave_verts, radius=r_f)

        with bd.BuildPart() as web_bp:
            bd.extrude(web_sk.sketch, amount=self.boss_depth / 2.0, both=True)
        web_solid = Solid.from_native(web_bp)

        # Flat-bottomed base mounting plate with softly rounded outer corners.
        corner_r = min(2.5, 0.25 * self.base_depth)
        base_plate = rounded_box_b123d(
            width=self.base_length,
            depth=self.base_depth,
            height=t_base,
            corner_r=corner_r,
            center=(0.0, 0.0, 0.0),
        )
        housing = base_plate.union(web_solid)

        # Orient axial bearing features from +Z to +Y (rotate -90 deg about X).
        y_back = -self.boss_depth / 2.0
        y_stop = y_back + self.lip_thickness

        pocket_cut = (
            self._make_pocket_cutter_local()
            .rotate("X", -90.0)
            .translate((0.0, y_stop, z_c))
        )
        housing = housing.cut(pocket_cut)

        chamfer_cut = (
            self._make_entry_chamfer_local()
            .rotate("X", -90.0)
            .translate((0.0, y_stop, z_c))
        )
        housing = housing.cut(chamfer_cut)

        # Open rear retention lip inside the stationary outer race so rotating
        # shaft and inner race/shield spin completely free of housing contact.
        lip_bore_cut = (
            self._make_lip_bore_cutter_local()
            .rotate("X", -90.0)
            .translate((0.0, y_stop, z_c))
        )
        housing = housing.cut(lip_bore_cut)

        # Oblong alignment mounting slots on ±X base feet.
        slot_cutter = SlottedHole(
            diameter=self.bolt_clearance_diameter,
            length=self.slot_length,
            depth=t_base,
            profile=prof,
        ).to_cutter(profile=prof)
        for sign in (-1.0, 1.0):
            housing = housing.cut(slot_cutter.translate((sign * self.bolt_x, 0.0, t_base)))

        # Seated bearing flush against the positive stop at Y = y_stop.
        seated_bearing = (
            self._bearing.solid
            .rotate("X", -90.0)
            .translate((0.0, y_stop, z_c))
        )
        return housing, seated_bearing

    def _build_flange_parts(self) -> tuple[Solid, Solid]:
        """Build vertical-axis UCFL 2-bolt oval flange Housing and seated Bearing."""
        bd = require_build123d("PillowBlockMount")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.holes import ClearanceHole

        prof = self._profile
        r_boss = self.boss_radius
        r_center = r_boss + _FLANGE_BASE_COLLAR
        r_ear = self._ear_radius
        x_b = self.bolt_x
        t_flange = self.base_thickness
        h_total = self.housing_height

        # 2D XY convex tangent hull of center circle (0, 0, r_center) and bolt
        # ear circles (±x_b, 0, r_ear). When r_ear >= r_center the outer ear
        # circles dominate the convex hull as a clean stadium (SlotOverall).
        with bd.BuildSketch(bd.Plane.XY) as flg_sk:
            if r_center <= r_ear + 0.05:
                bd.SlotOverall(2.0 * (x_b + r_ear), 2.0 * r_ear)
            else:
                sin_phi = (r_center - r_ear) / x_b
                cos_phi = math.sqrt(max(1e-9, 1.0 - sin_phi * sin_phi))
                cx_t = r_center * sin_phi
                cy_t = r_center * cos_phi
                ex_t = x_b + r_ear * sin_phi
                ey_t = r_ear * cos_phi
                with bd.BuildLine():
                    bd.ThreePointArc((-cx_t, cy_t), (0.0, r_center), (cx_t, cy_t))
                    bd.Line((cx_t, cy_t), (ex_t, ey_t))
                    bd.ThreePointArc((ex_t, ey_t), (x_b + r_ear, 0.0), (ex_t, -ey_t))
                    bd.Line((ex_t, -ey_t), (cx_t, -cy_t))
                    bd.ThreePointArc((cx_t, -cy_t), (0.0, -r_center), (-cx_t, -cy_t))
                    bd.Line((-cx_t, -cy_t), (-ex_t, -ey_t))
                    bd.ThreePointArc((-ex_t, -ey_t), (-x_b - r_ear, 0.0), (-ex_t, ey_t))
                    bd.Line((-ex_t, ey_t), (-cx_t, cy_t))
                bd.make_face()

        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        with bd.BuildPart() as bp:
            bd.extrude(flg_sk.sketch, amount=t_flange)
            bd.Cylinder(radius=r_boss, height=h_total, align=align)
            # Clean 360-deg root fillet on the isolated boss-to-flange circle.
            r_collar_fillet = min(
                0.9,
                0.45 * max(0.0, h_total - t_flange),
                _FLANGE_BASE_COLLAR - 0.15,
            )
            if r_collar_fillet >= 0.35:
                root_edges = [
                    e
                    for e in bp.part.edges()
                    if abs(e.bounding_box().min.Z - t_flange) < 1e-4
                    and abs(e.bounding_box().max.Z - t_flange) < 1e-4
                    and abs(e.bounding_box().max.X - r_boss) < 0.05
                    and abs(e.bounding_box().min.X + r_boss) < 0.05
                ]
                if root_edges:
                    bd.fillet(root_edges, radius=r_collar_fillet)

        housing = Solid.from_native(bp)

        # Bearing pocket opening upward from positive axial stop Z = lip_thickness.
        z_stop = self.lip_thickness

        housing = housing.cut(
            self._make_pocket_cutter_local().translate((0.0, 0.0, z_stop))
        )
        housing = housing.cut(
            self._make_entry_chamfer_local().translate((0.0, 0.0, z_stop))
        )

        # Open bottom retention lip inside the stationary outer race so rotating
        # shaft and inner race/shield spin completely free of housing contact.
        housing = housing.cut(
            self._make_lip_bore_cutter_local().translate((0.0, 0.0, z_stop))
        )

        # Symmetric round clearance bores in ±X flange ears.
        bolt_cutter = ClearanceHole(
            diameter=self.bolt_clearance_diameter,
            depth=t_flange,
            profile=prof,
        ).to_cutter(profile=prof)
        for sign in (-1.0, 1.0):
            housing = housing.cut(bolt_cutter.translate((sign * x_b, 0.0, t_flange)))

        # Seated bearing coaxial with +Z resting flush at Z = z_stop.
        seated_bearing = self._bearing.solid.translate((0.0, 0.0, z_stop))
        return housing, seated_bearing

    def _ensure_built(self) -> None:
        if self._housing_solid is not None and self._bearing_solid is not None:
            return
        if self.mount_style == "pillow":
            housing, bearing = self._build_pillow_parts()
        else:
            housing, bearing = self._build_flange_parts()

        assert housing.solid_count == 1, (
            f"PillowBlockMount Housing expected 1 solid, got {housing.solid_count}"
        )
        assert bearing.solid_count == 1, (
            f"PillowBlockMount Bearing expected 1 solid, got {bearing.solid_count}"
        )
        self._housing_solid = housing
        self._bearing_solid = bearing

    @property
    def housing_solid(self) -> Solid:
        """Monolithic printed bearing housing solid (``solid_count == 1``)."""
        self._ensure_built()
        assert self._housing_solid is not None
        return self._housing_solid

    @property
    def bearing_solid(self) -> Solid:
        """Seated radial ball bearing solid in assembly pose (``solid_count == 1``)."""
        self._ensure_built()
        assert self._bearing_solid is not None
        return self._bearing_solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of ``Housing`` and ``Bearing``."""
        from vibe_cading.geometry import Assembly

        bearing_explode = (
            (0.0, 1.0, 0.0) if self.mount_style == "pillow" else (0.0, 0.0, 1.0)
        )
        asm = Assembly(name="PillowBlockMount")
        asm.add(
            self.housing_solid,
            name="Housing",
            color="steelblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.bearing_solid,
            name="Bearing",
            color="silver",
            explosion_vector=bearing_explode,
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for ``Housing`` and ``Bearing``."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Multi-body compound combining ``Housing`` and ``Bearing`` without fusing them."""
        return self.to_assembly().solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this bearing mount."""
        prof = self.tolerance
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        # Bearing is a COTS hardware-clearance preview body (never 3D-printed).
        bodies = (
            BodySpec(id="housing", name="Housing", role="structural"),
            BodySpec(id="bearing", name="Bearing", role="hardware_clearance"),
        )

        r_bolt = self.bolt_clearance_diameter / 2.0 + float(prof.free.radial)

        if self.mount_style == "pillow":
            y_stop = -0.5 * self.boss_depth + self.lip_thickness
            bearing_seat_sel = CylinderSelector(
                origin_mm=(0.0, r6(y_stop), r6(self.shaft_height)),
                axis=(0.0, 1.0, 0.0),
                radius_mm=r6(self.pocket_radius),
                length_mm=r6(self.pocket_depth),
            )
            bearing_seat_constraints = (
                FeatureConstraint(
                    rule="no_seam",
                    strength="must",
                    reason="Z-seam bumps inside the press-fit bearing bore distort outer-race seating.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="must",
                    reason=f"Accurate press-fit diameter secures the {self.bearing_code} outer race without cracking.",
                ),
                FeatureConstraint(
                    rule="extra_perimeters",
                    strength="must",
                    reason="High hoop wall loop count resists press-fit radial expansion stress (ST7).",
                ),
            )
            half_slot = 0.5 * self.slot_length
            bolt_features = [
                FeatureIntent(
                    id=f"mount_bolt_{side_id}",
                    label=f"Slotted {self.bolt_size} base mounting foot ({side_id})",
                    kind="screw_hole",
                    fit_grade="free",
                    selector=BBoxSelector(
                        min_mm=(
                            r6(sign * self.bolt_x - half_slot),
                            r6(-r_bolt),
                            0.0,
                        ),
                        max_mm=(
                            r6(sign * self.bolt_x + half_slot),
                            r6(r_bolt),
                            r6(self.base_thickness),
                        ),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="extra_perimeters",
                            strength="must",
                            reason=f"Reinforces {self.bolt_size} mounting foot slots against bolt clamping crush.",
                        ),
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Vertical Z-axis base slots print cleanly support-free on Z=0.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Maintains accurate alignment-slot width for shaft positioning.",
                        ),
                    ),
                )
                for side_id, sign in (("neg_x", -1.0), ("pos_x", 1.0))
            ]
            load_cases = (
                LoadCase(
                    label="bearing_radial_load",
                    kind="compression",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason="Transfers radial rotating-shaft loads through the pillow pedestal into the Z=0 base.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="bearing_press_fit_hoop",
                    kind="clamp_preload",
                    axis=(1.0, 0.0, 0.0),
                    duty="sustained_clamp",
                    reason=f"Housing ring sustains continuous press-fit hoop tension around {self.bearing_code} outer race.",
                    rule_ref="structural-integrity:ST7",
                ),
            )
            ori_reason = (
                "Assembled 2-body reference pose includes the non-printed 'Bearing' "
                "hardware_clearance preview and cannot print as-exported; exclude "
                "'Bearing' before slicing and print 'Housing' upright on its flat "
                "Z=0 mounting base (tangent pedestal webs have zero planar ceilings; "
                "the horizontal circular bearing bore is an accepted OH3 feature)."
            )
            cooling_note = (
                "Exclude the non-printed 'Bearing' hardware_clearance preview body "
                "before slicing; print 'Housing' upright on Z=0 with inner_outer wall "
                "order (zero planar ceilings; horizontal circular bearing bore is an "
                "accepted OH3 feature — lightly ream or add optional manual tree "
                "support only on large bores if needed)."
            )
        else:
            bearing_seat_sel = CylinderSelector(
                origin_mm=(0.0, 0.0, r6(self.lip_thickness)),
                axis=(0.0, 0.0, 1.0),
                radius_mm=r6(self.pocket_radius),
                length_mm=r6(self.pocket_depth),
            )
            bearing_seat_constraints = (
                FeatureConstraint(
                    rule="no_seam",
                    strength="must",
                    reason="Z-seam bumps inside the press-fit bearing bore distort outer-race seating.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="must",
                    reason=f"Concentric XY wall placement secures {self.bearing_code} outer race with exact press fit.",
                ),
                FeatureConstraint(
                    rule="extra_perimeters",
                    strength="must",
                    reason="High hoop wall loop count resists press-fit radial expansion stress (ST7).",
                ),
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Upward-opening vertical bearing pocket prints 100% support-free on Z=0.",
                ),
            )
            bolt_features = [
                FeatureIntent(
                    id=f"mount_bolt_{side_id}",
                    label=f"Flange ear {self.bolt_size} mounting hole ({side_id})",
                    kind="screw_hole",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(r6(sign * self.bolt_x), 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=r6(r_bolt),
                        length_mm=r6(self.base_thickness),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="extra_perimeters",
                            strength="must",
                            reason=f"Reinforces {self.bolt_size} flange bolt ears against clamp preload.",
                        ),
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Vertical flange ear bores print 100% support-free on Z=0.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Maintains accurate drop-in flange bolt pitch.",
                        ),
                    ),
                )
                for side_id, sign in (("neg_x", -1.0), ("pos_x", 1.0))
            ]
            load_cases = (
                LoadCase(
                    label="bearing_radial_load",
                    kind="shear",
                    axis=(1.0, 0.0, 0.0),
                    duty="cyclic",
                    reason="Transfers radial rotating-shaft loads in XY into the two +/-X flange bolt ears.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="bearing_press_fit_hoop",
                    kind="clamp_preload",
                    axis=(1.0, 0.0, 0.0),
                    duty="sustained_clamp",
                    reason=f"Flange boss sustains continuous press-fit hoop tension around {self.bearing_code} outer race.",
                    rule_ref="structural-integrity:ST7",
                ),
            )
            ori_reason = (
                "Assembled 2-body reference pose includes the non-printed 'Bearing' "
                "hardware_clearance preview hovering at Z=lip_thickness and cannot "
                "print as-exported; exclude 'Bearing' before slicing and print "
                "'Housing' upright on its flat Z=0 flange face so the vertical +Z "
                "press-fit bearing bore lies strictly in XY (O2) with 0.0 mm^2 overhangs."
            )
            cooling_note = (
                "Exclude the non-printed 'Bearing' hardware_clearance preview body "
                "before slicing; print 'Housing' upright on Z=0 for 100% support-free "
                "printing (0.0 mm^2 overhangs on bearing pocket, lip bore, and flange ears)."
            )

        features: list[FeatureIntent] = [
            FeatureIntent(
                id="bearing_press_fit_seat",
                label=f"{self.bearing_code} bearing press-fit housing seat",
                kind="bearing_seat",
                fit_grade="press",
                selector=bearing_seat_sel,
                constraints=bearing_seat_constraints,
            ),
            *bolt_features,
        ]

        return ManufacturingIntent(
            part=PartIdentity(
                name=f"pillow_block_mount_{self.bearing_code.lower()}_{self.mount_style}",
                title=f"Bearing Mount ({self.bearing_code}, {self.mount_style}, {self.bolt_size})",
                summary=(
                    f"Two-body bearing housing assembly ({self.mount_style} style for "
                    f"{self.bearing_code} radial bearing with {self.bolt_size} mounts; "
                    "Bearing is a non-printed hardware clearance preview)."
                ),
                tags=(
                    "bearing",
                    "pillow-block",
                    self.mount_style,
                    self.bearing_code.lower(),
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
                layer_height_mm=0.20,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=45.0,
                load_type="cyclic",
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
                            "ceiling) that resists hoop-stress creep around press-fit steel "
                            "bearings better than PLA and tolerates vibration."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT3",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "High-HDT (80-90 C @ 1.8 MPa -> 65 C MC1 ceiling), low-creep "
                            "choice for warm drivetrains or outdoor bearing mounts "
                            "(enclosure + fume ventilation required, MAT6)."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT6",
                    ),
                ),
                excluded=(
                    MaterialExclusion(
                        family="PLA",
                        strength="avoid",
                        reason="Standard PLA gradually creeps and loses retention under sustained press-fit bearing hoop preload (MAT2).",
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
                        reason=ori_reason,
                        rule_ref="dfam-fdm:O1,O2,O3",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.8,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.2,
                min_infill_pct=35.0,
                preferred_infill_patterns=("gyroid", "cubic"),
                load_cases=load_cases,
                reinforced_regions=(
                    ReinforcedRegion(
                        label="printed_housing_structure",
                        selector=BodySelector("Housing"),
                        requirement=RegionRequirement(
                            min_wall_loops=4,
                            min_infill_pct=35.0,
                        ),
                        reason="Printed Housing carries bearing press-fit hoop stress and radial shaft loads.",
                        strength="must",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.20, max_mm=0.20),
                include_supports=False,
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=cooling_note,
            ),
            post_processing=(
                PostProcessingStep(
                    kind="other",
                    description=(
                        f"Exclude the non-printed 'Bearing' hardware_clearance preview body "
                        f"when slicing; press-fit a real {self.bearing_code} radial ball bearing "
                        "into the printed Housing pocket until seated against the outer-race shoulder."
                    ),
                    selector=BodySelector("Housing"),
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.bearings.pillow_block.PillowBlockMount",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready pillow-block bearing mount assembly demo."""
        mount = cls(**kwargs)
        return mount.assembly_pieces()
