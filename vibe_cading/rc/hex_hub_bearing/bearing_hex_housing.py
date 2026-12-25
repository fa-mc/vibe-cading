# SPDX-License-Identifier: Apache-2.0

"""MR85-2RS bearing-bore housing cylinder — the other component of the fused
hex-hub + bearing-housing assembly (see
:mod:`vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing`).

Coordinate system
------------------
Z = 0                    : bottom (non-mating, axle-entry) face.
Z = ``bearing_width``    : top (mating) face — plain flat, no register feature.
Centred at X = 0, Y = 0 on the shared rotation axis.

Design intent
-------------
A plain cylinder sized to house one MR85-2RS ball bearing
(5 x 8 x 2.5 mm ID x OD x width), reusing
:meth:`vibe_cading.mechanical.bearings.Bearing.outer_pocket` (design brief
D4/D6) rather than hand-rolling a clearance-added circle.  Defaults to
``press`` fit grade (retains the steel outer race against creep inside a
rotating hub) and accepts ``bearing_fit`` (``"press"``, ``"free"``, or
``"slip"``) so both ends of the assembly seat the identical bearing the
same way.  No register/spigot feature — per the approved design brief
(``docs/design_plans/2026-08-25-rc-hex-hub-bearing_design.md``, D2a Round 2),
this class is normally consumed as one half of
:class:`~vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing`.
It remains independently buildable/exportable per the project's Multi-Part
Assemblies rule.
"""

from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.bearings import MR85_ID, MR85_OD, MR85_W, Bearing
from vibe_cading.print_settings import ProfileSpec, resolve_profile

_API_RELATIONS = {
    "BearingHexHousing": {
        "related_classes": ["HexHubWithBearing", "HexHubNut"],
        "mating_plane": (
            "Z=0 bottom axle-entry face, Z=bearing_width flat top mating face "
            "(fuses to HexHubNut bottom at Z=0)"
        ),
    },
}


class BearingHexHousing:
    """Cylindrical housing sized to house one MR85-2RS bearing.

    Parameters
    ----------
    housing_od : float
        Outer diameter of the housing cylinder (mm).  Default 12.0 mm.
    bearing_id : float
        Bearing inner (shaft) diameter (mm).  Default 5.0 mm for MR85-2RS.
        Not consumed by the housing's own cut geometry (the housing only
        cuts the bearing's OD envelope) — recorded because it fully
        identifies the bearing and is forwarded to :class:`Bearing`.
    bearing_od : float
        Bearing outer diameter (mm).  Default 8.0 mm for MR85-2RS —
        the nominal size the housing's pocket is cut around.
    bearing_width : float
        Axial width of the bearing (mm), also the housing's own total
        height (design brief: matches the bearing width exactly, so the
        bearing sits flush both faces with no overhang).  Default 2.5 mm.
    profile : ProfileSpec
        Tolerance profile or profile name resolved via
        :func:`vibe_cading.print_settings.resolve_profile`. ``None``
        uses the globally-configured default.
    bearing_fit : Literal["press", "free", "slip"]
        Fit grade applied to the bearing pocket (radial + axial).
        Defaults to ``"press"`` so the bearing's outer race stays locked
        to the rotating hub; pass ``"free"`` or ``"slip"`` for looser
        drop-in seating.
    """

    def __init__(
        self,
        housing_od: float = 12.0,
        bearing_id: float = MR85_ID,
        bearing_od: float = MR85_OD,
        bearing_width: float = MR85_W,
        profile: ProfileSpec = None,
        bearing_fit: Literal["press", "free", "slip"] = "press",
    ) -> None:
        self.housing_od = float(housing_od)
        self.bearing_id = float(bearing_id)
        self.bearing_od = float(bearing_od)
        self.bearing_width = float(bearing_width)
        self.bearing_fit: Literal["press", "free", "slip"] = bearing_fit
        self._prof = resolve_profile(profile)
        self._solid: Solid = self._build()

    # ── Build ───────────────────────────────────────────────────────────

    def _build(self) -> Solid:
        bd = require_build123d("BearingHexHousing")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        bearing = Bearing(self.bearing_id, self.bearing_od, self.bearing_width)

        # ── 1. Plain cylinder (Z = 0 -> bearing_width) ──────────────────
        housing = Solid.from_native(
            bd.Cylinder(
                radius=self.housing_od / 2.0,
                height=self.bearing_width,
                align=align_min,
            )
        )

        # ── 2. Bearing pocket, configurable fit-grade clearance, through-cut
        # Bearing.outer_pocket() extrudes one-sided from Z = 0 to
        # Z = thickness + grade.axial (bearings.py:110-116).  Applied
        # directly to a housing also built from Z = 0, the cutter's
        # *bottom* face would be exactly coincident with the housing's
        # bottom face -- the "coincident planar face" pitfall (see project
        # Known Modelling Pitfalls: Blind Holes / Internal Geometry
        # Under-visibility).  Because this pocket is a through-cut (both
        # faces are functionally entry faces), centre the grade's axial
        # overcut symmetrically across both faces by translating the
        # cutter down by half the axial allowance before cutting
        # (design brief D4).
        raw_pocket = bearing.outer_pocket(profile=self._prof, fit=self.bearing_fit)
        axial_allowance = getattr(self._prof, self.bearing_fit).axial
        pocket = raw_pocket.translate((0.0, 0.0, -axial_allowance / 2.0))
        housing = housing.cut(pocket)

        assert housing.solid_count == 1, (
            "BearingHexHousing: expected a single contiguous solid."
        )
        return housing

    @property
    def solid(self) -> Solid:
        """The bearing housing solid.  Z = 0 is the bottom (axle-entry) face."""
        return self._solid
