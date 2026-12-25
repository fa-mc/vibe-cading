# SPDX-License-Identifier: Apache-2.0

"""Lego Technic 1-stud timing pulley wrapper around :class:`TimingPulley`."""

from __future__ import annotations

import math
from typing import Literal

from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import (
    AXLE_HOLE_ARM_WIDTH,
    AXLE_HOLE_TIP_TO_TIP,
    HOLE_SPACING,
    PIN_HOLE_DIAMETER,
)
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
from vibe_cading.mechanical.belts.pulley import TimingPulley
from vibe_cading.mechanical.belts.spec import BeltProfileSpec
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

_VALID_TECHNIC_BORES: frozenset[str] = frozenset({"axle", "pin_free", "pin_slip"})

_VALUE_DOC = {
    "TechnicTimingPulley.bore": {
        "axle": "Lego Technic cross-axle hole (slip fit, drives torque)",
        "pin_free": "Free-spinning Technic pin bore for idler pulleys",
        "pin_slip": "Snug Technic pin bore (slip fit)",
    },
}

_API_RELATIONS = {
    "TechnicTimingPulley": {
        "related_classes": ["TimingPulley", "TechnicDiffTimingPulley"],
        "mating_plane": (
            "Z=0 outer flange face (print bed); 2-piece half seam at Z=half_width, "
            "assembled 1-stud pulley spans Z in [0, total_width]"
        ),
    },
}


