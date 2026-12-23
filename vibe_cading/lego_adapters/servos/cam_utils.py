# SPDX-License-Identifier: Apache-2.0

"""Shared constants and helpers for the FDM-optimized 3-lobe servo-saver cam.

Defines the generic metric compression-spring constants, 3-lobe rounded-apex
V-cam geometry parameters, kernel-free kinematic profile evaluators, and the
exact OCCT ruled-BSpline / analytic-plane cam cutters used by
:class:`~vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown` and
:class:`~vibe_cading.lego_adapters.servos.shaft_body.ShaftBody`.

Spring compatibility (music wire / 65Mn, closed & ground ends, Ls <= 4.05 mm)
-----------------------------------------------------------------------------
- **Primary (default):** ``1.0 x 10 x 8 mm`` (wire 1.0 mm, OD 10.0 mm, ID 8.0 mm,
  free height 8.0 mm). Preload = 2.20 mm at the 5.80 mm assembled gap; min
  compressed height at full 1.40 mm cam lift is 4.40 mm (+0.35 to +0.90 mm
  anti-bind margin above Ls).
- **Alternative (drop-in):** ``0.9 x 10 x 10 mm`` (wire 0.9 mm, OD 10.0 mm,
  ID 8.2 mm, free height 10.0 mm). Preload = 4.20 mm at the same 5.80 mm
  assembled gap and 4.40 mm min compressed height, giving comparable breakaway
  torque on softer 0.9 mm wire.
"""

from __future__ import annotations

import math

from vibe_cading.geometry import Solid


# ── Spring constants ──────────────────────────────────────────────────────────
# Generic metric compression spring: 1.0 x 10 x 8 mm music wire / 65Mn
# (also compatible with 0.9 x 10 x 10 mm drop-in alternative; both share
# OD = 10.0 mm, ID = 8.0-8.2 mm, and solid height Ls <= 4.05 mm).

SPRING_OD: float          = 10.0   # spring outer diameter (mm)
SPRING_ID: float          = 8.0    # spring inner diameter (mm)
SPRING_FREE_HEIGHT: float = 8.0    # primary spring free (unloaded) height (mm)
SPRING_PRELOAD: float     = 2.2    # assembly pre-compression at rest (mm)
SPRING_GAP: float         = 5.8    # assembled spring gap: Z_ceil(20.2) - Z_seat(14.4)


# ── Cam constants ─────────────────────────────────────────────────────────────
# 3-lobe (120 deg symmetric) rounded-apex V-cam snapped to the 0.20 mm FDM
# layer grid (1.40 mm = 7 layers). At mean radius r_m = 4.225 mm, a 26 deg
# effective ramp half-angle produces alpha = 36.1 deg — steep enough to overcome
# PLA/PETG sliding friction (~17 deg) with crisp self-centering return torque.

CAM_LOBES: int               = 3      # symmetric lobe count (120 deg pitch)
CAM_LIFT: float              = 1.4    # peak-to-trough lift (mm; 7 x 0.2 mm layers)
CAM_R_INNER: float           = 3.5    # inner radius of annular cam (matches PETG pilot bore)
CAM_R_OUTER: float           = 4.95   # outer radius (clears ServoMountBase spring pocket)
CAM_STEPS: int               = 180    # angular segments for BSpline approximation (2 deg each)
CAM_RAMP_HALF_ANGLE_DEG: float = 26.0 # effective linear ramp span -> alpha ~ 36.1 deg at r_m
CAM_BLEND_DEG: float         = 10.0   # smooth C1 quadratic blend at each ramp end (deg)
CAM_APEX_FLAT_DEG: float     = 6.0    # half-width of flat trough/tooth apex (12 deg = 0.89 mm at r_m)


# ── Kernel-free kinematic helpers ─────────────────────────────────────────────

