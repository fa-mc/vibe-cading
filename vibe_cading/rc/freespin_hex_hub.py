# SPDX-License-Identifier: Apache-2.0

"""12 mm hex free-spinning wheel hub for RC cars (front axle / non-driven).

.. deprecated::
    Superseded by
    :class:`vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing`,
    which models the same "12 mm hex + MR85-2RS bearing" family as two
    independently-buildable component classes (:class:`~vibe_cading.rc.hex_hub_bearing.hex_hub_nut.HexHubNut`,
    :class:`~vibe_cading.rc.hex_hub_bearing.bearing_hex_housing.BearingHexHousing`)
    fused into one printed body, with tolerance-profile-driven fit grades on
    both the axle-clearance bore and the bearing pocket (see
    ``docs/design_plans/2026-08-25-rc-hex-hub-bearing_design.md``). This
    class is kept for backward compatibility (superseded by
    ``HexHubWithBearing`` in the public ``build.toml`` example preset registry)
    and may be removed in a future release. New designs should use
    ``HexHubWithBearing`` instead.

Coordinate system
-----------------
Z = 0            : bottom face (inner bearing seat — knuckle side)
Z = ``height``   : top face (outer bearing seat — wheel side)
Hub centred at X = 0, Y = 0.

Design intent
-------------
This is a **free-spinning** hub: the hub body rotates around a *fixed* axle
on two MR85-2RS ball bearings (OD 8 mm, ID 5 mm, width 2.5 mm), one seated
at each end.  The axle does not rotate and is not driven — it is typically a
stub axle pressed or bolted into a steering knuckle.  The 6 mm centre bore
provides free running clearance for the 5 mm stub axle while transferring
radial and axial wheel loads through the two bearings.

This arrangement is standard on the non-driven front wheels of 2WD RWD RC
cars (e.g. buggies, truggies) where no torque needs to be transmitted to the
front axle.  It is distinct from the driven rear hubs found on the same cars,
which bind to a rotating dogbone or hex drive shaft.

The outer profile is a regular hexagon with ``hex_across_flats`` measured
flat-to-flat — the "12 mm hex" standard used by most 1:10-scale RC wheels.
"""

from __future__ import annotations

import math
import warnings

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.bearings import MR85_OD, MR85_W, Bearing
from vibe_cading.print_settings import ProfileSpec, resolve_profile


