# SPDX-License-Identifier: Apache-2.0

"""Parametric 2D-printed curved-face foldable foosball generator.

Architecture & Datums
---------------------
- **Origin & Print Frame:** ``Z = 0`` is the flat inner bed face of all tiles,
  with ``+Z`` as the build direction.  In ``layout="single_half"``, ``(0, 0, 0)``
  is the center of the central polar pentagon; in ``layout="one_piece"`` and
  ``layout="pair"``, the full 32-face flat net is centered symmetrically around
  ``(0, 0)`` in XY.
- **Why 2D Folding Balances Weight:** A 32-face truncated icosahedron splits
  into two **symmetric 16-face hemispheres** (1 polar pentagon + 5 ring-1
  hexagons + 5 ring-2 pentagons + 5 ring-2 hexagons) with exact 5-fold
  rotational symmetry.  Printing every tile flat on ``Z = 0`` guarantees an
  identical layer stack across all 12 pentagons and across all 20 hexagons,
  placing the folded ball's center of mass at ``(0, 0, 0)``.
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
- **Cantilever Snap-Locks & Alignment Keys (``seam_fixers="snap"``, default;
  also ``"keyed"`` or ``"none"``):** In ``"snap"`` mode, all 10 inner-star
  ``H1 -> H1`` seams plus the clamshell-clear equator ``H2 -> P2`` seams (all 4
  symmetric ``N[H2] -> S[P2]`` flanks/clasp seams in ``one_piece``, or all 10
  axial ``H2 -> P2`` seams in ``pair`` / 2× ``single_half``) carry a
  bed-printed ``0.40 mm`` (2-layer) recessed-root continuous-XY-fiber PETG
  cantilever finger (``0.90 mm`` = two perimeter lines wide, ``recess <= 1.30 mm``,
  free length ``L = 2.47–2.86 mm`` on 32–35 mm presets) topped with a solid
  full-nozzle ``0.46 × 0.90 × 0.40 mm`` flat-crest barb (top layer
  ``Z = 0.60–0.80 mm`` is ``0.460 × 0.900 mm`` >= 1×2 extrusion lines; vertical
  ``90°`` back wall rotates to a ``~127°–132°`` inward-hooking detent catch in
  the mating tile).  During closing, the finger flexes elastically downward into
  the hollow ball interior (measured across the full ``0.56–0.98`` 16-tile fold
  sweep, full ``1°–16°`` 31st-hinge clamshell swing, and straight ball-Z axial
  press: ``y <= 0.22 mm``, ``y/L = 0.057–0.081 < 0.10``, ``1.22–1.97%`` peak
  strain on 32–35 mm presets and ``2.57%`` on 26 mm / 3.0 mm wall (off-preset
  thick-wall / sub-29 mm combinations can exceed SF 1.5) — passing
  ``check_cantilever_strain`` at 4% PETG allowable with SF 1.5 across
  ``fdm_standard``, ``bambu_p1s__petg``, ``petg``, and ``tpu_95a`` with zero
  side-wall jamming) past a stepped ``<= 42°`` gabled catch bar before seating
  into a ``profile.slip``-cleared pocket (including ``profile.slip.radial``
  lock-shoulder clearance; 14 snap-locks + 35 zero-collision funneled alignment
  keys including the 5 ``S[H2] -> N[P2]`` clamshell-keyed equator seams + 31
  hinges in ``one_piece`` with folded CoM ``<= 0.011 mm``; 20 snap-locks + 30
  keys + 30 hinges in ``pair`` and 2× ``single_half``).  The oblique
  ``30°``/``270°`` ``H2 <-> H2`` equator bevels stay smooth so folded cups close
  cleanly by straight axial press or 31st-hinge clamshell swing with
  ``0.0 mm²`` C1 overhangs, ``0`` failed C2 bridges, and ``0.0 mm³`` seated
  interference.  All 8 tile roles are C3-clean outside the ``0.40 mm`` beam
  floor / ``0.46 mm`` barb pin on 35–36 mm presets across ``fdm_standard``,
  ``bambu_p1s__petg``, ``petg``, and ``tpu_95a`` (on 32 mm, 7 of 8 roles pass
  C3 across all profiles; ``H1`` lower catch-bar eave measures ``0.89 / 0.85 /
  0.77 / 0.74 mm`` across ``fdm_standard`` / ``bambu_p1s__petg`` / ``petg`` /
  ``tpu_95a``).  ``seam_fixers="keyed"`` uses plain ``0.80 mm`` tapered
  alignment keys on all 49/50 seams (C3-clean across all presets and
  ``>= 29 mm`` standard walls).
- **Single-Head & Multi-Head Printer Support (``printer_mode``):**
  - ``"single_head"`` (default): monolithic fused solid (1 solid in
    ``one_piece`` / ``single_half``, 2 in ``pair``).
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
_RHO_CIRCUM: float = math.sqrt(58.0 + 18.0 * math.sqrt(5.0)) / 4.0
_R_POLY_5: float = 1.0 / (2.0 * math.sin(math.pi / 5.0))
_A_POLY_5: float = 1.0 / (2.0 * math.tan(math.pi / 5.0))
_R_POLY_6: float = 1.0
_A_POLY_6: float = math.sqrt(3.0) / 2.0
_RHO_5: float = math.sqrt(_RHO_CIRCUM**2 - _R_POLY_5**2)
_RHO_6: float = math.sqrt(_RHO_CIRCUM**2 - _R_POLY_6**2)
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

# Bed-printed tapered alignment tongue & funneled gabled socket constants (mm / deg)
_TONGUE_EMBED_MM: float = 0.50  # Inward union overlap into host tile
_TONGUE_MAX_LENGTH_MM: float = 1.05  # Nominal flat protrusion past bed edge
_TONGUE_LENGTH_APOTHEM_RATIO: float = 0.38  # Cap protrusion vs pent bed apothem
_TONGUE_MAX_THICKNESS_MM: float = 0.80  # 4 layers at 0.20 mm (C3-clean >= 0.80 mm floor)
_TONGUE_THICKNESS_WALL_RATIO: float = 0.27  # Scale thickness on thin walls
_TONGUE_MAX_BASE_WIDTH_MM: float = 1.45  # Nominal root width at bed edge
_TONGUE_BASE_EDGE_RATIO: float = 0.32  # Cap root width vs pent bed edge
_TONGUE_TIP_WIDTH_RATIO: float = 0.48  # Tapered blunt nose (~0.70 mm >= 1.5 lines)
_SOCKET_MOUTH_FLARE_MM: float = 0.38  # Symmetric funnel flare per side at bevel mouth
_SOCKET_BASE_LEADIN_MM: float = 0.10  # Slight mouth lead-in clearing diagonal fold arc
_SOCKET_GABLE_DEG: float = 42.0  # Self-supporting <= 42 deg level-ridge roof
_FIXER_MIN_SCALE: float = 0.55  # Auto-scale floor for small balls / high-slip profiles

# Bed-printed Z-flexing cantilever snap-hook & stepped gabled catch-pocket constants (mm)
_SNAP_BEAM_THICKNESS_MM: float = 0.40  # 2 layers at 0.20 mm (elastic XY-fiber PETG finger)
_SNAP_BARB_HEIGHT_MM: float = 0.40  # 2 layers above beam (crest at exact Z = 0.80 mm grid)
_SNAP_FINGER_WIDTH_MM: float = 0.90  # Constant 2-line width (C3-clean >= 0.90 mm in XY)
_SNAP_CREST_LEN_MM: float = 0.46  # Full >=1 extrusion line printable flat top barb crest
_SNAP_HH_MAX_LENGTH_MM: float = 1.97  # H1->H1 inner-star snap protrusion cap (24 deg wedge)
_SNAP_EQ_MAX_LENGTH_MM: float = 2.02  # H2->P2 exterior equator snap protrusion cap
_SNAP_HH_LENGTH_APOTHEM_RATIO: float = 0.62  # Cap H1->H1 snap length vs pent bed apothem
_SNAP_EQ_LENGTH_APOTHEM_RATIO: float = 0.72  # Cap H2->P2 equator snap length vs pent bed apothem
_SNAP_MAX_RECESS_MM: float = 1.30  # Gabled root relief depth into host tile bed
_SNAP_RECESS_APOTHEM_RATIO: float = 0.34  # Cap relief depth on small diameters
_SNAP_RELIEF_SIDE_MM: float = 0.35  # Floor side relief gap per side (widens with free.radial)
_SNAP_MIN_LAT_CLEARANCE_MM: float = 0.15  # Min lateral pocket clearance (clears H1 fold arc)
_SNAP_ENTRY_DROP_MM: float = 0.21  # Base entry-gable drop below barb crest (y/L < 0.10)
_SNAP_ENTRY_SLIP_COMP: float = 0.25  # Compensate catch bar for profile.slip.radial shoulder shift
_SNAP_MOUTH_FLARE_MM: float = 0.42  # Symmetric entry mouth flare per side (clamshell swing)
_SNAP_MIN_SCALE: float = 0.55  # Auto-scale floor for thin walls / high-slip profiles
_PAIR_GAP_MM: float = 6.0  # Clear bed gap between two halves in layout='pair'
_WASTE_OVERCUT_MM: float = 2.0  # Overcut on waste faces to avoid OCCT coincidence

# Multi-head soccer-ball body colors
_COLOR_SINGLE_HEAD: str = "#E2E8F0"
_COLOR_PENTAGONS: str = "#1E293B"
_COLOR_HEXAGONS: str = "#F8FAFC"
_COLOR_HINGES: str = "#2563EB"


class FoldableFoosball:
    """2D-printed curved-face foldable foosball with cantilever snap-locks & alignment keys.

    Prints completely flat on ``Z = 0`` as either a single 32-face clamshell
    net (``layout="one_piece"``, default), a symmetric 16-face half-net
    (``layout="single_half"``), or two side-by-side identical halves
    (``layout="pair"``) with analytical ``+Z`` spherical caps, self-supporting
    radial bevels, recessed top living-hinge bridges, and bed-printed seam
    fixers: Z-flexing cantilever snap-detent locks on all 10 inner-star
    ``H1 -> H1`` seams and 4 clamshell-clear equator ``N[H2] -> S[P2]`` seams
    (plus 35 funneled alignment keys in ``one_piece``, or 10 axial equator
    snap-locks + 30 keys in ``pair`` / 2× ``single_half``; ``seam_fixers="snap"``,
    default), plain tapered alignment keys on all 49/50 seams
    (``seam_fixers="keyed"``), or smooth bevels (``"none"``).

    Coordinate frame:
        ``Z = 0`` is the flat inner bed face of all tiles, with ``+Z`` as the
        build direction, centered around ``(0, 0)`` in XY.
    """

    DESIGN = DesignSpec(
        meta=DesignMeta(
            slug="foldable-foosball",
            name="2D-Printed Curved-Face Foldable Foosball",
            version="2.1.0",
            summary=(
                "Balanced 32-face soccer-ball foosball printed flat in 2D as "
                "one piece (or two halves) with true +Z spherical caps, top "
                "living hinges, and positive cantilever snap-locks."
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
                default=3.2,
                label="Shell Wall Thickness",
                unit="mm",
                min=3.0,
                max=8.0,
                step=0.2,
                group="Ball Size",
                description=(
                    "Radial wall thickness from the flat inner base to the "
                    "hinge chord plane (3.0-3.4 mm gives nimble folding and "
                    "roomy all-seam fixers; thicker walls add mass)."
                ),
            ),
            ParamSpec(
                name="layout",
                type="enum",
                default="one_piece",
                label="Print Bed Layout",
                choices=("one_piece", "single_half", "pair"),
                choice_labels=(
                    ("one_piece", "Single 1-piece 32-face clamshell net (31 hinges)"),
                    ("single_half", "One 16-face half-net (print twice)"),
                    ("pair", "Two 16-face half-nets side-by-side"),
                ),
                group="Print Layout",
                description=(
                    "Print the complete 32-face ball as one connected flat sheet, "
                    "as one repeatable 16-face half-net, or as two side-by-side halves."
                ),
            ),
            ParamSpec(
                name="printer_mode",
                type="enum",
                default="single_head",
                label="Printer Mode",
                choices=("single_head", "multi_head"),
                choice_labels=(
                    ("single_head", "Single-head (monolithic fused solid)"),
                    ("multi_head", "Multi-head / AMS (3 zero-overlap bodies + dovetail hinges)"),
                ),
                group="Print Layout",
                description=(
                    "Single-head exports a monolithic fused solid; multi-head splits "
                    "Pentagons, Hexagons, and dovetail-anchored Living Hinges into "
                    "3 zero-overlap bodies for multi-color or rigid+TPU printing."
                ),
            ),
            ParamSpec(
                name="seam_fixers",
                type="enum",
                default="snap",
                label="Plate Seam Fixers",
                choices=("snap", "keyed", "none"),
                choice_labels=(
                    ("snap", "Cantilever snap-locks + alignment keys (recommended)"),
                    ("keyed", "Plain tapered alignment tongues & funneled slots (glue-held)"),
                    ("none", "Plain beveled seams (glue only)"),
                ),
                group="Hinges & Seams",
                description=(
                    "Add bed-printed Z-flexing cantilever snap-hooks with full-nozzle "
                    "gabled catch bars on all 10 inner-star H1->H1 seams plus 4 "
                    "clamshell-clear equator H2->P2 seams and 35 alignment keys in "
                    "one_piece (or 10 axial equator snaps + 30 keys in pair/half; "
                    "'snap'), plain tapered alignment keys ('keyed'), or smooth "
                    "bevels ('none')."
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
                label="Tournament Standard (35 mm, 1-Piece)",
                values=(
                    ("ball_diameter", 35.0),
                    ("wall_thickness", 3.2),
                    ("layout", "one_piece"),
                ),
                description="Standard 35 mm 1-piece foldable foosball (~15.0 g in PETG).",
                recommended_profile="petg",
            ),
            PresetSpec(
                id="mini_table_32mm",
                label="Small Table (32 mm, 1-Piece)",
                values=(
                    ("ball_diameter", 32.0),
                    ("wall_thickness", 3.0),
                    ("layout", "one_piece"),
                ),
                description="Compact 32 mm 1-piece foosball for smaller tables (~11.5 g in PETG).",
                recommended_profile="petg",
            ),
            PresetSpec(
                id="home_table_36mm",
                label="Large Home Table (36 mm, 1-Piece)",
                values=(
                    ("ball_diameter", 36.0),
                    ("wall_thickness", 3.4),
                    ("layout", "one_piece"),
                ),
                description="Larger 36 mm 1-piece foosball (~16.7 g in PETG).",
                recommended_profile="petg",
            ),
        ),
    )

    def __init__(
        self,
        ball_diameter: float = 35.0,
        wall_thickness: float = 3.2,
        layout: Literal["one_piece", "single_half", "pair"] = "one_piece",
        hinge_thickness: float = 0.4,
        seam_gap: float = 0.8,
        profile: ProfileSpec = None,
        printer_mode: Literal["single_head", "multi_head"] = "single_head",
        seam_fixers: Literal["snap", "keyed", "none"] = "snap",
    ) -> None:
        validated = self.DESIGN.validate_params(
            {
                "ball_diameter": ball_diameter,
                "wall_thickness": wall_thickness,
                "layout": layout,
                "printer_mode": printer_mode,
                "seam_fixers": seam_fixers,
                "hinge_thickness": hinge_thickness,
                "seam_gap": seam_gap,
            }
        )
        self.ball_diameter: float = float(validated["ball_diameter"])
        self.wall_thickness: float = float(validated["wall_thickness"])
        self.layout: Literal["one_piece", "single_half", "pair"] = validated["layout"]
        self.printer_mode: Literal["single_head", "multi_head"] = validated["printer_mode"]
        self.seam_fixers: Literal["snap", "keyed", "none"] = validated["seam_fixers"]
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

        # Built tile-role caches (populated during _build)
        self._tile_roles: dict[str, Solid] = {}
        self._pair_halves: tuple[Solid, Solid] | None = None
        self._multi_groups: tuple[Solid, Solid, Solid] | None = None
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

        # 6. Gabled socket apex must remain strictly below the dome plane.
        if self.seam_fixers in ("snap", "keyed"):
            dims = self._fixer_dims()
            if dims["max_z_apex"] > self.wall_thickness - 0.16:
                sock_label = (
                    "snap-lock and alignment sockets"
                    if self.seam_fixers == "snap"
                    else "keyed alignment sockets"
                )
                raise ParamValidationError(
                    f"wall_thickness ({self.wall_thickness:.2f} mm) is too thin for "
                    f"self-supporting {sock_label} under profile "
                    f"{self.profile.name!r} (roof reaches Z={dims['max_z_apex']:.2f} mm; "
                    f"need <= {self.wall_thickness - 0.16:.2f} mm). Increase "
                    f"wall_thickness or set seam_fixers='none'.",
                    field="wall_thickness",
                )
        if self.seam_fixers == "snap":
            sdims_max_z = max(
                self._snap_dims("hh")["max_z_apex"],
                self._snap_dims("eq")["max_z_apex"],
            )
            if sdims_max_z > self.wall_thickness - 0.10:
                raise ParamValidationError(
                    f"wall_thickness ({self.wall_thickness:.2f} mm) is too thin for "
                    f"self-supporting cantilever snap sockets under profile "
                    f"{self.profile.name!r} (roof reaches Z={sdims_max_z:.2f} mm; "
                    f"need <= {self.wall_thickness - 0.10:.2f} mm). Increase "
                    f"wall_thickness or use seam_fixers='keyed'/'none'.",
                    field="wall_thickness",
                )

    def _fixer_dims(self) -> dict[str, float]:
        """Compute scaled bed-printed tapered alignment tongue & gabled socket dimensions (mm).

        Auto-scales down gracefully on small diameters or generous-slip profiles
        so the ``<= 42 deg`` level-ridge socket roof stays strictly below
        ``wall_thickness`` and tongues stay strictly clear of facing tiles in the
        flat 2D net.
        """
        h = self.wall_thickness
        pent_bed_apothem = self.pent_apothem - h * _TAN_ALPHA_5
        pent_bed_edge = 2.0 * pent_bed_apothem * math.tan(math.pi / 5.0)
        # Minimum flat bed separation between non-hinged tiles (narrowest wedge at P2-H1)
        min_bed_gap = 0.1554 * self.edge_length + h * (_TAN_ALPHA_5 + _TAN_ALPHA_6)

        l_nom = min(
            _TONGUE_MAX_LENGTH_MM,
            _TONGUE_LENGTH_APOTHEM_RATIO * pent_bed_apothem,
            min_bed_gap - self.seam_gap - 0.35,
        )
        t_nom = min(_TONGUE_MAX_THICKNESS_MM, _TONGUE_THICKNESS_WALL_RATIO * h)
        w_base_nom = min(_TONGUE_MAX_BASE_WIDTH_MM, _TONGUE_BASE_EDGE_RATIO * pent_bed_edge)

        slip_r = self.profile.slip.radial
        slip_z = self.profile.slip.axial
        tan_gable = math.tan(math.radians(_SOCKET_GABLE_DEG))

        def _pair_z_apex(
            sa: int, sb: int, l_t: float, t_t: float, w_b: float, w_tip: float, flare: float
        ) -> float:
            tan_a = _TAN_ALPHA_5 if sa == 5 else _TAN_ALPHA_6
            tan_b = _TAN_ALPHA_5 if sb == 5 else _TAN_ALPHA_6
            theta = math.atan(tan_a) + math.atan(tan_b)
            cos_t, sin_t = math.cos(theta), math.sin(theta)

            def _zb(dx_a: float, z_a: float) -> float:
                xr = dx_a - h * tan_a
                zr = z_a - h
                return h + (xr * sin_t + zr * cos_t)

            zb_0 = _zb(0.0, t_t)
            zb_tip = _zb(l_t, t_t)
            hw_deep = w_tip / 2.0 + slip_r
            hw_base = w_b / 2.0 + slip_r + _SOCKET_BASE_LEADIN_MM
            hw_mouth = hw_base + flare
            return max(
                zb_tip + slip_z + hw_deep / tan_gable,
                zb_0 + slip_z + hw_mouth / tan_gable,
            )

        def _solve(scale: float) -> dict[str, float]:
            l_t = l_nom * scale
            t_t = max(0.60, t_nom * scale)
            w_b = max(1.10, w_base_nom * (0.70 + 0.30 * scale))
            w_tip = max(0.55, _TONGUE_TIP_WIDTH_RATIO * w_b)
            flare = _SOCKET_MOUTH_FLARE_MM * (0.70 + 0.30 * scale)
            max_z = max(
                _pair_z_apex(6, 6, l_t, t_t, w_b, w_tip, flare),
                _pair_z_apex(6, 5, l_t, t_t, w_b, w_tip, flare),
                _pair_z_apex(5, 6, l_t, t_t, w_b, w_tip, flare),
            )
            return {
                "l_tongue": l_t,
                "t_tongue": t_t,
                "w_base": w_b,
                "w_tip": w_tip,
                "mouth_flare": flare,
                "max_z_apex": max_z,
            }

        res = _solve(1.0)
        z_limit = h - 0.35
        if res["max_z_apex"] > z_limit:
            lo_s, hi_s = _FIXER_MIN_SCALE, 1.0
            if _solve(lo_s)["max_z_apex"] <= z_limit:
                for _ in range(18):
                    mid_s = 0.5 * (lo_s + hi_s)
                    if _solve(mid_s)["max_z_apex"] <= z_limit:
                        lo_s = mid_s
                    else:
                        hi_s = mid_s
                res = _solve(lo_s)
            else:
                res = _solve(lo_s)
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

        z_center = h - face_dist
        z_top = h + dome_h + _WASTE_OVERCUT_MM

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

        sphere = bd.Sphere(r_ball).moved(bd.Location((0.0, 0.0, z_center)))

        tile = (
            Solid.from_native(frustum)
            .intersect(Solid.from_native(inset_prism))
            .intersect(Solid.from_native(sphere))
        )
        assert tile.solid_count == 1, (
            f"Expected single solid for {sides}-gon tile, got {tile.solid_count}"
        )
        return tile

    def _build_alignment_tongue(self, sides: int) -> Solid:
        """Build one flat ``Z = 0`` 4-layer tapered alignment tongue pointing along ``+X``."""
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        a_bed = (
            self.pent_apothem - h * _TAN_ALPHA_5
            if sides == 5
            else self.hex_apothem - h * _TAN_ALPHA_6
        )
        d = self._fixer_dims()
        l_t = d["l_tongue"]
        t_t = d["t_tongue"]
        w_b = d["w_base"]
        w_tip = d["w_tip"]

        pts = [
            (a_bed - _TONGUE_EMBED_MM, -w_b / 2.0, 0.0),
            (a_bed, -w_b / 2.0, 0.0),
            (a_bed + l_t, -w_tip / 2.0, 0.0),
            (a_bed + l_t, w_tip / 2.0, 0.0),
            (a_bed, w_b / 2.0, 0.0),
            (a_bed - _TONGUE_EMBED_MM, w_b / 2.0, 0.0),
        ]
        return Solid.from_native(bd.extrude(bd.Face(bd.Wire.make_polygon(pts)), amount=t_t))

    def _build_alignment_socket_cutter(self, sides_a: int, sides_b: int) -> Solid:
        """Build a funneled ``<= 42°`` level-ridge gabled mortise cutter in Plate B's ``+X`` frame."""
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        tan_a = _TAN_ALPHA_5 if sides_a == 5 else _TAN_ALPHA_6
        tan_b = _TAN_ALPHA_5 if sides_b == 5 else _TAN_ALPHA_6
        a_nom_b = self.pent_apothem if sides_b == 5 else self.hex_apothem
        theta = math.atan(tan_a) + math.atan(tan_b)
        cos_t, sin_t = math.cos(theta), math.sin(theta)

        d = self._fixer_dims()
        l_t = d["l_tongue"]
        t_t = d["t_tongue"]
        w_b = d["w_base"]
        w_tip = d["w_tip"]
        flare = d["mouth_flare"]
        slip_r = self.profile.slip.radial
        slip_z = self.profile.slip.axial
        tan_gable = math.tan(math.radians(_SOCKET_GABLE_DEG))

        def _map_a_to_b(dx_a: float, z_a: float) -> tuple[float, float]:
            xr = dx_a - h * tan_a
            zr = z_a - h
            xb_rel = xr * cos_t - zr * sin_t
            zb_rel = xr * sin_t + zr * cos_t
            return (a_nom_b - xb_rel, h + zb_rel)

        # Because the tongue narrows linearly with dx_a and dx_a decreases as z_a drops at
        # fixed xb, the widest seated cross-section at any xb lies on the bottom (z_a = 0).
        xb_0_lo, _ = _map_a_to_b(0.0, 0.0)
        _, zb_0_hi = _map_a_to_b(0.0, t_t)
        xb_tip_lo, _ = _map_a_to_b(l_t, 0.0)
        _, zb_tip_hi = _map_a_to_b(l_t, t_t)

        x_deep = xb_tip_lo - slip_r - 0.12
        x_bevel_out = a_nom_b + 1.2
        hw_deep = w_tip / 2.0 + slip_r
        hw_base = w_b / 2.0 + slip_r + _SOCKET_BASE_LEADIN_MM
        hw_mouth = hw_base + flare

        # Keep the ridge level at the minimum height that clears both the high narrow tip
        # and the lower wide mouth with exact 42 deg gable flanks (zero overhangs, C3-clean).
        z_apex = max(
            zb_tip_hi + slip_z + hw_deep / tan_gable,
            zb_0_hi + slip_z + hw_mouth / tan_gable,
        )

        def _house(x_val: float, hw: float):
            z_e = z_apex - hw / tan_gable
            return bd.Face(
                bd.Wire.make_polygon(
                    [
                        (x_val, -hw, -0.5),
                        (x_val, hw, -0.5),
                        (x_val, hw, z_e),
                        (x_val, 0.0, z_apex),
                        (x_val, -hw, z_e),
                    ]
                )
            )

        f_deep = _house(x_deep, hw_deep)
        f_tip = _house(xb_tip_lo, hw_deep)
        f_base = _house(xb_0_lo, hw_base)
        f_out = _house(x_bevel_out, hw_mouth)
        return Solid.from_native(
            bd.loft([f_deep, f_tip]).fuse(bd.loft([f_tip, f_base]), bd.loft([f_base, f_out]))
        )

    def _snap_dims(self, kind: Literal["hh", "eq"] = "hh") -> dict[str, float]:
        """Compute scaled Z-flexing cantilever snap-hook & stepped gabled socket dimensions (mm).

        ``kind="hh"`` sizes the 10 inner-star ``H1->H1`` snap-locks inside the
        24° ``H1-H1`` flat-net wedge; ``kind="eq"`` sizes the 4/10 exterior
        ``H2->P2`` equator snap-locks (4 clamshell-clear seams in ``one_piece``;
        all 10 axial seams in ``pair`` / 2× ``single_half``).  Both carry a constant ``0.90 mm``
        (2-line) finger width and a ``0.46 mm`` (>= 1 full extrusion line) flat
        top barb crest at ``Z = 0.40..0.80 mm``, auto-scaling smoothly on thin
        walls or high-slip profiles so the ``<= 42°`` stepped pocket stays
        strictly below ``wall_thickness``.
        """
        h = self.wall_thickness
        pent_bed_apothem = self.pent_apothem - h * _TAN_ALPHA_5
        pent_bed_edge = 2.0 * pent_bed_apothem * math.tan(math.pi / 5.0)
        if kind == "hh":
            wedge_bed_gap = 0.3090 * self.edge_length + 2.0 * h * _TAN_ALPHA_6
            l_nom = min(
                _SNAP_HH_MAX_LENGTH_MM,
                _SNAP_HH_LENGTH_APOTHEM_RATIO * pent_bed_apothem,
                max(0.85, wedge_bed_gap - self.seam_gap - 1.77),
            )
            sb = 6
        else:
            l_nom = min(
                _SNAP_EQ_MAX_LENGTH_MM,
                _SNAP_EQ_LENGTH_APOTHEM_RATIO * pent_bed_apothem,
            )
            sb = 5

        recess_nom = min(_SNAP_MAX_RECESS_MM, _SNAP_RECESS_APOTHEM_RATIO * pent_bed_apothem)
        w_f_nom = min(_SNAP_FINGER_WIDTH_MM, 0.36 * pent_bed_edge)

        slip_r = self.profile.slip.radial
        lat_r = max(_SNAP_MIN_LAT_CLEARANCE_MM, 0.5 * (slip_r + self.profile.free.radial))
        slip_z = self.profile.slip.axial
        tan_gable = math.tan(math.radians(_SOCKET_GABLE_DEG))

        def _pair_z_apex(
            l_t: float,
            t_b: float,
            h_b: float,
            x_ct: float,
            w_f: float,
        ) -> float:
            tan_a = _TAN_ALPHA_6
            tan_b = _TAN_ALPHA_5 if sb == 5 else _TAN_ALPHA_6
            theta = math.atan(tan_a) + math.atan(tan_b)
            cos_t, sin_t = math.cos(theta), math.sin(theta)

            def _zb(dx_a: float, z_a: float) -> float:
                xr = dx_a - h * tan_a
                zr = z_a - h
                return h + (xr * sin_t + zr * cos_t)

            zb_cat_top = _zb(x_ct, t_b + h_b)
            zb_tip_top = _zb(l_t, t_b + h_b)
            hw_pock = w_f / 2.0 + lat_r
            return max(zb_tip_top, zb_cat_top) + slip_z + hw_pock / tan_gable

        def _solve(scale: float) -> dict[str, float]:
            l_t = max(0.85, l_nom * (0.70 + 0.30 * scale))
            t_b = _SNAP_BEAM_THICKNESS_MM
            h_b = max(0.28, _SNAP_BARB_HEIGHT_MM * scale)
            crest = min(_SNAP_CREST_LEN_MM, 0.44 * l_t)
            x_ct = l_t - crest
            w_f = max(0.75, w_f_nom * (0.78 + 0.22 * scale))
            rec = max(0.55, recess_nom * (0.75 + 0.25 * scale))
            max_z = _pair_z_apex(l_t, t_b, h_b, x_ct, w_f)
            return {
                "l_tongue": l_t,
                "t_beam": t_b,
                "h_barb": h_b,
                "crest_len": crest,
                "x_catch": x_ct,
                "x_catch_top": x_ct,
                "x_peak": l_t,
                "w_beam": w_f,
                "w_barb": w_f,
                "recess": rec,
                "max_z_apex": max_z,
            }

        res = _solve(1.0)
        z_limit = h - 0.14
        if res["max_z_apex"] > z_limit:
            lo_s, hi_s = _SNAP_MIN_SCALE, 1.0
            if _solve(lo_s)["max_z_apex"] <= z_limit:
                for _ in range(18):
                    mid_s = 0.5 * (lo_s + hi_s)
                    if _solve(mid_s)["max_z_apex"] <= z_limit:
                        lo_s = mid_s
                    else:
                        hi_s = mid_s
                res = _solve(lo_s)
            else:
                res = _solve(lo_s)
        return res

    def _build_snap_tongue_and_relief(
        self, kind: Literal["hh", "eq"]
    ) -> tuple[Solid, Solid]:
        """Build one Z-flexing cantilever snap-tongue and its ``42°`` gabled root relief cutter."""
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        a_bed = self.hex_apothem - h * _TAN_ALPHA_6
        d = self._snap_dims(kind)
        l_t = d["l_tongue"]
        t_b = d["t_beam"]
        h_b = d["h_barb"]
        x_ct = d["x_catch_top"]
        w_f = d["w_beam"]
        rec = d["recess"]
        tan_g = math.tan(math.radians(_SOCKET_GABLE_DEG))

        xz_pts = [
            (a_bed - rec - 0.45, 0.0),
            (a_bed + l_t, 0.0),
            (a_bed + l_t, t_b + h_b),
            (a_bed + x_ct, t_b + h_b),
            (a_bed + x_ct, t_b),
            (a_bed - rec - 0.45, t_b),
        ]
        xz_face = bd.Face(bd.Wire.make_polygon([(x, -w_f / 2.0, z) for x, z in xz_pts]))
        tongue = Solid.from_native(bd.extrude(xz_face, amount=w_f, dir=(0, 1, 0)))

        side_relief = max(_SNAP_RELIEF_SIDE_MM, self.profile.free.radial)
        hw_rel = w_f / 2.0 + side_relief
        z_eave = t_b + 0.25
        z_ap = z_eave + hw_rel / tan_g

        def _rel_house(xv: float):
            return bd.Face(
                bd.Wire.make_polygon(
                    [
                        (xv, -hw_rel, -0.5),
                        (xv, hw_rel, -0.5),
                        (xv, hw_rel, z_eave),
                        (xv, 0.0, z_ap),
                        (xv, -hw_rel, z_eave),
                    ]
                )
            )

        relief = Solid.from_native(bd.loft([_rel_house(a_bed - rec), _rel_house(a_bed + 1.2)]))
        return tongue, relief

    def _build_snap_socket_cutter(self, kind: Literal["hh", "eq"]) -> Solid:
        """Build a stepped ``<= 42°`` gabled snap-catch pocket in Plate B's ``+X`` edge frame."""
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        sides_b = 6 if kind == "hh" else 5
        tan_a = _TAN_ALPHA_6
        tan_b = _TAN_ALPHA_5 if sides_b == 5 else _TAN_ALPHA_6
        a_nom_b = self.pent_apothem if sides_b == 5 else self.hex_apothem
        theta = math.atan(tan_a) + math.atan(tan_b)
        cos_t, sin_t = math.cos(theta), math.sin(theta)

        d = self._snap_dims(kind)
        l_t = d["l_tongue"]
        t_b = d["t_beam"]
        h_b = d["h_barb"]
        x_ct = d["x_catch_top"]
        w_f = d["w_beam"]
        slip_r = self.profile.slip.radial
        lat_r = max(_SNAP_MIN_LAT_CLEARANCE_MM, 0.5 * (slip_r + self.profile.free.radial))
        slip_z = self.profile.slip.axial
        tan_g = math.tan(math.radians(_SOCKET_GABLE_DEG))

        def _map_a_to_b(dx_a: float, z_a: float) -> tuple[float, float]:
            xr = dx_a - h * tan_a
            zr = z_a - h
            xb_rel = xr * cos_t - zr * sin_t
            zb_rel = xr * sin_t + zr * cos_t
            return (a_nom_b - xb_rel, h + zb_rel)

        xb_0_lo, _ = _map_a_to_b(0.0, 0.0)
        xb_cat_bot, _ = _map_a_to_b(x_ct, t_b)
        xb_cat_top, zb_cat_top = _map_a_to_b(x_ct, t_b + h_b)
        xb_tip_lo, _ = _map_a_to_b(l_t, 0.0)
        _, zb_tip_top = _map_a_to_b(l_t, t_b + h_b)

        xb_step = max(xb_cat_bot, xb_cat_top) + slip_r
        x_deep = xb_tip_lo - slip_r - 0.12
        x_out = a_nom_b + 1.2

        hw_pock = w_f / 2.0 + lat_r
        hw_bar = hw_pock
        hw_mouth = hw_bar + _SNAP_MOUTH_FLARE_MM

        l_eff = d["recess"] + x_ct
        # Cap entry drop on short beams (sub-30 mm diameters) so cantilever strain stays elastic.
        entry_drop = min(
            (_SNAP_ENTRY_DROP_MM + _SNAP_ENTRY_SLIP_COMP * slip_r)
            * (h_b / _SNAP_BARB_HEIGHT_MM),
            0.095 * l_eff,
        )
        z_apex_low = (zb_cat_top - entry_drop) + (w_f / 2.0) / tan_g
        z_apex_high = max(zb_tip_top, zb_cat_top) + slip_z + hw_pock / tan_g

        def _house(xv: float, hw: float, za: float):
            ze = max(0.15, za - hw / tan_g)
            return bd.Face(
                bd.Wire.make_polygon(
                    [
                        (xv, -hw, -0.5),
                        (xv, hw, -0.5),
                        (xv, hw, ze),
                        (xv, 0.0, za),
                        (xv, -hw, ze),
                    ]
                )
            )

        pocket = bd.loft(
            [_house(x_deep, hw_pock, z_apex_high), _house(xb_step, hw_pock, z_apex_high)]
        )
        x_entry_mid = max(xb_0_lo, xb_step + 0.08)
        entry = bd.loft(
            [_house(xb_step, hw_bar, z_apex_low), _house(x_entry_mid, hw_bar + 0.14, z_apex_low)]
        ).fuse(
            bd.loft(
                [_house(x_entry_mid, hw_bar + 0.14, z_apex_low), _house(x_out, hw_mouth, z_apex_low)]
            )
        )
        return Solid.from_native(pocket.fuse(entry))

    def _build_master_hinge(self) -> Solid:
        """Build one living-hinge bridge centered at (0, 0) spanning Z=[H-t, H]."""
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

        # Multi-head XY bowtie/dovetail interlock profile, bounded inside P0's
        # narrowing chord at anchor depth so adjacent anchors keep >= 0.90 mm web.
        pent_inset_apothem = self.pent_apothem - self.seam_inset
        pent_inset_edge = 2.0 * pent_inset_apothem * math.tan(math.pi / 5.0)
        d_anchor = min(_DOVETAIL_MAX_DEPTH_MM, 0.28 * pent_inset_apothem)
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

    def _tile_placements_2d(
        self,
    ) -> tuple[
        list[tuple[int, float, float, float]],
        list[tuple[float, float, float]],
    ]:
        """Compute exact 2D tile centers/rotations and hinge bridge midpoints for one 16-face half."""
        a5 = self.pent_apothem
        a6 = self.hex_apothem

        rot_p0 = -90.0
        tiles: list[tuple[int, float, float, float]] = [(5, 0.0, 0.0, rot_p0)]
        hinges: list[tuple[float, float, float]] = []

        for k in range(5):
            ang_deg = rot_p0 + 36.0 + 72.0 * k
            ang = math.radians(ang_deg)
            ca, sa = math.cos(ang), math.sin(ang)

            h1x = (a5 + a6) * ca
            h1y = (a5 + a6) * sa
            rot_h1 = ang_deg + 30.0
            tiles.append((6, h1x, h1y, rot_h1))
            hinges.append((a5 * ca, a5 * sa, ang_deg))

            ang_p2_deg = ang_deg + 60.0
            ang_p2 = math.radians(ang_p2_deg)
            cp2, sp2 = math.cos(ang_p2), math.sin(ang_p2)
            p2x = h1x + (a6 + a5) * cp2
            p2y = h1y + (a6 + a5) * sp2
            rot_p2 = ang_p2_deg + 180.0 - 36.0
            tiles.append((5, p2x, p2y, rot_p2))
            hinges.append((h1x + a6 * cp2, h1y + a6 * sp2, ang_p2_deg))

            h2x = h1x + 2.0 * a6 * ca
            h2y = h1y + 2.0 * a6 * sa
            tiles.append((6, h2x, h2y, rot_h1))
            hinges.append((h1x + a6 * ca, h1y + a6 * sa, ang_deg))

        return tiles, hinges

    def _one_piece_placements_2d(
        self,
    ) -> tuple[
        list[tuple[int, float, float, float, str]],
        list[tuple[float, float, float]],
        dict[int, list[int]],
    ]:
        """Compute centered 2D placements, 31 hinges, and tile-hinge incidence for ``one_piece``.

        Attaches the Southern 16-face half-net to North ``H2_0`` (idx 3, local 330° edge)
        via South ``P2_1`` (idx 16 + 5 = 21, local 180° edge) across the 31st connecting
        hinge, then centers the entire 32-face net at ``(0, 0)``.
        """
        half_tiles, half_hinges = self._tile_placements_2d()

        # Connecting edge on North H2_0 (idx 3, world outward normal = -54 deg)
        _, nh2x, nh2y, _ = half_tiles[3]
        n_ang_deg = -54.0
        n_ang = math.radians(n_ang_deg)
        mx_n = nh2x + self.hex_apothem * math.cos(n_ang)
        my_n = nh2y + self.hex_apothem * math.sin(n_ang)

        # Matching edge on South P2_1 (idx 5, local outward normal = 180 deg)
        _, sp2x, sp2y, srot_p2 = half_tiles[5]
        s_out_deg = srot_p2 + 180.0
        s_ang = math.radians(s_out_deg)
        mx_s = sp2x + self.pent_apothem * math.cos(s_ang)
        my_s = sp2y + self.pent_apothem * math.sin(s_ang)

        delta_deg = (n_ang_deg + 180.0) - s_out_deg
        dr = math.radians(delta_deg)
        cd, sd = math.cos(dr), math.sin(dr)
        rmx_s = mx_s * cd - my_s * sd
        rmy_s = mx_s * sd + my_s * cd
        tx, ty = mx_n - rmx_s, my_n - rmy_s

        # In one_piece snap mode, the 4 N[H2]->S[P2] equator seams clear the 31st-hinge
        # clamshell swing via pure downward cantilever flex, while the 5 S[H2]->N[P2]
        # equator seams carry funneled alignment keys ("H2_KEY" -> "P2_KEY") so south
        # fingers never sweep sideways into north pocket walls during the clamshell arc.
        use_keyed_sn = self.seam_fixers == "snap"

        raw_tiles: list[tuple[int, float, float, float, str]] = []
        for idx, (sides, cx, cy, rot) in enumerate(half_tiles):
            if idx == 0:
                role = "P0"
            elif idx == 3:
                role = "H2_BRIDGE"
            elif (idx - 1) % 3 == 0:
                role = "H1"
            elif (idx - 1) % 3 == 1:
                role = "P2_KEY" if use_keyed_sn else "P2"
            else:
                role = "H2"
            raw_tiles.append((sides, cx, cy, rot, role))

        for idx, (sides, cx, cy, rot) in enumerate(half_tiles):
            if idx == 0:
                role = "P0"
            elif idx == 5:
                role = "P2_BRIDGE"
            elif (idx - 1) % 3 == 0:
                role = "H1"
            elif (idx - 1) % 3 == 1:
                role = "P2"
            else:
                role = "H2_KEY" if use_keyed_sn else "H2"
            rx = cx * cd - cy * sd + tx
            ry = cx * sd + cy * cd + ty
            raw_tiles.append((sides, rx, ry, rot + delta_deg, role))

        raw_hinges: list[tuple[float, float, float]] = list(half_hinges)
        for hx, hy, hang in half_hinges:
            rx = hx * cd - hy * sd + tx
            ry = hx * sd + hy * cd + ty
            raw_hinges.append((rx, ry, hang + delta_deg))
        # 31st hinge connecting North H2_0 (idx 3) and South P2_1 (idx 21)
        raw_hinges.append((mx_n, my_n, n_ang_deg))

        # Center around (0, 0) in XY
        xs = [t[1] for t in raw_tiles]
        ys = [t[2] for t in raw_tiles]
        cx0 = 0.5 * (min(xs) + max(xs))
        cy0 = 0.5 * (min(ys) + max(ys))
        tiles = [(s, x - cx0, y - cy0, r, role) for s, x, y, r, role in raw_tiles]
        hinges = [(x - cx0, y - cy0, a) for x, y, a in raw_hinges]

        incident: dict[int, list[int]] = {
            0: [3 * k for k in range(5)],
            16: [15 + 3 * k for k in range(5)],
        }
        for k in range(5):
            incident[1 + 3 * k] = [3 * k, 3 * k + 1, 3 * k + 2]
            incident[2 + 3 * k] = [3 * k + 1]
            incident[3 + 3 * k] = [3 * k + 2]
            incident[16 + 1 + 3 * k] = [15 + 3 * k, 15 + 3 * k + 1, 15 + 3 * k + 2]
            incident[16 + 2 + 3 * k] = [15 + 3 * k + 1]
            incident[16 + 3 + 3 * k] = [15 + 3 * k + 2]
        # Attach 31st hinge (index 30) to North H2_0 (idx 3) and South P2_1 (idx 21)
        incident[3].append(30)
        incident[21].append(30)
        return tiles, hinges, incident

    def _build_tile_roles(self) -> dict[str, Solid]:
        """Build the reusable master tile variants (with or without keyed alignment fixers)."""
        pent_raw = self._build_master_tile(5)
        hex_raw = self._build_master_tile(6)
        if self.seam_fixers == "none":
            return {
                "P0": pent_raw,
                "H1": hex_raw,
                "P2": pent_raw,
                "P2_BRIDGE": pent_raw,
                "H2": hex_raw,
                "H2_BRIDGE": hex_raw,
            }

        t5 = self._build_alignment_tongue(5)
        t6 = self._build_alignment_tongue(6)
        s_hh = self._build_alignment_socket_cutter(6, 6)
        s_hp = self._build_alignment_socket_cutter(6, 5)
        s_ph = self._build_alignment_socket_cutter(5, 6)

        # Intra-half symmetric open-seam assignment (5-fold rotationally symmetric, 40 seams):
        #   H1 (90) -> H1 (210) [HH],  H1 (270) -> P2 (324) [HP]
        #   P2 (108) -> H2 (90) [PH],  P2 (252) -> H2 (210) [PH]
        # Axial equator assignment (10 seams in pair/2x single_half; 9 in one_piece):
        #   H2 (330) -> P2 (180) [HP] (identical-half compatible; omitted on one_piece bridge).
        # Oblique H2(30)<->H2(30) & H2(270)<->H2(270) equator bevels stay smooth so folded cups
        # close cleanly by either straight axial press or 31st-hinge clamshell swing without jam.
        if self.seam_fixers == "snap":
            # Inner-star H1->H1 (10) and axial equator H2->P2 (4 clamshell-clean N[H2]->S[P2]
            # seams in one_piece; all 10 axial seams in pair / 2x single_half) carry full-nozzle
            # Z-flexing cantilever snap-hooks.  Remaining open seams (35 in one_piece including
            # the 5 S[H2]->N[P2] clamshell seams via H2_KEY/P2_KEY; 30 in pair/half) carry
            # zero-collision tapered alignment keys (49/50 total engaged seams).
            st_hh, rel_hh = self._build_snap_tongue_and_relief("hh")
            st_eq, rel_eq = self._build_snap_tongue_and_relief("eq")
            ss_hh = self._build_snap_socket_cutter("hh")
            ss_eq = self._build_snap_socket_cutter("eq")

            h1 = (
                hex_raw.cut(rel_hh.rotate("Z", 90.0))
                .cut(ss_hh.rotate("Z", 210.0))
                .union(st_hh.rotate("Z", 90.0))
                .union(t6.rotate("Z", 270.0))
            )
            p2_bridge = (
                pent_raw.union(t5.rotate("Z", 108.0))
                .union(t5.rotate("Z", 252.0))
                .cut(s_hp.rotate("Z", 324.0))
            )
            p2 = p2_bridge.cut(ss_eq.rotate("Z", 180.0))
            p2_key = p2_bridge.cut(s_hp.rotate("Z", 180.0))
            h2_bridge = hex_raw.cut(s_ph.rotate("Z", 90.0)).cut(s_ph.rotate("Z", 210.0))
            h2 = h2_bridge.cut(rel_eq.rotate("Z", 330.0)).union(st_eq.rotate("Z", 330.0))
            h2_key = h2_bridge.union(t6.rotate("Z", 330.0))
        else:
            h1 = (
                hex_raw.union(t6.rotate("Z", 90.0))
                .union(t6.rotate("Z", 270.0))
                .cut(s_hh.rotate("Z", 210.0))
            )
            p2_bridge = (
                pent_raw.union(t5.rotate("Z", 108.0))
                .union(t5.rotate("Z", 252.0))
                .cut(s_hp.rotate("Z", 324.0))
            )
            p2 = p2_bridge.cut(s_hp.rotate("Z", 180.0))
            h2_bridge = hex_raw.cut(s_ph.rotate("Z", 90.0)).cut(s_ph.rotate("Z", 210.0))
            h2 = h2_bridge.union(t6.rotate("Z", 330.0))
            p2_key = None
            h2_key = None

        roles = {
            "P0": pent_raw,
            "H1": h1,
            "P2": p2,
            "P2_BRIDGE": p2_bridge,
            "H2": h2,
            "H2_BRIDGE": h2_bridge,
        }
        if p2_key is not None and h2_key is not None:
            roles["P2_KEY"] = p2_key
            roles["H2_KEY"] = h2_key
        for name, tile in roles.items():
            assert tile.solid_count == 1, f"Tile role {name} split into {tile.solid_count} solids"
        return roles

    def _assemble_net(
        self,
        tile_specs: list[tuple[int, float, float, float, str]],
        hinge_specs: list[tuple[float, float, float]],
        incident: dict[int, list[int]],
        roles: dict[str, Solid],
        hinge_master: Solid,
    ) -> tuple[Solid, tuple[Solid, Solid, Solid] | None]:
        bd = require_build123d("FoldableFoosball")
        placed_hinges = [
            hinge_master.rotate("Z", ang_deg).translate((mx, my, 0.0))
            for mx, my, ang_deg in hinge_specs
        ]
        placed_tiles = [
            roles[role].rotate("Z", rot_deg).translate((cx, cy, 0.0))
            for _, cx, cy, rot_deg, role in tile_specs
        ]

        groups: tuple[Solid, Solid, Solid] | None = None
        if self.printer_mode == "multi_head":
            pent_shapes = []
            hex_shapes = []
            for idx, tile in enumerate(placed_tiles):
                cut_tile = tile
                for h_idx in incident[idx]:
                    cut_tile = cut_tile.cut(placed_hinges[h_idx])
                if tile_specs[idx][0] == 5:
                    pent_shapes.append(cut_tile.to_build123d())
                else:
                    hex_shapes.append(cut_tile.to_build123d())
            groups = (
                Solid.from_native(bd.Compound(pent_shapes)),
                Solid.from_native(bd.Compound(hex_shapes)),
                Solid.from_native(bd.Compound([h_s.to_build123d() for h_s in placed_hinges])),
            )

        native_shapes = [p.to_build123d() for p in placed_tiles] + [
            h_s.to_build123d() for h_s in placed_hinges
        ]
        fused = Solid.from_native(native_shapes[0].fuse(*native_shapes[1:]))
        assert fused.solid_count == 1, (
            f"Expected single monolithic net solid, got {fused.solid_count}"
        )
        return fused, groups

    def _half_specs(
        self, h2_role: str
    ) -> tuple[
        list[tuple[int, float, float, float, str]],
        list[tuple[float, float, float]],
        dict[int, list[int]],
    ]:
        half_tiles, half_hinges = self._tile_placements_2d()
        specs: list[tuple[int, float, float, float, str]] = []
        for idx, (sides, cx, cy, rot) in enumerate(half_tiles):
            if idx == 0:
                role = "P0"
            elif (idx - 1) % 3 == 0:
                role = "H1"
            elif (idx - 1) % 3 == 1:
                role = "P2"
            else:
                role = h2_role
            specs.append((sides, cx, cy, rot, role))
        incident: dict[int, list[int]] = {0: [3 * k for k in range(5)]}
        for k in range(5):
            incident[1 + 3 * k] = [3 * k, 3 * k + 1, 3 * k + 2]
            incident[2 + 3 * k] = [3 * k + 1]
            incident[3 + 3 * k] = [3 * k + 2]
        return specs, half_hinges, incident

    def _build(self) -> Solid:
        bd = require_build123d("FoldableFoosball")
        roles = self._build_tile_roles()
        self._tile_roles = roles
        hinge_master = self._build_master_hinge()

        if self.layout == "one_piece":
            tile_specs, hinge_specs, incident = self._one_piece_placements_2d()
            fused, groups = self._assemble_net(
                tile_specs, hinge_specs, incident, roles, hinge_master
            )
            self._multi_groups = groups
            return fused

        if self.layout == "single_half":
            tile_specs, hinge_specs, incident = self._half_specs("H2")
            fused, groups = self._assemble_net(
                tile_specs, hinge_specs, incident, roles, hinge_master
            )
            self._multi_groups = groups
            return fused

        # layout == "pair": two identical symmetric 16-face halves side-by-side
        half_specs, half_hinges, half_inc = self._half_specs("H2")
        half_solid, half_groups = self._assemble_net(
            half_specs, half_hinges, half_inc, roles, hinge_master
        )
        bb_h = half_solid.bounding_box()
        span_x = bb_h.xmax - bb_h.xmin
        shift = (span_x + _PAIR_GAP_MM) / 2.0
        left = half_solid.translate((-shift, 0.0, 0.0))
        right = half_solid.translate((shift, 0.0, 0.0))
        self._pair_halves = (left, right)

        if half_groups is not None:
            self._multi_groups = tuple(
                Solid.from_native(
                    bd.Compound(
                        [
                            g.translate((-shift, 0.0, 0.0)).to_build123d(),
                            g.translate((shift, 0.0, 0.0)).to_build123d(),
                        ]
                    )
                )
                for g in half_groups
            )  # type: ignore[assignment]

        pair = Solid.from_native(bd.Compound([left.to_build123d(), right.to_build123d()]))
        assert pair.solid_count == 2, (
            f"Expected 2 solids for layout='pair', got {pair.solid_count}"
        )
        return pair

    def to_assembly(self) -> Assembly:
        """Return a named, colored :class:`Assembly` for single- or multi-head 3MF export."""
        asm = Assembly(name=f"foldable_foosball_{self.ball_diameter:g}mm")

        if self.printer_mode == "single_head":
            if self.layout == "one_piece":
                asm.add(
                    self._solid,
                    name="Foosball Net",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
            elif self.layout == "single_half":
                asm.add(
                    self._solid,
                    name="Foosball Half",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
            else:
                assert self._pair_halves is not None
                asm.add(
                    self._pair_halves[0],
                    name="Foosball Half 1",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
                asm.add(
                    self._pair_halves[1],
                    name="Foosball Half 2",
                    color=_COLOR_SINGLE_HEAD,
                    material_role="structural",
                )
            return asm

        assert self._multi_groups is not None
        pent_g, hex_g, hinge_g = self._multi_groups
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
        """Return all 32 curved tiles (including active alignment fixers) folded into a 3D ball.

        Ball center lies at ``(0, 0, 0)`` with outer spherical surface at radius
        ``ball_diameter / 2``.
        """
        bd = require_build123d("FoldableFoosball")
        h = self.wall_thickness
        tiles_spec, hinges_spec = self._tile_placements_2d()
        theta_hp_deg = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
        theta_hh_deg = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))
        center_z = h - self.pent_face_dist

        def _hinge_axis(idx: int):
            mx, my, ang_deg = hinges_spec[idx]
            ang = math.radians(ang_deg)
            return bd.Axis((mx, my, h), (-math.sin(ang), math.cos(ang), 0.0))

        use_keyed_sn = self.layout == "one_piece" and self.seam_fixers == "snap"

        def _fold_hemi(is_south: bool) -> list[Solid]:
            out: list[Solid] = []
            for idx, (_, cx, cy, rot_deg) in enumerate(tiles_spec):
                if idx == 0:
                    role = "P0"
                elif (idx - 1) % 3 == 0:
                    role = "H1"
                elif (idx - 1) % 3 == 1:
                    if self.layout == "one_piece" and is_south and idx == 5:
                        role = "P2_BRIDGE"
                    elif use_keyed_sn and not is_south:
                        role = "P2_KEY"
                    else:
                        role = "P2"
                else:
                    if self.layout == "one_piece" and not is_south and idx == 3:
                        role = "H2_BRIDGE"
                    elif use_keyed_sn and is_south:
                        role = "H2_KEY"
                    else:
                        role = "H2"

                sh = self._tile_roles[role].rotate("Z", rot_deg).translate((cx, cy, 0.0)).to_build123d()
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
                solid = Solid.from_native(sh)
                if is_south:
                    solid = solid.rotate("X", 180.0)
                out.append(solid)
            return out

        return _fold_hemi(False) + _fold_hemi(True)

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
        vol_mm3 = self._solid.volume * (2.0 if self.layout == "single_half" else 1.0)
        return (vol_mm3 / 1000.0) * density_g_cm3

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
            body_count = 2 if self.layout == "pair" else 1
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
                    f"Flat-printed curved soccer-ball net ({self.layout}, "
                    f"{self.printer_mode}, fixers={self.seam_fixers}) folding into "
                    f"a weight-balanced {self.ball_diameter:g} mm foosball."
                ),
                tags=(
                    "foosball",
                    "foldable",
                    "living-hinge",
                    "balanced",
                    "spherical",
                    self.layout,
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
                            f"{self.seam_gap:g} mm living hinges and withstands high-impact "
                            f"foosball shots."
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
                            "stacks for mass balance, self-supporting bevels/sockets, "
                            "and XY-continuous living-hinge bridges and alignment tongues."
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
                        "Max overhang is 42.0 deg on stepped gabled snap-lock and "
                        "alignment socket roofs (20.9 deg on tile bevels); top hinges "
                        "bridge <=1.4 mm."
                        if self.seam_fixers in ("snap", "keyed")
                        else "Max overhang is 20.9 deg bevel flare; top hinges bridge <=1.4 mm."
                    ),
                ),
                seam_policy="avoid_mating_surfaces",
                scarf_seam="forbid",
                wall_generator="arachne",
                wall_order="inner_outer",
                cooling_note=(
                    f"{layer_note}, a 3-5 mm outer brim (with 0.15 mm brim-object gap so "
                    f"it peels cleanly from the bed-level snap fingers and alignment "
                    f"tongues), and ~0.08-0.12 mm elephant-foot compensation (keep <=0.12 mm "
                    f"in snap mode so Layer 1 of the 0.90 mm snap fingers stays full-width); "
                    f"use a 0.08-0.10 mm height-range modifier strictly above "
                    f"Z={self.wall_thickness:g} mm for smooth domes."
                ),
            ),
            post_processing=(
                PostProcessingStep(
                    kind="other",
                    description=(
                        (
                            "Peel outer brim cleanly from the bed-level snap fingers and "
                            "slots, fold each 16-face half evenly (cupping all 5 petals "
                            "together) pressing the 5 inner H1-H1 snap-locks until they "
                            "seat behind their catch bars, wick thin CA superglue along the "
                            "reachable internal intra-half bevels while each cup is open, "
                            "then swing the clamshell (or press the two halves) shut until "
                            "the equator H2-P2 snap-locks seat home and wick CA along the "
                            "outer equator seam groove for permanent play strength."
                        )
                        if self.seam_fixers == "snap"
                        else (
                            (
                                "Peel outer brim cleanly from the bed-level alignment tongues and "
                                "slots, fold each 16-face half evenly (cupping all 5 petals "
                                "together) so all 20 internal alignment tongues seat into their "
                                "mating slots, wick thin CA superglue along the internal bevels, "
                                "then swing the clamshell (or press the two halves) shut so the "
                                "axial equator alignment tongues seat home and bond permanently."
                            )
                            if self.seam_fixers == "keyed"
                            else (
                                "Remove outer brim, fold each 16-face half-net downward into "
                                "a hemisphere, apply CA superglue along the internal beveled "
                                "mating faces, and bond permanently."
                            )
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
