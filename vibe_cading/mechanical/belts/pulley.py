# SPDX-License-Identifier: Apache-2.0

"""Generic parametric FDM timing pulley (native build123d).

Defaults to a symmetric 2-half design (``one_piece=False``) where each pulley
prints as TWO identical halves laid flange-down on ``Z = 0`` with zero
overhangs, zero bridges, full-thickness (0.80 mm) crisp 90 deg square flange
rims, and opposite-diagonal press-fit alignment pins with recessed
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

from .spec import (
    BeltProfileSpec,
    _tooth_arc_params,
    pulley_groove_depth_at,
    pulley_tooth_profile_2d,
)


def _circle_wire_ocp(radius: float, z: float):
    """Build a CCW circular ``TopoDS_Wire`` in XY at height ``z`` (pure OCP)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), radius)
    edge = BRepBuilderAPI_MakeEdge(circ).Edge()
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _pulley_tooth_wire_ocp(
    teeth: int,
    spec: BeltProfileSpec,
    z: float,
    *,
    n_bottom: int = 6,
) -> tuple:
    """Build a CCW pulley outer tooth ``TopoDS_Wire`` at height ``z``.

    Uses an exact circular arc at ``r = tip_radius`` for every tooth crest
    (matching beveled/square flange edges with zero sagitta gap) and a compact
    up-to-12-segment exact-chord polyline per groove (``2 + 1 + 6 + 1 + 2``,
    perpendicular surface deviation <= 0.018 mm at default 4.0 mm pitch,
    scaling linearly with pitch, while avoiding BRepMesh over-tessellation of
    small-radius fillet arcs).

    Returns ``(wire_ccw, groove_edge_lists)`` where ``groove_edge_lists[i]``
    holds the edges spanning groove ``i`` from ``(-x3, r_tip)`` to ``(+x3, r_tip)``.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Pnt
    from OCP.TopTools import TopTools_ListOfShape

    r_p = spec.pulley_pitch_radius(teeth)
    r_tip = spec.pulley_tip_radius(teeth)
    x1, x2, x3, _, _, _ = _tooth_arc_params(
        height=spec.pulley_groove_depth,
        tip_radius=spec.pulley_groove_bottom_radius,
        root_fillet=spec.pulley_mouth_fillet,
        flank_angle_deg=spec.pulley_flank_angle_deg,
    )

    def _ls(a: float, b: float, n: int) -> list[float]:
        if b - a <= 1e-9:
            return []
        return [a + (b - a) * k / n for k in range(n)]

    raw_s = (
        _ls(-x3, -x2, 2)
        + _ls(-x2, -x1, 1)
        + _ls(-x1, x1, n_bottom)
        + _ls(x1, x2, 1)
        + _ls(x2, x3, 2)
        + [x3]
    )
    # Deduplicate consecutive s values (e.g. zero mouth fillet or zero flank angle)
    s_groove: list[float] = []
    for s in raw_s:
        if not s_groove or abs(s - s_groove[-1]) > 1e-9:
            s_groove.append(s)

    # Pair each sample with its radius; when mouth_fillet == 0 AND flank_angle == 0,
    # depth(±x3) jumps from 0 to yc_tip > 0, so explicitly anchor start/end on r_tip
    # to form the radial step and meet the crest/shelf circular arcs seamlessly.
    groove_sr: list[tuple[float, float]] = [
        (s, r_tip - pulley_groove_depth_at(s, spec)) for s in s_groove
    ]
    if groove_sr and groove_sr[0][1] < r_tip - 1e-6:
        groove_sr.insert(0, (-x3, r_tip))
    if groove_sr and groove_sr[-1][1] < r_tip - 1e-6:
        groove_sr.append((x3, r_tip))

    d_theta = 2.0 * math.pi / teeth

    tooth_pts = []
    for i in range(teeth):
        tc = i * d_theta
        pts = [
            gp_Pnt(r * math.cos(tc + s / r_p), r * math.sin(tc + s / r_p), z)
            for s, r in groove_sr
        ]
        # Filter any consecutive coincident 3D points (e.g. degenerate zero-width groove)
        dedup: list = []
        for pt in pts:
            if not dedup or dedup[-1].Distance(pt) > 1e-6:
                dedup.append(pt)
        tooth_pts.append(dedup)

    edge_list = TopTools_ListOfShape()
    groove_lists = []
    for i in range(teeth):
        tc = i * d_theta
        pts = tooth_pts[i]
        g_edges = []
        for p0, p1 in zip(pts[:-1], pts[1:]):
            e = BRepBuilderAPI_MakeEdge(p0, p1).Edge()
            edge_list.Append(e)
            g_edges.append(e)
        groove_lists.append(g_edges)

        p_next = tooth_pts[(i + 1) % teeth][0]
        if pts[-1].Distance(p_next) > 1e-6:
            th_mid = tc + 0.5 * d_theta
            p_mid = gp_Pnt(r_tip * math.cos(th_mid), r_tip * math.sin(th_mid), z)
            arc = GC_MakeArcOfCircle(pts[-1], p_mid, p_next)
            if arc.IsDone():
                edge_list.Append(BRepBuilderAPI_MakeEdge(arc.Value()).Edge())
            else:
                edge_list.Append(BRepBuilderAPI_MakeEdge(pts[-1], p_next).Edge())

    mw = BRepBuilderAPI_MakeWire()
    mw.Add(edge_list)
    return mw.Wire(), groove_lists


def _sew_to_solid_ocp(items: list) -> Solid | None:
    """Sew a closed set of faces/shells into a single outward-oriented :class:`Solid`.

    Returns ``None`` if sewing leaves any free (unsewn) edges or produces != 1
    closed shell (e.g. an internal void shell from an enclosed pocket cutter or
    an invalid open shell), allowing callers to fall back to standard booleans.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepLib import BRepLib
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    sewer = BRepBuilderAPI_Sewing(1e-5)
    for item in items:
        sewer.Add(item)
    sewer.Perform()
    if sewer.NbFreeEdges() != 0:
        return None
    sewn = sewer.SewedShape()
    shells = []
    exp = TopExp_Explorer(sewn, TopAbs_SHELL)
    while exp.More():
        shells.append(TopoDS.Shell_s(exp.Current()))
        exp.Next()
    if len(shells) != 1:
        return None
    solid = BRepBuilderAPI_MakeSolid(shells[0]).Solid()
    BRepLib.OrientClosedSolid_s(solid)
    return Solid(solid)


