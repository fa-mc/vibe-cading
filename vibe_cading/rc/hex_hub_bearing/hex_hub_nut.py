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

_API_RELATIONS = {
    "HexHubNut": {
        "related_classes": ["HexHubWithBearing", "BearingHexHousing"],
        "mating_plane": (
            "Z=0 flat bottom mating face (fuses to BearingHexHousing top), "
            "Z=thickness outward chamfered hex & blind bearing pocket"
        ),
    },
}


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
    rib_protrusion : float
        Optional radial protrusion (mm) of 6 smooth vertical compliant ribs
        centered on the 6 hex flats, with 45-degree bottom and top lead-in
        ramps (effective width across opposite ribs is
        ``hex_across_flats + 2 * rib_protrusion``).  Useful for elastic,
        zero-slop wheel engagement in semi-rigid filaments such as TPU 72D.
        Default ``0.0`` mm (disabled).
    rib_radius : float
        Revolved lobe radius (mm) for the compliant flat ribs when
        ``rib_protrusion > 0``.  Must exceed ``rib_protrusion + 0.08`` so
        the 45-degree lead-in ramps bury cleanly inside the hex flats, and
        the resulting lobe chord width must fit within a single hex flat.
        Default ``1.2`` mm.
    support_free : bool
        When ``True``, replaces the flat bottom hex chamfer with a 45-degree
        envelope taper tucking the hex corners inside a 12 mm housing
        cylinder, and cuts a 45-degree internal conical transition from the
        bottom bearing pocket diameter up to the center bore — eliminating
        all unbridged ceilings for 100% support-free upright FDM printing.
        Default ``False`` (preserves the original flat-bottom seam geometry).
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
        rib_protrusion: float = 0.0,
        rib_radius: float = 1.2,
        support_free: bool = False,
    ) -> None:
        self.hex_across_flats = float(hex_across_flats)
        self.thickness = float(thickness)
        self.bore_diameter = float(bore_diameter)
        self.bearing_od = float(bearing_od)
        self.bearing_width = float(bearing_width)
        self.hex_chamfer = float(hex_chamfer)
        self.bearing_fit: Literal["press", "free", "slip"] = bearing_fit
        self.rib_protrusion = float(rib_protrusion)
        self.rib_radius = float(rib_radius)
        self.support_free = bool(support_free)
        if self.rib_protrusion < 0.0:
            raise ValueError(
                f"HexHubNut: rib_protrusion ({self.rib_protrusion}) must be >= 0."
            )
        if self.rib_protrusion > 0.0:
            if self.rib_radius <= self.rib_protrusion + 0.08:
                raise ValueError(
                    f"HexHubNut: rib_radius ({self.rib_radius}) must be greater "
                    f"than rib_protrusion + 0.08 ({self.rib_protrusion + 0.08:.3f})."
                )
            # Half-chord where the lobe circle intersects the hex flat must stay
            # inside the chamfered flat half-width (AF / (2 * sqrt(3)) - hex_chamfer)
            # so ribs stay strictly on their flat and never bleed onto corners.
            d_center = self.rib_radius - self.rib_protrusion
            half_chord = math.sqrt(max(0.0, self.rib_radius**2 - d_center**2))
            flat_half_w = self.hex_across_flats / (2.0 * math.sqrt(3.0)) - self.hex_chamfer
            if half_chord >= flat_half_w:
                raise ValueError(
                    f"HexHubNut: rib_radius ({self.rib_radius}) with "
                    f"rib_protrusion ({self.rib_protrusion}) yields rib half-width "
                    f"({half_chord:.3f} mm) >= chamfered hex flat half-width "
                    f"({flat_half_w:.3f} mm)."
                )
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
        r_hex = self._hex_circumdia / 2.0
        hex_wire = bd.RegularPolygon(
            radius=r_hex, side_count=6, rotation=0.0
        ).wire()
        part = Solid.from_native(
            bd.extrude(bd.Face(hex_wire), amount=self.thickness, dir=(0.0, 0.0, 1.0))
        )

        # ── 2. Support-free bottom envelope (outer body only) ───────────
        bot_margin = self.hex_chamfer
        if self.support_free:
            # Chamfer vertical hex corners before trimming the bottom with
            # a 45-deg envelope cone so narrow corner facets don't collide
            # with a large bottom chamfer; top_edges are chamfered *after*
            # cutting the blind bearing pocket in step 6 so the pocket's
            # entry lip keeps its chamfer lead-in.
            if self.hex_chamfer > 0:
                b_solid = bd.Solid(part.to_ocp())
                b_solid = b_solid.chamfer(
                    self.hex_chamfer, None, b_solid.edges().filter_by(bd.Axis.Z)
                )
                part = Solid.from_native(b_solid)

            r_base = min(5.95, self.hex_across_flats / 2.0 - 0.05)
            bot_chamfer = max(0.0, round(r_hex - (r_base - 0.10) + 0.05, 3))
            if bot_chamfer >= self.thickness:
                raise ValueError(
                    "HexHubNut: support_free bottom taper height "
                    f"({bot_chamfer:.3f} mm) must be less than thickness "
                    f"({self.thickness:.3f} mm)."
                )
            if bot_chamfer > 0.0:
                env_bot = Solid.from_native(
                    bd.Cone(
                        bottom_radius=r_base,
                        top_radius=r_base + bot_chamfer,
                        height=bot_chamfer,
                        align=align_min,
                    )
                )
                env_top = Solid.from_native(
                    bd.Pos(0.0, 0.0, bot_chamfer)
                    * bd.Cylinder(
                        radius=r_hex + self.rib_protrusion + 2.0,
                        height=self.thickness - bot_chamfer + 1.0,
                        align=align_min,
                    )
                )
                part = part.intersect(env_bot.union(env_top))
                bot_margin = bot_chamfer

        # ── 3. Through-bore, free-fit clearance ─────────────────────────
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Cylinder(
                radius=self._bore_dia / 2.0,
                height=self.thickness + 2.0,
                align=align_min,
            )
        )
        part = part.cut(bore)

        # ── 4. Support-free 45-deg internal cone (bottom pocket -> bore) ─
        if self.support_free and self._pocket_dia > self._bore_dia:
            r_big = self._pocket_dia / 2.0
            r_small = self._bore_dia / 2.0
            eps_z = 0.05
            cone_h = (r_big + eps_z) - r_small
            web_h = self.thickness - self._pocket_depth
            if cone_h - eps_z >= web_h:
                raise ValueError(
                    "HexHubNut: support_free internal cone height "
                    f"({cone_h - eps_z:.3f} mm) must be less than the middle web "
                    f"thickness ({web_h:.3f} mm)."
                )
            cone = Solid.from_native(
                bd.Pos(0.0, 0.0, -eps_z)
                * bd.Cone(
                    bottom_radius=r_big + eps_z,
                    top_radius=r_small,
                    height=cone_h,
                    align=align_min,
                )
            )
            part = part.cut(cone)

        # ── 5. Hex-side bearing pocket, blind, configurable fit clearance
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

        # ── 6. Chamfer hex + bearing-pocket entry edges ─────────────────
        # Selects every edge lying entirely in the bottom / top plane --
        # the 6 hex perimeter edges on both faces, the bore's bottom entry
        # edge (<Z, skipped when support_free=True), and the bearing
        # pocket's top entry edge (>Z, applied in both modes).
        if self.hex_chamfer > 0:
            b_solid = bd.Solid(part.to_ocp())
            if not self.support_free:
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

        # ── 7. Optional compliant flat ribs (6 revolved lobes, 45-deg ramps)
        # Clipped to the outer half-space beyond `hex_across_flats/2 - 0.5`
        # along each flat's outward normal so the revolved lobe can never
        # intrude into the bearing pocket, through-bore, or opposite flats.
        if self.rib_protrusion > 0.0:
            flat_r = self.hex_across_flats / 2.0
            rib_center_r = flat_r - (self.rib_radius - self.rib_protrusion)
            r_flush = self.rib_radius - self.rib_protrusion - 0.08
            lead_h = self.rib_protrusion + 0.08
            z_bot = bot_margin + 0.05
            z_top = self.thickness - self.hex_chamfer - 0.05
            if z_top - z_bot <= 2.0 * lead_h:
                raise ValueError(
                    "HexHubNut: insufficient flat height between chamfers "
                    f"({z_top - z_bot:.3f} mm) for compliant ribs with "
                    f"lead-in height {lead_h:.3f} mm."
                )
            pts = [
                (0.0, z_bot),
                (r_flush, z_bot),
                (self.rib_radius, z_bot + lead_h),
                (self.rib_radius, z_top - lead_h),
                (r_flush, z_top),
                (0.0, z_top),
            ]
            wire = bd.Wire.make_polygon(
                [bd.Vector(x, 0.0, z) for x, z in pts]
                + [bd.Vector(0.0, 0.0, z_bot)]
            )
            rib_proto = bd.revolve(bd.Face(wire), axis=bd.Axis.Z)
            # Clipping 60-deg sector prism in local flat frame (outward along
            # +X): keep only material at X >= clip_x0 AND
            # |Y| <= min(X / sqrt(3), chamfered flat half-width) so the
            # revolved lobe can never intrude into the bearing pocket,
            # through-bore, adjacent 60-deg flats, or corner bevel chamfers
            # even at large valid rib_radius.
            clip_x0 = max(
                self._pocket_dia / 2.0 + 0.10,
                flat_r - 0.50,
            )
            clip_x1 = flat_r + self.rib_protrusion + 1.0
            tan30 = 1.0 / math.sqrt(3.0)
            flat_half_w = self.hex_across_flats / (2.0 * math.sqrt(3.0)) - self.hex_chamfer
            y0 = min(clip_x0 * tan30, flat_half_w)
            y1 = min(clip_x1 * tan30, flat_half_w)
            sector_pts = [
                bd.Vector(clip_x0, -y0, z_bot - 0.5),
                bd.Vector(clip_x1, -y1, z_bot - 0.5),
                bd.Vector(clip_x1, y1, z_bot - 0.5),
                bd.Vector(clip_x0, y0, z_bot - 0.5),
            ]
            sector_wire = bd.Wire.make_polygon(sector_pts + [sector_pts[0]])
            clip_sector = Solid.from_native(
                bd.extrude(
                    bd.Face(sector_wire),
                    amount=(z_top - z_bot) + 1.0,
                    dir=(0.0, 0.0, 1.0),
                )
            )
            clipped_proto = Solid.from_native(
                bd.Pos(rib_center_r, 0.0, 0.0) * rib_proto
            ).intersect(clip_sector)
            for deg in (30.0, 90.0, 150.0, 210.0, 270.0, 330.0):
                rib = clipped_proto.rotate("Z", deg)
                part = part.union(rib)

        assert part.solid_count == 1, (
            "HexHubNut: expected a single contiguous solid."
        )
        return part

    @property
    def solid(self) -> Solid:
        """The hex hub nut solid.  Z = 0 is the bottom (mating) face."""
        return self._solid