def cam_v_depth_and_slope(
    theta: float,
    cam_lift: float = CAM_LIFT,
    *,
    lobes: int = CAM_LOBES,
    phase: float = 0.0,
    ramp_half_angle_deg: float = CAM_RAMP_HALF_ANGLE_DEG,
    blend_deg: float = CAM_BLEND_DEG,
    apex_flat_deg: float = CAM_APEX_FLAT_DEG,
) -> tuple[float, float]:
    """Return ``(depth, d_depth / d_theta)`` below the crest plane at *theta* (rad).

    ``depth == cam_lift`` across each lobe's flat trough
    (``|phi| <= apex_flat_deg``) and ``depth == 0.0`` across each flat crest
    plateau (``|phi| >= apex_flat_deg + ramp_half_angle_deg + blend_deg``).
    Between them, a C1-continuous quadratic-linear-quadratic ramp transitions
    smoothly with linear slope ``cam_lift / (r_m * rad(ramp_half_angle_deg))``.
    """
    if lobes < 1:
        raise ValueError(f"lobes must be >= 1, got {lobes}")
    if ramp_half_angle_deg <= 0.0:
        raise ValueError(f"ramp_half_angle_deg must be > 0, got {ramp_half_angle_deg}")
    if blend_deg < 0.0:
        raise ValueError(f"blend_deg must be >= 0, got {blend_deg}")
    if apex_flat_deg < 0.0:
        raise ValueError(f"apex_flat_deg must be >= 0, got {apex_flat_deg}")
    if blend_deg > ramp_half_angle_deg:
        raise ValueError(
            f"blend_deg ({blend_deg}) must be <= ramp_half_angle_deg ({ramp_half_angle_deg}) "
            "so trough and crest quadratic blends do not overlap"
        )
    half_period_deg = 180.0 / lobes
    a0 = apex_flat_deg
    ramp_total = ramp_half_angle_deg + blend_deg
    a1 = a0 + ramp_total
    if a1 >= half_period_deg - 1e-6:
        raise ValueError(
            f"Cam half-lobe extent ({a1:.2f} deg) must be < half-period "
            f"({half_period_deg:.2f} deg)"
        )

    period = 2.0 * math.pi / lobes
    phi = ((theta + phase / lobes + 0.5 * period) % period) - 0.5 * period
    sgn = 1.0 if phi >= 0.0 else -1.0
    a = abs(math.degrees(phi))

    if a <= a0:
        return cam_lift, 0.0
    if a >= a1:
        return 0.0, 0.0

    u = (a - a0) / ramp_total
    b = blend_deg / ramp_total if ramp_total > 0.0 else 0.0
    du_dtheta = sgn * (180.0 / math.pi) / ramp_total

    if b <= 1e-9:
        f = 1.0 - u
        df_du = -1.0
    elif u < b:
        coeff = 1.0 / (2.0 * b * (1.0 - b))
        f = 1.0 - coeff * u * u
        df_du = -2.0 * coeff * u
    elif u > 1.0 - b:
        coeff = 1.0 / (2.0 * b * (1.0 - b))
        f = coeff * (1.0 - u) * (1.0 - u)
        df_du = -2.0 * coeff * (1.0 - u)
    else:
        f = 0.5 - (u - 0.5) / (1.0 - b)
        df_du = -1.0 / (1.0 - b)
    return cam_lift * f, cam_lift * df_du * du_dtheta


def cam_v_lift_for_angle(
    theta_deg: float,
    cam_lift: float = CAM_LIFT,
    *,
    lobes: int = CAM_LOBES,
    ramp_half_angle_deg: float = CAM_RAMP_HALF_ANGLE_DEG,
    blend_deg: float = CAM_BLEND_DEG,
    apex_flat_deg: float = CAM_APEX_FLAT_DEG,
    samples: int = 720,
) -> float:
    """Compute exact axial cam lift ``Z_lift(theta) = max_phi [h(phi) - h(phi - theta)]``.

    At rest (``theta_deg == 0``), returns ``0.0``. Across ``0 < theta <= ramp_total``,
    climbs smoothly to ``cam_lift`` with zero deadband; across the crest plateau up
    to ``180 / lobes`` degrees, stays constant at ``cam_lift``.
    """
    theta_rad = math.radians(theta_deg)
    period = 2.0 * math.pi / lobes
    best = 0.0
    for i in range(samples):
        phi = period * i / samples
        h1 = cam_lift - cam_v_depth_and_slope(
            phi,
            cam_lift,
            lobes=lobes,
            ramp_half_angle_deg=ramp_half_angle_deg,
            blend_deg=blend_deg,
            apex_flat_deg=apex_flat_deg,
        )[0]
        h2 = cam_lift - cam_v_depth_and_slope(
            phi - theta_rad,
            cam_lift,
            lobes=lobes,
            ramp_half_angle_deg=ramp_half_angle_deg,
            blend_deg=blend_deg,
            apex_flat_deg=apex_flat_deg,
        )[0]
        if h1 - h2 > best:
            best = h1 - h2
    return best


