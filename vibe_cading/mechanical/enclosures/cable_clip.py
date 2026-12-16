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

"""Native ``build123d`` snap-in cable clip pilot (backend-agnostic public API).

Authors geometry lazily via ``build123d`` (zero ``cadquery`` dependency) and
exposes the standard backend-neutral :class:`~vibe_cading.geometry.Solid`
interface satisfying :class:`~vibe_cading.protocols.PartProtocol` and
:class:`~vibe_cading.protocols.CutterProtocol`.

Coordinate system
-----------------
* ``X = 0``: symmetry plane of the cable saddle, raised central stem, and
  mounting ears (``±X`` spans ``±(r_outer + flange_length)`` = ``±13.50 mm``
  at defaults).
* ``Y = 0``: flat rear mounting plane that fastens against the host enclosure
  wall. The mounting flange spans ``Y ∈ [0, flange_thickness]``, the raised
  central stem rises across ``Y ∈ [flange_thickness, flange_thickness + stem_height]``
  with S3 re-entrant fillets, and the circular C-clip saddle rises into ``+Y``
  centered at ``(0, flange_thickness + stem_height + r_outer)``.
* ``Z = 0``: flat print-bed bottom face (carrying a ``0.20 mm × 45°`` accepted
  B1 elephant's-foot chamfer at defaults); the clip extrudes upward along ``+Z``
  to ``Z = width`` so FDM perimeters run continuously around the C-clip flex arms.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid
    from vibe_cading.protocols import AssemblyPiece

# Half-length (mm) of horizontal through-cutters emitted by to_cutter().
_THROUGH_OVERCUT: float = 100.0
# Fixed central stem height (4 × 0.45 mm extrusion width) separating flange
# and saddle so S3 fillets leave straight stem wall and keep PLA strain < 1.5%.
_STEM_HEIGHT: float = 1.80


class CableClip:
    """Parametric snap-in C-saddle cable clip with dual screw-mounting ears.

    Parameters
    ----------
    cable_diameter:
        Nominal cable outer diameter in mm (``>= 2.0``; default ``6.0``).
        At ``cable_diameter == 2.0`` on ``fdm_standard``, pair with
        ``opening_ratio < 0.8696`` (e.g. ``0.80``) to keep positive retention.
    width:
        Extrusion height along ``+Z`` in mm (default ``10.0``).
    wall_thickness:
        C-clip arm wall thickness in mm (``>= 0.90``; default ``1.35`` = ``3e``).
    flange_thickness:
        Mounting flange thickness along ``+Y`` in mm (``>= 1.35``; default ``2.70``).
    flange_length:
        Mounting ear projection beyond ``r_outer`` on each ``±X`` side in mm
        (default ``9.0``).
    mount_hole_diameter:
        Nominal mounting-screw diameter in mm (``>= 0.0``; ``0.0`` omits bores;
        default ``3.0`` for M3).
    opening_ratio:
        Narrowest snap-in throat width divided by ``2 * r_inner``
        (``0.75 <= opening_ratio <= 0.94`` and strictly retaining
        ``2 * opening_ratio * r_inner < cable_diameter``; default ``0.88``).
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile` (``PRINT_PROFILE``
        env or ``"fdm_standard"``).
    """

    def __init__(
        self,
        cable_diameter: float = 6.0,
        width: float = 10.0,
        wall_thickness: float = 1.35,
        flange_thickness: float = 2.70,
        flange_length: float = 9.0,
        mount_hole_diameter: float = 3.0,
        opening_ratio: float = 0.88,
        profile: ProfileSpec = None,
    ) -> None:
        prof = resolve_profile(profile)

        if cable_diameter < 2.0:
            raise ValueError(
                f"cable_diameter must be >= 2.0 mm (got {cable_diameter})"
            )
        if wall_thickness < 0.90:
            raise ValueError(
                f"wall_thickness must be >= 0.90 mm (got {wall_thickness})"
            )
        if flange_thickness < 1.35:
            raise ValueError(
                f"flange_thickness must be >= 1.35 mm (got {flange_thickness})"
            )
        if mount_hole_diameter < 0.0:
            raise ValueError(
                f"mount_hole_diameter must be >= 0.0 mm (got {mount_hole_diameter})"
            )
        if not (0.75 <= opening_ratio <= 0.94):
            raise ValueError(
                f"opening_ratio must be in [0.75, 0.94] (got {opening_ratio})"
            )

        r_inner = cable_diameter / 2.0 + prof.free.radial
        if 2.0 * opening_ratio * r_inner >= cable_diameter:
            raise ValueError(
                "opening_ratio produces non-retaining throat "
                f"(2 * {opening_ratio} * {r_inner:.4f} = "
                f"{2.0 * opening_ratio * r_inner:.4f} >= cable_diameter {cable_diameter})"
            )

        d_hole = (
            mount_hole_diameter + 2.0 * prof.free.radial
            if mount_hole_diameter > 0.0
            else 0.0
        )
        if mount_hole_diameter > 0.0:
            min_width = d_hole * math.sqrt(2.0) + 2.4
            if width < min_width:
                raise ValueError(
                    f"width must be >= d_hole*sqrt(2) + 2.4 ({min_width:.3f} mm; "
                    f"got {width})"
                )
            min_flange_length = d_hole + 2.4
            if flange_length < min_flange_length:
                raise ValueError(
                    f"flange_length must be >= d_hole + 2.4 "
                    f"({min_flange_length:.3f} mm; got {flange_length})"
                )
        else:
            if width <= 0.0:
                raise ValueError(f"width must be > 0.0 mm (got {width})")
            if flange_length <= 0.0:
                raise ValueError(
                    f"flange_length must be > 0.0 mm (got {flange_length})"
                )

        self.cable_diameter: float = float(cable_diameter)
        self.width: float = float(width)
        self.wall_thickness: float = float(wall_thickness)
        self.flange_thickness: float = float(flange_thickness)
        self.flange_length: float = float(flange_length)
        self.mount_hole_diameter: float = float(mount_hole_diameter)
        self.opening_ratio: float = float(opening_ratio)
        self._profile: ProfileSpec = profile

        # Derived pure-math geometry dimensions (available with zero kernel import).
        self.r_inner: float = r_inner
        self.r_outer: float = r_inner + self.wall_thickness
        self.r_mid: float = r_inner + self.wall_thickness / 2.0
        self.r_tip: float = self.wall_thickness / 2.0
        self.stem_width: float = max(1.35, min(2.70, 1.2 * r_inner))
        self.stem_height: float = _STEM_HEIGHT
        self.y_center: float = self.flange_thickness + self.stem_height + self.r_outer
        self.r_fillet: float = min(0.80, 0.45 * self.stem_height)
        self.ear_x: float = self.r_outer + self.flange_length / 2.0
        self.half_x: float = self.r_outer + self.flange_length
        self.d_hole: float = d_hole
        self.bed_chamfer: float = min(
            0.20, max(0.0, (self.wall_thickness - 0.90) / 2.0)
        )

        sin_phi = (self.opening_ratio * self.r_inner + self.r_tip) / self.r_mid
        self.phi_tip_rad: float = math.asin(sin_phi)
        self.tip_cx: float = self.r_mid * math.sin(self.phi_tip_rad)
        self.tip_cy: float = self.y_center + self.r_mid * math.cos(self.phi_tip_rad)

        self._solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` for this clip instance."""
        return resolve_profile(self._profile)

    @property
    def solid(self) -> Solid:
        """Lazy-built cached backend-neutral :class:`Solid`."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _build(self) -> Solid:
        """Build the clip natively in ``build123d`` and wrap as :class:`Solid`."""
        try:
            import build123d as bd
        except ImportError as exc:
            raise ImportError(
                "CableClip requires the optional 'build123d' backend. "
                "Install it with: pip install 'build123d>=0.12,<1.0'"
            ) from exc

        from vibe_cading.geometry import Solid

        r_big = self.r_outer + self.wall_thickness + 5.0
        sin_p = math.sin(self.phi_tip_rad)
        cos_p = math.cos(self.phi_tip_rad)
        wx = r_big * sin_p
        wy = self.y_center + r_big * cos_p
        wy_top = self.y_center + r_big

        stem_half = self.stem_width / 2.0
        y_stem_top = self.y_center - math.sqrt(
            self.r_outer * self.r_outer - stem_half * stem_half
        )

        with bd.BuildSketch(bd.Plane.XY) as sk:
            # 1. C-clip saddle annulus with top angular opening cut out.
            with bd.Locations((0.0, self.y_center)):
                bd.Circle(self.r_outer)
                bd.Circle(self.r_inner, mode=bd.Mode.SUBTRACT)
            bd.Polygon(
                [
                    (0.0, self.y_center),
                    (wx, wy),
                    (wx, wy_top),
                    (-wx, wy_top),
                    (-wx, wy),
                ],
                align=None,
                mode=bd.Mode.SUBTRACT,
            )
            # 2. Full-round G1-tangent semicircular arm tips.
            with bd.Locations((self.tip_cx, self.tip_cy), (-self.tip_cx, self.tip_cy)):
                bd.Circle(self.r_tip)
            # 3. Mounting flange (Y in [0, flange_thickness]) and raised central stem.
            with bd.Locations((0.0, self.flange_thickness / 2.0)):
                bd.Rectangle(2.0 * self.half_x, self.flange_thickness)
            stem_y0 = self.flange_thickness / 2.0
            stem_y1 = self.y_center - self.r_inner - self.wall_thickness * 0.25
            with bd.Locations((0.0, (stem_y0 + stem_y1) / 2.0)):
                bd.Rectangle(self.stem_width, stem_y1 - stem_y0)

            # 4. S3 re-entrant stem fillets at stem-to-flange and stem-to-saddle corners.
            reentrant_verts = [
                v
                for v in sk.vertices()
                if abs(abs(v.X) - stem_half) < 0.05
                and (
                    abs(v.Y - self.flange_thickness) < 0.05
                    or abs(v.Y - y_stem_top) < 0.05
                )
            ]
            if reentrant_verts and self.r_fillet > 0.0:
                bd.fillet(reentrant_verts, radius=self.r_fillet)

        with bd.BuildPart() as bp:
            bd.extrude(sk.sketch, amount=self.width)

            # 5. Accepted B1 0.20 mm x 45 deg elephant's-foot chamfer on Z = 0 perimeter.
            if self.bed_chamfer > 0.0:
                bed_edges = [
                    e
                    for e in bp.part.edges()
                    if abs(e.bounding_box().min.Z) < 1e-4
                    and abs(e.bounding_box().max.Z) < 1e-4
                ]
                if bed_edges:
                    bd.chamfer(bed_edges, length=self.bed_chamfer)

            # 6. Dual 45-degree teardrop mounting bores along Y (apex toward +Z).
            if self.mount_hole_diameter > 0.0:
                r_h = self.d_hole / 2.0
                z_c = self.width / 2.0
                s45 = r_h / math.sqrt(2.0)
                z_apex = z_c + r_h * math.sqrt(2.0)

                # Sketch in XZ plane (Plane.XZ has local X=+X, local Y=+Z, normal=-Y).
                with bd.BuildSketch(bd.Plane.XZ.offset(1.0)) as hole_sk:
                    for ex in (-self.ear_x, self.ear_x):
                        with bd.Locations((ex, z_c)):
                            bd.Circle(r_h)
                        bd.Polygon(
                            [
                                (ex - s45, z_c + s45),
                                (ex, z_apex),
                                (ex + s45, z_c + s45),
                                (ex, z_c),
                            ],
                            align=None,
                        )
                # Plane.XZ normal points in -Y; extruding by -(flange_thickness + 2.0)
                # sweeps from Y = -1.0 through Y = flange_thickness + 1.0.
                bd.extrude(
                    hole_sk.sketch,
                    amount=-(self.flange_thickness + 2.0),
                    mode=bd.Mode.SUBTRACT,
                )

        result = Solid.from_native(bp)
        assert result.solid_count == 1, (
            f"CableClip expected 1 solid, got {result.solid_count}"
        )
        return result

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return horizontal mounting-screw through-cutters along ``Y ∈ [-100, +100]``.

        Applies two-tier profile precedence: call-time *profile* overrides
        constructor ``self._profile``, which overrides ``PRINT_PROFILE`` /
        ``"fdm_standard"``. Returns :meth:`Solid.empty` when
        ``mount_hole_diameter == 0``.
        """
        from vibe_cading.geometry import Solid

        prof = resolve_profile(self._profile if profile is None else profile)
        if self.mount_hole_diameter == 0.0:
            return Solid.empty()

        try:
            import build123d as bd
        except ImportError as exc:
            raise ImportError(
                "CableClip.to_cutter() requires the optional 'build123d' backend. "
                "Install it with: pip install 'build123d>=0.12,<1.0'"
            ) from exc

        r_hole = (self.mount_hole_diameter + 2.0 * prof.free.radial) / 2.0
        z_c = self.width / 2.0
        span = 2.0 * _THROUGH_OVERCUT

        with bd.BuildPart() as bp:
            for ex in (-self.ear_x, self.ear_x):
                with bd.Locations(
                    bd.Location((ex, 0.0, z_c), (90.0, 0.0, 0.0))
                ):
                    bd.Cylinder(radius=r_hole, height=span)

        return Solid.from_native(bp)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready demo showing the clip and its mounting cutters."""
        clip = cls(**kwargs)
        pieces: list[AssemblyPiece] = [(clip.solid, "cable_clip", "royalblue")]
        cutter = clip.to_cutter()
        if not cutter.is_empty:
            pieces.append((cutter, "mount_hole_cutters", "tomato"))
        return pieces
