# SPDX-License-Identifier: Apache-2.0

"""Parametric Tamiya / Mabuchi RK-370 motor bracket for Lego Technic 42124.

Architecture & Datums
---------------------
- Print-bed datum: ``Z = 0`` is the flat back face of the 1-stud-thick
  (7.8 mm) 3x3 stud plate (23.8 x 23.8 mm).  No supports are needed.
- Motor axis: ``+Z``, centred at ``(X = 0, Y = 0)``.  The plate lies in the
  motor's circular cross-section plane (coplanar with the rear end face).
- External vertical Lego Technic beams abut the left (``X = -12.0 mm``) and
  right (``X = +12.0 mm``) side faces of the 3x3 plate.  Standard Technic
  pin holes (``TechnicPinHole.standard(..., counterbore_ends="entry")``) enter
  inward along ``±X`` from both side faces on the 8 mm stud grid.
- Top (``+Y``) and bottom (``-Y``) curved cradle jaws protrude along ``+Z``
  from the front face of the plate (``Z = 7.8 mm``), staying strictly within
  the 3-stud width (``X ∈ [-11.9, +11.9 mm]``) so side beams, motor cooling
  vents, and solder joints on the motor can remain completely unobstructed.
- A recessed zip-tie channel with a 45° self-supporting upper retention lip
  wraps the top and bottom jaws for adjustable, vibration-proof clamping.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import (
    BEAM_END_RADIUS,
    BEAM_THICKNESS,
    BLOCK_PLAY,
    LEAD_IN,
    STUD_PITCH,
)
from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

# Tamiya 54919 / Mabuchi RK-370 Torque-Tuned motor nominal body dimensions (mm)
RK370_DIAMETER: float = 24.4
RK370_LENGTH: float = 30.8

# Minimum jaw-layout margins (mm)
_ZIP_TIE_RIM_TOP: float = 1.6
_ZIP_TIE_ROOT_MIN: float = 1.4
_MIN_GROOVE_WALL: float = 1.35


class Motor370Bracket:
    """Lego Technic 3x3 stud motor bracket with top/bottom zip-tie cradle.

    Parameters
    ----------
    motor_diameter:
        Nominal outer diameter of the cylindrical motor can (mm).
        Defaults to ``24.4`` (Tamiya 54919 / Mabuchi RK-370 Torque-Tuned).
    jaw_length:
        Forward protrusion of the top & bottom clamping jaws along ``+Z``
        past the 1-stud base plate (mm).  Default ``8.0`` (1 stud).
    jaw_wall:
        Radial wall thickness of the clamping jaws outside the front opening
        bore (mm).  Default ``3.0`` (leaves ``>= 1.55 mm`` radial wall at the
        zip-tie groove floor across shipped profiles even with tapered relief).
    base_radial_relief:
        Extra radial clearance added to the motor bore at the base
        (``Z = 7.8 mm``), tapering linearly down to ``0`` at the front
        opening (``Z = 7.8 + jaw_length``) so the rigid base is looser than
        free fit while the flexible jaw tips grip at slip fit (mm).
        Default ``0.35``.
    zip_tie_width:
        Flat seat width of the recessed zip-tie channel (mm).  Default ``3.6``
        (with the 45° upper ramp, mouth width is ``4.6 mm``, fitting 2.5 mm,
        3.6 mm, and standard 4.8 mm zip-ties).
    zip_tie_depth:
        Radial depth of the recessed zip-tie channel (mm).  Default ``1.0``.
    holes_per_side:
        Number of Lego Technic pin holes on each side face (``2`` at
        ``Y = ±8 mm`` for maximum hollow wire clearance and pitching stiffness,
        or ``3`` at ``Y = -8, 0, +8 mm``).  Default ``2``.
    pin_fit:
        Fit grade forwarded to :class:`TechnicPinHole`.  Default ``"slip"``.
    profile:
        Manufacturing tolerance profile (name, :class:`ToleranceProfile`, or
        ``None`` to use the active environment/user default).
    """

    def __init__(
        self,
        motor_diameter: float = RK370_DIAMETER,
        jaw_length: float = STUD_PITCH,
        jaw_wall: float = 3.0,
        base_radial_relief: float = 0.35,
        zip_tie_width: float = 3.6,
        zip_tie_depth: float = 1.0,
        holes_per_side: int = 2,
        pin_fit: str = "slip",
        profile: ProfileSpec = None,
    ) -> None:
        if motor_diameter <= 0:
            raise ValueError(f"motor_diameter must be > 0, got {motor_diameter}")
        if base_radial_relief < 0.0:
            raise ValueError(
                f"base_radial_relief must be >= 0, got {base_radial_relief}"
            )
        if zip_tie_width <= 0.0:
            raise ValueError(f"zip_tie_width must be > 0, got {zip_tie_width}")
        if zip_tie_depth <= 0.0:
            raise ValueError(f"zip_tie_depth must be > 0, got {zip_tie_depth}")
        if holes_per_side not in (2, 3):
            raise ValueError(f"holes_per_side must be 2 or 3, got {holes_per_side}")
        if pin_fit not in ("free", "slip", "press"):
            raise ValueError(
                f"pin_fit must be 'free', 'slip', or 'press', got {pin_fit!r}"
            )

        min_jaw_length = (
            _ZIP_TIE_ROOT_MIN + zip_tie_width + zip_tie_depth + _ZIP_TIE_RIM_TOP
        )
        if jaw_length < min_jaw_length - 1e-9:
            raise ValueError(
                f"jaw_length must be >= {min_jaw_length:.2f} mm to fit the "
                f"zip-tie groove and rims (got {jaw_length:.2f} mm)"
            )

        self.motor_diameter = motor_diameter
        self.jaw_length = jaw_length
        self.jaw_wall = jaw_wall
        self.base_radial_relief = base_radial_relief
        self.zip_tie_width = zip_tie_width
        self.zip_tie_depth = zip_tie_depth
        self.holes_per_side = holes_per_side
        self.pin_fit = pin_fit
        self.profile = resolve_profile(profile)

        # Canonical Lego 3x3x1 stud envelope
        self.plate_size: float = 3.0 * STUD_PITCH - BLOCK_PLAY  # 23.8 mm
        self.plate_thickness: float = BEAM_THICKNESS            # 7.8 mm
        self.half_plate: float = self.plate_size / 2.0          # 11.9 mm

        # Tapered profile-driven motor bore:
        # - Front opening (Z = t + jaw_length): slip fit so flexible jaw tips
        #   grip the motor snugly without rattling.
        # - Base (Z = t): looser than free fit (max(free, slip) + relief) so
        #   the rigid root clears the motor rear rim/label/solder easily.
        self.bore_radius_open: float = (
            self.motor_diameter / 2.0 + self.profile.slip.radial
        )
        self.bore_radius_base: float = (
            self.motor_diameter / 2.0
            + max(self.profile.free.radial, self.profile.slip.radial)
            + self.base_radial_relief
        )
        self.bore_radius: float = self.bore_radius_open
        self.outer_jaw_radius: float = self.bore_radius_open + self.jaw_wall

        # Profile-aware minimum groove floor wall check
        min_groove_wall = (
            (self.outer_jaw_radius - self.zip_tie_depth) - self.bore_radius_base
        )
        if min_groove_wall < _MIN_GROOVE_WALL - 1e-9:
            raise ValueError(
                f"Minimum jaw wall under zip-tie groove must be >= "
                f"{_MIN_GROOVE_WALL:.2f} mm for FDM strength "
                f"(got {min_groove_wall:.2f} mm under profile {self.profile.name!r})"
            )

        # Ensure the 45° outer corbel flare starts strictly at or above the
        # rounded bottom-corner tangent height (Z = plate_thickness / 2 = 3.9 mm)
        # so the corbel never overhangs the curved bottom corner.
        flare_span = max(0.0, self.outer_jaw_radius - self.half_plate)
        flare_dz = math.ceil(flare_span / 0.2) * 0.2 if flare_span > 0.0 else 0.0
        self._z_flare: float = round(self.plate_thickness - flare_dz, 3)
        if self._z_flare < self.plate_thickness / 2.0 - 1e-9:
            raise ValueError(
                f"outer_jaw_radius ({self.outer_jaw_radius:.2f} mm) requires "
                f"45° flare starting at Z={self._z_flare:.2f} mm, below the "
                f"rounded bottom-corner midline Z={self.plate_thickness / 2.0:.2f} mm; "
                f"reduce motor_diameter or jaw_wall."
            )

        # Pin insertion depth: real 2L Technic pin is 16.0 mm total (8.0 mm per
        # side from the X = ±12.0 mm seam -> reaches |X| = 4.0 mm).  8.1 mm
        # from X = ±11.9 mm stops at |X| = 3.8 mm (0.2 mm axial clearance)
        # while keeping >= 1.5 mm diagonal solid wall to the central Ø9.6 mm cutout.
        self.pin_depth: float = 8.1

        self._solid: Solid = self._build()

    @property
    def solid(self) -> Solid:
        """Finished bracket solid in print-bed orientation (Z = 0 flat back)."""
        return self._solid

    def _build_base_plate(self) -> Solid:
        """Build the 3x3x1 stud hollow plate with side Technic pin holes."""
        bd = require_build123d("Motor370Bracket._build_base_plate")

        hp = self.half_plate
        t = self.plate_thickness

        # 1. Outer 3x3 square profile (23.8 x 23.8 mm) with subtle corner fillets
        outer_face = bd.fillet(
            bd.Rectangle(self.plate_size, self.plate_size).vertices(),
            radius=0.6,
        )

        # 2. Hollow center cutout for motor rear bearing boss (Ø6.15 mm),
        #    solder tabs, and exiting wires.  Sized to keep >= 1.4 mm solid
        #    PETG/TPU wall around every side Technic pin bore & counterbore:
        #    - Central Ø9.6 mm bore clears the rear bearing boss & center wires
        #    - For 2 holes/side (Y = ±8 mm), add a 19.0 x 7.0 mm horizontal
        #      slot (Y ∈ [-3.5, +3.5 mm]) leaving >= 1.4 mm wall to counterbores.
        #    - For 3 holes/side (Y = -8, 0, +8 mm), use a 4.8 x 18.6 mm vertical
        #      slot (|X| <= 2.4 mm -> 1.4 mm solid backstop behind |X| = 3.8 mm).
        if self.holes_per_side == 2:
            horiz_w = self.plate_size - 2.0 * 2.4  # 19.0 mm (2.4 mm side rim)
            horiz_h = 7.0                          # Y ∈ [-3.5, +3.5]
            cutout = bd.Circle(4.8) + bd.Rectangle(horiz_w, horiz_h)
            cutout = bd.fillet(cutout.vertices(), radius=1.2)
        else:
            vert_w = 4.8                           # X ∈ [-2.4, +2.4]
            vert_h = self.plate_size - 2.0 * 2.6   # 18.6 mm
            cutout = bd.fillet(bd.Rectangle(vert_w, vert_h).vertices(), radius=1.0)

        plate_sketch = outer_face - cutout
        plate_bd = bd.extrude(plate_sketch, amount=t)

        # 3. Lego Technic-style rounded bottom corners (R = 3.9 mm concentric
        #    with the Y = ±8 mm pin holes) with a short tangent 58° lower
        #    chamfer down to Z = 0 (only 0.59 mm / ~3 layers tall, 0.32 mm
        #    step per 0.2 mm layer -> support-free on Bambu P1S while sweeping
        #    85% of the true R = 3.9 mm semicircle cleanly around the
        #    Ø6.2 mm counterbores).
        yc = STUD_PITCH
        zc = t / 2.0
        r_end = BEAM_END_RADIUS  # 3.9 mm (= hp - yc = zc)
        tan_angle = math.radians(58.0)
        y_tan = yc + r_end * math.cos(tan_angle)
        z_tan = zc - r_end * math.sin(tan_angle)
        y_bed = y_tan - z_tan * math.tan(tan_angle)
        mid_angle = tan_angle / 2.0
        y_mid = yc + r_end * math.cos(mid_angle)
        z_mid = zc - r_end * math.sin(mid_angle)

        def _bottom_corner_cutter(sign: float) -> Solid:
            with bd.BuildSketch(bd.Plane.YZ) as sk:
                with bd.BuildLine():
                    bd.Line((sign * y_bed, 0.0), (sign * y_tan, z_tan))
                    bd.ThreePointArc(
                        (sign * y_tan, z_tan),
                        (sign * y_mid, z_mid),
                        (sign * hp, zc),
                    )
                    bd.Line((sign * hp, zc), (sign * (hp + 2.0), zc))
                    bd.Line((sign * (hp + 2.0), zc), (sign * (hp + 2.0), -1.0))
                    bd.Line((sign * (hp + 2.0), -1.0), (sign * (y_bed - 1.0), -1.0))
                    bd.Line((sign * (y_bed - 1.0), -1.0), (sign * y_bed, 0.0))
                bd.make_face()
            return Solid.from_native(
                bd.extrude(sk.sketch, amount=hp + 2.0, both=True)
            )

        plate = Solid.from_native(plate_bd)
        plate = plate.cut(_bottom_corner_cutter(+1.0))
        plate = plate.cut(_bottom_corner_cutter(-1.0))

        # Subtle bottom elephant's-foot chamfer (0.2 mm x 45°) on the straight
        # X = ±half_plate bed edges (Y = ±y_bed already have the 58° chamfer).
        plate_bd = bd.Solid(plate.to_ocp())
        bottom_x_edges = [
            e
            for e in plate_bd.edges()
            if abs(e.bounding_box().min.Z) < 0.05
            and abs(e.bounding_box().max.Z) < 0.05
            and abs(abs(e.center().X) - hp) < 0.5
        ]
        if bottom_x_edges:
            plate_bd = plate_bd.chamfer(0.2, None, bottom_x_edges)

        plate = Solid.from_native(plate_bd)

        # 4. Side Technic pin holes entering along ±X from X = ±half_plate
        hole_cutter = TechnicPinHole.standard(
            depth=self.pin_depth,
            fit=self.pin_fit,
            profile=self.profile,
            counterbore_ends="entry",
        ).to_cutter()

        left_cutter_base = hole_cutter.rotate("Y", 90.0)    # +Z -> +X
        right_cutter_base = hole_cutter.rotate("Y", -90.0)  # +Z -> -X

        y_positions = (
            (-STUD_PITCH, STUD_PITCH)
            if self.holes_per_side == 2
            else (-STUD_PITCH, 0.0, STUD_PITCH)
        )
        z_mid = t / 2.0

        for y_pos in y_positions:
            plate = plate.cut(left_cutter_base.translate((-hp, y_pos, z_mid)))
            plate = plate.cut(right_cutter_base.translate((hp, y_pos, z_mid)))

        # 5. Standard Lego LEAD_IN (0.3 mm) chamfer on outer counterbore rims
        cb_r = TechnicPinHole.DEFAULT_CB_DIAMETER / 2.0
        plate_bd = bd.Solid(plate.to_ocp())
        cb_edges = [
            e
            for e in plate_bd.edges()
            if e.geom_type == bd.GeomType.CIRCLE
            and abs(e.radius - cb_r) < 0.05
            and abs(abs(e.arc_center.X) - hp) < 0.05
        ]
        expected_cb = 2 * len(y_positions)
        assert len(cb_edges) == expected_cb, (
            f"Expected {expected_cb} side counterbore rims, got {len(cb_edges)}"
        )
        plate = Solid.from_native(plate_bd.chamfer(LEAD_IN, None, cb_edges))

        return plate

    def _build_jaws(self) -> Solid:
        """Build top and bottom curved cradle jaws with 45° flare & zip-tie groove."""
        bd = require_build123d("Motor370Bracket._build_jaws")

        hp = self.half_plate
        t = self.plate_thickness
        r_open = self.bore_radius_open
        r_base = self.bore_radius_base
        r_out = self.outer_jaw_radius
        z_top = t + self.jaw_length

        # Compute max jaw half-angle from ±Y so outer corners stay strictly
        # inside X ∈ [-half_plate, +half_plate] (never colliding with side beams).
        max_sin = min(0.98, (hp - 0.05) / r_out)
        half_angle_deg = min(50.0, math.degrees(math.asin(max_sin)))
        half_angle_rad = math.radians(half_angle_deg)

        # 1. Build 2D top & bottom solid sector profiles for the 45° outer
        #    transition flare (Z ∈ [z_flare, t]) and the clamping jaws
        #    (Z ∈ [t, z_top]).  The inner bore is initially sized to r_open
        #    and then widened linearly toward the base (r_base at Z = t) by
        #    the revolved tapered bore cutter below.
        r_big = r_out + 5.0
        sx = r_big * math.sin(half_angle_rad)
        sy = r_big * math.cos(half_angle_rad)

        top_wedge = bd.Polygon(
            [(0.0, 0.0), (-sx, sy), (-sx, r_big), (sx, r_big), (sx, sy)],
            align=None,
        )
        bot_wedge = bd.Polygon(
            [(0.0, 0.0), (-sx, -sy), (-sx, -r_big), (sx, -r_big), (sx, -sy)],
            align=None,
        )

        outer_disk = bd.Circle(r_out)
        annulus = outer_disk - bd.Circle(r_open)
        width_clip = bd.Rectangle(self.plate_size, 2.0 * r_big)

        top_jaw_2d = (annulus & top_wedge) & width_clip
        bot_jaw_2d = (annulus & bot_wedge) & width_clip

        # Soften outer longitudinal corners (R = 0.8 mm) so the zip-tie wraps
        # without sharp edge stress.
        for jaw_2d_name, jaw_2d in (("top", top_jaw_2d), ("bot", bot_jaw_2d)):
            outer_verts = [
                v
                for v in jaw_2d.vertices()
                if math.hypot(v.X, v.Y) > r_out - 0.5
            ]
            if outer_verts:
                filleted = bd.fillet(outer_verts, radius=0.8)
                if jaw_2d_name == "top":
                    top_jaw_2d = filleted
                else:
                    bot_jaw_2d = filleted

        # Solid 45° flare corbels on ±Y for Z ∈ [z_flare, t] when r_out > hp
        # (strictly outside |Y| = hp and inside |X| <= hp, never touching side
        # pin-hole faces).
        z_flare = self._z_flare
        jaws_bd = bd.extrude(
            bd.Pos(0.0, 0.0, t - 0.1) * (top_jaw_2d + bot_jaw_2d),
            amount=self.jaw_length + 0.1,
        )
        jaws = Solid.from_native(jaws_bd)

        if r_out > hp:
            corbel_2d = (
                ((outer_disk & (top_wedge + bot_wedge)) & width_clip)
                - bd.Rectangle(self.plate_size + 2.0, 2.0 * (hp - 0.2))
            )
            corbel_bd = bd.extrude(
                bd.Pos(0.0, 0.0, z_flare) * corbel_2d,
                amount=t - z_flare,
            )
            jaws = Solid.from_native(corbel_bd).union(jaws)

            # 2. Trim the corbel undersides at exact 45° from
            #    (|Y| = hp, Z = z_flare) out to (|Y| = r_out, Z = t).
            cut_span = (r_out + 2.0) - hp
            flare_tri_pos = bd.Plane.YZ * bd.Polygon(
                [
                    (hp, z_flare - 0.2),
                    (r_out + 2.0, z_flare - 0.2),
                    (r_out + 2.0, z_flare + cut_span),
                    (hp, z_flare),
                ],
                align=None,
            )
            flare_tri_neg = bd.Plane.YZ * bd.Polygon(
                [
                    (-hp, z_flare - 0.2),
                    (-(r_out + 2.0), z_flare - 0.2),
                    (-(r_out + 2.0), z_flare + cut_span),
                    (-hp, z_flare),
                ],
                align=None,
            )
            flare_cutter = Solid.from_native(
                bd.extrude(
                    flare_tri_pos + flare_tri_neg,
                    amount=self.plate_size + 4.0,
                    both=True,
                )
            )
            jaws = jaws.cut(flare_cutter)

        # 3. Recessed zip-tie channel on outer jaw surface with 45° self-supporting
        #    upper retention lip (zero >45° overhangs, all Z on 0.2 mm layer grid).
        #    Floor sits at r_groove = r_out - zip_tie_depth.
        r_groove = r_out - self.zip_tie_depth
        z_groove_top = round(z_top - _ZIP_TIE_RIM_TOP - self.zip_tie_depth, 3)
        z_groove_bot = round(z_groove_top - self.zip_tie_width, 3)
        r_clear = r_out + 2.0
        ramp_dz = r_clear - r_groove  # exact 45° upper ramp extending past r_out
        groove_profile = bd.Plane.XZ * bd.Polygon(
            [
                (r_groove, z_groove_bot),
                (r_clear, z_groove_bot),
                (r_clear, z_groove_top + ramp_dz),
                (r_groove, z_groove_top),
            ],
            align=None,
        )
        groove_cutter = Solid.from_native(bd.revolve(groove_profile, axis=bd.Axis.Z))
        jaws = jaws.cut(groove_cutter)

        # 4. Tapered inner bore (r_base at Z = t -> r_open at Z = z_top - lead)
        #    combined with front inner entry lead-in chamfer (0.5 mm x 45°).
        #    Slope is ~2.5° from vertical (self-supporting in TPU 72D/PETG).
        lead = 0.5
        taper_top_z = z_top - lead
        r_inner_clear = max(1.0, r_open - 3.0)
        bore_profile = bd.Plane.XZ * bd.Polygon(
            [
                (r_inner_clear, t),
                (r_base, t),
                (r_open, taper_top_z),
                (r_open + lead + 0.5, z_top + 0.5),
                (r_inner_clear, z_top + 0.5),
            ],
            align=None,
        )
        bore_cutter = Solid.from_native(bd.revolve(bore_profile, axis=bd.Axis.Z))
        jaws = jaws.cut(bore_cutter)

        return jaws

    def _build(self) -> Solid:
        plate = self._build_base_plate()
        jaws = self._build_jaws()
        result = plate.union(jaws)

        assert result.solid_count == 1, (
            f"Expected monolithic single solid, got {result.solid_count} solids"
        )
        return result

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return bracket alongside reference external vertical beams & RK-370 can."""
        bd = require_build123d("Motor370Bracket.demo")
        bracket = cls(**kwargs)

        # Reference RK-370 motor can (semi-transparent/metallic visual check)
        motor_can = Solid.from_native(
            bd.Pos(0.0, 0.0, bracket.plate_thickness)
            * bd.Cylinder(
                radius=bracket.motor_diameter / 2.0,
                height=RK370_LENGTH,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        )

        # Reference external 5L vertical Technic beams at X = ±16.0 mm
        from vibe_cading.lego.technic_beam import LegoTechnicBeam

        beam_base = LegoTechnicBeam(length_in_studs=5).solid
        # Orient beam length along Y, holes along X, Z ∈ [0, 7.8]
        # Native beam: X ∈ [0, 40], Y ∈ [-3.9, 3.9], Z ∈ [0, 7.8], holes along Z.
        # Rotate +90° about X (holes Z -> -Y), then +90° about Z (length X -> Y, holes -Y -> X)
        beam_vert = (
            beam_base.translate((-20.0, 0.0, -3.9))
            .rotate("X", 90.0)
            .rotate("Z", 90.0)
            .translate((0.0, 0.0, 3.9))
        )
        left_beam = beam_vert.translate((-16.0, 0.0, 0.0))
        right_beam = beam_vert.translate((+16.0, 0.0, 0.0))

        return [
            (bracket.solid, "Motor370Bracket", "darkorange"),
            (motor_can, "RK-370 Motor (ref)", "silver"),
            (left_beam, "Left External Beam (ref)", "deepskyblue"),
            (right_beam, "Right External Beam (ref)", "deepskyblue"),
        ]
