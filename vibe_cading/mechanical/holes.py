# SPDX-License-Identifier: Apache-2.0

"""Standard cylindrical / polygonal hole feature primitives.

Every class here satisfies :class:`vibe_cading.mechanical.protocols.CutterProtocol`
— each exposes a ``to_cutter(profile=None)`` method returning a
boolean-subtraction solid.

Through-vs-blind overcut policy is **per class**: every through-hole
class declares ``_THROUGH = True`` and bakes a 100 mm overcut on both
the entry and terminal faces; the single blind class
(:class:`CaptiveNutPocket`) declares ``_THROUGH = False`` and keeps the
terminal face exactly at the design depth.  This makes the geometric
contract explicit at the class definition site rather than living in a
caller-supplied keyword argument (per design §Phase 4).
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

# Class-level overcut bake — extend cutters this far past entry/terminal
# faces for through-holes.  100 mm is the historical default and is
# guaranteed to clear any reasonable host-body wall thickness.
_THROUGH_OVERCUT: float = 100.0


class ClearanceHole:
    """A simple cylindrical through-hole.

    Origin lies exactly at the Z=0 plane (opening); the bore extends in
    -Z to ``-depth``.  Through-hole semantics: ``to_cutter()`` extends
    the cylinder by ``_THROUGH_OVERCUT`` past both ends.
    """

    _THROUGH: bool = True

    def __init__(
        self,
        diameter: float,
        depth: float,
        profile: ProfileSpec = None,
    ):
        self.diameter = diameter
        self.depth = depth
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    @property
    def solid(self) -> Solid:
        """Returns the positive hole geometry."""
        r = (self.diameter / 2.0) + self.tolerance.free.radial
        bd = require_build123d("ClearanceHole")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -self.depth)
            * bd.Cylinder(radius=r, height=self.depth, align=align)
        )

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Boolean-subtraction tool with through-hole overcut on both faces."""
        tol = resolve_profile(self._profile if profile is None else profile)
        r = (self.diameter / 2.0) + tol.free.radial
        overcut = _THROUGH_OVERCUT  # baked per-class (_THROUGH = True)
        bd = require_build123d("ClearanceHole.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -(self.depth + overcut))
            * bd.Cylinder(radius=r, height=self.depth + 2.0 * overcut, align=align)
        )


