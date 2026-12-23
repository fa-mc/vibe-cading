# SPDX-License-Identifier: Apache-2.0

"""12 mm RC hex-wheel-adapter nut — one component of the fused hex-hub +
bearing-housing assembly (see :mod:`vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing`).

Coordinate system
------------------
Z = 0                : bottom (mating) face — plain flat, no register feature.
Z = ``thickness``    : top face — outward-facing chamfered hex, wheel-hex interface.
Centred at X = 0, Y = 0 on the hex prism's own rotation axis.

Design intent
-------------
A standard 1:10-scale RC "12 mm hex" wheel-hub adapter: a hexagonal prism
with a through-bore for a shaft/axle to pass through, plus a blind bearing
pocket sunk into its outward (top) face so it seats the *same* MR85-2RS
bearing that :class:`~vibe_cading.rc.hex_hub_bearing.bearing_hex_housing.BearingHexHousing`
seats on the shaft side.  The pocket is blind (not through) because the
bottom face is the union seam with the housing and must stay flat; it
follows :class:`~vibe_cading.rc.freespin_hex_hub.FreespinHexHub`'s existing
blind-pocket convention (bore cut through-all first at the narrower shaft-
clearance diameter, then the wider bearing-OD pocket cut blind from the
outward face, so the bore's end is swallowed by — and centred within — the
pocket floor).  No register/spigot feature — per the approved design brief
(``docs/design_plans/2026-08-25-rc-hex-hub-bearing_design.md``, D2a Round 2),
this class is normally consumed as one half of
:class:`~vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing`,
which ``.union()``s it flush against the housing.
It remains independently buildable/exportable per the project's Multi-Part
Assemblies rule.
"""

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.bearings import MR85_OD, MR85_W, Bearing
from vibe_cading.print_settings import ProfileSpec, resolve_profile


