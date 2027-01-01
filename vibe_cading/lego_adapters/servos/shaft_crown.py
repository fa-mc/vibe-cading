# SPDX-License-Identifier: Apache-2.0

"""ShaftCrown — Part 1 of the FDM-optimized 3-lobe servo-saver assembly.

Press-fits onto a micro-servo spline (Spektrum A370 ``SPMSA370``, generic
``SG90``, or INJORA ``INJS2065`` / PRO 25T) and drives a symmetric 3-lobe
(120 deg) rounded-apex V-cam with ``alpha ~ 36 deg`` ramp angle at mean radius
``r_m = 4.225 mm``.

Print orientation: spline-socket face (``Z = 0``) flat on the print bed,
3-lobe cam facing UP (``+Z``). 100% support-free, zero OH5 horizontal
ceilings (45 deg internal socket-to-screw cone), B1 0.40 mm x 45 deg bed
chamfers, and all horizontal datums snapped to the 0.20 mm FDM layer grid.

Preview via::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown
"""

from __future__ import annotations

import math
import warnings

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
    slugify_part_name,
)
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.servos._intent_helpers import (
    FINE_LAYER_HEIGHT_RANGE,
    PETG_FINE_COOLING_NOTE,
    petg_slicing_extension,
    petg_slicing_hints,
    servo_environment,
    servo_petg_material,
    servo_tolerance_contract,
)
from vibe_cading.lego_adapters.servos.cam_utils import (  # noqa: F401 — re-exported
    CAM_LIFT,
    CAM_LOBES,
    CAM_R_INNER,
    CAM_R_OUTER,
    CAM_STEPS,
    SPRING_FREE_HEIGHT,
    SPRING_GAP,
    SPRING_ID,
    SPRING_OD,
    SPRING_PRELOAD,
    cut_sinusoidal_cam,
    cut_v_cam,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "ShaftCrown": {
        "related_classes": [
            "ShaftBody",
            "SpringSeatWasher",
            "ServoMountBase",
            "Sg90Servo",
            "Injs2065ServoMountBase",
            "Injs2065Servo",
        ],
        "mating_plane": (
            "Z=0 spline-socket base (print bed; world Z=8.50 on SG90 collar top "
            "or world Z=6.70 on INJS2065), cam troughs at Z=disc_height "
            "(1.80 SG90 -> world Z=10.30; 5.60 INJS2065 -> world Z=12.30), "
            "centering pilot top at Z=inner_disk_height"
        ),
    },
}


