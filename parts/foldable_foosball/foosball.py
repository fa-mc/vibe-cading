# SPDX-License-Identifier: Apache-2.0

"""Parametric 2D-printed curved-face foldable foosball generator.

Architecture & Datums
---------------------
- **Origin & Print Frame:** ``(0, 0, 0)`` is the center of the central polar
  pentagon's flat inner base on the build plate (``Z = 0``), with ``+Z`` as the
  build direction.  When ``layout="pair"``, two identical 16-face half-nets are
  placed symmetrically along ``±X`` centered on ``(0, 0, 0)``.
- **Why 2D Folding Balances Weight:** A 32-face truncated icosahedron splits
  into two **identical 16-face hemispheres** (1 polar pentagon + 5 ring-1
  hexagons + 5 ring-2 pentagons + 5 ring-2 hexagons) with exact 5-fold
  rotational symmetry.  Printing every tile flat on ``Z = 0`` guarantees an
  identical layer stack across all 12 pentagons and across all 20 hexagons,
  placing the folded ball's center of mass strictly at ``(0, 0, 0)``.
- **True Spherical Outer Surface (+Z Curved Caps):** Each tile sits on its flat
  inner base at ``Z = 0``, flares outward along exact radial bevel planes
  (16.47° from vertical on pentagons; 20.91° on hexagons — well under FDM's 45°
  limit, requiring zero supports), and rises into an analytical spherical cap
  of radius ``ball_diameter / 2`` above the polyhedron chord plane
  ``Z = wall_thickness``.
- **Recessed Top Living-Hinge Bridges:** Each tile's upper perimeter is inset
  by ``seam_gap / 2``, maintaining ``>= seam_gap`` separation between adjacent
  tiles across all Z heights so domes never fuse during printing.  A thin
  ``hinge_thickness`` horizontal bridge spans ``seam_gap`` at
  ``Z ∈ [wall_thickness - hinge_thickness, wall_thickness]`` (strictly below
  the outer sphere radius) so the folded hinge tucks inside a soccer-ball panel
  seam groove while the lower beveled faces close tightly around the
  chord-plane pivot (with ~0.16–0.35 mm mid-hinge compliance depending on
  ``hinge_thickness``, filled when bonded).
- **Self-Aligning Equator Pins (``equator_pins=True``):** Five bed-anchored
  tapered alignment lugs on the outer ``H2`` equator bevels mate with five
  self-supporting ``<= 40°``-roofed sockets on the outer ``P2`` equator bevels
  (cleared via ``profile.slip``).  Because both halves are identical, closing
  two halves creates 10 symmetric interlocking registration points around the
  360° zigzag equator with ``0.0 mm²`` overhangs while keeping the outer
  spherical rolling surface untouched.
- **Single-Head & Multi-Head Printer Support (``printer_mode``):**
  - ``"single_head"`` (default): monolithic single-solid half-net (``solid_count == 1``)
    for single-extruder PETG/TPU printing.
  - ``"multi_head"``: three zero-overlap, colored, material-grouped bodies via
    ``AssemblyProtocol`` (``"Pentagons"``, ``"Hexagons"``, ``"Living Hinges"``)
    with XY bowtie/dovetail mechanical interlock anchors embedded inside the
    tile walls so multi-head / AMS printers can mix colors or pair rigid
    PLA/PETG tiles with flexible TPU hinges (and single-head slicers still
    merge them cleanly onto one extruder).
"""

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
    BodySpec,
    DesignAssumptions,
    FeatureConstraint,
    FeatureIntent,
    FitGradeSpec,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    PostProcessingStep,
    PrinterGates,
    Provenance,
    ServiceEnvironment,
    SlicingHints,
    StructuralIntent,
    SupportHint,
    ToleranceContract,
    ToleranceGradesSpec,
    WholePartSelector,
)
from vibe_cading.design.schema import (
    DesignMeta,
    DesignSpec,
    ParamSpec,
    ParamValidationError,
    PresetSpec,
)
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

# ---------------------------------------------------------------------------
# Exact dimensionless geometry of a unit-edge (a = 1) truncated icosahedron
# ---------------------------------------------------------------------------
# Circumradius of unit-edge truncated icosahedron: sqrt(58 + 18*sqrt(5)) / 4
_RHO_CIRCUM: float = math.sqrt(58.0 + 18.0 * math.sqrt(5.0)) / 4.0
# Regular polygon circumradii and apothems for unit edge a = 1
_R_POLY_5: float = 1.0 / (2.0 * math.sin(math.pi / 5.0))
_A_POLY_5: float = 1.0 / (2.0 * math.tan(math.pi / 5.0))
_R_POLY_6: float = 1.0
_A_POLY_6: float = math.sqrt(3.0) / 2.0
# Face-plane distances from sphere center (unit edge a = 1)
_RHO_5: float = math.sqrt(_RHO_CIRCUM**2 - _R_POLY_5**2)
_RHO_6: float = math.sqrt(_RHO_CIRCUM**2 - _R_POLY_6**2)
# Exact radial bevel flare slopes (tan(alpha) from vertical +Z)
_TAN_ALPHA_5: float = _A_POLY_5 / _RHO_5  # tan(16.4728 deg) ~= 0.29568
_TAN_ALPHA_6: float = _A_POLY_6 / _RHO_6  # tan(20.9052 deg) ~= 0.38197

# Coupled geometric safety floors (mm)
_MIN_BED_APOTHEM_MM: float = 1.80  # >= 3.6 mm flat pentagon pad on build plate
_MIN_BEVEL_CONTACT_MM: float = 1.00  # >= 1.0 mm full-contact mating bevel wall
_MIN_DOME_APOTHEM_MM: float = 1.50  # >= 3.0 mm upper spherical cap width
_MAX_HINGE_STRAIN: float = 0.30  # <= 30% nominal single-fold outer-fiber strain
_DEFAULT_LAYER_HEIGHT_MM: float = 0.20  # Target layer grid for hinge alignment
_HINGE_WIDTH_FRACTION: float = 0.65  # Stop short of vertices to prevent 3-way clash
_HINGE_OVERLAP_MM: float = 0.45  # Embed bridge solidly into both vertical walls
_DOVETAIL_NECK_RATIO: float = 0.68  # Multi-head bowtie neck / tail width ratio
_DOVETAIL_TAIL_FRACTION: float = 0.68  # Max multi-head bowtie tail / pent inset edge
_DOVETAIL_MAX_DEPTH_MM: float = 0.80  # Max XY dovetail embed depth per tile
_DOVETAIL_MIN_WEB_MM: float = 0.90  # >= 2 nozzle lines between adjacent P0 dovetails
_LUG_EMBED_MM: float = 0.50  # Inward union overlap for H2 alignment lug
_LUG_MIN_SCALE: float = 0.35  # Lower floor when auto-scaling lug for thin walls / large slip
_LUG_MAX_PROTRUSION_MM: float = 0.85  # Max horizontal H2 lug protrusion at Z=0
_LUG_PROTRUSION_RATIO: float = 0.28  # Scaled lug protrusion / pent bed apothem
_LUG_WALL_PROTRUSION_RATIO: float = 0.20  # Scaled lug protrusion / wall_thickness
_LUG_TOP_PROTRUSION_RATIO: float = 0.41  # Shoulder protrusion / base protrusion
_LUG_MAX_WIDTH_MM: float = 1.80  # Max lug base width along H2 bed edge
_LUG_WIDTH_RATIO: float = 0.45  # Scaled lug width / pent bed edge
_LUG_TOP_WIDTH_RATIO: float = 0.62  # Shoulder width / base width
_LUG_MAX_HEIGHT_MM: float = 1.20  # Max tapered lug shoulder height
_LUG_HEIGHT_RATIO: float = 0.24  # Scaled lug height / wall_thickness
_LUG_TOP_SLOPE_DEG: float = 42.0  # Self-supporting upward lug tip slope
_SOCKET_LEADIN_MM: float = 0.08  # Extra tangential/depth lead-in for easy closing
_SOCKET_ROOF_DEG: float = 40.0  # Self-supporting <= 40 deg socket ceiling
_PAIR_GAP_MM: float = 6.0  # Clear bed gap between two halves in layout='pair'
_WASTE_OVERCUT_MM: float = 2.0  # Overcut on waste faces to avoid OCCT coincidence

