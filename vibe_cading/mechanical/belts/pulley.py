# SPDX-License-Identifier: Apache-2.0

"""Generic parametric FDM timing pulley (native build123d).

Defaults to a symmetric 2-half design (``one_piece=False``) where each pulley
prints as TWO identical halves laid flange-down on ``Z = 0`` with zero
overhangs, zero bridges, full-thickness (0.80 mm) crisp 90 deg square flange
rims, and optional opposite-diagonal press-fit alignment pins with recessed
anti-squeeze-out glue pockets — the more robust choice for belt side-loads and
high-torque/RC drives.

Passing ``one_piece=True`` switches to a support-free monolithic one-piece
pulley with zero glue/assembly and mirror-symmetric ``<= 45 deg`` beveled outer
flanges (radial overhang capped to ``min(flange_radial_overhang,
flange_height)``, trading a thinner beveled rim edge for single-piece print
convenience).
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.gears.base import Gear
from vibe_cading.mechanical.gears.bore import Bore, DBore, HexBore, KeyedBore, RoundBore
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

from .spec import BeltProfileSpec, pulley_tooth_profile_2d

_API_RELATIONS = {
    "TimingPulley": {
        "related_classes": ["TechnicTimingPulley"],
        "mating_plane": (
            "Z=0 outer flange face (print bed); 2-piece half seam at Z=half_width, "
            "assembled pulley spans Z in [0, total_width]"
        ),
    },
}


class TimingPulley:
    """FDM-printable double-flanged timing pulley (2-half robust default, optional 1-piece).

    By default (``one_piece=False``), ``.solid`` is ONE printable symmetric half
    (``Z in [0, half_width]``, flange flat on ``Z = 0``, plus optional 1.20 mm
    tapered alignment pins and recessed glue-reservoir pockets on the mid-plane
    seam face) — print 2x and flip one half 180 deg for full-thickness 0.80 mm
    crisp 90 deg square flange rims (noticeably tougher against belt side-loads
    and impacts than beveled rims; recommended for RC / high-torque drives).

    With ``one_piece=True``, ``.solid`` is a single monolithic support-free
    pulley (``Z in [0, total_width]``) with zero glue/assembly, mirror-symmetric
    ``<= 45 deg`` beveled outer flanges (radial flare capped to
    ``min(flange_radial_overhang, flange_height)``, i.e. 0.80 mm at default
    spec), and short upper tooth-valley bridges (~2.7–3.0 mm chord at 4.0 mm
    pitch) — faster and more convenient for light-to-moderate loads, at the cost
    of a thinner beveled outer rim edge.

    Geometry is built lazily on first access to ``.solid`` so instantiation
    imports zero CAD kernels.

    Parameters
    ----------
    teeth:
        Number of pulley teeth (``>= 8``). Default 16.
    pitch:
        Timing belt pitch in mm. Default 4.0 mm (FDM HTD-4M).
    total_width:
        Full pulley width in mm. Default 7.60 mm (2 x 3.80 mm when split).
    bore:
        Central through-bore: a plain diameter ``float`` (equivalent to
        ``RoundBore(diameter)``), a composable :class:`Bore` instance
        (``RoundBore``, ``HexBore``, ``DBore``, ``KeyedBore``), or ``None``
        for a solid hub. ``DBore`` and ``KeyedBore`` are automatically
        oriented along ``+X`` so identical flipped halves stay aligned when
        ``one_piece=False``; custom :class:`Bore` subclasses should be
        symmetric across ``Y = 0`` for two-piece builds.
    belt_backing_thickness:
        Matching belt backing thickness in mm (sets pitch-line offset).
        Default 1.35 mm for TPU 95A.
    mating_pins:
        Whether to add two opposite-diagonal tapered alignment pins and two
        deeper glue-reservoir pockets on the mid-plane seam face when
        ``one_piece=False`` (automatically disabled when ``one_piece=True``).
        Default ``True``.
    profile:
        Manufacturing tolerance profile (used for press-fit mating pin
        pocket clearance and subclass bore clearances). Defaults to the
        active global profile.
    spec:
        Optional explicit :class:`BeltProfileSpec`. When provided, overrides
        ``pitch``, ``total_width``, and ``belt_backing_thickness``.
    one_piece:
        Choose between the robust two-piece split design and single-piece print
        convenience. When ``False`` (default), builds one printable symmetric
        half (``Z in [0, half_width]``) with crisp full-thickness 90 deg square
        flanges (print 2x — stronger flange rims for high-torque/RC drives).
        When ``True``, builds a single monolithic support-free pulley
        (``Z in [0, total_width]``) with zero glue and mirror-symmetric
        ``<= 45 deg`` beveled flanges (``flange_radius`` capped to
        ``tip_radius + min(flange_radial_overhang, flange_height)``, 0.80 mm at
        default spec; thinner rim edge; short ~2.7–3.0 mm upper tooth-valley
        bridges at 4.0 mm pitch, recommended for compact pitches <= 5 mm on
        calibrated FDM printers).
    """

    # Overlap inside flange so OCCT boolean union has zero coincident faces
    _UNION_OVERLAP: float = 0.05
    # Entry/exit overcut into open air for through-bore cutters
    _BORE_OVERCUT: float = 0.50
    # Minimum hub wall thickness between bore outer envelope and tooth groove root
    _MIN_HUB_WALL: float = 1.20
    # Minimum FDM 2-perimeter wall around mating pins/pockets (mm)
    _MIN_PIN_WALL: float = 0.90

    def __init__(
        self,
        teeth: int = 16,
        pitch: float = 4.0,
        total_width: float = 7.60,
        bore: float | Bore | None = None,
        belt_backing_thickness: float = 1.35,
        mating_pins: bool = True,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        one_piece: bool = False,
    ) -> None:
        self.teeth = int(teeth)
        if self.teeth < 8:
            raise ValueError(f"TimingPulley requires teeth >= 8, got {self.teeth}")

        self.bore = bore
        self.one_piece = bool(one_piece)
        self.mating_pins = False if self.one_piece else bool(mating_pins)
        self.spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        self.pitch = self.spec.pitch
        self.total_width = self.spec.total_width
        self._profile = resolve_profile(profile)

        self.pitch_radius = self.spec.pulley_pitch_radius(self.teeth)
        self.tip_radius = self.spec.pulley_tip_radius(self.teeth)
        self.root_radius = self.spec.pulley_root_radius(self.teeth)
        if self.one_piece and self.spec.flange_height > 0.0:
            # Cap flange radial overhang to flange_height so the 1-piece bevel stays <= 45 deg
            self.flange_radius = self.tip_radius + min(
                self.spec.flange_radial_overhang,
                self.spec.flange_height,
            )
        else:
            self.flange_radius = self.spec.pulley_flange_radius(self.teeth)

        self._validate_hub_geometry()
        self._solid: Solid | None = None

    def _bore_outer_radius(self) -> float:
        """Outer radial envelope of the central bore (mm) for wall/pin checks."""
        bore = self.bore
        if bore is None:
            return 0.0
        if isinstance(bore, (int, float)) and not isinstance(bore, bool):
            if bore <= 0.0:
                raise ValueError(f"bore diameter must be positive, got {bore}")
            return 0.5 * float(bore)
        if isinstance(bore, RoundBore):
            return 0.5 * bore.diameter
        if isinstance(bore, DBore):
            return 0.5 * bore.diameter
        if isinstance(bore, HexBore):
            return bore.across_flats / math.sqrt(3.0)
        if isinstance(bore, KeyedBore):
            return math.hypot(
                0.5 * bore.key_width,
                0.5 * bore.diameter + bore.key_depth,
            )
        if isinstance(bore, Bore):
            pts = bore.profile_2d()
            return max((math.hypot(x, y) for x, y in pts), default=0.0)
        raise TypeError(
            f"bore must be float, Bore, or None; got {type(bore).__name__}"
        )

    def _pin_inner_wall(self, r_circle: float, r_cut: float) -> float:
        """Radial wall between a 45-deg pocket of radius ``r_cut`` and the bore."""
        return (r_circle - r_cut) - self._bore_outer_radius()

    def _validate_hub_geometry(self) -> None:
        """Validate hub wall thickness and mating-pin radial/adjacent clearances."""
        r_bore = self._bore_outer_radius()
        wall = self.root_radius - r_bore
        if wall < self._MIN_HUB_WALL:
            raise ValueError(
                f"Pulley {self.teeth}T @ {self.pitch} mm pitch has root radius "
                f"{self.root_radius:.2f} mm, leaving only {wall:.2f} mm hub wall "
                f"outside bore radius {r_bore:.2f} mm (min {self._MIN_HUB_WALL:.2f} mm). "
                "Increase teeth/pitch or reduce bore."
            )
        if self.mating_pins:
            r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra = (
                self._mating_pin_geometry()
            )
            trap_r = r_pocket + trap_extra
            inner_wall = self._pin_inner_wall(r_circle, r_pocket)
            outer_wall = self.root_radius - (r_circle + r_pocket)
            # Adjacent pin (+45 deg) to pocket (-45 deg) center-to-center is r_circle * sqrt(2)
            adj_wall = r_circle * math.sqrt(2.0) - r_pin - trap_r
            if (
                inner_wall < self._MIN_PIN_WALL
                or outer_wall < self._MIN_PIN_WALL
                or adj_wall < self._MIN_PIN_WALL
            ):
                raise ValueError(
                    f"Not enough hub wall for mating_pins on {self.teeth}T pulley "
                    f"(bore_r={r_bore:.2f}, root_r={self.root_radius:.2f}, "
                    f"inner_wall={inner_wall:.2f}, outer_wall={outer_wall:.2f}, "
                    f"adj_wall={adj_wall:.2f}; min {self._MIN_PIN_WALL:.2f} mm). "
                    "Pass mating_pins=False, increase teeth, or use a smaller bore."
                )
            if d_pocket < h_pin + 0.10 or d_pocket >= self.spec.half_width - 0.40:
                raise ValueError(
                    f"Pulley half_width ({self.spec.half_width:.2f} mm) is too thin "
                    f"for mating_pins (h_pin={h_pin:.2f} mm, d_pocket={d_pocket:.2f} mm); "
                    "pass mating_pins=False or increase total_width."
                )

    def _mating_pin_geometry(self) -> tuple[float, float, float, float, float, float]:
        """Compute ``(r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra)``.

        Places 2 tapered locating pins across the center (``+45 / -135 deg``)
        and 2 deeper glue-reservoir pockets across the center (``-45 / +135 deg``)
        on the ``Z = half_width`` seam face. Flipping an identical second half
        180 deg seats both pins cleanly into the opposite pockets while leaving
        a bottom glue well + optional rim chamfer trap (scaled so wall stays
        ``>= _MIN_PIN_WALL``) so adhesive pools inside instead of squeezing out.
        """
        r_inner = self._bore_outer_radius()
        annulus = self.root_radius - r_inner
        r_mid = 0.5 * (r_inner + self.root_radius)
        r_circle = min(r_inner + 8.0, max(r_mid, r_inner + 1.50))
        if r_circle > self.root_radius - 1.50:
            r_circle = r_mid
        r_pin = min(1.10, max(0.68, 0.22 * annulus))
        r_pocket = r_pin + self._profile.press.radial
        h_pin = min(1.20, max(0.60, 0.45 * self.spec.half_width))
        d_pocket = min(h_pin + 0.60, self.spec.half_width - 0.60)
        min_pk_wall = min(
            self._pin_inner_wall(r_circle, r_pocket),
            self.root_radius - (r_circle + r_pocket),
            r_circle * math.sqrt(2.0) - r_pin - r_pocket,
        )
        # Keep the 1-layer mouth glue-trap bevel strictly >= _MIN_PIN_WALL everywhere
        trap_extra = min(0.25, max(0.0, min_pk_wall - self._MIN_PIN_WALL))
        if trap_extra < 0.08:
            trap_extra = 0.0
        return r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra

    def tooth_profile_2d(self) -> list[tuple[float, float]]:
        """Return polar-monotonic 2D ``(x, y)`` outline of the toothed section."""
        return pulley_tooth_profile_2d(self.teeth, self.spec)

    def _build_extra_cutters(self, height: float) -> list[Solid]:
        """Return through-bore and optional secondary cutters for ``height``.

        ``height`` is ``total_width`` for one-piece pulleys and ``half_width``
        for two-piece halves. Subclasses (e.g. ``TechnicTimingPulley``) override
        this hook to supply domain-specific bores and lightening/grid holes
        while reusing all flange, tooth, and mating-pin geometry.

        Note: ``DBore`` and ``KeyedBore`` orient their flat/keyway along ``+Y``
        by convention, which would invert to ``-Y`` when an identical second
        half is flipped 180 deg around ``X``. Rotating them -90 deg around ``Z``
        aligns the flat/keyway onto ``+X`` (symmetric across ``Y = 0``), so
        both mated halves share the exact same shaft orientation.
        """
        if self.bore is None:
            return []
        cutter = Gear.bore_cutter(
            self.bore,
            face_width=height,
            overcut=self._BORE_OVERCUT,
        )
        if isinstance(self.bore, (DBore, KeyedBore)):
            cutter = cutter.rotate("Z", -90.0)
        return [cutter]

    def _build_half(self) -> Solid:
        """Build one printable symmetric pulley half (``Z in [0, half_width]``)."""
        bd = require_build123d(type(self).__name__)
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        half_h = spec.half_width
        ov = self._UNION_OVERLAP

        # 1 & 2. Optional flat square flange on Z = 0 + toothed band up to Z = half_width
        pts = self.tooth_profile_2d()
        if spec.flange_height > 0.0:
            body = Solid.from_native(
                bd.Cylinder(
                    radius=self.flange_radius,
                    height=spec.flange_height,
                    align=align_min,
                )
            )
            z_tooth_lo = max(0.0, spec.flange_height - ov)
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, z_tooth_lo) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], z_tooth_lo)]
                )
            )
            toothed = Solid.from_native(
                bd.extrude(face, amount=half_h - z_tooth_lo, dir=(0, 0, 1))
            )
            body = body.union(toothed)
        else:
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, 0.0) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], 0.0)]
                )
            )
            body = Solid.from_native(
                bd.extrude(face, amount=half_h, dir=(0, 0, 1))
            )

        # 3. Anti-squeeze-out mating pins (+45, -135 deg) & glue-reservoir pockets
        #    (-45, +135 deg) on the Z = half_width seam face.
        if self.mating_pins:
            r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra = (
                self._mating_pin_geometry()
            )
            tip_ch = min(0.20, 0.3 * h_pin)
            for ang_deg in (45.0, -135.0):
                rad = math.radians(ang_deg)
                px, py = r_circle * math.cos(rad), r_circle * math.sin(rad)
                pin_base = Solid.from_native(
                    bd.Pos(px, py, half_h - ov)
                    * bd.Cylinder(
                        radius=r_pin,
                        height=(h_pin - tip_ch) + ov,
                        align=align_min,
                    )
                )
                pin_tip = Solid.from_native(
                    bd.Pos(px, py, half_h + h_pin - tip_ch)
                    * bd.Cone(
                        bottom_radius=r_pin,
                        top_radius=max(0.35, r_pin - tip_ch),
                        height=tip_ch,
                        align=align_min,
                    )
                )
                body = body.union(pin_base).union(pin_tip)

            trap_depth = 0.20
            trap_r = r_pocket + trap_extra
            for ang_deg in (-45.0, 135.0):
                rad = math.radians(ang_deg)
                px, py = r_circle * math.cos(rad), r_circle * math.sin(rad)
                pocket = Solid.from_native(
                    bd.Pos(px, py, half_h - d_pocket)
                    * bd.Cylinder(
                        radius=r_pocket,
                        height=d_pocket + 0.50,
                        align=align_min,
                    )
                )
                body = body.cut(pocket)
                if trap_extra > 0.0:
                    glue_trap = Solid.from_native(
                        bd.Pos(px, py, half_h - trap_depth)
                        * bd.Cone(
                            bottom_radius=r_pocket,
                            top_radius=trap_r,
                            height=trap_depth + 0.05,
                            align=align_min,
                        )
                    )
                    body = body.cut(glue_trap)

        # 4. Bore and any subclass secondary cutters
        for cutter in self._build_extra_cutters(half_h):
            body = body.cut(cutter)

        assert body.solid_count == 1, f"Expected single solid half, got {body.solid_count}"
        return body

    def _build_one_piece(self) -> Solid:
        """Build a monolithic support-free pulley (``Z in [0, total_width]``).

        Uses mirror-symmetric <= 45 deg beveled outer flanges so the full
        ``channel_height`` and existing belt compatibility stay unchanged while
        requiring zero supports and zero glue.
        """
        bd = require_build123d(type(self).__name__)
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        tot_w = spec.total_width
        fl_h = spec.flange_height
        ov = self._UNION_OVERLAP

        pts = self.tooth_profile_2d()
        if fl_h > 0.0:
            is_cyl_flange = math.isclose(self.flange_radius, self.tip_radius, abs_tol=1e-9)
            # 1. Bottom inward-tapering <= 45 deg flange (Z in [0, fl_h], zero overhang)
            if is_cyl_flange:
                bot_flange = Solid.from_native(
                    bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
                )
            else:
                bot_flange = Solid.from_native(
                    bd.Cone(
                        bottom_radius=self.flange_radius,
                        top_radius=self.tip_radius,
                        height=fl_h,
                        align=align_min,
                    )
                )
            # 2. Full-height toothed channel (Z in [fl_h - ov, tot_w - fl_h + ov])
            z_lo = max(0.0, fl_h - ov)
            z_hi = min(tot_w, tot_w - fl_h + ov)
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, z_lo) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], z_lo)]
                )
            )
            toothed = Solid.from_native(
                bd.extrude(face, amount=z_hi - z_lo, dir=(0, 0, 1))
            )
            # 3. Top outward-flaring <= 45 deg flange (Z in [tot_w - fl_h, tot_w])
            if is_cyl_flange:
                top_flange = Solid.from_native(
                    bd.Pos(0.0, 0.0, tot_w - fl_h)
                    * bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
                )
            else:
                top_flange = Solid.from_native(
                    bd.Pos(0.0, 0.0, tot_w - fl_h)
                    * bd.Cone(
                        bottom_radius=self.tip_radius,
                        top_radius=self.flange_radius,
                        height=fl_h,
                        align=align_min,
                    )
                )
            body = bot_flange.union(toothed).union(top_flange)
        else:
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, 0.0) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], 0.0)]
                )
            )
            body = Solid.from_native(
                bd.extrude(face, amount=tot_w, dir=(0, 0, 1))
            )

        # 4. Full-height bore and any subclass secondary cutters
        for cutter in self._build_extra_cutters(tot_w):
            body = body.cut(cutter)

        assert body.solid_count == 1, f"Expected single solid pulley, got {body.solid_count}"
        return body

    @property
    def solid(self) -> Solid:
        """Printable pulley solid (one half if ``one_piece=False``, full pulley if ``True``)."""
        if self._solid is None:
            self._solid = self._build_one_piece() if self.one_piece else self._build_half()
        return self._solid

    def assembled_halves(self) -> tuple[Solid, Solid]:
        """Return ``(bottom_half, top_half)`` mated symmetrically on ``Z in [0, total_width]``."""
        if self.one_piece:
            raise ValueError(
                "assembled_halves() is only valid for two-piece pulleys (one_piece=False); "
                "use .solid or .assembled_solid() for one_piece=True."
            )
        bottom = self.solid
        top = self.solid.rotate("X", 180.0).translate((0.0, 0.0, self.spec.total_width))
        return bottom, top

    def assembled_solid(self) -> Solid:
        """Return the full assembled pulley solid for inspection/interference checks."""
        if self.one_piece:
            return self.solid
        bottom, top = self.assembled_halves()
        return bottom.union(top)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show default 2-piece 16T & 24T halves alongside an optional 1-piece 16T pulley."""
        profile = kwargs.get("profile")
        p16 = cls(teeth=16, bore=5.0, profile=profile)
        p24 = cls(teeth=24, bore=5.0, profile=profile)
        p16_1p = cls(teeth=16, bore=5.0, profile=profile, one_piece=True)
        b16, t16 = p16.assembled_halves()
        return [
            (p16_1p.solid.translate((-30.0, 0.0, 0.0)), "16T_OnePiece", "steelblue"),
            (b16, "16T_TwoPiece_Bottom", "steelblue"),
            (t16, "16T_TwoPiece_Top", "cornflowerblue"),
            (p24.solid.translate((36.0, 0.0, 0.0)), "24T_TwoPiece_Half", "darkorange"),
        ]