class FreespinHexHub:
    """12 mm hex free-spinning wheel hub for RC front axles (non-driven).

    .. deprecated::
        Superseded by
        :class:`vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing`.
        Kept for backward compatibility with legacy callers; may be removed in
        a future release. Instantiating this class emits a
        :class:`DeprecationWarning`.

    The hub body rotates freely around a fixed stub axle on two MR85-2RS
    ball bearings, one seated in each end face.  This is the standard
    front-wheel arrangement on 2WD RWD 1:10-scale RC cars: the axle is
    static and the hub (with wheel attached) spins on the bearings.

    The outer profile is a hexagonal prism — the "12 mm hex" interface
    accepted by most 1:10-scale RC wheels.

    Parameters
    ----------
    hex_across_flats : float
        Hex outer profile measured flat-to-flat (mm).  Default 12.0 mm
        matches the standard RC 1:10-scale wheel hex mounting system.
    height : float
        Total axial length of the hub (mm).  Default 16.0 mm.
    bearing_od : float
        Outer diameter of the bearing (mm).  Default 8.0 mm for MR85-2RS.
    bearing_width : float
        Axial width of the bearing (mm).  Default 2.5 mm for MR85-2RS.
    bore_diameter : float
        Centre bore diameter (mm).  Provides free running clearance around
        the fixed stub axle; default 6.0 mm gives ~0.5 mm radial clearance
        on a 5 mm axle.  The bore does *not* transmit torque.
    hex_chamfer : float
        Chamfer size applied to all sharp edges of the hex prism (mm).
        Breaks the 6 vertical corners and the 12 perimeter edges on the
        top and bottom faces.  Default 0.5 mm.
    profile : ProfileSpec
        Tolerance profile or profile name resolved via
        :func:`vibe_cading.print_settings.resolve_profile`. ``None``
        uses the globally-configured default (``PRINT_PROFILE``
        env var, falling back to ``fdm_standard``).

        The bearing pocket uses **free_fit** radial clearance so the
        bearing drops in and pops out by hand on a typical FDM print.
        Switch to ``slip_fit`` for a snugger seat, or ``press_fit`` for
        an interference fit.
    """

    def __init__(
        self,
        hex_across_flats: float = 12.0,
        height: float = 16.0,
        bearing_od: float = MR85_OD,
        bearing_width: float = MR85_W,
        bore_diameter: float = 6.0,
        hex_chamfer: float = 0.5,
        profile: ProfileSpec = None,
    ) -> None:
        warnings.warn(
            "FreespinHexHub is deprecated and superseded by "
            "vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing; "
            "it may be removed in a future release.",
            DeprecationWarning,
            stacklevel=2,
        )
        self.hex_across_flats = float(hex_across_flats)
        self.height           = float(height)
        self.bearing_od       = float(bearing_od)
        self.bearing_width    = float(bearing_width)
        self.bore_diameter         = float(bore_diameter)
        self.hex_chamfer      = float(hex_chamfer)
        self._prof            = resolve_profile(profile)
        self._solid: Solid    = self._build()

    # ── Derived geometry ───────────────────────────────────────────────────

    @property
    def _hex_circumdia(self) -> float:
        """Circumscribed circle diameter (vertex-to-vertex) of the hex (mm).

        CadQuery's ``polygon(nSides, diameter)`` uses the circumscribed
        diameter (tip-to-tip), so we convert from the user-facing
        across-flats measurement:
            AF = circumdia × cos(30°)  →  circumdia = AF / cos(30°)
        """
        return self.hex_across_flats / math.cos(math.radians(30))

    @property
    def _pocket_dims(self) -> tuple[float, float]:
        """(diameter, depth) for the bearing pocket, in mm.

        Delegates to :meth:`~vibe_cading.mechanical.bearings.Bearing.blind_pocket_dims`
        (``free`` fit, default 0.5 mm proud margin) -- the shared formula
        also used by :class:`~vibe_cading.rc.hex_hub_bearing.hex_hub_nut.HexHubNut`.
        ``free.radial`` gives ~0.3 mm total diameter play on ``fdm_standard``
        — enough for the bearing to drop in and pop out by hand without
        press-fitting tools; ``free.axial`` plus the proud margin prevent
        the bearing face from binding against the pocket floor.
        """
        return Bearing.blind_pocket_dims(
            self.bearing_od, self.bearing_width, profile=self._prof
        )

    @property
    def _pocket_dia(self) -> float:
        """Bearing pocket inner diameter after applying free-fit clearance (mm)."""
        return self._pocket_dims[0]

    @property
    def _pocket_depth(self) -> float:
        """Bearing pocket axial depth (mm)."""
        return self._pocket_dims[1]

    # ── Build ──────────────────────────────────────────────────────────────

    def _build(self) -> Solid:
        bd = require_build123d("FreespinHexHub")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # ── 1. Hexagonal prism (Z = 0 → height) ───────────────────────────
        hex_wire = bd.RegularPolygon(
            radius=self._hex_circumdia / 2.0, side_count=6, rotation=0.0
        ).wire()
        part = Solid.from_native(
            bd.extrude(bd.Face(hex_wire), amount=self.height, dir=(0.0, 0.0, 1.0))
        )

        # ── 2. Centre bore (through) ───────────────────────────────────────
        # The bore must be strictly wider than the shaft so it spins freely;
        # bore_diameter defaults to 6 mm for a 5 mm shaft (0.5 mm radial clearance).
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Cylinder(
                radius=self.bore_diameter / 2.0,
                height=self.height + 2.0,
                align=align_min,
            )
        )
        part = part.cut(bore)

        # ── 3. Bearing pocket – bottom (Z = 0, cuts in +Z direction) ──────
        bot_pocket = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Cylinder(
                radius=self._pocket_dia / 2.0,
                height=self._pocket_depth + 1.0,
                align=align_min,
            )
        )
        part = part.cut(bot_pocket)

        # ── 4. Bearing pocket – top (Z = height, cuts in −Z direction) ────
        top_pocket = Solid.from_native(
            bd.Pos(0.0, 0.0, self.height - self._pocket_depth)
            * bd.Cylinder(
                radius=self._pocket_dia / 2.0,
                height=self._pocket_depth + 1.0,
                align=align_min,
            )
        )
        part = part.cut(top_pocket)

        # ── 5. Chamfer all sharp hex edges ────────────────────────────────
        # Vertical (|Z) edges first, then bottom (<Z) and top (>Z) perimeter
        # edges (matching CadQuery's edges("|Z") -> edges("<Z") -> edges(">Z")
        # sequence, including the bearing-pocket entry openings).
        if self.hex_chamfer > 0:
            b_solid = bd.Solid(part.to_ocp())
            b_solid = b_solid.chamfer(
                self.hex_chamfer, None, b_solid.edges().filter_by(bd.Axis.Z)
            )
            bot_edges = [
                e
                for e in b_solid.edges()
                if abs(e.bounding_box().min.Z) < 1e-5
                and abs(e.bounding_box().max.Z) < 1e-5
            ]
            b_solid = b_solid.chamfer(self.hex_chamfer, None, bot_edges)
            top_edges = [
                e
                for e in b_solid.edges()
                if e.bounding_box().min.Z > self.height - 1e-5
                and e.bounding_box().max.Z > self.height - 1e-5
            ]
            b_solid = b_solid.chamfer(self.hex_chamfer, None, top_edges)
            part = Solid.from_native(b_solid)

        assert part.solid_count == 1, (
            "FreespinHexHub: expected a single contiguous solid — check pocket "
            "depth vs. total height."
        )
        return part

    @property
    def solid(self) -> Solid:
        """The free-spinning hex hub solid.  Z = 0 is the bottom bearing seat face."""
        return self._solid