def _extract_hub_internal_geometry_ocp(hub: Solid, r_hub: float, height: float):
    """Split a machined cylindrical hub into ``(inner_faces, bot_face, top_face)``.

    Returns ``None`` if the hub's outer cylindrical wall or either Z end cap was
    split or touched by a cutter (signaling the caller to fall back to a boolean).
    """
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    inner_faces = []
    bot_faces = []
    top_faces = []
    outer_cyls = []

    exp = TopExp_Explorer(hub.to_ocp(), TopAbs_FACE)
    while exp.More():
        f = TopoDS.Face_s(exp.Current())
        surf = BRepAdaptor_Surface(f)
        st = surf.GetType()
        if st == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            ax_loc = cyl.Location()
            if (
                abs(cyl.Radius() - r_hub) < 1e-4
                and math.hypot(ax_loc.X(), ax_loc.Y()) < 1e-4
            ):
                outer_cyls.append(f)
                exp.Next()
                continue
        elif st == GeomAbs_Plane:
            pln = surf.Plane()
            if abs(pln.Axis().Direction().Z()) > 1.0 - 1e-6:
                bb = Bnd_Box()
                BRepBndLib.AddOptimal_s(f, bb, False)
                x0, y0, z0, x1, y1, z1 = bb.Get()
                spans_hub = (
                    abs(x1 - r_hub) < 1e-3
                    and abs(x0 + r_hub) < 1e-3
                    and abs(y1 - r_hub) < 1e-3
                    and abs(y0 + r_hub) < 1e-3
                )
                if spans_hub and abs(z0) < 1e-4 and abs(z1) < 1e-4:
                    bot_faces.append(f)
                    exp.Next()
                    continue
                if spans_hub and abs(z0 - height) < 1e-4 and abs(z1 - height) < 1e-4:
                    top_faces.append(f)
                    exp.Next()
                    continue
        inner_faces.append(f)
        exp.Next()

    if len(outer_cyls) != 1 or len(bot_faces) != 1 or len(top_faces) != 1:
        return None
    return inner_faces, bot_faces[0], top_faces[0]


