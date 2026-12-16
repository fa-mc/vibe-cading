# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Parametric RC wheel specifications and category presets.

Defines :class:`WheelSpec` (the tire-side and structural envelope dimensions of
an RC wheel) plus :data:`WHEEL_PRESETS` covering common rim sizes and vehicle
categories (1.9" crawler, 2.2" MT / buggy / crawler, 2.8" MT, and stepped
2.2"/3.0" Short Course Truck).

All length dimensions are in millimetres (mm).
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.rc.wheels.hub_interfaces import HubInterfaceSpec

DEFAULT_PRESET: str = "2.2_mt"


@dataclass(frozen=True)
class WheelSpec:
    """Geometric envelope and tire-bead dimensions for a parametric RC wheel.

    Supports both uniform-diameter wheels (``inner_bead_diameter=None``) and
    stepped dual-diameter wheels such as 2.2"/3.0" Short Course Truck rims.
    All values are nominal millimetres.
    """

    outer_bead_diameter: float = 55.88
    inner_bead_diameter: float | None = None
    width: float = 48.0
    flange_height: float = 2.8
    flange_thickness: float = 2.0
    bead_groove_depth: float = 1.0
    bead_groove_width: float = 2.5
    bead_seat_width: float = 3.5
    drum_step_depth: float = 0.74
    barrel_wall_thickness: float = 3.0
    web_thickness: float = 6.0
    front_projection: float = 19.0
    rear_gusset_size: float = 4.5
    vent_holes: int = 2
    vent_hole_diameter: float = 2.5

    def __post_init__(self) -> None:
        if self.outer_bead_diameter <= 0:
            raise ValueError("outer_bead_diameter must be positive")
        inner_dia = self.resolved_inner_bead_diameter()
        if inner_dia <= 0:
            raise ValueError("inner_bead_diameter must be positive")
        min_width = 2.0 * (
            self.flange_thickness + self.bead_groove_width + self.bead_seat_width
        )
        if self.width <= min_width:
            raise ValueError(
                f"width ({self.width} mm) must exceed both bead ends "
                f"({min_width:.2f} mm)"
            )
        if self.flange_height <= 0 or self.flange_thickness <= 0:
            raise ValueError("flange_height and flange_thickness must be positive")
        if self.bead_groove_depth < 0 or self.bead_groove_width < 0:
            raise ValueError("bead_groove_depth and bead_groove_width must be >= 0")
        if self.bead_seat_width <= 0:
            raise ValueError("bead_seat_width must be positive")
        if self.barrel_wall_thickness <= 0:
            raise ValueError("barrel_wall_thickness must be positive")
        if self.web_thickness <= 0:
            raise ValueError("web_thickness must be positive")
        if self.front_projection <= self.web_thickness + 1.0:
            raise ValueError(
                f"front_projection ({self.front_projection} mm) must exceed "
                f"web_thickness + 1.0 mm ({self.web_thickness + 1.0:.2f} mm)"
            )
        if self.z_back() >= 0.0:
            raise ValueError(
                f"Rear barrel edge z_back ({self.z_back():.2f} mm) must be < 0 "
                f"(width must exceed front_projection)"
            )
        if self.outer_inner_radius() <= 0 or self.inner_inner_radius() <= 0:
            raise ValueError("Barrel inner radius must be positive")
        if self.rear_gusset_size < 0:
            raise ValueError("rear_gusset_size must be >= 0")
        if self.vent_holes < 0:
            raise ValueError("vent_holes must be >= 0")
        if self.vent_holes > 0 and self.vent_hole_diameter <= 0:
            raise ValueError("vent_hole_diameter must be positive when vent_holes > 0")

    def resolved_inner_bead_diameter(self) -> float:
        """Return the inboard bead seat diameter (defaults to outer)."""
        if self.inner_bead_diameter is None:
            return self.outer_bead_diameter
        return self.inner_bead_diameter

    def outer_bead_radius(self) -> float:
        """Outboard nominal bead seat radius (mm)."""
        return self.outer_bead_diameter / 2.0

    def inner_bead_radius(self) -> float:
        """Inboard nominal bead seat radius (mm)."""
        return self.resolved_inner_bead_diameter() / 2.0

    def outer_drum_radius(self) -> float:
        """Outboard barrel drum outer radius (mm)."""
        return self.outer_bead_radius() - self.drum_step_depth

    def inner_drum_radius(self) -> float:
        """Inboard barrel drum outer radius (mm)."""
        return self.inner_bead_radius() - self.drum_step_depth

    def outer_inner_radius(self) -> float:
        """Inner bore radius of the barrel on the outboard (face) side (mm)."""
        return self.outer_drum_radius() - self.barrel_wall_thickness

    def inner_inner_radius(self) -> float:
        """Inner bore radius of the barrel on the inboard (axle) side (mm)."""
        return self.inner_drum_radius() - self.barrel_wall_thickness

    def z_back(self) -> float:
        """Inboard (rear) flange Z coordinate relative to Barrel-Hub plane Z=0."""
        return self.front_projection - self.width

    def z_mid(self) -> float:
        """Axial mid-plane of the barrel (zero-offset reference plane, mm)."""
        return self.front_projection - self.width / 2.0