# ── Exact zero-ripple V-cam cutter ────────────────────────────────────────────

def _ramp_breakpoints(th0: float, th1: float, blend_deg: float) -> list[float]:
    """Return analytic angular breakpoints matching quadratic-linear-quadratic zones."""
    b_rad = math.radians(blend_deg)
    mid = 0.5 * (th0 + th1)
    if b_rad <= 1e-9 or 2.0 * b_rad >= (th1 - th0) - 1e-9:
        return [th0, mid, th1]
    return [th0, th0 + b_rad, mid, th1 - b_rad, th1]


def _make_c1_ruled_ramp(
    r_in: float,
    r_out: float,
    th0: float,
    th1: float,
    face_z: float,
    cam_lift: float,
    *,
    lobes: int,
    phase: float,
    ramp_half_angle_deg: float,
    blend_deg: float,
    apex_flat_deg: float,
):
    """Build an untwisted, zero-overshoot ruled BSpline ramp face + boundary curves.

    Both boundary curves share an identical angle-parameterized knot vector so
    every v-isocurve is a strictly horizontal radial line (``n · r_hat == 0``),
    and Bezier convex-hull clamping keeps Z strictly inside ``[z_lo, z_hi]``.
    """
    from OCP.Geom import Geom_BSplineCurve, Geom_BSplineSurface
    from OCP.TColgp import TColgp_Array1OfPnt, TColgp_Array2OfPnt
    from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    from OCP.gp import gp_Pnt

    bps = _ramp_breakpoints(th0, th1, blend_deg)
    n_seg = len(bps) - 1
    z_lo = face_z - cam_lift
    z_hi = face_z

    def _poles_for_r(r: float) -> list:
        poles: list = []
        for i in range(n_seg):
            ta, tb = bps[i], bps[i + 1]
            dt = tb - ta
            da, dda = cam_v_depth_and_slope(
                ta,
                cam_lift,
                lobes=lobes,
                phase=phase,
                ramp_half_angle_deg=ramp_half_angle_deg,
                blend_deg=blend_deg,
                apex_flat_deg=apex_flat_deg,
            )
            db, ddb = cam_v_depth_and_slope(
                tb,
                cam_lift,
                lobes=lobes,
                phase=phase,
                ramp_half_angle_deg=ramp_half_angle_deg,
                blend_deg=blend_deg,
                apex_flat_deg=apex_flat_deg,
            )
            za, zpa = face_z - da, -dda
            zb, zpb = face_z - db, -ddb

            # Standard cubic Bezier circular-arc tangent scale for exact radius r.
            arc_s = r * (4.0 / 3.0) * math.tan(dt / 4.0)
            ca, sa = math.cos(ta), math.sin(ta)
            cb, sb = math.cos(tb), math.sin(tb)

            p0 = gp_Pnt(r * ca, r * sa, za)
            p1 = gp_Pnt(
                r * ca - arc_s * sa,
                r * sa + arc_s * ca,
                min(z_hi, max(z_lo, za + (dt / 3.0) * zpa)),
            )
            p2 = gp_Pnt(
                r * cb + arc_s * sb,
                r * sb - arc_s * cb,
                min(z_hi, max(z_lo, zb - (dt / 3.0) * zpb)),
            )
            p3 = gp_Pnt(r * cb, r * sb, zb)
            if i == 0:
                poles.append(p0)
            poles.extend([p1, p2, p3])
        return poles

    poles_in = _poles_for_r(r_in)
    poles_out = _poles_for_r(r_out)
    n_u = len(poles_in)

    u_knots = TColStd_Array1OfReal(1, n_seg + 1)
    u_mults = TColStd_Array1OfInteger(1, n_seg + 1)
    for k in range(n_seg + 1):
        u_knots.SetValue(k + 1, bps[k])
        u_mults.SetValue(k + 1, 4 if (k == 0 or k == n_seg) else 3)

    v_knots = TColStd_Array1OfReal(1, 2)
    v_knots.SetValue(1, 0.0)
    v_knots.SetValue(2, 1.0)
    v_mults = TColStd_Array1OfInteger(1, 2)
    v_mults.SetValue(1, 2)
    v_mults.SetValue(2, 2)

    surf_poles = TColgp_Array2OfPnt(1, n_u, 1, 2)
    c_in_poles = TColgp_Array1OfPnt(1, n_u)
    c_out_poles = TColgp_Array1OfPnt(1, n_u)
    for idx in range(n_u):
        surf_poles.SetValue(idx + 1, 1, poles_in[idx])
        surf_poles.SetValue(idx + 1, 2, poles_out[idx])
        c_in_poles.SetValue(idx + 1, poles_in[idx])
        c_out_poles.SetValue(idx + 1, poles_out[idx])

    surf = Geom_BSplineSurface(surf_poles, u_knots, v_knots, u_mults, v_mults, 3, 1)
    c_in = Geom_BSplineCurve(c_in_poles, u_knots, u_mults, 3)
    c_out = Geom_BSplineCurve(c_out_poles, u_knots, u_mults, 3)

    # Relax C0 interior knots to C1 so downstream meshing stays smooth across zone joins.
    for k in range(n_seg, 1, -1):
        surf.RemoveUKnot(k, 2, 1e-4)
        c_in.RemoveKnot(k, 2, 1e-4)
        c_out.RemoveKnot(k, 2, 1e-4)

    return surf, c_in, c_out


