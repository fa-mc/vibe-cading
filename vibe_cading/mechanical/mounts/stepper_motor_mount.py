# SPDX-License-Identifier: Apache-2.0

"""Parametric NEMA stepper motor mounting bracket and faceplate adapter.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes the backend-neutral :class:`~vibe_cading.geometry.Solid` interface
satisfying :class:`~vibe_cading.protocols.PartProtocol`.

Coordinate system
-----------------
* ``mount_style="l_bracket"`` (upright L-bracket with flat bottom on ``Z = 0``):
  * Outer L-corner at ``(0, 0, 0)``, symmetric about ``Y = 0``.
  * **Horizontal base foot** spans ``X ∈ [0, base_length]``,
    ``Y ∈ [-width / 2, +width / 2]``, ``Z ∈ [0, thickness]`` with flat bottom
    on ``Z = 0`` and 2 long adjustment slots along ``X`` (``slotted_mount=True``)
    or 4 round clearance holes (``slotted_mount=False``).
  * **Vertical motor faceplate** spans ``X ∈ [0, thickness]``,
    ``Y ∈ [-width / 2, +width / 2]``, ``Z ∈ [0, height]``.  The stepper motor
    mounts flush against the unobstructed outer vertical face ``X = 0`` with
    fasteners entering from ``+X``; twin outer side gusset ribs (when
    ``gussets=True``) sit strictly outside the motor bolt heads and base slots.
  * Prints upright on ``Z = 0`` with zero planar ceilings; horizontal NEMA
    pilot and motor bolt bores are an accepted ``OH3`` deviation (circular
    crowns may sag slightly on large pilots; ``gussets=False`` may also be
    printed on its ``±Y`` side for continuous-perimeter L-bend strength).
* ``mount_style="faceplate"`` (flat rectangular adapter plate on ``Z = 0``):
  * Centered in XY around ``(0, 0)``, spanning ``Z ∈ [0, thickness]``; prints
    flat on ``Z = 0`` with zero overhangs.
  * Central NEMA pilot boss cutout + 4 NEMA motor mounting holes (both slotted
    coherently along ``X`` when ``slotted_mount=True`` for belt tensioning) +
    4 outer corner frame-mounting clearance holes positioned clear of the
    sliding motor footprint.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid
    from vibe_cading.protocols import AssemblyPiece

_VALID_MOTOR_SIZES: tuple[str, ...] = ("NEMA14", "NEMA17", "NEMA23")
_VALID_MOUNT_STYLES: tuple[str, ...] = ("l_bracket", "faceplate")

# Authentic NEMA nominal faceplate, bolt-square, pilot-boss, and fastener specs (mm).
_NEMA_SPECS: dict[str, dict[str, float | str]] = {
    "NEMA14": {
        "faceplate": 35.2,
        "bolt_spacing": 26.0,
        "pilot_dia": 22.0,
        "motor_bolt": "M3",
        "base_bolt": "M4",
        "faceplate_slot_travel": 5.0,
    },
    "NEMA17": {
        "faceplate": 42.3,
        "bolt_spacing": 31.0,
        "pilot_dia": 22.0,
        "motor_bolt": "M3",
        "base_bolt": "M4",
        "faceplate_slot_travel": 6.0,
    },
    "NEMA23": {
        "faceplate": 56.4,
        "bolt_spacing": 47.14,
        "pilot_dia": 38.1,
        "motor_bolt": "M5",
        "base_bolt": "M5",
        "faceplate_slot_travel": 8.0,
    },
}

_MIN_THICKNESS: float = 2.0
# Minimum radial clearance between socket-head bolts and gusset rib faces (mm).
_MIN_GUSSET_CLEARANCE: float = 1.5

_VALUE_DOC = {
    "StepperMotorMount.motor_size": {
        "NEMA14": "NEMA 14 stepper (35.2 mm faceplate, 26.0 mm M3 bolt square, Ø22.0 mm pilot)",
        "NEMA17": "NEMA 17 stepper (42.3 mm faceplate, 31.0 mm M3 bolt square, Ø22.0 mm pilot, default)",
        "NEMA23": "NEMA 23 stepper (56.4 mm faceplate, 47.14 mm M5 bolt square, Ø38.1 mm pilot)",
    },
    "StepperMotorMount.mount_style": {
        "l_bracket": (
            "Vertical motor faceplate with horizontal Z=0 base foot and "
            "optional outer triangular gusset ribs (default)"
        ),
        "faceplate": (
            "Flat rectangular adapter plate on Z=0 with NEMA pilot/bolt "
            "pattern and 4 outer frame-mounting corner holes"
        ),
    },
}

_API_RELATIONS = {
    "StepperMotorMount": {
        "related_classes": [
            "vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket",
            "vibe_cading.mechanical.holes.ClearanceHole",
            "vibe_cading.mechanical.holes.SlottedHole",
        ],
        "mating_plane": (
            "Flat mounting base on Z=0; l_bracket places outer motor faceplate "
            "on X=0 centered in Y with base extending in +X; faceplate lies flat "
            "on Z=0 centered in XY"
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


class StepperMotorMount:
    """Parametric NEMA 14 / 17 / 23 stepper motor mount (L-bracket or faceplate).

    Composes :class:`~vibe_cading.mechanical.holes.ClearanceHole` and
    :class:`~vibe_cading.mechanical.holes.SlottedHole` with clearances from
    :class:`~vibe_cading.print_settings.ToleranceProfile` and ISO bolt
    dimensions from :data:`~vibe_cading.mechanical.screws.constants.METRIC_SIZES`.

    Parameters
    ----------
    motor_size:
        Standard NEMA frame size: ``"NEMA14"``, ``"NEMA17"`` (default), or
        ``"NEMA23"``.
    mount_style:
        Bracket form factor: ``"l_bracket"`` (vertical motor faceplate +
        horizontal ``Z = 0`` mounting base with optional gussets; default) or
        ``"faceplate"`` (flat ``Z = 0`` adapter plate with 4 outer corner
        frame-mounting holes).
    thickness:
        Plate thickness in mm (``>= 2.0``; default ``5.0``).
    slotted_mount:
        When ``True`` (default), cuts adjustable
        :class:`~vibe_cading.mechanical.holes.SlottedHole` mounting slots
        (two long X-axis base slots on ``"l_bracket"``; belt-tensioning
        slotted motor bolts + coherently slotted pilot cutout on
        ``"faceplate"``). When ``False``, uses round
        :class:`~vibe_cading.mechanical.holes.ClearanceHole` bores.
    gussets:
        When ``True`` (default), adds twin outer triangular side stiffening
        ribs on ``"l_bracket"`` clear of all motor bolt heads and base slots.
        Ignored (no-op) when ``mount_style="faceplate"``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        motor_size: Literal["NEMA14", "NEMA17", "NEMA23"] = "NEMA17",
        mount_style: Literal["l_bracket", "faceplate"] = "l_bracket",
        thickness: float = 5.0,
        slotted_mount: bool = True,
        gussets: bool = True,
        profile: ProfileSpec = None,
    ) -> None:
        if motor_size not in _VALID_MOTOR_SIZES:
            raise ValueError(
                f"motor_size must be one of {_VALID_MOTOR_SIZES} "
                f"(got {motor_size!r})"
            )
        if mount_style not in _VALID_MOUNT_STYLES:
            raise ValueError(
                f"mount_style must be one of {_VALID_MOUNT_STYLES} "
                f"(got {mount_style!r})"
            )
        thickness_f = _require_positive_float("thickness", thickness)
        if thickness_f < _MIN_THICKNESS - 1e-9:
            raise ValueError(
                f"thickness must be >= {_MIN_THICKNESS} mm (got {thickness_f})"
            )
        if not isinstance(slotted_mount, bool):
            raise ValueError(
                f"slotted_mount must be a bool (got {slotted_mount!r})"
            )
        if not isinstance(gussets, bool):
            raise ValueError(f"gussets must be a bool (got {gussets!r})")

        prof = resolve_profile(profile)
        spec = _NEMA_SPECS[motor_size]
        faceplate = float(spec["faceplate"])
        bolt_spacing = float(spec["bolt_spacing"])
        pilot_dia = float(spec["pilot_dia"])
        motor_bolt_size = str(spec["motor_bolt"])
        base_bolt_size = str(spec["base_bolt"])
        faceplate_slot_travel = float(spec["faceplate_slot_travel"])

        motor_spec = METRIC_SIZES[motor_bolt_size]
        base_spec = METRIC_SIZES[base_bolt_size]
        motor_clr = float(motor_spec["clearance"])
        motor_head = float(motor_spec["socket_head_dia"])
        motor_head_h = float(motor_spec["socket_head_h"])
        base_clr = float(base_spec["clearance"])
        base_head = float(base_spec["socket_head_dia"])

        # Keep outer envelope and mounting-hole center coordinates strictly
        # nominal (profile-independent, sized with a fixed FDM-safe margin pad)
        # so CNC and FDM builds share exact drop-in hole patterns while the
        # boolean cutters apply profile.free.radial clearance.
        layout_rad_pad = 0.20
        r_motor_head = motor_head / 2.0 + layout_rad_pad
        r_base_bore = base_clr / 2.0 + layout_rad_pad
        d_base_bore = 2.0 * r_base_bore
        r_base_head = base_head / 2.0 + layout_rad_pad
        r_pilot = pilot_dia / 2.0 + layout_rad_pad

        # Derived layout per mount style.
        if mount_style == "l_bracket":
            rib_thickness = (
                max(3.0, min(5.0, 0.7 * thickness_f)) if gussets else 0.0
            )
            inner_fillet_r = (
                min(0.5 * thickness_f, 4.0)
                if gussets
                else min(0.8 * thickness_f, 5.0)
            )
            # Ensure vertical motor bolt heads and pilot opening stay strictly
            # clear of the horizontal base deck + inner bend fillet.
            motor_center_z = max(
                thickness_f + inner_fillet_r + 1.5 + r_motor_head + bolt_spacing / 2.0,
                thickness_f + inner_fillet_r + 1.5 + r_pilot,
                thickness_f + faceplate / 2.0,
            )
            height = math.ceil((motor_center_z + faceplate / 2.0) / 0.2 - 1e-9) * 0.2

            # When gussets are enabled, widen the bracket cleanly so the twin
            # outer ribs flank both the motor bolt heads and the base bolt heads.
            if gussets:
                min_half_w = (
                    bolt_spacing / 2.0
                    + r_motor_head
                    + _MIN_GUSSET_CLEARANCE
                    + rib_thickness
                )
                width = max(faceplate, 2.0 * min_half_w)
                y_rib_inner = width / 2.0 - rib_thickness
                base_hole_y = min(
                    bolt_spacing / 2.0,
                    y_rib_inner - _MIN_GUSSET_CLEARANCE - r_base_head,
                )
            else:
                width = faceplate
                base_edge_margin = max(2.5, 1.05 * d_base_bore)
                base_hole_y = min(
                    bolt_spacing / 2.0,
                    width / 2.0 - max(r_base_head + 1.5, r_base_bore + base_edge_margin),
                )

            # Base deck length along +X accommodates 2 long adjustment slots
            # (or 4 holes on the exact same end centers). Keep rear base bolt
            # heads strictly clear of both the inner bend fillet AND the axial
            # protrusion (+motor_head_h along +X) of the lower motor socket
            # heads across all valid plate thicknesses (>= 2.0 mm).
            x_rear = max(
                thickness_f + inner_fillet_r + 1.5 + r_base_head,
                thickness_f + motor_head_h + 1.5 + r_base_head,
            )
            base_slot_travel = max(12.0, round(0.32 * faceplate))
            x_front = x_rear + base_slot_travel
            front_margin = max(3.0, 1.05 * d_base_bore, (r_base_head - r_base_bore) + 1.5)
            base_length = max(
                x_front + r_base_bore + front_margin,
                x_front + r_base_head + 1.5,
            )
            # SlottedHole keeps overall tip-to-tip length fixed while widening
            # radius by free.radial; add 2*free.radial so center-to-center
            # travel preserves the full base_slot_travel with radial clearance.
            base_slot_length = (
                base_clr + base_slot_travel + 2.0 * max(0.0, prof.free.radial)
            )
            base_hole_xs = (x_rear, x_front)

            gusset_reach_x = (
                _snap_layer(thickness_f + 0.85 * (base_length - thickness_f))
                if gussets
                else 0.0
            )
            gusset_reach_z = (
                _snap_layer(
                    min(height - 2.0, motor_center_z + bolt_spacing / 2.0)
                )
                if gussets
                else 0.0
            )

            plate_length = base_length
            plate_width = width
            frame_hole_x = 0.0
            frame_hole_y = 0.0
            motor_slot_length = 0.0
            pilot_slot_length = 0.0
        else:
            rib_thickness = 0.0
            inner_fillet_r = 0.0
            gusset_reach_x = 0.0
            gusset_reach_z = 0.0
            motor_center_z = 0.0
            height = thickness_f

            half_travel = faceplate_slot_travel / 2.0 if slotted_mount else 0.0
            slot_clr_pad = 2.0 * max(0.0, prof.free.radial)
            motor_slot_length = (
                motor_clr + faceplate_slot_travel + slot_clr_pad
                if slotted_mount
                else 0.0
            )
            pilot_slot_length = (
                pilot_dia + faceplate_slot_travel + slot_clr_pad
                if slotted_mount
                else 0.0
            )

            plate_width = max(
                faceplate + 5.0,
                2.0 * (bolt_spacing / 2.0 + r_motor_head + 3.0),
            )
            edge_margin = max(3.5, 1.05 * d_base_bore)
            frame_hole_x = faceplate / 2.0 + half_travel + 2.0 + r_base_head
            frame_hole_y = plate_width / 2.0 - max(
                r_base_head + 2.0,
                r_base_bore + edge_margin,
            )
            plate_length = 2.0 * max(
                frame_hole_x + r_base_bore + edge_margin,
                frame_hole_x + r_base_head + 2.0,
            )
            width = plate_width
            base_length = plate_length
            base_hole_y = frame_hole_y
            base_hole_xs = (-frame_hole_x, frame_hole_x)
            base_slot_length = 0.0

        self.motor_size: Literal["NEMA14", "NEMA17", "NEMA23"] = motor_size
        self.mount_style: Literal["l_bracket", "faceplate"] = mount_style
        self.thickness: float = thickness_f
        self.slotted_mount: bool = slotted_mount
        self.gussets: bool = gussets
        self._profile: ToleranceProfile = prof

        # Derived kernel-free NEMA & layout attributes.
        self.faceplate_size: float = faceplate
        self.bolt_spacing: float = bolt_spacing
        self.pilot_diameter: float = pilot_dia
        self.motor_bolt_size: str = motor_bolt_size
        self.base_bolt_size: str = base_bolt_size
        self.motor_clearance_diameter: float = motor_clr
        self.motor_head_diameter: float = motor_head
        self.base_clearance_diameter: float = base_clr
        self.base_head_diameter: float = base_head
        self.width: float = width
        self.height: float = height
        self.base_length: float = base_length
        self.plate_length: float = plate_length
        self.plate_width: float = plate_width
        self.motor_center_z: float = motor_center_z
        self.inner_fillet_radius: float = inner_fillet_r
        self.rib_thickness: float = rib_thickness
        self.gusset_reach_x: float = gusset_reach_x
        self.gusset_reach_z: float = gusset_reach_z
        self.base_hole_xs: tuple[float, float] = base_hole_xs
        self.base_hole_y: float = base_hole_y
        self.base_slot_length: float = base_slot_length
        self.frame_hole_x: float = frame_hole_x
        self.frame_hole_y: float = frame_hole_y
        self.motor_slot_length: float = motor_slot_length
        self.pilot_slot_length: float = pilot_slot_length
        self.faceplate_slot_travel: float = (
            faceplate_slot_travel if (mount_style == "faceplate" and slotted_mount) else 0.0
        )

        self._solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this mount instance."""
        return self._profile

    @property
    def solid(self) -> Solid:
        """Lazy-built cached backend-neutral :class:`Solid` (``solid_count == 1``)."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _build_gusset_rib(self, y_center: float) -> Solid:
        """Build one truncated triangular side gusset rib centered at ``y_center``."""
        bd = require_build123d("StepperMotorMount")
        from vibe_cading.geometry import Solid

        t = self.thickness
        embed = min(0.5, t * 0.25)
        rib_tip = 1.5
        pts = [
            (t - embed, t - embed),
            (self.gusset_reach_x, t - embed),
            (self.gusset_reach_x, t + rib_tip),
            (t + rib_tip, self.gusset_reach_z),
            (t - embed, self.gusset_reach_z),
        ]
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=self.rib_thickness / 2.0, both=True)
        rib = Solid.from_native(bp)
        if abs(y_center) > 1e-9:
            rib = rib.translate((0.0, y_center, 0.0))
        return rib

    def _build_l_bracket(self) -> Solid:
        """Build the upright L-bracket stepper mount in ``build123d``."""
        bd = require_build123d("StepperMotorMount")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.holes import ClearanceHole, SlottedHole

        prof = self._profile
        t = self.thickness
        l_pts = [
            (0.0, 0.0),
            (self.base_length, 0.0),
            (self.base_length, t),
            (t, t),
            (t, self.height),
            (0.0, self.height),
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

            # Soften the four outer free corners of the base tip and top faceplate.
            tip_clear_x = (
                self.base_length - self.gusset_reach_x
                if self.gussets
                else self.base_length - t - self.inner_fillet_radius
            )
            tip_clear_z = (
                self.height - self.gusset_reach_z
                if self.gussets
                else self.height - t - self.inner_fillet_radius
            )
            r_tip = min(2.5, 0.10 * self.width, 0.35 * tip_clear_x, 0.35 * tip_clear_z)
            if r_tip >= 0.5:
                half_w = self.width / 2.0
                tip_edges = [
                    e
                    for e in bp.part.edges()
                    if abs(e.bounding_box().min.Y - e.bounding_box().max.Y) < 1e-4
                    and abs(abs(e.bounding_box().min.Y) - half_w) < 1e-4
                    and (
                        (
                            abs(e.bounding_box().min.X - self.base_length) < 1e-4
                            and abs(e.bounding_box().max.X - self.base_length) < 1e-4
                        )
                        or (
                            abs(e.bounding_box().min.Z - self.height) < 1e-4
                            and abs(e.bounding_box().max.Z - self.height) < 1e-4
                        )
                    )
                ]
                if tip_edges:
                    bd.fillet(tip_edges, radius=r_tip)

        body = Solid.from_native(bp)

        # Twin outer stiffening gusset ribs flush with ±Y edges.
        if self.gussets:
            y_rib = (self.width - self.rib_thickness) / 2.0
            body = body.union(self._build_gusset_rib(-y_rib))
            body = body.union(self._build_gusset_rib(y_rib))

        # NEMA pilot boss opening through vertical faceplate (X in [0, t]).
        # Rotating -Z cutter by +90 deg around Y maps -Z -> -X.
        pilot_cut = (
            ClearanceHole(
                diameter=self.pilot_diameter,
                depth=t,
                profile=prof,
            )
            .to_cutter(profile=prof)
            .rotate("Y", 90.0)
            .translate((t, 0.0, self.motor_center_z))
        )
        body = body.cut(pilot_cut)

        # 4 NEMA motor mounting holes on bolt_spacing square.
        motor_cut = (
            ClearanceHole(
                diameter=self.motor_clearance_diameter,
                depth=t,
                profile=prof,
            )
            .to_cutter(profile=prof)
            .rotate("Y", 90.0)
        )
        half_bs = self.bolt_spacing / 2.0
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                body = body.cut(
                    motor_cut.translate(
                        (t, sy * half_bs, self.motor_center_z + sz * half_bs)
                    )
                )

        # Horizontal base mounting slots (slotted_mount=True) or 4 round holes.
        if self.slotted_mount:
            x_mid = 0.5 * (self.base_hole_xs[0] + self.base_hole_xs[1])
            slot_cut = SlottedHole(
                diameter=self.base_clearance_diameter,
                length=self.base_slot_length,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)
            for sy in (-1.0, 1.0):
                body = body.cut(slot_cut.translate((x_mid, sy * self.base_hole_y, t)))
        else:
            base_cut = ClearanceHole(
                diameter=self.base_clearance_diameter,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)
            for bx in self.base_hole_xs:
                for sy in (-1.0, 1.0):
                    body = body.cut(base_cut.translate((bx, sy * self.base_hole_y, t)))

        return body

    def _build_faceplate(self) -> Solid:
        """Build the flat rectangular adapter faceplate on ``Z = 0``."""
        from vibe_cading.mechanical.holes import ClearanceHole, SlottedHole

        prof = self._profile
        t = self.thickness
        corner_r = min(4.5, 0.45 * (self.plate_width / 2.0 - self.frame_hole_y))
        body = rounded_box_b123d(
            width=self.plate_length,
            depth=self.plate_width,
            height=t,
            corner_r=corner_r,
            center=(0.0, 0.0, 0.0),
        )

        # Central NEMA pilot cutout + 4 motor mounting holes (coherently slotted
        # along X when slotted_mount=True so pilot boss and bolts slide together).
        if self.slotted_mount:
            pilot_cut = SlottedHole(
                diameter=self.pilot_diameter,
                length=self.pilot_slot_length,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)
            motor_cut = SlottedHole(
                diameter=self.motor_clearance_diameter,
                length=self.motor_slot_length,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)
        else:
            pilot_cut = ClearanceHole(
                diameter=self.pilot_diameter,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)
            motor_cut = ClearanceHole(
                diameter=self.motor_clearance_diameter,
                depth=t,
                profile=prof,
            ).to_cutter(profile=prof)

        body = body.cut(pilot_cut.translate((0.0, 0.0, t)))

        half_bs = self.bolt_spacing / 2.0
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                body = body.cut(motor_cut.translate((sx * half_bs, sy * half_bs, t)))

        # 4 outer corner frame-mounting clearance holes clear of motor footprint.
        frame_cut = ClearanceHole(
            diameter=self.base_clearance_diameter,
            depth=t,
            profile=prof,
        ).to_cutter(profile=prof)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                body = body.cut(
                    frame_cut.translate(
                        (sx * self.frame_hole_x, sy * self.frame_hole_y, t)
                    )
                )

        return body

    def _build(self) -> Solid:
        if self.mount_style == "l_bracket":
            body = self._build_l_bracket()
        else:
            body = self._build_faceplate()
        assert body.solid_count == 1, (
            f"StepperMotorMount expected 1 solid, got {body.solid_count}"
        )
        return body

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready demo of the stepper motor mount."""
        mount = cls(**kwargs)
        return [(mount.solid, "StepperMotorMount", "dimgray")]
