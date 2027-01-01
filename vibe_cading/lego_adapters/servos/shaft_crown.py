# SPDX-License-Identifier: Apache-2.0

"""ShaftCrown — Part 1 of the FDM-optimized 3-lobe servo-saver assembly.

Couples onto a micro-servo spline (Spektrum A370 ``SPMSA370`` / generic
``SG90`` press-fit, or INJORA ``INJS2065`` / PRO 25T fluted socket with M3
flathead screw retention) and drives a symmetric 3-lobe (120 deg) rounded-apex
V-cam with ``alpha ~ 36 deg`` ramp angle at mean radius ``r_m = 4.225 mm``.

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
            "or nominal world Z=6.90 seated on INJS2065 spline tip), cam troughs at "
            "Z=disc_height (1.80 SG90 -> world Z=10.30; 5.40 INJS2065 -> world Z=12.30), "
            "centering pilot top at Z=inner_disk_height"
        ),
    },
}


class ShaftCrown:
    """Part 1 — Crown: couples onto the servo spline and drives the 3-lobe cam.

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
    * Inside :class:`Injs2065ServoMountBase` (``INJS2065``): ``Z = 0`` seats
      axially when the internal 45 deg socket cone bottoms on the 25T steel
      spline tip (nominal world ``Z = 6.90 mm``; screwed-down base clears the
      stationary servo case by ``+0.52..+0.69 mm`` on 7 kg and ``+0.22..+0.39 mm``
      on PRO across all shipped profiles). Stack: ``disc_height = 5.40``,
      ``inner_disk_height = 7.20``, ``pilot_nose_chamfer = 0.20``,
      ``pilot_top_z = 7.40``, ``spline_socket_depth = 3.20``,
      ``spline_teeth = 25``, ``spline_tooth_depth = 0.24``,
      ``spline_bore_r = 3.00 + profile.slip.radial`` (nominal 2.95 mm + 0.05 mm
      V-flute flank allowance + ``slip.radial``; or ``2.95 + profile.press.radial``
      when ``spline_teeth == 0``), ``shaft_bore_r = 1.50 + profile.free.radial``,
      ``screw_countersink_r = 2.65`` -> cam troughs at nominal world
      ``Z = 12.30 mm``. The profile-cleared M3 bore + 90 deg flathead
      countersink seats a max-spec DIN 7991 / ISO 7046 ``M3 x 8`` flathead
      retaining screw (``Ø 6.00 x 1.70 mm`` max head) with its head top at
      ``Z = 7.95 mm`` (zero interference with ``ShaftBody`` across all shipped
      profiles and ``>= +1.27 mm`` screw-tip clearance above the blind bore
      floor). Do not use ``M3 x 10`` screws (too long for the 5.0 mm spline bore).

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
        ``"SPMSA370"`` -> R = 2.25 mm, ``"INJS2065"`` -> nominal R = 2.95 mm
        ``25T`` fluted spline cleared by ``profile.slip.radial`` (or smooth
        ``2.95 + profile.press.radial`` when ``spline_teeth=0``), 5.40 mm base,
        7.20 mm pilot, 0.20 mm nose chamfer, 3.20 mm socket depth, M3 bore
        ``1.50 + profile.free.radial``, and R = 2.65 mm 90 deg M3 flathead
        countersink for :class:`Injs2065ServoMountBase`). Individual explicit
        geometry arguments override the preset values.
    spline_bore_r
        Explicit outer spline socket radius (mm; tooth valley radius when
        ``spline_teeth > 0``). Overrides *servo_profile*.
    spline_teeth
        Number of internal spline flutes cut around the socket wall (``0`` for a
        smooth cylindrical press-fit bore). Defaults to the *servo_profile*
        preset (``0`` for SG90/SPMSA370; ``25`` for INJS2065).
    spline_tooth_depth
        Radial depth of each internal spline flute inward from ``spline_bore_r``
        (mm) when ``spline_teeth > 0`` (ignored when ``spline_teeth == 0``).
        Defaults to the *servo_profile* preset (``0.0`` for SG90/SPMSA370;
        ``0.24`` for INJS2065).
    disc_r
        Outer radius of the crown base and cam (mm). Default 4.95.
    inner_disk_height
        Top Z of the full-diameter cylindrical centering pilot (mm). Defaults
        to the *servo_profile* preset (3.80 for SG90/SPMSA370; 7.20 for INJS2065).
    disc_height
        Z of the cam trough = top of solid base (mm). Defaults to the
        *servo_profile* preset (1.80 for SG90/SPMSA370; 5.40 for INJS2065).
    spline_socket_depth
        Depth of the spline socket from Z = 0 before the 45 deg internal cone
        begins (mm). Defaults to the *servo_profile* preset (2.60 for
        SG90/SPMSA370; 3.20 for INJS2065 so the cone bottoms on the spline tip
        strictly above both 7 kg and PRO servo cases).
    shaft_bore_r
        Central screw clearance through-bore radius (mm). Defaults to the
        *servo_profile* preset (1.50 for SG90/SPMSA370; ``1.50 + profile.free.radial``
        M3 clearance for INJS2065).
    screw_countersink_r
        Top mouth radius of an optional 90 deg (45 deg half-angle) flathead
        retaining-screw countersink cut down from ``pilot_top_z`` (mm).
        ``0.0`` disables the countersink. Defaults to the *servo_profile*
        preset (0.0 for SG90/SPMSA370; 2.65 for INJS2065 M3 flathead).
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
        screw roof above the 45 deg internal socket cone is >= 0.80 mm (4h)
        while nesting cleanly inside ``ShaftBody``'s 45 deg internal cone.
        Defaults to the *servo_profile* preset (0.40 for SG90/SPMSA370; 0.20
        for INJS2065 so the M3 flathead countersink keeps a >= 0.45 mm rim).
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
    SCREW_COUNTERSINK_R: float   = 0.0           # optional 90 deg flathead countersink mouth radius
    SPLINE_TEETH: int            = 0             # 0 = smooth press-fit bore; >0 = fluted internal spline
    SPLINE_TOOTH_DEPTH: float    = 0.0           # radial tooth depth inward from spline_bore_r (mm)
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
        "INJS2065": 2.95,  # INJORA INJS2065 / PRO nominal 25T Ø 5.90 mm SS spline (+ profile clearance)
    }

    # Per-servo axial stack defaults
    _SERVO_PROFILE_STACKS: dict[str, dict[str, float | int | bool]] = {
        "INJS2065": {
            "disc_height": 5.4,            # world Z = 6.90 + 5.40 = 12.30 mm (+2.00 mm over SG90)
            "inner_disk_height": 7.2,      # +1.80 mm above trough -> +0.20 nose = 7.40 mm
            "pilot_nose_chamfer": 0.2,     # keeps 0.45 mm top rim & seats DIN 7991 M3x8 <= 7.95 mm
            "spline_socket_depth": 3.2,    # 45 deg cone bottoms on spline tip above 7 kg & PRO cases
            "spline_profile_scaled": True, # add profile.slip.radial (toothed) or press.radial (smooth)
            "spline_flute_allowance": 0.05, # print-verified V-flute flank allowance for Ø 5.93 mm 25T spline
            "spline_teeth": 25,            # 25T internal spline flutes clearing Ø 5.93 mm steel spline
            "spline_tooth_depth": 0.24,    # radial tooth depth inward from valley radius
            "shaft_bore_nominal_r": 1.50,  # nominal M3 radius (+ profile.free.radial)
            "screw_countersink_r": 2.65,   # 90 deg M3 flathead seat clearing ShaftBody in all profiles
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
        pilot_nose_chamfer: float | None  = None,
        bed_chamfer: float                = BED_CHAMFER,
        cam_lobes: int                    = CAM_LOBES,
        profile: ProfileSpec              = None,
        *,
        screw_countersink_r: float | None = None,
        spline_teeth: int | None          = None,
        spline_tooth_depth: float | None  = None,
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
        self.inner_disk_height   = float(
            self.INNER_DISK_HEIGHT if inner_disk_height is None and "inner_disk_height" not in stack
            else (stack["inner_disk_height"] if inner_disk_height is None else inner_disk_height)
        )
        self.disc_height         = float(
            self.DISC_HEIGHT if disc_height is None and "disc_height" not in stack
            else (stack["disc_height"] if disc_height is None else disc_height)
        )
        self.spline_socket_depth = float(
            self.SPLINE_SOCKET_DEPTH if spline_socket_depth is None and "spline_socket_depth" not in stack
            else (stack["spline_socket_depth"] if spline_socket_depth is None else spline_socket_depth)
        )

        self.spline_teeth = int(
            self.SPLINE_TEETH if spline_teeth is None and "spline_teeth" not in stack
            else (stack["spline_teeth"] if spline_teeth is None else spline_teeth)
        )
        if self.spline_teeth < 0 or (0 < self.spline_teeth < 3):
            raise ValueError(
                f"spline_teeth must be 0 (smooth) or >= 3, got {self.spline_teeth}"
            )
        default_tooth_depth = (
            float(stack["spline_tooth_depth"])
            if "spline_tooth_depth" in stack and self.spline_teeth > 0
            else self.SPLINE_TOOTH_DEPTH
        )
        self.spline_tooth_depth = (
            default_tooth_depth if spline_tooth_depth is None else float(spline_tooth_depth)
        )
        if self.spline_tooth_depth < 0.0:
            raise ValueError(
                f"spline_tooth_depth must be >= 0, got {self.spline_tooth_depth}"
            )
        if self.spline_teeth > 0 and self.spline_tooth_depth <= 0.0:
            raise ValueError(
                f"spline_tooth_depth must be > 0 when spline_teeth={self.spline_teeth}"
            )

        self._spline_profile_scaled: bool = bool(
            spline_bore_r is None
            and servo_profile
            and servo_profile in self.SERVO_PROFILES
            and stack.get("spline_profile_scaled")
        )
        if spline_bore_r is not None:
            self.spline_bore_r = float(spline_bore_r)
        elif servo_profile and servo_profile in self.SERVO_PROFILES:
            nom_r = self.SERVO_PROFILES[servo_profile]
            if stack.get("spline_profile_scaled"):
                flute_allow = (
                    float(stack.get("spline_flute_allowance", 0.0))
                    if self.spline_teeth > 0
                    else 0.0
                )
                if (
                    self.spline_teeth > 0
                    and (self.profile.slip.radial + flute_allow) >= self.spline_tooth_depth - 1e-6
                ):
                    raise ValueError(
                        f"profile slip.radial + flute allowance "
                        f"({self.profile.slip.radial + flute_allow:.3f}) must be < "
                        f"spline_tooth_depth ({self.spline_tooth_depth:.3f}) to maintain "
                        f"positive {self.spline_teeth}T spline tooth engagement"
                    )
                offset = (
                    flute_allow + self.profile.slip.radial
                    if self.spline_teeth > 0
                    else self.profile.press.radial
                )
                self.spline_bore_r = nom_r + offset
            else:
                self.spline_bore_r = nom_r
        else:
            self.spline_bore_r = self.DEFAULT_SPLINE_BORE_R

        if shaft_bore_r is not None:
            self.shaft_bore_r = float(shaft_bore_r)
        elif "shaft_bore_nominal_r" in stack:
            self.shaft_bore_r = float(stack["shaft_bore_nominal_r"]) + self.profile.free.radial
        elif "shaft_bore_r" in stack:
            self.shaft_bore_r = float(stack["shaft_bore_r"])
        else:
            self.shaft_bore_r = self.SHAFT_BORE_R

        if self.spline_teeth > 0:
            r_tip = self.spline_bore_r - self.spline_tooth_depth
            if r_tip <= self.shaft_bore_r + 1e-6:
                raise ValueError(
                    f"spline tooth tip radius ({r_tip:.3f}) must exceed "
                    f"shaft_bore_r ({self.shaft_bore_r:.3f})"
                )

        self.screw_countersink_r = float(
            self.SCREW_COUNTERSINK_R
            if screw_countersink_r is None and "screw_countersink_r" not in stack
            else (stack["screw_countersink_r"] if screw_countersink_r is None else screw_countersink_r)
        )
        if self.screw_countersink_r < 0.0:
            raise ValueError(
                f"screw_countersink_r must be >= 0, got {self.screw_countersink_r}"
            )
        self.pilot_r            = pilot_r
        resolved_nose = float(
            self.PILOT_NOSE_CHAMFER
            if pilot_nose_chamfer is None and "pilot_nose_chamfer" not in stack
            else (stack["pilot_nose_chamfer"] if pilot_nose_chamfer is None else pilot_nose_chamfer)
        )
        if resolved_nose < 0.0:
            raise ValueError(f"pilot_nose_chamfer must be >= 0, got {resolved_nose}")
        self.pilot_nose_chamfer = resolved_nose
        if self._has_screw_countersink:
            csk_h = self.screw_countersink_r - self.shaft_bore_r
            z_csk_bot = self.pilot_top_z - csk_h
            pilot_top_outer_r = (
                self.pilot_r - self.pilot_nose_chamfer if self._has_pilot_nose else self.pilot_r
            )
            if self.screw_countersink_r >= pilot_top_outer_r - 1e-6:
                raise ValueError(
                    f"screw_countersink_r ({self.screw_countersink_r}) must be < "
                    f"pilot top outer radius ({pilot_top_outer_r:.2f})"
                )
            if z_csk_bot <= self.internal_cone_top_z + 1e-6:
                raise ValueError(
                    f"screw countersink bottom Z ({z_csk_bot:.2f}) must lie above "
                    f"internal spline cone top Z ({self.internal_cone_top_z:.2f})"
                )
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
    def _has_screw_countersink(self) -> bool:
        return self.screw_countersink_r > self.shaft_bore_r + 1e-6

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
        """Cut spline socket (smooth or fluted + B1 mouth lead-in), 45 deg cone & screw bore."""
        bd = require_build123d("ShaftCrown")
        z_top_overcut = max(self.disc_height + self.cam_lift, self.pilot_top_z) + 0.5
        ch = min(self.bed_chamfer, self.spline_socket_depth * 0.5)
        cone_top = min(self.internal_cone_top_z, self.pilot_top_z - 0.2)
        has_flutes = self.spline_teeth > 0 and self.spline_socket_depth > 1e-6

        pts = [(0.0, -0.2)]
        if ch > 1e-6 and not has_flutes:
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
        if self._has_screw_countersink:
            csk_h = self.screw_countersink_r - self.shaft_bore_r
            z_csk_bot = self.pilot_top_z - csk_h
            r_csk_top = self.screw_countersink_r + (z_top_overcut - self.pilot_top_z)
            pts.extend([
                (self.shaft_bore_r, z_csk_bot),
                (r_csk_top, z_top_overcut),
                (0.0, z_top_overcut),
            ])
        else:
            pts.extend([
                (self.shaft_bore_r, z_top_overcut),
                (0.0, z_top_overcut),
            ])
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        cutter = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))

        if has_flutes:
            # Intersect the revolved cone envelope with a vertical fluted star prism so
            # every tooth valley terminates in an exact 45 deg support-free conical bevel.
            r_valley = self.spline_bore_r
            r_tip = r_valley - self.spline_tooth_depth
            star_pts = [
                (
                    (r_valley if k % 2 == 0 else r_tip) * math.cos(math.pi * k / self.spline_teeth),
                    (r_valley if k % 2 == 0 else r_tip) * math.sin(math.pi * k / self.spline_teeth),
                    -0.2,
                )
                for k in range(2 * self.spline_teeth)
            ]
            star_prism = Solid.from_native(
                bd.extrude(
                    bd.Face(bd.Wire.make_polygon(star_pts, close=True)),
                    amount=(cone_top + 0.5) - (-0.2),
                    dir=(0.0, 0.0, 1.0),
                )
            )
            upper_cap = Solid.from_native(
                bd.Pos(0.0, 0.0, cone_top - 0.1)
                * bd.Cylinder(
                    radius=self.disc_r,
                    height=z_top_overcut - (cone_top - 0.1) + 0.5,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            )
            cutter = cutter.intersect(star_prism.union(upper_cap))

            if ch > 1e-6:
                # 45 deg B1 lead-in funnel transitioning cleanly into the 25T flutes.
                mouth_z = min(ch + self.spline_tooth_depth, self.spline_socket_depth)
                mouth_pts = [
                    (0.0, -0.2),
                    (r_valley + ch + 0.2, -0.2),
                    (r_tip, mouth_z),
                    (0.0, mouth_z),
                ]
                mouth = Solid.from_native(
                    bd.revolve(
                        bd.Face(bd.Wire.make_polygon([(r, 0.0, z) for r, z in mouth_pts], close=True)),
                        axis=bd.Axis.Z,
                    )
                )
                cutter = cutter.union(mouth)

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
            is_fluted = self.spline_teeth > 0
            spline_fit = (
                "slip"
                if (is_fluted and self._spline_profile_scaled)
                else "press"
            )
            spline_label = (
                f"{self.spline_teeth}T fluted servo spline socket"
                if is_fluted
                else "Press-fit servo spline socket"
            )
            spline_precise_reason = (
                f"{self.spline_teeth}T fluted servo spline socket (valley R={self.spline_bore_r:.2f} mm, "
                f"tooth depth {self.spline_tooth_depth:.2f} mm) requires accurate XY wall placement."
                if is_fluted
                else "Self-tapping press-fit servo spline bore requires accurate XY diameter."
            )
            features.append(
                FeatureIntent(
                    id="crown_servo_spline_bore",
                    label=spline_label,
                    kind="mating_bore",
                    fit_grade=spline_fit,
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
                            reason=spline_precise_reason,
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seam blobs inside the spline socket spoil concentric spline engagement.",
                        ),
                        FeatureConstraint(
                            rule="solid_region",
                            strength="must",
                            reason="100% solid perimeters around the spline prevent stripping under peak servo torque.",
                        ),
                    ),
                )
            )
        screw_z_lo = round(float(min(self.internal_cone_top_z, self.pilot_top_z)), 6)
        screw_len = round(float(self.pilot_top_z - screw_z_lo), 6)
        if self.shaft_bore_r > 1e-6 and screw_len > 1e-6:
            screw_r = (
                self.screw_countersink_r
                if self._has_screw_countersink
                else self.shaft_bore_r
            )
            screw_label = (
                "Retaining-screw clearance bore & 90 deg flathead countersink"
                if self._has_screw_countersink
                else "Retaining-screw clearance bore"
            )
            screw_constraints = [
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason=(
                        "Upward-opening 90 deg flathead countersink and internal 45 deg spline cone "
                        "print 100% support-free on Z=0."
                        if self._has_screw_countersink
                        else "Internal 45 deg spline-to-screw transition cone prints support-free on Z=0."
                    ),
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="prefer",
                    reason="Maintains screw-shank clearance and concentric retaining-screw seating.",
                ),
            ]
            features.append(
                FeatureIntent(
                    id="crown_retaining_screw_bore",
                    label=screw_label,
                    kind="screw_hole",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, screw_z_lo),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=round(float(screw_r), 6),
                        length_mm=screw_len,
                    ),
                    constraints=tuple(screw_constraints),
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
                    f"Driving 3-lobe V-cam crown with {self.spline_teeth}T fluted spline socket "
                    "and M3 flathead retention; prints spline-face down on Z=0."
                    if self.spline_teeth > 0 and self._has_screw_countersink
                    else (
                        f"Driving 3-lobe V-cam crown with {self.spline_teeth}T fluted spline socket "
                        "printing spline-face down on Z=0."
                        if self.spline_teeth > 0
                        else "Driving 3-lobe V-cam crown that press-fits onto the micro-servo "
                        "spline and prints spline-face down on Z=0."
                    )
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
                role_note=(
                    f"3-lobe cam ramps and {self.spline_teeth}T fluted spline hub under impact torque"
                    if self.spline_teeth > 0
                    else "3-lobe cam ramps and press-fit servo spline under impact torque"
                )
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
                        reason=(
                            f"Transfers servo torque from the {self.spline_teeth}T fluted spline socket to the 3-lobe cam ramps."
                            if self.spline_teeth > 0
                            else "Transfers servo torque from the press-fit spline to the 3-lobe cam ramps."
                        ),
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