def build_v_cam_cutter(
    face_z: float,
    r_inner: float,
    r_outer: float,
    cam_lift: float,
    *,
    lobes: int = CAM_LOBES,
    phase: float = 0.0,
    cut_upward: bool = True,
    ramp_half_angle_deg: float = CAM_RAMP_HALF_ANGLE_DEG,
    blend_deg: float = CAM_BLEND_DEG,
    apex_flat_deg: float = CAM_APEX_FLAT_DEG,
    overcut: float = 0.3,
    extrude_h: float | None = None,
) -> Solid:
    """Build a watertight annular N-lobe rounded-apex V-cam boolean cutter.

    Constructs the closed 360 deg cutter solid directly from exact analytic
    planar trough/crest sectors joined to untwisted C1 ruled-BSpline ramps.
    This eliminates both the self-touching 0/2pi seam and BSpline plateau
    ringing so boolean cuts and layer-by-layer DfAM slices stay exact.
    """
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
    )
    from OCP.BRepLib import BRepLib
    from OCP.Geom import Geom_Circle, Geom_CylindricalSurface
    from OCP.Precision import Precision
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Pnt

    if lobes < 1:
        raise ValueError(f"lobes must be >= 1, got {lobes}")
    if r_outer <= r_inner:
        raise ValueError(f"r_outer ({r_outer}) must be > r_inner ({r_inner})")
    if cam_lift <= 0.0:
        raise ValueError(f"cam_lift must be > 0, got {cam_lift}")
    if extrude_h is not None and extrude_h <= 0.0:
        raise ValueError(f"extrude_h must be > 0, got {extrude_h}")
    cam_v_depth_and_slope(
        0.0,
        cam_lift,
        lobes=lobes,
        phase=phase,
        ramp_half_angle_deg=ramp_half_angle_deg,
        blend_deg=blend_deg,
        apex_flat_deg=apex_flat_deg,
    )

    r_in = max(0.1, r_inner - overcut)
    r_out = r_outer + overcut
    z_crest = face_z
    z_trough = face_z - cam_lift
    resolved_extrude = max(cam_lift + 2.0, 20.0) if extrude_h is None else float(extrude_h)
    z_cap = (z_crest + resolved_extrude) if cut_upward else (z_trough - resolved_extrude)

    period = 2.0 * math.pi / lobes
    phase_shift = -phase / lobes
    a0 = math.radians(apex_flat_deg)
    a1 = math.radians(apex_flat_deg + ramp_half_angle_deg + blend_deg)
    if a1 >= 0.5 * period - 1e-6:
        raise ValueError(
            f"Cam half-lobe extent ({math.degrees(a1):.2f} deg) must be < half-period "
            f"({math.degrees(0.5 * period):.2f} deg)"
        )

    segments: list[tuple[str, float, float, float, float]] = []
    for k in range(lobes):
        c = k * period + phase_shift
        if a0 > 1e-9:
            segments.append(("flat", c - a0, c + a0, z_trough, z_trough))
        segments.append(("ramp", c + a0, c + a1, z_trough, z_crest))
        segments.append(("flat", c + a1, c + period - a1, z_crest, z_crest))
        segments.append(("ramp", c + period - a1, c + period - a0, z_crest, z_trough))

    def _arc_edge(r: float, z: float, th0: float, th1: float):
        circ = Geom_Circle(gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), r)
        return BRepBuilderAPI_MakeEdge(circ, th0, th1).Edge()

    def _line_edge(p0, p1):
        return BRepBuilderAPI_MakeEdge(p0, p1).Edge()

    def _pt(r: float, th: float, z: float):
        return gp_Pnt(r * math.cos(th), r * math.sin(th), z)

    def _rev(edge):
        return TopoDS.Edge_s(edge.Reversed())

    sewer = BRepBuilderAPI_Sewing(1e-6)
    for kind, th0, th1, z0, z1 in segments:
        if kind == "flat":
            e_in = _arc_edge(r_in, z0, th0, th1)
            e_out = _arc_edge(r_out, z0, th0, th1)
            e_r0 = _line_edge(_pt(r_in, th0, z0), _pt(r_out, th0, z0))
            e_r1 = _line_edge(_pt(r_in, th1, z0), _pt(r_out, th1, z0))
            wire = BRepBuilderAPI_MakeWire(e_r0, e_out, _rev(e_r1), _rev(e_in)).Wire()
            f_cam = BRepBuilderAPI_MakeFace(wire, True).Face()
        else:
            surf, c_in, c_out = _make_c1_ruled_ramp(
                r_in,
                r_out,
                th0,
                th1,
                face_z,
                cam_lift,
                lobes=lobes,
                phase=phase,
                ramp_half_angle_deg=ramp_half_angle_deg,
                blend_deg=blend_deg,
                apex_flat_deg=apex_flat_deg,
            )
            f_cam = BRepBuilderAPI_MakeFace(surf, Precision.Confusion_s()).Face()
            e_in = BRepBuilderAPI_MakeEdge(c_in).Edge()
            e_out = BRepBuilderAPI_MakeEdge(c_out).Edge()

        sewer.Add(f_cam)

        ec_in = _arc_edge(r_in, z_cap, th0, th1)
        ec_out = _arc_edge(r_out, z_cap, th0, th1)
        ec_r0 = _line_edge(_pt(r_in, th0, z_cap), _pt(r_out, th0, z_cap))
        ec_r1 = _line_edge(_pt(r_in, th1, z_cap), _pt(r_out, th1, z_cap))
        w_cap = BRepBuilderAPI_MakeWire(ec_r0, ec_out, _rev(ec_r1), _rev(ec_in)).Wire()
        f_cap = BRepBuilderAPI_MakeFace(w_cap, True).Face()
        sewer.Add(f_cap)

        for r_wall, e_bot_c, e_top_c in ((r_in, e_in, ec_in), (r_out, e_out, ec_out)):
            cyl_surf = Geom_CylindricalSurface(
                gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), r_wall
            )
            ev0 = _line_edge(_pt(r_wall, th0, z0), _pt(r_wall, th0, z_cap))
            ev1 = _line_edge(_pt(r_wall, th1, z1), _pt(r_wall, th1, z_cap))
            w_wall = BRepBuilderAPI_MakeWire(e_bot_c, ev1, _rev(e_top_c), _rev(ev0)).Wire()
            BRepLib.BuildCurves3d_s(w_wall)
            f_wall = BRepBuilderAPI_MakeFace(cyl_surf, w_wall, True).Face()
            sewer.Add(f_wall)

    sewer.Perform()
    sewed = sewer.SewedShape()
    exp = TopExp_Explorer(sewed, TopAbs_SHELL)
    if not exp.More():
        raise RuntimeError("V-cam cutter sewing produced no closed shell")
    shell = TopoDS.Shell_s(exp.Current())
    solid_maker = BRepBuilderAPI_MakeSolid(shell)
    if not solid_maker.IsDone():
        raise RuntimeError("BRepBuilderAPI_MakeSolid failed for V-cam cutter")
    fixer = ShapeFix_Solid(solid_maker.Solid())
    fixer.Perform()
    res = Solid(fixer.Solid())
    if res.volume < 0.0:
        res = Solid(fixer.Solid().Reversed())
    return res