class ShaftCrown:
    """Part 1 — Crown: press-fits onto the servo spline and drives the 3-lobe cam.

    Axial layout (``Z = 0`` at servo collar top / print bed, ``+Z`` toward Lego axle):

    ===========  ========  ====================================================
    Z range      Height    Zone
    ===========  ========  ====================================================
    0.00 -> 1.80 1.80 mm   Solid base (R = 4.95 mm; 0.40 x 45 deg B1 bed chamfer)
    1.80 -> 3.20 1.40 mm   3-lobe 36 deg rounded-apex V-cam (r = 3.50 -> 4.95 mm)
    0.00 -> 3.80 3.80 mm   Centering pilot cylinder (R = 3.30 mm; +0.60 mm engaged at max lift)
    3.80 -> 4.20 0.40 mm   45 deg pilot lead-in nose (R = 3.30 -> 2.90 mm; 0.80 mm screw roof)
    0.00 -> 2.60 2.60 mm   Spline socket bore (0.40 x 45 deg mouth lead-in)
    2.60 -> 3.40 0.80 mm   45 deg internal cone to R = 1.50 mm screw through-bore
    ===========  ========  ====================================================

    Assembled world datums:

    * Inside :class:`ServoMountBase` (``SG90`` / ``SPMSA370``): ``Z = 0`` rests
      on the servo collar top at world ``Z = 8.50 mm`` (cam troughs at world
      ``Z = 10.30 mm``).
    * Inside :class:`Injs2065ServoMountBase` (``INJS2065``): ``Z = 0`` sits
      nominally at world ``Z = 6.70 mm`` (``disc_height = 5.60``,
      ``inner_disk_height = 7.60``, ``pilot_top_z = 8.00``,
      ``spline_socket_depth = 3.80``, ``spline_bore_r = 2.85``,
      ``shaft_bore_r = 1.20`` -> cam troughs at nominal world ``Z = 12.30 mm``).
      Because no physical shoulder stops the press-fit crown at ``6.70 mm``
      above the ``6.30–6.35 mm`` INJS2065 upper case, pressing it flush onto
      the case seats the crown up to ~``0.35–0.40 mm`` lower (slightly
      increasing the nominal ``5.80 mm`` rest spring gap while preserving
      ``>= 4.40 mm`` compressed clearance).

    Retaining-screw note: above the ``Z = 4.20 mm`` pilot nose top there is
    ``0.80 mm`` of axial clearance before ``ShaftBody``'s cross-axle ribs begin.
    Inside :class:`ServoMountBase`, the crown is retained axially by the
    press-fit spline plus compression spring without a screw, or with a 90 deg
    flat countersunk M2 screw / ultra-low wafer head (``H <= 0.80 mm``); tall
    stock pan-head servo horn screws (``H ~ 1.3-1.6 mm``) are not intended here.

    Parameters
    ----------
    servo_profile
        Named servo spline bore & stack preset (``"SG90"`` -> R = 2.30 mm,
        ``"SPMSA370"`` -> R = 2.25 mm, ``"INJS2065"`` -> R = 2.85 mm 25T
        self-tapping bore with taller 5.60 mm base, 7.60 mm pilot, 3.80 mm
        socket depth, and R = 1.20 mm M2 through-bore for
        :class:`Injs2065ServoMountBase`). Individual explicit geometry
        arguments override the preset values.
    spline_bore_r
        Explicit press-fit spline bore radius (mm). Overrides *servo_profile*.
    disc_r
        Outer radius of the crown base and cam (mm). Default 4.95.
    inner_disk_height
        Top Z of the full-diameter cylindrical centering pilot (mm). Defaults
        to the *servo_profile* preset (3.80 for SG90/SPMSA370; 7.60 for INJS2065).
    disc_height
        Z of the cam trough = top of solid base (mm). Defaults to the
        *servo_profile* preset (1.80 for SG90/SPMSA370; 5.60 for INJS2065).
    spline_socket_depth
        Depth of the cylindrical spline socket from Z = 0 (mm). Defaults to the
        *servo_profile* preset (2.60 for SG90/SPMSA370; 3.80 for INJS2065).
    shaft_bore_r
        Central screw clearance through-bore radius (mm). Defaults to the
        *servo_profile* preset (1.50 for SG90/SPMSA370; 1.20 for INJS2065).
    cam_lift
        Peak-to-trough cam lift height (mm). Default 1.40 (7 x 0.2 mm layers).
    cam_r_inner
        Nominal inner radius of the annular cam zone (mm). Default 3.50.
    cam_r_outer
        Outer radius of the annular cam zone (mm). Default 4.95.
    cam_steps
        Kept for API compatibility (exact ruled V-cam ignores step sampling).
    pilot_r
        Outer radius of the centering pilot cylinder (mm). Default 3.30.
    pilot_nose_chamfer
        45 deg nose chamfer height added atop the cylindrical pilot (mm) so the
        M2 screw roof above the 45 deg internal socket cone is >= 0.80 mm (4h)
        while nesting cleanly inside ``ShaftBody``'s 45 deg internal cone.
        Default 0.40.
    bed_chamfer
        B1 elephant's-foot chamfer (45 deg) on bottom outer & spline-mouth edges
        (mm). Default 0.40.
    cam_lobes
        Number of symmetric cam lobes. Default 3.
    profile
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
        Ensures the annular pilot-to-cam relief clears ``pilot_r + free.radial``.
    """

    DISC_R: float                = CAM_R_OUTER   # 4.95 mm
    INNER_DISK_HEIGHT: float     = 3.8           # cylindrical pilot top (protrudes 2.00 mm above trough)
    DISC_HEIGHT: float           = 1.8           # cam trough Z = assembly offset above servo collar
    SPLINE_SOCKET_DEPTH: float   = 2.6           # clears 2.50 mm metal spline (+0.10 mm)
    DEFAULT_SPLINE_BORE_R: float = 2.3           # Ø 4.6 mm SG90 self-tapping bore
    SHAFT_BORE_R: float          = 1.5           # central M2 screw clearance bore
    PILOT_R: float               = 3.3           # centering pilot OD radius
    PILOT_NOSE_CHAMFER: float    = 0.4           # 45 deg nose -> Z_top = 4.20 mm (0.80 mm roof over 3.40 cone)
    BED_CHAMFER: float           = 0.4           # B1 0.40 x 45 deg elephant's-foot relief
    CAM_LOBES: int               = CAM_LOBES     # 3 symmetric lobes
    CAM_LIFT: float              = CAM_LIFT      # 1.40 mm
    CAM_R_INNER: float           = CAM_R_INNER   # 3.50 mm
    CAM_R_OUTER: float           = CAM_R_OUTER   # 4.95 mm
    CAM_STEPS: int               = CAM_STEPS     # 180

    SERVO_PROFILES = {
        "SG90": 2.3,       # Generic 9g micro servo (21T, ~4.8 mm OD) -> Ø 4.6 mm self-tapping bore
        "SPMSA370": 2.25,  # Spektrum A370 (9g metal-gear digital) calibrated to Ø 4.5 mm bore
        "INJS2065": 2.85,  # INJORA INJS2065 / PRO (25T, Ø 5.9 mm SS) -> Ø 5.7 mm self-tapping bore
    }

    # Per-servo axial stack defaults (disc_height, inner_disk_height, spline_socket_depth, shaft_bore_r)
    _SERVO_PROFILE_STACKS: dict[str, dict[str, float]] = {
        "INJS2065": {
            "disc_height": 5.6,          # world Z = 6.70 + 5.60 = 12.30 mm (+2.00 mm over SG90)
            "inner_disk_height": 7.6,    # +2.00 mm above trough -> +0.40 nose = 8.00 mm
            "spline_socket_depth": 3.8,  # world Z = 6.70 -> 10.50 mm (clears 7 kg & PRO splines)
            "shaft_bore_r": 1.2,         # Ø 2.40 mm M2 clearance; 45 deg cone finishes at Z = 5.60
        },
    }

    def __init__(
        self,
        servo_profile: str | None         = "SG90",
        spline_bore_r: float | None       = None,
        disc_r: float                     = DISC_R,
        inner_disk_height: float | None   = None,
        disc_height: float | None         = None,
        spline_socket_depth: float | None = None,
        shaft_bore_r: float | None        = None,
        cam_lift: float                   = CAM_LIFT,
        cam_r_inner: float                = CAM_R_INNER,
        cam_r_outer: float                = CAM_R_OUTER,
        cam_steps: int                    = CAM_STEPS,
        pilot_r: float                    = PILOT_R,
        pilot_nose_chamfer: float         = PILOT_NOSE_CHAMFER,
        bed_chamfer: float                = BED_CHAMFER,
        cam_lobes: int                    = CAM_LOBES,
        profile: ProfileSpec              = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self._servo_profile: str | None = servo_profile
        if servo_profile is not None and servo_profile not in self.SERVO_PROFILES:
            warnings.warn(
                f"Unknown servo_profile {servo_profile!r}; falling back to SG90 defaults. "
                f"Known profiles: {sorted(self.SERVO_PROFILES)}",
                UserWarning,
                stacklevel=2,
            )
        stack = self._SERVO_PROFILE_STACKS.get(servo_profile or "", {})
        self.disc_r              = disc_r
        self.inner_disk_height   = (
            self.INNER_DISK_HEIGHT if inner_disk_height is None and "inner_disk_height" not in stack
            else (stack["inner_disk_height"] if inner_disk_height is None else inner_disk_height)
        )
        self.disc_height         = (
            self.DISC_HEIGHT if disc_height is None and "disc_height" not in stack
            else (stack["disc_height"] if disc_height is None else disc_height)
        )
        self.spline_socket_depth = (
            self.SPLINE_SOCKET_DEPTH if spline_socket_depth is None and "spline_socket_depth" not in stack
            else (stack["spline_socket_depth"] if spline_socket_depth is None else spline_socket_depth)
        )

        if spline_bore_r is not None:
            self.spline_bore_r = spline_bore_r
        elif servo_profile and servo_profile in self.SERVO_PROFILES:
            self.spline_bore_r = self.SERVO_PROFILES[servo_profile]
        else:
            self.spline_bore_r = self.DEFAULT_SPLINE_BORE_R

        self.shaft_bore_r       = (
            self.SHAFT_BORE_R if shaft_bore_r is None and "shaft_bore_r" not in stack
            else (stack["shaft_bore_r"] if shaft_bore_r is None else shaft_bore_r)
        )
        self.pilot_r            = pilot_r
        if pilot_nose_chamfer < 0.0:
            raise ValueError(f"pilot_nose_chamfer must be >= 0, got {pilot_nose_chamfer}")
        self.pilot_nose_chamfer = pilot_nose_chamfer
        self.bed_chamfer        = bed_chamfer
        self.cam_lobes          = cam_lobes
        self.cam_lift           = cam_lift
        # Ensure cam inner bore always clears a mating ShaftBody pilot bore at this profile.
        self.cam_r_inner        = max(cam_r_inner, pilot_r + self.profile.free.radial)
        self.cam_r_outer        = cam_r_outer
        self.cam_steps          = cam_steps
        self._solid: Solid = self._build()

    # ── derived geometry ──────────────────────────────────────────────────────

    @property
    def _has_pilot_nose(self) -> bool:
        return (
            self.pilot_nose_chamfer > 1e-6
            and (self.pilot_r - self.pilot_nose_chamfer) > self.shaft_bore_r
        )

    @property
    def pilot_top_z(self) -> float:
        """Total Z height at the flat tip of the pilot (including 45 deg nose when active)."""
        return self.inner_disk_height + (self.pilot_nose_chamfer if self._has_pilot_nose else 0.0)

    @property
    def internal_cone_top_z(self) -> float:
        """Top Z of the 45 deg internal transition cone from socket to screw bore (mm)."""
        dr = max(0.0, self.spline_bore_r - self.shaft_bore_r)
        # Snap upward to 0.20 mm FDM layer grid so angle is strictly <= 45 deg.
        cone_h = math.ceil(dr / 0.2 - 1e-9) * 0.2 if dr > 1e-9 else 0.0
        return self.spline_socket_depth + cone_h

    # ── build pipeline ────────────────────────────────────────────────────────

    def _build(self) -> Solid:
        part = self._full_body()
        part = self._cut_cam_ramp(part)
        part = self._cut_cam_bore(part)
        part = self._restore_inner_disk(part)
        part = self._cut_internal_bores(part)
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _full_body(self) -> Solid:
        """Revolved base cylinder with B1 bed chamfer and +0.5 mm top waste overcut.

        Extending the blank 0.5 mm above the cam crest plane ensures the V-cam
        cutter slices cleanly through solid material with zero tangential grazing
        against the blank top face.
        """
        bd = require_build123d("ShaftCrown")
        ch = min(self.bed_chamfer, self.disc_height * 0.5)
        z_blank_top = self.disc_height + self.cam_lift + 0.5
        pts = [(0.0, 0.0)]
        if ch > 1e-6:
            pts.extend([(self.disc_r - ch, 0.0), (self.disc_r, ch)])
        else:
            pts.append((self.disc_r, 0.0))
        pts.extend([(self.disc_r, z_blank_top), (0.0, z_blank_top)])
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        return Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))

    def _cut_cam_ramp(self, part: Solid) -> Solid:
        """Carve the exact 3-lobe rounded-apex V-cam from the top of the blank."""
        return cut_v_cam(
            part,
            face_z=self.disc_height + self.cam_lift,
            r_inner=self.cam_r_inner,
            r_outer=self.cam_r_outer,
            cam_lift=self.cam_lift,
            lobes=self.cam_lobes,
            phase=0.0,
            cut_upward=True,
        )

    def _cut_cam_bore(self, part: Solid) -> Solid:
        """Remove centre material above ``disc_height`` inside ``cam_r_inner``."""
        bd = require_build123d("ShaftCrown")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, self.disc_height)
            * bd.Cylinder(
                radius=self.cam_r_inner,
                height=self.cam_lift + 1.5,
                align=align_min,
            )
        )
        return part.cut(bore)

    def _restore_inner_disk(self, part: Solid) -> Solid:
        """Add the centering pilot cylinder + 45 deg self-centering top nose."""
        bd = require_build123d("ShaftCrown")
        z_cyl = self.inner_disk_height
        z_top = self.pilot_top_z
        r_top = self.pilot_r - self.pilot_nose_chamfer
        pts = [
            (0.0, 0.0),
            (self.pilot_r, 0.0),
            (self.pilot_r, z_cyl),
        ]
        if self._has_pilot_nose:
            pts.append((r_top, z_top))
            pts.append((0.0, z_top))
        else:
            pts.append((0.0, z_cyl))
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        pilot = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
        return part.union(pilot)

    def _cut_internal_bores(self, part: Solid) -> Solid:
        """Cut spline socket (with B1 mouth lead-in), 45 deg internal cone, and screw bore."""
        bd = require_build123d("ShaftCrown")
        z_top_overcut = max(self.disc_height + self.cam_lift, self.pilot_top_z) + 0.5
        ch = min(self.bed_chamfer, self.spline_socket_depth * 0.5)
        cone_top = min(self.internal_cone_top_z, self.pilot_top_z - 0.2)

        pts = [(0.0, -0.2)]
        if ch > 1e-6:
            pts.extend([
                (self.spline_bore_r + ch + 0.2, -0.2),
                (self.spline_bore_r, ch),
            ])
        else:
            pts.append((self.spline_bore_r, -0.2))

        pts.append((self.spline_bore_r, self.spline_socket_depth))
        if cone_top > self.spline_socket_depth + 1e-6 and self.spline_bore_r > self.shaft_bore_r:
            pts.append((self.shaft_bore_r, cone_top))
        else:
            pts.append((self.shaft_bore_r, self.spline_socket_depth))
        pts.extend([
            (self.shaft_bore_r, z_top_overcut),
            (0.0, z_top_overcut),
        ])
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        cutter = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
        return part.cut(cutter)

    # ── public API ────────────────────────────────────────────────────────────

    @property
    def solid(self) -> Solid:
        """Printable & assembled solid (spline-socket face at ``Z = 0``, cam UP)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Return solid in assembled orientation (identical to :attr:`solid`)."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this crown instance."""
        bb = self._solid.bounding_box()
        profile_tag = (
            self._servo_profile
            if self._servo_profile in self.SERVO_PROFILES
            else None
        )
        part_slug = (
            slugify_part_name(f"shaft_crown_{profile_tag}")
            if profile_tag is not None
            else "shaft_crown"
        )
        cam_z_lo = round(float(self.disc_height), 6)
        cam_z_hi = round(float(self.disc_height + self.cam_lift), 6)
        pilot_z_lo = (
            cam_z_lo if self.pilot_top_z > self.disc_height + 1e-6 else 0.0
        )
        pilot_len = round(float(self.pilot_top_z - pilot_z_lo), 6)

        features: list[FeatureIntent] = []
        if self.spline_socket_depth > 1e-6 and self.spline_bore_r > 1e-6:
            features.append(
                FeatureIntent(
                    id="crown_servo_spline_bore",
                    label="Press-fit servo spline socket",
                    kind="mating_bore",
                    fit_grade="press",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=round(float(self.spline_bore_r), 6),
                        length_mm=round(float(self.spline_socket_depth), 6),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Self-tapping press-fit servo spline bore requires accurate XY diameter.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seam blobs inside the spline socket spoil concentric spline grip.",
                        ),
                        FeatureConstraint(
                            rule="solid_region",
                            strength="must",
                            reason="100% solid perimeters around the spline prevent stripping under peak servo torque.",
                        ),
                    ),
                )
            )
        features.append(
            FeatureIntent(
                id="crown_3lobe_cam_ramps",
                label="3-lobe 36 deg rounded-apex V-cam ramps",
                kind="mating_plane",
                fit_grade="slip",
                selector=BBoxSelector(
                    min_mm=(
                        round(-float(self.cam_r_outer), 6),
                        round(-float(self.cam_r_outer), 6),
                        cam_z_lo,
                    ),
                    max_mm=(
                        round(float(self.cam_r_outer), 6),
                        round(float(self.cam_r_outer), 6),
                        cam_z_hi,
                    ),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="fine_layers",
                        value=0.10,
                        strength="must",
                        reason=(
                            "0.10 mm layers (0.12 mm ceiling only if printer lacks a 0.10 mm preset) "
                            "cut stair-stepping across the 36 deg 3-lobe V-cam ramps in half for "
                            "smooth break-away and recentering."
                        ),
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seam ridges on cam ramps cause uneven break-away torque and snagging.",
                    ),
                    FeatureConstraint(
                        rule="slow_speed",
                        strength="prefer",
                        reason="Slower outer-wall speed keeps small-radius PETG cam crests clean.",
                    ),
                ),
            )
        )
        if pilot_len > 1e-6:
            features.append(
                FeatureIntent(
                    id="crown_centering_pilot",
                    label="Centering pilot cylinder & 45 deg lead-in nose",
                    kind="mating_shaft",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, pilot_z_lo),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=round(float(self.pilot_r), 6),
                        length_mm=pilot_len,
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="fine_layers",
                            value=0.10,
                            strength="prefer",
                            reason="0.10 mm layers keep the 45 deg pilot lead-in nose smooth during cam lift.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Seam blobs on the pilot OD bind inside ShaftBody's pilot bore.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Maintains concentric running clearance inside ShaftBody's pilot bore.",
                        ),
                    ),
                )
            )

        return ManufacturingIntent(
            part=PartIdentity(
                name=part_slug,
                title=(
                    f"Servo-Saver ShaftCrown ({profile_tag})"
                    if profile_tag is not None
                    else "Servo-Saver ShaftCrown"
                ),
                summary=(
                    "Driving 3-lobe V-cam crown that press-fits onto the micro-servo "
                    "spline and prints spline-face down on Z=0."
                ),
                tags=(
                    "servo",
                    "servo-saver",
                    "crown",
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
                role_note="3-lobe cam ramps and press-fit servo spline under impact torque"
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
                            "Spline-socket face on Z=0 keeps 3-lobe cam ramps facing +Z, "
                            "spline bore circular in XY, and 45 deg internal cone support-free."
                        ),
                        rule_ref="dfam-fdm:O1,O2",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="brim_outer",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=0.8,
                min_infill_pct=100.0,
                preferred_infill_patterns=("concentric", "rectilinear"),
                load_cases=(
                    LoadCase(
                        label="servo_spline_torsion",
                        kind="torsion",
                        axis=(0.0, 0.0, 1.0),
                        duty="impact",
                        reason="Transfers servo torque from the press-fit spline to the 3-lobe cam ramps.",
                        rule_ref="structural-integrity:ST1",
                    ),
                    LoadCase(
                        label="spring_axial_preload",
                        kind="compression",
                        axis=(0.0, 0.0, 1.0),
                        duty="sustained_clamp",
                        reason="Sustains continuous compression-spring axial preload across the cam interface.",
                        rule_ref="structural-integrity:ST1",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=petg_slicing_hints(
                layer_height_mm=FINE_LAYER_HEIGHT_RANGE,
                support_reason=(
                    "100% support-free on Z=0: 36 deg cam ramps, 45 deg internal "
                    "socket-to-screw cone, and 45 deg pilot lead-in nose."
                ),
                cooling_note=PETG_FINE_COOLING_NOTE,
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown",
            ),
            extensions=(petg_slicing_extension(cooling_note=PETG_FINE_COOLING_NOTE),),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show default ShaftCrown (3-lobe cam driving half)."""
        crown = cls(**kwargs)
        return [(crown.solid, "ShaftCrown", "gold")]
