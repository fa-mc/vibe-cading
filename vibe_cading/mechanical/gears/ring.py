# SPDX-License-Identifier: Apache-2.0

"""InternalRingGear — parametric internal involute ring gear.

Generates an annular solid with inward-pointing involute teeth cut from a
cylindrical outer rim of configurable wall thickness.  Supports ISO 21771 /
DIN 3960 profile shift (positive shift moves tooth spaces radially outward,
matching positive-shifted external sun/planet gears in planetary gearsets)
and :class:`~vibe_cading.print_settings.ToleranceProfile`-driven flank backlash
and radial clearance.

Origin convention
-----------------
* The gear axis is ``+Z``, centered on ``(0, 0)``.
* The flat bottom face sits at ``Z = 0`` and the flat top face at
  ``Z = face_width`` (100% support-free FDM orientation).
* Tooth **Space 0** is centered on the ``+X`` axis (angle ``0``), mirroring
  :class:`~vibe_cading.mechanical.gears.base.Gear`'s convention where external
  Tooth 0 is centered on ``+X``.
"""

from __future__ import annotations

import math
import warnings
from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    Provenance,
    ServiceEnvironment,
    StructuralIntent,
)
from vibe_cading.mechanical._intent_helpers import (
    bbox_tuple,
    fdm_slicing_hints,
    functional_material_intent,
    r6,
    tolerance_contract_from_profile,
)
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

from .base import (
    _FDM_FINE_MODULE_THRESHOLD,
    _MIN_TOPLAND_FACTOR,
    Gear,
    _involute_fn,
    _require_finite_float,
    _require_int,
)

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid
    from vibe_cading.protocols import AssemblyPiece


_API_RELATIONS = {
    "InternalRingGear": {
        "related_classes": [
            "vibe_cading.mechanical.gears.spur.SpurGear",
        ],
        "mating_plane": (
            "Coaxial +Z gear axis centered at (0, 0); flat bottom face sits on "
            "Z=0 and top face at Z=face_width; internal tooth Space 0 is "
            "centered on +X"
        ),
    },
}


