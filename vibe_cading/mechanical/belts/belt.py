# SPDX-License-Identifier: Apache-2.0

"""Generic parametric closed-loop FDM TPU timing belt (native build123d).

Prints flat on the build plate (``Z in [0, belt_width]``) as a circular closed
loop sized to ``printed_pitch_length = geometric_pitch_length / (1 + pretension)``
so TPU 95A installs taut around the mating pulleys without slipping.
"""

from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.protocols import AssemblyPiece

from .spec import (
    BeltProfileSpec,
    DriveLayout,
    _tooth_arc_params,
    belt_tooth_height_at,
    sample_installed_pitch_path,
    solve_two_pulley_drive,
    specs_are_belt_compatible,
)


@runtime_checkable
class _PulleyLike(Protocol):
    """Minimal pulley contract accepted by :func:`belt_for_pulleys`."""

    teeth: int
    spec: BeltProfileSpec


_API_RELATIONS = {
    "TimingBelt": {
        "related_classes": ["TechnicTimingBelt"],
        "mating_plane": (
            "Z=0 flat print-bed side face, extruded to Z=belt_width; "
            "installed belt centers axially in pulley channel"
        ),
    },
}


class TimingBelt:
    """Printable closed-loop TPU timing belt (circular print geometry).

    Geometry is built lazily on first access to ``.solid`` so instantiation
    imports zero CAD kernels.

    Parameters
    ----------
    teeth:
        Integer number of belt teeth around the closed loop (``>= 12``).
    pitch:
        Nominal belt pitch in mm (default 4.0 mm HTD-4M).
    total_width:
        Host pulley assembled width in mm (sets ``belt_width`` via
        :class:`BeltProfileSpec`). Default 7.60 mm -> 5.60 mm wide belt.
    belt_backing_thickness:
        Continuous outer backing band thickness in mm (default 1.35 mm for
        3 x 0.45 mm TPU 95A perimeters; use ~1.0 mm for stiffer TPU 72D).
    pretension:
        Fractional belt stretch when installed (``0.0`` to ``0.05``; default
        ``0.01`` = 1.0%).
    printed_pitch_length:
        Optional explicit printed pitch-line circumference in mm. When
        ``None``, computed as ``teeth * pitch / (1 + pretension)``.
    spec:
        Optional explicit :class:`BeltProfileSpec`. When provided, overrides
        ``pitch``, ``total_width``, and ``belt_backing_thickness``.
    layout:
        Optional solved :class:`DriveLayout` (populated automatically by
        :meth:`for_drive` and :meth:`for_pulleys`).
    """

    def __init__(
        self,
        teeth: int = 42,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        printed_pitch_length: float | None = None,
        spec: BeltProfileSpec | None = None,
        layout: DriveLayout | None = None,
    ) -> None:
        if teeth < 12:
            raise ValueError(f"Belt must have >= 12 teeth, got {teeth}")
        if not (0.0 <= pretension <= 0.05):
            raise ValueError(f"pretension must be in [0.0, 0.05], got {pretension}")

        self.teeth = int(teeth)
        self.pretension = float(pretension)
        self.layout = layout
        self.spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        if printed_pitch_length is not None:
            if printed_pitch_length <= 0.0:
                raise ValueError("printed_pitch_length must be > 0")
            self.printed_pitch_length = float(printed_pitch_length)
        else:
            self.printed_pitch_length = (self.teeth * self.spec.pitch) / (
                1.0 + self.pretension
            )

        self.pitch_radius = self.printed_pitch_length / (2.0 * math.pi)
        self.outer_radius = self.pitch_radius + self.spec.pitch_line_offset
        self.root_radius = self.pitch_radius - self.spec.pitch_line_offset
        self.tip_radius = self.root_radius - self.spec.belt_tooth_height

        if self.tip_radius <= 2.0:
            raise ValueError(
                f"Belt too small ({self.teeth}T): inner tip radius {self.tip_radius:.2f} mm"
            )

        self._solid: Solid | None = None

    @classmethod
    def for_drive(
        cls,
        teeth_a: int = 16,
        teeth_b: int = 24,
        center_distance_mm: float = 48.0,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        spec: BeltProfileSpec | None = None,
    ) -> TimingBelt:
        """Factory: build the exact closed-loop belt for a two-pulley drive (mm)."""
        resolved_spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        layout = solve_two_pulley_drive(
            teeth_a=teeth_a,
            teeth_b=teeth_b,
            center_distance_mm=center_distance_mm,
            spec=resolved_spec,
            pretension=pretension,
        )
        return cls(
            teeth=layout.belt_teeth,
            pretension=pretension,
            printed_pitch_length=layout.printed_pitch_length_mm,
            spec=resolved_spec,
            layout=layout,
        )

    @classmethod
    def for_pulleys(
        cls,
        pulley_a: _PulleyLike,
        pulley_b: _PulleyLike,
        center_distance_mm: float,
        pretension: float = 0.01,
    ) -> TimingBelt:
        """Factory: generate the exact matching belt for two pulley objects.

        Accepts any two pulleys exposing ``.teeth`` and ``.spec`` (such as
        :class:`TimingPulley`, ``TechnicTimingPulley``, or custom pulleys).
        Validates tooth-profile compatibility and sizes the belt width to
        clear both pulleys' channels.
        """
        if not isinstance(pulley_a, _PulleyLike) or not isinstance(pulley_b, _PulleyLike):
            raise TypeError(
                "pulley_a and pulley_b must expose '.teeth' and '.spec' attributes"
            )
        compat_spec = specs_are_belt_compatible(pulley_a.spec, pulley_b.spec)
        fl_a = getattr(pulley_a, "flange_radius", pulley_a.spec.pulley_flange_radius(pulley_a.teeth))
        fl_b = getattr(pulley_b, "flange_radius", pulley_b.spec.pulley_flange_radius(pulley_b.teeth))
        layout = solve_two_pulley_drive(
            teeth_a=pulley_a.teeth,
            teeth_b=pulley_b.teeth,
            center_distance_mm=center_distance_mm,
            spec=compat_spec,
            pretension=pretension,
            flange_radius_a=fl_a,
            flange_radius_b=fl_b,
        )
        return cls(
            teeth=layout.belt_teeth,
            pretension=pretension,
            printed_pitch_length=layout.printed_pitch_length_mm,
            spec=compat_spec,
            layout=layout,
        )

    @staticmethod
    def _one_tooth_s_samples(spec: BeltProfileSpec) -> list[float]:
        """Normalized s-offsets in ``[-0.5, 0.5)`` clustered around tooth arcs.

        Used by :meth:`_inner_profile_points` (e.g. polar-monotonicity checks);
        ``_build_circular`` and ``build_installed_solid`` use
        :meth:`_compact_tooth_profile_sh` with exact analytical valleys.
        """
        p = spec.pitch
        x1, x2, x3, _, _, _ = _tooth_arc_params(
            height=spec.belt_tooth_height,
            tip_radius=spec.belt_tip_radius,
            root_fillet=spec.belt_root_fillet,
            flank_angle_deg=spec.belt_flank_angle_deg,
        )
        half_p = 0.5 * p

        def _ls(a: float, b: float, n: int) -> list[float]:
            return [a + (b - a) * i / n for i in range(n)]

        raw = (
            _ls(-half_p, -x3, 2)
            + _ls(-x3, -x2, 3)
            + _ls(-x2, -x1, 2)
            + _ls(-x1, x1, 6)
            + _ls(x1, x2, 2)
            + _ls(x2, x3, 3)
            + _ls(x3, half_p, 2)
        )
        return [s / p for s in raw]

    def _inner_profile_points(self) -> list[tuple[float, float]]:
        """Polar-monotonic 2D ``(x, y)`` outline of the belt inner toothed profile."""
        spec = self.spec
        p = spec.pitch
        u_samples = self._one_tooth_s_samples(spec)
        d_theta = 2.0 * math.pi / self.teeth

        pts: list[tuple[float, float]] = []
        for idx in range(self.teeth):
            theta_center = idx * d_theta
            for u in u_samples:
                theta = theta_center + u * d_theta
                h = belt_tooth_height_at(u * p, spec)
                r = self.root_radius - h
                pts.append((r * math.cos(theta), r * math.sin(theta)))
        return pts

    @staticmethod
    def _compact_tooth_profile_sh(spec: BeltProfileSpec) -> list[tuple[float, float]]:
        """Closed ``(s, tooth_height)`` samples across one belt tooth ``[-x3, +x3]``.

        Deduplicates consecutive coincident ``s`` values (so zero root fillet,
        zero tip radius, or zero flank angle never emit zero-length edges) and
        anchors both endpoints at ``tooth_height == 0.0`` to meet analytical
        root valleys seamlessly even when ``belt_root_fillet == 0`` and
        ``belt_flank_angle_deg == 0``.
        """
        x1, x2, x3, _, _, _ = _tooth_arc_params(
            height=spec.belt_tooth_height,
            tip_radius=spec.belt_tip_radius,
            root_fillet=spec.belt_root_fillet,
            flank_angle_deg=spec.belt_flank_angle_deg,
        )

        def _ls(a: float, b: float, n: int) -> list[float]:
            if b - a <= 1e-9:
                return []
            return [a + (b - a) * k / n for k in range(n)]

        raw_s = (
            _ls(-x3, -x2, 2)
            + _ls(-x2, -x1, 1)
            + _ls(-x1, x1, 6)
            + _ls(x1, x2, 1)
            + _ls(x2, x3, 2)
            + [x3]
        )
        dedup_s: list[float] = []
        for s in raw_s:
            if not dedup_s or abs(s - dedup_s[-1]) > 1e-9:
                dedup_s.append(s)

        sh = [(s, belt_tooth_height_at(s, spec)) for s in dedup_s]
        if sh and sh[0][1] > 1e-6:
            sh.insert(0, (-x3, 0.0))
        if sh and sh[-1][1] > 1e-6:
            sh.append((x3, 0.0))
        return sh

    def _build_circular(self) -> Solid:
        """Build printable flat circular belt solid (``Z in [0, belt_width]``).

        Uses a single exact analytical circle for the outer belt backing wall,
        exact circular arcs for the inner root valleys, and compact up-to-12-segment
        polylines for each inner belt tooth.
        """
        require_build123d(type(self).__name__)
        from OCP.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCP.GC import GC_MakeArcOfCircle
        from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
        from OCP.TopoDS import TopoDS
        from OCP.TopTools import TopTools_ListOfShape

        spec = self.spec
        h = spec.belt_width

        # Exact single cylindrical outer backing wall
        outer_circ = gp_Circ(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            self.outer_radius,
        )
        outer_wire = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(outer_circ).Edge()
        ).Wire()

        # Honor custom subclass overrides of _inner_profile_points()
        if type(self)._inner_profile_points is not TimingBelt._inner_profile_points:
            raw_pts = [gp_Pnt(x, y, 0.0) for x, y in self._inner_profile_points()]
            pts_custom: list = []
            for pt in raw_pts:
                if not pts_custom or pts_custom[-1].Distance(pt) > 1e-6:
                    pts_custom.append(pt)
            if len(pts_custom) > 1 and pts_custom[-1].Distance(pts_custom[0]) <= 1e-6:
                pts_custom.pop()
            inner_edges = TopTools_ListOfShape()
            n_pts = len(pts_custom)
            for i in range(n_pts):
                inner_edges.Append(
                    BRepBuilderAPI_MakeEdge(
                        pts_custom[i], pts_custom[(i + 1) % n_pts]
                    ).Edge()
                )
        else:
            sh = self._compact_tooth_profile_sh(spec)
            uh = [(s / spec.pitch, hv) for s, hv in sh]
            d_theta = 2.0 * math.pi / self.teeth
            r_root = self.root_radius

            tooth_pts = []
            for idx in range(self.teeth):
                tc = idx * d_theta
                pts = [
                    gp_Pnt(
                        (r_root - hv) * math.cos(tc + u * d_theta),
                        (r_root - hv) * math.sin(tc + u * d_theta),
                        0.0,
                    )
                    for u, hv in uh
                ]
                dedup: list = []
                for pt in pts:
                    if not dedup or dedup[-1].Distance(pt) > 1e-6:
                        dedup.append(pt)
                tooth_pts.append(dedup)

            inner_edges = TopTools_ListOfShape()
            for idx in range(self.teeth):
                tc = idx * d_theta
                pts = tooth_pts[idx]
                for p0, p1 in zip(pts[:-1], pts[1:]):
                    inner_edges.Append(BRepBuilderAPI_MakeEdge(p0, p1).Edge())
                p_next = tooth_pts[(idx + 1) % self.teeth][0]
                if pts[-1].Distance(p_next) > 1e-6:
                    th_mid = tc + 0.5 * d_theta
                    p_mid = gp_Pnt(
                        r_root * math.cos(th_mid), r_root * math.sin(th_mid), 0.0
                    )
                    arc = GC_MakeArcOfCircle(pts[-1], p_mid, p_next)
                    if arc.IsDone():
                        inner_edges.Append(BRepBuilderAPI_MakeEdge(arc.Value()).Edge())
                    else:
                        inner_edges.Append(BRepBuilderAPI_MakeEdge(pts[-1], p_next).Edge())

        mw_in = BRepBuilderAPI_MakeWire()
        mw_in.Add(inner_edges)
        inner_cw = TopoDS.Wire_s(mw_in.Wire().Reversed())

        pln = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        mf = BRepBuilderAPI_MakeFace(pln, outer_wire, True)
        mf.Add(inner_cw)
        belt = Solid(
            BRepPrimAPI_MakePrism(mf.Face(), gp_Vec(0.0, 0.0, h)).Shape()
        )
        assert belt.solid_count == 1, f"Expected single solid belt, got {belt.solid_count}"
        return belt

    @classmethod
    def build_installed_solid(cls, layout: DriveLayout) -> Solid:
        """Build the deformed installed belt wrapped around both pulleys.

        Intended for visual assemblies and 3D interference verification:
        Pulley A is at ``(0, 0)``, Pulley B at ``(center_distance_mm, 0)``,
        and the belt sits vertically centered inside the pulley channel
        (``Z in [belt_z_offset, belt_z_offset + belt_width]``).

        Uses 4 exact analytical outer backing edges (2 circular pulley wraps +
        2 tangent line spans), exact analytical inner root valleys split at
        tangent transitions, and compact 12-segment inner belt teeth.
        """
        require_build123d(cls.__name__)
        from OCP.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCP.GC import GC_MakeArcOfCircle
        from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Vec
        from OCP.TopTools import TopTools_ListOfShape

        spec = layout.spec
        z0 = spec.belt_z_offset
        h = spec.belt_width
        half_back = spec.pitch_line_offset

        # 1. Exact 4-edge analytical outer belt back (CCW in XY):
        #    Pulley A wrap arc -> bottom tangent -> Pulley B wrap arc -> top tangent
        c = layout.center_distance_mm
        r_a = layout.radius_a
        r_b = layout.radius_b
        r_a_out = r_a + half_back
        r_b_out = r_b + half_back
        beta = math.asin((r_b - r_a) / c)
        theta_top = 0.5 * math.pi + beta
        theta_bot = -0.5 * math.pi - beta

        pa_top = gp_Pnt(r_a_out * math.cos(theta_top), r_a_out * math.sin(theta_top), z0)
        pa_mid = gp_Pnt(-r_a_out, 0.0, z0)
        pa_bot = gp_Pnt(r_a_out * math.cos(theta_bot), r_a_out * math.sin(theta_bot), z0)
        pb_top = gp_Pnt(c + r_b_out * math.cos(theta_top), r_b_out * math.sin(theta_top), z0)
        pb_mid = gp_Pnt(c + r_b_out, 0.0, z0)
        pb_bot = gp_Pnt(c + r_b_out * math.cos(theta_bot), r_b_out * math.sin(theta_bot), z0)

        outer_edges = TopTools_ListOfShape()
        outer_edges.Append(
            BRepBuilderAPI_MakeEdge(
                GC_MakeArcOfCircle(pa_top, pa_mid, pa_bot).Value()
            ).Edge()
        )
        outer_edges.Append(BRepBuilderAPI_MakeEdge(pa_bot, pb_bot).Edge())
        outer_edges.Append(
            BRepBuilderAPI_MakeEdge(
                GC_MakeArcOfCircle(pb_bot, pb_mid, pb_top).Value()
            ).Edge()
        )
        outer_edges.Append(BRepBuilderAPI_MakeEdge(pb_top, pa_top).Edge())
        mw_out = BRepBuilderAPI_MakeWire()
        mw_out.Add(outer_edges)
        outer_wire = mw_out.Wire()

        # 2. Inner toothed wire (s advances CW in XY, matching hole orientation):
        #    compact tooth profiles + exact analytical valleys split at
        #    tangent transition stations c1..c4.
        span = layout.span_length_mm
        c1 = r_a * (math.pi - theta_top)
        c2 = c1 + span
        c3 = c2 + r_b * (theta_top - theta_bot)
        c4 = c3 + span
        total_len = c4 + r_a * (theta_bot + math.pi)

        pitch_loaded = layout.loaded_pitch_mm
        pitch_nom = spec.pitch
        sh = cls._compact_tooth_profile_sh(spec)
        u_t = [s / pitch_nom for s, _ in sh]
        h_t = [hv for _, hv in sh]
        u3 = u_t[-1]

        all_tooth_s: list[float] = []
        for idx in range(layout.belt_teeth):
            sc = idx * pitch_loaded
            for u in u_t:
                all_tooth_s.append(sc + u * pitch_loaded)
        all_tooth_path = sample_installed_pitch_path(layout, all_tooth_s)
        n_t = len(u_t)

        def _eval_valley_pt(s_raw: float) -> gp_Pnt:
            px, py, nx, ny = sample_installed_pitch_path(layout, [s_raw])[0]
            return gp_Pnt(px + half_back * nx, py + half_back * ny, z0)

        def _valley_is_straight(s_mid: float) -> bool:
            sm = s_mid % total_len
            return (c1 <= sm < c2) or (c3 <= sm < c4)

        inner_edges = TopTools_ListOfShape()
        min_seg_len = 1e-4
        for idx in range(layout.belt_teeth):
            sc = idx * pitch_loaded
            base = idx * n_t
            raw_t_pts = [
                gp_Pnt(
                    px + (half_back + th) * nx,
                    py + (half_back + th) * ny,
                    z0,
                )
                for (px, py, nx, ny), th in zip(
                    all_tooth_path[base : base + n_t], h_t
                )
            ]
            t_pts: list = []
            for pt in raw_t_pts:
                if not t_pts or t_pts[-1].Distance(pt) > 1e-6:
                    t_pts.append(pt)
            for p0, p1 in zip(t_pts[:-1], t_pts[1:]):
                inner_edges.Append(BRepBuilderAPI_MakeEdge(p0, p1).Edge())

            s_start = sc + u3 * pitch_loaded
            s_end = (idx + 1) * pitch_loaded - u3 * pitch_loaded
            p_start = t_pts[-1]
            next_base = ((idx + 1) % layout.belt_teeth) * n_t
            pxn, pyn, nxn, nyn = all_tooth_path[next_base]
            p_end_exact = gp_Pnt(pxn + half_back * nxn, pyn + half_back * nyn, z0)

            if p_start.Distance(p_end_exact) <= 1e-6:
                continue

            # Split valley at any interior tangent break (keeping >= min_seg_len)
            interior_breaks: list[float] = []
            k_lo = math.floor(s_start / total_len)
            k_hi = math.ceil(s_end / total_len)
            for k in range(k_lo, k_hi + 1):
                for b in (0.0, c1, c2, c3, c4):
                    sb = k * total_len + b
                    if s_start + min_seg_len < sb < s_end - min_seg_len:
                        interior_breaks.append(sb)
            interior_breaks.sort()
            cuts = [s_start]
            for sb in interior_breaks:
                if sb - cuts[-1] >= min_seg_len:
                    cuts.append(sb)
            cuts.append(s_end)

            n_sub = len(cuts) - 1
            for ci in range(n_sub):
                sa, sb = cuts[ci], cuts[ci + 1]
                p0 = p_start if ci == 0 else _eval_valley_pt(sa)
                p1 = p_end_exact if ci == n_sub - 1 else _eval_valley_pt(sb)
                if p0.Distance(p1) <= 1e-6:
                    continue
                if _valley_is_straight(0.5 * (sa + sb)) or (sb - sa) < 0.02:
                    inner_edges.Append(BRepBuilderAPI_MakeEdge(p0, p1).Edge())
                else:
                    pm = _eval_valley_pt(0.5 * (sa + sb))
                    arc = GC_MakeArcOfCircle(p0, pm, p1)
                    if arc.IsDone():
                        inner_edges.Append(BRepBuilderAPI_MakeEdge(arc.Value()).Edge())
                    else:
                        inner_edges.Append(BRepBuilderAPI_MakeEdge(p0, p1).Edge())

        mw_in = BRepBuilderAPI_MakeWire()
        mw_in.Add(inner_edges)
        inner_wire = mw_in.Wire()

        pln = gp_Pln(gp_Pnt(0.0, 0.0, z0), gp_Dir(0.0, 0.0, 1.0))
        mf = BRepBuilderAPI_MakeFace(pln, outer_wire, True)
        mf.Add(inner_wire)
        belt = Solid(
            BRepPrimAPI_MakePrism(mf.Face(), gp_Vec(0.0, 0.0, h)).Shape()
        )
        assert belt.solid_count == 1, f"Expected single installed belt solid, got {belt.solid_count}"
        return belt

    @property
    def solid(self) -> Solid:
        """Printable circular closed-loop TPU belt solid."""
        if self._solid is None:
            self._solid = self._build_circular()
        return self._solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a printable 44T belt (for a 16T:24T @ 48 mm drive)."""
        belt = cls.for_drive(teeth_a=16, teeth_b=24, center_distance_mm=48.0)
        return [(belt.solid, f"TimingBelt_{belt.teeth}T_TPU95A", "dimgray")]


def belt_for_pulleys(
    pulley_a: _PulleyLike,
    pulley_b: _PulleyLike,
    center_distance_mm: float,
    pretension: float = 0.01,
) -> TimingBelt:
    """Generate the matching printable :class:`TimingBelt` for two pulleys.

    Parameters
    ----------
    pulley_a, pulley_b:
        Any two pulley objects exposing ``.teeth`` and ``.spec`` (e.g.
        :class:`TimingPulley`, ``TechnicTimingPulley``, or custom pulleys).
    center_distance_mm:
        Center-to-center shaft distance in mm.
    pretension:
        Fractional belt stretch when installed (default ``0.01`` = 1.0%).
    """
    return TimingBelt.for_pulleys(
        pulley_a=pulley_a,
        pulley_b=pulley_b,
        center_distance_mm=center_distance_mm,
        pretension=pretension,
    )