class CounterboreHole:
    """A composite hole containing a shaft and a head recess (counterbore / countersink).

    Origin lies at the Z=0 mating surface of the part being bolted down.
    Used primarily for boolean subtraction to make room for fasteners.
    Through-hole semantics on the shaft (extends past terminal face).
    """

    _THROUGH: bool = True

    def __init__(
        self,
        shaft_diameter: float,
        shaft_depth: float,
        head_diameter: float,
        head_depth: float,
        head_type: str = "cylinder",
        head_angle: float = 90.0,
        profile: ProfileSpec = None,
    ):
        self.shaft_diameter = shaft_diameter
        self.shaft_depth = shaft_depth
        self.head_diameter = head_diameter
        self.head_depth = head_depth
        self.head_type = head_type
        self.head_angle = head_angle
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    @property
    def solid(self) -> Solid:
        """Positive representation of the hole, anchored at Z=0."""
        tol = self.tolerance
        bd = require_build123d("CounterboreHole")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        shaft_r = (self.shaft_diameter / 2.0) + tol.free.radial
        head_r = (self.head_diameter / 2.0) + max(0.0, tol.free.radial)
        z_recess = -tol.free.axial

        with bd.BuildPart() as bp:
            with bd.Locations((0.0, 0.0, -self.shaft_depth)):
                bd.Cylinder(radius=shaft_r, height=self.shaft_depth, align=align)

            if self.head_type == "cone":
                angle_rad = math.radians(self.head_angle / 2.0)
                cone_h = (head_r - shaft_r) / math.tan(angle_rad)
                if head_r > shaft_r + 1e-9 and cone_h > 1e-9:
                    with bd.Locations((0.0, 0.0, z_recess - cone_h)):
                        bd.Cone(
                            bottom_radius=shaft_r,
                            top_radius=head_r,
                            height=cone_h,
                            align=align,
                        )
            elif self.head_depth > 0.0:
                # Sink DOWN from the entry face (z_recess), matching the shaft's
                # and cone branch's direction into the part.
                with bd.Locations((0.0, 0.0, z_recess - self.head_depth)):
                    bd.Cylinder(radius=head_r, height=self.head_depth, align=align)

        return Solid.from_native(bp)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Boolean-subtraction tool with through-hole overcut on the shaft side."""
        tol = resolve_profile(self._profile if profile is None else profile)
        bd = require_build123d("CounterboreHole.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        overcut = _THROUGH_OVERCUT  # baked per-class
        shaft_r = (self.shaft_diameter / 2.0) + tol.free.radial
        head_r = (self.head_diameter / 2.0) + max(0.0, tol.free.radial)
        z_recess = -tol.free.axial

        with bd.BuildPart() as bp:
            with bd.Locations((0.0, 0.0, -(self.shaft_depth + overcut))):
                bd.Cylinder(
                    radius=shaft_r,
                    height=self.shaft_depth + overcut + 1.0,
                    align=align,
                )

            if self.head_type == "cone":
                angle_rad = math.radians(self.head_angle / 2.0)
                cone_h = (head_r - shaft_r) / math.tan(angle_rad)
                if head_r > shaft_r + 1e-9 and cone_h > 1e-9:
                    with bd.Locations((0.0, 0.0, z_recess - cone_h)):
                        bd.Cone(
                            bottom_radius=shaft_r,
                            top_radius=head_r,
                            height=cone_h,
                            align=align,
                        )
            elif self.head_depth > 0.0:
                # Sink the recess body DOWN into the part by head_depth.
                with bd.Locations((0.0, 0.0, z_recess - self.head_depth)):
                    bd.Cylinder(radius=head_r, height=self.head_depth, align=align)

            # Outward opening-side overcut breaking past the entry face (+Z).
            with bd.Locations((0.0, 0.0, z_recess)):
                bd.Cylinder(radius=head_r, height=overcut, align=align)

        return Solid.from_native(bp)


class TeardropHole:
    """A teardrop-shaped through hole (avoids overhangs when 3D printed horizontally)."""

    _THROUGH: bool = True

    def __init__(
        self,
        diameter: float,
        depth: float,
        angle: float = 45.0,
        profile: ProfileSpec = None,
    ):
        if isinstance(angle, bool) or not (0.0 < angle < 90.0):
            raise ValueError(f"TeardropHole angle must satisfy 0 < angle < 90, got {angle!r}")
        self.diameter = diameter
        self.depth = depth
        self.angle = angle
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    def _build_extruded(self, tol: ToleranceProfile, z0: float, height: float) -> Solid:
        bd = require_build123d("TeardropHole")
        r = (self.diameter / 2.0) + tol.free.radial
        alpha = math.radians(self.angle)
        tx = r * math.cos(alpha)
        ty = r * math.sin(alpha)
        apex_y = r / math.sin(alpha)

        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z0)):
                with bd.BuildLine():
                    bd.Line((-tx, ty), (0.0, apex_y))
                    bd.Line((0.0, apex_y), (tx, ty))
                    bd.ThreePointArc((tx, ty), (0.0, -r), (-tx, ty))
                bd.make_face()
            bd.extrude(amount=height)
        return Solid.from_native(bp)

    @property
    def solid(self) -> Solid:
        return self._build_extruded(self.tolerance, -self.depth, self.depth)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        tol = resolve_profile(self._profile if profile is None else profile)
        overcut = _THROUGH_OVERCUT  # baked per-class
        return self._build_extruded(tol, -(self.depth + overcut), self.depth + 2.0 * overcut)


class SlottedHole:
    """An oblong (pill-shaped) slotted hole, typically used for adjustable mounting.

    The slot is centered at the origin, extending along the X-axis.
    ``length`` is the total length of the slot tip-to-tip.
    """

    _THROUGH: bool = True

    def __init__(
        self,
        diameter: float,
        length: float,
        depth: float,
        profile: ProfileSpec = None,
    ):
        self.diameter = diameter
        self.length = length
        self.depth = depth
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    def _build_extruded(self, tol: ToleranceProfile, z0: float, height: float) -> Solid:
        bd = require_build123d("SlottedHole")
        r = (self.diameter / 2.0) + tol.free.radial
        slot_len = max(self.length, self.diameter)
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z0)):
                # Degenerate to a circle when length <= tolerance-expanded diameter
                # (avoids invalid self-inverted slots / SlotOverall width > height error).
                if slot_len <= 2.0 * r + 1e-9:
                    bd.Circle(r)
                else:
                    bd.SlotOverall(slot_len, 2.0 * r)
            bd.extrude(amount=height)
        return Solid.from_native(bp)

    @property
    def solid(self) -> Solid:
        return self._build_extruded(self.tolerance, -self.depth, self.depth)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        tol = resolve_profile(self._profile if profile is None else profile)
        overcut = _THROUGH_OVERCUT  # baked per-class
        return self._build_extruded(tol, -(self.depth + overcut), self.depth + 2.0 * overcut)


class TaperedHole:
    """A hole with a draft/taper angle (conical frustum).

    Typically used for heat-set threaded inserts to allow them to
    self-align and displace plastic.  The larger opening is at Z=0,
    tapering inward as it goes down to ``-depth``.
    """

    _THROUGH: bool = True

    def __init__(
        self,
        top_diameter: float,
        bottom_diameter: float,
        depth: float,
        profile: ProfileSpec = None,
    ):
        self.top_diameter = top_diameter
        self.bottom_diameter = bottom_diameter
        self.depth = depth
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    @property
    def solid(self) -> Solid:
        tol = self.tolerance
        top_r = (self.top_diameter / 2.0) + tol.free.radial
        bot_r = (self.bottom_diameter / 2.0) + tol.free.radial
        bd = require_build123d("TaperedHole")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        if math.isclose(top_r, bot_r, abs_tol=1e-9):
            shape = bd.Pos(0.0, 0.0, -self.depth) * bd.Cylinder(
                radius=top_r, height=self.depth, align=align
            )
        else:
            shape = bd.Pos(0.0, 0.0, -self.depth) * bd.Cone(
                bottom_radius=bot_r, top_radius=top_r, height=self.depth, align=align
            )
        return Solid.from_native(shape)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        # Extend the top and bottom radii straight out rather than lofting the
        # overcuts, avoiding unintended radial flare past the host faces.
        tol = resolve_profile(self._profile if profile is None else profile)
        overcut = _THROUGH_OVERCUT  # baked per-class
        top_r = (self.top_diameter / 2.0) + tol.free.radial
        bot_r = (self.bottom_diameter / 2.0) + tol.free.radial
        bd = require_build123d("TaperedHole.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        with bd.BuildPart() as bp:
            with bd.Locations((0.0, 0.0, -self.depth)):
                if math.isclose(top_r, bot_r, abs_tol=1e-9):
                    bd.Cylinder(radius=top_r, height=self.depth, align=align)
                else:
                    bd.Cone(
                        bottom_radius=bot_r,
                        top_radius=top_r,
                        height=self.depth,
                        align=align,
                    )
            with bd.Locations((0.0, 0.0, 0.0)):
                bd.Cylinder(radius=top_r, height=overcut, align=align)
            with bd.Locations((0.0, 0.0, -self.depth - overcut)):
                bd.Cylinder(radius=bot_r, height=overcut, align=align)
        return Solid.from_native(bp)


class Keyhole:
    """A keyhole slot typically used for wall mounting.

    Includes a larger insertion hole for the screw head, and a narrower
    slot for the shaft.  The main insertion hole is at the origin, and
    the slot tracks along the +X axis by ``length``.
    """

    _THROUGH: bool = True

    def __init__(
        self,
        head_diameter: float,
        shaft_diameter: float,
        length: float,
        depth: float,
        profile: ProfileSpec = None,
    ):
        self.head_diameter = head_diameter
        self.shaft_diameter = shaft_diameter
        self.length = length
        self.depth = depth
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    def _build_extruded(self, tol: ToleranceProfile, z0: float, height: float) -> Solid:
        bd = require_build123d("Keyhole")
        head_r = (self.head_diameter / 2.0) + tol.free.radial
        shaft_r = (self.shaft_diameter / 2.0) + tol.free.radial

        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z0)):
                if self.length > 1e-9:
                    bd.Circle(head_r)
                    with bd.Locations((self.length / 2.0, 0.0)):
                        bd.SlotOverall(self.length + 2.0 * shaft_r, 2.0 * shaft_r)
                else:
                    bd.Circle(max(head_r, shaft_r))
            bd.extrude(amount=height)
        return Solid.from_native(bp)

    @property
    def solid(self) -> Solid:
        return self._build_extruded(self.tolerance, -self.depth, self.depth)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        tol = resolve_profile(self._profile if profile is None else profile)
        overcut = _THROUGH_OVERCUT  # baked per-class
        return self._build_extruded(tol, -(self.depth + overcut), self.depth + 2.0 * overcut)


class CaptiveNutPocket:
    """A hexagonal pocket designed to securely trap a standard nut.

    The pocket is centered at the origin, with the hex flats aligned to
    the axes.  ``width_across_flats`` is the standard flat-to-flat span
    of the nut.

    Blind-pocket semantics: ``to_cutter()`` extrudes the hex profile
    exactly between Z=-thickness and Z=0 with **no overcut on either
    face**.  The pocket is self-contained — consumers
    (e.g. :class:`MetricHexNut.to_cutter`) translate the cutter into
    position and own the overcut concern for the host body's external
    face, since each consumer knows whether the nut sits flush or
    recessed.
    """

    _THROUGH: bool = False

    def __init__(
        self,
        width_across_flats: float,
        thickness: float,
        profile: ProfileSpec = None,
    ):
        self.width_across_flats = width_across_flats
        self.thickness = thickness
        self._profile: ProfileSpec = profile

    @property
    def tolerance(self) -> ToleranceProfile:
        return resolve_profile(self._profile)

    def _build_hex(self, tol: ToleranceProfile) -> Solid:
        bd = require_build123d("CaptiveNutPocket")
        # Width Across Flats (WAF) = inscribed diameter -> circumradius = r_in / cos(30°).
        r_inscribed = (self.width_across_flats / 2.0) + tol.free.radial
        r_circumscribed = r_inscribed / math.cos(math.radians(30.0))
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY.offset(-self.thickness)):
                bd.RegularPolygon(
                    radius=r_circumscribed,
                    side_count=6,
                    major_radius=True,
                    rotation=0.0,
                )
            bd.extrude(amount=self.thickness)
        return Solid.from_native(bp)

    @property
    def solid(self) -> Solid:
        return self._build_hex(self.tolerance)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Blind-pocket cutter — exactly bounded between Z=-thickness and Z=0.

        Per the blind-pocket policy, this method bakes zero overcut on
        both faces.  Consumers translating the pocket into a host body
        (e.g. :class:`MetricHexNut.to_cutter`) are responsible for any
        additional clearance on whichever face exits the host body.
        """
        tol = resolve_profile(self._profile if profile is None else profile)
        return self._build_hex(tol)