def cut_v_cam(
    part: Solid,
    face_z: float,
    r_inner: float,
    r_outer: float,
    cam_lift: float,
    *,
    lobes: int = CAM_LOBES,
    phase: float = 0.0,
    cut_upward: bool = True,
    ramp_half_angle_deg: float = CAM_RAMP_HALF_ANGLE_DEG,
    blend_deg: float = CAM_BLEND_DEG,
    apex_flat_deg: float = CAM_APEX_FLAT_DEG,
) -> Solid:
    """Carve an exact N-lobe rounded-apex V-cam annular surface into *part*.

    Automatically extends the waste-side cutter height past *part*'s bounding
    box so tall blanks never retain uncut caps or wafers.
    """
    bb = part.bounding_box()
    if cut_upward:
        extrude_h = max(cam_lift + 2.0, (bb.zmax - face_z) + 2.0)
    else:
        extrude_h = max(cam_lift + 2.0, ((face_z - cam_lift) - bb.zmin) + 2.0)

    cutter = build_v_cam_cutter(
        face_z=face_z,
        r_inner=r_inner,
        r_outer=r_outer,
        cam_lift=cam_lift,
        lobes=lobes,
        phase=phase,
        cut_upward=cut_upward,
        ramp_half_angle_deg=ramp_half_angle_deg,
        blend_deg=blend_deg,
        apex_flat_deg=apex_flat_deg,
        extrude_h=extrude_h,
    )
    return part.cut(cutter)


