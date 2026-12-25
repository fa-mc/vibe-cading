# SPDX-License-Identifier: Apache-2.0

"""Reusable Lego 65414 5-bevel differential housing coupler and cutter (build123d).

Geometry is derived directly from official LDraw ``65413.dat``, ``65414.dat``,
and ``6589.dat`` (1 LDU = 0.400 mm) so any sufficiently large ring part
(timing pulley, spur gear, brake drum, wheel hub, etc.) can snap onto the
real Lego 5-bevel heavy-duty differential casing (65414) and clear the
internal 12T bevel gear (6589) rear collar.

Exposes two complementary interfaces on :class:`TechnicDiff65414Coupler`:

1. **Cutter (:class:`~vibe_cading.protocols.CutterProtocol`):**
   ``coupler.to_cutter(profile=...)`` returns the combined negative cavity
   solid (65414 housing cavity + 6589 bevel collar recess + 3 snap/drive tab
   through-slots + free-spin output-axle bore) in assembly coordinates
   ``Z in [0, total_width]`` for monolithic resin/CNC parts or clearance
   checks.
2. **Support-Free 2-Piece FDM Coupler (default — most robust rims, zero bridges):**
   ``coupler.couple_solid(full_blank)`` (or ``couple_inner_half`` +
   ``couple_outer_half``) splits and equips any ring blank with the proven
   zero-support two-part FDM snap-fit interface (Part A housing side with
   three <= 45 deg snap-barb catch ledges & phase-keying notches; Part B
   outer hub printed flat with pilot hub, glue-welled phase-keying lugs,
   free-spin bore, 6589 bevel ring cut, and 3 snap-tab through-slots).
3. **Support-Free 1-Piece FDM Coupler (opt-in — single print, zero glue):**
   ``coupler.couple_one_piece(outer_blank_print)`` equips a monolithic ring
   blank oriented outer-face down (``Z_p in [0, total_width]``) so every
   stepped cavity widens upward (axle bore -> 6589 bevel recess -> 65414
   housing cavity) and the three straight-chord ``<= 45 deg`` snap-barb catch
   ledges bridge cleanly (~7.1–7.2 mm span, supported on 3 sides) across the
   top of the tab slots.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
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

    # Snap-barb catch ledge on Part A (<= 45 deg ramp up to Z = 2.80 mm flat catch shelf).
    # Matches 65413s01.dat line 101/103: flat catch at y = -9.79 mm at Z = 2.80 mm.
    # Width 6.20 mm stays strictly inside 65414's 6.80 mm flat face (y = -9.60 mm)
    # while catching the 4.00 mm snap barb with > 1 mm margin per side.
    catch_ledge_r: float = 9.78  # barb peak (10.28 mm) hooks 0.50 mm behind this shelf
    catch_ramp_start_z: float = 1.80
    catch_ledge_width: float = 6.20

    # Phase-keying lugs between Part A and Part B at 120 deg mid-sectors (+90, -30, -150 deg)
    key_angles_deg: tuple[float, float, float] = (90.0, -30.0, -150.0)
    key_width: float = 3.00
    key_radial_depth: float = 1.10  # protrudes from pilot hub (10.60) into Part A ring wall

    def __post_init__(self) -> None:
        if self.flange_height < 0.0:
            raise ValueError(f"flange_height must be >= 0, got {self.flange_height}")
        if not (self.flange_height < self.web_seat_z < self.split_z < self.total_width):
            raise ValueError(
                "Interface Z datums must satisfy "
                "flange_height < web_seat_z < split_z < total_width; got "
                f"({self.flange_height}, {self.web_seat_z}, {self.split_z}, {self.total_width})"
            )
        if self.bevel_ring_depth <= 0.0 or self.bevel_ring_depth > (
            self.total_width - self.web_seat_z - 0.80
        ):
            raise ValueError(
                f"bevel_ring_depth ({self.bevel_ring_depth} mm) must lie in "
                f"(0, {self.total_width - self.web_seat_z - 0.80:.2f}] mm"
            )


_API_RELATIONS = {
    "TechnicDiff65414Coupler": {
        "related_classes": ["TechnicDiffTimingPulley"],
        "mating_plane": (
            "Assembly frame Z in [0, 7.80] (Z=0 diff-facing end, Z=2.80 65414 "
            "housing seat, Z=4.00 2-piece split, Z=7.80 outer Technic face)"
        ),
    },
}


class TechnicDiff65414Coupler:
    """Generic coupler & boolean cutter for the Lego 65414 5-bevel differential housing.

    Instantiation imports zero CAD kernels; all geometry is built lazily when
    :meth:`to_cutter`, :meth:`couple_inner_half`, :meth:`couple_outer_half`,
    or :meth:`couple_solid` is called.

    Parameters
    ----------
    profile:
        Manufacturing tolerance profile (e.g. ``"petg"``, ``"fdm_standard"``,
        or ``None`` for the active global profile).
    iface:
        Optional explicit :class:`Lego65414InterfaceSpec`. Defaults to the
        canonical LDraw-derived ``65414`` + ``6589`` specification.
    """

    _UNION_OVERLAP: float = 0.05
    _MIN_WALL_A: float = 0.90  # 2 perimeters outside cavity + keyway notch (Part A)
    _MIN_WALL_B: float = 1.20  # structural wall outside snap-tab slot corners (Part B)
    _KEY_GLUE_WELL_DEPTH: float = 0.40  # shortens Part B lugs for internal CA glue well

    def __init__(
        self,
        profile: ProfileSpec = None,
        iface: Lego65414InterfaceSpec | None = None,
    ) -> None:
        self.iface = iface if iface is not None else Lego65414InterfaceSpec()
        self._profile = resolve_profile(profile)

    def _effective_profile(self, profile: ProfileSpec = None) -> ToleranceProfile:
        return resolve_profile(profile) if profile is not None else self._profile

    def _derived_radii(
        self, prof: ToleranceProfile
    ) -> tuple[float, float, float, float, float, float]:
        """Return ``(cav_r, pilot_r, key_r_out, slot_w, slot_r_out, slot_corner_r)``."""
        iface = self.iface
        cav_r = iface.housing_cavity_radius_nom + prof.free.radial
        pilot_r = iface.housing_cavity_radius_nom - prof.slip.radial
        key_r_out = cav_r + iface.key_radial_depth + prof.slip.radial
        slot_w = iface.tab_width_nom + 2.0 * prof.free.radial
        slot_r_out = max(
            iface.tab_pocket_outer_r_nom + prof.free.radial,
            pilot_r + 0.05,
        )
        slot_corner_r = math.hypot(0.5 * slot_w, slot_r_out)
        return cav_r, pilot_r, key_r_out, slot_w, slot_r_out, slot_corner_r

    def min_outer_radius(
        self,
        *,
        min_wall_a: float | None = None,
        min_wall_b: float | None = None,
        profile: ProfileSpec = None,
        one_piece: bool = False,
    ) -> float:
        """Minimum outer/root radius (mm) needed for safe walls around the 65414 coupler."""
        prof = self._effective_profile(profile)
        wall_a = self._MIN_WALL_A if min_wall_a is None else float(min_wall_a)
        wall_b = self._MIN_WALL_B if min_wall_b is None else float(min_wall_b)
        cav_r, _, key_r_out, _, _, slot_corner_r = self._derived_radii(prof)
        if one_piece:
            return max(cav_r + wall_b, slot_corner_r + wall_b)
        return max(key_r_out + wall_a, slot_corner_r + wall_b)

    def validate_outer_radius(
        self,
        outer_radius: float,
        *,
        label: str = "Part",
        min_wall_a: float | None = None,
        min_wall_b: float | None = None,
        profile: ProfileSpec = None,
        one_piece: bool = False,
    ) -> None:
        """Validate that ``outer_radius`` leaves safe cavity, slot-corner, and catch-ramp margins."""
        prof = self._effective_profile(profile)
        iface = self.iface
        wall_a_req = self._MIN_WALL_A if min_wall_a is None else float(min_wall_a)
        wall_b_req = self._MIN_WALL_B if min_wall_b is None else float(min_wall_b)
        cav_r, _, key_r_out, _, _, slot_corner_r = self._derived_radii(prof)

        if one_piece:
            wall_cav = float(outer_radius) - cav_r
            if wall_cav < wall_b_req:
                raise ValueError(
                    f"{label} outer/root radius ({outer_radius:.2f} mm) leaves only "
                    f"{wall_cav:.2f} mm wall outside 65414 cavity "
                    f"({cav_r:.2f} mm; min {wall_b_req:.2f} mm)."
                )
        else:
            wall_a = float(outer_radius) - key_r_out
            if wall_a < wall_a_req:
                raise ValueError(
                    f"{label} outer/root radius ({outer_radius:.2f} mm) leaves only "
                    f"{wall_a:.2f} mm wall outside 65414 cavity + keyway "
                    f"({key_r_out:.2f} mm; min {wall_a_req:.2f} mm)."
                )

        wall_b = float(outer_radius) - slot_corner_r
        if wall_b < wall_b_req:
            raise ValueError(
                f"{label} outer/root radius ({outer_radius:.2f} mm) leaves only "
                f"{wall_b:.2f} mm wall outside 65414 tab slot corners "
                f"({slot_corner_r:.2f} mm; min {wall_b_req:.2f} mm)."
            )

        ramp_h = max(
            iface.web_seat_z - iface.catch_ramp_start_z,
            cav_r - iface.catch_ledge_r,
        )
        if iface.web_seat_z - ramp_h < iface.flange_height:
            raise ValueError(
                f"Snap-barb catch ramp extends below outer flange "
                f"({iface.web_seat_z - ramp_h:.2f} < {iface.flange_height:.2f} mm)."
            )

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return combined negative cavity cutter in assembly coords ``Z in [0, total_width]``.

        Satisfies :class:`~vibe_cading.protocols.CutterProtocol`. Subtracts the
        ``65414`` housing recess (``Z <= web_seat_z``), ``6589`` bevel gear
        collar recess, 3 snap/drive-tab through-slots, and free-spin central
        output-axle bore from a monolithic ring blank.
        """
        bd = require_build123d("TechnicDiff65414Coupler")
        prof = self._effective_profile(profile)
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cav_r, _, _, slot_w, slot_r_out, _ = self._derived_radii(prof)

        # 1. Housing cavity (Z in [-0.50, web_seat_z])
        cutter = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.50)
            * bd.Cylinder(radius=cav_r, height=iface.web_seat_z + 0.50, align=align_min)
        )

        # 2. Internal 6589 bevel-gear collar recess (Z in [web_seat_z, web_seat_z + depth])
        ring_r = iface.bevel_ring_radius_nom + prof.free.radial
        bevel_cut = Solid.from_native(
            bd.Pos(0.0, 0.0, iface.web_seat_z - 0.10)
            * bd.Cylinder(
                radius=ring_r,
                height=iface.bevel_ring_depth + 0.10,
                align=align_min,
            )
        )
        cutter = cutter.union(bevel_cut)

        # 3. Free-spin central output-axle through-bore
        center_bore = TechnicPinHole.standard(
            depth=iface.total_width + 1.00,
            fit="free",
            profile=prof,
            counterbore_ends="none",
        ).to_cutter().translate((0.0, 0.0, -0.50))
        cutter = cutter.union(center_bore)

        # 4. Three 65414 snap/drive-tab through-slots at -90, +30, +150 deg
        slot_r_in = iface.tab_inner_r_nom - 0.50
        slot_z_lo = iface.web_seat_z - 0.10
        slot_h = (iface.total_width - slot_z_lo) + 0.50
        for ang_asm in iface.tab_angles_deg:
            slot = Solid.from_native(
                bd.Pos(0.0, 0.5 * (slot_r_in + slot_r_out), slot_z_lo)
                * bd.Box(
                    slot_w,
                    slot_r_out - slot_r_in,
                    slot_h,
                    align=align_min,
                )
            ).rotate("Z", ang_asm - 90.0)
            cutter = cutter.union(slot)

        assert cutter.solid_count == 1, (
            f"Expected single-solid 65414 cutter, got {cutter.solid_count}"
        )
        return cutter

    def couple_inner_half(
        self,
        outer_blank_a: Solid,
        *,
        profile: ProfileSpec = None,
    ) -> Solid:
        """Equip a Part A ring blank (``Z in [0, split_z]``) with the 65414 snap interface.

        Cuts the housing cavity, unions three <= 45 deg self-supporting
        snap-barb catch ledges at ``-90, +30, +150 deg``, and cuts three
        phase-keying notches at ``+90, -30, -150 deg``.
        """
        bd = require_build123d("TechnicDiff65414Coupler")
        prof = self._effective_profile(profile)
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cav_r, _, key_r_out, _, _, _ = self._derived_radii(prof)

        # 1. Cut through-cavity for the 65414 differential housing
        cavity = Solid.from_native(
            bd.Pos(0.0, 0.0, -0.50)
            * bd.Cylinder(radius=cav_r, height=iface.split_z + 1.0, align=align_min)
        )
        body = outer_blank_a.cut(cavity)

        # 2. Add three <= 45 deg self-supporting snap-barb catch ledges
        radial_step = cav_r - iface.catch_ledge_r
        ramp_h = max(iface.web_seat_z - iface.catch_ramp_start_z, radial_step)
        ramp_z_lo = iface.web_seat_z - ramp_h
        if ramp_z_lo < iface.flange_height:
            raise ValueError(
                f"Snap-barb catch ramp extends below outer flange "
                f"({ramp_z_lo:.2f} < {iface.flange_height:.2f} mm)."
            )
        ledge_outer_r = cav_r + 0.40  # anchor cleanly 0.40 mm into ring wall
        for ang_deg in iface.tab_angles_deg:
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
            ledge = ledge.rotate("Z", ang_deg - 90.0)
            body = body.union(ledge)

        # 3. Cut three phase-keying notches at +90, -30, -150 deg (Z = web_seat_z..split_z)
        key_w = iface.key_width + 2.0 * prof.slip.radial
        key_r_in = cav_r - 1.00
        for ang_deg in iface.key_angles_deg:
            notch = Solid.from_native(
                bd.Pos(0.0, 0.5 * (key_r_in + key_r_out), iface.web_seat_z)
                * bd.Box(
                    key_w,
                    key_r_out - key_r_in,
                    (iface.split_z - iface.web_seat_z) + 0.50,
                    align=align_min,
                )
            ).rotate("Z", ang_deg - 90.0)
            body = body.cut(notch)

        assert body.solid_count == 1, f"Expected single-solid Part A, got {body.solid_count}"
        return body

    def couple_outer_half(
        self,
        outer_blank_b_print: Solid,
        *,
        profile: ProfileSpec = None,
    ) -> Solid:
        """Equip a Part B ring blank in print orientation (``Z_p in [0, total_width - split_z]``).

        Adds the solid center hub web, pilot hub, and three glue-welled
        phase-keying lugs, then cuts the free-spin central output-axle bore,
        ``6589`` bevel collar recess, and three ``65414`` snap/drive-tab
        through-slots.
        """
        bd = require_build123d("TechnicDiff65414Coupler")
        prof = self._effective_profile(profile)
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP
        cav_r, pilot_r, _, slot_w, slot_r_out, _ = self._derived_radii(prof)

        z_p_split = iface.total_width - iface.split_z  # 3.80 mm
        z_p_web = iface.total_width - iface.web_seat_z  # 5.00 mm

        # 1. Union solid center hub web inside the outer blank (Z_p in [0, z_p_split])
        hub_web = Solid.from_native(
            bd.Cylinder(radius=cav_r + 0.50, height=z_p_split, align=align_min)
        )
        body = outer_blank_b_print.union(hub_web)

        # 2. Central pilot hub seating into Part A's cavity (Z_p in [z_p_split, z_p_web])
        pilot = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_split - ov)
            * bd.Cylinder(
                radius=pilot_r,
                height=(z_p_web - z_p_split) + ov,
                align=align_min,
            )
        )
        body = body.union(pilot)

        # 3. Three phase-keying lugs mating into Part A's notches (X-flip negates angle)
        #    Shortened by _KEY_GLUE_WELL_DEPTH for an internal anti-squeeze-out CA glue well.
        key_w = iface.key_width
        key_r_in = pilot_r - 1.00
        key_r_out = cav_r + iface.key_radial_depth - prof.slip.radial
        key_h = (z_p_web - z_p_split) - self._KEY_GLUE_WELL_DEPTH
        for ang_asm in iface.key_angles_deg:
            ang_p = -ang_asm
            lug = Solid.from_native(
                bd.Pos(0.0, 0.5 * (key_r_in + key_r_out), z_p_split - ov)
                * bd.Box(
                    key_w,
                    key_r_out - key_r_in,
                    key_h + ov,
                    align=align_min,
                )
            ).rotate("Z", ang_p - 90.0)
            body = body.union(lug)

        # 4. Central free-spin output-axle bore
        center_bore = TechnicPinHole.standard(
            depth=z_p_web + 1.00,
            fit="free",
            profile=prof,
            counterbore_ends="none",
        ).to_cutter().translate((0.0, 0.0, -0.50))
        body = body.cut(center_bore)

        # 5. Internal 6589 bevel-gear collar ring cut (opens upward at Z_p = z_p_web)
        ring_r = iface.bevel_ring_radius_nom + prof.free.radial
        z_p_ring_lo = z_p_web - iface.bevel_ring_depth
        ring_cut = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_ring_lo)
            * bd.Cylinder(
                radius=ring_r,
                height=iface.bevel_ring_depth + 0.50,
                align=align_min,
            )
        )
        body = body.cut(ring_cut)

        # 6. Three full through-slots for the 65414 housing snap/drive tabs
        slot_r_in = iface.tab_inner_r_nom - 0.50
        for ang_asm in iface.tab_angles_deg:
            ang_p = -ang_asm
            slot = Solid.from_native(
                bd.Pos(0.0, 0.5 * (slot_r_in + slot_r_out), -0.50)
                * bd.Box(
                    slot_w,
                    slot_r_out - slot_r_in,
                    z_p_web + 1.00,
                    align=align_min,
                )
            ).rotate("Z", ang_p - 90.0)
            body = body.cut(slot)

        assert body.solid_count == 1, f"Expected single-solid Part B, got {body.solid_count}"
        return body

    def assemble_outer_half(self, part_b_print: Solid) -> Solid:
        """Flip printable Part B into assembly coords ``Z_asm in [web_seat_z, total_width]``."""
        return part_b_print.rotate("X", 180.0).translate((0.0, 0.0, self.iface.total_width))

    def assemble_one_piece(self, part_print: Solid) -> Solid:
        """Flip a printable one-piece diff part (outer-face down) into assembly coords ``Z_asm in [0, total_width]``."""
        return part_print.rotate("X", 180.0).translate((0.0, 0.0, self.iface.total_width))

    def couple_one_piece(
        self,
        outer_blank_print: Solid,
        *,
        profile: ProfileSpec = None,
    ) -> Solid:
        """Equip a monolithic ring blank in print orientation (``Z_p in [0, total_width]``).

        The blank is oriented outer Technic face down (``Z_p = 0``) with the
        ``65414`` housing cavity opening upward (``Z_p = total_width``) so all
        stepped bores widen upward (axle bore -> 6589 bevel pocket -> 65414
        housing cavity) with zero internal overhangs. Three straight-chord
        ``<= 45 deg`` snap-barb catch ledges sit flush at ``Z_p = total_width -
        web_seat_z`` (5.00 mm), bridging straight across the top of the tab
        slots (~7.1–7.2 mm span, anchored on 3 sides) and tapering outward back
        to the cavity wall as ``Z_p`` rises.
        """
        bd = require_build123d("TechnicDiff65414Coupler")
        prof = self._effective_profile(profile)
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cav_r, _, _, slot_w, slot_r_out, _ = self._derived_radii(prof)

        z_p_web = iface.total_width - iface.web_seat_z  # 5.00 mm
        radial_step = cav_r - iface.catch_ledge_r
        ramp_h = max(iface.web_seat_z - iface.catch_ramp_start_z, radial_step)
        z_ramp_top = z_p_web + ramp_h
        if z_ramp_top > iface.total_width - iface.flange_height + 1e-6:
            raise ValueError(
                f"Snap-barb catch ramp extends into top flange "
                f"({z_ramp_top:.2f} > {iface.total_width - iface.flange_height:.2f} mm)."
            )

        # 1. Housing cavity opening upward (Z_p in [z_p_web, total_width])
        cav = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_web)
            * bd.Cylinder(
                radius=cav_r,
                height=(iface.total_width - z_p_web) + 0.50,
                align=align_min,
            )
        )
        body = outer_blank_print.cut(cav)

        # 2. Internal 6589 bevel-gear collar recess opening upward into cavity
        ring_r = iface.bevel_ring_radius_nom + prof.free.radial
        bevel_cut = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_web - iface.bevel_ring_depth)
            * bd.Cylinder(
                radius=ring_r,
                height=iface.bevel_ring_depth + 0.50,
                align=align_min,
            )
        )
        body = body.cut(bevel_cut)

        # 3. Free-spin central output-axle through-bore
        center_bore = TechnicPinHole.standard(
            depth=iface.total_width + 1.00,
            fit="free",
            profile=prof,
            counterbore_ends="none",
        ).to_cutter().translate((0.0, 0.0, -0.50))
        body = body.cut(center_bore)

        # 4. Three 65414 snap/drive-tab through-slots stopping cleanly at Z_p = z_p_web
        slot_r_in = iface.tab_inner_r_nom - 0.50
        for ang_asm in iface.tab_angles_deg:
            ang_p = -ang_asm
            slot = Solid.from_native(
                bd.Pos(0.0, 0.5 * (slot_r_in + slot_r_out), -0.50)
                * bd.Box(
                    slot_w,
                    slot_r_out - slot_r_in,
                    z_p_web + 0.50,
                    align=align_min,
                )
            ).rotate("Z", ang_p - 90.0)
            body = body.cut(slot)

        # 5. Three straight-chord <= 45 deg snap-barb catch ledges at Z_p = z_p_web
        #    (anchored solidly into outer ring wall on all 3 sides; zero mid-air corners)
        anchor_r = cav_r + 0.40
        w_chord = 2.0 * math.sqrt(anchor_r * anchor_r - iface.catch_ledge_r * iface.catch_ledge_r)
        ramp_pts = [
            bd.Vector(-0.5 * w_chord, iface.catch_ledge_r, z_p_web),
            bd.Vector(-0.5 * w_chord, anchor_r, z_p_web),
            bd.Vector(-0.5 * w_chord, anchor_r, z_ramp_top),
            bd.Vector(-0.5 * w_chord, cav_r, z_ramp_top),
        ]
        ramp_pts.append(ramp_pts[0])
        ramp_face = bd.Face(bd.Wire.make_polygon(ramp_pts))
        wedge = Solid.from_native(bd.extrude(ramp_face, amount=w_chord, dir=(1, 0, 0)))
        clip_cyl = Solid.from_native(
            bd.Pos(0.0, 0.0, z_p_web - 0.50)
            * bd.Cylinder(radius=anchor_r, height=ramp_h + 1.00, align=align_min)
        )
        ledge_base = wedge.intersect(clip_cyl)
        for ang_asm in iface.tab_angles_deg:
            ang_p = -ang_asm
            body = body.union(ledge_base.rotate("Z", ang_p - 90.0))

        assert body.solid_count == 1, f"Expected single-solid 1-piece diff, got {body.solid_count}"
        return body

    def couple_solid(
        self,
        full_blank: Solid,
        *,
        profile: ProfileSpec = None,
    ) -> tuple[Solid, Solid]:
        """Split any monolithic ``Z in [0, total_width]`` blank and couple both FDM halves.

        Useful for adapting any existing solid (such as a :class:`SpurGear`,
        custom pulley, or drum) onto the Lego ``65414`` differential housing.
        Returns ``(part_a_print, part_b_print)``, both flat on ``Z = 0``.
        """
        bd = require_build123d("TechnicDiff65414Coupler")
        iface = self.iface
        bb = full_blank.bounding_box()
        if bb.zmin > 0.05 or bb.zmax < iface.total_width - 0.05:
            raise ValueError(
                f"full_blank Z span [{bb.zmin:.2f}, {bb.zmax:.2f}] mm must cover "
                f"[0.00, {iface.total_width:.2f}] mm."
            )
        span_xy = max(abs(bb.xmin), abs(bb.xmax), abs(bb.ymin), abs(bb.ymax), 20.0) * 2.5
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        clip_a = Solid.from_native(
            bd.Pos(0.0, 0.0, -1.0)
            * bd.Box(span_xy, span_xy, iface.split_z + 1.0, align=align_min)
        )
        clip_b = Solid.from_native(
            bd.Pos(0.0, 0.0, iface.split_z)
            * bd.Box(
                span_xy,
                span_xy,
                (iface.total_width - iface.split_z) + 1.0,
                align=align_min,
            )
        )

        blank_a = full_blank.intersect(clip_a)
        blank_b_asm = full_blank.intersect(clip_b)
        blank_b_print = blank_b_asm.translate((0.0, 0.0, -iface.total_width)).rotate("X", 180.0)

        part_a = self.couple_inner_half(blank_a, profile=profile)
        part_b = self.couple_outer_half(blank_b_print, profile=profile)
        return part_a, part_b

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show Part A & Part B coupled onto a plain Ø30 mm cylindrical blank."""
        bd = require_build123d("TechnicDiff65414Coupler.demo")
        coupler = cls(profile=kwargs.get("profile"))
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        blank = Solid.from_native(
            bd.Cylinder(radius=15.0, height=coupler.iface.total_width, align=align_min)
        )
        part_a, part_b_print = coupler.couple_solid(blank)
        part_b_asm = coupler.assemble_outer_half(part_b_print)
        return [
            (part_a.translate((-36.0, 0.0, 0.0)), "PartA_Printable", "darkorange"),
            (part_b_print.translate((36.0, 0.0, 0.0)), "PartB_Printable", "goldenrod"),
            (part_a, "Assembled_PartA", "darkorange"),
            (part_b_asm, "Assembled_PartB", "goldenrod"),
        ]