# Multi-head soccer-ball body colors
_COLOR_SINGLE_HEAD: str = "#E2E8F0"
_COLOR_PENTAGONS: str = "#1E293B"
_COLOR_HEXAGONS: str = "#F8FAFC"
_COLOR_HINGES: str = "#2563EB"


class FoldableFoosball:
    """2D-printed curved-face foldable foosball (truncated icosahedron half-net).

    Prints completely flat on ``Z = 0`` as a symmetric 16-face half-net
    (6 pentagons + 10 hexagons) with analytical ``+Z`` spherical caps,
    self-supporting radial bevels, and recessed top living-hinge bridges.
    Print two identical halves (or set ``layout="pair"``) and fold them into a
    balanced, true-sphere 32-face foosball.

    Coordinate frame:
        ``(0, 0, 0)`` is the center of the central polar pentagon's flat inner
        base on the print bed (``Z = 0``), with ``+Z`` as the build direction.
    """

    DESIGN = DesignSpec(
        meta=DesignMeta(
            slug="foldable-foosball",
            name="2D-Printed Curved-Face Foldable Foosball",
            version="1.0.0",
            summary=(
                "Balanced 32-face soccer-ball foosball printed flat in 2D with "
                "true spherical caps in +Z and top living hinges that fold into "
                "a smooth, weight-balanced ball."
            ),
            backend="build123d",
            source_license="Apache-2.0",
            instance_license="CC-BY-4.0",
            print_rights="personal",
            uses_profile=True,
            default_view="iso_ne",
        ),
        params=(
            ParamSpec(
                name="ball_diameter",
                type="float",
                default=35.0,
                label="Ball Diameter",
                unit="mm",
                min=26.0,
                max=50.0,
                step=0.5,
                group="Ball Size",
                description=(
                    "Outer spherical diameter of the folded foosball "
                    "(35 mm tournament standard; 32 mm for small home tables)."
                ),
            ),
            ParamSpec(
                name="wall_thickness",
                type="float",
                default=5.0,
                label="Shell Wall Thickness",
                unit="mm",
                min=3.0,
                max=8.0,
                step=0.2,
                group="Ball Size",
                description=(
                    "Radial wall thickness from the flat inner base to the "
                    "hinge chord plane; thicker walls increase mass and impact "
                    "stiffness."
                ),
            ),
            ParamSpec(
                name="layout",
                type="enum",
                default="single_half",
                label="Print Bed Layout",
                choices=("single_half", "pair"),
                choice_labels=(
                    ("single_half", "One 16-face half-net (print twice)"),
                    ("pair", "Two identical half-nets side-by-side (complete ball)"),
                ),
                group="Print Layout",
                description=(
                    "Export a single 16-face half-net (print 2x for exact mass "
                    "balance) or both identical halves side-by-side."
                ),
            ),
            ParamSpec(
                name="printer_mode",
                type="enum",
                default="single_head",
                label="Printer Mode",
                choices=("single_head", "multi_head"),
                choice_labels=(
                    ("single_head", "Single-head (monolithic solid per half)"),
                    ("multi_head", "Multi-head / AMS (3 zero-overlap bodies + dovetail hinges)"),
                ),
                group="Print Layout",
                description=(
                    "Single-head exports one fused solid per half; multi-head splits "
                    "Pentagons, Hexagons, and dovetail-anchored Living Hinges into "
                    "separate zero-overlap bodies for multi-color or rigid+TPU printing."
                ),
            ),
            ParamSpec(
                name="equator_pins",
                type="bool",
                default=True,
                label="Equator Alignment Pins",
                group="Hinges & Seams",
                description=(
                    "Add 5 bed-anchored alignment lugs and 5 self-supporting sockets "
                    "per half (10 interlocking points when the two halves meet)."
                ),
            ),
            ParamSpec(
                name="hinge_thickness",
                type="float",
                default=0.4,
                label="Living Hinge Thickness",
                unit="mm",
                min=0.2,
                max=0.8,
                step=0.2,
                group="Hinges & Seams",
                advanced=True,
                description=(
                    "Thickness of the top living-hinge bridge (0.4 mm = two "
                    "0.2 mm layers, ideal for PETG)."
                ),
            ),
            ParamSpec(
                name="seam_gap",
                type="float",
                default=0.8,
                label="Panel Seam & Hinge Gap",
                unit="mm",
                min=0.5,
                max=1.4,
                step=0.1,
                group="Hinges & Seams",
                advanced=True,
                description=(
                    "Flat horizontal gap between adjacent upper tile walls "
                    "(also sets the living-hinge bridge span and folded soccer "
                    "seam groove width)."
                ),
            ),
        ),
        presets=(
            PresetSpec(
                id="tournament_35mm",
                label="Tournament Standard (35 mm)",
                values=(
                    ("ball_diameter", 35.0),
                    ("wall_thickness", 5.0),
                    ("layout", "single_half"),
                ),
                description="Standard 35 mm tournament foosball (~19.9 g in PETG).",
                recommended_profile="petg",
            ),
            PresetSpec(
                id="mini_table_32mm",
                label="Small Table (32 mm)",
                values=(
                    ("ball_diameter", 32.0),
                    ("wall_thickness", 4.8),
                    ("layout", "single_half"),
                ),
                description="Compact 32 mm foosball for smaller home tables (~15.5 g in PETG).",
                recommended_profile="petg",
            ),
            PresetSpec(
                id="home_table_36mm",
                label="Large Home Table (36 mm)",
                values=(
                    ("ball_diameter", 36.0),
                    ("wall_thickness", 5.6),
                    ("layout", "single_half"),
                ),
                description="Heavier 36 mm foosball (~22.7 g in PETG).",
                recommended_profile="petg",
            ),
        ),
    )

    def __init__(
        self,
        ball_diameter: float = 35.0,
        wall_thickness: float = 5.0,
        layout: Literal["single_half", "pair"] = "single_half",
        hinge_thickness: float = 0.4,
        seam_gap: float = 0.8,
        profile: ProfileSpec = None,
        printer_mode: Literal["single_head", "multi_head"] = "single_head",
        equator_pins: bool = True,
    ) -> None:
        validated = self.DESIGN.validate_params(
            {
                "ball_diameter": ball_diameter,
                "wall_thickness": wall_thickness,
                "layout": layout,
                "printer_mode": printer_mode,
                "equator_pins": equator_pins,
                "hinge_thickness": hinge_thickness,
                "seam_gap": seam_gap,
            }
        )
        self.ball_diameter: float = float(validated["ball_diameter"])
        self.wall_thickness: float = float(validated["wall_thickness"])
        self.layout: Literal["single_half", "pair"] = validated["layout"]
        self.printer_mode: Literal["single_head", "multi_head"] = validated["printer_mode"]
        self.equator_pins: bool = bool(validated["equator_pins"])
        self.hinge_thickness: float = float(validated["hinge_thickness"])
        self.seam_gap: float = float(validated["seam_gap"])
        self.profile: ToleranceProfile = resolve_profile(profile)

        # Derived exact truncated-icosahedron dimensions (mm)
        self.ball_radius: float = self.ball_diameter / 2.0
        self.edge_length: float = self.ball_radius / _RHO_CIRCUM
        self.pent_circumradius: float = self.edge_length * _R_POLY_5
        self.pent_apothem: float = self.edge_length * _A_POLY_5
        self.hex_circumradius: float = self.edge_length * _R_POLY_6
        self.hex_apothem: float = self.edge_length * _A_POLY_6
        self.pent_face_dist: float = self.edge_length * _RHO_5
        self.hex_face_dist: float = self.edge_length * _RHO_6
        self.pent_dome_height: float = self.ball_radius - self.pent_face_dist
        self.hex_dome_height: float = self.ball_radius - self.hex_face_dist
        self.seam_inset: float = self.seam_gap / 2.0

        self._validate_coupled_invariants()

        self._pent_tile: Solid | None = None
        self._hex_tile: Solid | None = None
        self._p2_tile: Solid | None = None
        self._h2_tile: Solid | None = None
        self._half_solid: Solid | None = None
        self._half_groups: tuple[Solid, Solid, Solid] | None = None
        self._solid: Solid = self._build()

    def _validate_coupled_invariants(self) -> None:
        # 1. Pentagon flat bed base must remain wide enough for reliable bed adhesion.
        pent_bed_apothem = self.pent_apothem - self.wall_thickness * _TAN_ALPHA_5
        if pent_bed_apothem < _MIN_BED_APOTHEM_MM:
            max_wall = (self.pent_apothem - _MIN_BED_APOTHEM_MM) / _TAN_ALPHA_5
            raise ParamValidationError(
                f"wall_thickness ({self.wall_thickness:.2f} mm) is too thick for "
                f"ball_diameter={self.ball_diameter:.1f} mm (leaves only "
                f"{pent_bed_apothem:.2f} mm pentagon bed apothem; need >= "
                f"{_MIN_BED_APOTHEM_MM:.2f} mm). Reduce wall_thickness to <= "
                f"{max_wall:.2f} mm or increase ball_diameter.",
                field="wall_thickness",
            )

        # 2. Upper seam inset must keep domes clear of fusion under active profile.
        min_gap = max(0.5, 2.0 * self.profile.free.radial)
        if self.seam_gap < min_gap - 1e-9:
            raise ParamValidationError(
                f"seam_gap ({self.seam_gap:.2f} mm) is tighter than minimum "
                f"non-fusing gap ({min_gap:.2f} mm) for profile "
                f"{self.profile.name!r}. Increase seam_gap to >= {min_gap:.2f} mm.",
                field="seam_gap",
            )

        # 3. Pentagon dome apothem must stay wide enough for clean spherical cap.
        pent_dome_apothem = self.pent_apothem - self.seam_inset
        if pent_dome_apothem < _MIN_DOME_APOTHEM_MM:
            raise ParamValidationError(
                f"seam_gap ({self.seam_gap:.2f} mm) trims pentagon cap to "
                f"{pent_dome_apothem:.2f} mm apothem (need >= "
                f"{_MIN_DOME_APOTHEM_MM:.2f} mm). Reduce seam_gap or increase "
                f"ball_diameter.",
                field="seam_gap",
            )

        # 4. Lower bevel mating face must retain >= 1.0 mm full-contact height
        #    below the vertical seam knee, and the hinge bridge must sit strictly
        #    above the knee on both pentagons and hexagons.
        pent_knee_drop = self.seam_inset / _TAN_ALPHA_5
        hex_knee_drop = self.seam_inset / _TAN_ALPHA_6
        bevel_contact = self.wall_thickness - pent_knee_drop
        if bevel_contact < _MIN_BEVEL_CONTACT_MM:
            min_wall = pent_knee_drop + _MIN_BEVEL_CONTACT_MM
            raise ParamValidationError(
                f"wall_thickness ({self.wall_thickness:.2f} mm) with seam_gap="
                f"{self.seam_gap:.2f} mm leaves only {bevel_contact:.2f} mm of "
                f"solid bevel mating height on pentagons (need >= "
                f"{_MIN_BEVEL_CONTACT_MM:.2f} mm). Increase wall_thickness to >= "
                f"{min_wall:.2f} mm or reduce seam_gap.",
                field="wall_thickness",
            )
        if self.hinge_thickness > hex_knee_drop - 0.15:
            raise ParamValidationError(
                f"hinge_thickness ({self.hinge_thickness:.2f} mm) extends below "
                f"the hexagon vertical seam wall ({hex_knee_drop:.2f} mm tall). "
                f"Reduce hinge_thickness to <= {hex_knee_drop - 0.15:.2f} mm "
                f"or increase seam_gap.",
                field="hinge_thickness",
            )

        # 5. Limit nominal single-fold outer-fiber strain across the steepest
        #    hex-hex hinge (theta = 2 * alpha_6 ~= 0.730 rad): eps = t * theta / (2 * L).
        max_fold_rad = 2.0 * math.atan(_TAN_ALPHA_6)
        nominal_strain = (self.hinge_thickness * max_fold_rad) / (2.0 * self.seam_gap)
        if nominal_strain > _MAX_HINGE_STRAIN:
            max_t = (2.0 * self.seam_gap * _MAX_HINGE_STRAIN) / max_fold_rad
            raise ParamValidationError(
                f"hinge_thickness ({self.hinge_thickness:.2f} mm) with seam_gap="
                f"{self.seam_gap:.2f} mm produces ~{nominal_strain * 100:.0f}% "
                f"nominal single-fold bending strain (limit <= "
                f"{_MAX_HINGE_STRAIN * 100:.0f}%). Reduce hinge_thickness to <= "
                f"{max_t:.2f} mm or increase seam_gap.",
                field="hinge_thickness",
            )

        # 6. Equator alignment socket roof must stay below the spherical dome plane.
        if self.equator_pins:
            pin_dims = self._equator_pin_dims()
            sock_ht = pin_dims["ht_sock"]
            if sock_ht > self.wall_thickness - 0.15:
                raise ParamValidationError(
                    f"wall_thickness ({self.wall_thickness:.2f} mm) is too thin for "
                    f"self-supporting equator alignment sockets under profile "
                    f"{self.profile.name!r} (socket roof reaches Z={sock_ht:.2f} mm; "
                    f"need <= {self.wall_thickness - 0.15:.2f} mm). Increase "
                    f"wall_thickness or set equator_pins=False.",
                    field="wall_thickness",
                )

    def _equator_pin_dims(self) -> dict[str, float]:
        """Compute exact lug dimensions and seated-frame-transformed socket bounds (mm).

        Every lug vertex ``(dx, z_h2)`` in the H2 bevel frame is mapped via the
        exact orthonormal rigid transform through the shared radial bevel plane
        into the seated P2 bevel frame ``(x_p2, z_p2)``, then offset by
        ``profile.slip`` + ``_SOCKET_LEADIN_MM`` so seated clearance is guaranteed
        across all tolerance profiles (including tight ``cnc`` / ``resin_precise``).
        """
        h = self.wall_thickness
        pent_bed_apothem = self.pent_apothem - h * _TAN_ALPHA_5
        pent_bed_edge = 2.0 * pent_bed_apothem * math.tan(math.pi / 5.0)

        p0 = min(
            _LUG_MAX_PROTRUSION_MM,
            _LUG_PROTRUSION_RATIO * pent_bed_apothem,
            _LUG_WALL_PROTRUSION_RATIO * h,
        )
        w_bot = min(_LUG_MAX_WIDTH_MM, _LUG_WIDTH_RATIO * pent_bed_edge)
        w_top = _LUG_TOP_WIDTH_RATIO * w_bot
        hm_lug = min(_LUG_MAX_HEIGHT_MM, _LUG_HEIGHT_RATIO * h)

        a5 = math.atan(_TAN_ALPHA_5)
        a6 = math.atan(_TAN_ALPHA_6)
        cos_a5, sin_a5 = math.cos(a5), math.sin(a5)
        cos_a6, sin_a6 = math.cos(a6), math.sin(a6)

        # Radial bed-edge offset along the shared bevel plane (P2 bed minus H2 bed)
        s_bed_offset = (self.pent_face_dist - h) / cos_a5 - (self.hex_face_dist - h) / cos_a6

        def _h2_to_p2(dx_h2: float, z_h2: float) -> tuple[float, float]:
            """Map H2 bevel protrusion (dx_h2, z_h2) -> P2 (inward_depth_from_bevel, z_p2)."""
            u_perp = dx_h2 * cos_a6
            s_p2 = (z_h2 / cos_a6 + dx_h2 * sin_a6) - s_bed_offset
            z_p2 = s_p2 * cos_a5 + u_perp * sin_a5
            horiz_inward = u_perp / cos_a5
            return horiz_inward, z_p2

        slip_r = self.profile.slip.radial
        slip_z = self.profile.slip.axial
        clear_r = slip_r + _SOCKET_LEADIN_MM
        clear_d_horiz = clear_r / cos_a5
        roof_slope_delta = math.tan(math.radians(_SOCKET_ROOF_DEG)) - _TAN_ALPHA_5

        def _solve_for_scale(scale: float) -> dict[str, float]:
            s_p0 = p0 * scale
            s_p1 = _LUG_TOP_PROTRUSION_RATIO * s_p0
            s_hm_lug = hm_lug * scale
            s_ht_lug = s_hm_lug + s_p1 / math.tan(math.radians(_LUG_TOP_SLOPE_DEG))

            d_bot_nom, z_bot_p2 = _h2_to_p2(s_p0, 0.0)
            d_mid_nom, z_mid_p2 = _h2_to_p2(s_p1, s_hm_lug)
            d_tip_nom, z_tip_p2 = _h2_to_p2(0.02, s_ht_lug)

            d0 = max(d_bot_nom, d_mid_nom) + clear_d_horiz
            hm_sock = max(z_mid_p2, z_tip_p2) + max(slip_z, clear_r)
            req_d1_from_bot = d_bot_nom + clear_d_horiz if hm_sock > z_bot_p2 > 0.0 else d0
            d1 = max(d_mid_nom + clear_d_horiz, req_d1_from_bot * 0.65, d_tip_nom + clear_d_horiz)
            for z_pt, d_req in (
                (z_bot_p2, d_bot_nom + clear_d_horiz),
                (z_mid_p2, d_mid_nom + clear_d_horiz),
                (z_tip_p2, d_tip_nom + clear_d_horiz),
            ):
                if 0.0 < z_pt < hm_sock:
                    t = z_pt / hm_sock
                    d_wall = d0 * (1.0 - t) + d1 * t
                    if d_wall < d_req:
                        d1 += (d_req - d_wall) / t

            dz = (d1 + 0.05) / roof_slope_delta
            ht_sock = hm_sock + dz

            hw0 = w_bot / 2.0 + clear_r
            hw1 = w_top / 2.0 + clear_r
            for z_pt, hw_req in (
                (z_bot_p2, w_bot / 2.0 + clear_r),
                (z_mid_p2, w_top / 2.0 + clear_r),
            ):
                if 0.0 < z_pt < hm_sock:
                    t = z_pt / hm_sock
                    hw_wall = hw0 * (1.0 - t) + hw1 * t
                    if hw_wall < hw_req:
                        hw1 += (hw_req - hw_wall) / t

            return {
                "p0": s_p0,
                "p1": s_p1,
                "w_bot": w_bot,
                "w_top": w_top,
                "hm_lug": s_hm_lug,
                "ht_lug": s_ht_lug,
                "d0": d0,
                "d1": d1,
                "hm_sock": hm_sock,
                "ht_sock": ht_sock,
                "hw0": hw0,
                "hw1": hw1,
            }

        # Use full nominal lug size whenever the <=40 deg socket roof fits below the dome;
        # on thin walls with generous slip (e.g. 3.0 mm wall + TPU 95A), scale lug depth/height
        # down cleanly so all legacy wall/profile combinations stay valid.
        res = _solve_for_scale(1.0)
        z_limit = h - 0.15
        if res["ht_sock"] > z_limit:
            lo_s, hi_s = _LUG_MIN_SCALE, 1.0
            if _solve_for_scale(lo_s)["ht_sock"] <= z_limit:
                for _ in range(18):
                    mid_s = 0.5 * (lo_s + hi_s)
                    if _solve_for_scale(mid_s)["ht_sock"] <= z_limit:
                        lo_s = mid_s
                    else:
                        hi_s = mid_s
                res = _solve_for_scale(lo_s)
            else:
                res = _solve_for_scale(lo_s)
        return res

    @property
    def solid(self) -> Solid:
        """Printable flat 2D solid anchored on ``Z = 0``."""
        return self._solid

    def _build_master_tile(self, sides: int) -> Solid:
        """Build one analytical curved-face tile centered at ``(0, 0, 0)``.

        Vertex 0 points along ``+X`` (0°), flat inner base lies on ``Z = 0``,
        and polyhedron chord plane lies on ``Z = wall_thickness``.
        """
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        r_ball = self.ball_radius
        if sides == 5:
            r_nom = self.pent_circumradius
            apothem = self.pent_apothem
            face_dist = self.pent_face_dist
            dome_h = self.pent_dome_height
        else:
            r_nom = self.hex_circumradius
            apothem = self.hex_apothem
            face_dist = self.hex_face_dist
            dome_h = self.hex_dome_height

        # Ball center in tile-local frame (below bed)
        z_center = h - face_dist
        z_top = h + dome_h + _WASTE_OVERCUT_MM

        # Radial frustum scaling from apex at (0, 0, z_center)
        r_bot = r_nom * (face_dist - h) / face_dist
        r_top = r_nom * (z_top - z_center) / face_dist

        bot_face = bd.Face(
            bd.Wire.make_polygon(
                [
                    (
                        r_bot * math.cos(2.0 * math.pi * i / sides),
                        r_bot * math.sin(2.0 * math.pi * i / sides),
                        0.0,
                    )
                    for i in range(sides)
                ]
            )
        )
        top_face = bd.Face(
            bd.Wire.make_polygon(
                [
                    (
                        r_top * math.cos(2.0 * math.pi * i / sides),
                        r_top * math.sin(2.0 * math.pi * i / sides),
                        z_top,
                    )
                    for i in range(sides)
                ]
            )
        )
        frustum = bd.loft([bot_face, top_face])

        # Vertical inset prism creating the uniform seam groove & flat dome gap
        r_inset = (apothem - self.seam_inset) / math.cos(math.pi / sides)
        prism_face = bd.Face(
            bd.Wire.make_polygon(
                [
                    (
                        r_inset * math.cos(2.0 * math.pi * i / sides),
                        r_inset * math.sin(2.0 * math.pi * i / sides),
                        -1.0,
                    )
                    for i in range(sides)
                ]
            )
        )
        inset_prism = bd.extrude(prism_face, amount=z_top + 2.0)

        # Analytical outer sphere centered at (0, 0, z_center)
        sphere = bd.Sphere(r_ball).moved(bd.Location((0.0, 0.0, z_center)))

        tile = Solid.from_native(frustum).intersect(
            Solid.from_native(inset_prism)
        ).intersect(Solid.from_native(sphere))
        assert tile.solid_count == 1, (
            f"Expected single solid for {sides}-gon tile, got {tile.solid_count}"
        )
        return tile

    def _tile_placements_2d(
        self,
    ) -> tuple[
        list[tuple[int, float, float, float]],
        list[tuple[float, float, float]],
    ]:
        """Compute exact 2D tile centers/rotations and hinge bridge midpoints/angles.

        Returns
        -------
        tiles:
            16 tuples of ``(sides, cx, cy, rot_deg)`` where ``rot_deg`` is the
            CCW rotation of vertex 0 from ``+X``.
        hinges:
            15 tuples of ``(mx, my, normal_angle_deg)`` where ``normal_angle_deg``
            points perpendicular to the shared edge (along the bridge span).
        """
        a5 = self.pent_apothem
        a6 = self.hex_apothem

        rot_p0 = -90.0
        tiles: list[tuple[int, float, float, float]] = [(5, 0.0, 0.0, rot_p0)]
        hinges: list[tuple[float, float, float]] = []

        for k in range(5):
            # Ring 1: 5 hexagons attached to each edge of central pentagon P0
            ang_deg = rot_p0 + 36.0 + 72.0 * k
            ang = math.radians(ang_deg)
            ca, sa = math.cos(ang), math.sin(ang)

            h1x = (a5 + a6) * ca
            h1y = (a5 + a6) * sa
            rot_h1 = ang_deg + 30.0
            tiles.append((6, h1x, h1y, rot_h1))
            hinges.append((a5 * ca, a5 * sa, ang_deg))

            # Ring 2a: 5 pentagons attached to the +60 deg edge of each H1
            ang_p2_deg = ang_deg + 60.0
            ang_p2 = math.radians(ang_p2_deg)
            cp2, sp2 = math.cos(ang_p2), math.sin(ang_p2)
            p2x = h1x + (a6 + a5) * cp2
            p2y = h1y + (a6 + a5) * sp2
            rot_p2 = ang_p2_deg + 180.0 - 36.0
            tiles.append((5, p2x, p2y, rot_p2))
            hinges.append((h1x + a6 * cp2, h1y + a6 * sp2, ang_p2_deg))

            # Ring 2b: 5 hexagons attached to the straight-out (0 deg) edge of each H1
            h2x = h1x + 2.0 * a6 * ca
            h2y = h1y + 2.0 * a6 * sa
            tiles.append((6, h2x, h2y, rot_h1))
            hinges.append((h1x + a6 * ca, h1y + a6 * sa, ang_deg))

        return tiles, hinges

    def _build_h2_equator_lug(self) -> Solid:
        """Build bed-anchored tapered alignment lug on H2's outer equator bevel (330 deg)."""
        bd = require_build123d("FoldableFoosball")
        a6_bed = self.hex_apothem - self.wall_thickness * _TAN_ALPHA_6
        dims = self._equator_pin_dims()
        p0, p1 = dims["p0"], dims["p1"]
        w_bot, w_top = dims["w_bot"], dims["w_top"]
        hm_lug, ht_lug = dims["hm_lug"], dims["ht_lug"]

        def _rect(x0: float, x1: float, hw: float, z: float):
            return bd.Face(
                bd.Wire.make_polygon([(x0, -hw, z), (x1, -hw, z), (x1, hw, z), (x0, hw, z)])
            )

        f0 = _rect(a6_bed - _LUG_EMBED_MM, a6_bed + p0, w_bot / 2.0, 0.0)
        xb1 = a6_bed + hm_lug * _TAN_ALPHA_6
        f1 = _rect(xb1 - _LUG_EMBED_MM, xb1 + p1, w_top / 2.0, hm_lug)
        xb2 = a6_bed + ht_lug * _TAN_ALPHA_6
        f2 = _rect(xb2 - _LUG_EMBED_MM, xb2 + 0.02, 0.25, ht_lug)
        lug = Solid.from_native(bd.loft([f0, f1]).fuse(bd.loft([f1, f2])))
        return lug.rotate("Z", 330.0)

    def _build_p2_equator_socket_cutter(self) -> Solid:
        """Build self-supporting <=40 deg roofed socket cutter on P2's outer bevel (180 deg)."""
        bd = require_build123d("FoldableFoosball")
        a5_bed = self.pent_apothem - self.wall_thickness * _TAN_ALPHA_5
        dims = self._equator_pin_dims()
        d0, d1 = dims["d0"], dims["d1"]
        hm_sock, ht_sock = dims["hm_sock"], dims["ht_sock"]
        hw0, hw1 = dims["hw0"], dims["hw1"]

        def _rect(x0: float, x1: float, hw: float, z: float):
            return bd.Face(
                bd.Wire.make_polygon([(x0, -hw, z), (x1, -hw, z), (x1, hw, z), (x0, hw, z)])
            )

        # Extend 0.5 mm below Z=0 and 1.5 mm past bevel face (waste overcuts only)
        f_bot = _rect(a5_bed - d0, a5_bed + 1.5, hw0, -0.5)
        f0 = _rect(a5_bed - d0, a5_bed + 1.5, hw0, 0.0)
        xb1 = a5_bed + hm_sock * _TAN_ALPHA_5
        f1 = _rect(xb1 - d1, xb1 + 1.5, hw1, hm_sock)
        xb2 = a5_bed + ht_sock * _TAN_ALPHA_5
        f2 = _rect(xb2 + 0.05, xb2 + 1.5, 0.25, ht_sock)
        cutter = Solid.from_native(
            bd.loft([f_bot, f0]).fuse(bd.loft([f0, f1]), bd.loft([f1, f2]))
        )
        return cutter.rotate("Z", 180.0)

    def _build_master_hinge(self) -> Solid:
        """Build one living-hinge bridge centered at (0, 0) spanning Z=[H-t, H].

        In ``single_head`` mode this is a rectangular bridge embedded by
        ``_HINGE_OVERLAP_MM`` into both tiles.  In ``multi_head`` mode it adds
        XY bowtie/dovetail mechanical interlock anchors so flexible TPU hinges
        lock mechanically inside rigid PLA/PETG tiles even without chemical bond.
        """
        bd = require_build123d("FoldableFoosball")
        hinge_z_lo = self.wall_thickness - self.hinge_thickness
        if self.printer_mode == "single_head":
            span_x = self.seam_gap + 2.0 * _HINGE_OVERLAP_MM
            width_y = self.edge_length * _HINGE_WIDTH_FRACTION
            return Solid.from_native(
                bd.Box(
                    span_x,
                    width_y,
                    self.hinge_thickness,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                ).moved(bd.Location((0.0, 0.0, hinge_z_lo)))
            )

        # Multi-head XY bowtie/dovetail interlock profile, bounded inside the polar
        # pentagon's narrowing chord at anchor depth so adjacent anchors keep >= 0.90 mm web.
        pent_inset_apothem = self.pent_apothem - self.seam_inset
        pent_inset_edge = 2.0 * pent_inset_apothem * math.tan(math.pi / 5.0)
        d_anchor = min(_DOVETAIL_MAX_DEPTH_MM, 0.28 * pent_inset_apothem)
        # Half-width of pentagon at radial distance (pent_inset_apothem - d_anchor) from center,
        # minus perpendicular clearance to the corner bisector so adjacent tails stay >= web apart.
        bisector_margin = (_DOVETAIL_MIN_WEB_MM / 2.0) / math.cos(math.pi / 5.0)
        max_hw_tail = (pent_inset_apothem - d_anchor) * math.tan(math.pi / 5.0) - bisector_margin
        hw_tail = min(0.5 * _DOVETAIL_TAIL_FRACTION * pent_inset_edge, max(0.70, max_hw_tail))
        hw_neck = _DOVETAIL_NECK_RATIO * hw_tail
        x_in = self.seam_inset
        x_out = x_in + d_anchor
        pts = [
            (-x_out, -hw_tail, hinge_z_lo),
            (-x_in, -hw_neck, hinge_z_lo),
            (x_in, -hw_neck, hinge_z_lo),
            (x_out, -hw_tail, hinge_z_lo),
            (x_out, hw_tail, hinge_z_lo),
            (x_in, hw_neck, hinge_z_lo),
            (-x_in, hw_neck, hinge_z_lo),
            (-x_out, hw_tail, hinge_z_lo),
        ]
        face = bd.Face(bd.Wire.make_polygon(pts))
        return Solid.from_native(bd.extrude(face, amount=self.hinge_thickness))

    def _build_half_net(self) -> Solid:
        bd = require_build123d("FoldableFoosball")
        pent_master = self._build_master_tile(5)
        hex_master = self._build_master_tile(6)
        self._pent_tile = pent_master
        self._hex_tile = hex_master

        if self.equator_pins:
            p2_tile = pent_master.cut(self._build_p2_equator_socket_cutter())
            h2_tile = hex_master.union(self._build_h2_equator_lug())
            assert p2_tile.solid_count == 1, "P2 tile with equator socket split"
            assert h2_tile.solid_count == 1, "H2 tile with equator lug split"
        else:
            p2_tile = pent_master
            h2_tile = hex_master
        self._p2_tile = p2_tile
        self._h2_tile = h2_tile

        tiles_spec, hinges_spec = self._tile_placements_2d()
        hinge_master = self._build_master_hinge()

        placed_hinges: list[Solid] = [
            hinge_master.rotate("Z", ang_deg).translate((mx, my, 0.0))
            for mx, my, ang_deg in hinges_spec
        ]

        placed_tiles: list[Solid] = []
        for idx, (sides, cx, cy, rot_deg) in enumerate(tiles_spec):
            if idx == 0:
                master = pent_master
            else:
                sub = (idx - 1) % 3
                if sub == 0:
                    master = hex_master
                elif sub == 1:
                    master = p2_tile
                else:
                    master = h2_tile
            placed_tiles.append(master.rotate("Z", rot_deg).translate((cx, cy, 0.0)))

        # In multi_head mode, also build zero-overlap grouped bodies for AssemblyProtocol:
        # subtract only each tile's incident hinges (1-5 per tile) for fast, exact flush seats.
        if self.printer_mode == "multi_head":
            incident: dict[int, list[int]] = {0: [3 * k for k in range(5)]}
            for k in range(5):
                incident[1 + 3 * k] = [3 * k, 3 * k + 1, 3 * k + 2]
                incident[2 + 3 * k] = [3 * k + 1]
                incident[3 + 3 * k] = [3 * k + 2]

            pent_shapes = []
            hex_shapes = []
            for idx, tile in enumerate(placed_tiles):
                cut_tile = tile
                for h_idx in incident[idx]:
                    cut_tile = cut_tile.cut(placed_hinges[h_idx])
                if tiles_spec[idx][0] == 5:
                    pent_shapes.append(cut_tile.to_build123d())
                else:
                    hex_shapes.append(cut_tile.to_build123d())

            pent_group = Solid.from_native(bd.Compound(pent_shapes))
            hex_group = Solid.from_native(bd.Compound(hex_shapes))
            hinge_group = Solid.from_native(
                bd.Compound([h_s.to_build123d() for h_s in placed_hinges])
            )
            self._half_groups = (pent_group, hex_group, hinge_group)

        # Fuse in a single multi-body union for the monolithic PartProtocol .solid
        native_shapes = [p.to_build123d() for p in placed_tiles] + [
            h_s.to_build123d() for h_s in placed_hinges
        ]
        fused = Solid.from_native(native_shapes[0].fuse(*native_shapes[1:]))
        assert fused.solid_count == 1, (
            f"Expected single monolithic half-net solid, got {fused.solid_count}"
        )
        return fused

    def _pair_shift(self) -> float:
        assert self._half_solid is not None
        bb = self._half_solid.bounding_box()
        return ((bb.xmax - bb.xmin) + _PAIR_GAP_MM) / 2.0

    def _build(self) -> Solid:
        half = self._build_half_net()
        self._half_solid = half
        if self.layout == "single_half":
            return half

        bd = require_build123d("FoldableFoosball")
        shift = self._pair_shift()
        left = half.translate((-shift, 0.0, 0.0))
        right = half.translate((shift, 0.0, 0.0))
        pair = Solid.from_native(bd.Compound([left.to_build123d(), right.to_build123d()]))
        assert pair.solid_count == 2, (
            f"Expected 2 solids for layout='pair', got {pair.solid_count}"
        )
        return pair

    def to_assembly(self) -> Assembly:
        """Return a named, colored :class:`Assembly` for single- or multi-head 3MF export.

        - In ``single_head`` mode: 1 monolithic body per half (``"Foosball Half"``
          or ``"Foosball Half 1"`` / ``"Foosball Half 2"``).
        - In ``multi_head`` mode: 3 zero-overlap material-grouped bodies
          (``"Pentagons"``, ``"Hexagons"``, ``"Living Hinges"``) with XY dovetail
          anchors ready for 2-head, 3-head, AMS, or single-head slicing.
        """
        assert self._half_solid is not None
        asm = Assembly(name=f"foldable_foosball_{self.ball_diameter:g}mm")

        if self.printer_mode == "single_head":
            if self.layout == "single_half":
                asm.add(
                    self._half_solid,
                    name="Foosball Half",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
            else:
                shift = self._pair_shift()
                asm.add(
                    self._half_solid.translate((-shift, 0.0, 0.0)),
                    name="Foosball Half 1",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
                asm.add(
                    self._half_solid.translate((shift, 0.0, 0.0)),
                    name="Foosball Half 2",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
            return asm

        assert self._half_groups is not None
        pent_g, hex_g, hinge_g = self._half_groups
        if self.layout == "pair":
            bd = require_build123d("FoldableFoosball")
            shift = self._pair_shift()

            def _dup(s: Solid) -> Solid:
                return Solid.from_native(
                    bd.Compound(
                        [
                            s.translate((-shift, 0.0, 0.0)).to_build123d(),
                            s.translate((shift, 0.0, 0.0)).to_build123d(),
                        ]
                    )
                )

            pent_g, hex_g, hinge_g = _dup(pent_g), _dup(hex_g), _dup(hinge_g)

        asm.add(
            pent_g,
            name="Pentagons",
            color=_COLOR_PENTAGONS,
            material_role="structural",
            material_hint="PETG",
        )
        asm.add(
            hex_g,
            name="Hexagons",
            color=_COLOR_HEXAGONS,
            material_role="structural",
            material_hint="PETG",
        )
        asm.add(
            hinge_g,
            name="Living Hinges",
            color=_COLOR_HINGES,
            material_role="flexible",
            material_hint="TPU",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Satisfy :class:`~vibe_cading.protocols.AssemblyProtocol`."""
        return self.to_assembly().assembly_pieces()

    def folded_solids(self) -> list[Solid]:
        """Return all 32 curved tiles (including equator pins/sockets) folded into a 3D ball.

        Ball center lies at ``(0, 0, 0)`` with outer spherical surface at radius
        ``ball_diameter / 2``.  Northern hemisphere folds the 16 flat-net tiles
        about their exact hinge chord axes; Southern hemisphere is an identical
        copy rotated 180° about X so equator pegs seat into mating sockets.
        """
        bd = require_build123d("FoldableFoosball")
        assert self._pent_tile is not None
        assert self._hex_tile is not None
        assert self._p2_tile is not None
        assert self._h2_tile is not None

        h = self.wall_thickness
        tiles_spec, hinges_spec = self._tile_placements_2d()
        theta_hp_deg = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
        theta_hh_deg = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))
        center_z = h - self.pent_face_dist

        def _hinge_axis(idx: int):
            mx, my, ang_deg = hinges_spec[idx]
            ang = math.radians(ang_deg)
            return bd.Axis((mx, my, h), (-math.sin(ang), math.cos(ang), 0.0))

        north: list[Solid] = []
        for idx, (_, cx, cy, rot_deg) in enumerate(tiles_spec):
            if idx == 0:
                master = self._pent_tile
            else:
                sub = (idx - 1) % 3
                master = (
                    self._hex_tile
                    if sub == 0
                    else (self._p2_tile if sub == 1 else self._h2_tile)
                )
            sh = master.rotate("Z", rot_deg).translate((cx, cy, 0.0)).to_build123d()
            if idx > 0:
                k = (idx - 1) // 3
                sub = (idx - 1) % 3
                ax_p0_h1 = _hinge_axis(3 * k)
                if sub == 0:
                    sh = sh.rotate(ax_p0_h1, theta_hp_deg)
                elif sub == 1:
                    sh = sh.rotate(_hinge_axis(3 * k + 1), theta_hp_deg).rotate(
                        ax_p0_h1, theta_hp_deg
                    )
                else:
                    sh = sh.rotate(_hinge_axis(3 * k + 2), theta_hh_deg).rotate(
                        ax_p0_h1, theta_hp_deg
                    )
            sh = sh.translate((0.0, 0.0, -center_z))
            north.append(Solid.from_native(sh))

        south = [tile.rotate("X", 180.0) for tile in north]
        return north + south

    def folded_preview(self) -> Solid:
        """Return a compound of all 32 folded tiles for 3D visual preview."""
        bd = require_build123d("FoldableFoosball")
        return Solid.from_native(
            bd.Compound([s.to_build123d() for s in self.folded_solids()])
        )

    def estimated_mass_grams(self, density_g_cm3: float = 1.27) -> float:
        """Estimated mass (g) of the complete 32-face folded ball at 100% solid.

        Defaults to PETG density (``1.27 g/cm³``).
        """
        assert self._half_solid is not None
        full_volume_cm3 = (2.0 * self._half_solid.volume) / 1000.0
        return full_volume_cm3 * density_g_cm3

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ManufacturingIntent v1.0 for slicer-ready 3MF export."""
        bb = self._solid.bounding_box()
        p = self.profile
        if self.printer_mode == "multi_head":
            body_count = 3
            bodies: tuple[BodySpec, ...] = (
                BodySpec(id="pentagons", name="Pentagons", role="structural"),
                BodySpec(id="hexagons", name="Hexagons", role="structural"),
                BodySpec(
                    id="living_hinges",
                    name="Living Hinges",
                    role="flexible",
                    material_override=MaterialIntent(
                        recommended=(
                            MaterialRecommendation(
                                family="TPU",
                                grade_hint="95A",
                                strength="prefer",
                                reason=(
                                    "Flexible TPU living hinges with XY dovetail anchors "
                                    "fold effortlessly inside rigid PETG/PLA tiles on "
                                    "multi-head printers (or assign PETG for 2-color prints)."
                                ),
                                rule_ref="material-selection:MAT5",
                            ),
                            MaterialRecommendation(
                                family="PETG",
                                strength="prefer",
                                reason="Match tile PETG on 2-color multi-head or single-head printers.",
                                rule_ref="material-selection:MAT3",
                            ),
                        ),
                    ),
                ),
            )
        else:
            body_count = 1 if self.layout == "single_half" else 2
            bodies = ()
        max_fold_rad = 2.0 * math.atan(_TAN_ALPHA_6)
        strain_pct = (self.hinge_thickness * max_fold_rad) / (2.0 * self.seam_gap) * 100.0
        lh = _DEFAULT_LAYER_HEIGHT_MM
        hinge_lo = self.wall_thickness - self.hinge_thickness
        on_grid = (
            abs(self.wall_thickness / lh - round(self.wall_thickness / lh)) < 1e-3
            and abs(hinge_lo / lh - round(hinge_lo / lh)) < 1e-3
        )
        hinge_layers = int(round(self.hinge_thickness / lh))
        layer_note = (
            f"Use {lh:.2f} mm layers through Z={self.wall_thickness:g} mm "
            f"(exact {hinge_layers}-layer {self.hinge_thickness:g} mm hinge)"
            if on_grid
            else (
                f"wall_thickness={self.wall_thickness:g} mm is off the {lh:.2f} mm "
                f"layer grid; use 0.10 mm layers or adaptive layer height around "
                f"Z={hinge_lo:.2f}–{self.wall_thickness:.2f} mm for exact "
                f"{self.hinge_thickness:g} mm hinge thickness"
            )
        )
        hinge_layer_constraint = (
            FeatureConstraint(
                rule="fine_layers",
                strength="forbid",
                reason=(
                    f"Keep base {lh:.2f} mm layer height through Z={hinge_lo:g}-{self.wall_thickness:g} mm "
                    f"so the {self.hinge_thickness:g} mm living hinge prints as exact {hinge_layers} integer "
                    f"layers without rounding thicker."
                ),
            )
            if on_grid
            else FeatureConstraint(
                rule="fine_layers",
                value=0.10,
                strength="prefer",
                reason=(
                    f"wall_thickness={self.wall_thickness:g} mm is off the {lh:.2f} mm grid; "
                    f"use 0.10 mm layers across Z={hinge_lo:.2f}-{self.wall_thickness:.2f} mm "
                    f"for exact {self.hinge_thickness:g} mm hinge thickness."
                ),
            )
        )
        return ManufacturingIntent(
            part=PartIdentity(
                name=f"foldable_foosball_{self.ball_diameter:g}mm",
                title=f"2D-Printed Curved-Face Foldable Foosball ({self.ball_diameter:g} mm)",
                summary=(
                    f"Flat-printed 16-face curved soccer-ball half-net ({self.layout}, "
                    f"{self.printer_mode}) folding into a weight-balanced "
                    f"{self.ball_diameter:g} mm foosball."
                ),
                tags=(
                    "foosball",
                    "foldable",
                    "living-hinge",
                    "balanced",
                    "spherical",
                    self.printer_mode,
                ),
                bodies=bodies,
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
                bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
                body_count=body_count,
                source_format="3mf",
            ),
            tolerances=ToleranceContract(
                baked_in=True,
                process=p.process,
                profile_name=p.name,
                applied=True,
                grades=ToleranceGradesSpec(
                    free=FitGradeSpec(
                        radial_mm=p.free.radial,
                        axial_mm=p.free.axial,
                        slot_mm=p.free.slot,
                    ),
                    slip=FitGradeSpec(
                        radial_mm=p.slip.radial,
                        axial_mm=p.slip.axial,
                        slot_mm=p.slip.slot,
                    ),
                    press=FitGradeSpec(
                        radial_mm=p.press.radial,
                        axial_mm=p.press.axial,
                        slot_mm=p.press.slot,
                    ),
                ),
                design_assumptions=DesignAssumptions(
                    nozzle_mm=0.40,
                    line_width_mm=0.45,
                    layer_height_mm=lh,
                    max_overhang_deg=45.0,
                    max_bridge_mm=10.0,
                ),
                xy_compensation_policy="preserve_zero",
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=35.0,
                load_type="impact",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=True,
            ),
            material=MaterialIntent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason=(
                            f"Ductile PETG accommodates the ~{strain_pct:.0f}% nominal "
                            f"single-fold bending strain of the {self.hinge_thickness:g} mm / "
                            f"{self.seam_gap:g} mm living hinges (verify foldability on one "
                            f"coupon for stiff blends) and withstands high-impact foosball shots."
                        ),
                        rule_ref="material-selection:MAT3,MAT5",
                    ),
                    MaterialRecommendation(
                        family="TPU",
                        grade_hint="72D",
                        strength="prefer",
                        reason=(
                            "Semi-rigid TPU ~72D offers ultra-durable living hinges "
                            "and high impact resilience."
                        ),
                        rule_ref="material-selection:MAT3,MAT5",
                    ),
                ),
                printer_gates=PrinterGates(
                    nozzle_hardness="brass",
                    enclosure_required=False,
                    ventilation_required=False,
                    drying_recommended=True,
                ),
            ),
            orientation=OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(0.0, 0.0, 0.0),
                            normal=(0.0, 0.0, -1.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Flat inner tile bases on Z=0 guarantee identical layer "
                            "stacks for mass balance, self-supporting <=21 deg bevels, "
                            "and XY-continuous living-hinge bridges."
                        ),
                        rule_ref="dfam-fdm:O1",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="brim_outer",
            ),
            structural=StructuralIntent(
                safety_factor=3.0,
                min_wall_thickness_mm=1.8,
                min_wall_loops=6,
                min_top_bottom_thickness_mm=1.2,
                min_infill_pct=100.0,
                preferred_infill_patterns=("concentric", "rectilinear"),
                load_cases=(
                    LoadCase(
                        label="foosball_impact",
                        kind="compression",
                        axis=(0.0, 0.0, 1.0),
                        duty="impact",
                        reason="100% solid fill ensures uniform isotropic mass balance and shot durability.",
                        rule_ref="structural-integrity:ST1",
                    ),
                ),
            ),
            features=(
                FeatureIntent(
                    id="living_hinge_zone",
                    label="Top living-hinge bridges",
                    kind="living_hinge",
                    selector=BBoxSelector(
                        min_mm=(bb.xmin, bb.ymin, hinge_lo),
                        max_mm=(bb.xmax, bb.ymax, self.wall_thickness),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Self-bridging <=1.4 mm living-hinge spans must stay support-free.",
                        ),
                        hinge_layer_constraint,
                    ),
                ),
                FeatureIntent(
                    id="spherical_domes",
                    label="Curved +Z spherical outer domes",
                    kind="cosmetic_surface",
                    selector=BBoxSelector(
                        min_mm=(bb.xmin, bb.ymin, self.wall_thickness),
                        max_mm=(bb.xmax, bb.ymax, bb.zmax),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="fine_layers",
                            value=0.10,
                            strength="prefer",
                            reason=(
                                f"Apply a 0.08-0.10 mm height-range layer-height modifier "
                                f"strictly above Z={self.wall_thickness:g} mm (Z={self.wall_thickness:g}-"
                                f"{bb.zmax:.2f} mm) to smooth the curved spherical caps without "
                                f"altering hinge layer count."
                            ),
                        ),
                    ),
                ),
            ),
            slicing_hints=SlicingHints(
                max_nozzle_mm=0.40,
                layer_height_mm=LayerHeightRange(
                    min_mm=0.08, target_mm=lh, max_mm=lh
                ),
                supports=SupportHint(
                    policy="none",
                    type="auto",
                    interface_material=None,
                    reason=(
                        "Max overhang is 40.0 deg on self-supporting equator socket "
                        "roofs (20.9 deg on tile bevels); top hinges bridge <=1.4 mm."
                        if self.equator_pins
                        else "Max overhang is 20.9 deg bevel flare; top hinges bridge <=1.4 mm."
                    ),
                ),
                seam_policy="avoid_mating_surfaces",
                scarf_seam="forbid",
                wall_generator="arachne",
                wall_order="inner_outer",
                cooling_note=(
                    f"{layer_note}, a 3-5 mm outer brim, and ~0.15-0.20 mm elephant-foot "
                    f"compensation (B1); use a 0.08-0.10 mm height-range modifier strictly "
                    f"above Z={self.wall_thickness:g} mm (Z={self.wall_thickness:g}-{bb.zmax:.2f} mm) "
                    f"for smooth spherical domes."
                ),
            ),
            post_processing=(
                PostProcessingStep(
                    kind="other",
                    description=(
                        (
                            "Remove outer brim and clear any brim residue from the 5 "
                            "equator alignment sockets, lightly deburr inner bed edges "
                            "if needed, fold each 16-face half-net downward into a "
                            "hemisphere, dry-fit the 10 equator lugs into their mating "
                            "sockets to verify concentric registration, then apply CA "
                            "superglue along the internal beveled faces (keeping excess "
                            "glue out of the sockets) and bond the two identical "
                            "hemispheres together."
                        )
                        if self.equator_pins
                        else (
                            "Remove outer brim, lightly deburr inner bed edges if needed "
                            "so bevels seat cleanly, fold each 16-face half-net downward "
                            "into a hemisphere, apply CA superglue along the internal "
                            "beveled mating faces, and bond the two identical hemispheres "
                            "at the equator."
                        )
                    ),
                    selector=WholePartSelector(),
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="parts.foldable_foosball.foosball.FoldableFoosball",
            ),
        )
