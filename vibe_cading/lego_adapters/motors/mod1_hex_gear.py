# SPDX-License-Identifier: Apache-2.0

"""Module 1.0 LEGO-compatible spur gears with slip-fit ``6.0 mm`` hex bore.

Provides :class:`Mod1HexGear` pairing directly with
:class:`~vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540HexCoupler`:

* **12T default** (``12.0 mm`` pitch diameter): meshes with a LEGO 20T gear at
  2 studs (``16.0 mm``) or a LEGO 36T gear at 3 studs (``24.0 mm``).
* **16T** (``16.0 mm`` pitch diameter): meshes with a LEGO 16T gear at 2 studs
  (``16.0 mm``) or a LEGO 24T gear at 2.5 studs (``20.0 mm``).
* Supports arbitrary tooth counts and ISO 21771 ``profile_shift`` while
  enforcing ``root_r - bore_circum_r >= 1.0 mm`` solid radial hub wall.
* Unshifted (``profile_shift=0.0``) 12T and 16T pinions preserve exact LEGO
  Technic 8 mm grid center distances and therefore emit ``SpurGear``'s
  advisory undercut ``UserWarning`` (pass positive ``profile_shift`` for
  custom non-LEGO meshes).
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import ManufacturingIntent
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.motors._constants import (
    GEAR_FACE_WIDTH,
    GEAR_MODULE,
    GEAR_PRESSURE_ANGLE,
    HEX_SHAFT_AF,
    MIN_GEAR_ROOT_WALL,
)
from vibe_cading.lego_adapters.motors._intent_helpers import build_mod1_gear_intent
from vibe_cading.mechanical.gears import SpurGear
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "Mod1HexGear": {
        "related_classes": [
            "Motor540HexCoupler",
            "Motor540MountKit",
            "SpurGear",
        ],
        "mating_plane": (
            "Print & local .solid: flat gear face on Z=0..face_width (default 7.4 mm); "
            "slip-fit 6.0 mm hex bore seats positively against Motor540HexCoupler's "
            "Ø7.4 mm thrust shoulder at assembled world Z=16.25..23.65 mm "
            "(0.25 mm clear of Layer 1 front face)"
        ),
    },
}


class Mod1HexGear:
    """Parametric Module 1.0 (20 deg PA) spur gear with a slip-fit ``6.0 mm`` hex bore.

    Built by composing :class:`~vibe_cading.mechanical.gears.SpurGear` at
    ``module=1.0`` with a profile-cleared hexagonal bore
    (``hex_af + 2 * profile.slip.radial`` across flats) aligned identically to
    :class:`~vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540HexCoupler`.

    Print orientation
    -----------------
    ``.solid`` sits flat on ``Z = 0..face_width`` (100% support-free, zero C1
    overhangs, zero C2 ceilings, passes C3 wall thickness and C4 layer grid on
    12T and 16T across ``fdm_standard`` and ``petg``). Print 100% solid with
    ``>= 6`` wall loops.

    Parameters
    ----------
    teeth : int
        Number of gear teeth (validated ``12`` and ``16`` defaults; any count
        satisfying ``root_r - bore_circum_r >= 1.0 mm``). Default ``12``.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`
        (applies ``2 * profile.slip.radial`` across the hex bore flats).
    face_width : float
        Axial face width of the gear (mm). Default ``7.4`` (fits
        :class:`Motor540HexCoupler`'s ``7.65 mm`` exposed hex above the
        ``0.25 mm`` thrust shoulder with axial play).
    hex_af : float
        Nominal mating hexagonal shaft across-flats dimension (mm).
        Default ``6.0``.
    pressure_angle : float
        Involute pressure angle (degrees). Default ``20.0``.
    profile_shift : float
        Dimensionless ISO 21771 / DIN 3960 profile shift coefficient ``x``.
        Default ``0.0``.
    """

    MODULE: float = GEAR_MODULE
    PRESSURE_ANGLE: float = GEAR_PRESSURE_ANGLE
    FACE_WIDTH: float = GEAR_FACE_WIDTH
    HEX_AF: float = HEX_SHAFT_AF
    MIN_ROOT_WALL: float = MIN_GEAR_ROOT_WALL

    def __init__(
        self,
        teeth: int = 12,
        profile: ProfileSpec = None,
        *,
        face_width: float = FACE_WIDTH,
        hex_af: float = HEX_AF,
        pressure_angle: float = PRESSURE_ANGLE,
        profile_shift: float = 0.0,
    ) -> None:
        if isinstance(teeth, bool) or not isinstance(teeth, int) or teeth < 6:
            raise ValueError(f"teeth must be an integer >= 6, got {teeth!r}")
        if isinstance(face_width, bool) or not math.isfinite(float(face_width)) or float(face_width) <= 0.0:
            raise ValueError(f"face_width must be > 0, got {face_width!r}")
        if isinstance(hex_af, bool) or not math.isfinite(float(hex_af)) or float(hex_af) <= 0.0:
            raise ValueError(f"hex_af must be > 0, got {hex_af!r}")
        if (
            isinstance(pressure_angle, bool)
            or not math.isfinite(float(pressure_angle))
            or not (0.0 < float(pressure_angle) < 45.0)
        ):
            raise ValueError(f"pressure_angle must lie in (0, 45), got {pressure_angle!r}")
        if isinstance(profile_shift, bool) or not math.isfinite(float(profile_shift)):
            raise ValueError(f"profile_shift must be finite, got {profile_shift!r}")

        self.profile: ToleranceProfile = resolve_profile(profile)
        self.teeth: int = int(teeth)
        self.face_width: float = float(face_width)
        self.hex_af: float = float(hex_af)
        self.pressure_angle: float = float(pressure_angle)
        self.profile_shift: float = float(profile_shift)

        if self.root_wall_thickness < self.MIN_ROOT_WALL:
            raise ValueError(
                f"{self.teeth}T Mod 1 gear root_r={self.root_radius:.2f} mm is too close "
                f"to hex bore circumradius r={self.bore_circum_r:.2f} mm "
                f"(wall={self.root_wall_thickness:.2f} mm < {self.MIN_ROOT_WALL:.2f} mm minimum)"
            )

        self._solid: Solid = self._build()

    @property
    def module(self) -> float:
        """Gear module (``1.0 mm``)."""
        return self.MODULE

    @property
    def pitch_diameter(self) -> float:
        """Nominal pitch diameter (``teeth * module`` mm)."""
        return self.teeth * self.MODULE

    @property
    def root_radius(self) -> float:
        """Nominal dedendum root radius including ``profile_shift`` (mm)."""
        return (self.teeth * self.MODULE / 2.0) - 1.25 * self.MODULE + self.profile_shift * self.MODULE

    @property
    def bore_af(self) -> float:
        """Profile-cleared slip-fit hexagonal bore across-flats (mm)."""
        return self.hex_af + 2.0 * self.profile.slip.radial

    @property
    def bore_circum_r(self) -> float:
        """Circumradius (half across-corners) of the slip-fit hex bore (mm)."""
        return self.bore_af / math.sqrt(3.0)

    @property
    def root_wall_thickness(self) -> float:
        """Minimum radial wall between hex bore corners and tooth root circle (mm)."""
        return self.root_radius - self.bore_circum_r

    def _build(self) -> Solid:
        bd = require_build123d("Mod1HexGear")
        gear = SpurGear(
            module=self.MODULE,
            teeth=self.teeth,
            face_width=self.face_width,
            bore=None,
            pressure_angle=self.pressure_angle,
            profile_shift=self.profile_shift,
        ).solid

        # Ensure gear is anchored cleanly at Z = 0..face_width
        bb = gear.bounding_box()
        if abs(bb.zmin) > 1e-4:
            gear = gear.translate((0.0, 0.0, -bb.zmin))

        # Slip-fit hex bore matching Motor540HexCoupler's RegularPolygon orientation
        with bd.BuildPart() as bore_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(-0.05)):
                bd.RegularPolygon(radius=self.bore_circum_r, side_count=6)
            bd.extrude(amount=self.face_width + 0.1)
        gear = gear.cut(Solid.from_native(bore_bp.part))

        assert gear.solid_count == 1, (
            f"Mod1HexGear({self.teeth}T) expected 1 solid, got {gear.solid_count}"
        )
        return gear

    @property
    def solid(self) -> Solid:
        """Print-ready Mod 1 spur gear solid anchored at ``Z = 0..face_width``."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this Mod 1 hex gear."""
        bb = self._solid.bounding_box()
        return build_mod1_gear_intent(
            teeth=self.teeth,
            face_width=self.face_width,
            hex_af=self.hex_af,
            bore_circum_r=self.bore_circum_r,
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default 12T Mod1HexGear."""
        gear = cls(**kwargs)
        return [(gear.solid, f"Mod1HexGear_{gear.teeth}T", "goldenrod")]