class HexHubNut:
    """12 mm hex wheel-hub adapter nut with a free-fit through-bore and a
    blind hex-side bearing pocket.

    Parameters
    ----------
    hex_across_flats : float
        Hex outer profile measured flat-to-flat (mm).  Default 12.0 mm —
        the standard RC 1:10-scale wheel hex mounting convention.
    thickness : float
        Axial thickness of the hex prism (mm).  Default 6.0 mm.
    bore_diameter : float
        Nominal centre bore diameter (mm) for the shaft/axle to pass
        through.  Default 6.0 mm (design brief D8, Round 4 correction —
        was 4.0 mm).  The *printed* bore is wider — see :attr:`_bore_dia`.
        Note (design brief D8, revised Round 4): this now matches
        :class:`~vibe_cading.rc.freespin_hex_hub.FreespinHexHub`'s
        established convention — a generous free-running-clearance bore
        around a single uniform 5 mm-nominal stub axle.  The MR85-2RS
        bearing that :class:`BearingHexHousing` seats carries the axle via
        its 5 mm ID (a slip fit on the bearing's *inner* race); this bore
        never contacts the axle at all, it just needs clearance to pass
        through.  There is no stepped/shouldered-shaft assumption.
    bearing_od : float
        Outer diameter of the hex-side bearing (mm).  Default 8.0 mm for
        MR85-2RS — the same bearing seated on the shaft side by
        :class:`BearingHexHousing`.
    bearing_width : float
        Axial width of the hex-side bearing (mm).  Default 2.5 mm for
        MR85-2RS.  Only used to size the pocket's depth (see
        :attr:`_pocket_depth`) — this pocket is blind, so unlike
        :class:`BearingHexHousing` it does not also set the part's own
        overall thickness.
    hex_chamfer : float
        Chamfer size applied to all sharp hex edges (mm).  Default 0.5 mm,
        matching :class:`~vibe_cading.rc.freespin_hex_hub.FreespinHexHub`'s
        existing default for visual/print-edge consistency across the
        RC-hex-part family.
    profile : ProfileSpec
        Tolerance profile or profile name resolved via
        :func:`vibe_cading.print_settings.resolve_profile`. ``None``
        uses the globally-configured default.  The through-bore always
        uses ``free`` fit grade so the shaft/axle passes through loosely
        (design brief D5); the bearing pocket uses ``bearing_fit``.
    bearing_fit : Literal["press", "free", "slip"]
        Fit grade applied to the hex-side blind bearing pocket (radial +
        axial).  Defaults to ``"press"`` so the bearing's outer race
        stays locked to the rotating hub; pass ``"free"`` or ``"slip"``
        for looser drop-in seating.
    """

    def __init__(
        self,
        hex_across_flats: float = 12.0,
        thickness: float = 6.0,
        bore_diameter: float = 6.0,
        bearing_od: float = MR85_OD,
        bearing_width: float = MR85_W,
        hex_chamfer: float = 0.5,
        profile: ProfileSpec = None,
        bearing_fit: Literal["press", "free", "slip"] = "press",
    ) -> None:
        self.hex_across_flats = float(hex_across_flats)
        self.thickness = float(thickness)
        self.bore_diameter = float(bore_diameter)
        self.bearing_od = float(bearing_od)
        self.bearing_width = float(bearing_width)
        self.hex_chamfer = float(hex_chamfer)
        self.bearing_fit: Literal["press", "free", "slip"] = bearing_fit
        self._prof = resolve_profile(profile)
        self._solid: Solid = self._build()

    # ── Derived geometry ────────────────────────────────────────────────

    @property
    def _hex_circumdia(self) -> float:
        """Circumscribed circle diameter (vertex-to-vertex) of the hex (mm).

        CadQuery's ``polygon(nSides, diameter)`` takes the circumscribed
        diameter (tip-to-tip); convert from the user-facing across-flats
        measurement: ``AF = circumdia * cos(30deg)``.
        """
        return self.hex_across_flats / math.cos(math.radians(30))

    @property
    def _bore_dia(self) -> float:
        """Printed through-bore diameter after applying ``free`` radial clearance (mm).

        ``free.radial`` is a half-extra allowance on radius; doubled here
        for the diameter, per design brief D5.
        """
        return self.bore_diameter + 2.0 * self._prof.free.radial

    @property
    def _pocket_dims(self) -> tuple[float, float]:
        """(diameter, depth) for the hex-side bearing pocket, in mm.

        Delegates to :meth:`~vibe_cading.mechanical.bearings.Bearing.blind_pocket_dims`
        with ``fit=self.bearing_fit`` (default ``"press"``, default 0.5 mm
        proud margin) — the shared formula also used by
        :class:`~vibe_cading.rc.freespin_hex_hub.FreespinHexHub`.
        """
        return Bearing.blind_pocket_dims(
            self.bearing_od,
            self.bearing_width,
            profile=self._prof,
            fit=self.bearing_fit,
        )

    @property
    def _pocket_dia(self) -> float:
        """Hex-side bearing pocket diameter after ``bearing_fit`` radial clearance (mm)."""
        return self._pocket_dims[0]

    @property
    def _pocket_depth(self) -> float:
        """Hex-side bearing pocket axial depth (mm)."""
        return self._pocket_dims[1]

    # ── Build ───────────────────────────────────────────────────────────

    def _build(self) -> Solid:
        if self._pocket_depth >= self.thickness:
            raise ValueError(
                "HexHubNut: bearing pocket depth "
                f"({self._pocket_depth:.3f} mm) must be less than the part "
                f"thickness ({self.thickness:.3f} mm), or the pocket would "
                "break through the bottom (union-seam) face."
            )

        bd = require_build123d("HexHubNut")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # ── 1. Hexagonal prism (Z = 0 -> thickness) ────────────────────
        hex_wire = bd.RegularPolygon(
            radius=self._hex_circumdia / 2.0, side_count=6, rotation=0.0
        ).wire()
        part = Solid.from_native(
            bd.extrude(bd.Face(hex_wire), amount=self.thickness, dir=(0.0, 0.0, 1.0))
        )

        # ── 2. Through-bore, free-fit clearance ─────────────────────────
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Cylinder(
                radius=self._bore_dia / 2.0,
                height=self.thickness + 2.0,
                align=align_min,
            )
        )
        part = part.cut(bore)

        # ── 3. Hex-side bearing pocket, blind, configurable fit clearance ──
        # Cut *after* the through-bore (narrower) so the pocket (wider)
        # swallows the bore's top opening, leaving the bore's end as a
        # smaller-diameter step centred in the pocket floor.
        pocket = Solid.from_native(
            bd.Pos(0.0, 0.0, self.thickness - self._pocket_depth)
            * bd.Cylinder(
                radius=self._pocket_dia / 2.0,
                height=self._pocket_depth + 1.0,
                align=align_min,
            )
        )
        part = part.cut(pocket)

        # ── 4. Chamfer all sharp hex edges ──────────────────────────────
        # Selects every edge lying entirely in the bottom / top plane --
        # the 6 hex perimeter edges on both faces, the bore's bottom entry
        # edge (<Z), and the bearing pocket's top entry edge (>Z).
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
                if e.bounding_box().min.Z > self.thickness - 1e-5
                and e.bounding_box().max.Z > self.thickness - 1e-5
            ]
            b_solid = b_solid.chamfer(self.hex_chamfer, None, top_edges)
            part = Solid.from_native(b_solid)

        assert part.solid_count == 1, (
            "HexHubNut: expected a single contiguous solid."
        )
        return part

    @property
    def solid(self) -> Solid:
        """The hex hub nut solid.  Z = 0 is the bottom (mating) face."""
        return self._solid