def _compute_internal_gear_radii(
    module: float,
    teeth: int,
    pressure_angle: float = 20.0,
    profile_shift: float = 0.0,
    *,
    backlash: float = 0.0,
    radial_clearance: float = 0.0,
) -> tuple[float, float, float, float, float]:
    """Compute ISO 21771 / DIN 3960 radii and space half-angle for an internal gear.

    Returns ``(pitch_radius, base_radius, tip_radius, root_radius, half_base_space)``,
    where ``tip_radius`` is the *innermost* radius of the inward-pointing solid
    teeth and ``root_radius`` is the *outermost* radius of the tooth spaces
    (capped automatically so the outer root-space circular width stays
    ``>= 0.25 * module`` and flanks never pinch or self-intersect).
    """
    m = _require_finite_float("module", module)
    z = _require_int("teeth", teeth)
    pa = _require_finite_float("pressure_angle", pressure_angle)
    x = _require_finite_float("profile_shift", profile_shift)
    bl = _require_finite_float("backlash", backlash)
    r_clr = _require_finite_float("radial_clearance", radial_clearance)

    if m <= 0.0:
        raise ValueError(f"module must be positive, got {m}")
    if z <= 0:
        raise ValueError(f"teeth must be a positive integer, got {z}")
    if not (0.0 < pa < 60.0):
        raise ValueError(
            f"pressure_angle must satisfy 0 < pressure_angle < 60°, got {pa}"
        )
    if bl < 0.0:
        raise ValueError(f"backlash must be >= 0, got {bl}")
    if r_clr < 0.0:
        raise ValueError(f"radial_clearance must be >= 0, got {r_clr}")

    phi = math.radians(pa)
    r_p = m * z / 2.0
    r_b = r_p * math.cos(phi)

    # Positive x shifts the internal gear profile radially outward by +x * m.
    # Inner tooth tips sit at r_a < r_p (for x=0) and move outward slightly
    # with radial clearance; outer space roots sit at r_f > r_p.
    r_a = r_p - (1.0 - x) * m + 0.5 * r_clr
    r_f_nom = r_p + (1.25 + x) * m + r_clr

    if r_a <= 0.0:
        raise ValueError(
            f"internal tip_radius={r_a:.4f} mm must be positive "
            f"(module={m}, teeth={z}, profile_shift={x})"
        )
    if r_f_nom <= r_a or r_f_nom <= r_b:
        raise ValueError(
            f"internal root_radius={r_f_nom:.4f} mm must exceed both "
            f"tip_radius={r_a:.4f} mm and base_radius={r_b:.4f} mm"
        )

    inv_phi = _involute_fn(phi)
    psi_p_space = math.pi / (2.0 * z) + 2.0 * x * math.tan(phi) / z
    # Normal flank backlash widens the internal space on both sides by bl / 2,
    # corresponding to exact base-circle angular rotation +(bl / 2) / r_b.
    half_base_space = psi_p_space + inv_phi + (bl / 2.0) / r_b
    if half_base_space <= 0.0:
        raise ValueError(
            f"profile_shift={x} yields non-positive internal space half-angle "
            f"({half_base_space:.6f} rad)"
        )

    # Dual of external topland truncation: an internal gear's tooth *space*
    # narrows as radius increases toward r_f. Cap r_f so circular root-space
    # width stays >= 0.25 * m (guaranteed non-self-intersecting root spaces).
    e_min = _MIN_TOPLAND_FACTOR * m

    def _space_width(r: float) -> float:
        if r <= r_b:
            return 2.0 * r * half_base_space
        alpha = math.acos(min(1.0, r_b / r))
        return 2.0 * r * (half_base_space - _involute_fn(alpha))

    if _space_width(r_f_nom) >= e_min:
        r_f = r_f_nom
    else:
        r_start = max(r_p, r_a, r_b * (1.0 + 1e-6))
        alpha_start = math.acos(min(1.0, r_b / r_start))
        alpha_nom = math.acos(min(1.0, r_b / r_f_nom))
        if half_base_space + alpha_start - 2.0 * math.tan(alpha_start) > 0.0:
            lo_a, hi_a = alpha_start, min(alpha_nom, math.pi / 2.0 - 1e-6)
            for _ in range(60):
                mid_a = 0.5 * (lo_a + hi_a)
                if half_base_space + mid_a - 2.0 * math.tan(mid_a) > 0.0:
                    lo_a = mid_a
                else:
                    hi_a = mid_a
            r_lo = r_b / math.cos(0.5 * (lo_a + hi_a))
        else:
            r_lo = r_start

        if _space_width(r_lo) < e_min:
            raise ValueError(
                f"internal gear parameters (teeth={z}, profile_shift={x}) "
                f"cannot maintain minimum root-space width {e_min:.4f} mm"
            )

        lo_r, hi_r = r_lo, r_f_nom
        for _ in range(60):
            mid_r = 0.5 * (lo_r + hi_r)
            if _space_width(mid_r) >= e_min:
                lo_r = mid_r
            else:
                hi_r = mid_r
        r_f = lo_r

    if r_f <= r_a or r_f <= r_b:
        raise ValueError(
            f"internal root_radius={r_f:.4f} mm collapsed to <= tip/base radius "
            f"(r_a={r_a:.4f}, r_b={r_b:.4f}) after root-space truncation"
        )

    # Verify non-self-intersecting root arc and solid inner tooth tips.
    t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
    inv_at_root = t_root - math.atan(t_root)
    if half_base_space <= inv_at_root:
        raise ValueError(
            f"internal gear tooth space self-intersects at root_radius={r_f:.4f} mm"
        )

    if r_a >= r_b:
        t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
        inv_at_tip = t_tip - math.atan(t_tip)
    else:
        inv_at_tip = 0.0

    psi_tip = half_base_space - inv_at_tip
    pitch_angle = 2.0 * math.pi / z
    tooth_tip_angle = pitch_angle - 2.0 * psi_tip
    if tooth_tip_angle <= 1e-6:
        raise ValueError(
            f"internal gear solid tooth tips collapse or overlap at "
            f"tip_radius={r_a:.4f} mm (teeth={z}, profile_shift={x}, "
            f"backlash={bl:.4f})"
        )

    return r_p, r_b, r_a, r_f, half_base_space


