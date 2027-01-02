# SPDX-License-Identifier: Apache-2.0

"""Captive 540/550 D-shaft drivetrain couplers for LEGO Control+ XL housings.

Provides two support-free captive couplers sharing the stepped ``free``-fit
round -> 43-deg beveled D-cut ``Ø3.175 mm`` (``2.75 mm`` across flat) motor
shaft bore, captive ``Ø13.0 × 4.0 mm`` rear hub (``Z_asm = 3.85..7.85 mm``),
``Ø7.4 mm`` neck with ``0.6 mm`` root fillet, and radial ``M3 × 2.5 mm``
self-tapping grub screw hole onto the D-flat at ``Z_asm = 11.5 mm`` (ending
flush inside the ``Ø7.4 mm`` neck so it clears the ``Ø8.8 mm`` front-nose bore
even under worst-case ``petg`` crown-pilot shift):

* :class:`Motor540AxleCoupler`: Female LEGO Technic cross-axle socket coupler
  protruding ``7.9 mm`` above Layer 1 (``Z_asm = 16.0..23.9 mm``, ``Ø7.6 mm``
  barrel, ``7.0 mm`` ``TechnicAxleHole`` socket).
* :class:`Motor540HexCoupler`: ``6.0 mm`` across-flats hex output shaft
  (``6.93 mm`` across corners < ``Ø8.8 mm`` front-nose bore so
  :class:`Motor540FrontNose` slides cleanly over it AFTER tightening the flush
  radial ``M3 × 2.5`` grub screw), with an integral ``0.25 mm`` ``Ø7.4 mm``
  neck thrust shoulder at ``Z_asm = 16.25 mm`` holding :class:`Mod1HexGear`
  clear of the stationary nose face, ``7.65 mm`` exposed hex length
  (``Z_asm = 16.25..23.9 mm``), 45-deg self-supporting conical shaft-bore roof,
  and optional ``M3`` blind end-retainer tap.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    ManufacturingIntent,
)
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego_adapters.motors._constants import (
    COUPLER_BARREL_DIA,
    COUPLER_BED_CHAMFER,
    COUPLER_FRONT_PROTRUSION,
    COUPLER_GRUB_SCREW_SIZE,
    COUPLER_GRUB_Z_ASM,
    COUPLER_HUB_DIA,
    COUPLER_HUB_H,
    COUPLER_HUB_Z0,
    COUPLER_NECK_DIA,
    COUPLER_NECK_ROOT_FILLET,
    COUPLER_TOP_CHAMFER,
    GEAR_AXIAL_STANDOFF,
    HEX_END_SCREW_SIZE,
    HEX_END_TAP_DEPTH,
    HEX_MIN_SEPTUM,
    HEX_SHAFT_AF,
    HEX_SHAFT_PROTRUSION,
    HEX_TOP_CHAMFER,
    LAYER_THICK,
    MOTOR_BOSS_DEPTH,
    SHAFT_DIA,
    SHAFT_D_FLAT,
    SHAFT_LENGTH_ABOVE_CROWN,
    SHAFT_ROUND_ROOT,
)
from vibe_cading.lego_adapters.motors._coupler_helpers import (
    build_stepped_d_shaft_cutter,
    cut_radial_grub_screw,
    validate_metric_screw_size,
)
from vibe_cading.lego_adapters.motors._intent_helpers import (
    _r6,
    build_coupler_intent,
)
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "Motor540AxleCoupler": {
        "related_classes": [
            "Motor540RearPlate",
            "Motor540FrontNose",
            "Motor540MountAssembly",
            "Motor540HexCoupler",
            "Motor540MountKit",
        ],
        "mating_plane": (
            "Print & local .solid: Z=0 hub base (assembled world Z=3.85 above "
            "3.7 mm motor crown); radial M3x2.5 grub screw at Z_local=7.65 (world Z=11.5); "
            "female Technic cross-axle socket Z_local=13.05..20.05 (world Z=16.9..23.9)"
        ),
    },
    "Motor540HexCoupler": {
        "related_classes": [
            "Motor540RearPlate",
            "Motor540FrontNose",
            "Motor540MountAssembly",
            "Motor540AxleCoupler",
            "Mod1HexGear",
            "Motor540MountKit",
        ],
        "mating_plane": (
            "Print & local .solid: Z=0 hub base (assembled world Z=3.85 above "
            "3.7 mm motor crown); radial M3x2.5 grub screw at Z_local=7.65 (world Z=11.5); "
            "Ø7.4 mm axial gear thrust shoulder at Z_local=12.40 (world Z=16.25); "
            "6.0 mm AF hex shaft Z_local=12.40..20.05 (world Z=16.25..23.9) seats Mod1HexGear"
        ),
    },
}


def _require_finite_float(value: object, *, name: str) -> float:
    """Validate that *value* is a finite non-bool real number and return ``float``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


