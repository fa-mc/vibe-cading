# SPDX-License-Identifier: Apache-2.0

"""Parametric two-piece 3D-printable threaded storage container (jar + screw lid).

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``) returning named colored pieces ``"Jar Body"`` and
``"Screw Lid"`` with a vertical ``+Z`` explosion vector on ``"Screw Lid"``.

Coordinate system
-----------------
* Centered radially on ``(0, 0)`` around the coaxial ``+Z`` thread axis.
* ``Z = 0``: flat print-bed bottom face of ``"Jar Body"`` (with a subtle B1
  elephant's-foot chamfer).
* ``Z = shoulder_z``: stepped jar shoulder where the outer silhouette steps
  inward to the threaded neck so the seated ``"Screw Lid"`` sits flush at
  ``outer_diameter``.
* ``Z = height``: flat exterior top cap face of ``"Screw Lid"``.
* ``"Jar Body"`` prints upright on ``Z = 0`` and ``"Screw Lid"`` prints
  inverted on its flat top cap (:meth:`lid_print_solid`), printing support-free
  at standard container proportions thanks to symmetric 45-degree FDM
  trapezoidal threads (``42.0°`` overhang from vertical) and an internal
  ``42.0°`` conical neck transition inside the jar cavity.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.mechanical.threads import (
    FDM_TRAPEZOIDAL_FLANK_DEG,
    ScrewThread,
    ThreadClearance,
    ThreadSpec,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Assembly, Solid
    from vibe_cading.protocols import AssemblyPiece

_MIN_WALL_THICKNESS: float = 1.2
_MIN_NECK_INNER_RADIUS: float = 4.0

_API_RELATIONS = {
    "ThreadedContainer": {
        "assembly_members": [],
        "related_classes": [
            "vibe_cading.mechanical.enclosures.knob.RibbedKnob",
            "vibe_cading.mechanical.threads.spec.ThreadSpec",
            "vibe_cading.mechanical.threads.thread.ScrewThread",
        ],
        "mating_plane": (
            "Centered in XY around +Z thread axis; Jar Body print-bed base on "
            "Z=0; Screw Lid sits flush with outer_diameter above stepped jar "
            "shoulder with assembled top face at Z=height"
        ),
    },
}


def _require_positive_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive finite number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return fval


class ThreadedContainer:
    """Parametric two-piece screw-top cylindrical jar with 45-degree FDM threads.

    Generates a flush-silhouette ``"Jar Body"`` (stepped externally threaded
    neck, smooth interior cavity with support-free conical shoulder transition,
    and B1 bottom chamfer) mated to a ``"Screw Lid"`` (matching internal
    trapezoidal thread, solid top cap, and optional printable vertical grip
    ribs inspired by :class:`~vibe_cading.mechanical.enclosures.knob.RibbedKnob`).

    Parameters
    ----------
    outer_diameter:
        Nominal outer diameter of both the jar body and flush screw lid in mm
        (default ``55.0``).
    height:
        Overall assembled height from jar base (``Z = 0``) to lid top face
        (``Z = height``) in mm (default ``65.0``).
    wall_thickness:
        Nominal shell wall thickness in mm (``>= 1.2``; default ``2.4``).
    thread_pitch:
        Coarse FDM-friendly 45-degree trapezoidal thread pitch in mm
        (default ``3.0``). Minimum valid pitch depends on *profile* (typically
        ``>= 2.0 mm`` on FDM profiles such as ``"fdm_standard"`` / ``"petg"``
        so clearance stays below 75% of thread depth, down to ``> 1.25 mm``
        geometrically on tight ``"resin_precise"`` / ``"cnc"`` profiles).
    knurled_lid:
        When ``True`` (default), adds crisp vertical straight-knurl grip flutes
        with 42-degree end bevels around the screw lid exterior.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        outer_diameter: float = 55.0,
        height: float = 65.0,
        wall_thickness: float = 2.4,
        thread_pitch: float = 3.0,
        knurled_lid: bool = True,
        profile: ProfileSpec = None,
    ) -> None:
        od = _require_positive_float("outer_diameter", outer_diameter)
        h = _require_positive_float("height", height)
        wt = _require_positive_float("wall_thickness", wall_thickness)
        pitch = _require_positive_float("thread_pitch", thread_pitch)

        if not isinstance(knurled_lid, bool):
            raise ValueError(f"knurled_lid must be a bool (got {knurled_lid!r})")
        if wt < _MIN_WALL_THICKNESS - 1e-9:
            raise ValueError(
                f"wall_thickness must be >= {_MIN_WALL_THICKNESS} mm for printable "
                f"container walls (got {wt})"
            )

        prof = resolve_profile(profile)
        r_outer = 0.5 * od

        # Reserve consistent lid grip-rib + backing-wall radial budget so
        # knurled and smooth lids remain mechanically interchangeable on the
        # same jar body while guaranteeing sturdy wall behind thread roots.
        rib_depth = min(0.70, 0.25 * wt)
        lid_backing_wall = max(1.2, 0.75 * wt)
        lid_radial_budget = rib_depth + lid_backing_wall
        r_int_major_target = r_outer - lid_radial_budget

        # Probe pure-math clearance & thread depth (independent of major_d) first.
        probe_d = max(10.0, od)
        probe_spec = ThreadSpec.fdm_trapezoidal(probe_d, pitch)
        probe_dims = probe_spec.clearance(prof, include_axial=True)
        r_thread_major = r_int_major_target - probe_dims.radial_clearance
        thread_major_d = 2.0 * r_thread_major
        if thread_major_d <= 6.0:
            raise ValueError(
                f"outer_diameter={od:.2f} mm is too small for wall_thickness={wt:.2f} mm "
                f"and thread_pitch={pitch:.2f} mm (derived thread major diameter "
                f"{thread_major_d:.2f} mm <= 6.0 mm)"
            )

        thread_spec = ThreadSpec.fdm_trapezoidal(thread_major_d, pitch)
        thread_dims = thread_spec.clearance(prof, include_axial=True)
        r_thread_root = 0.5 * thread_spec.minor_diameter
        r_body_inner = r_outer - wt
        neck_wall = max(1.2, 0.75 * wt)
        r_neck_inner = min(r_body_inner, r_thread_root - neck_wall)
        if r_neck_inner < _MIN_NECK_INNER_RADIUS:
            raise ValueError(
                f"outer_diameter={od:.2f} mm leaves neck inner radius "
                f"{r_neck_inner:.2f} mm < {_MIN_NECK_INNER_RADIUS:.1f} mm for "
                f"wall_thickness={wt:.2f} mm and thread_pitch={pitch:.2f} mm; "
                "increase outer_diameter or reduce wall_thickness/thread_pitch"
            )

        # Axial stack-up from jar floor (Z=0) to lid top (Z=height).
        floor_t = max(wt, 2.0)
        cap_t = max(wt, 2.4)
        gap_z = (
            float(prof.free.axial)
            if float(prof.free.axial) > 0.0
            else max(0.02, float(prof.free.radial))
        )
        neck_collar_h = max(0.6, 0.25 * pitch, gap_z + 0.4)

        cone_slope = math.tan(math.radians(FDM_TRAPEZOIDAL_FLANK_DEG))
        inner_cone_h = max(0.0, (r_body_inner - r_neck_inner) * cone_slope)
        neck_stub_band = 1.2 if inner_cone_h > 0.0 else 0.0
        min_body_cavity_h = max(4.0, inner_cone_h + neck_stub_band + 1.0)

        min_thread_len = 2.0 * pitch
        target_thread_len = 3.0 * pitch
        avail_thread_h = h - floor_t - min_body_cavity_h - neck_collar_h - cap_t - gap_z
        if avail_thread_h < min_thread_len - 1e-9:
            min_h_req = (
                floor_t + min_body_cavity_h + neck_collar_h + min_thread_len + cap_t + gap_z
            )
            raise ValueError(
                f"height={h:.2f} mm is too short for floor + cavity + >=2.0 thread "
                f"turns + lid cap (need height >= {min_h_req:.2f} mm)"
            )
        thread_len = min(target_thread_len, avail_thread_h)

        z_lid_ceiling = h - cap_t
        z_neck_top = z_lid_ceiling - gap_z
        z_thread_bot = z_neck_top - thread_len
        z_shoulder = z_thread_bot - neck_collar_h
        z_lid_bot = z_shoulder + gap_z
        lid_h = h - z_lid_bot

        # Knurl rib layout (crisp tactile ~4.8 mm circumferential pitch,
        # 2-segment straight-knurl flutes for fast booleans & compact mesh).
        rib_count = max(20, min(48, round(math.pi * od / 4.8)))

        self.outer_diameter: float = od
        self.height: float = h
        self.wall_thickness: float = wt
        self.thread_pitch: float = pitch
        self.knurled_lid: bool = knurled_lid
        self._profile: ToleranceProfile = prof

        # Pure-math derived dimensions.
        self.outer_radius: float = r_outer
        self.body_inner_radius: float = r_body_inner
        self.neck_inner_radius: float = r_neck_inner
        self.thread_spec: ThreadSpec = thread_spec
        self.thread_dims: ThreadClearance = thread_dims
        self.thread_major_diameter: float = thread_spec.major_diameter
        self.thread_minor_diameter: float = thread_spec.minor_diameter
        self.thread_length: float = thread_len
        self.floor_thickness: float = floor_t
        self.cap_thickness: float = cap_t
        self.axial_gap: float = gap_z
        self.shoulder_z: float = z_shoulder
        self.thread_z_min: float = z_thread_bot
        self.thread_z_max: float = z_neck_top
        self.lid_z_min: float = z_lid_bot
        self.lid_ceiling_z: float = z_lid_ceiling
        self.lid_height: float = lid_h
        self.rib_count: int = rib_count
        self.rib_depth: float = rib_depth if knurled_lid else 0.0
        self._inner_cone_h: float = inner_cone_h
        self._neck_stub_band: float = neck_stub_band
        self._neck_collar_h: float = neck_collar_h

        self._jar_solid: Solid | None = None
        self._lid_solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this container."""
        return self._profile

    def _build_jar(self) -> Solid:
        """Build monolithic ``Jar Body`` solid on ``Z ∈ [0, thread_z_max]``."""
        bd = require_build123d("ThreadedContainer")
        from vibe_cading.geometry import Solid

        r_out = self.outer_radius
        r_root = 0.5 * self.thread_minor_diameter
        tan_a = math.tan(math.radians(FDM_TRAPEZOIDAL_FLANK_DEG))

        # B1 bottom elephant's-foot chamfer (42.0 deg overhang from vertical)
        # and subtle top shoulder edge break.
        c_bot_r = min(0.45, 0.25 * self.wall_thickness)
        c_bot_z = c_bot_r * tan_a
        c_sh_r = min(0.40, max(0.0, 0.35 * (r_out - r_root)))
        c_sh_z = c_sh_r * tan_a

        outer_pts: list[tuple[float, float]] = [
            (0.0, 0.0),
            (r_out - c_bot_r, 0.0),
            (r_out, c_bot_z),
        ]
        if c_sh_r >= 0.15 and self.shoulder_z > c_bot_z + c_sh_z + 1.0:
            outer_pts.extend(
                [
                    (r_out, self.shoulder_z - c_sh_z),
                    (r_out - c_sh_r, self.shoulder_z),
                    (0.0, self.shoulder_z),
                ]
            )
        else:
            outer_pts.extend([(r_out, self.shoulder_z), (0.0, self.shoulder_z)])

        outer_wire = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in outer_pts], close=True)
        body_blank = Solid.from_native(bd.revolve(bd.Face(outer_wire), axis=bd.Axis.Z))

        # External 45-degree FDM trapezoidal threaded neck anchored with an
        # embedded root stub extending cleanly into the jar body below shoulder_z.
        stub_embed = min(0.8, 0.4 * (self.shoulder_z - self.floor_thickness))
        neck_thread = (
            ScrewThread(
                self.thread_spec,
                self.thread_length,
                chamfer_ends=(True, True),
                continuous=True,
            )
            .male(
                overlap=self._neck_collar_h + stub_embed,
                chamfer_bottom=True,
            )
            .translate((0.0, 0.0, self.thread_z_min))
        )

        jar_solid_blank = body_blank.union(neck_thread)

        # Cut smooth revolved interior cavity with a 42.0-deg conical shoulder
        # transition from body_inner_radius to neck_inner_radius (0 overhang).
        z_floor = self.floor_thickness
        z_top_cut = self.thread_z_max + 2.0
        r_body_in = self.body_inner_radius
        r_neck_in = self.neck_inner_radius

        if self._inner_cone_h > 0.05:
            z_cone_top = self.shoulder_z - self._neck_stub_band
            z_cone_bot = z_cone_top - self._inner_cone_h
            cav_pts = [
                (0.0, z_floor),
                (r_body_in, z_floor),
                (r_body_in, z_cone_bot),
                (r_neck_in, z_cone_top),
                (r_neck_in, z_top_cut),
                (0.0, z_top_cut),
            ]
        else:
            cav_pts = [
                (0.0, z_floor),
                (r_neck_in, z_floor),
                (r_neck_in, z_top_cut),
                (0.0, z_top_cut),
            ]
        cav_wire = bd.Wire.make_polygon([(r, 0.0, z) for (r, z) in cav_pts], close=True)
        cavity = Solid.from_native(bd.revolve(bd.Face(cav_wire), axis=bd.Axis.Z))

        jar = jar_solid_blank.cut(cavity)
        assert jar.solid_count == 1, (
            f"ThreadedContainer Jar Body expected 1 solid, got {jar.solid_count}"
        )
        return jar

    def _build_lid(self) -> Solid:
        """Build monolithic ``Screw Lid`` solid seated on ``Z ∈ [lid_z_min, height]``."""
        bd = require_build123d("ThreadedContainer")
        from vibe_cading.geometry import Solid

        r_out = self.outer_radius
        lid_h = self.lid_height
        tan_a = math.tan(math.radians(FDM_TRAPEZOIDAL_FLANK_DEG))
        r_int_major = 0.5 * self.thread_dims.internal_major_diameter
        r_flare = r_int_major + min(0.30, 0.35 * self.thread_dims.thread_depth)
        rim_radial_margin = r_out - r_flare
        bevel_r = min(
            1.1,
            (self.rib_depth + 0.45) if self.knurled_lid else 0.75,
            max(0.20, rim_radial_margin - 0.90),
            0.30 * lid_h / tan_a,
        )
        bevel_z = bevel_r * tan_a

        if self.knurled_lid:
            # Crisp 2-segment straight-knurl flutes (2 * rib_count planar faces)
            # beveled cleanly at 42 deg on top/bottom — prints with sharp grip
            # ridges, keeps tessellation compact (~5.4k tris), and builds fast.
            r_in = r_out - self.rib_depth
            total_verts = self.rib_count * 2
            pts = []
            for i in range(total_verts):
                ang = (i / total_verts) * 2.0 * math.pi
                r = r_out if (i % 2 == 0) else r_in
                pts.append((r * math.cos(ang), r * math.sin(ang)))
            with bd.BuildPart() as bp:
                with bd.BuildSketch(bd.Plane.XY):
                    bd.Polygon(*pts, align=None)
                bd.extrude(amount=lid_h)
            blank = Solid.from_native(bp)

            if (bevel_r + 1.0) * tan_a < 0.48 * lid_h:
                env_pts = [
                    (0.0, 0.0),
                    (r_out - bevel_r, 0.0),
                    (r_out + 1.0, (bevel_r + 1.0) * tan_a),
                    (r_out + 1.0, lid_h - (bevel_r + 1.0) * tan_a),
                    (r_out - bevel_r, lid_h),
                    (0.0, lid_h),
                ]
            else:
                env_pts = [
                    (0.0, 0.0),
                    (r_out - bevel_r, 0.0),
                    (r_out, bevel_z),
                    (r_out, lid_h - bevel_z),
                    (r_out - bevel_r, lid_h),
                    (0.0, lid_h),
                ]
            env_wire = bd.Wire.make_polygon(
                [(r, 0.0, z) for (r, z) in env_pts], close=True
            )
            blank = blank.intersect(
                Solid.from_native(bd.revolve(bd.Face(env_wire), axis=bd.Axis.Z))
            )
        else:
            lid_pts = [
                (0.0, 0.0),
                (r_out - bevel_r, 0.0),
                (r_out, bevel_z),
                (r_out, lid_h - bevel_z),
                (r_out - bevel_r, lid_h),
                (0.0, lid_h),
            ]
            lid_wire = bd.Wire.make_polygon(
                [(r, 0.0, z) for (r, z) in lid_pts], close=True
            )
            blank = Solid.from_native(bd.revolve(bd.Face(lid_wire), axis=bd.Axis.Z))

        # Subtract phase-registered blind internal 45-degree trapezoidal thread
        # cavity (Z_local=0 corresponds to world lid_z_min).
        bore_depth = self.lid_ceiling_z - self.lid_z_min
        cutter = ScrewThread(
            self.thread_spec,
            bore_depth,
            profile=self._profile,
            continuous=True,
        ).to_cutter(
            through=False,
            include_axial=True,
            chamfer_ends=(True, False),
            phase_offset_z=self.thread_z_min - self.lid_z_min,
            entry_overcut=0.6,
        )
        lid = blank.cut(cutter).translate((0.0, 0.0, self.lid_z_min))
        assert lid.solid_count == 1, (
            f"ThreadedContainer Screw Lid expected 1 solid, got {lid.solid_count}"
        )
        return lid

    def _ensure_built(self) -> None:
        if self._jar_solid is None or self._lid_solid is None:
            self._jar_solid = self._build_jar()
            self._lid_solid = self._build_lid()

    @property
    def jar_solid(self) -> Solid:
        """Monolithic ``Jar Body`` solid upright on ``Z = 0`` (``solid_count == 1``)."""
        self._ensure_built()
        assert self._jar_solid is not None
        return self._jar_solid

    @property
    def lid_solid(self) -> Solid:
        """Monolithic ``Screw Lid`` solid in seated assembled pose (``solid_count == 1``)."""
        self._ensure_built()
        assert self._lid_solid is not None
        return self._lid_solid

    def lid_print_solid(self) -> Solid:
        """Return ``Screw Lid`` flipped 180° flat on ``Z = 0`` for support-free printing."""
        flipped = self.lid_solid.rotate("X", 180.0, origin=(0.0, 0.0, 0.0))
        bb = flipped.bounding_box()
        return flipped.translate((0.0, 0.0, -bb.zmin))

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of ``Jar Body`` and ``Screw Lid``."""
        from vibe_cading.geometry import Assembly

        asm = Assembly(name="ThreadedContainer")
        asm.add(
            self.jar_solid,
            name="Jar Body",
            color="steelblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.lid_solid,
            name="Screw Lid",
            color="coral",
            explosion_vector=(0.0, 0.0, 1.5),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for ``Jar Body`` and ``Screw Lid``."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Multi-body compound combining ``Jar Body`` and ``Screw Lid`` without fusing them."""
        return self.to_assembly().solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready threaded container assembly demo."""
        container = cls(**kwargs)
        return container.assembly_pieces()