# ── Sinusoidal / multi-profile cam helper (backward-compatible) ───────────────

def cut_sinusoidal_cam(
    part: Solid,
    face_z: float,
    r_inner: float,
    r_outer: float,
    cam_lift: float,
    steps: int = CAM_STEPS,
    phase: float = 0.0,
    cut_upward: bool = True,
    profile: str = "sinusoidal",
    lobes: int = CAM_LOBES,
) -> Solid:
    """Carve an N-lobe annular cam ramp into *part*.

    Supports ``profile="rounded-v"`` (delegating to the exact zero-ripple
    :func:`cut_v_cam` cutter used by the FDM-optimized 3-lobe servo saver) as
    well as ``"sinusoidal"``, ``"v-shape"`` / ``"v-shape-fourier"``, and
    ``"linear-smoothed"`` profiles for arbitrary lobe counts ``lobes >= 1``.

    Parameters
    ----------
    part : Solid
        The target solid to cut.
    face_z : float
        Z height of the flat crest reference plane.
    r_inner, r_outer : float
        Inner and outer radii of the annular cam zone.
    cam_lift : float
        Peak-to-trough cam lift height (mm).
    steps : int
        Number of angular segments for the BSpline grid (ignored by
        ``profile="rounded-v"``). Default ``CAM_STEPS`` (180).
    phase : float
        Phase offset in radians added to ``lobes * theta``.
    cut_upward : bool
        If True, remove material above the cam surface (crown ramp).
        If False, remove material below the cam surface (body valleys).
    profile : str
        ``"sinusoidal"`` (default), ``"v-shape"`` / ``"v-shape-fourier"``,
        ``"linear-smoothed"``, or ``"rounded-v"``.
    lobes : int
        Number of symmetric cam lobes around 360 deg. Default ``CAM_LOBES`` (3).
    """
    if lobes < 1:
        raise ValueError(f"lobes must be >= 1, got {lobes}")

    if profile == "rounded-v":
        return cut_v_cam(
            part,
            face_z=face_z,
            r_inner=r_inner,
            r_outer=r_outer,
            cam_lift=cam_lift,
            lobes=lobes,
            phase=phase,
            cut_upward=cut_upward,
        )

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCP.Precision import Precision
    from OCP.TColgp import TColgp_Array2OfPnt
    from OCP.gp import gp_Pnt, gp_Vec

    overcut = 0.3
    n_r = 5
    n_theta = steps + 1
    period = 2.0 * math.pi / lobes

    r_ext_inner = max(0.1, r_inner - overcut)
    r_ext_outer = r_outer + overcut

    pts_arr = TColgp_Array2OfPnt(1, n_r, 1, n_theta)
    for i_r in range(n_r):
        r = r_ext_inner + (r_ext_outer - r_ext_inner) * i_r / (n_r - 1)
        for i_theta in range(n_theta):
            theta = 2.0 * math.pi * i_theta / (n_theta - 1)
            x = lobes * theta + phase
            if profile in ("v-shape", "v-shape-fourier"):
                val = (
                    math.cos(x)
                    + (1.0 / 9.0) * math.cos(3.0 * x)
                    + (1.0 / 25.0) * math.cos(5.0 * x)
                )
                peak = 1.0 + 1.0 / 9.0 + 1.0 / 25.0
                depth = (cam_lift / 2.0) * (1.0 + val / peak)
            elif profile == "linear-smoothed":
                cycle = ((theta + phase / lobes) % period) / (0.5 * period)
                t = cycle if cycle <= 1.0 else 2.0 - cycle
                b = 0.1
                if t < b:
                    coeff = 1.0 / (2.0 * b * (1.0 - b))
                    f = 1.0 - coeff * t * t
                elif t > 1.0 - b:
                    coeff = 1.0 / (2.0 * b * (1.0 - b))
                    f = coeff * (1.0 - t) * (1.0 - t)
                else:
                    f = 0.5 - (t - 0.5) / (1.0 - b)
                depth = cam_lift * f
            else:  # sinusoidal
                depth = (cam_lift / 2.0) * (1.0 + math.cos(x))
            z = face_z - depth
            pts_arr.SetValue(
                i_r + 1,
                i_theta + 1,
                gp_Pnt(r * math.cos(theta), r * math.sin(theta), z),
            )

    spline_builder = GeomAPI_PointsToBSplineSurface(
        pts_arr, DegMin=1, DegMax=3, Tol3D=0.001
    )
    if not spline_builder.IsDone():
        raise ValueError("B-spline approximation failed")
    sin_face = BRepBuilderAPI_MakeFace(
        spline_builder.Surface(), Precision.Confusion_s()
    ).Face()

    bb = part.bounding_box()
    if cut_upward:
        extrude_h = max(cam_lift + 2.0, (bb.zmax - (face_z - cam_lift)) + 2.0)
    else:
        extrude_h = max(cam_lift + 2.0, (face_z - bb.zmin) + 2.0)
    direction = gp_Vec(0, 0, extrude_h if cut_upward else -extrude_h)
    prism = BRepPrimAPI_MakePrism(sin_face, direction)
    prism.Build()
    if not prism.IsDone():
        raise RuntimeError("BRepPrimAPI_MakePrism failed for sinusoidal cam cutter")

    return part.cut(Solid(prism.Shape()))
