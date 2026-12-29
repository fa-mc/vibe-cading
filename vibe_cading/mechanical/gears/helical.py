# SPDX-License-Identifier: Apache-2.0

"""HelicalGear — parametric involute helical gear (single or double helix).

Inherits from :class:`SpurGear`.  The 2D toothed cross-section comes from
:meth:`Gear.gear_blank_with_teeth_2d` (per Phase 6 §T6.7); the only
helical-specific bit is replacing straight extrusion with a helical sweep
along Z via ``BRepOffsetAPI_MakePipeShell`` (falling back to straight
extrusion when ``twist_deg ≈ 0``).

Setting ``double_helix=True`` produces a *herringbone* gear: two opposite-hand
helical halves of ``face_width / 2`` meeting at a chevron apex on the
mid-plane.  The mirrored hand cancels the axial thrust that a single helix
generates, which is the whole point of a double-helical gear.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.protocols import AssemblyPiece

from .base import Gear
from .bore import Bore
from .spur import SpurGear


class HelicalGear(SpurGear):
    """Parametric involute helical gear.

    Parameters
    ----------
    module : float
        Normal module (mm). Standard values: 0.5, 1, 1.5, 2...
    teeth : int
        Number of teeth.
    face_width : float
        Axial thickness (mm).
    helix_angle : float
        Helix angle in degrees. Positive for right-hand, negative for left-hand.
        For ``double_helix=True`` the sign sets the hand of the *bottom* half;
        the top half is always the mirror image.
    bore : float | Bore | None
        Central through-bore (see :class:`SpurGear`).
    pressure_angle : float
        Normal pressure angle in degrees. Default 20°.
    n_flank : int
        Number of points per flank.
    double_helix : bool
        When ``True``, build a herringbone (double-helical) gear: two
        opposite-hand halves of ``face_width / 2`` meeting at a chevron apex
        on the mid-plane.  Default ``False`` (single helix).
    profile_shift : float
        Dimensionless normal profile shift coefficient ``x_n`` (ISO 21771;
        converted to transverse shift ``x_t = x_n * cos(helix_angle)``).
        Default ``0.0``.
    """

    def __init__(
        self,
        module: float,
        teeth: int,
        face_width: float,
        helix_angle: float,
        bore: float | Bore | None = None,
        pressure_angle: float = 20.0,
        n_flank: int = 32,
        double_helix: bool = False,
        profile_shift: float = 0.0,
    ) -> None:
        self.normal_module = float(module)
        self.helix_angle = float(helix_angle)
        self.normal_pressure_angle = float(pressure_angle)
        self.double_helix = bool(double_helix)
        self.normal_profile_shift = float(profile_shift)

        # Calculate transverse properties — the 2D cross-section uses the
        # transverse module and transverse pressure angle, then we twist
        # the extrusion to produce the helix.
        beta_rad = math.radians(self.helix_angle)
        transverse_module = self.normal_module / math.cos(beta_rad)
        transverse_profile_shift = self.normal_profile_shift * math.cos(beta_rad)

        # tan(alpha_t) = tan(alpha_n) / cos(beta)
        tan_alpha_t = (
            math.tan(math.radians(self.normal_pressure_angle))
            / math.cos(beta_rad)
        )
        transverse_pressure_angle = math.degrees(math.atan(tan_alpha_t))

        super().__init__(
            module=transverse_module,
            teeth=teeth,
            face_width=face_width,
            bore=bore,
            pressure_angle=transverse_pressure_angle,
            n_flank=n_flank,
            profile_shift=transverse_profile_shift,
        )

    def _twist_over(self, height: float) -> float:
        """Helix twist (degrees) accumulated over an axial *height*.

        twist = 360 * height * tan(beta) / (pi * d)  where d = m_t * z is the
        transverse pitch diameter.  Derived from the helix lead so the tooth
        rotation matches the requested helix angle.
        """
        d = self.pitch_radius * 2.0
        return (
            360.0
            * float(height)
            * math.tan(math.radians(self.helix_angle))
            / (math.pi * d)
        )

    def _twist_extrude(
        self, pts: list[tuple[float, float]], height: float, twist_deg: float
    ) -> Solid:
        """Extrude a closed 2D polyline along +Z with total rotation *twist_deg*."""
        bd = require_build123d("HelicalGear")
        outer = bd.Wire.make_polygon([(x, y, 0.0) for (x, y) in pts], close=True)
        if abs(twist_deg) < 1e-9:
            return Solid.from_native(bd.extrude(bd.Face(outer), amount=height))

        from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

        spine = bd.Wire([bd.Edge.make_line((0.0, 0.0, 0.0), (0.0, 0.0, height))])
        pitch = (360.0 / abs(twist_deg)) * height
        aux = bd.Wire(
            [
                bd.Edge.make_helix(
                    pitch=pitch,
                    height=height,
                    radius=1.0,
                    lefthand=(twist_deg < 0.0),
                )
            ]
        )
        ps = BRepOffsetAPI_MakePipeShell(spine.wrapped)
        ps.SetMode(aux.wrapped, False)
        ps.Add(outer.wrapped)
        ps.Build()
        ps.MakeSolid()
        return Solid(ps.Shape())

    def _build(self) -> Solid:
        pts = Gear.gear_blank_with_teeth_2d(
            module=self.module,
            teeth=self.teeth,
            pressure_angle=self.pressure_angle,
            n_flank=self._n_flank,
            profile_shift=self.profile_shift,
        )

        if self.double_helix:
            # Herringbone: bottom half twists +twist over face_width/2; the top
            # half is the bottom mirrored across the mid-plane, giving the
            # opposite hand.  The two halves share an identical cross-section at
            # the mid-plane (Z = half_h).
            #
            # Sew the exterior boundary faces directly (omitting the two
            # internal planar mid-plane caps) instead of calling
            # ``bottom.union(top)``: OCCT's general 3D boolean fuse across a
            # coplanar ~1,300-edge B-spline boundary is O(N^2) (~44 s), whereas
            # sewing + ShapeFix_Solid produces the mathematically identical
            # closed solid (<1e-10 mm^3 volume delta) ~6x faster.
            from OCP.BRepAdaptor import BRepAdaptor_Surface
            from OCP.BRepBuilderAPI import (
                BRepBuilderAPI_MakeSolid,
                BRepBuilderAPI_Sewing,
            )
            from OCP.GeomAbs import GeomAbs_Plane
            from OCP.ShapeFix import ShapeFix_Solid
            from OCP.TopAbs import TopAbs_FACE
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopoDS import TopoDS

            half_h = self.face_width / 2.0
            bottom = self._twist_extrude(pts, half_h, self._twist_over(half_h))
            top = bottom.mirror("XY", origin=(0.0, 0.0, half_h))

            sew = BRepBuilderAPI_Sewing(1e-6)
            mid_tol = min(1e-4, half_h * 0.1)
            for half in (bottom, top):
                exp = TopExp_Explorer(half.to_ocp(), TopAbs_FACE)
                while exp.More():
                    face = TopoDS.Face_s(exp.Current())
                    exp.Next()
                    if BRepAdaptor_Surface(face).GetType() == GeomAbs_Plane:
                        bb = Solid(face).bounding_box()
                        if (
                            abs(bb.zmin - half_h) < mid_tol
                            and abs(bb.zmax - half_h) < mid_tol
                        ):
                            continue
                    sew.Add(face)
            sew.Perform()
            shell = TopoDS.Shell_s(sew.SewedShape())
            solid_shape = BRepBuilderAPI_MakeSolid(shell).Solid()
            fixer = ShapeFix_Solid(solid_shape)
            fixer.Perform()
            gear = Solid(fixer.Solid())
        else:
            gear = self._twist_extrude(
                pts, self.face_width, self._twist_over(self.face_width)
            )

        if self.bore is not None:
            gear = gear.cut(Gear.bore_cutter(self.bore, self.face_width))

        return gear

    # ------------------------------------------------------------------
    # Crossed-axis ("screw" gear) meshing — posing helpers.
    #
    # Crossed helical gears are ordinary single-helical gears whose shafts
    # are skew (typically 90°) rather than parallel.  "Crossed" is therefore
    # purely a *posing* relationship — the single-gear ``solid`` is unchanged
    # — so these live on the meshing layer, not the constructor.  The mesh
    # condition differs from the parallel case: crossed gears must share the
    # same *normal* module and *normal* pressure angle, but may have different
    # helix angles (hence different transverse modules), so the base-class
    # ``center_distance_to`` / ``mesh_with`` (which assume equal transverse
    # module on parallel axes) cannot be reused.  See
    # ``docs/design_plans/2026-06-26-crossed-helical-mesh_design.md``.
    # ------------------------------------------------------------------

    def _assert_crossed_meshable(self, other: "HelicalGear") -> None:
        """Validate that *other* can form a crossed-helical pair with *self*.

        The single source of truth for the crossed mesh condition: *other*
        must be a :class:`HelicalGear` (a spur/rack gear has no helix and
        cannot screw-mesh) sharing the same normal module and normal
        pressure angle.  Helix angles may differ — that is what sets the
        shaft angle.
        """
        if not isinstance(other, HelicalGear):
            raise TypeError(
                "crossed_mesh_with requires a HelicalGear; got "
                f"{type(other).__name__}. Crossed-axis meshing is defined "
                "for single-helical (screw) gears."
            )
        # Compare the *normal* inputs (user-supplied, usually exact); abs_tol
        # mirrors from_iso and avoids float-equality brittleness.
        if not math.isclose(
            self.normal_module, other.normal_module, rel_tol=0, abs_tol=1e-9
        ):
            raise ValueError(
                "Crossed gears must share the same NORMAL module to mesh; got "
                f"{self.normal_module} vs {other.normal_module}."
            )
        if not math.isclose(
            self.normal_pressure_angle,
            other.normal_pressure_angle,
            rel_tol=0,
            abs_tol=1e-9,
        ):
            raise ValueError(
                "Crossed gears must share the same NORMAL pressure angle to "
                f"mesh; got {self.normal_pressure_angle} vs "
                f"{other.normal_pressure_angle}."
            )

    def _derived_shaft_angle(self, other: "HelicalGear") -> float:
        """Shaft angle Σ (degrees) for the crossed pair, from the helix angles.

        Same hand (signs of the two helix angles agree) → ``Σ = |β₁| + |β₂|``;
        opposite hand → ``Σ = ||β₁| − |β₂||``.  This is the standard
        crossed-helical relation; the common Σ = 90° case falls out of e.g.
        45°+45° or 60°+30° same-hand pairs.
        """
        b1, b2 = self.helix_angle, other.helix_angle
        same_hand = (b1 >= 0) == (b2 >= 0)
        if same_hand:
            return abs(b1) + abs(b2)
        return abs(abs(b1) - abs(b2))

    def crossed_center_distance_to(self, other: "HelicalGear") -> float:
        """Common-perpendicular centre distance for a crossed-helical pair.

        ``a = r₁ + r₂ + (x_n1 + x_n2) · m_n`` — the sum of the two *transverse*
        pitch radii plus the combined normal profile shift (reducing to exact
        ``r₁ + r₂`` when ``x_n1 + x_n2 == 0``), measured along the common
        perpendicular between the skew shaft axes.  Adding the full combined
        normal shift is slightly conservative for positive-shifted crossed
        pairs and prevents flank interpenetration at the point-contact mesh.
        Validates the crossed mesh condition (equal normal module / normal
        pressure angle) rather than the parallel one (equal *transverse*
        module), which crossed gears legitimately violate.  Distinct from the
        base :meth:`Gear.center_distance_to`, which is the coplanar
        centre-to-centre distance for a *parallel*-axis pair.
        """
        self._assert_crossed_meshable(other)
        base_cd = self.pitch_radius + other.pitch_radius
        x_sum = self.normal_profile_shift + other.normal_profile_shift
        if abs(x_sum) < 1e-12:
            return base_cd
        cd = base_cd + x_sum * self.normal_module
        if cd <= 0.0:
            raise ValueError(
                f"Combined normal profile shift ({x_sum:.4f}) yields "
                f"non-positive crossed center distance ({cd:.4f} mm)."
            )
        return cd

    def crossed_mesh_with(
        self,
        other: "HelicalGear",
        *,
        shaft_angle: float | None = None,
        phase: float = 0.0,
    ) -> tuple[Solid, Solid]:
        """Pose ``self`` and ``other`` as a crossed-axis (screw) gear pair.

        ``self`` is left at the origin with its axis along +Z; ``other`` is
        spun about its own axis, tilted so its shaft crosses ``self``'s at the
        shaft angle, and translated out to the mesh line.  Returns
        ``(self_solid, other_solid)`` for visualisation/layout — like
        :meth:`Gear.mesh_with`, this is a static pose, not a motion sim
        (crossed-helical contact is point-contact).

        Parameters
        ----------
        other
            The meshing :class:`HelicalGear`.  Must share ``self``'s normal
            module and normal pressure angle.  Crossed pairs are normally
            same-hand single-helical; a ``double_helix`` gear has a valid axis
            and is not blocked, but is an unusual crossed configuration.
        shaft_angle
            Shaft angle Σ in degrees.  ``None`` (default) auto-derives Σ from
            the two helix angles (see :meth:`_derived_shaft_angle`); a supplied
            value is used verbatim for the pose (e.g. force an idealised 90°
            for a tidy layout).
        phase
            Extra CCW degrees about ``other``'s own axis for fine alignment.
        """
        self._assert_crossed_meshable(other)
        sigma = (
            self._derived_shaft_angle(other)
            if shaft_angle is None
            else float(shaft_angle)
        )
        cd = self.crossed_center_distance_to(other)

        # Half-tooth-pitch offset so a tooth pocket faces self's tip. Unlike
        # the parallel mesh this carries NO 180° flip — crossed gears engage
        # point-contact on skew axes, not the opposite-sense rotation of a
        # parallel external pair. This term is a visual alignment nicety only,
        # not a kinematic guarantee.
        half_pitch_flip = 180.0 / other.teeth

        # Order is fixed: spin about other's own +Z axis (phase), THEN tilt the
        # shaft about +X by Σ (swinging the axis from +Z toward −Y), THEN
        # translate out along +X. Both rotations pass through the origin while
        # the gear is still centred there, so `phase` stays a clean spin about
        # other's own axis regardless of Σ.
        other_solid = (
            other.solid
            .rotate("Z", half_pitch_flip + float(phase))
            .rotate("X", sigma)
            .translate((cd, 0.0, 0.0))
        )
        return self.solid, other_solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Single, double-helix, and a crossed-axis (screw) pair side by side."""
        single = cls(module=2, teeth=20, face_width=15, helix_angle=30, bore=5)
        double = cls(
            module=2, teeth=20, face_width=15, helix_angle=30, bore=5,
            double_helix=True,
        )
        # Crossed-axis pair: two 45° gears meshing at a 90° shaft angle.
        cross_a = cls(module=2, teeth=18, face_width=12, helix_angle=45, bore=5)
        cross_b = cls(module=2, teeth=18, face_width=12, helix_angle=45, bore=5)
        pa, pb = cross_a.crossed_mesh_with(cross_b)
        off = (0.0, -80.0, 0.0)  # shift the pair clear of the single/double row
        return [
            (single.solid.translate((-25.0, 0.0, 0.0)), "Single helix", "gold"),
            (double.solid.translate((25.0, 0.0, 0.0)), "Double helix", "royalblue"),
            (pa.translate(off), "Crossed (driver)", "seagreen"),
            (pb.translate(off), "Crossed (driven)", "darkorange"),
        ]
