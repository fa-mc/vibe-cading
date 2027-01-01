# SPDX-License-Identifier: Apache-2.0

"""INJORA INJS2065 micro-servo reference body (7 kg standard & 9 kg PRO).

Coordinate system
-----------------
Origin is centred in X and in Y at the servo shaft axis (Y = 0).
Z = 0 is the bottom face of the servo body.

The body is oriented so its shaft axis sits at (X=0, Y=0); the mounting
tabs extend in ±Y beyond the narrow body walls.

All measurements are in mm, taken from the official INJORA INJS2065
dimension drawings (default parameters match the 7 kg standard variant;
pass ``body_height=25.9, tab_thickness=2.55, tab_protrusion=3.5,
shaft_height=3.9`` for the 9 kg PRO variant — :meth:`Injs2065Servo.to_cutter`
clears both variants cleanly).

Geometry summary (7 kg default / PRO in parentheses)
----------------------------------------------------
Main body
    23.0 mm wide (Y direction) × 13.0 mm deep (X) × 25.8 mm tall (25.9 mm PRO,
    bottom to top of upper case / low collar).
    The shaft output axis is at origin (0, 0).  The near (-Y) body face sits
    5.8 mm from the shaft axis: near face at Y = −5.8, far face at Y = +17.2.
    Body centre sits at Y = +5.7 from the shaft axis.

Mounting tabs
    Two flat tabs with open-ended U-slots protrude ±Y beyond the body.
    Each tab: 3.4 mm protrusion (3.5 mm PRO; 29.8 / 30.0 mm outer span)
    × 13.0 mm wide (X) × 2.5 mm thick (2.55 mm PRO).
    Tab underside at Z = 17.0 mm from the body bottom -> tab top at
    Z = 19.5 mm (19.55 mm PRO).  Upper case height above tab top is
    6.30 mm (6.35 mm PRO).
    Mounting U-slots: Ø 2.2 mm (R = 1.1 mm, M2 clearance), centred 2.0 mm
    outside each body Y face (Y = −7.8 and +19.2 -> 27.0 mm pitch).

Low top collar / boss
    Low cylindrical boss (R = 4.6 mm, height = 0.4 mm) centred at (0, 0)
    rising from Z = 25.4 mm to the top of the case/boss at Z = 25.8 mm.

Output spline stub (25T)
    Ø 5.9 mm OD (R = 2.95 mm) hardened stainless-steel 25T spline stub
    rising 4.2 mm above the 25.8 mm case/boss top to Z = 30.0 mm (29.8 mm PRO;
    10.50 / 10.25 mm above tab top), with a 0.3 mm × 45° outer tip chamfer and
    a central M3 threaded bore (R = 1.25 mm, Ø 2.50 mm tap minor bore).
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec


def _cyl(
    bd,
    radius: float,
    height: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Solid:
    """Cylinder extruded upward from *center* along +Z."""
    align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    return Solid.from_native(
        bd.Pos(*center) * bd.Cylinder(radius=radius, height=height, align=align_min)
    )


_API_RELATIONS = {
    "Injs2065Servo": {
        "related_classes": [
            "Injs2065ServoMountAssembly",
            "Injs2065ServoMountBase",
            "Injs2065ServoMountClamp",
            "ShaftCrown",
            "ShaftBody",
        ],
        "mating_plane": (
            "Shaft axis at (0, 0), Z=0 body bottom, Z=19.5 mounting-tab top face "
            "(tab_z_bottom+tab_thickness; seats against Injs2065ServoMountBase Z=0 "
            "via translate(0, -5.6, -19.5)), Z=25.8 case/collar top, Z=30.0 spline tip"
        ),
    },
}


class Injs2065Servo:
    """Reference solid for the INJORA INJS2065 micro-servo body (7 kg & PRO).

    Intended for assembly visualisation and clearance checking — not for
    printing.  Shaft axis sits at (X=0, Y=0) with Z=0 at the bottom of the
    servo; to seat it in :class:`Injs2065ServoMountBase`, translate by
    ``(0, servo_center_y, -(tab_z_bottom + tab_thickness))`` (default
    ``(0, -5.6, -19.5)``).

    Parameters
    ----------
    body_width : float
        Length of the main body in Y (mm). Default 23.0.
    body_depth : float
        Width of the main body in X (mm). Default 13.0.
    body_height : float
        Height from body bottom to top of upper case / low collar (mm).
        Default 25.8 (7 kg; 25.9 for PRO).
    body_y_offset : float
        Offset of the body centre from the shaft axis in Y (mm).
        Near face sits 5.8 mm from shaft -> ``23.0 / 2 - 5.8 = +5.7``. Default 5.7.
    tab_protrusion : float
        How far each mounting ear extends beyond the body in ±Y (mm).
        Default 3.4 (29.8 mm total span; 3.5 / 30.0 mm for PRO).
    tab_depth : float
        Tab width in X (mm), matches body depth. Default 13.0.
    tab_thickness : float
        Thickness (Z height) of the mounting tabs (mm).
        Default 2.5 (2.55 for PRO).
    tab_z_bottom : float
        Z position of the tab underside from body bottom (mm). Default 17.0.
    tab_hole_r : float
        Half-width / radius of the open-ended M2 U-slot in each tab (mm).
        Default 1.1 (Ø 2.2 mm M2 clearance).
    tab_hole_y_offset : float
        Distance from each outer body Y-face to the M2 U-slot centre (mm).
        Default 2.0 (yields ``23.0 + 2 * 2.0 = 27.0 mm`` hole pitch).
    collar_r : float
        Radius of the low top collar ring around the output spline (mm).
        Default 4.6.
    collar_height : float
        Height of the low collar step integrated at the top of *body_height*
        (mm). Default 0.4 (main case rises to ``body_height - collar_height``).
    shaft_r : float
        Outer radius of the 25T hardened stainless-steel output spline (mm).
        Default 2.95 (Ø 5.9 mm OD).
    shaft_height : float
        Height of the output spline stub above *body_height* (mm).
        Default 4.2 (total height 30.0 mm for 7 kg; 3.9 / 29.8 mm for PRO).
    corner_r : float
        Outer vertical corner fillet radius on the main body (mm). Default 0.5.
    cutter_clearance : float
        Nominal Z cavity clearance added in :meth:`to_cutter` (mm).
        Default 0.30 (gives 6.60 mm cavity above tab top, clearing both 7 kg
        6.30 mm and PRO 6.35 mm, with 13.70 mm X width and 23.50 mm Y length).
    extend_shaft_up : float
        Extra +Z length on the spline stub in :meth:`to_cutter` (mm).
        Default 5.0.
    """

    # ── Default dimensions (verified INJORA INJS2065 7 kg spec) ──────────────
    BODY_WIDTH: float = 23.0       # Y span of main body
    BODY_DEPTH: float = 13.0       # X span of main body
    BODY_HEIGHT: float = 25.8      # Z from bottom to top of upper case / collar (PRO: 25.9)
    BODY_Y_OFFSET: float = 5.7     # body centre Y from shaft axis (near -5.8, far +17.2)

    TAB_PROTRUSION: float = 3.4    # each ear extends 3.4 mm -> 29.8 mm span (PRO: 3.5 / 30.0)
    TAB_DEPTH: float = 13.0        # tab X width (matches body depth)
    TAB_THICKNESS: float = 2.5     # tab plate Z height (PRO: 2.55)
    TAB_Z_BOTTOM: float = 17.0     # tab underside Z -> tab top at 19.50 (PRO: 19.55)
    TAB_HOLE_R: float = 1.1        # M2 open U-slot radius (Ø 2.2 mm clearance)
    TAB_HOLE_Y_OFFSET: float = 2.0 # from outer body Y face -> 27.0 mm hole pitch

    COLLAR_R: float = 4.6          # low top boss / collar radius
    COLLAR_HEIGHT: float = 0.4     # step included within BODY_HEIGHT (25.4 -> 25.8 mm)

    SHAFT_R: float = 2.95          # 25T spline OD = 5.90 mm
    SHAFT_HEIGHT: float = 4.2      # spline above BODY_HEIGHT -> Z = 30.0 mm (PRO: 3.9 -> 29.8)

    # Central threaded M3 shaft bore & tip geometry
    _SHAFT_BORE_R: float = 1.25    # M3 tap minor bore radius (Ø 2.50 mm)
    _SHAFT_BORE_DEPTH: float = 5.0 # bore depth downward from spline tip
    _SHAFT_BORE_CS_R: float = 1.45 # M3 mouth countersink radius
    _SHAFT_BORE_CS_DEPTH: float = 0.20
    _SHAFT_TIP_CHAMFER: float = 0.30

    CORNER_R: float = 0.5          # body outer vertical corner radius

    # Default cavity-cutter clearance parameters (CutterProtocol-compliant)
    DEFAULT_CUTTER_CLEARANCE: float = 0.30
    DEFAULT_EXTEND_SHAFT_UP: float = 5.0

    def __init__(
        self,
        body_width: float = BODY_WIDTH,
        body_depth: float = BODY_DEPTH,
        body_height: float = BODY_HEIGHT,
        body_y_offset: float = BODY_Y_OFFSET,
        tab_protrusion: float = TAB_PROTRUSION,
        tab_depth: float = TAB_DEPTH,
        tab_thickness: float = TAB_THICKNESS,
        tab_z_bottom: float = TAB_Z_BOTTOM,
        tab_hole_r: float = TAB_HOLE_R,
        tab_hole_y_offset: float = TAB_HOLE_Y_OFFSET,
        collar_r: float = COLLAR_R,
        collar_height: float = COLLAR_HEIGHT,
        shaft_r: float = SHAFT_R,
        shaft_height: float = SHAFT_HEIGHT,
        corner_r: float = CORNER_R,
        cutter_clearance: float = DEFAULT_CUTTER_CLEARANCE,
        extend_shaft_up: float = DEFAULT_EXTEND_SHAFT_UP,
    ) -> None:
        if body_width <= 0.0 or body_depth <= 0.0 or body_height <= 0.0:
            raise ValueError("body_width, body_depth, and body_height must be > 0")
        if collar_height < 0.0 or collar_height >= body_height:
            raise ValueError(
                f"collar_height ({collar_height}) must lie in [0, body_height={body_height})"
            )
        if tab_thickness <= 0.0 or tab_protrusion <= 0.0:
            raise ValueError("tab_thickness and tab_protrusion must be > 0")
        if tab_hole_r <= 0.0 or 2.0 * tab_hole_r >= tab_depth:
            raise ValueError(
                f"tab_hole_r ({tab_hole_r}) must lie in (0, tab_depth/2={tab_depth / 2.0})"
            )
        if shaft_r <= self._SHAFT_BORE_CS_R or shaft_height <= 0.0:
            raise ValueError("shaft_r must exceed bore countersink radius and shaft_height > 0")
        if corner_r < 0.0 or 2.0 * corner_r >= min(body_width, body_depth):
            raise ValueError("corner_r must lie in [0, min(body_width, body_depth)/2)")
        if cutter_clearance < 0.0 or extend_shaft_up < 0.0:
            raise ValueError("cutter_clearance and extend_shaft_up must be >= 0")

        self.body_width = body_width
        self.body_depth = body_depth
        self.body_height = body_height
        self.body_y_offset = body_y_offset
        self.tab_protrusion = tab_protrusion
        self.tab_depth = tab_depth
        self.tab_thickness = tab_thickness
        self.tab_z_bottom = tab_z_bottom
        self.tab_hole_r = tab_hole_r
        self.tab_hole_y_offset = tab_hole_y_offset
        self.collar_r = collar_r
        self.collar_height = collar_height
        self.shaft_r = shaft_r
        self.shaft_height = shaft_height
        self.corner_r = corner_r
        self.cutter_clearance = cutter_clearance
        self.extend_shaft_up = extend_shaft_up

        self._solid: Solid = self._build()

    # ── helpers ──────────────────────────────────────────────────────────────

    @property
    def _half_width(self) -> float:
        return self.body_width / 2.0     # 11.5 mm

    @property
    def _half_depth(self) -> float:
        return self.body_depth / 2.0     # 6.5 mm

    @property
    def _body_y_centre(self) -> float:
        """Y coordinate of the body centre (shaft is at Y=0)."""
        return self.body_y_offset        # +5.7 mm

    @property
    def tab_top_z(self) -> float:
        """Z height of the mounting-tab top face from body bottom (mm)."""
        return self.tab_z_bottom + self.tab_thickness

    @property
    def total_height(self) -> float:
        """Total height from body bottom to 25T spline tip (mm)."""
        return self.body_height + self.shaft_height

    # ── build pipeline ───────────────────────────────────────────────────────

    def _build(self) -> Solid:
        bd = require_build123d("Injs2065Servo")
        part = self._main_body()
        part = self._add_tabs(part, bd)
        part = self._add_collar(part, bd)
        part = self._add_shaft(part, bd)
        part = self._cut_shaft_bore(part, bd)
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _main_body(self) -> Solid:
        """Rounded-corner main case up to ``body_height - collar_height``."""
        case_h = self.body_height - self.collar_height
        return rounded_box_b123d(
            self.body_depth,
            self.body_width,
            case_h,
            self.corner_r,
            center=(0.0, self._body_y_centre, 0.0),
        )

    def _add_tabs(self, part: Solid, bd) -> Solid:
        """Add ±Y mounting tabs and cut open-ended M2 U-slots at 27.0 mm pitch."""
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        tab_y_total = self.body_width + 2.0 * self.tab_protrusion
        tab = Solid.from_native(
            bd.Pos(0.0, self._body_y_centre, self.tab_z_bottom)
            * bd.Box(self.tab_depth, tab_y_total, self.tab_thickness, align=align_min)
        )
        part = part.union(tab)

        body_y_min = self._body_y_centre - self._half_width
        body_y_max = self._body_y_centre + self._half_width
        near_hole_y = body_y_min - self.tab_hole_y_offset
        far_hole_y = body_y_max + self.tab_hole_y_offset
        cut_h = self.tab_thickness + 0.4
        cut_z = self.tab_z_bottom - 0.2
        slot_len = self.tab_protrusion + 1.0  # extends well past outer ear edge into waste

        # Front (-Y) open-ended U-slot
        near_cyl = _cyl(bd, self.tab_hole_r, cut_h, center=(0.0, near_hole_y, cut_z))
        near_open = Solid.from_native(
            bd.Pos(0.0, near_hole_y - slot_len / 2.0, cut_z)
            * bd.Box(2.0 * self.tab_hole_r, slot_len, cut_h, align=align_min)
        )
        part = part.cut(near_cyl.union(near_open))

        # Rear (+Y) open-ended U-slot
        far_cyl = _cyl(bd, self.tab_hole_r, cut_h, center=(0.0, far_hole_y, cut_z))
        far_open = Solid.from_native(
            bd.Pos(0.0, far_hole_y + slot_len / 2.0, cut_z)
            * bd.Box(2.0 * self.tab_hole_r, slot_len, cut_h, align=align_min)
        )
        part = part.cut(far_cyl.union(far_open))
        return part

    def _add_collar(self, part: Solid, bd) -> Solid:
        """Low cylindrical boss centred at (0, 0) rising to ``body_height``."""
        if self.collar_height <= 1e-6:
            return part
        case_h = self.body_height - self.collar_height
        # Overlap 0.2 mm downward into main body for a clean boolean union.
        collar = _cyl(
            bd,
            self.collar_r,
            self.collar_height + 0.2,
            center=(0.0, 0.0, case_h - 0.2),
        )
        return part.union(collar)

    def _add_shaft(self, part: Solid, bd) -> Solid:
        """Ø 5.9 mm 25T spline stub rising above ``body_height`` with tip chamfer."""
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        shaft = (
            bd.Pos(0.0, 0.0, self.body_height - 0.2)
            * bd.Cylinder(
                radius=self.shaft_r,
                height=self.shaft_height + 0.2,
                align=align_min,
            )
        )
        ch = min(self._SHAFT_TIP_CHAMFER, self.shaft_height * 0.4)
        if ch > 1e-6:
            shaft = shaft.chamfer(
                ch,
                None,
                shaft.faces().sort_by(bd.Axis.Z)[-1].edges(),
            )
        return part.union(Solid.from_native(shaft))

    def _cut_shaft_bore(self, part: Solid, bd) -> Solid:
        """Central threaded M3 bore + small top mouth countersink at spline tip."""
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        tip_z = self.total_height
        bore_z0 = tip_z - self._SHAFT_BORE_DEPTH
        bore = _cyl(
            bd,
            self._SHAFT_BORE_R,
            self._SHAFT_BORE_DEPTH + 0.2,
            center=(0.0, 0.0, bore_z0),
        )
        part = part.cut(bore)

        cs_z0 = tip_z - self._SHAFT_BORE_CS_DEPTH
        # Extend cone 0.1 mm above tip_z at exact 45 deg to prevent coincident faces.
        cs = Solid.from_native(
            bd.Pos(0.0, 0.0, cs_z0)
            * bd.Cone(
                bottom_radius=self._SHAFT_BORE_R,
                top_radius=self._SHAFT_BORE_CS_R + 0.1,
                height=self._SHAFT_BORE_CS_DEPTH + 0.1,
                align=align_min,
            )
        )
        return part.cut(cs)

    @property
    def solid(self) -> Solid:
        return self._solid

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return a simplified, oversized solid for open-bottom cavity cuts.

        Clears both INJS2065 7 kg (upper case 6.30 mm above tab top) and
        INJS2065 PRO (6.35 mm above tab top) with a full-footprint 6.60 mm
        rectangular cavity (13.70 mm X width, 23.50 mm Y length under default
        ``cutter_clearance=0.30``) plus the extended spline cylinder.

        :param profile: Accepted to satisfy ``CutterProtocol``; cavity
            clearances are governed by ``cutter_clearance`` /
            ``extend_shaft_up``.
        """
        bd = require_build123d("Injs2065Servo")
        clearance = self.cutter_clearance

        # Asymmetric XY margins: +0.35 mm/side in X -> 13.70 mm cavity width
        # (X in [-6.85, +6.85]); +0.25 mm/end in Y -> Y_front = -11.65 mm in
        # mount world frame (preserving >= 0.95 mm C3 wall to front M2 screw);
        # +0.30 mm in Z -> 6.60 mm cavity roof above tab top (clears 7 kg 6.30
        # and PRO 6.35 mm).
        x_clr = clearance + 0.05
        y_clr = max(0.0, clearance - 0.05)
        bw = self.body_width + 2.0 * y_clr
        body_d = self.body_depth + 2.0 * x_clr
        bh = self.body_height + clearance

        z_min = -20.0
        body_h = bh - z_min
        # Keep cavity corner fillet <= 0.30 mm so even sharp-cornered CNC cases clear.
        cav_corner_r = min(self.corner_r, 0.30)

        part = rounded_box_b123d(
            body_d,
            bw,
            body_h,
            corner_r=cav_corner_r,
            center=(0.0, self._body_y_centre, z_min),
        )

        # Output spline clearance cylinder extending upward into host bore/pocket.
        shaft_h = self.shaft_height + clearance + 0.1 + self.extend_shaft_up
        shaft_stub = _cyl(
            bd,
            self.shaft_r + clearance,
            shaft_h,
            center=(0.0, 0.0, self.body_height - 0.1),
        )
        return part.union(shaft_stub)
