# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.holes import ClearanceHole
from vibe_cading.mechanical.screws import MetricMachineScrew
from vibe_cading.print_settings import (
    FitGrade,
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)


class MotorMountPlate:
    def __init__(
        self,
        gearbox_screw_size: str = "M2.5",
        motor_screw_size: str = "M3",
        motor_hole_dist: float = 17.0,
        motor_boss_clearance_diameter: float = 9.0,
        material: ProfileSpec = "PLA",
    ) -> None:
        self.gearbox_screw_size = gearbox_screw_size
        self.motor_screw_size = motor_screw_size
        self.motor_hole_dist = motor_hole_dist
        self.motor_boss_clearance_diameter = motor_boss_clearance_diameter

        self.material = material
        self.profile = resolve_profile(self.material)

        self.width = 24.0
        self.height = 24.0
        self.thickness = 4.12

        # Outer box mounting holes to attach the plate to the gearbox
        self.corner_hole_dist = 9.55 * 2

        self.corner_hole_centers = [
            (self.corner_hole_dist / 2, self.corner_hole_dist / 2),
            (self.corner_hole_dist / 2, -self.corner_hole_dist / 2),
            (-self.corner_hole_dist / 2, self.corner_hole_dist / 2),
            (-self.corner_hole_dist / 2, -self.corner_hole_dist / 2),
        ]

        self._solid: Solid = self._build()

    @property
    def solid(self) -> Solid:
        """The motor mount plate solid. Z=0 is the motor-mating bottom face."""
        return self._solid

    def _build(self) -> Solid:
        bd = require_build123d("MotorMountPlate")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # 1. Base plate on XY plane extruded along +Z
        plate = Solid.from_native(
            bd.Box(self.width, self.height, self.thickness, align=align_min)
        )

        # 2. Corner holes (Mounts plate down to gear box)
        # Flathead screws facing down, flat on the top surface
        gb_screw = MetricMachineScrew.from_size(
            size=self.gearbox_screw_size,
            length=self.thickness + 2.0,
            head_type="flat",
            drive_type="hex",
        )
        gb_cutter = gb_screw.to_cutter(profile=self.profile, fit="clearance")

        for pt in self.corner_hole_centers:
            # Shift cutting tool to the top face (Z = thickness)
            cutter_shifted = gb_cutter.translate((pt[0], pt[1], self.thickness))
            plate = plate.cut(cutter_shifted)

        # 3. Motor mounting holes (Mounts motor to the plate)
        # Flathead screws facing UP, flat on the bottom surface
        motor_screw = MetricMachineScrew.from_size(
            size=self.motor_screw_size,
            length=self.thickness + 2.0,
            head_type="flat",
            drive_type="hex",
        )
        motor_cutter = (
            motor_screw.to_cutter(profile=self.profile, fit="clearance")
            .rotate("X", 180.0)
        )

        motor_pts = [
            (self.motor_hole_dist / 2, 0.0),
            (-self.motor_hole_dist / 2, 0.0),
        ]

        for pt in motor_pts:
            # Bottom face is at Z = 0
            cutter_shifted = motor_cutter.translate((pt[0], pt[1], 0.0))
            plate = plate.cut(cutter_shifted)

        # 4. Central bore hole for the motor front boss
        # Zero-clearance profile: the legacy STEP reference baked in the bore
        # diameter, so we must avoid the default ``free.radial`` inflation.
        prof = ToleranceProfile(
            name="legacy",
            process="other",
            free=FitGrade(radial=0.0, axial=0.0),
            slip=FitGrade(radial=0.0, axial=0.0),
            press=FitGrade(radial=0.0, axial=0.0),
        )
        boss_hole = ClearanceHole(self.motor_boss_clearance_diameter, self.thickness, prof)
        # Position at top surface Z=thickness, going down
        # ClearanceHole bakes its own through-hole overcut (100 mm) per class.
        cutter = boss_hole.to_cutter().translate((0.0, 0.0, self.thickness))
        plate = plate.cut(cutter)

        return plate
