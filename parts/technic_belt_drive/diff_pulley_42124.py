# SPDX-License-Identifier: Apache-2.0

"""Lego 42124 / 65414-compatible 24T timing pulley (replaces 65413 28T diff ring).

Geometry is derived directly from official LDraw 65413.dat, 65414.dat, and
6589.dat (1 LDU = 0.400 mm) so the pulley snaps onto the real Lego 5-bevel
heavy-duty differential casing (65414) and clears the internal 12T bevel gear
(6589) rear collar.

Split into two support-free PETG parts (~45 deg self-supporting snap ramps,
no bridges, symmetric 0.80 mm outer flanges, 7.80 mm assembled 1-stud width):

- ``DiffPulleyOuterHalf`` (Part B, ``Z in [2.80, 7.80]``, printed outer-face
  ``Z = 7.80`` flat on the bed): carries the outer 0.80 mm flange, outer half
  of the 24T teeth (``Z in [4.00, 7.00]``), solid center hub with free-spin
  output-axle bore, ``Ø9.90 x 1.20 mm`` central ring cut for the internal 6589
  bevel gear collar (``Z in [2.80, 4.00]``), and 3 full through-slots at
  120 deg for the 65414 housing drive/snap tabs.
- ``DiffPulleyInnerHalf`` (Part A, ``Z in [0.00, 4.00]``, printed inner-face
  ``Z = 0.00`` flat on the bed): carries the diff-side 0.80 mm flange, inner
  half of the 24T teeth (``Z in [0.80, 4.00]``), ``Ø21.50 mm`` housing cavity,
  three ~45 deg self-supporting snap-barb catch ledges at ``Z = 1.80..2.80 mm``,
  and three phase-keying tabs that mate Part A to Part B in exact tooth phase.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.belts import (
    TechnicTimingBelt,
    TechnicTimingPulley,
    technic_belt_for_pulleys,
)
from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
from vibe_cading.mechanical.belts.spec import BeltProfileSpec, pulley_tooth_profile_2d
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


@dataclass(frozen=True)
class Lego65414InterfaceSpec:
    """Official LDraw-derived nominal mating dimensions for Lego 65414 + 6589 (mm).

    Coordinate datum: ``Z = 0.0`` is the diff-facing end (``z_65413 = -4.00 mm``),
    ``Z = 7.80`` is the outer Technic-frame face (0.20 mm axial relief inside
    the nominal 8.00 mm 1-stud bay).
    """

    total_width: float = 7.80  # matches stock 65413 / Technic 1-stud beam width
    split_z: float = 4.00  # Part A: [0, 4.00], Part B rim: [4.00, 7.80]
    web_seat_z: float = 2.80  # 65414 housing body seats flush here (z_65413 = -1.20)
    flange_height: float = 0.80  # 4 layers symmetric outer flanges

    # Housing cavity (65414 outer radius = 10.52..10.60 mm nominal)
    housing_cavity_radius_nom: float = 10.60
    # Internal 6589 bevel gear rear collar (OD = 9.60 mm, depth = 1.20 mm: Z = 2.80..4.00)
    bevel_ring_radius_nom: float = 4.80
    bevel_ring_depth: float = 1.20  # Z in [2.80, 4.00]

    # 3 drive/snap tabs of 65414 at 120 deg (-90, +30, +150 deg):
    #   tab body: X in [-3.40, +3.40] at base (6.80 mm wide), R_in = 8.00, R_out = 9.60, Z = [2.80, 6.80]
    #   snap barb: X in [-2.00, +2.00], R_out = 10.28, Z = [2.92, 4.76]
    tab_angles_deg: tuple[float, float, float] = (-90.0, 30.0, 150.0)
    tab_width_nom: float = 6.80
    tab_inner_r_nom: float = 8.00
    tab_pocket_outer_r_nom: float = 10.50  # clears 10.28 mm snap barb radially

    # Snap-barb catch ledge on Part A (Z = 1.80..2.80 mm, 45 deg ramp from R_cav -> catch_r)
    # Matches 65413s01.dat line 101/103: flat catch at y = -9.79 mm at Z = 2.80 mm.
    # Width 6.20 mm stays strictly inside 65414's 6.80 mm flat face (y = -9.60 mm)
    # while catching the 4.00 mm snap barb with >1 mm margin per side.
    catch_ledge_r: float = 9.78  # barb peak (10.28 mm) hooks 0.50 mm behind this shelf
    catch_ramp_start_z: float = 1.80
    catch_ledge_width: float = 6.20

    # Phase-keying lugs between Part A and Part B at 120 deg mid-sectors (+90, -30, -150 deg)
    key_angles_deg: tuple[float, float, float] = (90.0, -30.0, -150.0)
    key_width: float = 3.00
    key_radial_depth: float = 1.10  # protrudes from pilot hub (10.60) into Part A ring wall


def _pulley_tooth_face_at(
    teeth: int,
    spec: BeltProfileSpec,
    z: float,
):
    """Helper: build build123d 2D Face for the HTD-4M tooth profile at height z."""
    bd = require_build123d("DiffTimingPulley")
    pts = pulley_tooth_profile_2d(teeth, spec)
    return bd.Face(
        bd.Wire.make_polygon(
            [bd.Vector(x, y, z) for x, y in pts]
            + [bd.Vector(pts[0][0], pts[0][1], z)]
        )
    )


class DiffPulleyInnerHalf:
    """Part A (diff-housing side, ``Z in [0.00, 4.00 mm]``) of the 42124 24T diff pulley.

    Prints directly on the Z = 0 build plate (flange down) with zero supports,
    zero overhangs > 45 deg, and zero bridges.
    """

    _UNION_OVERLAP: float = 0.05

    def __init__(
        self,
        teeth: int = 24,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
    ) -> None:
        if teeth % 3 != 0:
            raise ValueError(
                f"Diff pulley tooth count must be divisible by 3 for 120 deg "
                f"housing symmetry (e.g. 24, 27, 30); got {teeth}"
            )
        self.teeth = int(teeth)
        self.iface = Lego65414InterfaceSpec()
        self.spec = BeltProfileSpec(
            pitch=pitch,
            total_width=self.iface.total_width,
            flange_height=self.iface.flange_height,
            belt_backing_thickness=belt_backing_thickness,
        )
        self._profile = resolve_profile(profile)
        self.root_radius = self.spec.pulley_root_radius(self.teeth)
        self.flange_radius = self.spec.pulley_flange_radius(self.teeth)

        # Ensure safe PETG ring wall around housing cavity and 1.1 mm keyway notches
        cav_r = self.iface.housing_cavity_radius_nom + self._profile.free.radial
        key_r_out = cav_r + self.iface.key_radial_depth + self._profile.slip.radial
        min_wall = self.root_radius - key_r_out
        if min_wall < 0.90:
            raise ValueError(
                f"{self.teeth}T @ {pitch} mm has root_radius={self.root_radius:.2f} mm; "
                f"wall outside 65414 cavity + keyway ({key_r_out:.2f} mm) is only "
                f"{min_wall:.2f} mm (< 0.90 mm)."
            )
        ramp_h = max(
            self.iface.web_seat_z - self.iface.catch_ramp_start_z,
            cav_r - self.iface.catch_ledge_r,
        )
        if self.iface.web_seat_z - ramp_h < self.iface.flange_height:
            raise ValueError(
                f"Snap-barb catch ramp extends below outer flange "
                f"({self.iface.web_seat_z - ramp_h:.2f} < {self.iface.flange_height:.2f} mm)."
            )
        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        bd = require_build123d("DiffPulleyInnerHalf")
        iface = self.iface
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP

        cav_r = iface.housing_cavity_radius_nom + self._profile.free.radial

        # 1. Diff-side 0.80 mm square flange on Z = 0 bed
        body = Solid.from_native(
            bd.Cylinder(radius=self.flange_radius, height=iface.flange_height, align=align_min)
        )

        # 2. Inner half of 24T teeth (Z = 0.75 -> 4.00 mm)
        z_lo = iface.flange_height - ov
        face = _pulley_tooth_face_at(self.teeth, spec, z_lo)
        toothed = Solid.from_native(
            bd.extrude(face, amount=iface.split_z - z_lo, dir=(0, 0, 1))
        )
        body = body.union(toothed)

        # 3. Cut central housing cavity (R = cav_r, through Z = -0.5 -> 4.5 mm)
        cavity = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.5)
            * bd.Cylinder(radius=cav_r, height=iface.split_z + 1.0, align=align_min)
        )
        body = body.cut(cavity)

        # 4. Add three 45 deg self-supporting snap-barb catch ledges (Z = 1.80..2.80 mm)
        #    at -90, +30, +150 deg. Barb (R = 10.28 mm) rides up the 45 deg ramp from
        #    R = cav_r (Z = 1.80) to R = 9.75 (Z = 2.80) and clicks behind the flat Z = 2.80 shelf!
        radial_step = cav_r - iface.catch_ledge_r
        ramp_h = max(iface.web_seat_z - iface.catch_ramp_start_z, radial_step)
        ramp_z_lo = iface.web_seat_z - ramp_h  # guarantees <= 45 deg overhang across profiles
        ledge_outer_r = cav_r + 0.40  # anchor cleanly 0.40 mm into ring wall
        for ang_deg in iface.tab_angles_deg:
            # Build ramp profile in YZ (at X=0), extrude along X for catch_ledge_width,
            # then rotate around Z so local +Y aligns with radial direction ang_deg.
            # Note: Plane.YZ has local X = +Y, local Y = +Z, normal = +X!
            w = iface.catch_ledge_width
            ramp_pts = [
                bd.Vector(-0.5 * w, cav_r, ramp_z_lo),
                bd.Vector(-0.5 * w, ledge_outer_r, ramp_z_lo),
                bd.Vector(-0.5 * w, ledge_outer_r, iface.web_seat_z),
                bd.Vector(-0.5 * w, iface.catch_ledge_r, iface.web_seat_z),
            ]
            ramp_pts.append(ramp_pts[0])
            ramp_face = bd.Face(bd.Wire.make_polygon(ramp_pts))
            ledge = Solid.from_native(bd.extrude(ramp_face, amount=w, dir=(1, 0, 0)))
            # Local +Y is at +90 deg; rotate by (ang_deg - 90) so +Y -> ang_deg
            ledge = ledge.rotate("Z", ang_deg - 90.0)
            body = body.union(ledge)

        # 5. Cut three phase-keying notches at +90, -30, -150 deg (Z = 2.80..4.00 mm)
        #    so Part B's mating pilot keys lock Part A & Part B in exact tooth phase.
        key_w = iface.key_width + 2.0 * self._profile.slip.radial
        key_r_out = cav_r + iface.key_radial_depth + self._profile.slip.radial
        key_h = iface.split_z - iface.web_seat_z + 0.50  # exits open top at Z = 4.00
        for ang_deg in iface.key_angles_deg:
            notch = Solid.from_native(
                bd.Pos(0.0, 0.5 * (cav_r - 0.5 + key_r_out), iface.web_seat_z)
                * bd.Box(
                    key_w,
                    key_r_out - (cav_r - 0.5),
                    key_h,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            ).rotate("Z", ang_deg - 90.0)
            body = body.cut(notch)

        assert body.solid_count == 1, f"Expected single solid Part A, got {body.solid_count}"
        return body

    @property
    def solid(self) -> Solid:
        return self._solid


class DiffPulleyOuterHalf:
    """Part B (outer frame side + diff hub, ``Z in [2.80, 7.80 mm]``) of the 42124 24T diff pulley.

    ``.solid`` is oriented **ready to print flat on the Z = 0 build plate**
    (i.e. outer face ``Z_asm = 7.80 mm`` sits at ``z_print = 0.00 mm``, and the
    internal diff hub / bevel-gear ring cut / 3 tab pockets open straight upward
    toward ``z_print = 5.00 mm`` — zero overhangs, zero bridges, zero supports!).

    Use ``.assembled_solid()`` to flip it into assembly coordinates
    (``Z_asm in [2.80, 7.80 mm]``) mating onto ``DiffPulleyInnerHalf`` (``Z in [0, 4.00]``).
    """

    _UNION_OVERLAP: float = 0.05

    def __init__(
        self,
        teeth: int = 24,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
    ) -> None:
        if teeth % 3 != 0:
            raise ValueError(
                f"Diff pulley tooth count must be divisible by 3 for 120 deg "
                f"housing symmetry (e.g. 24, 27, 30); got {teeth}"
            )
        self.teeth = int(teeth)
        self.iface = Lego65414InterfaceSpec()
        self.spec = BeltProfileSpec(
            pitch=pitch,
            total_width=self.iface.total_width,
            flange_height=self.iface.flange_height,
            belt_backing_thickness=belt_backing_thickness,
        )
        self._profile = resolve_profile(profile)
        self.root_radius = self.spec.pulley_root_radius(self.teeth)
        self.flange_radius = self.spec.pulley_flange_radius(self.teeth)

        # Ensure safe PETG ring wall outside the 3 snap-tab through-slot corners
        pilot_r = self.iface.housing_cavity_radius_nom - self._profile.slip.radial
        slot_w = self.iface.tab_width_nom + 2.0 * self._profile.free.radial
        slot_r_out = max(
            self.iface.tab_pocket_outer_r_nom + self._profile.free.radial,
            pilot_r + 0.05,
        )
        slot_corner_r = math.hypot(0.5 * slot_w, slot_r_out)
        min_wall = self.root_radius - slot_corner_r
        if min_wall < 1.20:
            raise ValueError(
                f"{self.teeth}T @ {pitch} mm has root_radius={self.root_radius:.2f} mm; "
                f"wall outside 65414 tab slot corners ({slot_corner_r:.2f} mm) is only "
                f"{min_wall:.2f} mm (< 1.20 mm)."
            )
        self._solid: Solid = self._build_printable()

    def _build_printable(self) -> Solid:
        """Build Part B in print orientation (outer face at Z_print = 0, hub upward to 5.00)."""
        bd = require_build123d("DiffPulleyOuterHalf")
        iface = self.iface
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP

        # Print-frame Z mapping: z_p = iface.total_width - z_asm
        #   z_p = 0.00 -> z_asm = 7.80 (outer face, flat on bed)
        #   z_p = 0.80 -> z_asm = 7.00 (inner side of outer flange; bottom of 3 tab pockets)
        #   z_p = 3.80 -> z_asm = 4.00 (split plane mating Part A; bottom of 6589 ring cut)
        #   z_p = 5.00 -> z_asm = 2.80 (web seat touching 65414 housing + 6589 gear face)
        z_p_flange = iface.flange_height  # 0.80
        z_p_split = iface.total_width - iface.split_z  # 3.80
        z_p_web = iface.total_width - iface.web_seat_z  # 5.00

        # 1. Outer 0.80 mm square flange on Z_print = 0 bed
        body = Solid.from_native(
            bd.Cylinder(radius=self.flange_radius, height=z_p_flange, align=align_min)
        )

        # 2. Outer half of 24T teeth (z_p = 0.75 -> 3.80 mm)
        #    Note: tooth profile is mirror-symmetric across Y = 0, so flipping 180 deg
        #    around X in assembled_solid() preserves exact tooth alignment with Part A!
        z_lo = z_p_flange - ov
        face = _pulley_tooth_face_at(self.teeth, spec, z_lo)
        toothed = Solid.from_native(
            bd.extrude(face, amount=z_p_split - z_lo, dir=(0, 0, 1))
        )
        body = body.union(toothed)

        # 3. Center pilot hub protruding upward into Part A (z_p = 3.75 -> 5.00 mm)
        #    Slip-fits inside Part A's cavity (cav_r = 10.60 + free.radial)
        pilot_r = iface.housing_cavity_radius_nom - self._profile.slip.radial
        pilot = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_split - ov)
            * bd.Cylinder(radius=pilot_r, height=(z_p_web - z_p_split) + ov, align=align_min)
        )
        body = body.union(pilot)

        # 4. Add three phase-keying lugs at +90, -30, -150 deg (z_p = 3.75 -> 4.60 mm)
        #    Shortened 0.40 mm below the notch floor (z_p_web = 5.00) so the bottom of
        #    each notch acts as an internal CA-glue well with zero squeeze-out!
        cav_r = iface.housing_cavity_radius_nom + self._profile.free.radial
        key_r_out = cav_r + iface.key_radial_depth - self._profile.slip.radial
        key_glue_well = 0.40  # 2 layers of glue reservoir at bottom of each Part A notch
        lug_h = (z_p_web - z_p_split) - key_glue_well + ov
        for ang_asm in iface.key_angles_deg:
            ang_p = -ang_asm  # X-flip maps angle -> -angle
            lug = Solid.from_native(
                bd.Pos(0.0, 0.5 * (pilot_r - 1.0 + key_r_out), z_p_split - ov)
                * bd.Box(
                    iface.key_width,
                    key_r_out - (pilot_r - 1.0),
                    lug_h,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            ).rotate("Z", ang_p - 90.0)
            body = body.union(lug)

        # 5. Cut central free-spin output-axle bore (plain Technic pin hole, fit="free")
        bore = TechnicPinHole.standard(
            depth=z_p_web + 1.0,
            fit="free",
            profile=self._profile,
            counterbore_ends="none",
        ).to_cutter().translate((0.0, 0.0, -0.5))
        body = body.cut(bore)

        # 6. Cut central ring recess for internal 6589 bevel gear rear collar
        #    (Ø9.60 + 2*free.radial, depth 1.20 mm: z_p in [3.80, 5.00], opens upward!)
        ring_r = iface.bevel_ring_radius_nom + self._profile.free.radial
        ring_cut = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_split)
            * bd.Cylinder(
                radius=ring_r,
                height=(z_p_web - z_p_split) + 0.50,
                align=align_min,
            )
        )
        body = body.cut(ring_cut)

        # 7. Cut three through-slots for the 65414 housing snap/drive tabs
        #    (open through the outer Z=7.80 face so you can see the tabs click in
        #    and press them inward to remove the pulley from 65414 later, just like 65413).
        slot_w = iface.tab_width_nom + 2.0 * self._profile.free.radial
        slot_r_in = iface.tab_inner_r_nom - 0.50  # 7.50 mm: 0.50 mm inner tab clearance, 2.55 mm wall to ring cut
        slot_r_out = max(
            iface.tab_pocket_outer_r_nom + self._profile.free.radial,
            pilot_r + 0.05,
        )  # clears 10.28 mm snap barb and pilot rim cleanly across all profiles
        for ang_asm in iface.tab_angles_deg:
            ang_p = -ang_asm  # X-flip maps angle -> -angle
            slot = Solid.from_native(
                bd.Pos(0.0, 0.5 * (slot_r_in + slot_r_out), -0.50)
                * bd.Box(
                    slot_w,
                    slot_r_out - slot_r_in,
                    z_p_web + 1.00,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            ).rotate("Z", ang_p - 90.0)
            body = body.cut(slot)

        assert body.solid_count == 1, f"Expected single solid Part B, got {body.solid_count}"
        return body

    @property
    def solid(self) -> Solid:
        """Printable orientation (outer face flat on Z = 0 bed, zero overhangs)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Flipped into assembly coordinates (Z in [2.80, 7.80 mm]) mating onto Part A."""
        return self._solid.rotate("X", 180.0).translate((0.0, 0.0, self.iface.total_width))


def assemble_42124(
    pinion_teeth: int = 16,
    diff_teeth: int = 24,
    stud_distance: float = 4.0,
    pitch: float = 4.0,
    pretension: float = 0.01,
    profile: ProfileSpec = None,
) -> list[AssemblyPiece]:
    """Assemble the complete Lego 42124 4-stud RC differential belt drive for preview.

    Default ``16T : 24T`` @ 4 studs (32.0 mm, stock 42124 spacing) gives a
    **1.50:1** reduction (matching the user's 20T:28T = 1.40:1 ratio) with a
    wide 5.60 mm TPU 95A timing belt and zero-slip HTD-4M teeth.
    """
    pinion = TechnicTimingPulley(
        teeth=int(pinion_teeth),
        bore="axle",
        pitch=pitch,
        total_width=7.60,
        profile=profile,
    )
    diff_a = DiffPulleyInnerHalf(teeth=int(diff_teeth), pitch=pitch, profile=profile)
    diff_b = DiffPulleyOuterHalf(teeth=int(diff_teeth), pitch=pitch, profile=profile)

    # Generate matched belt directly from the pinion + 24T diff pulley
    matched_belt = technic_belt_for_pulleys(
        pinion,
        diff_a,
        stud_distance=float(stud_distance),
        pretension=float(pretension),
    )
    assert matched_belt.layout is not None
    layout = matched_belt.layout

    p_bot, p_top = pinion.assembled_halves()
    if layout.teeth_a % 2 != 0:
        p_bot = p_bot.rotate("Z", 180.0 / layout.teeth_a)
        p_top = p_top.rotate("Z", 180.0 / layout.teeth_a)

    d_a = diff_a.solid
    d_b = diff_b.assembled_solid()
    if layout.belt_teeth % 2 != 0:
        ang = 180.0 / layout.teeth_b
        d_a = d_a.rotate("Z", ang)
        d_b = d_b.rotate("Z", ang)
    c = layout.center_distance_mm
    d_a = d_a.translate((c, 0.0, 0.0))
    d_b = d_b.translate((c, 0.0, 0.0))

    belt = TechnicTimingBelt.build_installed_solid(layout)

    return [
        (p_bot, f"Pinion_{pinion_teeth}T_BottomHalf_PETG", "steelblue"),
        (p_top, f"Pinion_{pinion_teeth}T_TopHalf_PETG", "cornflowerblue"),
        (d_a, f"Diff_{diff_teeth}T_PartA_HousingSide_PETG", "darkorange"),
        (d_b, f"Diff_{diff_teeth}T_PartB_OuterHub_PETG", "sandybrown"),
        (belt, f"Belt_{layout.belt_teeth}T_5p6mm_TPU95A", "dimgray"),
    ]
