# SPDX-License-Identifier: Apache-2.0

"""ShaftBody — Part 2 of the FDM-optimized 3-lobe servo-saver assembly.

Driven by the mating 3-lobe rounded-apex V-cam on :class:`ShaftCrown` and
outputs torque to a standard Lego Technic cross axle.

Print orientation (``.solid``)
------------------------------
Flipped 180 deg around X relative to the assembled orientation: the flat Lego
axle-output face sits on the print bed (``Z_print = 0``), the 44 deg conical
flare prints self-supporting, and the 3-lobe cam valleys face UP (``+Z``) with
zero overhangs and zero OH5 ceilings.

Assembled orientation (``.assembled_solid()``)
----------------------------------------------
``Z_asm = 0`` at the cam tooth tips (resting at world ``Z = 10.30 mm`` on
``ShaftCrown``'s cam troughs inside :class:`ServoMountBase`), rising to
``Z_asm = 10.60 mm`` (world ``Z = 20.90 mm``, recessed 0.30 mm inside the
21.20 mm mount top while engaging 0.70 mm of the mount's R = 3.75 mm exit
guide bore).

Preview via::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_body.ShaftBody
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LoadCase,
    ManufacturingIntent,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    Provenance,
    StructuralIntent,
)
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego_adapters.servos._intent_helpers import (
    FINE_LAYER_HEIGHT_RANGE,
    PETG_FINE_COOLING_NOTE,
    petg_slicing_extension,
    petg_slicing_hints,
    servo_environment,
    servo_petg_material,
    servo_tolerance_contract,
)
from vibe_cading.lego_adapters.servos.cam_utils import (
    CAM_LIFT,
    CAM_LOBES,
    CAM_R_INNER,
    CAM_R_OUTER,
    CAM_STEPS,
    cut_v_cam,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "ShaftBody": {
        "related_classes": [
            "ShaftCrown",
            "SpringSeatWasher",
            "ServoMountBase",
            "Sg90Servo",
            "Injs2065ServoMountBase",
            "Injs2065Servo",
        ],
        "mating_plane": (
            "Print .solid: axle face on Z_print=0; .assembled_solid(): Z_asm=0 cam "
            "tips (world Z=10.30 on SG90 / Z=12.30 on INJS2065 ShaftCrown troughs), "
            "44-deg flare at Z_asm in [2.20, 3.60] seats SpringSeatWasher"
        ),
    },
}


class ShaftBody:
    """Part 2 — Body: driven by the 3-lobe cam joint; outputs a Lego Technic axle.

    Assembled axial layout (``Z_asm = 0`` at cam peak tips = world ``Z = 10.30 mm``):

    ============  =======  =====================================================
    Z_asm range   Height   Zone
    ============  =======  =====================================================
    0.00 -> 1.40  1.40 mm  3-lobe 36 deg mating cam valleys (r = pilot_bore -> 4.95)
    1.40 -> 2.20  0.80 mm  Straight outer rim R = 4.95 mm (wall >= 1.45 mm in PETG)
    2.20 -> 3.60  1.40 mm  44 deg self-supporting conical flare (R = 4.95 -> 3.60 mm)
    3.60 -> 10.60 7.00 mm  Thickened shaft barrel R = 3.60 mm (1.05-1.15 mm tip wall)
    0.00 -> 2.20  2.20 mm  Pilot bore (R = crown_pilot_r + free.radial)
    2.20 -> 3.20  1.00 mm  <= 45 deg internal transition cone to cross-axle tips
    3.20 -> 10.60 7.40 mm  TechnicAxleHole(profile=prof) cross-axle bore (rot 45 deg)
    ============  =======  =====================================================

    :attr:`solid` returns the **print-ready** orientation (flipped 180 deg about X
    and shifted to ``Z_print in [0.00, 10.60]``: axle face on bed, cam facing UP).
    Call :meth:`assembled_solid` for the upright assembled orientation
    (``Z_asm in [0.00, 10.60]``, cam valleys opening downward).

    Parameters
    ----------
    shaft_r
        Outer radius of the thickened upper shaft barrel (mm). Default 3.60.
    shaft_height
        Height of the cylindrical shaft barrel above the 44 deg flare (mm).
        Default 7.00 (gives total height 10.60 mm = 53 x 0.20 mm layers).
    cam_lift
        Peak-to-trough cam lift (mm). Must match :class:`ShaftCrown`. Default 1.40.
    cam_base_thickness
        Straight outer rim thickness above cam valley floors (mm). Default 0.80.
    cam_r_inner
        Nominal inner radius of the annular cam zone (mm). Default 3.50.
    cam_r_outer
        Outer radius of the cam rim / flare base (mm). Default 4.95.
    cam_steps
        Kept for API compatibility (exact ruled V-cam ignores step sampling).
    flare_height
        Axial span of the self-supporting conical flare from ``cam_r_outer`` to
        ``shaft_r`` (mm). Default 1.40 (43.96 deg from vertical).
    pilot_bore_depth
        Axial depth of the cylindrical pilot bore from ``Z_asm = 0`` (mm).
        Default 2.20 (2.00 mm Crown pilot protrusion + 0.20 mm clearance).
    pilot_cone_height
        Axial span of the internal cone transitioning from pilot bore to
        cross-axle tips (mm). Default 1.00 (<= 45 deg across all shipped profiles).
    crown_pilot_r
        Nominal outer radius of the mating :class:`ShaftCrown` pilot (mm).
        Default 3.30.
    bed_chamfer
        B1 elephant's-foot chamfer (45 deg) on the axle-output print-bed edge
        (mm). Default 0.15 (preserves >= 0.90 mm wall around PETG axle tips on
        layer 1).
    cam_lobes
        Number of symmetric cam lobes. Default 3.
    profile
        Manufacturing tolerance profile resolved via :func:`resolve_profile`
        (drives both the pilot bore ``free.radial`` clearance and the
        :class:`TechnicAxleHole` cross-axle clearances).
    """

    SHAFT_R: float            = 3.6
    SHAFT_HEIGHT: float       = 7.0
    CAM_LOBES: int            = CAM_LOBES
    CAM_LIFT: float           = CAM_LIFT
    CAM_BASE_THICKNESS: float = 0.8
    FLARE_HEIGHT: float       = 1.4
    PILOT_BORE_DEPTH: float   = 2.2
    PILOT_CONE_HEIGHT: float  = 1.0
    CROWN_PILOT_R: float      = 3.3
    BED_CHAMFER: float        = 0.15
    CAM_R_INNER: float        = CAM_R_INNER
    CAM_R_OUTER: float        = CAM_R_OUTER
    CAM_STEPS: int            = CAM_STEPS

    def __init__(
        self,
        shaft_r: float            = SHAFT_R,
        shaft_height: float       = SHAFT_HEIGHT,
        cam_lift: float           = CAM_LIFT,
        cam_base_thickness: float = CAM_BASE_THICKNESS,
        cam_r_inner: float        = CAM_R_INNER,
        cam_r_outer: float        = CAM_R_OUTER,
        cam_steps: int            = CAM_STEPS,
        flare_height: float       = FLARE_HEIGHT,
        pilot_bore_depth: float   = PILOT_BORE_DEPTH,
        pilot_cone_height: float  = PILOT_CONE_HEIGHT,
        crown_pilot_r: float      = CROWN_PILOT_R,
        bed_chamfer: float        = BED_CHAMFER,
        cam_lobes: int            = CAM_LOBES,
        profile: ProfileSpec      = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.shaft_r            = shaft_r
        self.shaft_height       = shaft_height
        self.cam_lift           = cam_lift
        self.cam_base_thickness = cam_base_thickness
        self.flare_height       = flare_height
        self.pilot_bore_depth   = pilot_bore_depth
        self.pilot_cone_height  = pilot_cone_height
        self.crown_pilot_r      = crown_pilot_r
        self.bed_chamfer        = bed_chamfer
        self.cam_lobes          = cam_lobes
        self.cam_r_inner        = cam_r_inner
        self.cam_r_outer        = cam_r_outer
        self.cam_steps          = cam_steps

        self._assembled_solid: Solid = self._build_assembled()
        self._solid: Solid = self._to_print_orientation(self._assembled_solid)

    # ── derived Z positions (assembled coordinates) ───────────────────────────

    @property
    def flare_bottom_z(self) -> float:
        """Assembled Z where the straight outer rim meets the 44 deg flare (2.20 mm)."""
        return self.cam_lift + self.cam_base_thickness

    @property
    def flare_top_z(self) -> float:
        """Assembled Z where the 44 deg flare meets the R = 3.60 mm barrel (3.60 mm)."""
        return self.flare_bottom_z + self.flare_height

    @property
    def _shaft_base_z(self) -> float:
        return self.flare_top_z

    @property
    def total_height(self) -> float:
        """Total axial height of ShaftBody (10.60 mm = 53 x 0.20 mm layers)."""
        return self.flare_top_z + self.shaft_height

    @property
    def _total_height(self) -> float:
        return self.total_height

    @property
    def pilot_bore_r(self) -> float:
        """Resolved cylindrical pilot bore radius (``crown_pilot_r + free.radial``)."""
        return self.crown_pilot_r + self.profile.free.radial

    @property
    def cone_top_z(self) -> float:
        """Assembled Z where the internal 45 deg cone meets the Technic axle bore (3.20 mm)."""
        return self.pilot_bore_depth + self.pilot_cone_height

    # ── build pipeline ────────────────────────────────────────────────────────

    def _build_assembled(self) -> Solid:
        part = self._main_body()
        part = self._cut_cam_valleys(part)
        part = self._cut_internal_bores(part)
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _to_print_orientation(self, assembled: Solid) -> Solid:
        """Flip 180 deg around X and seat axle-output face at ``Z = 0`` (cam facing +Z)."""
        return assembled.rotate("X", 180.0).translate((0.0, 0.0, self.total_height))

    def _main_body(self) -> Solid:
        """Revolved outer profile with -0.5 mm bottom waste overcut and B1 top bed chamfer.

        Extending the blank 0.5 mm below ``Z_asm = 0`` guarantees the V-cam cutter
        slices cleanly with zero tangential grazing at the tooth tips.
        """
        bd = require_build123d("ShaftBody")
        h_tot = self.total_height
        ch = min(self.bed_chamfer, self.shaft_height * 0.25)
        pts = [
            (0.0, -0.5),
            (self.cam_r_outer, -0.5),
            (self.cam_r_outer, self.flare_bottom_z),
            (self.shaft_r, self.flare_top_z),
        ]
        if ch > 1e-6:
            pts.extend([(self.shaft_r, h_tot - ch), (self.shaft_r - ch, h_tot)])
        else:
            pts.append((self.shaft_r, h_tot))
        pts.append((0.0, h_tot))
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        return Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))

    def _cut_cam_valleys(self, part: Solid) -> Solid:
        """Carve the exact 3-lobe mating cam valleys opening along ``-Z_asm``."""
        return cut_v_cam(
            part,
            face_z=self.cam_lift,
            r_inner=min(self.cam_r_inner, self.pilot_bore_r),
            r_outer=self.cam_r_outer,
            cam_lift=self.cam_lift,
            lobes=self.cam_lobes,
            phase=0.0,
            cut_upward=False,
        )

    def _cut_internal_bores(self, part: Solid) -> Solid:
        """Cut pilot bore, <= 45 deg transition cone, and profile-resolved Technic axle bore."""
        bd = require_build123d("ShaftBody")
        axle_start_z = self.cone_top_z
        axle_depth = (self.total_height - axle_start_z) + 0.5
        axle_hole = TechnicAxleHole(depth=axle_depth, profile=self.profile)

        # Match the cone top radius to the axle cross-tip radius so the four + tips
        # never overhang past the cone (eliminates micro-ceilings in print orientation).
        r_cone_top = min(self.pilot_bore_r, axle_hole.TIP_TO_TIP / 2.0)

        bore_pts = [
            (0.0, -1.0),
            (self.pilot_bore_r, -1.0),
            (self.pilot_bore_r, self.pilot_bore_depth),
            (r_cone_top, axle_start_z),
            (0.0, axle_start_z),
        ]
        bore_wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in bore_pts], close=True)
        bore_cut = Solid.from_native(bd.revolve(bd.Face(bore_wire), axis=bd.Axis.Z))
        part = part.cut(bore_cut)

        axle_cutter = (
            axle_hole.to_cutter()
            .rotate("Z", 45.0)
            .translate((0.0, 0.0, axle_start_z))
        )
        return part.cut(axle_cutter)

    # ── public API ────────────────────────────────────────────────────────────

    @property
    def solid(self) -> Solid:
        """Print-ready solid (axle-output face on bed ``Z = 0``, 3-lobe cam UP)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Assembled-orientation solid (cam tooth tips at ``Z = 0``, axle UP at ``total_height``)."""
        return self._assembled_solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 in print orientation (``.solid``)."""
        bb = self._solid.bounding_box()
        # Print-frame Z coordinates (flipped 180 deg about X from assembled frame):
        #   0 -> total_height - cone_top_z : cross-axle socket
        #   shaft_height -> shaft_height + flare_height : 44 deg conical flare
        #   total_height - cam_lift -> total_height : 3-lobe cam valleys
        axle_len = round(float(self.total_height - self.cone_top_z), 6)
        axle_r = round(
            float(min(self.shaft_r, AXLE_HOLE_TIP_TO_TIP / 2.0 + self.profile.slip.radial)),
            6,
        )
        flare_z_lo = round(float(self.shaft_height), 6)
        flare_z_hi = round(float(self.shaft_height + self.flare_height), 6)
        cam_z_lo = round(float(self.total_height - self.cam_lift), 6)
        cam_z_hi = round(float(self.total_height), 6)
        r_cam = round(float(self.cam_r_outer), 6)

        features: list[FeatureIntent] = []
        if axle_len > 1e-6:
            features.append(
                FeatureIntent(
                    id="shaft_body_cross_axle_socket",
                    label="LEGO Technic cross-axle output socket",
                    kind="mating_slot",
                    fit_grade="slip",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=axle_r,
                        length_mm=axle_len,
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="LEGO Technic cross-axle socket requires accurate XY spline profile for backlash-free output.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seams inside the cross-axle ribs prevent smooth axle insertion.",
                        ),
                    ),
                )
            )
        if flare_z_hi > flare_z_lo + 1e-6:
            features.append(
                FeatureIntent(
                    id="shaft_body_44deg_flare",
                    label="44 deg conical spring-washer seating flare",
                    kind="mating_plane",
                    fit_grade="slip",
                    selector=BBoxSelector(
                        min_mm=(-r_cam, -r_cam, flare_z_lo),
                        max_mm=(r_cam, r_cam, flare_z_hi),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="fine_layers",
                            value=0.10,
                            strength="must",
                            reason="0.10 mm layers produce a smooth 44 deg conical seat for SpringSeatWasher with minimal stair-stepping.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="prefer",
                            reason="Avoid Z-seam ridges on the conical bearing surface seating SpringSeatWasher.",
                        ),
                    ),
                )
            )
        features.append(
            FeatureIntent(
                id="shaft_body_3lobe_cam_valleys",
                label="3-lobe 36 deg driven cam valleys",
                kind="mating_plane",
                fit_grade="slip",
                selector=BBoxSelector(
                    min_mm=(-r_cam, -r_cam, cam_z_lo),
                    max_mm=(r_cam, r_cam, cam_z_hi),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="fine_layers",
                        value=0.10,
                        strength="must",
                        reason="0.10 mm layers halve stair-stepping on the driven 3-lobe cam valleys for smooth slip and recentering.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on the mating cam valleys create uneven break-away torque.",
                    ),
                    FeatureConstraint(
                        rule="slow_speed",
                        strength="prefer",
                        reason="Slower outer-wall speed keeps small-radius PETG cam tips sharp and free of ringing.",
                    ),
                ),
            )
        )

        return ManufacturingIntent(
            part=PartIdentity(
                name="shaft_body",
                title="Servo-Saver ShaftBody",
                summary=(
                    "Driven 3-lobe cam body with 44 deg flare and LEGO Technic "
                    "cross-axle socket; prints axle-face down on Z=0 with cam UP."
                ),
                tags=(
                    "servo",
                    "servo-saver",
                    "shaft-body",
                    "cam",
                    "lego-technic",
                ),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
                bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
                body_count=1,
            ),
            tolerances=servo_tolerance_contract(
                self.profile,
                layer_height_mm=0.10,
                elephant_foot_relief_modeled=(self.bed_chamfer > 0.0),
            ),
            environment=servo_environment(load_type="impact"),
            material=servo_petg_material(
                role_note="driven 3-lobe cam, 44 deg flare, and LEGO Technic cross-axle output"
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
                            "Axle-output face on Z=0 prints the 44 deg flare, <=45 deg "
                            "internal pilot cone, and 3-lobe cam valleys 100% support-free."
                        ),
                        rule_ref="dfam-fdm:O1,O2",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="brim_outer",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.6,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=0.8,
                min_infill_pct=100.0,
                preferred_infill_patterns=("concentric", "rectilinear"),
                load_cases=(
                    LoadCase(
                        label="cam_to_axle_torsion",
                        kind="torsion",
                        axis=(0.0, 0.0, 1.0),
                        duty="impact",
                        reason="Transfers 3-lobe cam torque through the R=3.60 mm barrel to the LEGO Technic cross axle.",
                        rule_ref="structural-integrity:ST1",
                    ),
                    LoadCase(
                        label="flare_spring_preload",
                        kind="compression",
                        axis=(0.0, 0.0, 1.0),
                        duty="sustained_clamp",
                        reason="44 deg conical flare transfers axial compression-spring preload from SpringSeatWasher.",
                        rule_ref="structural-integrity:ST1",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=petg_slicing_hints(
                layer_height_mm=FINE_LAYER_HEIGHT_RANGE,
                support_reason=(
                    "100% support-free on Z=0: 44 deg outer flare, <=45 deg "
                    "internal transition cone, and upward-facing 3-lobe cam valleys."
                ),
                cooling_note=PETG_FINE_COOLING_NOTE,
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.lego_adapters.servos.shaft_body.ShaftBody",
            ),
            extensions=(petg_slicing_extension(cooling_note=PETG_FINE_COOLING_NOTE),),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show ShaftBody in print-ready orientation (axle face on bed, cam UP)."""
        body = cls(**kwargs)
        return [(body.solid, "ShaftBody", "royalblue")]
