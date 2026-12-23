# SPDX-License-Identifier: Apache-2.0

"""SpringSeatWasher — Part 3 of the FDM-optimized 3-lobe servo-saver assembly.

Converts :class:`~vibe_cading.lego_adapters.servos.shaft_body.ShaftBody`'s
self-supporting 44 deg conical flare into a dead-flat horizontal spring seat
at world ``Z = 14.40 mm``, giving a ``5.80 mm`` assembled rest spring gap up to
:class:`ServoMountBase`'s ``Z = 20.20 mm`` pocket ceiling (and ``4.40 mm`` min
compressed height at full ``1.40 mm`` cam lift -> ``+0.35 to +0.90 mm``
anti-bind margin for both ``1.0 x 10 x 8 mm`` and ``0.9 x 10 x 10 mm`` metric
compression springs).

Print orientation (``.solid``)
------------------------------
Flat spring-seat face on the print bed (``Z_print = 0``), mating inner cone
facing UP (``+Z``). Zero overhangs, zero bridges, zero floating islands, exact
5 x 0.20 mm layers (``1.00 mm`` tall), and thick rim/floor margins avoiding any
feather-edge sliver.

Preview via::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.servos.cam_utils import CAM_R_OUTER
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class SpringSeatWasher:
    """Part 3 — Conical-seat spring washer for the 3-lobe FDM servo saver.

    Print-frame cross-section (``Z_print = 0`` = flat spring seat on bed):

    - Outer cylinder: ``R = 4.95 mm`` (clears ``ServoMountBase`` ``R = 5.15 mm``
      pocket by 0.20 mm even in PETG), height ``1.00 mm`` (5 x 0.20 mm layers).
    - Inner bore: ``R = 3.90 mm`` (clears ``ShaftBody`` ``R = 3.60 mm`` barrel
      by 0.30 mm and supports 100% of ``OD 10 / ID 8.0-8.2 mm`` spring coils),
      cylindrical height ``0.80 mm`` (4 x 0.20 mm layers -> satisfies DfAM floor
      ``>= 4h`` everywhere).
    - Mating inner cone: ``Z_print = 0.80 -> 1.00 mm``, widening from ``R = 3.90``
      to ``R = 4.085 mm`` (~43 deg, self-centering on ``ShaftBody``'s 44 deg
      flare while leaving a sturdy flat rim with zero feather-edge sliver).

    Assembled world datum inside :class:`ServoMountBase`:
    call :meth:`assembled_solid` and translate to world ``Z = 13.40 mm``
    (bottom rim at ``13.40 mm``, dead-flat spring seat at ``Z = 14.40 mm``).

    Parameters
    ----------
    outer_r
        Outer radius of the washer (mm). Default ``CAM_R_OUTER`` (4.95).
    inner_bore_r
        Minimum inner bore radius at the flat spring-seat face (mm). Default 3.90.
    cone_outer_r
        Outer radius of the mating inner cone at the rim face (mm). Default 4.085.
    height
        Total axial height of the washer (mm). Default 1.00 (5 x 0.20 mm layers).
    cone_height
        Axial height of the mating inner cone (mm). Default 0.20 (leaving 0.80 mm
        cylindrical bore floor).
    shaft_r
        Nominal outer radius of the mating :class:`ShaftBody` barrel (mm).
        Default 3.60.
    profile
        Manufacturing tolerance profile resolved via :func:`resolve_profile`
        (guarantees ``effective_inner_bore_r >= shaft_r + free.radial``).
    """

    OUTER_R: float        = CAM_R_OUTER   # 4.95 mm
    INNER_BORE_R: float   = 3.9           # supports spring ID 8.0-8.2 mm; 0.80 mm floor over 44 deg flare
    CONE_OUTER_R: float   = 4.085         # ~43 deg mating cone; avoids feather-edge rim
    HEIGHT: float         = 1.0           # 5 x 0.20 mm FDM layers
    CONE_HEIGHT: float    = 0.2           # Z_print 0.80 -> 1.00 mm (assembled Z 13.60 -> 13.40 mm)
    SHAFT_R: float        = 3.6           # mating ShaftBody barrel radius
    SEATED_Z_BOTTOM: float = 13.4         # assembled world Z of washer bottom rim at rest
    SEATED_Z_TOP: float    = 14.4         # assembled world Z of dead-flat spring seat at rest

    def __init__(
        self,
        outer_r: float       = OUTER_R,
        inner_bore_r: float  = INNER_BORE_R,
        cone_outer_r: float  = CONE_OUTER_R,
        height: float        = HEIGHT,
        cone_height: float   = CONE_HEIGHT,
        shaft_r: float       = SHAFT_R,
        profile: ProfileSpec = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_r      = outer_r
        self.shaft_r      = shaft_r
        self.inner_bore_r = max(inner_bore_r, shaft_r + self.profile.free.radial)
        self.cone_outer_r = max(cone_outer_r, self.inner_bore_r)
        self.height       = height
        self.cone_height  = cone_height

        if self.outer_r <= self.cone_outer_r:
            raise ValueError(
                f"outer_r ({self.outer_r}) must be > cone_outer_r ({self.cone_outer_r})"
            )
        if self.height <= self.cone_height or self.cone_height < 0.0:
            raise ValueError(
                f"height ({self.height}) must be > cone_height ({self.cone_height}) >= 0"
            )

        self._solid: Solid = self._build_print()
        self._assembled_solid: Solid = self._to_assembled_orientation(self._solid)

    def _build_print(self) -> Solid:
        """Build washer in print orientation (flat spring seat on ``Z = 0``, cone UP)."""
        bd = require_build123d("SpringSeatWasher")
        z_cone_start = self.height - self.cone_height
        has_cone = (
            self.cone_height > 1e-6
            and self.cone_outer_r > self.inner_bore_r + 1e-6
        )
        pts = [
            (self.inner_bore_r, 0.0),
            (self.outer_r, 0.0),
            (self.outer_r, self.height),
        ]
        if has_cone:
            pts.extend([(self.cone_outer_r, self.height), (self.inner_bore_r, z_cone_start)])
        else:
            pts.append((self.inner_bore_r, self.height))
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        part = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _to_assembled_orientation(self, print_solid: Solid) -> Solid:
        """Flip 180 deg around X so inner cone faces ``-Z`` and flat spring seat is at ``Z = height``."""
        return print_solid.rotate("X", 180.0).translate((0.0, 0.0, self.height))

    @property
    def solid(self) -> Solid:
        """Print-ready solid (flat spring-seat face on bed ``Z = 0``, inner cone UP)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Assembled-orientation solid (inner cone facing ``-Z``, flat spring seat at ``Z = height``)."""
        return self._assembled_solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show SpringSeatWasher in print orientation (flat spring seat on bed)."""
        washer = cls(**kwargs)
        return [(washer.solid, "SpringSeatWasher", "silver")]