class TechnicTimingPulley(TimingPulley):
    """1-stud Lego Technic timing pulley (2-half robust default, optional 1-piece).

    Thin wrapper around :class:`~vibe_cading.mechanical.belts.TimingPulley`
    adding profile-driven Lego Technic center bores (``"axle"``,
    ``"pin_free"``, ``"pin_slip"``) and optional 8 mm grid pin holes on
    larger pulleys (auto-enabled when ``root_radius >= 12.0 mm``, e.g. 24T+).

    Parameters
    ----------
    teeth:
        Number of pulley teeth (at default 4.0 mm pitch with ``one_piece=False``
        and ``mating_pins=True``: ``>= 12`` on ``fdm_standard`` / ``>= 13`` on
        ``petg`` for ``bore="axle"``, and ``>= 13`` for ``pin_free``/``pin_slip``;
        with ``one_piece=True`` or ``mating_pins=False``: ``>= 11`` axle /
        ``>= 12`` pin). Default 16.
    bore:
        Center mounting bore: ``"axle"`` for a Lego Technic cross-axle,
        ``"pin_free"`` for a free-spinning idler, or ``"pin_slip"`` for a
        snug Technic pin bore.
    pitch:
        Timing belt pitch in mm. Default 4.0 mm (4 exact teeth per stud on
        1:1 drives).
    total_width:
        Full pulley width in mm. Default 7.60 mm (fits cleanly inside an
        8.0 mm 1-stud Technic bay; 2 x 3.80 mm when ``one_piece=False``).
    belt_backing_thickness:
        Matching belt backing thickness in mm. Default 1.35 mm for TPU 95A.
    pin_holes:
        Whether to add 4 Lego Technic grid pin holes at ``(±8, 0), (0, ±8)``.
        ``None`` (default) auto-enables them when ``root_radius >= 12.0 mm``.
    mating_pins:
        Whether to add press-fit opposite-diagonal alignment pins and
        glue-reservoir pockets on the mid-plane seam face when
        ``one_piece=False`` (automatically disabled when ``one_piece=True``).
        Default ``True``.
    profile:
        Manufacturing tolerance profile. Defaults to active global profile.
    spec:
        Optional explicit :class:`BeltProfileSpec`.
    one_piece:
        Choose between the robust two-piece split design and single-piece print
        convenience. When ``False`` (default), builds one printable symmetric
        half with full-thickness 0.80 mm crisp 90 deg square flanges (print 2x —
        more robust rims against belt side-loads and RC impacts). When ``True``,
        builds a single monolithic support-free pulley (``Z in [0, total_width]``)
        with zero glue, mirror-symmetric ``<= 45 deg`` beveled flanges
        (``flange_radius`` capped to ``tip_radius + min(flange_radial_overhang,
        flange_height)``, 0.80 mm at default spec; thinner rim edge), and short
        upper tooth-valley bridges (~2.7–3.0 mm chord at 4.0 mm pitch).
    """

    _AUTO_PIN_HOLE_MIN_ROOT_R: float = 12.0

    def __init__(
        self,
        teeth: int = 16,
        bore: Literal["axle", "pin_free", "pin_slip"] = "axle",
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pin_holes: bool | None = None,
        mating_pins: bool = True,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        one_piece: bool = False,
    ) -> None:
        if bore not in _VALID_TECHNIC_BORES:
            raise ValueError(
                f"bore must be 'axle', 'pin_free', or 'pin_slip', got {bore!r}"
            )
        self._technic_bore: Literal["axle", "pin_free", "pin_slip"] = bore
        super().__init__(
            teeth=teeth,
            pitch=pitch,
            total_width=total_width,
            bore=None,
            belt_backing_thickness=belt_backing_thickness,
            mating_pins=mating_pins,
            one_piece=one_piece,
            profile=profile,
            spec=spec,
        )
        self.bore = bore

        # Enforce PETG hub wall around Lego Technic axle / pin bore
        min_root_r = 4.35 if bore == "axle" else 4.90
        if self.root_radius < min_root_r:
            raise ValueError(
                f"Pulley {self.teeth}T @ {self.pitch} mm pitch has root radius "
                f"{self.root_radius:.2f} mm (< {min_root_r:.2f} mm minimum for "
                f"{bore!r} bore strength). Increase teeth or pitch."
            )

        if pin_holes is None:
            self.pin_holes = self.root_radius >= self._AUTO_PIN_HOLE_MIN_ROOT_R
        else:
            if pin_holes and self.root_radius < self._AUTO_PIN_HOLE_MIN_ROOT_R:
                raise ValueError(
                    f"pin_holes=True requires root_radius >= "
                    f"{self._AUTO_PIN_HOLE_MIN_ROOT_R:.1f} mm "
                    f"(got {self.root_radius:.2f} mm)"
                )
            self.pin_holes = bool(pin_holes)

    def _bore_outer_radius(self) -> float:
        if self._technic_bore == "axle":
            return 0.5 * (AXLE_HOLE_TIP_TO_TIP + 2.0 * self._profile.slip.radial)
        grade = (
            self._profile.free
            if self._technic_bore == "pin_free"
            else self._profile.slip
        )
        return 0.5 * PIN_HOLE_DIAMETER + grade.radial

    def _pin_inner_wall(self, r_circle: float, r_cut: float) -> float:
        """Exact clearance between a 45-deg pocket and the cross-axle / pin bore."""
        if self._technic_bore != "axle":
            return (r_circle - r_cut) - self._bore_outer_radius()
        tip_r = self._bore_outer_radius()
        half_arm = 0.5 * (
            AXLE_HOLE_ARM_WIDTH
            + 2.0 * self._profile.slip.radial
            + 2.0 * self._profile.slip.slot
        )
        arm_y = math.sqrt(max(0.0, tip_r * tip_r - half_arm * half_arm))
        cx = r_circle / math.sqrt(2.0)
        return math.hypot(cx - half_arm, max(0.0, cx - arm_y)) - r_cut

    def _mating_pin_geometry(self) -> tuple[float, float, float, float, float, float]:
        if self._technic_bore == "axle":
            # Solve for the balanced pin-circle radius where the 45-deg cross-axle
            # inner clearance equals the outer wall to the tooth groove root.
            lo = 0.5 * (
                AXLE_HOLE_ARM_WIDTH
                + 2.0 * self._profile.slip.radial
                + 2.0 * self._profile.slip.slot
            ) * math.sqrt(2.0)
            hi = self.root_radius
            for _ in range(24):
                mid = 0.5 * (lo + hi)
                if self._pin_inner_wall(mid, 0.0) < (self.root_radius - mid):
                    lo = mid
                else:
                    hi = mid
            r_circle = min(8.00, 0.5 * (lo + hi))
            annulus = 2.0 * min(
                self._pin_inner_wall(r_circle, 0.0),
                self.root_radius - r_circle,
            )
        else:
            r_eff = self._bore_outer_radius()
            annulus = self.root_radius - r_eff
            r_circle = min(8.00, 0.5 * (r_eff + self.root_radius))

        avail_half = min(
            self._pin_inner_wall(r_circle, 0.0),
            self.root_radius - r_circle,
        )
        max_pin_for_wall = avail_half - self._profile.press.radial - self._MIN_PIN_WALL
        r_pin = min(1.10, max(0.68, min(0.22 * annulus, max_pin_for_wall)))
        r_pocket = r_pin + self._profile.press.radial
        h_pin = min(1.20, max(0.60, 0.45 * self.spec.half_width))
        d_pocket = min(h_pin + 0.60, self.spec.half_width - 0.60)
        min_pk_wall = min(
            self._pin_inner_wall(r_circle, r_pocket),
            self.root_radius - (r_circle + r_pocket),
            r_circle * math.sqrt(2.0) - r_pin - r_pocket,
        )
        trap_extra = min(0.25, max(0.0, min_pk_wall - self._MIN_PIN_WALL))
        if trap_extra < 0.08:
            trap_extra = 0.0
        return r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra

    def _build_extra_cutters(self, height: float) -> list[Solid]:
        cutters: list[Solid] = []
        if self._technic_bore == "axle":
            axle = TechnicAxleHole(
                depth=height + 2.0 * self._BORE_OVERCUT,
                fit="slip",
                profile=self._profile,
            )
            cutters.append(
                axle.to_cutter().translate((0.0, 0.0, -self._BORE_OVERCUT))
            )
        else:
            pin_fit: Literal["free", "slip"] = (
                "free" if self._technic_bore == "pin_free" else "slip"
            )
            pin = TechnicPinHole.standard(
                depth=height + self._BORE_OVERCUT,
                fit=pin_fit,
                profile=self._profile,
                counterbore_ends="none",
            )
            cutters.append(pin.to_cutter())

        if self.pin_holes:
            pin_cutter = TechnicPinHole.standard(
                depth=height + self._BORE_OVERCUT,
                fit="slip",
                profile=self._profile,
                counterbore_ends="none",
            ).to_cutter()
            for dx, dy in (
                (HOLE_SPACING, 0.0),
                (-HOLE_SPACING, 0.0),
                (0.0, HOLE_SPACING),
                (0.0, -HOLE_SPACING),
            ):
                cutters.append(pin_cutter.translate((dx, dy, 0.0)))

        return cutters

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show default 2-piece 16T & 24T Lego Technic halves alongside an optional 1-piece 16T pulley."""
        profile = kwargs.get("profile")
        p16 = cls(teeth=16, bore="axle", profile=profile)
        p24 = cls(teeth=24, bore="axle", profile=profile)
        p16_1p = cls(teeth=16, bore="axle", profile=profile, one_piece=True)
        b16, t16 = p16.assembled_halves()
        return [
            (p16_1p.solid.translate((-30.0, 0.0, 0.0)), "16T_OnePiece", "steelblue"),
            (b16, "16T_TwoPiece_Bottom", "steelblue"),
            (t16, "16T_TwoPiece_Top", "cornflowerblue"),
            (p24.solid.translate((36.0, 0.0, 0.0)), "24T_TwoPiece_Half", "darkorange"),
        ]
