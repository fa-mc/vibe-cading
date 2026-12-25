# SPDX-License-Identifier: Apache-2.0

"""Lego Technic stud-grid two-pulley belt drive wrapper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from vibe_cading.lego.constants import STUD_PITCH
from vibe_cading.mechanical.belts.drive import TimingBeltDrive
from vibe_cading.mechanical.belts.pulley import TimingPulley
from vibe_cading.mechanical.belts.spec import BeltProfileSpec
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

from .belt import technic_belt_for_pulleys
from .pulley import TechnicTimingPulley

_VALUE_DOC = {
    "TechnicBeltDrive.bore_a": {
        "axle": "Lego Technic cross-axle hole (slip fit, drives torque)",
        "pin_free": "Free-spinning Technic pin bore for idler pulleys",
        "pin_slip": "Snug Technic pin bore (slip fit)",
    },
    "TechnicBeltDrive.bore_b": {
        "axle": "Lego Technic cross-axle hole (slip fit, drives torque)",
        "pin_free": "Free-spinning Technic pin bore for idler pulleys",
        "pin_slip": "Snug Technic pin bore (slip fit)",
    },
}

_API_RELATIONS = {
    "TechnicBeltDrive": {
        "assembly_members": ["TechnicTimingPulley", "TechnicTimingBelt"],
        "related_classes": ["TimingBeltDrive", "TechnicDiffTimingPulley"],
        "mating_plane": (
            "Pulley A at (0, 0, 0), Pulley B at (stud_distance * 8 mm, 0, 0), "
            "Z in [0, total_width]"
        ),
    },
}


@dataclass
class TechnicBeltDrive(TimingBeltDrive):
    """Two-pulley Lego Technic timed belt drive spaced on the 8 mm stud grid."""

    @classmethod
    def create(
        cls,
        teeth_a: int = 16,
        teeth_b: int = 24,
        stud_distance: float = 6.0,
        bore_a: Literal["axle", "pin_free", "pin_slip"] = "axle",
        bore_b: Literal["axle", "pin_free", "pin_slip"] = "axle",
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        mating_pins: bool = True,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        one_piece: bool = False,
    ) -> TechnicBeltDrive:
        """Create a matched two-pulley Lego Technic drive spaced by ``stud_distance`` studs.

        Defaults to ``one_piece=False`` (two-half pulleys with robust full-thickness
        square flange rims); pass ``one_piece=True`` for single-piece beveled-flange
        pulleys with zero glue/assembly.
        """
        resolved_spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        pulley_a = TechnicTimingPulley(
            teeth=teeth_a,
            bore=bore_a,
            mating_pins=mating_pins,
            one_piece=one_piece,
            profile=profile,
            spec=resolved_spec,
        )
        pulley_b = TechnicTimingPulley(
            teeth=teeth_b,
            bore=bore_b,
            mating_pins=mating_pins,
            one_piece=one_piece,
            profile=profile,
            spec=resolved_spec,
        )
        return cls.from_pulleys(
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            stud_distance=stud_distance,
            pretension=pretension,
        )

    @classmethod
    def from_pulleys(
        cls,
        pulley_a: TimingPulley,
        pulley_b: TimingPulley,
        stud_distance: float,
        pretension: float = 0.01,
    ) -> TechnicBeltDrive:
        """Assemble two pre-configured pulleys spaced by ``stud_distance`` studs."""
        if stud_distance <= 0.0:
            raise ValueError(f"stud_distance must be > 0, got {stud_distance}")
        cls._validate_symmetric_pulleys(
            pulley_a,
            pulley_b,
            belt_helper="technic_belt_for_pulleys",
        )
        printable_belt = technic_belt_for_pulleys(
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            stud_distance=stud_distance,
            pretension=pretension,
        )
        assert printable_belt.layout is not None
        return cls(
            layout=printable_belt.layout,
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            printable_belt=printable_belt,
        )

    @property
    def stud_distance(self) -> float:
        """Center-to-center distance in Lego Technic studs."""
        return self.layout.center_distance_mm / STUD_PITCH

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a 16T:24T Lego Technic drive at 6 studs (48 mm)."""
        drive = cls.create(
            teeth_a=16,
            teeth_b=24,
            stud_distance=6.0,
            profile=kwargs.get("profile"),
        )
        return drive.assembly_pieces()