class Motor540AxleCoupler:
    """Captive 540/550 D-shaft to female LEGO Technic cross-axle socket coupler.

    Print orientation
    -----------------
    ``.solid`` sits upright on its ``Ø13.0 mm`` captive rear hub (``Z = 0``),
    keeping the stepped round -> 43-deg beveled D-shaft bore and the upper
    female ``TechnicAxleHole`` socket concentric and support-free. Print 100%
    solid with ``>= 6`` concentric wall loops.

    Documented accepted DfAM deviations
    -----------------------------------
    * **OH3 horizontal radial grub-screw bore:** single small circular ``M3``
      self-tapping hole through the ``Ø7.4 mm`` neck wall.
    * **Tight-profile inner-valley step:** on tight profiles such as
      ``fdm_standard``, the flat top of the ``+0.10 mm`` shaft-bore boolean
      overcut at ``Z = 13.15 mm`` leaves four tiny ``~0.03 mm^2`` (``~0.14 mm``)
      corners under the concave fillets of the cross-axle socket (``0.00 mm^2``
      on ``petg``), well under half a 0.40 mm nozzle width.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    front_protrusion : float
        Barrel protrusion above Layer 1 (``Z_asm = 16.0``) (mm). Default ``7.9``
        (fits inside 1-stud ``8.0 mm`` with ``7.0 mm`` cross-axle socket depth).
    grub_screw : str | None
        Metric size for the radial self-tapping grub screw onto the D-flat
        (e.g. ``"M3"``) or ``None`` to omit. Default ``"M3"``.
    concave_radius : float
        Inner-valley fillet radius forwarded to :class:`TechnicAxleHole` (mm).
        Default ``0.3``.
    """

    HUB_Z0: float = COUPLER_HUB_Z0
    HUB_H: float = COUPLER_HUB_H
    HUB_DIA: float = COUPLER_HUB_DIA
    NECK_DIA: float = COUPLER_NECK_DIA
    NECK_ROOT_FILLET: float = COUPLER_NECK_ROOT_FILLET
    BARREL_DIA: float = COUPLER_BARREL_DIA
    FRONT_PROTRUSION: float = COUPLER_FRONT_PROTRUSION
    GRUB_SCREW_SIZE: str = COUPLER_GRUB_SCREW_SIZE
    GRUB_Z_ASM: float = COUPLER_GRUB_Z_ASM
    BED_CHAMFER: float = COUPLER_BED_CHAMFER
    TOP_CHAMFER: float = COUPLER_TOP_CHAMFER

    def __init__(
        self,
        profile: ProfileSpec = None,
        *,
        front_protrusion: float = FRONT_PROTRUSION,
        grub_screw: str | None = GRUB_SCREW_SIZE,
        concave_radius: float = 0.3,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.front_protrusion = _require_finite_float(front_protrusion, name="front_protrusion")
        self.grub_screw: str | None = validate_metric_screw_size(
            grub_screw, param_name="grub_screw"
        )
        self.concave_radius = _require_finite_float(concave_radius, name="concave_radius")

        if self.concave_radius < 0.0:
            raise ValueError(f"concave_radius must be >= 0, got {self.concave_radius}")

        self._neck_z1: float = 2.0 * LAYER_THICK - self.HUB_Z0  # 12.15 mm
        self._flare_h: float = (self.BARREL_DIA - self.NECK_DIA) / 2.0  # 0.10 mm
        self._shaft_bore_top: float = (
            MOTOR_BOSS_DEPTH + SHAFT_LENGTH_ABOVE_CROWN + 0.2
        ) - self.HUB_Z0  # 13.05 mm
        self._round_root_top: float = (
            MOTOR_BOSS_DEPTH + SHAFT_ROUND_ROOT + 0.6
        ) - self.HUB_Z0  # 3.65 mm
        self._total_h: float = self._neck_z1 + self.front_protrusion
        self._axle_depth: float = self._total_h - self._shaft_bore_top

        if self._axle_depth < 2.0:
            raise ValueError(
                f"front_protrusion ({self.front_protrusion} mm) yields axle_depth="
                f"{self._axle_depth:.2f} mm < 2.0 mm minimum"
            )
        if self.grub_screw is not None:
            grub_r = float(METRIC_SIZES[self.grub_screw]["tap"]) / 2.0 + self.profile.press.radial
            if grub_r >= self.NECK_DIA / 2.0 - 1.0:
                raise ValueError(
                    f"grub_screw={self.grub_screw!r} (tap_r={grub_r:.2f} mm) is too large "
                    f"for Ø{self.NECK_DIA} mm coupler neck"
                )
        if not (self._round_root_top + 1.5 < self.grub_z_local < self._shaft_bore_top - 1.5):
            raise ValueError("Radial grub screw Z falls outside D-flat shaft engagement window")

        self._solid: Solid = self._build()

    @property
    def total_height(self) -> float:
        """Total axial height of the coupler in local/print coordinates (mm)."""
        return self._total_h

    @property
    def axle_depth(self) -> float:
        """Effective depth of the female LEGO Technic cross-axle socket (mm)."""
        return self._axle_depth

    @property
    def grub_z_local(self) -> float:
        """Local Z height of the radial grub screw center (mm)."""
        return self.GRUB_Z_ASM - self.HUB_Z0

    def _build(self) -> Solid:
        bd = require_build123d("Motor540AxleCoupler")
        prof = self.profile
        hub_h = self.HUB_H
        neck_z1 = self._neck_z1
        flare_h = self._flare_h
        total_h = self._total_h

        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY):
                bd.Circle(self.HUB_DIA / 2.0)
            bd.extrude(amount=hub_h)

            with bd.BuildSketch(bd.Plane.XY.offset(hub_h)):
                bd.Circle(self.NECK_DIA / 2.0)
            bd.extrude(amount=neck_z1 - hub_h)

            with bd.Locations((0.0, 0.0, neck_z1)):
                bd.Cone(
                    bottom_radius=self.NECK_DIA / 2.0,
                    top_radius=self.BARREL_DIA / 2.0,
                    height=flare_h,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )

            with bd.BuildSketch(bd.Plane.XY.offset(neck_z1 + flare_h)):
                bd.Circle(self.BARREL_DIA / 2.0)
            bd.extrude(amount=total_h - (neck_z1 + flare_h))

            root_edges = [
                e for e in bp.edges()
                if abs(e.center().Z - hub_h) < 0.05
                and abs(e.radius - self.NECK_DIA / 2.0) < 0.2
            ]
            if root_edges:
                bd.fillet(root_edges, radius=self.NECK_ROOT_FILLET)

            bd.chamfer(
                bp.edges().filter_by_position(bd.Axis.Z, -1e-4, 1e-4),
                length=self.BED_CHAMFER,
            )
            bd.chamfer(
                bp.edges().filter_by_position(bd.Axis.Z, total_h - 1e-4, total_h + 1e-4),
                length=self.TOP_CHAMFER,
            )

        coupler = Solid.from_native(bp.part)
        coupler = coupler.cut(
            build_stepped_d_shaft_cutter(
                bd, prof, self._shaft_bore_top, self._round_root_top, conical_roof=False
            )
        )

        axle_cutter = (
            TechnicAxleHole(
                depth=self._axle_depth + 0.1,
                fit="slip",
                profile=prof,
                concave_radius=self.concave_radius,
            )
            .to_cutter(profile=prof)
            .translate((0.0, 0.0, self._shaft_bore_top))
        )
        coupler = coupler.cut(axle_cutter)
        coupler = cut_radial_grub_screw(
            bd, prof, coupler, self.grub_z_local, self.NECK_DIA, self.grub_screw
        )

        assert coupler.solid_count == 1, (
            f"Motor540AxleCoupler expected 1 solid, got {coupler.solid_count}"
        )
        return coupler

    @property
    def solid(self) -> Solid:
        """Print-ready upright coupler solid anchored at ``Z = 0``."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this female axle coupler."""
        bb = self._solid.bounding_box()
        shaft_r = SHAFT_DIA / 2.0 + self.profile.free.radial
        grub_r = (
            float(METRIC_SIZES[self.grub_screw]["tap"]) / 2.0 + self.profile.press.radial
            if self.grub_screw is not None
            else None
        )
        axle_r = AXLE_HOLE_TIP_TO_TIP / 2.0 + self.profile.slip.radial
        extra_features = (
            FeatureIntent(
                id="female_technic_axle_socket",
                label="Female LEGO Technic cross-axle drive socket",
                kind="mating_slot",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, _r6(self._shaft_bore_top)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(axle_r),
                    length_mm=_r6(self._axle_depth),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Vertical cross-axle socket opens upward at top of print with zero supports.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Slip-fit LEGO cross-axle ribs transfer motor torque without excessive play.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Avoid Z-seam blobs inside the narrow cross-axle slots.",
                    ),
                ),
            ),
        )
        return build_coupler_intent(
            part_name="motor_540_axle_coupler",
            title="540/550 D-Shaft to Female LEGO Cross-Axle Coupler",
            summary=(
                f"Captive stepped 3.175 mm D-shaft coupler ({self.front_protrusion:g} mm "
                f"above Layer 1, {self._axle_depth:g} mm female Technic cross-axle socket, "
                f"radial {self.grub_screw or 'no'} grub screw on D-flat). Print 100% solid."
            ),
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540AxleCoupler",
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            shaft_bore_r=shaft_r,
            shaft_bore_top=self._shaft_bore_top,
            grub_screw=self.grub_screw,
            grub_r=grub_r,
            grub_z_local=self.grub_z_local,
            neck_outer_r=self.NECK_DIA / 2.0,
            extra_features=extra_features,
            bed_chamfer=self.BED_CHAMFER,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default Motor540AxleCoupler."""
        return [(cls(**kwargs).solid, "Motor540AxleCoupler", "crimson")]


class Motor540HexCoupler:
    """Captive 540/550 D-shaft to ``6.0 mm`` across-flats hex output shaft coupler.

    Replaces fragile hollow male LEGO cross axles with a solid-walled
    ``6.0 mm`` across-flats (``6.93 mm`` across corners) hexagonal output shaft
    rising from an integral ``0.25 mm`` ``Ø7.4 mm`` neck thrust shoulder
    (``Z_asm = 16.25 mm``, holding :class:`Mod1HexGear` clear of the stationary
    nose face even if the coupler bottoms on the motor crown) to
    ``Z_asm = 23.9 mm``. Because both the ``Ø7.4 mm`` neck and the ``Ø6.93 mm``
    across-corners hex shaft stay strictly below the ``Ø8.8 mm`` front-nose
    bore, :class:`Motor540FrontNose` drops straight over the installed hex
    shaft AFTER tightening the flush radial ``M3 × 2.5 mm`` grub screw onto the
    motor shaft D-flat.

    Print orientation
    -----------------
    ``.solid`` sits upright on its ``Ø13.0 mm`` captive rear hub (``Z = 0``),
    with a 45-deg self-supporting conical motor-shaft bore roof (zero OH5
    ceilings) and an optional upward-opening ``M3`` blind end-retainer tap in
    the tip. Print 100% solid with ``>= 6`` concentric wall loops.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    hex_af : float
        Hexagonal output shaft across-flats dimension (mm). Default ``6.0``.
    front_protrusion : float
        Hex shaft protrusion above Layer 1 (``Z_asm = 16.0``) (mm). Default ``7.9``.
    grub_screw : str | None
        Metric size for the radial self-tapping grub screw onto the D-flat
        (e.g. ``"M3"``) or ``None`` to omit. Default ``"M3"``.
    end_retainer_screw : str | None
        Metric size for the optional blind self-tapping axial gear-retainer
        hole in the hex shaft tip (e.g. ``"M3"``) or ``None`` to omit.
        Default ``"M3"``.
    end_tap_depth : float
        Depth of the optional blind end-retainer tap hole from the shaft tip
        (mm). Default ``4.4``.
    """

    HUB_Z0: float = COUPLER_HUB_Z0
    HUB_H: float = COUPLER_HUB_H
    HUB_DIA: float = COUPLER_HUB_DIA
    NECK_DIA: float = COUPLER_NECK_DIA
    NECK_ROOT_FILLET: float = COUPLER_NECK_ROOT_FILLET
    GEAR_AXIAL_STANDOFF: float = GEAR_AXIAL_STANDOFF
    HEX_AF: float = HEX_SHAFT_AF
    FRONT_PROTRUSION: float = HEX_SHAFT_PROTRUSION
    GRUB_SCREW_SIZE: str = COUPLER_GRUB_SCREW_SIZE
    GRUB_Z_ASM: float = COUPLER_GRUB_Z_ASM
    END_SCREW_SIZE: str = HEX_END_SCREW_SIZE
    END_TAP_DEPTH: float = HEX_END_TAP_DEPTH
    MIN_SEPTUM: float = HEX_MIN_SEPTUM
    BED_CHAMFER: float = COUPLER_BED_CHAMFER
    TOP_CHAMFER: float = HEX_TOP_CHAMFER

    def __init__(
        self,
        profile: ProfileSpec = None,
        *,
        hex_af: float = HEX_AF,
        front_protrusion: float = FRONT_PROTRUSION,
        grub_screw: str | None = GRUB_SCREW_SIZE,
        end_retainer_screw: str | None = END_SCREW_SIZE,
        end_tap_depth: float = END_TAP_DEPTH,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.hex_af = _require_finite_float(hex_af, name="hex_af")
        self.front_protrusion = _require_finite_float(front_protrusion, name="front_protrusion")
        self.grub_screw: str | None = validate_metric_screw_size(
            grub_screw, param_name="grub_screw"
        )
        self.end_retainer_screw: str | None = validate_metric_screw_size(
            end_retainer_screw, param_name="end_retainer_screw"
        )
        self.end_tap_depth = _require_finite_float(end_tap_depth, name="end_tap_depth")

        shaft_r = SHAFT_DIA / 2.0 + self.profile.free.radial
        if self.hex_af <= 0.0:
            raise ValueError(f"hex_af must be > 0, got {self.hex_af}")
        if self.hex_af / 2.0 - shaft_r < 0.80:
            raise ValueError(
                f"hex_af ({self.hex_af} mm) leaves < 0.80 mm wall around motor shaft "
                f"bore radius ({shaft_r:.3f} mm)"
            )
        max_hex_circum_r = self.NECK_DIA / 2.0
        if self.hex_af / math.sqrt(3.0) > max_hex_circum_r:
            max_af = max_hex_circum_r * math.sqrt(3.0)
            raise ValueError(
                f"hex_af ({self.hex_af} mm -> across-corners "
                f"Ø{2.0 * self.hex_af / math.sqrt(3.0):.2f} mm) exceeds Ø{self.NECK_DIA} mm "
                f"coupler neck (max hex_af={max_af:.2f} mm) and would overhang the gear "
                "thrust shoulder or risk colliding with the Ø8.8 mm front-nose bore"
            )
        if self.front_protrusion <= self.GEAR_AXIAL_STANDOFF + 1.0:
            raise ValueError(
                f"front_protrusion ({self.front_protrusion} mm) must exceed "
                f"GEAR_AXIAL_STANDOFF + 1.0 ({self.GEAR_AXIAL_STANDOFF + 1.0:.2f} mm)"
            )

        self._layer1_z: float = 2.0 * LAYER_THICK - self.HUB_Z0  # 12.15 mm (world Z = 16.00)
        self._neck_top_z: float = self._layer1_z + self.GEAR_AXIAL_STANDOFF  # 12.40 mm (world Z = 16.25)
        self._shaft_bore_top: float = (
            MOTOR_BOSS_DEPTH + SHAFT_LENGTH_ABOVE_CROWN + 0.15
        ) - self.HUB_Z0  # 13.00 mm
        self._round_root_top: float = (
            MOTOR_BOSS_DEPTH + SHAFT_ROUND_ROOT + 0.6
        ) - self.HUB_Z0  # 3.65 mm
        self._total_h: float = self._layer1_z + self.front_protrusion  # 20.05 mm (world Z = 23.90)
        self._cone_apex_z: float = self._shaft_bore_top + shaft_r

        if self._total_h - self._cone_apex_z < self.MIN_SEPTUM:
            raise ValueError(
                f"front_protrusion ({self.front_protrusion} mm) is too short to "
                f"enclose the conical shaft-bore apex ({self._cone_apex_z:.2f} mm) "
                f"with >= {self.MIN_SEPTUM:.2f} mm roof"
            )

        if self.grub_screw is not None:
            grub_r = float(METRIC_SIZES[self.grub_screw]["tap"]) / 2.0 + self.profile.press.radial
            if grub_r >= self.NECK_DIA / 2.0 - 1.0:
                raise ValueError(
                    f"grub_screw={self.grub_screw!r} (tap_r={grub_r:.2f} mm) is too large "
                    f"for Ø{self.NECK_DIA} mm coupler neck"
                )
        if not (self._round_root_top + 1.5 < self.grub_z_local < self._shaft_bore_top - 1.5):
            raise ValueError("Radial grub screw Z falls outside D-flat shaft engagement window")

        if self.end_retainer_screw is not None:
            if self.end_tap_depth <= 0.0:
                raise ValueError(f"end_tap_depth must be > 0, got {self.end_tap_depth}")
            end_r = (
                float(METRIC_SIZES[self.end_retainer_screw]["tap"]) / 2.0
                + self.profile.press.radial
            )
            if self.hex_af / 2.0 - end_r < 0.80:
                raise ValueError(
                    f"end_retainer_screw={self.end_retainer_screw!r} (tap_r={end_r:.2f} mm) "
                    f"leaves < 0.80 mm radial wall inside {self.hex_af} mm AF hex shaft"
                )
            septum = (self._total_h - self.end_tap_depth) - self._cone_apex_z
            if septum < self.MIN_SEPTUM:
                raise ValueError(
                    f"Septum between shaft bore cone apex ({self._cone_apex_z:.2f} mm) and "
                    f"end tap floor ({self._total_h - self.end_tap_depth:.2f} mm) is "
                    f"{septum:.2f} mm < {self.MIN_SEPTUM:.2f} mm minimum; increase "
                    "front_protrusion, reduce end_tap_depth, or set end_retainer_screw=None"
                )

        self._solid: Solid = self._build()

    @property
    def total_height(self) -> float:
        """Total axial height of the hex coupler in local/print coordinates (mm)."""
        return self._total_h

    @property
    def hex_circum_r(self) -> float:
        """Circumradius (half across-corners) of the hexagonal output shaft (mm)."""
        return self.hex_af / math.sqrt(3.0)

    @property
    def hex_shoulder_z_local(self) -> float:
        """Local Z height of the Ø7.4 mm axial gear thrust shoulder (12.40 mm -> world Z=16.25)."""
        return self._neck_top_z

    @property
    def exposed_hex_length(self) -> float:
        """Axial length of the exposed hex prism above the thrust shoulder (mm)."""
        return self._total_h - self._neck_top_z

    @property
    def grub_z_local(self) -> float:
        """Local Z height of the radial grub screw center (mm)."""
        return self.GRUB_Z_ASM - self.HUB_Z0

    @property
    def septum_thickness(self) -> float:
        """Solid axial septum above the 45-deg shaft-bore cone apex (mm)."""
        top_z = (
            self._total_h - self.end_tap_depth
            if self.end_retainer_screw is not None
            else self._total_h
        )
        return top_z - self._cone_apex_z

    def _build(self) -> Solid:
        bd = require_build123d("Motor540HexCoupler")
        prof = self.profile
        hub_h = self.HUB_H
        neck_top_z = self._neck_top_z
        total_h = self._total_h
        hex_circum_r = self.hex_circum_r

        with bd.BuildPart() as bp:
            # Rear captive hub
            with bd.BuildSketch(bd.Plane.XY):
                bd.Circle(self.HUB_DIA / 2.0)
            bd.extrude(amount=hub_h)

            # Cylindrical neck through Layer 1 + integral 0.25 mm axial gear thrust shoulder
            # (ends at asm Z = 16.25 mm, holding Mod1HexGear clear of stationary FrontNose)
            with bd.BuildSketch(bd.Plane.XY.offset(hub_h)):
                bd.Circle(self.NECK_DIA / 2.0)
            bd.extrude(amount=neck_top_z - hub_h)

            # 6.0 mm across-flats hex output shaft rising from the thrust shoulder to total_h
            with bd.BuildSketch(bd.Plane.XY.offset(neck_top_z - 0.5)):
                bd.RegularPolygon(radius=hex_circum_r, side_count=6)
            bd.extrude(amount=(total_h - neck_top_z) + 0.5)

            root_edges = [
                e for e in bp.edges()
                if abs(e.center().Z - hub_h) < 0.05
                and abs(e.radius - self.NECK_DIA / 2.0) < 0.2
            ]
            if root_edges:
                bd.fillet(root_edges, radius=self.NECK_ROOT_FILLET)

            bd.chamfer(
                bp.edges().filter_by_position(bd.Axis.Z, -1e-4, 1e-4),
                length=self.BED_CHAMFER,
            )
            bd.chamfer(
                bp.edges().filter_by_position(bd.Axis.Z, total_h - 1e-4, total_h + 1e-4),
                length=self.TOP_CHAMFER,
            )

        coupler = Solid.from_native(bp.part)

        # Stepped round -> D-cut motor shaft bore with 45-deg self-supporting conical roof
        coupler = coupler.cut(
            build_stepped_d_shaft_cutter(
                bd,
                prof,
                self._shaft_bore_top,
                self._round_root_top,
                shaft_dia=SHAFT_DIA,
                shaft_d_flat=SHAFT_D_FLAT,
                conical_roof=True,
            )
        )

        # Radial M3x2.5 grub screw onto D-flat
        coupler = cut_radial_grub_screw(
            bd, prof, coupler, self.grub_z_local, self.NECK_DIA, self.grub_screw
        )

        # Optional blind M3 self-tapping end-retainer hole in the tip of the hex shaft
        if self.end_retainer_screw is not None:
            end_r = (
                float(METRIC_SIZES[self.end_retainer_screw]["tap"]) / 2.0
                + prof.press.radial
            )
            tap_z0 = total_h - self.end_tap_depth
            with bd.BuildPart() as end_bp:
                with bd.BuildSketch(bd.Plane.XY.offset(tap_z0)):
                    bd.Circle(end_r)
                bd.extrude(amount=self.end_tap_depth + 0.1)
            coupler = coupler.cut(Solid.from_native(end_bp.part))

        assert coupler.solid_count == 1, (
            f"Motor540HexCoupler expected 1 solid, got {coupler.solid_count}"
        )
        return coupler

    @property
    def solid(self) -> Solid:
        """Print-ready upright hex output shaft coupler solid anchored at ``Z = 0``."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this hex output coupler."""
        bb = self._solid.bounding_box()
        shaft_r = SHAFT_DIA / 2.0 + self.profile.free.radial
        grub_r = (
            float(METRIC_SIZES[self.grub_screw]["tap"]) / 2.0 + self.profile.press.radial
            if self.grub_screw is not None
            else None
        )
        extra_features: list[FeatureIntent] = [
            FeatureIntent(
                id="hex6_output_shaft",
                label=f"{self.hex_af:g} mm across-flats hex output drive shaft",
                kind="mating_shaft",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, _r6(self._neck_top_z)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(self.hex_circum_r),
                    length_mm=_r6(self.exposed_hex_length),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Straight vertical hex prism prints 100% support-free above the Ø7.4 mm neck.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Hex flats drive slip-fit Mod 1 spur gears without backlash.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seam ridges on hex flats jam gear installation.",
                    ),
                ),
            ),
        ]
        if self.end_retainer_screw is not None:
            end_r = (
                float(METRIC_SIZES[self.end_retainer_screw]["tap"]) / 2.0
                + self.profile.press.radial
            )
            extra_features.append(
                FeatureIntent(
                    id="end_retainer_tap",
                    label=f"Blind {self.end_retainer_screw} axial gear-retainer tap bore",
                    kind="screw_hole",
                    fit_grade="press",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, _r6(self._total_h - self.end_tap_depth)),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=_r6(end_r),
                        length_mm=_r6(self.end_tap_depth),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Upward-opening blind axial tap hole requires zero supports.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Provides clean self-tapping thread bite for an axial retainer screw.",
                        ),
                    ),
                )
            )

        return build_coupler_intent(
            part_name="motor_540_hex_coupler",
            title=f"540/550 D-Shaft to {self.hex_af:g} mm Hex Output Shaft ({self.front_protrusion:g} mm)",
            summary=(
                f"Captive {self.hex_af:g} mm AF hex output shaft above an integral "
                f"{self.GEAR_AXIAL_STANDOFF:g} mm Ø{self.NECK_DIA:g} mm gear thrust shoulder "
                f"({self.exposed_hex_length:g} mm exposed hex, {self.front_protrusion:g} mm "
                f"total protrusion above Layer 1, 45-deg conical bore roof, "
                f"radial {self.grub_screw or 'no'} grub screw, "
                f"{self.end_retainer_screw or 'no'} end retainer). Print 100% solid."
            ),
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540HexCoupler",
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            shaft_bore_r=shaft_r,
            shaft_bore_top=self._cone_apex_z,
            grub_screw=self.grub_screw,
            grub_r=grub_r,
            grub_z_local=self.grub_z_local,
            neck_outer_r=self.NECK_DIA / 2.0,
            extra_features=extra_features,
            bed_chamfer=self.BED_CHAMFER,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default Motor540HexCoupler."""
        return [(cls(**kwargs).solid, "Motor540HexCoupler", "orangered")]