WHEEL_PRESETS: dict[str, WheelSpec] = {
    "2.2_mt": WheelSpec(
        outer_bead_diameter=55.88,
        width=48.0,
        flange_height=2.8,
        flange_thickness=2.0,
        bead_groove_depth=1.0,
        bead_groove_width=2.5,
        bead_seat_width=3.5,
        drum_step_depth=0.74,
        barrel_wall_thickness=3.0,
        web_thickness=6.0,
        front_projection=19.0,
        rear_gusset_size=4.5,
    ),
    "2.2_buggy_rear": WheelSpec(
        outer_bead_diameter=55.88,
        width=38.0,
        flange_height=2.6,
        flange_thickness=1.8,
        bead_groove_depth=0.9,
        bead_groove_width=2.2,
        bead_seat_width=3.2,
        drum_step_depth=0.70,
        barrel_wall_thickness=2.5,
        web_thickness=5.5,
        front_projection=14.0,
        rear_gusset_size=4.0,
    ),
    "2.2_crawler": WheelSpec(
        outer_bead_diameter=55.88,
        width=35.0,
        flange_height=2.6,
        flange_thickness=1.8,
        bead_groove_depth=0.9,
        bead_groove_width=2.2,
        bead_seat_width=3.2,
        drum_step_depth=0.70,
        barrel_wall_thickness=2.6,
        web_thickness=5.5,
        front_projection=12.5,
        rear_gusset_size=3.5,
    ),
    "1.9_crawler": WheelSpec(
        outer_bead_diameter=48.26,
        width=27.0,
        flange_height=2.4,
        flange_thickness=1.8,
        bead_groove_depth=0.8,
        bead_groove_width=2.0,
        bead_seat_width=2.8,
        drum_step_depth=0.65,
        barrel_wall_thickness=2.4,
        web_thickness=5.2,
        front_projection=8.5,
        rear_gusset_size=3.0,
    ),
    "2.8_mt": WheelSpec(
        outer_bead_diameter=71.12,
        width=52.0,
        flange_height=3.2,
        flange_thickness=2.2,
        bead_groove_depth=1.1,
        bead_groove_width=2.8,
        bead_seat_width=3.8,
        drum_step_depth=0.80,
        barrel_wall_thickness=3.2,
        web_thickness=6.5,
        front_projection=21.0,
        rear_gusset_size=5.0,
    ),
    "2.2_3.0_sct": WheelSpec(
        outer_bead_diameter=55.88,
        inner_bead_diameter=76.20,
        width=42.0,
        flange_height=2.8,
        flange_thickness=2.0,
        bead_groove_depth=1.0,
        bead_groove_width=2.5,
        bead_seat_width=3.5,
        drum_step_depth=0.74,
        barrel_wall_thickness=2.8,
        web_thickness=6.0,
        front_projection=16.0,
        rear_gusset_size=4.0,
    ),
}

_WHEEL_SPEC_FIELDS: frozenset[str] = frozenset(f.name for f in fields(WheelSpec))


def resolve_wheel_spec(
    preset: str = DEFAULT_PRESET,
    spec: WheelSpec | None = None,
    overrides: dict[str, Any] | None = None,
) -> WheelSpec:
    """Resolve a ``preset`` name or explicit ``WheelSpec`` plus field overrides.

    Raises ``ValueError`` if both an explicit ``spec`` and a non-default
    ``preset`` are passed, or if ``preset`` is unknown. Raises ``TypeError`` if
    ``overrides`` contains any key that is not a :class:`WheelSpec` field.
    """
    if spec is not None:
        if preset != DEFAULT_PRESET:
            raise ValueError(
                f"Pass either 'spec' or a non-default 'preset' (got preset={preset!r})"
            )
        base = spec
    else:
        if preset not in WHEEL_PRESETS:
            raise ValueError(
                f"Unknown wheel preset {preset!r}. "
                f"Available: {sorted(WHEEL_PRESETS.keys())}"
            )
        base = WHEEL_PRESETS[preset]

    if not overrides:
        return base

    unknown = sorted(set(overrides.keys()) - _WHEEL_SPEC_FIELDS)
    if unknown:
        raise TypeError(
            f"Unknown WheelSpec override parameter(s): {unknown}. "
            f"Valid fields: {sorted(_WHEEL_SPEC_FIELDS)}"
        )
    return replace(base, **overrides)


def validate_spec_with_hub(spec: WheelSpec, hub_interface: HubInterfaceSpec) -> None:
    """Validate cross-contract geometric compatibility between rim and hub.

    Ensures the barrel's inner bore clears the hub interface's central boss
    ring and that the barrel's structural web retains at least 2.0 mm of solid
    ceiling above the rear torque-interlock pocket.
    """
    min_inner_r = hub_interface.min_boss_radius + 1.0
    if spec.outer_inner_radius() <= min_inner_r:
        raise ValueError(
            f"Wheel inner radius ({spec.outer_inner_radius():.2f} mm) is too small "
            f"for hub interface {hub_interface.name!r} "
            f"(requires > {min_inner_r:.2f} mm)"
        )
    min_web = hub_interface.interlock_depth + 2.0
    if spec.web_thickness < min_web:
        raise ValueError(
            f"web_thickness ({spec.web_thickness:.2f} mm) is too thin for hub "
            f"interface {hub_interface.name!r} interlock_depth "
            f"({hub_interface.interlock_depth:.2f} mm; requires >= {min_web:.2f} mm)"
        )