def internal_gear_bore_2d(
    module: float,
    teeth: int,
    pressure_angle: float = 20.0,
    profile_shift: float = 0.0,
    n_flank: int = 32,
    n_tip: int | None = None,
    n_root: int | None = None,
    *,
    backlash: float = 0.0,
    radial_clearance: float = 0.0,
) -> list[tuple[float, float]]:
    """Return the closed CCW 2D inner void polyline of an internal involute gear.

    Tooth Space 0 is centered on ``+X`` (angle ``0``).  Points advance strictly
    monotonically in polar angle (CCW) around all ``teeth`` sectors:
    right flank of Space ``i`` (rising from ``r_a`` to ``r_f``) → outer root
    arc at ``r_f`` → left flank of Space ``i`` (descending from ``r_f`` to
    ``r_a``) → inner solid-tooth tip arc at ``r_a``.
    """
    z = _require_int("teeth", teeth)
    n_flank_i = _require_int("n_flank", n_flank)
    if n_flank_i < 4:
        raise ValueError(f"n_flank must be >= 4, got {n_flank_i}")
    n_tip_i = int(n_tip) if n_tip is not None else max(3, n_flank_i // 8)
    n_root_i = int(n_root) if n_root is not None else max(2, n_flank_i // 8)

    _r_p, r_b, r_a, r_f, half_base_sp = _compute_internal_gear_radii(
        module=module,
        teeth=z,
        pressure_angle=pressure_angle,
        profile_shift=profile_shift,
        backlash=backlash,
        radial_clearance=radial_clearance,
    )

    t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
    inv_at_root = t_root - math.atan(t_root)
    if r_a >= r_b:
        t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
        inv_at_tip = t_tip - math.atan(t_tip)
        use_stub = False
    else:
        t_tip = 0.0
        inv_at_tip = 0.0
        use_stub = True

    pitch_angle = 2.0 * math.pi / z
    pts: list[tuple[float, float]] = []

    for i in range(z):
        tc = i * pitch_angle
        theta_sp_r_root = tc - half_base_sp + inv_at_root
        theta_sp_l_root = tc + half_base_sp - inv_at_root
        theta_tooth_start = tc + half_base_sp - inv_at_tip
        theta_tooth_end = tc + pitch_angle - half_base_sp + inv_at_tip

        if use_stub:
            theta_rb = tc - half_base_sp
            pts.append((r_a * math.cos(theta_rb), r_a * math.sin(theta_rb)))

        # Right flank of Space i: radius increases from max(r_a, r_b) -> r_f
        # while polar angle increases from tc - half_base_sp + inv_at_tip
        # to tc - half_base_sp + inv_at_root.
        for j in range(n_flank_i):
            t = t_tip + (t_root - t_tip) * j / (n_flank_i - 1)
            pts.append(Gear._rotate_pt(Gear._involute(t, r_b), tc - half_base_sp))

        # Outer root arc of Space i at constant radius r_f.
        for j in range(1, n_root_i + 1):
            theta = theta_sp_r_root + (theta_sp_l_root - theta_sp_r_root) * j / n_root_i
            pts.append((r_f * math.cos(theta), r_f * math.sin(theta)))

        # Left flank of Space i: radius decreases from r_f -> max(r_a, r_b)
        # while polar angle increases from tc + half_base_sp - inv_at_root
        # to tc + half_base_sp - inv_at_tip.
        for j in range(1, n_flank_i):
            t = t_root - (t_root - t_tip) * j / (n_flank_i - 1)
            p = Gear._involute(t, r_b)
            pts.append(Gear._rotate_pt((p[0], -p[1]), tc + half_base_sp))

        if use_stub:
            theta_lb = tc + half_base_sp
            pts.append((r_a * math.cos(theta_lb), r_a * math.sin(theta_lb)))

        # Inner solid-tooth tip arc at constant radius r_a between Space i and i+1.
        for j in range(1, n_tip_i):
            theta = theta_tooth_start + (theta_tooth_end - theta_tooth_start) * j / n_tip_i
            pts.append((r_a * math.cos(theta), r_a * math.sin(theta)))

    return pts


class InternalRingGear:
    """Parametric internal involute ring gear (inward-pointing teeth).

    Satisfies :class:`~vibe_cading.protocols.PartProtocol` (``.solid -> Solid``,
    ``solid_count == 1``) with zero required constructor arguments and lazy
    native ``build123d`` construction (zero CAD kernel imports at instantiation).

    Parameters
    ----------
    module:
        Gear module in mm (default ``1.25``).
    teeth:
        Number of internal teeth (default ``36``).
    face_width:
        Axial thickness along ``+Z`` in mm (default ``8.0``).
    rim_thickness:
        Radial wall thickness outside the outer tooth-root circle in mm
        (must be ``> 0``; default ``3.0``).
    pressure_angle:
        Pressure angle in degrees (default ``20.0``).
    profile_shift:
        ISO 21771 / DIN 3960 profile shift coefficient ``x``; positive values
        shift tooth spaces radially outward (default ``0.0``).
    n_flank:
        Number of sample points per involute flank (default ``32``).
    backlash:
        Optional explicit normal flank space widening in mm (``>= 0``).
        When ``None`` (default), resolves automatically to
        ``profile.free.radial`` from the active tolerance profile.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        module: float = 1.25,
        teeth: int = 36,
        face_width: float = 8.0,
        rim_thickness: float = 3.0,
        pressure_angle: float = 20.0,
        profile_shift: float = 0.0,
        n_flank: int = 32,
        backlash: float | None = None,
        profile: ProfileSpec = None,
    ) -> None:
        self.module: float = _require_finite_float("module", module)
        self.teeth: int = _require_int("teeth", teeth)
        self.face_width: float = _require_finite_float("face_width", face_width)
        self.rim_thickness: float = _require_finite_float(
            "rim_thickness", rim_thickness
        )
        self.pressure_angle: float = _require_finite_float(
            "pressure_angle", pressure_angle
        )
        self.profile_shift: float = _require_finite_float(
            "profile_shift", profile_shift
        )
        self._n_flank: int = _require_int("n_flank", n_flank)

        if self.module <= 0.0:
            raise ValueError(f"module must be positive, got {self.module}")
        if self.teeth <= 0:
            raise ValueError(f"teeth must be positive, got {self.teeth}")
        if self.face_width <= 0.0:
            raise ValueError(f"face_width must be positive, got {self.face_width}")
        if self.rim_thickness <= 0.0:
            raise ValueError(
                f"rim_thickness must be positive, got {self.rim_thickness}"
            )
        if self._n_flank < 4:
            raise ValueError(f"n_flank must be >= 4, got {self._n_flank}")

        prof: ToleranceProfile = resolve_profile(profile)
        self.profile: ToleranceProfile = prof
        if backlash is None:
            self.backlash: float = float(prof.free.radial)
        else:
            self.backlash = _require_finite_float("backlash", backlash)
            if self.backlash < 0.0:
                raise ValueError(f"backlash must be >= 0, got {self.backlash}")
        self.radial_clearance: float = 0.5 * self.backlash

        (
            self.pitch_radius,
            self.base_radius,
            self.tip_radius,
            self.root_radius,
            self._half_base_space,
        ) = _compute_internal_gear_radii(
            module=self.module,
            teeth=self.teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=self.profile_shift,
            backlash=self.backlash,
            radial_clearance=self.radial_clearance,
        )
        self.outer_radius: float = self.root_radius + self.rim_thickness

        if self.module < _FDM_FINE_MODULE_THRESHOLD:
            warnings.warn(
                f"module={self.module} mm is below {_FDM_FINE_MODULE_THRESHOLD} mm "
                "and produces very fine internal gear teeth for standard 0.4 mm "
                "FDM nozzles.",
                UserWarning,
                stacklevel=2,
            )

        self._solid: Solid | None = None

    def profile_2d(self) -> list[tuple[float, float]]:
        """Return the closed CCW 2D inner void polyline of this ring gear."""
        return internal_gear_bore_2d(
            module=self.module,
            teeth=self.teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=self.profile_shift,
            n_flank=self._n_flank,
            backlash=self.backlash,
            radial_clearance=self.radial_clearance,
        )

    @property
    def solid(self) -> Solid:
        """The backend-neutral solid representing the generated internal ring gear."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _build(self) -> Solid:
        bd = require_build123d("InternalRingGear")
        from OCP.TopoDS import TopoDS

        from vibe_cading.geometry import Solid

        r_b = self.base_radius
        r_a = self.tip_radius
        r_f = self.root_radius
        half_base_sp = self._half_base_space
        t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
        inv_at_root = t_root - math.atan(t_root)
        if r_a >= r_b:
            t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
            inv_at_tip = t_tip - math.atan(t_tip)
            use_stub = False
        else:
            t_tip = 0.0
            inv_at_tip = 0.0
            use_stub = True

        # Smooth C2 B-spline per involute flank + exact analytic circular tip
        # and root arcs keep face count ~15x smaller than faceted polylines
        # while improving geometric accuracy (< 1e-5 mm) and build speed (~15x).
        n_spline = min(max(8, self._n_flank), 16)
        pitch_angle = 2.0 * math.pi / self.teeth
        edges = []
        for i in range(self.teeth):
            tc = i * pitch_angle
            theta_sp_r_root = tc - half_base_sp + inv_at_root
            theta_sp_l_root = tc + half_base_sp - inv_at_root
            theta_tooth_start = tc + half_base_sp - inv_at_tip
            theta_tooth_end = tc + pitch_angle - half_base_sp + inv_at_tip

            r_flank = [
                (
                    *Gear._rotate_pt(
                        Gear._involute(
                            t_tip + (t_root - t_tip) * j / (n_spline - 1), r_b
                        ),
                        tc - half_base_sp,
                    ),
                    0.0,
                )
                for j in range(n_spline)
            ]
            l_flank = [
                (
                    *Gear._rotate_pt((p[0], -p[1]), tc + half_base_sp),
                    0.0,
                )
                for j in range(n_spline)
                for p in [
                    Gear._involute(
                        t_root - (t_root - t_tip) * j / (n_spline - 1), r_b
                    )
                ]
            ]

            if use_stub:
                theta_rb = tc - half_base_sp
                p_rb = (r_a * math.cos(theta_rb), r_a * math.sin(theta_rb), 0.0)
                edges.append(bd.Edge.make_line(p_rb, r_flank[0]))
            edges.append(bd.Edge.make_spline(r_flank))

            theta_rm = 0.5 * (theta_sp_r_root + theta_sp_l_root)
            p_rm = (r_f * math.cos(theta_rm), r_f * math.sin(theta_rm), 0.0)
            edges.append(bd.Edge.make_three_point_arc(r_flank[-1], p_rm, l_flank[0]))
            edges.append(bd.Edge.make_spline(l_flank))

            if use_stub:
                theta_lb = tc + half_base_sp
                p_lb = (r_a * math.cos(theta_lb), r_a * math.sin(theta_lb), 0.0)
                edges.append(bd.Edge.make_line(l_flank[-1], p_lb))
                tip_p0 = p_lb
                next_rb = tc + pitch_angle - half_base_sp
                tip_p1 = (r_a * math.cos(next_rb), r_a * math.sin(next_rb), 0.0)
            else:
                tip_p0 = l_flank[-1]
                tip_p1 = (
                    r_a * math.cos(theta_tooth_end),
                    r_a * math.sin(theta_tooth_end),
                    0.0,
                )
            theta_tm = 0.5 * (theta_tooth_start + theta_tooth_end)
            p_tm = (r_a * math.cos(theta_tm), r_a * math.sin(theta_tm), 0.0)
            edges.append(bd.Edge.make_three_point_arc(tip_p0, p_tm, tip_p1))

        inner_ccw = bd.Wire(edges)
        inner_cw = bd.Wire(TopoDS.Wire_s(inner_ccw.wrapped.Reversed()))
        outer_wire = bd.Wire.make_circle(self.outer_radius)
        ring_face = bd.Face(outer_wire, inner_wires=[inner_cw])
        ring = Solid.from_native(bd.extrude(ring_face, amount=self.face_width))

        assert ring.solid_count == 1, (
            f"InternalRingGear._build: expected single solid, got {ring.solid_count}"
        )
        return ring

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this internal ring gear."""
        prof = self.profile
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        return ManufacturingIntent(
            part=PartIdentity(
                name="internal_ring_gear",
                title=f"Internal Ring Gear (m={self.module:g}, {self.teeth}T)",
                summary=(
                    f"Monolithic internal involute ring gear (module={self.module:g} mm, "
                    f"{self.teeth} teeth, face_width={self.face_width:g} mm)."
                ),
                tags=("gear", "ring-gear", "internal-gear", "involute"),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=1,
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.16,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=45.0,
                load_type="cyclic",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=False,
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason=(
                            "Open-frame friendly, tough, low-friction internal gear teeth "
                            "(HDT @ 1.8 MPa 60-68 C -> 45 C MC1 ceiling)."
                        ),
                        rule_ref="material-selection:MAT1,MAT3",
                    ),
                    MaterialRecommendation(
                        family="PA",
                        strength="prefer",
                        reason=(
                            "High wear resistance and low friction for continuous-duty "
                            "internal gears (dry PA6 HDT @ 1.8 MPa 60-80 C -> <=45 C MC1 "
                            "ceiling; PA12 <=35 C; moisture conditioning lowers effective "
                            "HDT; enclosure + pre-dry/dry-box feed + calibrated user "
                            "ToleranceProfile key required, MAT1/MAT6/MAT7)."
                        ),
                        rule_ref="material-selection:MAT1,MAT3,MAT6,MAT7",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "Stiff, low-creep enclosed option for warm gear trains up to "
                            "65 C (enclosure + fume ventilation required, MAT6)."
                        ),
                        rule_ref="material-selection:MAT1,MAT3,MAT6",
                    ),
                ),
                drying_recommended=True,
            ),
            orientation=OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(0.0, 0.0, 0.0),
                            normal=(0.0, 0.0, -1.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Print flat on Z=0 so internal involute tooth flanks lie strictly in "
                            "XY (O2) and print 100% support-free."
                        ),
                        rule_ref="dfam-fdm:O1,O2",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.8,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=35.0,
                preferred_infill_patterns=("gyroid", "cubic", "concentric"),
                load_cases=(
                    LoadCase(
                        label="internal_ring_gear_torsion",
                        kind="torsion",
                        axis=(0.0, 0.0, 1.0),
                        duty="cyclic",
                        reason=(
                            "Internal involute teeth react meshing torque coaxially around +Z "
                            "(accepted structural-integrity:ST12 trade-off because internal "
                            "involute teeth must lie strictly in XY per O2, mitigated by >=4 "
                            "wall loops and thick outer rim)."
                        ),
                        rule_ref="structural-integrity:ST8,ST12",
                    ),
                ),
            ),
            features=(
                FeatureIntent(
                    id="internal_gear_teeth",
                    label="Internal involute gear teeth",
                    kind="mating_bore",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(0.0, 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=r6(self.root_radius),
                        length_mm=r6(self.face_width),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Accurate XY perimeter placement preserves involute flank geometry and backlash.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seam bumps on internal tooth flanks cause planet binding and noise.",
                        ),
                        FeatureConstraint(
                            rule="fine_layers",
                            value=0.16,
                            strength="prefer",
                            reason="Finer layer height yields smoother tooth contact faces.",
                        ),
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Vertical extruded internal teeth print 100% support-free on Z=0.",
                        ),
                        FeatureConstraint(
                            rule="slow_speed",
                            strength="prefer",
                            reason="Reduced outer-wall speed prevents ringing on fine internal tooth tips.",
                        ),
                    ),
                ),
            ),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.16, max_mm=0.20),
                support_reason="Flat-extruded internal ring gear prints 100% support-free on Z=0.",
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.gears.ring.InternalRingGear",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a printable m=1.25, z=36 internal ring gear."""
        ring = cls(**kwargs)
        return [(ring.solid, "InternalRingGear", "slategray")]
