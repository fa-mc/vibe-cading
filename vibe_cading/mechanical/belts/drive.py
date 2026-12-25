# SPDX-License-Identifier: Apache-2.0

"""Generic two-pulley timing belt drive assembly helper."""

from __future__ import annotations

from dataclasses import dataclass, field

from vibe_cading.geometry import Assembly, Solid
from vibe_cading.mechanical.gears.bore import Bore
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

from .belt import TimingBelt, _PulleyLike, belt_for_pulleys
from .pulley import TimingPulley
from .spec import BeltProfileSpec, DriveLayout, solve_two_pulley_drive

_API_RELATIONS = {
    "TimingBeltDrive": {
        "related_classes": ["TechnicBeltDrive"],
        "mating_plane": (
            "Pulley A at (0, 0, 0), Pulley B at (center_distance_mm, 0, 0), "
            "Z in [0, total_width]"
        ),
    },
}


@dataclass
class TimingBeltDrive:
    """Complete two-pulley timing belt drive (pulleys + printable & installed belt)."""

    layout: DriveLayout
    pulley_a: TimingPulley
    pulley_b: TimingPulley
    printable_belt: TimingBelt
    _installed_belt_solid: Solid | None = None
    _solid: Solid | None = field(default=None, init=False, repr=False, compare=False)

    @property
    def installed_belt_solid(self) -> Solid:
        """Deformed belt solid wrapped around both pulleys for assembly inspection."""
        if self._installed_belt_solid is None:
            self._installed_belt_solid = TimingBelt.build_installed_solid(self.layout)
        return self._installed_belt_solid

    @property
    def solid(self) -> Solid:
        """Assembled preview compound including phase-aligned pulleys and deformed installed belt.

        For printing, export ``self.pulley_a``, ``self.pulley_b``, and
        ``self.printable_belt`` individually rather than this assembled compound.
        """
        if self._solid is None:
            self._solid = self.to_assembly().solid
        return self._solid

    @classmethod
    def create(
        cls,
        teeth_a: int = 16,
        teeth_b: int = 24,
        center_distance_mm: float = 48.0,
        bore_a: float | Bore | None = 5.0,
        bore_b: float | Bore | None = 5.0,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        mating_pins: bool = True,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        one_piece: bool = False,
    ) -> TimingBeltDrive:
        """Create a matched two-pulley drive from tooth counts and center distance (mm).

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
        pulley_a = TimingPulley(
            teeth=teeth_a,
            bore=bore_a,
            mating_pins=mating_pins,
            one_piece=one_piece,
            profile=profile,
            spec=resolved_spec,
        )
        pulley_b = TimingPulley(
            teeth=teeth_b,
            bore=bore_b,
            mating_pins=mating_pins,
            one_piece=one_piece,
            profile=profile,
            spec=resolved_spec,
        )
        layout = solve_two_pulley_drive(
            teeth_a=teeth_a,
            teeth_b=teeth_b,
            center_distance_mm=center_distance_mm,
            spec=resolved_spec,
            pretension=pretension,
            flange_radius_a=pulley_a.flange_radius,
            flange_radius_b=pulley_b.flange_radius,
        )
        printable_belt = TimingBelt(
            teeth=layout.belt_teeth,
            pretension=pretension,
            printed_pitch_length=layout.printed_pitch_length_mm,
            spec=resolved_spec,
            layout=layout,
        )
        return cls(
            layout=layout,
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            printable_belt=printable_belt,
        )

    @staticmethod
    def _validate_symmetric_pulleys(
        pulley_a: object,
        pulley_b: object,
        *,
        belt_helper: str = "belt_for_pulleys",
    ) -> None:
        """Ensure both inputs satisfy the timing pulley drive contract."""
        for label, pulley in (("pulley_a", pulley_a), ("pulley_b", pulley_b)):
            is_one_piece = bool(getattr(pulley, "one_piece", False))
            has_contract = (
                isinstance(pulley, _PulleyLike)
                and hasattr(pulley, "assembled_solid")
                and (is_one_piece or hasattr(pulley, "assembled_halves"))
            )
            if not has_contract:
                raise TypeError(
                    f"{label} must be a TimingPulley exposing "
                    "'.teeth', '.spec', and '.assembled_solid()' "
                    "(plus '.assembled_halves()' when two-piece); "
                    f"use {belt_helper}() for custom half-pulley parts."
                )

    @classmethod
    def from_pulleys(
        cls,
        pulley_a: TimingPulley,
        pulley_b: TimingPulley,
        center_distance_mm: float,
        pretension: float = 0.01,
    ) -> TimingBeltDrive:
        """Assemble two pre-configured pulleys at ``center_distance_mm`` with a matched belt."""
        cls._validate_symmetric_pulleys(pulley_a, pulley_b, belt_helper="belt_for_pulleys")
        printable_belt = belt_for_pulleys(
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            center_distance_mm=center_distance_mm,
            pretension=pretension,
        )
        assert printable_belt.layout is not None
        return cls(
            layout=printable_belt.layout,
            pulley_a=pulley_a,
            pulley_b=pulley_b,
            printable_belt=printable_belt,
        )

    def positioned_pulley_a_halves(self) -> tuple[Solid, Solid]:
        """Pulley A halves centered at ``(0, 0, 0)``, phase-aligned with groove at ``theta = pi``."""
        bot, top = self.pulley_a.assembled_halves()
        if self.layout.teeth_a % 2 != 0:
            ang = 180.0 / self.layout.teeth_a
            bot = bot.rotate("Z", ang)
            top = top.rotate("Z", ang)
        return bot, top

    def positioned_pulley_b_halves(self) -> tuple[Solid, Solid]:
        """Pulley B halves centered at ``(C, 0, 0)``, phase-aligned with belt at ``theta = 0``."""
        bot, top = self.pulley_b.assembled_halves()
        if self.layout.belt_teeth % 2 != 0:
            ang = 180.0 / self.layout.teeth_b
            bot = bot.rotate("Z", ang)
            top = top.rotate("Z", ang)
        c = self.layout.center_distance_mm
        return bot.translate((c, 0.0, 0.0)), top.translate((c, 0.0, 0.0))

    def positioned_pulley_a(self) -> Solid:
        """Combined Pulley A solid for interference and kinematic checks."""
        solid = self.pulley_a.assembled_solid()
        if self.layout.teeth_a % 2 != 0:
            solid = solid.rotate("Z", 180.0 / self.layout.teeth_a)
        return solid

    def positioned_pulley_b(self) -> Solid:
        """Combined Pulley B solid for interference and kinematic checks."""
        solid = self.pulley_b.assembled_solid()
        if self.layout.belt_teeth % 2 != 0:
            solid = solid.rotate("Z", 180.0 / self.layout.teeth_b)
        return solid.translate((self.layout.center_distance_mm, 0.0, 0.0))

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` with phase-aligned pulleys and installed belt."""
        asm = Assembly(name=type(self).__name__)
        if getattr(self.pulley_a, "one_piece", False):
            asm.add(
                self.positioned_pulley_a(),
                name=f"PulleyA_{self.layout.teeth_a}T_OnePiece",
                color="steelblue",
                explosion_vector=(-1.0, 0.0, 0.0),
                material_role="structural",
            )
        else:
            a_bot, a_top = self.positioned_pulley_a_halves()
            asm.add(
                a_bot,
                name=f"PulleyA_{self.layout.teeth_a}T_BottomHalf",
                color="steelblue",
                explosion_vector=(0.0, 0.0, -1.0),
                material_role="structural",
            )
            asm.add(
                a_top,
                name=f"PulleyA_{self.layout.teeth_a}T_TopHalf",
                color="cornflowerblue",
                explosion_vector=(0.0, 0.0, 1.0),
                material_role="structural",
            )

        if getattr(self.pulley_b, "one_piece", False):
            asm.add(
                self.positioned_pulley_b(),
                name=f"PulleyB_{self.layout.teeth_b}T_OnePiece",
                color="darkorange",
                explosion_vector=(1.0, 0.0, 0.0),
                material_role="structural",
            )
        else:
            b_bot, b_top = self.positioned_pulley_b_halves()
            asm.add(
                b_bot,
                name=f"PulleyB_{self.layout.teeth_b}T_BottomHalf",
                color="darkorange",
                explosion_vector=(0.0, 0.0, -1.0),
                material_role="structural",
            )
            asm.add(
                b_top,
                name=f"PulleyB_{self.layout.teeth_b}T_TopHalf",
                color="goldenrod",
                explosion_vector=(0.0, 0.0, 1.0),
                material_role="structural",
            )

        asm.add(
            self.installed_belt_solid,
            name=f"Belt_{self.layout.belt_teeth}T_Installed",
            color="dimgray",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="flexible",
            material_hint="TPU",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return viewer/inspection pieces with phase-aligned pulleys and installed belt."""
        return self.to_assembly().assembly_pieces()

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a 16T:24T drive at 48 mm center distance."""
        drive = cls.create(
            teeth_a=16,
            teeth_b=24,
            center_distance_mm=48.0,
            profile=kwargs.get("profile"),
        )
        return drive.assembly_pieces()
