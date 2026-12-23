# SPDX-License-Identifier: Apache-2.0

"""Shaft — Rigid, single-piece servo-to-Lego axle adapter.

This component is a rigid equivalent of the compliant servo-saver assembly,
for applications where break-away torque protection is not needed.

Seated on the servo collar at world ``Z = 8.50 mm`` inside :class:`ServoMountBase`
or :class:`ServoCase`:
- Total height: ``12.0 mm`` (world ``Z = 8.50 -> 20.50 mm``)
- Lower body (``Z_local = 0.0 -> 10.0 mm``): ``R = 5.0 mm`` (matches the
  generic 10.0 mm spring pocket envelope)
- Upper 45 deg transition (``Z_local = 10.0 -> 11.4 mm``, world
  ``18.50 -> 19.90 mm``): self-supporting taper to ``R = 3.60 mm`` clearing the
  mount's ``Z = 20.20 mm`` ceiling with 0.30 mm axial margin
- Upper neck (``Z_local = 11.4 -> 12.0 mm``, world ``19.90 -> 20.50 mm``):
  ``R = 3.60 mm`` barrel engaging the mount's ``R = 3.75 mm`` top exit bore
- Bottom face: SG90 press-fit spline socket
- Top face: 8.0 mm deep Lego Technic cross-axle bore

Printed orientation: bottom (spline-socket face) flat on the bed.
No supports needed.
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego_adapters.servos.cam_utils import SPRING_OD
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class Shaft:
    """Rigid servo-to-Lego axle adapter."""

    HEIGHT: float              = 12.0                 # mm
    OUTER_R: float             = SPRING_OD / 2.0      # 5.0 mm
    NECK_R: float              = 3.6                  # clears ServoMountBase R=3.75 exit bore
    NECK_HEIGHT: float         = 0.6                  # Z_local 11.4 -> 12.0 (world 19.9 -> 20.5)
    SPLINE_SOCKET_DEPTH: float = 2.75                 # mm
    SPLINE_BORE_R: float       = 2.3                  # Ø 4.6 mm
    SHAFT_BORE_R: float        = 1.5                  # central through-bore
    AXLE_HOLE_DEPTH: float     = 8.0                  # mm

    def __init__(
        self,
        height: float              = HEIGHT,
        outer_r: float             = OUTER_R,
        spline_socket_depth: float = SPLINE_SOCKET_DEPTH,
        spline_bore_r: float       = SPLINE_BORE_R,
        shaft_bore_r: float        = SHAFT_BORE_R,
        axle_hole_depth: float     = AXLE_HOLE_DEPTH,
        neck_r: float              = NECK_R,
        neck_height: float         = NECK_HEIGHT,
    ) -> None:
        self.height              = height
        self.outer_r             = outer_r
        self.spline_socket_depth = spline_socket_depth
        self.spline_bore_r       = spline_bore_r
        self.shaft_bore_r        = shaft_bore_r
        self.axle_hole_depth     = axle_hole_depth
        if neck_height < 0.0:
            raise ValueError(f"neck_height must be >= 0, got {neck_height}")
        self.neck_r              = neck_r
        self.neck_height         = neck_height

        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        bd = require_build123d("Shaft")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # Outer revolved profile: full outer_r body tapering at 45 deg to neck_r
        # below the mount's Z=20.20 ceiling so the upper barrel exits cleanly
        # through the R=3.75 mm top bore without interfering with the ceiling.
        taper_h = max(0.0, self.outer_r - self.neck_r)
        if taper_h > 1e-6 and self.height > taper_h + self.neck_height + 1e-6:
            z_taper_end = self.height - self.neck_height
            z_taper_start = z_taper_end - taper_h
            pts = [
                (0.0, 0.0),
                (self.outer_r, 0.0),
                (self.outer_r, z_taper_start),
                (self.neck_r, z_taper_end),
            ]
            if self.neck_height > 1e-6:
                pts.append((self.neck_r, self.height))
            pts.append((0.0, self.height))
            wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
            part = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
        else:
            part = Solid.from_native(
                bd.Cylinder(radius=self.outer_r, height=self.height, align=align_min)
            )

        # Bottom spline socket
        spline_socket = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.1)
            * bd.Cylinder(
                radius=self.spline_bore_r,
                height=self.spline_socket_depth + 0.1,
                align=align_min,
            )
        )
        part = part.cut(spline_socket)

        # Central screw clearance bore
        screw_bore = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.1)
            * bd.Cylinder(
                radius=self.shaft_bore_r,
                height=self.height + 0.2,
                align=align_min,
            )
        )
        part = part.cut(screw_bore)

        # Top Lego cross-axle hole
        axle_hole = TechnicAxleHole(depth=self.axle_hole_depth)
        cutter = (
            axle_hole.solid
            .rotate("Z", 45.0)
            .translate((0.0, 0.0, self.height - self.axle_hole_depth))
        )
        part = part.cut(cutter)
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    @property
    def solid(self) -> Solid:
        return self._solid

    def to_cutter(
        self,
        profile: ProfileSpec = None,
        *,
        clearance: float | None = None,
        extend_up: float = 0.0,
        extend_down: float = 0.0,
    ) -> Solid:
        """Return a simplified solid for boolean cuts, expanded by clearance.

        When ``clearance`` is ``None``, the radial clearance is resolved from
        ``profile`` via :func:`~vibe_cading.print_settings.resolve_profile`
        (``free.radial``, equal to ``0.15 mm`` under ``fdm_standard``).
        Passing an explicit ``clearance`` overrides the profile.

        This omits the internal spline socket and axle hole so that cutting
        from a mount leaves a clean, hollow cylindrical bore. The cutter is
        extended slightly along Z to ensure clean boolean operations.
        """
        bd = require_build123d("Shaft")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        radial = (
            resolve_profile(profile).free.radial
            if clearance is None
            else float(clearance)
        )
        return Solid.from_native(
            bd.Pos(0.0, 0.0, -0.1 - extend_down)
            * bd.Cylinder(
                radius=self.outer_r + radial,
                height=self.height + 0.2 + extend_up + extend_down,
                align=align_min,
            )
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default rigid Shaft (servo-to-Lego axle adapter)."""
        shaft = cls(**kwargs)
        return [(shaft.solid, "Rigid Shaft", "silver")]