def _replace_planar_face_outer_wire_ocp(orig_face, new_outer_wire_ccw):
    """Replace the outer boundary wire of ``orig_face`` with ``new_outer_wire_ccw``,
    preserving its underlying plane, orientation, and all inner hole wires."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_FORWARD, TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    fwd_face = TopoDS.Face_s(orig_face.Oriented(TopAbs_FORWARD))
    pln = BRepAdaptor_Surface(fwd_face).Plane()
    pln_nz = pln.Axis().Direction().Z()
    ow = (
        new_outer_wire_ccw
        if pln_nz > 0.0
        else TopoDS.Wire_s(new_outer_wire_ccw.Reversed())
    )
    mf = BRepBuilderAPI_MakeFace(pln, ow, True)
    outer_orig = BRepTools.OuterWire_s(fwd_face)
    wexp = TopExp_Explorer(fwd_face, TopAbs_WIRE)
    while wexp.More():
        w = TopoDS.Wire_s(wexp.Current())
        if not w.IsSame(outer_orig):
            mf.Add(w)
        wexp.Next()
    new_f = mf.Face()
    new_f.Orientation(orig_face.Orientation())
    return new_f


def _build_groove_shelf_faces_ocp(
    teeth: int,
    spec: BeltProfileSpec,
    r_tip: float,
    z_shelf: float,
    normal_z: float,
    grooves: list,
) -> list:
    """Build the ``teeth`` disjoint crescent shelf faces between ``r_tip`` and grooves."""
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_ListOfShape

    r_p = spec.pulley_pitch_radius(teeth)
    _, _, x3, _, _, _ = _tooth_arc_params(
        height=spec.pulley_groove_depth,
        tip_radius=spec.pulley_groove_bottom_radius,
        root_fillet=spec.pulley_mouth_fillet,
        flank_angle_deg=spec.pulley_flank_angle_deg,
    )
    d_theta = 2.0 * math.pi / teeth
    pln = gp_Pln(gp_Pnt(0.0, 0.0, z_shelf), gp_Dir(0.0, 0.0, normal_z))
    faces = []
    for i, g_edges in enumerate(grooves):
        if not g_edges:
            continue
        tc = i * d_theta
        th_lo = tc - x3 / r_p
        th_hi = tc + x3 / r_p
        p_start = gp_Pnt(r_tip * math.cos(th_lo), r_tip * math.sin(th_lo), z_shelf)
        p_end = gp_Pnt(r_tip * math.cos(th_hi), r_tip * math.sin(th_hi), z_shelf)
        if p_start.Distance(p_end) <= 1e-6:
            continue
        p_mid = gp_Pnt(r_tip * math.cos(tc), r_tip * math.sin(tc), z_shelf)
        arc = GC_MakeArcOfCircle(p_end, p_mid, p_start)
        arc_close = (
            BRepBuilderAPI_MakeEdge(arc.Value()).Edge()
            if arc.IsDone()
            else BRepBuilderAPI_MakeEdge(p_end, p_start).Edge()
        )
        el = TopTools_ListOfShape()
        for e in g_edges:
            el.Append(e)
        el.Append(arc_close)
        mw = BRepBuilderAPI_MakeWire()
        mw.Add(el)
        w = mw.Wire()
        # Groove (-x3 -> +x3) + closing arc (+x3 -> -x3) winds CW in XY:
        # reverse for +Z-normal bottom shelf, keep as-is for -Z-normal top shelf.
        w_orient = TopoDS.Wire_s(w.Reversed()) if normal_z > 0.0 else w
        faces.append(BRepBuilderAPI_MakeFace(pln, w_orient, True).Face())
    return faces


def _build_pulley_outer_surfaces_ocp(
    teeth: int,
    spec: BeltProfileSpec,
    height: float,
    fl_h: float,
    r_fl: float,
    r_tip: float,
    one_piece: bool,
) -> tuple:
    """Build the zero-boolean outer flange + tooth surfaces and end outer wires.

    Returns ``(bot_outer_wire_ccw, top_outer_wire_ccw, side_and_step_items)``.
    Handles flangeless (``fl_h == 0``), 2-piece square flanges (including
    zero-overhang ``r_fl == r_tip``), and 1-piece beveled/cylindrical flanges.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.Geom import Geom_ConicalSurface
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
    from OCP.TopoDS import TopoDS

    if fl_h <= 0.0:
        w_0, _ = _pulley_tooth_wire_ocp(teeth, spec, 0.0)
        prism = BRepPrimAPI_MakePrism(w_0, gp_Vec(0.0, 0.0, height))
        s_teeth = prism.Shape()
        w_h = TopoDS.Wire_s(prism.LastShape())
        return w_0, w_h, [s_teeth]

    if not one_piece:
        c_fl_0 = _circle_wire_ocp(r_fl, 0.0)
        fl_prism = BRepPrimAPI_MakePrism(c_fl_0, gp_Vec(0.0, 0.0, fl_h))
        s_fl_outer = fl_prism.Shape()
        c_fl_step = TopoDS.Wire_s(fl_prism.LastShape())

        w_tooth_step, grooves_step = _pulley_tooth_wire_ocp(teeth, spec, fl_h)
        t_prism = BRepPrimAPI_MakePrism(w_tooth_step, gp_Vec(0.0, 0.0, height - fl_h))
        s_teeth = t_prism.Shape()
        w_tooth_top = TopoDS.Wire_s(t_prism.LastShape())

        if r_fl > r_tip + 1e-6:
            pln_step = gp_Pln(gp_Pnt(0.0, 0.0, fl_h), gp_Dir(0.0, 0.0, 1.0))
            mf_step = BRepBuilderAPI_MakeFace(pln_step, c_fl_step, True)
            mf_step.Add(TopoDS.Wire_s(w_tooth_step.Reversed()))
            step_items = [mf_step.Face()]
        else:
            step_items = _build_groove_shelf_faces_ocp(
                teeth, spec, r_tip, fl_h, +1.0, grooves_step
            )
        return c_fl_0, w_tooth_top, [s_fl_outer, s_teeth] + step_items

    # One-piece: bottom bevel/cyl flange [0, fl_h], teeth [fl_h, height - fl_h],
    # top bevel/cyl flange [height - fl_h, height].
    c_fl_0 = _circle_wire_ocp(r_fl, 0.0)
    c_fl_top = _circle_wire_ocp(r_fl, height)
    is_cyl = math.isclose(r_fl, r_tip, abs_tol=1e-9)
    if is_cyl:
        s_bot_fl = BRepPrimAPI_MakePrism(c_fl_0, gp_Vec(0.0, 0.0, fl_h)).Shape()
        c_tip_hi = _circle_wire_ocp(r_tip, height - fl_h)
        s_top_fl = BRepPrimAPI_MakePrism(c_tip_hi, gp_Vec(0.0, 0.0, fl_h)).Shape()
    else:
        ax3_bot = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
        semi_bot = math.atan2(r_tip - r_fl, fl_h)
        cone_bot = Geom_ConicalSurface(ax3_bot, semi_bot, r_fl)
        s_bot_fl = BRepBuilderAPI_MakeFace(
            cone_bot, 0.0, 2.0 * math.pi, 0.0, fl_h / math.cos(semi_bot), 1e-6
        ).Face()

        ax3_top = gp_Ax3(gp_Pnt(0.0, 0.0, height - fl_h), gp_Dir(0.0, 0.0, 1.0))
        semi_top = math.atan2(r_fl - r_tip, fl_h)
        cone_top = Geom_ConicalSurface(ax3_top, semi_top, r_tip)
        s_top_fl = BRepBuilderAPI_MakeFace(
            cone_top, 0.0, 2.0 * math.pi, 0.0, fl_h / math.cos(semi_top), 1e-6
        ).Face()

    w_lo, grooves_lo = _pulley_tooth_wire_ocp(teeth, spec, fl_h)
    t_prism = BRepPrimAPI_MakePrism(w_lo, gp_Vec(0.0, 0.0, height - 2.0 * fl_h))
    s_teeth = t_prism.Shape()
    _, grooves_hi = _pulley_tooth_wire_ocp(teeth, spec, height - fl_h)

    shelves_lo = _build_groove_shelf_faces_ocp(
        teeth, spec, r_tip, fl_h, +1.0, grooves_lo
    )
    shelves_hi = _build_groove_shelf_faces_ocp(
        teeth, spec, r_tip, height - fl_h, -1.0, grooves_hi
    )
    return c_fl_0, c_fl_top, [s_bot_fl, s_top_fl, s_teeth] + shelves_lo + shelves_hi


