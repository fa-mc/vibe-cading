# SPDX-License-Identifier: Apache-2.0

"""Shaft — Rigid, single-piece servo-to-Lego axle adapter.

This component is a "dumb" equivalent of the compliant servo-saver assembly.
It merges the geometry of ShaftCrown and ShaftBody (and the envelope of the
spring) into a single solid part for applications where break-away torque
protection is not needed.

Assembled dimensions identical to the saver:
- Total height: 12.0 mm
- Outer diameter: matches the AX31009 saver spring OD (10.03 mm)
- Bottom face: SG90 press-fit spline socket
- Top face: 8.0 mm deep Lego Technic axle bore

Printed orientation: bottom (spline-socket face) flat on the bed.
No supports needed.
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.servos.cam_utils import SPRING_OD
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class Shaft:
    """Rigid servo-to-Lego axle adapter."""

    HEIGHT: float              = 12.0                 # mm
    OUTER_R: float             = SPRING_OD / 2.0      # ~5.015 mm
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
    ) -> None:
        self.height              = height
        self.outer_r             = outer_r
        self.spline_socket_depth = spline_socket_depth
        self.spline_bore_r       = spline_bore_r
        self.shaft_bore_r        = shaft_bore_r
        self.axle_hole_depth     = axle_hole_depth

        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        bd = require_build123d("Shaft")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # Full solid main cylinder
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
        return part.cut(cutter)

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
        shaft = cls()
        return [(shaft.solid, "Rigid Shaft", "silver")]
