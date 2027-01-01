# SPDX-License-Identifier: Apache-2.0

"""Parametric two-piece electronics enclosure (native ``build123d``).

Implements :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()`` and
``.assembly_pieces()``) using lazy ``build123d`` imports and backend-neutral
:class:`~vibe_cading.geometry.Solid` geometry.

Coordinate system
-----------------
* Centered in X and Y around ``(0, 0)``: exterior spans
  ``X ∈ [-length / 2, +length / 2]`` and ``Y ∈ [-width / 2, +width / 2]``.
* ``Z = 0``: flat exterior bottom face of the box base (print-bed plane).
* ``Z = height``: flat exterior top face of the seated lid.
* ``lid_style="sliding"`` slides open along ``+X`` and stops against the
  45-degree beveled groove on ``-X``.
* Side-wall ventilation grilles (``"hex"`` / ``"slots"``) are cut through the
  two long side walls (``±Y``), orthogonal to the ``±X`` snap-fit latches and
  sliding-lid entry.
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
    PlaneFaceSelector,
    PostProcessingStep,
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    ServiceEnvironment,
    StructuralIntent,
)
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical._intent_helpers import (
    bbox_tuple,
    fdm_slicing_hints,
    functional_material_intent,
    r6,
    tolerance_contract_from_profile,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

if TYPE_CHECKING:
    pass

_VALID_LID_STYLES: tuple[str, ...] = ("snap_fit", "screw_m3", "sliding")
_VALID_VENTILATIONS: tuple[str, ...] = ("none", "hex", "slots")

_VALUE_DOC = {
    "ElectronicsEnclosure.lid_style": {
        "snap_fit": "Tool-free lid retained by opposing CantileverSnapFit hooks on +/-X walls",
        "screw_m3": "Four corner M3 HeatSetInsert bosses in base with counterbored lid screws",
        "sliding": "45-degree printable tongue-and-groove slide-in lid opening along +X",
    },
    "ElectronicsEnclosure.ventilation": {
        "none": "Solid enclosure walls with no ventilation cutouts",
        "hex": "Hexagonal ventilation grilles on both +/-Y long side walls",
        "slots": "Vertical slotted ventilation grilles on both +/-Y long side walls",
    },
}

_API_RELATIONS = {
    "ElectronicsEnclosure": {
        "assembly_members": [],
        "related_classes": [
            "PcbStandoffs",
            "HexVentilationGrille",
            "SlottedVentilationGrille",
            "CantileverSnapFit",
            "HeatSetInsert",
            "CounterboreHole",
            "Keyhole",
        ],
        "mating_plane": (
            "Centered in XY; base bed face at Z=0; seated lid top at Z=height "
            "(mating split at Z=height-lid_thickness; sliding lid opens along +X)"
        ),
    },
}

# Fixed hardware & DfAM constants (all nominal mm, tolerance applied via profile).
_CORNER_BOSS_RADIUS: float = 4.2        # Ø8.4 mm boss around Ø4.4 mm Voron M3 insert (>= 2.0 mm radial wall)
_M3_SHAFT_CLEARANCE: float = 3.2        # ISO M3 clearance bore nominal
_M3_HEAD_DIAMETER: float = 5.6          # M3 socket/pan head counterbore nominal
_M3_HEAD_DEPTH: float = 2.4             # Leaves >= 1.75 mm bearing floor under lid_thickness=4.4 after axial tol
_SNAP_BEAM_THICKNESS: float = 1.35      # 3 x 0.45 mm extrusion width
_SNAP_INSERTION_ANGLE: float = 30.0
_SNAP_RETENTION_ANGLE: float = 45.0     # Support-free both on upside-down lid & upright base
_SNAP_EPS_ALLOW: float = 0.015          # Conservative PLA elastic strain ceiling
_SNAP_TARGET_SF: float = 2.0            # Minimum bending strain safety factor across all valid heights
_STANDOFF_OD: float = 5.6               # >= 1.45 mm radial wall around toleranced M3 pilot bore (SC4)
_STANDOFF_HOLE_DIA: float = 2.4
_KEYHOLE_HEAD_DIA: float = 7.0
_KEYHOLE_SHAFT_DIA: float = 3.8
_KEYHOLE_SLOT_LENGTH: float = 6.0
_BOOLEAN_OVERLAP: float = 0.25          # Overlap into host walls/floors for clean OCCT unions


def _validate_positive_float(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return fval


class ElectronicsEnclosure:
    """Parametric two-piece 3D-printable electronics enclosure (base + lid).

    Composes existing ``vibe_cading`` hardware primitives —
    :class:`~vibe_cading.mechanical.enclosures.pcb_standoff.PcbStandoffs`,
    :class:`~vibe_cading.mechanical.enclosures.ventilation.HexVentilationGrille`,
    :class:`~vibe_cading.mechanical.enclosures.ventilation.SlottedVentilationGrille`,
    :class:`~vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit`,
    :class:`~vibe_cading.mechanical.inserts.HeatSetInsert`,
    :class:`~vibe_cading.mechanical.holes.CounterboreHole`, and
    :class:`~vibe_cading.mechanical.holes.Keyhole` — with all clearances driven
    by :class:`~vibe_cading.print_settings.ToleranceProfile`.

    Parameters
    ----------
    length:
        Exterior X dimension in mm (default ``90.0``).
    width:
        Exterior Y dimension in mm (default ``60.0``).
    height:
        Total assembled exterior Z height in mm (default ``35.0``).
    wall_thickness:
        Nominal wall and floor thickness in mm (``>= 1.2``; default ``2.4``).
    lid_style:
        Lid retention mechanism: ``"snap_fit"`` (opposing cantilever snap hooks),
        ``"screw_m3"`` (4 corner M3 heat-set inserts + counterbored lid), or
        ``"sliding"`` (45-degree printable tongue-and-groove slide-in lid).
    ventilation:
        Side-wall airflow cutout pattern on ``±Y`` walls: ``"none"``, ``"hex"``,
        or ``"slots"`` (default ``"slots"``).
    pcb_mount:
        When ``True`` (default), add 4 symmetric internal PCB standoffs on the
        base floor, positioned clear of walls and corner bosses.
    keyhole_mounts:
        When ``True``, cut 2 wall-mounting keyhole slots through the base bottom
        wall (default ``False``).
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        length: float = 90.0,
        width: float = 60.0,
        height: float = 35.0,
        wall_thickness: float = 2.4,
        lid_style: Literal["snap_fit", "screw_m3", "sliding"] = "snap_fit",
        ventilation: Literal["none", "hex", "slots"] = "slots",
        pcb_mount: bool = True,
        keyhole_mounts: bool = False,
        profile: ProfileSpec = None,
    ) -> None:
        self.length: float = _validate_positive_float(length, "length")
        self.width: float = _validate_positive_float(width, "width")
        self.height: float = _validate_positive_float(height, "height")
        self.wall_thickness: float = _validate_positive_float(wall_thickness, "wall_thickness")

        if lid_style not in _VALID_LID_STYLES:
            raise ValueError(
                f"lid_style must be one of {_VALID_LID_STYLES!r} (got {lid_style!r})"
            )
        if ventilation not in _VALID_VENTILATIONS:
            raise ValueError(
                f"ventilation must be one of {_VALID_VENTILATIONS!r} (got {ventilation!r})"
            )
        if not isinstance(pcb_mount, bool):
            raise ValueError(f"pcb_mount must be a bool (got {pcb_mount!r})")
        if not isinstance(keyhole_mounts, bool):
            raise ValueError(f"keyhole_mounts must be a bool (got {keyhole_mounts!r})")

        if self.wall_thickness < 1.2:
            raise ValueError(
                f"wall_thickness must be >= 1.2 mm for printable enclosure walls "
                f"(got {self.wall_thickness})"
            )

        prof = resolve_profile(profile)
        self.lid_style: Literal["snap_fit", "screw_m3", "sliding"] = lid_style
        self.ventilation: Literal["none", "hex", "slots"] = ventilation
        self.pcb_mount: bool = pcb_mount
        self.keyhole_mounts: bool = keyhole_mounts
        self._profile: ProfileSpec = profile
        self._resolved_profile: ToleranceProfile = prof

        # Pure-math derived dimensions (zero CAD kernel imports at init).
        self.inner_hx: float = self.length / 2.0 - self.wall_thickness
        self.inner_hy: float = self.width / 2.0 - self.wall_thickness
        if self.inner_hx <= 6.0 or self.inner_hy <= 6.0:
            raise ValueError(
                f"Enclosure interior too small for wall_thickness={self.wall_thickness}: "
                f"length={self.length}, width={self.width} yield inner cavity "
                f"{2.0 * self.inner_hx:.2f} x {2.0 * self.inner_hy:.2f} mm (need > 12 mm each)"
            )

        self.corner_r: float = min(
            3.5,
            0.12 * min(self.length, self.width),
            self.wall_thickness + 1.1,
        )
        self.inner_r: float = max(0.5, self.corner_r - self.wall_thickness)
        self.floor_z: float = self.wall_thickness

        clr_xy = prof.free.radial
        clr_z = prof.free.axial

        # Mode-specific vertical split and retention geometry.
        if self.lid_style == "screw_m3":
            self.lid_thickness: float = max(self.wall_thickness, 4.4)
            self.lid_z0: float = self.height - self.lid_thickness
            self.base_top_z: float = self.lid_z0 - clr_z
            self._corner_offset: float = max(self.wall_thickness + 3.8, self.corner_r + 2.2)
            self._boss_x: float = self.length / 2.0 - self._corner_offset
            self._boss_y: float = self.width / 2.0 - self._corner_offset
            if self._boss_x - _CORNER_BOSS_RADIUS < 2.0 or self._boss_y - _CORNER_BOSS_RADIUS < 2.0:
                raise ValueError(
                    f"Enclosure {self.length}x{self.width} mm is too small for 4 M3 corner bosses "
                    f"(boss centers at +/-{self._boss_x:.2f}, +/-{self._boss_y:.2f})"
                )
            if self.base_top_z < self.floor_z + 6.5:
                raise ValueError(
                    f"height={self.height} mm is too short for lid_style='screw_m3' M3 heat-set "
                    f"inserts (need base_top_z >= floor_z + 6.5 = {self.floor_z + 6.5:.2f} mm, "
                    f"got {self.base_top_z:.2f} mm)"
                )
            self._vent_top_ref_z: float = self.base_top_z
            self._vent_x_margin: float = self._corner_offset + _CORNER_BOSS_RADIUS + 3.0
        elif self.lid_style == "snap_fit":
            self.lid_thickness = max(self.wall_thickness, 2.4)
            self.lid_z0 = self.height - self.lid_thickness
            self.base_top_z = self.lid_z0 - clr_z
            internal_h = self.base_top_z - self.floor_z
            if self.inner_hx < 10.0 or self.inner_hy < 8.0:
                raise ValueError(
                    f"Enclosure {self.length}x{self.width} mm is too small for lid_style='snap_fit'"
                )
            # Size cantilever beam length and hook deflection so peak bending strain
            # satisfies eps_max = 1.5*t*y/L^2 <= _SNAP_EPS_ALLOW / _SNAP_TARGET_SF (SF >= 2.0)
            # across every accepted height, compensating for Z-layer bending on the flat-printed lid.
            snap_len = min(18.0, internal_h - 4.0)
            eps_design = _SNAP_EPS_ALLOW / _SNAP_TARGET_SF
            min_hook_for_retention = clr_xy + 0.40
            max_hook_by_strain = (
                (eps_design * snap_len * snap_len) / (1.5 * _SNAP_BEAM_THICKNESS)
                if snap_len > 0.0
                else 0.0
            )
            if snap_len < 10.0 or max_hook_by_strain < min_hook_for_retention:
                min_len_req = math.sqrt(
                    (1.5 * _SNAP_BEAM_THICKNESS * min_hook_for_retention) / eps_design
                )
                min_h_req = self.floor_z + self.lid_thickness + clr_z + min_len_req + 4.0
                raise ValueError(
                    f"height={self.height} mm is too short for lid_style='snap_fit' within "
                    f"PLA bending strain SF >= {_SNAP_TARGET_SF:.1f} "
                    f"(need height >= {min_h_req:.1f} mm)"
                )
            self._snap_length: float = snap_len
            self._snap_hook_depth: float = min(0.85, max_hook_by_strain)
            self._snap_width: float = min(14.0, max(6.0, 2.0 * self.inner_hy * 0.26))
            self._snap_h_insertion: float = (
                self._snap_hook_depth / math.tan(math.radians(_SNAP_INSERTION_ANGLE))
            )
            if self._snap_length + self._snap_h_insertion + 1.5 > internal_h:
                raise ValueError(
                    f"height={self.height} mm cannot fit snap-fit cantilever hooks "
                    f"(need internal height >= {self._snap_length + self._snap_h_insertion + 1.5:.2f} mm)"
                )
            self._vent_top_ref_z = self.base_top_z
            self._vent_x_margin = self.wall_thickness + self.corner_r + 5.0
        else:  # sliding
            # >= 2.8 mm lid allows 0.85 mm toe + 1.0 mm 45-deg bevel + >= 0.95 mm top land
            # so both base rail lip and lid bevel clear the 0.80 mm FDM c3 floor gate.
            self.lid_thickness = max(self.wall_thickness, 2.8)
            self.lid_z0 = self.height - self.lid_thickness
            self.base_top_z = self.height
            self._groove_floor_z: float = self.lid_z0 - clr_z
            self._slide_toe_h: float = 0.85
            self._slide_bevel_d: float = min(
                1.0, max(0.75, (self.lid_thickness - self._slide_toe_h - 0.85))
            )
            # Margin from exterior wall so the open +X rail slot exits cleanly
            # through the flat +X wall face without clipping corner fillets.
            self._rail_outer_margin: float = max(self.wall_thickness, self.corner_r + 0.8)
            self._y_groove_wide: float = self.width / 2.0 - self._rail_outer_margin
            self._y_groove_narrow: float = self._y_groove_wide - self._slide_bevel_d
            self._y_shelf: float = self._y_groove_narrow - 1.0
            self._x_groove_wide: float = self.length / 2.0 - self._rail_outer_margin
            self._x_groove_narrow: float = self._x_groove_wide - self._slide_bevel_d
            self._x_shelf: float = self._x_groove_narrow - 1.0
            self._ledge_in: float = self.inner_hy - self._y_shelf
            # Vertical shelf edge height >= 0.85 mm prevents a knife-edge at the
            # groove floor inner corner and satisfies FDM c3 floor >= 0.80 mm.
            self._shelf_lip_h: float = 0.85
            # Scale loft height by 1.45 (> sqrt(2)) so even the diagonal (-X, +/-Y)
            # inner corners stay <= 44.3 deg (100% support-free FDM overhang).
            self._ramp_h: float = math.ceil(self._ledge_in * 1.45 * 10.0) / 10.0
            self._ramp_top_z: float = self._groove_floor_z - self._shelf_lip_h
            self._ramp_bot_z: float = self._ramp_top_z - self._ramp_h
            if self._y_shelf < 5.0 or self._x_shelf < 5.0:
                raise ValueError(
                    f"Enclosure {self.length}x{self.width} mm is too small for sliding lid rails "
                    f"(shelf half-spans x={self._x_shelf:.2f}, y={self._y_shelf:.2f} mm < 5.0 mm)"
                )
            if self._ramp_bot_z < self.floor_z + 4.0:
                raise ValueError(
                    f"height={self.height} mm is too short for lid_style='sliding' 45-deg rail "
                    f"supports (ramp bottom {self._ramp_bot_z:.2f} mm < floor + 4.0 mm)"
                )
            self._vent_top_ref_z = self._ramp_bot_z
            self._vent_x_margin = self._rail_outer_margin + self._slide_bevel_d + 4.0

        # PCB standoff layout (symmetric 4-post rectangle clear of walls & bosses).
        usable_h = self._vent_top_ref_z - self.floor_z
        self._standoff_h: float = min(6.0, max(3.5, usable_h * 0.25))
        standoff_r = _STANDOFF_OD / 2.0
        if self.pcb_mount:
            if self.lid_style == "screw_m3":
                pcb_x = self._boss_x - _CORNER_BOSS_RADIUS - standoff_r - 2.0
                pcb_y = min(self.inner_hy - standoff_r - 3.5, self._boss_y - 2.0)
            else:
                pcb_x = self.inner_hx - standoff_r - 6.0
                pcb_y = self.inner_hy - standoff_r - 5.5
            if pcb_x < standoff_r + 2.5 or pcb_y < standoff_r + 2.5:
                raise ValueError(
                    f"Enclosure {self.length}x{self.width} mm is too small for pcb_mount=True "
                    f"(computed standoff half-pitch x={pcb_x:.2f}, y={pcb_y:.2f} mm)"
                )
            self.pcb_positions: list[tuple[float, float]] = [
                (-pcb_x, -pcb_y),
                (pcb_x, -pcb_y),
                (-pcb_x, pcb_y),
                (pcb_x, pcb_y),
            ]
        else:
            self.pcb_positions = []

        # Keyhole mount layout on bottom floor.
        if self.keyhole_mounts:
            head_r = _KEYHOLE_HEAD_DIA / 2.0 + clr_xy
            kh_half_y = head_r + _KEYHOLE_SLOT_LENGTH / 2.0
            if self.inner_hy < kh_half_y + 2.5:
                raise ValueError(
                    f"Enclosure width={self.width} mm is too narrow for keyhole_mounts=True"
                )
            kh_x = min(self.length * 0.22, self.inner_hx - head_r - 5.0)
            if kh_x < head_r + 3.0:
                raise ValueError(
                    f"Enclosure length={self.length} mm is too short for dual keyhole_mounts=True"
                )
            if self.pcb_mount:
                pcb_y_abs = abs(self.pcb_positions[0][1])
                if pcb_y_abs - standoff_r < kh_half_y + 1.5:
                    raise ValueError(
                        f"Enclosure width={self.width} mm cannot fit both keyhole_mounts=True "
                        "and pcb_mount=True without overlap"
                    )
            if self.lid_style == "screw_m3":
                # Keep keyhole envelope (including screw-head passage) clear of all 4 corner
                # M3 bosses and corner tie-webs on either X or Y with >= 1.5 mm margin.
                boss_clear_x = self._boss_x - _CORNER_BOSS_RADIUS
                boss_clear_y = self._boss_y - _CORNER_BOSS_RADIUS
                if (kh_x + head_r + 1.5 > boss_clear_x) and (kh_half_y + 1.5 > boss_clear_y):
                    raise ValueError(
                        f"Enclosure {self.length}x{self.width} mm cannot fit keyhole_mounts=True "
                        "clear of the four M3 corner bosses"
                    )
            self._keyhole_x: float = kh_x
        else:
            self._keyhole_x = 0.0

        # Side-wall ventilation window bounds (strictly above standoffs & below top lip/ramp).
        if self.ventilation != "none":
            vent_z_min = self.floor_z + (self._standoff_h + 2.0 if self.pcb_mount else 4.0)
            vent_z_max = self._vent_top_ref_z - (2.0 if self.lid_style == "sliding" else 3.5)
            vent_h = vent_z_max - vent_z_min
            vent_x_span = self.length - 2.0 * self._vent_x_margin
            if vent_x_span < 12.0 or vent_h < 6.0:
                raise ValueError(
                    f"Enclosure {self.length}x{self.width}x{self.height} mm leaves insufficient "
                    f"side-wall span for ventilation={self.ventilation!r} "
                    f"(window {vent_x_span:.1f} x {vent_h:.1f} mm; need >= 12.0 x 6.0 mm)"
                )
            self._vent_z_center: float = 0.5 * (vent_z_min + vent_z_max)
            self._vent_h: float = vent_h
            self._vent_x_span: float = vent_x_span
        else:
            self._vent_z_center = 0.0
            self._vent_h = 0.0
            self._vent_x_span = 0.0

        self._base_solid: Solid | None = None
        self._lid_solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` for this enclosure instance."""
        return self._resolved_profile

    @property
    def base_solid(self) -> Solid:
        """Lazy-built monolithic box base solid (``Z = 0`` bed plane)."""
        if self._base_solid is None:
            self._base_solid = self._build_base()
        return self._base_solid

    @property
    def lid_solid(self) -> Solid:
        """Lazy-built monolithic lid solid in seated assembled position."""
        if self._lid_solid is None:
            self._lid_solid = self._build_lid()
        return self._lid_solid

    def lid_print_solid(self) -> Solid:
        """Return the lid oriented flat on ``Z = 0`` for support-free FDM printing.

        * ``snap_fit``: flipped 180° around X so the flat top cosmetic face rests
          on the print bed and the 45°-retention cantilever hooks print upward
          along ``+Z`` (accepted ST12 orientation trade-off: bending strain is
          capped at ``SF >= 2.0`` across all valid heights to compensate for
          FDM inter-layer bending anisotropy).
        * ``screw_m3`` and ``sliding``: translated upright onto ``Z = 0`` so
          counterbores and 45° beveled edges face upward with zero overhangs.
        """
        lid = self.lid_solid
        if self.lid_style == "snap_fit":
            flipped = lid.rotate("X", 180.0, origin=(0.0, 0.0, 0.0))
            bb = flipped.bounding_box()
            return flipped.translate((0.0, 0.0, -bb.zmin))
        bb = lid.bounding_box()
        return lid.translate((0.0, 0.0, -bb.zmin))

    def _make_snap_joint(self):
        from vibe_cading.mechanical.joints.snap_fit import CantileverSnapFit

        return CantileverSnapFit(
            length=self._snap_length,
            width=self._snap_width,
            thickness=_SNAP_BEAM_THICKNESS,
            hook_depth=self._snap_hook_depth,
            insertion_angle=_SNAP_INSERTION_ANGLE,
            retention_angle=_SNAP_RETENTION_ANGLE,
            clearance=self._resolved_profile.free.radial,
        )

    def _snap_male_x0(self) -> float:
        clr_xy = self._resolved_profile.free.radial
        # Seat the deepest catch wall 0.2 mm into the inner wall face so the
        # boolean never sits coplanar with inner_hx while keeping >= 1.0 mm outer wall.
        wall_bite = min(0.2, max(0.0, self.wall_thickness - 1.0))
        return self.inner_hx + wall_bite - (_SNAP_BEAM_THICKNESS + self._snap_hook_depth + clr_xy)

    def _build_base_shell_open_top(self) -> Solid:
        outer = rounded_box_b123d(
            self.length,
            self.width,
            self.base_top_z,
            self.corner_r,
            center=(0.0, 0.0, 0.0),
        )
        cavity = rounded_box_b123d(
            2.0 * self.inner_hx,
            2.0 * self.inner_hy,
            self.base_top_z - self.floor_z + 2.0,
            self.inner_r,
            center=(0.0, 0.0, self.floor_z),
        )
        return outer.cut(cavity)

    def _build_sliding_base_shell(self) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        outer = rounded_box_b123d(
            self.length,
            self.width,
            self.height,
            self.corner_r,
            center=(0.0, 0.0, 0.0),
        )

        # Lower cavity below the <=45-degree underside shelf ramp (exact boundary at _ramp_bot_z
        # so unioning with ramp_cav creates zero horizontal undercut step).
        lower_h = self._ramp_bot_z - self.floor_z
        lower_cav = rounded_box_b123d(
            2.0 * self.inner_hx,
            2.0 * self.inner_hy,
            lower_h,
            self.inner_r,
            center=(0.0, 0.0, self.floor_z),
        )

        # Lofted <=45-degree transition from full lower cavity to narrower upper shelf opening.
        # Both cross-sections share the same +X inner wall (+inner_hx) and 8-edge rounded loop.
        upper_cx = 0.5 * (-self._x_shelf + self.inner_hx)
        upper_lx = self.inner_hx + self._x_shelf
        upper_ly = 2.0 * self._y_shelf
        r_lo = self.inner_r
        r_hi = min(self.inner_r, 0.4 * min(upper_lx, upper_ly))

        with bd.BuildPart() as ramp_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(self._ramp_bot_z)):
                bd.RectangleRounded(2.0 * self.inner_hx, 2.0 * self.inner_hy, r_lo)
            with bd.BuildSketch(bd.Plane.XY.offset(self._ramp_top_z)):
                with bd.Locations((upper_cx, 0.0)):
                    bd.RectangleRounded(upper_lx, upper_ly, r_hi)
            bd.loft(ruled=True)
        ramp_cav = Solid.from_native(ramp_bp)

        # Upper vertical opening from _ramp_top_z (giving a blunt _shelf_lip_h edge) through top.
        upper_cav = rounded_box_b123d(
            upper_lx,
            upper_ly,
            self.height - self._ramp_top_z + 2.0,
            r_hi,
            center=(upper_cx, 0.0, self._ramp_top_z),
        )

        total_cav = lower_cav.union(ramp_cav).union(upper_cav)
        base = outer.cut(total_cav)

        # Cut the 3-wall 45-degree tongue-and-groove slide channel (open at +X, beveled stop at -X).
        # Built cleanly as the intersection of YZ and XZ trapezoid extrusions so all three
        # bevel walls miter cleanly at 45 degrees with exact analytic profile clearances.
        z0 = self._groove_floor_z
        z1 = self.lid_z0 + self._slide_toe_h
        z2 = z1 + self._slide_bevel_d
        z_top = self.height + 2.0
        x_open_hi = self.length / 2.0 + 2.0
        x_open_lo = -self._x_groove_wide - 2.0

        yz_pts = [
            (-self._y_groove_wide, z0),
            (self._y_groove_wide, z0),
            (self._y_groove_wide, z1),
            (self._y_groove_narrow, z2),
            (self._y_groove_narrow, z_top),
            (-self._y_groove_narrow, z_top),
            (-self._y_groove_narrow, z2),
            (-self._y_groove_wide, z1),
        ]
        # Plane.YZ has local X=+Y, local Y=+Z, normal=+X.
        with bd.BuildPart() as yz_bp:
            with bd.BuildSketch(bd.Plane.YZ.offset(x_open_lo)):
                bd.Polygon(*yz_pts, align=None)
            bd.extrude(amount=x_open_hi - x_open_lo)

        xz_pts = [
            (-self._x_groove_wide, z0),
            (x_open_hi, z0),
            (x_open_hi, z_top),
            (-self._x_groove_narrow, z_top),
            (-self._x_groove_narrow, z2),
            (-self._x_groove_wide, z1),
        ]
        # Plane.XZ has local X=+X, local Y=+Z, normal=-Y -> offset(+half) & extrude(-span) covers [-half, +half].
        y_span_half = self._y_groove_wide + 2.0
        with bd.BuildPart() as xz_bp:
            with bd.BuildSketch(bd.Plane.XZ.offset(y_span_half)):
                bd.Polygon(*xz_pts, align=None)
            bd.extrude(amount=-(2.0 * y_span_half))

        groove_cutter = Solid.from_native(yz_bp).intersect(Solid.from_native(xz_bp))
        return base.cut(groove_cutter)

    def _add_screw_m3_bosses(self, base: Solid) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        from vibe_cading.mechanical.inserts import HeatSetInsert

        boss_h = self.base_top_z - (self.floor_z - _BOOLEAN_OVERLAP)
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # Build 4 corner cylindrical bosses + corner tie-webs filling the corner quadrants,
        # then intersect with the outer rounded box envelope so exterior fillets stay pristine.
        with bd.BuildPart() as boss_bp:
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    bx = sx * self._boss_x
                    by = sy * self._boss_y
                    with bd.Locations((bx, by, self.floor_z - _BOOLEAN_OVERLAP)):
                        bd.Cylinder(radius=_CORNER_BOSS_RADIUS, height=boss_h, align=align_min)
                    # Tie boss cleanly to adjacent X and Y corner walls.
                    wx_lo = min(bx, sx * (self.inner_hx + _BOOLEAN_OVERLAP))
                    wx_hi = max(bx, sx * (self.inner_hx + _BOOLEAN_OVERLAP))
                    wy_lo = min(by, sy * (self.inner_hy + _BOOLEAN_OVERLAP))
                    wy_hi = max(by, sy * (self.inner_hy + _BOOLEAN_OVERLAP))
                    with bd.Locations(
                        (0.5 * (wx_lo + wx_hi), by, self.floor_z - _BOOLEAN_OVERLAP)
                    ):
                        bd.Box(
                            wx_hi - wx_lo,
                            2.0 * _CORNER_BOSS_RADIUS,
                            boss_h,
                            align=align_min,
                        )
                    with bd.Locations(
                        (bx, 0.5 * (wy_lo + wy_hi), self.floor_z - _BOOLEAN_OVERLAP)
                    ):
                        bd.Box(
                            2.0 * _CORNER_BOSS_RADIUS,
                            wy_hi - wy_lo,
                            boss_h,
                            align=align_min,
                        )
                    with bd.Locations(
                        (
                            0.5 * (wx_lo + wx_hi),
                            0.5 * (wy_lo + wy_hi),
                            self.floor_z - _BOOLEAN_OVERLAP,
                        )
                    ):
                        bd.Box(wx_hi - wx_lo, wy_hi - wy_lo, boss_h, align=align_min)

        outer_clip = rounded_box_b123d(
            self.length,
            self.width,
            self.base_top_z,
            self.corner_r,
            center=(0.0, 0.0, 0.0),
        )
        bosses = Solid.from_native(boss_bp).intersect(outer_clip)
        base = base.union(bosses)

        # Cut Voron M3 heat-set insert pockets into top of all 4 corner bosses.
        insert = HeatSetInsert.voron("M3")
        raw_cutter = insert.to_cutter(profile=self._resolved_profile)
        # Add 0.15 mm entry overcut above Z=0 so the top boss face is cleanly broken.
        entry_cap = Solid.from_native(
            bd.Cylinder(radius=insert.r_top, height=0.15, align=align_min)
        )
        insert_cutter = raw_cutter.union(entry_cap)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                base = base.cut(
                    insert_cutter.translate(
                        (sx * self._boss_x, sy * self._boss_y, self.base_top_z)
                    )
                )
        return base

    def _add_snap_fit_catches(self, base: Solid) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        clr_xy = self._resolved_profile.free.radial
        snap = self._make_snap_joint()
        x0 = self._snap_male_x0()

        # Boss sits inward of the +X / -X wall so cutting CantileverSnapFit.to_cutter()
        # leaves a sturdy 45-degree retention catch ledge and side guide cheeks.
        x_cutter_front_shaft = x0 + _SNAP_BEAM_THICKNESS + clr_xy
        x_boss_in = x_cutter_front_shaft - 0.35
        x_boss_out = self.inner_hx + _BOOLEAN_OVERLAP
        boss_y_w = self._snap_width + 2.0 * clr_xy + 3.2

        # CantileverSnapFit.to_cutter() sets catch_z = length + clearance in native +Z.
        # Shifting by -2*clr_xy before 180-deg flip places the female catch ledge at
        # Z = lid_z0 - length + clr_xy (strictly +clr_xy above the seated male barb tip)
        # so seated interference is 0 while lifting the lid in +Z hits positive retention.
        native_cutter = snap.to_cutter(profile=self._resolved_profile).translate(
            (0.0, 0.0, -2.0 * clr_xy)
        )
        z_pocket_bot = self.lid_z0 - (
            self._snap_length + self._snap_h_insertion + snap._CUTTER_ENTRY_OVERLAP - 2.0 * clr_xy
        )
        boss_flat_bot = max(self.floor_z, z_pocket_bot - 1.0)
        boss_depth = x_boss_out - x_boss_in
        ramp_bot = boss_flat_bot - boss_depth

        if ramp_bot <= self.floor_z + 0.5:
            # Extend straight to floor on compact boxes (zero overhang).
            pts_xz = [
                (x_boss_in, self.floor_z - _BOOLEAN_OVERLAP),
                (x_boss_out, self.floor_z - _BOOLEAN_OVERLAP),
                (x_boss_out, self.base_top_z),
                (x_boss_in, self.base_top_z),
            ]
        else:
            # 45-degree self-supporting underside ramp into the inner wall.
            pts_xz = [
                (x_boss_out, ramp_bot),
                (x_boss_out, self.base_top_z),
                (x_boss_in, self.base_top_z),
                (x_boss_in, boss_flat_bot),
            ]

        with bd.BuildPart() as pos_boss_bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts_xz, align=None)
            bd.extrude(amount=boss_y_w / 2.0, both=True)
        pos_boss = Solid.from_native(pos_boss_bp)
        neg_boss = pos_boss.rotate("Z", 180.0, origin=(0.0, 0.0, 0.0))
        base = base.union(pos_boss).union(neg_boss)

        pos_cutter = native_cutter.rotate("X", 180.0, origin=(0.0, 0.0, 0.0)).translate(
            (x0, 0.0, self.lid_z0)
        )
        neg_cutter = pos_cutter.rotate("Z", 180.0, origin=(0.0, 0.0, 0.0))
        base = base.cut(pos_cutter).cut(neg_cutter)
        return base

    def _add_pcb_standoffs(self, base: Solid) -> Solid:
        from vibe_cading.mechanical.enclosures.pcb_standoff import PcbStandoffs

        standoffs = PcbStandoffs(
            positions=self.pcb_positions,
            height=self._standoff_h + _BOOLEAN_OVERLAP,
            outer_diameter=_STANDOFF_OD,
            hole_diameter=_STANDOFF_HOLE_DIA,
            hole_depth=min(self._standoff_h - 0.8, 5.0),
            profile=self._resolved_profile,
        )
        return base.union(standoffs.solid.translate((0.0, 0.0, self.floor_z - _BOOLEAN_OVERLAP)))

    def _cut_ventilation(self, base: Solid) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        from vibe_cading.mechanical.enclosures.ventilation import (
            HexVentilationGrille,
            SlottedVentilationGrille,
        )

        if self.ventilation == "hex":
            hex_r = min(2.4, max(1.8, (self._vent_h - 2.0) / 3.8))
            grille = HexVentilationGrille(
                width=self._vent_x_span,
                length=self._vent_h,
                thickness=self.wall_thickness,
                hex_radius=hex_r,
                spacing=1.6,
            )
            slab_z_span = self._vent_h + 4.0
        else:
            # Extend SlottedVentilationGrille slot length by slot_width (2*r) and clip
            # the Z slab cleanly to slot_len so the top of each vertical side-wall slot
            # forms a flat 2.4 mm horizontal bridge (c1=0 non-bridge overhang, c2 pass)
            # instead of an unsupported 90-deg semicircular horizontal arch (DfAM OH3).
            slot_w = 2.4
            slot_len = max(4.0, self._vent_h - 2.0)
            grille = SlottedVentilationGrille(
                width=self._vent_x_span,
                length=self._vent_h + slot_w,
                thickness=self.wall_thickness,
                slot_width=slot_w,
                slot_length=slot_len + slot_w,
                spacing=2.6,
            )
            slab_z_span = slot_len

        raw_vent = grille.to_cutter(profile=self._resolved_profile)
        if raw_vent.is_empty:
            return base

        # Rotate Z-normal grille onto Y-normal (+/-Y side walls) and position at vent window.
        oriented = raw_vent.rotate("X", 90.0, origin=(0.0, 0.0, 0.0)).translate(
            (0.0, 0.0, self._vent_z_center)
        )

        # Translate the grille cutter directly onto each +/-Y wall before intersecting
        # with its bounding slab so wide enclosures (width >= 200 mm) never outrun
        # the grille primitive's +/-100 mm _THROUGH_OVERCUT and internal features stay untouched.
        slab_y_t = self.wall_thickness + 2.0
        slab_y_mid = self.inner_hy + self.wall_thickness / 2.0
        pos_slab = Solid.from_native(
            bd.Pos(0.0, slab_y_mid, self._vent_z_center)
            * bd.Box(self._vent_x_span + 4.0, slab_y_t, slab_z_span)
        )
        neg_slab = Solid.from_native(
            bd.Pos(0.0, -slab_y_mid, self._vent_z_center)
            * bd.Box(self._vent_x_span + 4.0, slab_y_t, slab_z_span)
        )
        pos_vent = oriented.translate((0.0, slab_y_mid, 0.0)).intersect(pos_slab)
        neg_vent = oriented.translate((0.0, -slab_y_mid, 0.0)).intersect(neg_slab)
        bounded_cutter = pos_vent.union(neg_vent)
        return base.cut(bounded_cutter)

    def _cut_keyholes(self, base: Solid) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        from vibe_cading.mechanical.holes import Keyhole

        kh = Keyhole(
            head_diameter=_KEYHOLE_HEAD_DIA,
            shaft_diameter=_KEYHOLE_SHAFT_DIA,
            length=_KEYHOLE_SLOT_LENGTH,
            depth=self.wall_thickness,
            profile=self._resolved_profile,
        )
        # Rotate +90 deg around Z so narrow slot runs along +Y (box hangs downward on wall screws),
        # centered vertically around Y=0.
        raw_kh = kh.to_cutter(profile=self._resolved_profile).rotate(
            "Z", 90.0, origin=(0.0, 0.0, 0.0)
        ).translate((0.0, -_KEYHOLE_SLOT_LENGTH / 2.0, self.floor_z))

        # Bound strictly to the bottom floor slab (1.0 mm waste break below Z=0, only
        # 0.15 mm break above floor_z) so through-overcut never grazes upper features.
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        floor_slab = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Box(self.length, self.width, self.floor_z + 1.15, align=align_min)
        )
        kh_cutter = raw_kh.intersect(floor_slab)
        base = base.cut(kh_cutter.translate((-self._keyhole_x, 0.0, 0.0)))
        base = base.cut(kh_cutter.translate((self._keyhole_x, 0.0, 0.0)))
        return base

    def _build_base(self) -> Solid:
        if self.lid_style == "sliding":
            base = self._build_sliding_base_shell()
        else:
            base = self._build_base_shell_open_top()

        if self.lid_style == "screw_m3":
            base = self._add_screw_m3_bosses(base)
        elif self.lid_style == "snap_fit":
            base = self._add_snap_fit_catches(base)

        if self.pcb_mount:
            base = self._add_pcb_standoffs(base)
        if self.ventilation != "none":
            base = self._cut_ventilation(base)
        if self.keyhole_mounts:
            base = self._cut_keyholes(base)

        assert base.solid_count == 1, (
            f"ElectronicsEnclosure base expected 1 solid, got {base.solid_count}"
        )
        return base

    def _build_lid(self) -> Solid:
        if self.lid_style == "sliding":
            lid = self._build_sliding_lid()
        elif self.lid_style == "screw_m3":
            lid = self._build_screw_m3_lid()
        else:
            lid = self._build_snap_fit_lid()

        assert lid.solid_count == 1, (
            f"ElectronicsEnclosure lid expected 1 solid, got {lid.solid_count}"
        )
        return lid

    def _build_screw_m3_lid(self) -> Solid:
        from vibe_cading.mechanical.holes import CounterboreHole

        lid = rounded_box_b123d(
            self.length,
            self.width,
            self.lid_thickness,
            self.corner_r,
            center=(0.0, 0.0, self.lid_z0),
        )
        cb = CounterboreHole(
            shaft_diameter=_M3_SHAFT_CLEARANCE,
            shaft_depth=self.lid_thickness,
            head_diameter=_M3_HEAD_DIAMETER,
            head_depth=_M3_HEAD_DEPTH,
            head_type="cylinder",
            profile=self._resolved_profile,
        )
        cb_cutter = cb.to_cutter(profile=self._resolved_profile)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                lid = lid.cut(
                    cb_cutter.translate((sx * self._boss_x, sy * self._boss_y, self.height))
                )
        return lid

    def _build_snap_fit_lid(self) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        clr_xy = self._resolved_profile.free.radial

        lid = rounded_box_b123d(
            self.length,
            self.width,
            self.lid_thickness,
            self.corner_r,
            center=(0.0, 0.0, self.lid_z0),
        )

        # Opposing CantileverSnapFit hooks protruding downward (-Z) from the lid underside
        # into the +/-X wall catch pockets.
        snap = self._make_snap_joint()
        x0 = self._snap_male_x0()
        # Overlap into the lid plate by min(0.8, lid_thickness * 0.4) so hooks stay inside lid top.
        heel_overlap = min(0.8, self.lid_thickness * 0.4)
        pos_hook = snap.male(overlap=heel_overlap).rotate(
            "X", 180.0, origin=(0.0, 0.0, 0.0)
        ).translate((x0, 0.0, self.lid_z0))
        neg_hook = pos_hook.rotate("Z", 180.0, origin=(0.0, 0.0, 0.0))
        lid = lid.union(pos_hook).union(neg_hook)

        # Short registration alignment ribs along +/-Y inner walls (well clear of +/-X snap zones).
        rib_len = min(self.length * 0.55, 2.0 * (self.inner_hx - 8.0))
        rib_t = 1.6
        rib_drop = 2.0
        if rib_len >= 6.0 and self.inner_hy - clr_xy - rib_t > 2.0:
            y_rib_center = self.inner_hy - clr_xy - rib_t / 2.0
            align_max = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX)
            pos_rib = Solid.from_native(
                bd.Pos(0.0, y_rib_center, self.lid_z0 + _BOOLEAN_OVERLAP)
                * bd.Box(rib_len, rib_t, rib_drop + _BOOLEAN_OVERLAP, align=align_max)
            )
            neg_rib = Solid.from_native(
                bd.Pos(0.0, -y_rib_center, self.lid_z0 + _BOOLEAN_OVERLAP)
                * bd.Box(rib_len, rib_t, rib_drop + _BOOLEAN_OVERLAP, align=align_max)
            )
            lid = lid.union(pos_rib).union(neg_rib)

        return lid

    def _build_sliding_lid(self) -> Solid:
        bd = require_build123d("ElectronicsEnclosure")
        clr_xy = self._resolved_profile.free.radial

        z0 = self.lid_z0
        z1 = z0 + self._slide_toe_h
        z2 = z1 + self._slide_bevel_d
        z_top = self.height

        y_wide = self._y_groove_wide - clr_xy
        y_narrow = self._y_groove_narrow - clr_xy
        x_front_wide = -self._x_groove_wide + clr_xy
        x_front_narrow = -self._x_groove_narrow + clr_xy
        x_back = self.length / 2.0

        yz_pts = [
            (-y_wide, z0),
            (y_wide, z0),
            (y_wide, z1),
            (y_narrow, z2),
            (y_narrow, z_top),
            (-y_narrow, z_top),
            (-y_narrow, z2),
            (-y_wide, z1),
        ]
        with bd.BuildPart() as yz_bp:
            with bd.BuildSketch(bd.Plane.YZ.offset(x_front_wide - 1.0)):
                bd.Polygon(*yz_pts, align=None)
            bd.extrude(amount=(x_back - x_front_wide) + 2.0)

        xz_pts = [
            (x_front_wide, z0),
            (x_back, z0),
            (x_back, z_top),
            (x_front_narrow, z_top),
            (x_front_narrow, z2),
            (x_front_wide, z1),
        ]
        y_span_half = y_wide + 1.0
        with bd.BuildPart() as xz_bp:
            with bd.BuildSketch(bd.Plane.XZ.offset(y_span_half)):
                bd.Polygon(*xz_pts, align=None)
            bd.extrude(amount=-(2.0 * y_span_half))

        lid = Solid.from_native(yz_bp).intersect(Solid.from_native(xz_bp))

        # Subtle thumb-pull grip recess near +X edge (45-degree chamfered walls, zero overhangs).
        grip_w = min(18.0, 2.0 * y_narrow * 0.45)
        grip_depth = 0.7
        grip_x_hi = x_back - 3.0
        grip_x_lo = grip_x_hi - 4.5
        if grip_w >= 6.0 and grip_x_lo > x_front_narrow + 4.0 and self.lid_thickness >= 2.2:
            grip_pts = [
                (grip_x_lo, z_top + 0.2),
                (grip_x_hi, z_top + 0.2),
                (grip_x_hi - grip_depth, z_top - grip_depth),
                (grip_x_lo + grip_depth, z_top - grip_depth),
            ]
            with bd.BuildPart() as grip_bp:
                with bd.BuildSketch(bd.Plane.XZ):
                    bd.Polygon(*grip_pts, align=None)
                bd.extrude(amount=grip_w / 2.0, both=True)
            lid = lid.cut(Solid.from_native(grip_bp))

        return lid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of ``Box Base`` and ``Lid``."""
        asm = Assembly(name="ElectronicsEnclosure")
        asm.add(
            self.base_solid,
            name="Box Base",
            color="steelblue",
            explosion_vector=(0.0, 0.0, -0.5),
            material_role="structural",
        )
        lid_exp = (1.5, 0.0, 0.0) if self.lid_style == "sliding" else (0.0, 0.0, 1.5)
        asm.add(
            self.lid_solid,
            name="Lid",
            color="lightsteelblue",
            explosion_vector=lid_exp,
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for the base and lid."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Return the assembled two-body compound of base and lid."""
        return self.to_assembly().solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this enclosure assembly."""
        prof = self.tolerance
        clr_xy = float(prof.free.radial)
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        bodies = (
            BodySpec(id="box_base", name="Box Base", role="structural"),
            BodySpec(id="lid", name="Lid", role="structural"),
        )

        # Assembled `.solid` places Box Base + Lid seated together as a single
        # rigid 3MF <components> reference pose (floating Lid ceiling over the
        # cavity). Follow the servo-mount assembly precedent: mark assembled +Z
        # as 'avoid', allow reorient/split, and omit supports.policy="none".
        if self.lid_style == "snap_fit":
            lid_split_note = (
                "invert Lid 180 deg onto its flat top face (Z=height -> Z_print=0, "
                "matching lid_print_solid()) so the 45-degree retention cantilever "
                "hooks print upward support-free"
            )
        else:
            lid_split_note = (
                "place Lid flat on its underside (Z=lid_z0 -> Z_print=0, matching "
                "lid_print_solid()) so M3 counterbores or 45-degree sliding bevels "
                "face upward with zero overhangs"
            )
        ori_candidates = (
            OrientationCandidate(
                up_axis=(0.0, 0.0, 1.0),
                strength="avoid",
                reason=(
                    "Assembled reference pose (Box Base + Lid seated together) "
                    "cannot print support-free as a rigid unit; split bodies "
                    f"before slicing — print Box Base upright on Z=0 and {lid_split_note}."
                ),
                rule_ref="dfam-fdm:O1,O3",
            ),
        )

        load_cases: list[LoadCase] = [
            LoadCase(
                label="enclosure_shell_handling",
                kind="compression",
                axis=(0.0, 0.0, 1.0),
                duty="static",
                reason="Protects enclosed PCB and electronics against handling and stacking loads.",
                rule_ref="structural-integrity:ST1",
            ),
        ]
        reinforced: list[ReinforcedRegion] = []
        features: list[FeatureIntent] = []
        post_steps: list[PostProcessingStep] = []

        if self.lid_style == "screw_m3":
            load_cases.append(
                LoadCase(
                    label="lid_m3_fastener_clamp",
                    kind="clamp_preload",
                    axis=(0.0, 0.0, 1.0),
                    duty="sustained_clamp",
                    reason="Four corner M3 screws clamp Lid down onto brass heat-set inserts in Box Base.",
                    rule_ref="structural-integrity:ST5",
                )
            )
            reinforced.append(
                ReinforcedRegion(
                    label="base_m3_insert_bosses",
                    selector=BodySelector("Box Base"),
                    requirement=RegionRequirement(min_wall_loops=4),
                    reason="Use >=4 perimeters around M3 heat-set insert corner bosses for brass melt-in hoop strength.",
                    strength="must",
                )
            )
            insert_depth = min(5.5, max(2.0, self.base_top_z - self.floor_z))
            cb_r = _M3_HEAD_DIAMETER / 2.0 + max(0.0, clr_xy)
            idx = 0
            for sx in (-1.0, 1.0):
                for sy in (-1.0, 1.0):
                    idx += 1
                    bx = r6(sx * self._boss_x)
                    by = r6(sy * self._boss_y)
                    features.append(
                        FeatureIntent(
                            id=f"m3_heat_set_insert_{idx}",
                            label=f"Corner M3 heat-set insert boss #{idx}",
                            kind="heat_set_insert",
                            fit_grade="press",
                            selector=CylinderSelector(
                                origin_mm=(bx, by, r6(self.base_top_z - insert_depth)),
                                axis=(0.0, 0.0, 1.0),
                                radius_mm=2.2,
                                length_mm=r6(insert_depth),
                                margin_mm=r6(_CORNER_BOSS_RADIUS - 2.2),
                            ),
                            constraints=(
                                FeatureConstraint(
                                    rule="extra_perimeters",
                                    strength="must",
                                    reason="Voron M3 brass heat-set insert requires thick radial thermoplastic boss wall (dfam-fdm:H1).",
                                ),
                                FeatureConstraint(
                                    rule="no_supports",
                                    strength="must",
                                    reason="Vertical top-opening insert pocket prints cleanly support-free.",
                                ),
                                FeatureConstraint(
                                    rule="precise_wall",
                                    strength="prefer",
                                    reason="Consistent pilot bore diameter controls heat-set insert pull-out strength.",
                                ),
                            ),
                        )
                    )
                    features.append(
                        FeatureIntent(
                            id=f"lid_m3_screw_hole_{idx}",
                            label=f"Lid M3 counterbored screw hole #{idx}",
                            kind="screw_hole",
                            fit_grade="free",
                            selector=CylinderSelector(
                                origin_mm=(bx, by, r6(self.lid_z0)),
                                axis=(0.0, 0.0, 1.0),
                                radius_mm=r6(cb_r),
                                length_mm=r6(self.lid_thickness),
                            ),
                            constraints=(
                                FeatureConstraint(
                                    rule="extra_perimeters",
                                    strength="prefer",
                                    reason="Reinforces socket-head bearing seat against M3 screw clamp load.",
                                ),
                                FeatureConstraint(
                                    rule="precise_wall",
                                    strength="prefer",
                                    reason="Maintains clean M3 screw clearance and counterbore seating.",
                                ),
                            ),
                        )
                    )
            post_steps.append(
                PostProcessingStep(
                    kind="heat_set_insert",
                    description=(
                        "Press four M3 Voron brass heat-set inserts flush into "
                        "the four Box Base corner bosses before fastening Lid."
                    ),
                    selector=BodySelector("Box Base"),
                )
            )
        elif self.lid_style == "snap_fit":
            load_cases.append(
                LoadCase(
                    label="lid_snap_cantilever_flex",
                    kind="snap_flex",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason=(
                        "Opposing +/-X cantilever snap beams extend longitudinally along Z "
                        "(deflecting in X during lid engagement/release); accepted "
                        "structural-integrity:ST12 Z-axis bending trade-off for support-free "
                        "inverted Lid printing, compensated by capping strain at SF >= 2.0."
                    ),
                    rule_ref="structural-integrity:ST3,ST12",
                )
            )
            reinforced.append(
                ReinforcedRegion(
                    label="lid_snap_cantilevers",
                    selector=BodySelector("Lid"),
                    requirement=RegionRequirement(min_wall_loops=4, solid=True),
                    reason="Solid perimeter flow maximizes Z-layer toughness on Lid snap hooks.",
                    strength="prefer",
                )
            )
            x0 = self._snap_male_x0()
            z_snap_lo = max(
                self.floor_z,
                self.lid_z0 - self._snap_length - self._snap_h_insertion,
            )
            half_sw = 0.5 * self._snap_width
            for side_id, x_lo, x_hi in (
                ("pos_x", x0, self.inner_hx),
                ("neg_x", -self.inner_hx, -x0),
            ):
                features.append(
                    FeatureIntent(
                        id=f"snap_fit_{side_id}",
                        label=f"Cantilever snap-fit hook & catch pocket ({side_id})",
                        kind="snap_fit",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(r6(x_lo), r6(-half_sw), r6(z_snap_lo)),
                            max_mm=(r6(x_hi), r6(half_sw), r6(self.lid_z0)),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="no_seam",
                                strength="must",
                                reason="Z-seam blobs on snap hooks or catches alter deflection force and risk layer cracking.",
                            ),
                            FeatureConstraint(
                                rule="precise_wall",
                                strength="must",
                                reason="Exact beam thickness (1.35 mm) governs snap bending strain and retention force.",
                            ),
                        ),
                    )
                )
        else:  # sliding
            load_cases.append(
                LoadCase(
                    label="sliding_lid_rail_retention",
                    kind="shear",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason=(
                        "Three-wall 45-degree tongue-and-groove rails retain sliding Lid "
                        "against +Z lift across XY layer planes (accepted "
                        "structural-integrity:ST12 trade-off for lightly loaded enclosure "
                        "covers printed upright on Z=0)."
                    ),
                    rule_ref="structural-integrity:ST10,ST12",
                )
            )
            features.append(
                FeatureIntent(
                    id="sliding_lid_rail_groove",
                    label="45-degree 3-wall sliding lid tongue-and-groove rail",
                    kind="mating_slot",
                    fit_grade="free",
                    selector=BBoxSelector(
                        min_mm=(
                            r6(-self._x_groove_wide),
                            r6(-self._y_groove_wide),
                            r6(self._groove_floor_z),
                        ),
                        max_mm=(
                            r6(self.length / 2.0),
                            r6(self._y_groove_wide),
                            r6(self.height),
                        ),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seams on the 45-degree slide rails cause binding when sliding Lid along +X.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Preserves profile.free.radial clearance for smooth tool-free Lid sliding.",
                        ),
                    ),
                )
            )

        if self.pcb_mount:
            features.append(
                FeatureIntent(
                    id="pcb_standoff_mounting_plane",
                    label="Coplanar internal PCB standoff top plane",
                    kind="mating_plane",
                    fit_grade="nominal",
                    selector=PlaneFaceSelector(
                        point_mm=(0.0, 0.0, r6(self.floor_z + self._standoff_h)),
                        normal=(0.0, 0.0, 1.0),
                        tolerance_mm=0.2,
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Upward-facing PCB standoffs print cleanly off the internal base floor.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Maintains coplanar standoff height and clean M2.5/M3 pilot bores for PCB screws.",
                        ),
                    ),
                )
            )

        if self.ventilation != "none":
            half_vx = 0.5 * self._vent_x_span
            half_vh = 0.5 * self._vent_h
            z_v_lo = self._vent_z_center - half_vh
            z_v_hi = self._vent_z_center + half_vh
            for side_id, y_lo, y_hi in (
                ("pos_y", self.inner_hy, self.width / 2.0),
                ("neg_y", -self.width / 2.0, -self.inner_hy),
            ):
                features.append(
                    FeatureIntent(
                        id=f"ventilation_grille_{side_id}",
                        label=f"Side-wall {self.ventilation} ventilation grille ({side_id})",
                        kind="fluid_or_air_channel",
                        fit_grade="nominal",
                        selector=BBoxSelector(
                            min_mm=(r6(-half_vx), r6(y_lo), r6(z_v_lo)),
                            max_mm=(r6(half_vx), r6(y_hi), r6(z_v_hi)),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="no_supports",
                                strength="must",
                                reason=(
                                    "Hexagonal roofs (<=30 deg) and flat-bridged 2.4 mm slots "
                                    "are designed to print support-free without blocking airflow."
                                ),
                            ),
                            FeatureConstraint(
                                rule="bridging_flow",
                                strength="prefer",
                                reason="Clean short horizontal bridge caps on side-wall vent openings.",
                            ),
                        ),
                    )
                )

        if self.keyhole_mounts:
            head_r = _KEYHOLE_HEAD_DIA / 2.0 + max(0.0, clr_xy)
            kh_half_y = head_r + _KEYHOLE_SLOT_LENGTH / 2.0
            for side_id, sx in (("neg_x", -1.0), ("pos_x", 1.0)):
                kx = sx * self._keyhole_x
                features.append(
                    FeatureIntent(
                        id=f"keyhole_mount_{side_id}",
                        label=f"Bottom wall-mount keyhole slot ({side_id})",
                        kind="mating_slot",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(r6(kx - head_r), r6(-kh_half_y), 0.0),
                            max_mm=(r6(kx + head_r), r6(kh_half_y), r6(self.floor_z)),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="no_supports",
                                strength="must",
                                reason="Through-floor keyhole slots sit flat on Z=0 and print support-free.",
                            ),
                        ),
                    )
                )

        return ManufacturingIntent(
            part=PartIdentity(
                name="electronics_enclosure",
                title=f"Electronics Enclosure ({self.lid_style}, {self.length:g}x{self.width:g}x{self.height:g} mm)",
                summary=(
                    f"Two-piece {self.length:g} x {self.width:g} x {self.height:g} mm "
                    f"electronics enclosure with {self.lid_style} lid and "
                    f"{self.ventilation} ventilation."
                ),
                tags=(
                    "enclosure",
                    "electronics",
                    self.lid_style,
                    f"vent-{self.ventilation}",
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
                service_temp_continuous_c=35.0,
                service_temp_peak_c=50.0,
                load_type="cyclic" if self.lid_style == "snap_fit" else "static",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=(self.lid_style == "snap_fit"),
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason=(
                            "Open-frame friendly choice with HDT @ 0.45 MPa 68-75 C "
                            "(53 C MC1 ceiling for lightly loaded housings) and ductile "
                            "toughness for snap-fit latches and M3 heat-set insert bosses."
                        ),
                        rule_ref="material-selection:MAT1,MAT3",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "High-temperature (HDT @ 0.45 MPa 90-100 C) and UV-stable "
                            "option for warm power electronics or outdoor mounting "
                            "(enclosure + fume ventilation required, MAT6)."
                        ),
                        rule_ref="material-selection:MAT1,MAT4,MAT6",
                    ),
                ),
                excluded=(
                    MaterialExclusion(
                        family="PLA",
                        strength="avoid",
                        reason=(
                            "Unannealed PLA (HDT @ 0.45 MPa 50-60 C -> 35 C MC1 ceiling) "
                            "softens near warm enclosed electronics or power supplies (MAT1)."
                        ),
                        rule_ref="material-selection:MAT1",
                    ),
                ),
                drying_recommended=True,
            ),
            orientation=OrientationIntent(
                candidates=ori_candidates,
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.0,
                min_wall_thickness_mm=round(min(self.wall_thickness, 1.8), 3),
                min_wall_loops=3,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=20.0,
                preferred_infill_patterns=("gyroid", "grid"),
                load_cases=tuple(load_cases),
                reinforced_regions=tuple(reinforced),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.20, max_mm=0.24),
                include_supports=False,
                seam_policy="rear",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=(
                    f"Split Box Base (upright on Z=0) and Lid ({lid_split_note}) "
                    "before slicing for 100% support-free printing."
                ),
            ),
            post_processing=tuple(post_steps),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.enclosures.electronics_enclosure.ElectronicsEnclosure",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready multi-part assembly of the enclosure."""
        enc = cls(**kwargs)
        return enc.assembly_pieces()