def _build_pulley_outer_blank_ocp(
    teeth: int,
    spec: BeltProfileSpec,
    height: float,
    fl_h: float,
    r_fl: float,
    r_tip: float,
    one_piece: bool,
) -> Solid | None:
    """Build a solid outer pulley blank (flanges + teeth) with zero OCCT booleans.

    Returns ``None`` if ``fl_h > 0`` with ``r_fl < r_tip`` or if sewing fails
    to form a single watertight closed shell.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCP.TopoDS import TopoDS

    if fl_h > 0.0 and r_fl < r_tip - 1e-6:
        return None
    bot_w, top_w, side_items = _build_pulley_outer_surfaces_ocp(
        teeth=teeth,
        spec=spec,
        height=height,
        fl_h=fl_h,
        r_fl=r_fl,
        r_tip=r_tip,
        one_piece=one_piece,
    )
    pln_bot = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, -1.0))
    f_bot = BRepBuilderAPI_MakeFace(
        pln_bot, TopoDS.Wire_s(bot_w.Reversed()), True
    ).Face()
    pln_top = gp_Pln(gp_Pnt(0.0, 0.0, height), gp_Dir(0.0, 0.0, 1.0))
    f_top = BRepBuilderAPI_MakeFace(pln_top, top_w, True).Face()
    return _sew_to_solid_ocp([f_bot, f_top] + side_items)


def _stitch_hub_with_pulley_shell_ocp(
    hub: Solid,
    r_hub: float,
    teeth: int,
    spec: BeltProfileSpec,
    height: float,
    fl_h: float,
    r_fl: float,
    r_tip: float,
    one_piece: bool,
) -> Solid | None:
    """Stitch a machined cylindrical hub into the zero-boolean outer pulley shell.

    Avoids running any 3D OCCT boolean against the toothed perimeter faces.
    Returns ``None`` if ``fl_h > 0`` with ``r_fl < r_tip``, if the hub's outer
    cylinder or Z end caps were split, or if sewing does not yield a single
    watertight closed shell (e.g. an enclosed internal void cavity), so the
    caller cleanly falls back to standard boolean operations.
    """
    if fl_h > 0.0 and r_fl < r_tip - 1e-6:
        return None
    extracted = _extract_hub_internal_geometry_ocp(hub, r_hub, height)
    if extracted is None:
        return None
    inner_faces, orig_bot_face, orig_top_face = extracted
    bot_w, top_w, side_items = _build_pulley_outer_surfaces_ocp(
        teeth=teeth,
        spec=spec,
        height=height,
        fl_h=fl_h,
        r_fl=r_fl,
        r_tip=r_tip,
        one_piece=one_piece,
    )
    f_bot = _replace_planar_face_outer_wire_ocp(orig_bot_face, bot_w)
    f_top = _replace_planar_face_outer_wire_ocp(orig_top_face, top_w)
    return _sew_to_solid_ocp(list(inner_faces) + [f_bot, f_top] + side_items)


def _cut_disjoint_batches(body: Solid, cutters: list[Solid]) -> Solid:
    """Cut ``cutters`` from ``body`` using compound batches of pairwise-disjoint AABBs.

    Passing overlapping tool solids inside a single ``TopoDS_Compound`` to
    ``BRepAlgoAPI_Cut`` is undefined in OCCT; greedy AABB-disjoint batching
    runs a single boolean cut whenever cutters are non-overlapping while
    remaining safe for arbitrary custom subclass cutters.
    """
    if not cutters:
        return body
    if len(cutters) == 1:
        return body.cut(cutters[0])

    pad = 1e-4
    batches: list[list[tuple[Solid, tuple[float, float, float, float, float, float]]]] = []
    for cutter in cutters:
        bb = cutter.bounding_box()
        box = (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax)
        placed = False
        for batch in batches:
            overlaps = any(
                box[0] <= b[3] + pad
                and b[0] <= box[3] + pad
                and box[1] <= b[4] + pad
                and b[1] <= box[4] + pad
                and box[2] <= b[5] + pad
                and b[2] <= box[5] + pad
                for _, b in batch
            )
            if not overlaps:
                batch.append((cutter, box))
                placed = True
                break
        if not placed:
            batches.append([(cutter, box)])

    result = body
    for batch in batches:
        solids = [s for s, _ in batch]
        tool = solids[0] if len(solids) == 1 else Solid.compound(solids)
        result = result.cut(tool)
    return result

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
    (``Z in [0, half_width]``, flange flat on ``Z = 0``, plus 1.20 mm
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
        flanges and opposite-diagonal mating pins / glue-reservoir pockets
        (print 2x — stronger flange rims for high-torque/RC drives).
        When ``True``, builds a single monolithic support-free pulley
        (``Z in [0, total_width]``) with zero glue, no mating pins, and
        mirror-symmetric ``<= 45 deg`` beveled flanges (``flange_radius`` capped
        to ``tip_radius + min(flange_radial_overhang, flange_height)``, 0.80 mm
        at default spec; thinner rim edge; short ~2.7–3.0 mm upper tooth-valley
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
        profile: ProfileSpec = None,
        spec: BeltProfileSpec | None = None,
        one_piece: bool = False,
    ) -> None:
        self.teeth = int(teeth)
        if self.teeth < 8:
            raise ValueError(f"TimingPulley requires teeth >= 8, got {self.teeth}")

        self.bore = bore
        self.one_piece = bool(one_piece)
        self.mating_pins = not self.one_piece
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
                    "Use one_piece=True, increase teeth, or use a smaller bore."
                )
            if d_pocket < h_pin + 0.10 or d_pocket >= self.spec.half_width - 0.40:
                raise ValueError(
                    f"Pulley half_width ({self.spec.half_width:.2f} mm) is too thin "
                    f"for mating_pins (h_pin={h_pin:.2f} mm, d_pocket={d_pocket:.2f} mm); "
                    "use one_piece=True or increase total_width."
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

    def _build_mating_pin_features(
        self,
        bd,
        half_h: float,
    ) -> tuple[list[Solid], list[Solid]]:
        """Build revolved mating pin solids and pocket+glue-trap cutters."""
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        ov = self._UNION_OVERLAP
        r_circle, r_pin, r_pocket, h_pin, d_pocket, trap_extra = (
            self._mating_pin_geometry()
        )
        tip_ch = min(0.20, 0.3 * h_pin)
        r_top = max(0.35, r_pin - tip_ch)

        pin_prof = [
            bd.Vector(0.0, 0.0, half_h - ov),
            bd.Vector(r_pin, 0.0, half_h - ov),
            bd.Vector(r_pin, 0.0, half_h + h_pin - tip_ch),
            bd.Vector(r_top, 0.0, half_h + h_pin),
            bd.Vector(0.0, 0.0, half_h + h_pin),
            bd.Vector(0.0, 0.0, half_h - ov),
        ]
        pin_template = Solid.from_native(
            bd.revolve(bd.Face(bd.Wire.make_polygon(pin_prof)), axis=bd.Axis.Z)
        )
        pins = [
            pin_template.translate(
                (
                    r_circle * math.cos(math.radians(ang_deg)),
                    r_circle * math.sin(math.radians(ang_deg)),
                    0.0,
                )
            )
            for ang_deg in (45.0, -135.0)
        ]

        trap_depth = 0.20
        trap_r = r_pocket + trap_extra
        if trap_extra > 0.0 and d_pocket > trap_depth + 1e-6:
            pk_prof = [
                bd.Vector(0.0, 0.0, half_h - d_pocket),
                bd.Vector(r_pocket, 0.0, half_h - d_pocket),
                bd.Vector(r_pocket, 0.0, half_h - trap_depth),
                bd.Vector(trap_r, 0.0, half_h + 0.05),
                bd.Vector(trap_r, 0.0, half_h + 0.50),
                bd.Vector(0.0, 0.0, half_h + 0.50),
                bd.Vector(0.0, 0.0, half_h - d_pocket),
            ]
            pk_template = Solid.from_native(
                bd.revolve(bd.Face(bd.Wire.make_polygon(pk_prof)), axis=bd.Axis.Z)
            )
        else:
            pk_template = Solid.from_native(
                bd.Pos(0.0, 0.0, half_h - d_pocket)
                * bd.Cylinder(
                    radius=r_pocket,
                    height=d_pocket + 0.50,
                    align=align_min,
                )
            )
        pockets = [
            pk_template.translate(
                (
                    r_circle * math.cos(math.radians(ang_deg)),
                    r_circle * math.sin(math.radians(ang_deg)),
                    0.0,
                )
            )
            for ang_deg in (-45.0, 135.0)
        ]
        return pins, pockets

    def _partition_cutters(
        self,
        cutters: list[Solid],
        inner_limit: float,
    ) -> tuple[list[Solid], list[Solid]]:
        """Split cutters into strictly-in-hub (``r < inner_limit``) and outer cutters."""
        inner: list[Solid] = []
        outer: list[Solid] = []
        for cutter in cutters:
            bb = cutter.bounding_box()
            max_r = max(
                math.hypot(bb.xmin, bb.ymin),
                math.hypot(bb.xmax, bb.ymin),
                math.hypot(bb.xmin, bb.ymax),
                math.hypot(bb.xmax, bb.ymax),
            )
            if max_r < inner_limit:
                inner.append(cutter)
            else:
                outer.append(cutter)
        return inner, outer

    def _build_legacy_blank(self, bd, height: float, one_piece: bool) -> Solid:
        """Fallback blank builder honoring custom subclass ``tooth_profile_2d()`` overrides."""
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        fl_h = spec.flange_height
        ov = self._UNION_OVERLAP
        pts = self.tooth_profile_2d()

        if fl_h <= 0.0:
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, 0.0) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], 0.0)]
                )
            )
            return Solid.from_native(bd.extrude(face, amount=height, dir=(0, 0, 1)))

        if not one_piece:
            body = Solid.from_native(
                bd.Cylinder(radius=self.flange_radius, height=fl_h, align=align_min)
            )
            z_lo = max(0.0, fl_h - ov)
            face = bd.Face(
                bd.Wire.make_polygon(
                    [bd.Vector(x, y, z_lo) for x, y in pts]
                    + [bd.Vector(pts[0][0], pts[0][1], z_lo)]
                )
            )
            toothed = Solid.from_native(
                bd.extrude(face, amount=height - z_lo, dir=(0, 0, 1))
            )
            return body.union(toothed)

        is_cyl_flange = math.isclose(
            self.flange_radius, self.tip_radius, abs_tol=1e-9
        )
        if is_cyl_flange:
            bot_flange = Solid.from_native(
                bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
            )
            top_flange = Solid.from_native(
                bd.Pos(0.0, 0.0, height - fl_h)
                * bd.Cylinder(radius=self.tip_radius, height=fl_h, align=align_min)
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
            top_flange = Solid.from_native(
                bd.Pos(0.0, 0.0, height - fl_h)
                * bd.Cone(
                    bottom_radius=self.tip_radius,
                    top_radius=self.flange_radius,
                    height=fl_h,
                    align=align_min,
                )
            )
        z_lo = max(0.0, fl_h - ov)
        z_hi = min(height, height - fl_h + ov)
        face = bd.Face(
            bd.Wire.make_polygon(
                [bd.Vector(x, y, z_lo) for x, y in pts]
                + [bd.Vector(pts[0][0], pts[0][1], z_lo)]
            )
        )
        toothed = Solid.from_native(
            bd.extrude(face, amount=z_hi - z_lo, dir=(0, 0, 1))
        )
        return bot_flange.union(toothed).union(top_flange)

    def _build_pulley_body(self, *, one_piece: bool) -> Solid:
        """Build a 2-piece half or 1-piece pulley using hub-first machining + shell stitch."""
        bd = require_build123d(type(self).__name__)
        spec = self.spec
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        height = spec.total_width if one_piece else spec.half_width
        fl_h = spec.flange_height

        pins: list[Solid] = []
        pockets: list[Solid] = []
        if not one_piece and self.mating_pins:
            pins, pockets = self._build_mating_pin_features(bd, height)
        extra_cutters = self._build_extra_cutters(height)

        uses_default_profile = (
            type(self).tooth_profile_2d is TimingPulley.tooth_profile_2d
        )
        body: Solid | None = None
        if uses_default_profile:
            # Machine all hub features on a 3-face cylinder strictly inside
            # root_radius, then stitch directly to the zero-boolean outer shell.
            r_hub = max(0.5 * self.root_radius, self.root_radius - 0.15)
            inner_limit = r_hub - 0.10
            cutters_inner, cutters_outer = self._partition_cutters(
                pockets + extra_cutters, inner_limit
            )
            hub = Solid.from_native(
                bd.Cylinder(radius=r_hub, height=height, align=align_min)
            )
            if pins:
                hub = hub.union(Solid.compound(pins))
            if cutters_inner:
                hub = _cut_disjoint_batches(hub, cutters_inner)

            stitched = _stitch_hub_with_pulley_shell_ocp(
                hub=hub,
                r_hub=r_hub,
                teeth=self.teeth,
                spec=spec,
                height=height,
                fl_h=fl_h,
                r_fl=self.flange_radius,
                r_tip=self.tip_radius,
                one_piece=one_piece,
            )
            if stitched is not None:
                body = (
                    _cut_disjoint_batches(stitched, cutters_outer)
                    if cutters_outer
                    else stitched
                )

        if body is None:
            # Clean fallback for custom tooth_profile_2d() overrides, enclosed
            # cavity cutters, flange_radius < tip_radius, or split hub caps.
            if uses_default_profile:
                body = _build_pulley_outer_blank_ocp(
                    teeth=self.teeth,
                    spec=spec,
                    height=height,
                    fl_h=fl_h,
                    r_fl=self.flange_radius,
                    r_tip=self.tip_radius,
                    one_piece=one_piece,
                )
            if body is None:
                body = self._build_legacy_blank(bd, height, one_piece)
            if pins:
                body = body.union(Solid.compound(pins))
            all_cutters = pockets + extra_cutters
            if all_cutters:
                body = _cut_disjoint_batches(body, all_cutters)

        label = "single solid pulley" if one_piece else "single solid half"
        assert body.solid_count == 1, f"Expected {label}, got {body.solid_count}"
        return body

    def _build_half(self) -> Solid:
        """Build one printable symmetric pulley half (``Z in [0, half_width]``)."""
        return self._build_pulley_body(one_piece=False)

    def _build_one_piece(self) -> Solid:
        """Build a monolithic support-free pulley (``Z in [0, total_width]``).

        Uses mirror-symmetric <= 45 deg beveled outer flanges so the full
        ``channel_height`` and existing belt compatibility stay unchanged while
        requiring zero supports and zero glue.
        """
        return self._build_pulley_body(one_piece=True)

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
