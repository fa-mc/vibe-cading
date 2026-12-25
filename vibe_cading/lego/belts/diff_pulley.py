# SPDX-License-Identifier: Apache-2.0

"""Parametric Lego 65414-coupled timing pulley generator (native build123d).

Composes the generic timing-pulley tooth profile (:mod:`vibe_cading.mechanical.belts.spec`)
with the reusable Lego 65414 differential housing coupler
(:class:`~vibe_cading.lego.cutters.TechnicDiff65414Coupler`) to generate a
support-free timing pulley (2-piece robust default, optional 1-piece print)
for any tooth count above the physical housing-wall lower bound (24T at default
4.0 mm pitch).
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.cutters.technic_diff_65414_coupler import (
    Lego65414InterfaceSpec,
    TechnicDiff65414Coupler,
)
from vibe_cading.mechanical.belts.spec import BeltProfileSpec, pulley_tooth_profile_2d
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


def _pulley_tooth_face_at(teeth: int, spec: BeltProfileSpec, z: float):
    """Build a build123d 2D Face for the pulley tooth profile at height ``z``."""
    bd = require_build123d("TechnicDiffTimingPulley")
    pts = pulley_tooth_profile_2d(teeth, spec)
    return bd.Face(
        bd.Wire.make_polygon(
            [bd.Vector(x, y, z) for x, y in pts]
            + [bd.Vector(pts[0][0], pts[0][1], z)]
        )
    )


_API_RELATIONS = {
    "TechnicDiffTimingPulley": {
        "related_classes": [
            "TechnicDiff65414Coupler",
            "TechnicBeltDrive",
            "TechnicTimingPulley",
        ],
        "mating_plane": (
            "Assembled Z in [0, 7.80] (Z=0 diff-facing flange, Z=2.80 65414 "
            "housing seat, Z=4.00 2-piece split, Z=7.80 outer face)"
        ),
    },
}


class TechnicDiffTimingPulley:
    """Parametric timing pulley coupled to the Lego 65414 differential housing.

    Combines :func:`~vibe_cading.mechanical.belts.spec.pulley_tooth_profile_2d`
    with :class:`~vibe_cading.lego.cutters.TechnicDiff65414Coupler` for any
    tooth count at or above :meth:`min_teeth` (default **24T** at 4.0 mm pitch).

    By default (``one_piece=False``), builds two flat-bed, support-free,
    zero-bridge printable halves with full-thickness 0.80 mm crisp 90 deg
    square flange rims (stronger against belt side-loads and RC impacts):

    - ``.inner_half`` (Part A, ``Z in [0.00, 4.00]``): diff-housing side with
      outer flange, toothed ring, 65414 cavity, three <= 45 deg snap-barb
      catch ledges, and three phase-keying notches.
    - ``.outer_half`` (Part B, ``Z_print in [0.00, 5.00]``): outer hub printed
      outer-face down with flange, toothed ring, pilot hub, glue-welled
      phase-keying lugs, free-spin output-axle bore, 6589 bevel-gear collar
      ring cut, and three 65414 snap/drive-tab through-slots.

    With ``one_piece=True``, ``.solid`` is a single support-free monolithic
    pulley printed outer-face down (``Z_p in [0.00, 7.80]``, zero glue,
    mirror-symmetric ``<= 45 deg`` beveled flanges capped to 0.80 mm flare,
    upward-widening stepped interior cavity, and three ~7.1–7.2 mm straight
    catch-ledge bridges across the top of the tab slots).

    Exposes ``.teeth``, ``.spec``, ``.flange_radius``, ``.one_piece``,
    ``.assembled_halves()`` (when ``one_piece=False``), and
    ``.assembled_solid()`` so instances plug directly into
    :func:`~vibe_cading.lego.belts.technic_belt_for_pulleys` and
    :meth:`~vibe_cading.lego.belts.TechnicBeltDrive.from_pulleys`.

    Geometry is built lazily so instantiation imports zero CAD kernels.

    Parameters
    ----------
    teeth:
        Number of pulley teeth. Must be ``>= min_teeth(...)`` (24T at default
        4.0 mm HTD-4M pitch so safe PETG/FDM walls clear the 65414 housing
        cavity, keyway notches, and snap-tab through-slots). Default 24.
    pitch:
        Timing belt pitch in mm. Default 4.0 mm (HTD-4M).
    belt_backing_thickness:
        Matching belt backing thickness in mm. Default 1.35 mm for TPU 95A.
    profile:
        Manufacturing tolerance profile. Defaults to active global profile.
    spec:
        Optional explicit :class:`BeltProfileSpec` whose ``total_width`` and
        ``flange_height`` match ``iface``.
    iface:
        Optional explicit :class:`Lego65414InterfaceSpec`.
    one_piece:
        Choose between the robust two-piece split design and single-piece print
        convenience. When ``False`` (default), splits into ``.inner_half`` +
        ``.outer_half`` with zero bridges and full-thickness 0.80 mm crisp
        90 deg square flange rims (recommended for heavy RC/high-torque drives).
        When ``True``, builds a single support-free printable solid
        (``.solid``, outer-face down) with zero glue, ``<= 45 deg`` beveled
        flanges (thinner rim edge, capped to 0.80 mm flare), and three
        ~7.1–7.2 mm straight snap-barb catch-ledge bridges.
    """

    MIN_TEETH: int = 24  # Lower bound at default 4.0 mm pitch
    _UNION_OVERLAP: float = 0.05

    def __init__(
        self,
        teeth: int = 24,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        iface: Lego65414InterfaceSpec | None = None,
        one_piece: bool = False,
    ) -> None:
        self.teeth = int(teeth)
        self.one_piece = bool(one_piece)
        self.iface = iface if iface is not None else Lego65414InterfaceSpec()
        self._profile = resolve_profile(profile)
        self.coupler = TechnicDiff65414Coupler(profile=self._profile, iface=self.iface)

        if spec is not None:
            if not math.isclose(spec.total_width, self.iface.total_width, abs_tol=1e-6):
                raise ValueError(
                    f"spec.total_width ({spec.total_width:.2f} mm) must match "
                    f"iface.total_width ({self.iface.total_width:.2f} mm)."
                )
            if not math.isclose(spec.flange_height, self.iface.flange_height, abs_tol=1e-6):
                raise ValueError(
                    f"spec.flange_height ({spec.flange_height:.2f} mm) must match "
                    f"iface.flange_height ({self.iface.flange_height:.2f} mm)."
                )
            self.spec = spec
        else:
            self.spec = BeltProfileSpec(
                pitch=float(pitch),
                total_width=self.iface.total_width,
                flange_height=self.iface.flange_height,
                belt_backing_thickness=float(belt_backing_thickness),
            )

        self.pitch = self.spec.pitch
        self.pitch_radius = self.spec.pulley_pitch_radius(self.teeth)
        self.tip_radius = self.spec.pulley_tip_radius(self.teeth)
        self.root_radius = self.spec.pulley_root_radius(self.teeth)
        if self.one_piece and self.spec.flange_height > 0.0:
            self.flange_radius = self.tip_radius + min(
                self.spec.flange_radial_overhang,
                self.spec.flange_height,
            )
        else:
            self.flange_radius = self.spec.pulley_flange_radius(self.teeth)

        min_req = self.min_teeth(
            pitch=self.spec.pitch,
            belt_backing_thickness=self.spec.belt_backing_thickness,
            profile=self._profile,
            spec=self.spec,
            iface=self.iface,
            one_piece=self.one_piece,
        )
        if self.teeth < min_req:
            raise ValueError(
                f"TechnicDiffTimingPulley requires teeth >= {min_req} at "
                f"pitch={self.spec.pitch} mm for safe 65414 housing walls "
                f"(got {self.teeth}T; root_radius={self.root_radius:.2f} mm, "
                f"min_outer_radius={self.coupler.min_outer_radius(one_piece=self.one_piece):.2f} mm)."
            )
        self.coupler.validate_outer_radius(
            self.root_radius,
            label=f"TechnicDiffTimingPulley({self.teeth}T @ {self.spec.pitch} mm)",
            one_piece=self.one_piece,
        )

        self._inner_half: Solid | None = None
        self._outer_half: Solid | None = None
        self._one_piece_solid: Solid | None = None

    @classmethod
    def min_teeth(
        cls,
        pitch: float = 4.0,
        belt_backing_thickness: float = 1.35,
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        iface: Lego65414InterfaceSpec | None = None,
        one_piece: bool = False,
    ) -> int:
        """Return the minimum safe tooth count clearing the 65414 differential coupler."""
        resolved_iface = iface if iface is not None else Lego65414InterfaceSpec()
        resolved_spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=resolved_iface.total_width,
                flange_height=resolved_iface.flange_height,
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        coupler = TechnicDiff65414Coupler(profile=profile, iface=resolved_iface)
        min_root_r = coupler.min_outer_radius(one_piece=one_piece)
        # root_radius(N) = N * P / (2*pi) - (pitch_line_offset + tip_clear + groove_depth)
        radial_deduction = (
            resolved_spec.pitch_line_offset
            + resolved_spec.tip_radial_clearance
            + resolved_spec.pulley_groove_depth
        )
        min_pitch_r = min_root_r + radial_deduction
        geo_min = max(8, math.ceil((2.0 * math.pi * min_pitch_r) / resolved_spec.pitch))
        # Enforce the 24T floor at default or smaller pitches (<= 4.0 mm)
        if resolved_spec.pitch <= 4.0 + 1e-9:
            return max(cls.MIN_TEETH, geo_min)
        return geo_min

    def _build_outer_blank_a(self) -> Solid:
        """Build Part A outer flange + toothed ring blank (``Z in [0, split_z]``)."""
        bd = require_build123d("TechnicDiffTimingPulley")
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP

        body = Solid.from_native(
            bd.Cylinder(
                radius=self.flange_radius,
                height=iface.flange_height,
                align=align_min,
            )
        )
        z_lo = max(0.0, iface.flange_height - ov)
        face = _pulley_tooth_face_at(self.teeth, self.spec, z_lo)
        toothed = Solid.from_native(
            bd.extrude(face, amount=iface.split_z - z_lo, dir=(0, 0, 1))
        )
        return body.union(toothed)

    def _build_outer_blank_b_print(self) -> Solid:
        """Build Part B outer flange + toothed ring blank (``Z_p in [0, total_width - split_z]``)."""
        bd = require_build123d("TechnicDiffTimingPulley")
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP
        z_p_split = iface.total_width - iface.split_z

        body = Solid.from_native(
            bd.Cylinder(
                radius=self.flange_radius,
                height=iface.flange_height,
                align=align_min,
            )
        )
        z_lo = max(0.0, iface.flange_height - ov)
        face = _pulley_tooth_face_at(self.teeth, self.spec, z_lo)
        toothed = Solid.from_native(
            bd.extrude(face, amount=z_p_split - z_lo, dir=(0, 0, 1))
        )
        return body.union(toothed)

    def _build_outer_blank_one_piece_print(self) -> Solid:
        """Build monolithic outer blank in print orientation (``Z_p in [0, total_width]``)."""
        bd = require_build123d("TechnicDiffTimingPulley")
        iface = self.iface
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP
        tot_w = iface.total_width
        fl_h = iface.flange_height

        if fl_h > 0.0:
            is_cyl_flange = math.isclose(self.flange_radius, self.tip_radius, abs_tol=1e-9)
            if is_cyl_flange:
                bot_fl = Solid.from_native(
                    bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
                )
                top_fl = Solid.from_native(
                    bd.Pos(0.0, 0.0, tot_w - fl_h)
                    * bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
                )
            else:
                bot_fl = Solid.from_native(
                    bd.Cone(
                        bottom_radius=self.flange_radius,
                        top_radius=self.tip_radius,
                        height=fl_h,
                        align=align_min,
                    )
                )
                top_fl = Solid.from_native(
                    bd.Pos(0.0, 0.0, tot_w - fl_h)
                    * bd.Cone(
                        bottom_radius=self.tip_radius,
                        top_radius=self.flange_radius,
                        height=fl_h,
                        align=align_min,
                    )
                )
            z_lo = max(0.0, fl_h - ov)
            z_hi = min(tot_w, tot_w - fl_h + ov)
            face = _pulley_tooth_face_at(self.teeth, self.spec, z_lo)
            toothed = Solid.from_native(
                bd.extrude(face, amount=z_hi - z_lo, dir=(0, 0, 1))
            )
            return bot_fl.union(toothed).union(top_fl)

        face = _pulley_tooth_face_at(self.teeth, self.spec, 0.0)
        return Solid.from_native(bd.extrude(face, amount=tot_w, dir=(0, 0, 1)))

    @property
    def inner_half(self) -> Solid:
        """Printable Part A (housing side, ``Z in [0, split_z]``; two-piece mode only)."""
        if self.one_piece:
            raise ValueError(
                "inner_half is only valid for two-piece diff pulleys (one_piece=False); "
                "use .solid for one_piece=True."
            )
        if self._inner_half is None:
            self._inner_half = self.coupler.couple_inner_half(
                self._build_outer_blank_a()
            )
        return self._inner_half

    @property
    def outer_half(self) -> Solid:
        """Printable Part B (outer hub, ``Z_print in [0, total_width - web_seat_z]``; two-piece mode only)."""
        if self.one_piece:
            raise ValueError(
                "outer_half is only valid for two-piece diff pulleys (one_piece=False); "
                "use .solid for one_piece=True."
            )
        if self._outer_half is None:
            self._outer_half = self.coupler.couple_outer_half(
                self._build_outer_blank_b_print()
            )
        return self._outer_half

    def assembled_halves(self) -> tuple[Solid, Solid]:
        """Return ``(part_a, part_b_assembled)`` seated on ``Z in [0, total_width]``."""
        if self.one_piece:
            raise ValueError(
                "assembled_halves() is only valid for two-piece diff pulleys (one_piece=False); "
                "use .solid (print) or .assembled_solid() (assembly) for one_piece=True."
            )
        return self.inner_half, self.coupler.assemble_outer_half(self.outer_half)

    def assembled_solid(self) -> Solid:
        """Return the full assembled diff pulley solid in assembly coords ``Z in [0, total_width]``."""
        if self.one_piece:
            return self.coupler.assemble_one_piece(self.solid)
        part_a, part_b_asm = self.assembled_halves()
        return part_a.union(part_b_asm)

    @property
    def solid(self) -> Solid:
        """Printable solid when ``one_piece=True`` (outer-face down); assembled solid when ``False``."""
        if self.one_piece:
            if self._one_piece_solid is None:
                self._one_piece_solid = self.coupler.couple_one_piece(
                    self._build_outer_blank_one_piece_print()
                )
            return self._one_piece_solid
        return self.assembled_solid()

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show printable Part A, printable Part B, and assembled 24T diff pulley."""
        diff = cls(teeth=24, profile=kwargs.get("profile"))
        part_a, part_b_asm = diff.assembled_halves()
        return [
            (diff.inner_half.translate((-38.0, 0.0, 0.0)), "Diff_24T_PartA_Print", "darkorange"),
            (diff.outer_half.translate((38.0, 0.0, 0.0)), "Diff_24T_PartB_Print", "goldenrod"),
            (part_a, "Diff_24T_Assembled_PartA", "darkorange"),
            (part_b_asm, "Diff_24T_Assembled_PartB", "goldenrod"),
        ]
