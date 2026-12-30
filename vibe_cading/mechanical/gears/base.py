# SPDX-License-Identifier: Apache-2.0

"""Gear ABC plus shared involute primitives.

The shared primitives — :meth:`Gear.involute_tooth_profile_2d`,
:meth:`Gear.gear_blank_with_teeth_2d`, :meth:`Gear.bore_cutter`,
:meth:`Gear.from_iso` — are ``@classmethod`` helpers so that any caller
(inheriting subclass or not) can invoke them as
``Gear.involute_tooth_profile_2d(module=…, teeth=…, pressure_angle=…)``.
This shape is deliberately chosen because ``RackGear`` does not inherit
from :class:`Gear` (rack geometry has no ``teeth`` / ``bore`` parameters)
yet still benefits from the shared involute math.  See
``.agents/plans/2026-05-13-pre-oss-models-structure_design.md`` §Phase 6
for the design rationale.
"""

from __future__ import annotations

import inspect
import math
import numbers
import warnings
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from .bore import Bore

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid


# ISO 54 / DIN 780 standard module series for spur gears (subset of common
# values).  Used by :meth:`Gear.from_iso` to validate that the chosen module
# is a real industry value rather than an arbitrary float.
ISO_STANDARD_MODULES: tuple[float, ...] = (
    0.5, 0.8, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0,
)

# ISO 21771 / DIN 3960 minimum circular topland factor (s_a >= 0.25 * m) used
# when truncating positive-shifted pinions so tooth tips stay printable and
# never pinch to a knife edge or self-intersect.
_MIN_TOPLAND_FACTOR: float = 0.25
_MIN_GEAR_TEETH: int = 6
_FDM_FINE_MODULE_THRESHOLD: float = 0.8


def _involute_fn(alpha_rad: float) -> float:
    """Standard involute function ``inv(alpha) = tan(alpha) - alpha``."""
    return math.tan(alpha_rad) - alpha_rad


def _inv_involute(y: float) -> float:
    """Invert ``tan(alpha) - alpha = y`` for ``alpha in [0, pi/2)``.

    Uses Newton-Raphson safeguarded by strict bracketing so convergence is
    unconditional and accurate to ``< 1e-13`` rad across all physical gear
    pressure angles.
    """
    if not math.isfinite(y) or y < 0.0:
        raise ValueError(f"Inverse involute requires finite y >= 0, got {y}")
    if y == 0.0:
        return 0.0

    lo = 0.0
    hi = math.pi / 2.0 - 1e-9
    alpha = min((3.0 * y) ** (1.0 / 3.0), hi) if y < 1.0 else math.atan(y + 1.0)
    for _ in range(64):
        f = math.tan(alpha) - alpha - y
        if abs(f) < 1e-14:
            return alpha
        if f > 0.0:
            hi = alpha
        else:
            lo = alpha
        tan_a = math.tan(alpha)
        df = tan_a * tan_a
        if df > 1e-15:
            cand = alpha - f / df
            if lo < cand < hi:
                alpha = cand
                continue
        alpha = 0.5 * (lo + hi)
    return alpha


def _require_finite_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return fval


def _require_int(name: str, value: object) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        fval = float(value)
        if math.isfinite(fval) and fval.is_integer():
            return int(fval)
    raise ValueError(f"{name} must be an integer, got {value!r}")


_GEAR_INTERNAL_MODULES: frozenset[str] = frozenset({
    "vibe_cading.mechanical.gears.base",
    "vibe_cading.mechanical.gears.spur",
    "vibe_cading.mechanical.gears.helical",
    "vibe_cading.mechanical.gears.bevel",
})


def _caller_stacklevel() -> int:
    """Return ``warnings.warn`` stacklevel pointing to the first frame outside gear constructors."""
    frame = inspect.currentframe()
    level = 1
    try:
        while frame is not None:
            mod_name = frame.f_globals.get("__name__", "")
            if mod_name not in _GEAR_INTERNAL_MODULES:
                return max(2, level - 1)
            frame = frame.f_back
            level += 1
        return 2
    finally:
        del frame


def _bore_max_radius(bore: float | Bore) -> float:
    """Return the maximum radial extent of a gear bore specification."""
    if isinstance(bore, numbers.Real) and not isinstance(bore, bool):
        diam = _require_finite_float("bore", bore)
        if diam <= 0.0:
            raise ValueError(f"bore diameter must be positive, got {diam}")
        return diam / 2.0
    if isinstance(bore, Bore):
        pts = bore.profile_2d()
        if len(pts) < 3:
            raise ValueError(
                f"Bore profile must contain at least 3 points, got {len(pts)}"
            )
        return max(math.hypot(px, py) for px, py in pts)
    raise TypeError(
        f"bore must be a float diameter, a Bore instance, or None; got {type(bore).__name__}"
    )


def _compute_external_gear_radii(
    module: float,
    teeth: int,
    pressure_angle: float = 20.0,
    profile_shift: float = 0.0,
    *,
    backlash: float = 0.0,
    tip_shortening: float = 0.0,
) -> tuple[float, float, float, float, float]:
    """Compute ISO 21771 / DIN 3960 radii and base half-angle for an external gear.

    Returns ``(pitch_radius, base_radius, root_radius, tip_radius, half_base)``
    with automatic topland truncation enforcing ``s_a >= 0.25 * module`` so
    positive-shifted pinions (e.g. 8T at ``x = +0.53``) never pinch or
    self-intersect.
    """
    m = _require_finite_float("module", module)
    z = _require_int("teeth", teeth)
    pa = _require_finite_float("pressure_angle", pressure_angle)
    x = _require_finite_float("profile_shift", profile_shift)
    bl = _require_finite_float("backlash", backlash)
    k = _require_finite_float("tip_shortening", tip_shortening)

    if m <= 0.0:
        raise ValueError(f"module must be positive, got {m}")
    if z < _MIN_GEAR_TEETH:
        raise ValueError(
            f"teeth must be >= {_MIN_GEAR_TEETH} for a valid involute gear, got {z}"
        )
    if not (0.0 < pa < 60.0):
        raise ValueError(
            f"pressure_angle must satisfy 0 < pressure_angle < 60°, got {pa}"
        )
    if bl < 0.0:
        raise ValueError(f"backlash must be >= 0, got {bl}")
    if k < 0.0:
        raise ValueError(f"tip_shortening must be >= 0, got {k}")

    phi = math.radians(pa)
    r_p = m * z / 2.0
    r_b = r_p * math.cos(phi)
    r_f = r_p - (1.25 - x) * m
    if r_f <= 0.0:
        raise ValueError(
            f"profile_shift={x} yields non-positive root_radius={r_f:.4f} mm "
            f"for module={m}, teeth={z}"
        )

    r_a_nom = r_p + (1.0 + x - k) * m
    if r_a_nom <= r_p:
        raise ValueError(
            f"profile_shift={x} (tip_shortening={k}) yields tip_radius="
            f"{r_a_nom:.4f} mm <= pitch_radius={r_p:.4f} mm"
        )

    inv_phi = _involute_fn(phi)
    psi_p = math.pi / (2.0 * z) + 2.0 * x * math.tan(phi) / z
    half_base = psi_p + inv_phi - (bl / 2.0) / r_b
    if half_base <= 0.0:
        raise ValueError(
            f"profile_shift={x} and backlash={bl} yield non-positive base "
            f"tooth angular half-thickness ({half_base:.6f} rad)"
        )

    s_min = _MIN_TOPLAND_FACTOR * m

    def _tooth_thickness(r: float) -> float:
        if r <= r_b:
            return 2.0 * r * half_base
        alpha = math.acos(min(1.0, r_b / r))
        return 2.0 * r * (half_base - _involute_fn(alpha))

    if _tooth_thickness(r_a_nom) >= s_min:
        r_a = r_a_nom
    else:
        # s(alpha) = 2*r_b*(half_base - tan(alpha) + alpha)/cos(alpha) is
        # unimodal with a unique peak where half_base + alpha - 2*tan(alpha)=0.
        # Locate r_lo >= r_p at or past that peak so _tooth_thickness is
        # strictly decreasing on [r_lo, r_a_nom].
        alpha_nom = math.acos(min(1.0, r_b / r_a_nom))
        if half_base + phi - 2.0 * math.tan(phi) > 0.0:
            lo_a, hi_a = phi, min(alpha_nom, math.pi / 2.0 - 1e-6)
            for _ in range(60):
                mid_a = 0.5 * (lo_a + hi_a)
                if half_base + mid_a - 2.0 * math.tan(mid_a) > 0.0:
                    lo_a = mid_a
                else:
                    hi_a = mid_a
            r_lo = r_b / math.cos(0.5 * (lo_a + hi_a))
        else:
            r_lo = r_p

        if _tooth_thickness(r_lo) < s_min:
            raise ValueError(
                f"profile_shift={x} cannot achieve minimum topland thickness "
                f"0.25*m ({s_min:.4f} mm) above pitch_radius={r_p:.4f} mm"
            )

        lo_r, hi_r = r_lo, r_a_nom
        for _ in range(60):
            mid_r = 0.5 * (lo_r + hi_r)
            if _tooth_thickness(mid_r) >= s_min:
                lo_r = mid_r
            else:
                hi_r = mid_r
        r_a = lo_r

    if r_a <= r_p:
        raise ValueError(
            f"profile_shift={x} collapses tip_radius={r_a:.4f} mm <= "
            f"pitch_radius={r_p:.4f} mm after topland truncation"
        )

    t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
    inv_at_tip = t_tip - math.atan(t_tip)
    if half_base <= inv_at_tip:
        raise ValueError(
            f"profile_shift={x} causes self-intersecting tooth tips "
            f"(half_base={half_base:.6f} <= inv_tip={inv_at_tip:.6f})"
        )

    pitch_angle = 2.0 * math.pi / z
    if r_f >= r_b:
        t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
        inv_at_root = t_root - math.atan(t_root)
    else:
        inv_at_root = 0.0
    if 2.0 * (half_base - inv_at_root) >= pitch_angle:
        raise ValueError(
            f"profile_shift={x} causes adjacent teeth to overlap at "
            f"root_radius={r_f:.4f} mm"
        )

    return r_p, r_b, r_f, r_a, half_base


class Gear(ABC):
    """Abstract base class for parametric involute gears.

    Origin convention: the gear axis is the +Z axis with the pitch circle
    centred on ``(0, 0)``.  The bottom face sits at ``Z = 0`` and the top
    face at ``Z = face_width`` (matching :meth:`SpurGear._build`).

    Shared geometry primitives (involute flank, full toothed cross-section,
    bore cutter, mesh-pair assembly) live on :class:`Gear` itself as
    ``@classmethod`` / instance methods so they can be consumed by callers
    that do *not* inherit from :class:`Gear` (notably :class:`RackGear`).
    """

    def __init__(
        self,
        module: float,
        teeth: int,
        face_width: float,
        bore: float | Bore | None = None,
        pressure_angle: float = 20.0,
        profile_shift: float = 0.0,
    ) -> None:
        self.module = _require_finite_float("module", module)
        self.teeth = _require_int("teeth", teeth)
        self.face_width = _require_finite_float("face_width", face_width)
        # Accept either a plain bore-diameter float (legacy interface) or a
        # composable :class:`Bore` instance (new Phase 6 interface).  ``None``
        # still means "no bore" — solid hub.
        self.bore = bore
        self.pressure_angle = _require_finite_float("pressure_angle", pressure_angle)
        self.profile_shift = _require_finite_float("profile_shift", profile_shift)

        if self.module <= 0.0:
            raise ValueError(f"module must be positive, got {self.module}")
        if self.face_width <= 0.0:
            raise ValueError(f"face_width must be positive, got {self.face_width}")

        (
            self.pitch_radius,
            self.base_radius,
            self.root_radius,
            self.tip_radius,
            _half_base,
        ) = _compute_external_gear_radii(
            module=self.module,
            teeth=self.teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=self.profile_shift,
        )

        if self.bore is not None:
            bore_max_r = _bore_max_radius(self.bore)
            if bore_max_r >= self.root_radius:
                raise ValueError(
                    f"bore maximum radius ({bore_max_r:.3f} mm) encroaches on "
                    f"root_radius ({self.root_radius:.3f} mm) for "
                    f"module={self.module}, teeth={self.teeth}, "
                    f"profile_shift={self.profile_shift}. "
                    "Reduce bore size or increase tooth count / profile shift."
                )

        phi = math.radians(self.pressure_angle)
        z_min_base = int(2.0 / (math.sin(phi) ** 2))
        z_min_shifted = z_min_base * (1.0 - self.profile_shift)
        warn_level = _caller_stacklevel()
        if self.teeth < z_min_shifted:
            rec_x_t = 1.0 - self.teeth * (math.sin(phi) ** 2) / 2.0
            if hasattr(self, "helix_angle"):
                rec_x = rec_x_t / math.cos(math.radians(float(self.helix_angle)))
            else:
                rec_x = rec_x_t
            warnings.warn(
                f"teeth={self.teeth} is below the shift-adjusted undercut "
                f"threshold z_min(x)={z_min_shifted:.2f} for "
                f"pressure_angle={self.pressure_angle}° and "
                f"profile_shift={self.profile_shift:.3f}; consider increasing "
                f"teeth or using profile_shift >= {rec_x:.3f}.",
                UserWarning,
                stacklevel=warn_level,
            )

        if self.module < _FDM_FINE_MODULE_THRESHOLD:
            warnings.warn(
                f"module={self.module} mm is below {_FDM_FINE_MODULE_THRESHOLD} mm "
                "and produces very fine teeth for standard 0.4 mm FDM nozzles.",
                UserWarning,
                stacklevel=warn_level,
            )

    @property
    @abstractmethod
    def solid(self) -> Solid:
        """The backend-neutral solid representing the generated gear."""
        ...

    def center_distance_to(self, other: "Gear") -> float:
        """Standard operating centre-to-centre distance to another external gear.

        For unshifted pairs (``x1 + x2 == 0``), returns the exact reference
        distance ``r_p1 + r_p2``.  For shifted pairs (``x1 + x2 != 0``), solves
        the ISO 21771 / DIN 3960 operating involute equation
        ``inv(alpha_w) = inv(phi) + 2 * tan(phi) * (x1 + x2) / (z1 + z2)``
        and returns ``a' = (r_p1 + r_p2) * cos(phi) / cos(alpha_w)``.
        """
        if not math.isclose(self.module, other.module, rel_tol=0.0, abs_tol=1e-9):
            raise ValueError("Gears must have the same module to mesh properly.")
        if not math.isclose(
            self.pressure_angle, other.pressure_angle, rel_tol=0.0, abs_tol=1e-9
        ):
            raise ValueError("Gears must have the same pressure angle to mesh properly.")
        a_std = self.pitch_radius + other.pitch_radius
        x_sum = self.profile_shift + other.profile_shift
        if abs(x_sum) < 1e-12:
            return a_std

        phi = math.radians(self.pressure_angle)
        inv_aw = _involute_fn(phi) + (
            2.0 * math.tan(phi) * x_sum / (self.teeth + other.teeth)
        )
        if inv_aw <= 0.0:
            raise ValueError(
                f"Combined profile_shift ({x_sum:.4f}) yields non-positive "
                f"operating involute ({inv_aw:.6f}); gears cannot mesh."
            )
        alpha_w = _inv_involute(inv_aw)
        return a_std * math.cos(phi) / math.cos(alpha_w)

    # ------------------------------------------------------------------
    # Shared involute primitives (Phase 6 — T6.1 / T6.2)
    # ------------------------------------------------------------------

    @staticmethod
    def _involute(t: float, r_base: float) -> tuple[float, float]:
        """Raw involute point at roll-angle *t* for base circle *r_base*."""
        return (
            r_base * (math.cos(t) + t * math.sin(t)),
            r_base * (math.sin(t) - t * math.cos(t)),
        )

    @staticmethod
    def _rotate_pt(pt: tuple[float, float], angle: float) -> tuple[float, float]:
        """Rotate 2-D point *pt* CCW by *angle* radians."""
        c, s = math.cos(angle), math.sin(angle)
        x, y = pt
        return (c * x - s * y, s * x + c * y)

    @classmethod
    def involute_tooth_profile_2d(
        cls,
        module: float,
        teeth: int,
        pressure_angle: float = 20.0,
        n_flank: int = 32,
        profile_shift: float = 0.0,
        *,
        backlash: float = 0.0,
        tip_shortening: float = 0.0,
    ) -> list[tuple[float, float]]:
        """Return the 2D involute flank curve for a single tooth.

        The returned list traces the right flank (rising involute from root
        to tip) of one tooth centred on the +X axis.  Callers can mirror
        and rotate this curve to form a full tooth and array it around the
        gear (see :meth:`gear_blank_with_teeth_2d`), or linearise it as a
        rack consumes a single tooth in :class:`RackGear`.

        The flank is sampled from the base-circle tangent point (or the
        root circle when the base lies inside the root) up to the tip
        circle (after ISO 21771 / DIN 3960 topland truncation when shifted).
        Coordinate convention: gear centre at ``(0, 0)``, tooth symmetric
        about ``y = 0``, ``x > 0``.
        """
        _r_p, r_b, r_f, r_a, half_base = _compute_external_gear_radii(
            module=module,
            teeth=teeth,
            pressure_angle=pressure_angle,
            profile_shift=profile_shift,
            backlash=backlash,
            tip_shortening=tip_shortening,
        )

        t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
        if r_f >= r_b:
            t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
        else:
            t_root = 0.0

        pts: list[tuple[float, float]] = []
        # Sample the right flank: rotate the raw involute by −half_base so
        # the flank ends at the tip with the tooth centred on +X.  The
        # caller (gear_blank_with_teeth_2d) reuses the per-tooth rotation
        # to array the flank around the full gear.
        for j in range(int(n_flank)):
            t = t_root + (t_tip - t_root) * j / (max(1, int(n_flank) - 1))
            pts.append(cls._rotate_pt(cls._involute(t, r_b), -half_base))
        return pts

    @classmethod
    def gear_blank_with_teeth_2d(
        cls,
        module: float,
        teeth: int,
        pressure_angle: float = 20.0,
        n_flank: int = 32,
        n_tip: int | None = None,
        n_root: int | None = None,
        profile_shift: float = 0.0,
        *,
        backlash: float = 0.0,
        tip_shortening: float = 0.0,
    ) -> list[tuple[float, float]]:
        """Return the full CCW gear cross-section as ``(x, y)`` tuples.

        This is the canonical 2D toothed profile that :class:`SpurGear` and
        :class:`HelicalGear` extrude (the latter with twist).  The sketch
        is closed (first and last points are adjacent across the seam
        between the last tooth's right root and the first tooth's left
        root) and may be passed directly to polygon wire builders.

        Supports ISO 21771 / DIN 3960 profile shift (``profile_shift``),
        automatic topland truncation (``s_a >= 0.25 * module``), normal flank
        ``backlash`` thinning (mm, split evenly across both flanks), and
        addendum modification ``tip_shortening`` (in module units).  With
        defaults (``profile_shift=0.0, backlash=0.0, tip_shortening=0.0``),
        unshifted gears at standard pressure angles (where nominal topland
        ``s_a >= 0.25 * module``, e.g. 14.5°–25°) with ``r_f < r_b`` match
        legacy output bit-for-bit; steeper pressure angles on small pinions
        whose nominal tip narrows below ``0.25 * module`` are truncated for
        printability.
        """
        z = _require_int("teeth", teeth)
        n_flank_i = int(n_flank)
        n_tip_i = int(n_tip) if n_tip is not None else max(2, n_flank_i // 8)
        n_root_i = int(n_root) if n_root is not None else max(3, n_flank_i // 8)

        _r_p, r_b, r_f, r_a, half_base = _compute_external_gear_radii(
            module=module,
            teeth=z,
            pressure_angle=pressure_angle,
            profile_shift=profile_shift,
            backlash=backlash,
            tip_shortening=tip_shortening,
        )

        t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
        inv_at_tip = t_tip - math.atan(t_tip)
        pitch_angle = 2.0 * math.pi / z

        if r_f >= r_b:
            t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
            inv_at_root = t_root - math.atan(t_root)
            use_stub = False
        else:
            t_root = 0.0
            inv_at_root = 0.0
            use_stub = True

        pts: list[tuple[float, float]] = []
        for i in range(z):
            tc = i * pitch_angle
            theta_rb = tc - half_base
            theta_lb = tc + half_base
            theta_rt = tc - half_base + inv_at_tip
            theta_lt = tc + half_base - inv_at_tip
            # When r_f >= r_b, the left flank meets r_f at half_base - inv_at_root
            # (and the next tooth's right flank at pitch_angle - half_base + inv_at_root).
            # When r_f < r_b, inv_at_root == 0 so this matches theta_lb .. theta_nr exactly.
            theta_root_start = tc + half_base - inv_at_root
            theta_root_end = tc + pitch_angle - half_base + inv_at_root

            if use_stub:
                pts.append((r_f * math.cos(theta_rb), r_f * math.sin(theta_rb)))

            for j in range(n_flank_i):
                t = t_root + (t_tip - t_root) * j / (n_flank_i - 1)
                pts.append(cls._rotate_pt(cls._involute(t, r_b), tc - half_base))

            for j in range(1, n_tip_i + 1):
                theta = theta_rt + (theta_lt - theta_rt) * j / n_tip_i
                pts.append((r_a * math.cos(theta), r_a * math.sin(theta)))

            for j in range(1, n_flank_i):
                t = t_tip - (t_tip - t_root) * j / (n_flank_i - 1)
                p = cls._involute(t, r_b)
                pts.append(cls._rotate_pt((p[0], -p[1]), tc + half_base))

            if use_stub:
                pts.append((r_f * math.cos(theta_lb), r_f * math.sin(theta_lb)))

            for j in range(1, n_root_i):
                theta = theta_root_start + (theta_root_end - theta_root_start) * j / n_root_i
                pts.append((r_f * math.cos(theta), r_f * math.sin(theta)))

        return pts

    # ------------------------------------------------------------------
    # Bore cutter (T6.3) — takes a :class:`Bore` spec as a parameter so it
    # can be reused across gear types without depending on instance state.
    # ------------------------------------------------------------------

    @classmethod
    def bore_cutter(
        cls,
        bore: Bore | float,
        face_width: float,
        overcut: float = 0.1,
    ) -> Solid:
        """Return a CSG cutter representing the through-bore through a gear.

        Accepts either a composable :class:`Bore` instance or a plain
        diameter float (legacy interface, treated as a :class:`RoundBore`).
        The returned solid extends from ``Z = -overcut`` to
        ``Z = face_width + overcut`` so it cleanly breaks through both
        gear faces when subtracted (per the
        ``Infinite Cutter Overcuts`` rule in ``vibe/INSTRUCTIONS.md``).
        """
        from OCP.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCP.gp import gp_Pnt, gp_Vec

        from vibe_cading.geometry import GeometryError, Solid

        if isinstance(bore, numbers.Real) and not isinstance(bore, bool):
            spec: Bore = _legacy_round_bore(float(bore))
        else:
            spec = bore

        profile = spec.profile_2d()
        if len(profile) < 3:
            raise ValueError(
                f"Bore profile must contain at least 3 points, got {len(profile)}"
            )

        z0 = -float(overcut)
        height = float(face_width) + 2.0 * float(overcut)
        if height <= 0.0:
            raise ValueError(
                "Total bore cutter height (face_width + 2 * overcut) must be "
                f"positive, got {height}"
            )

        poly = BRepBuilderAPI_MakePolygon()
        for x, y in profile:
            poly.Add(gp_Pnt(float(x), float(y), z0))
        poly.Close()
        if not poly.IsDone():
            raise GeometryError("Failed to build closed polygon wire for bore cutter")

        face_builder = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if not face_builder.IsDone():
            raise GeometryError("Failed to build planar face for bore cutter")

        prism = BRepPrimAPI_MakePrism(face_builder.Face(), gp_Vec(0.0, 0.0, height))
        if not prism.IsDone():
            raise GeometryError("Failed to extrude bore cutter prism")

        return Solid(prism.Shape())

    # ------------------------------------------------------------------
    # Instance method: mesh two gears for visualisation (T6.4)
    # ------------------------------------------------------------------

    def mesh_with(
        self,
        other: "Gear",
        phase: float = 0.0,
    ) -> tuple[Solid, Solid]:
        """Return ``(self_solid, other_solid)`` posed for visualisation.

        ``self`` is left at the origin; ``other`` is translated along +X by
        the centre distance returned by :meth:`center_distance_to` and
        rotated about +Z so the tooth phase aligns at the mesh point.

        Parameters
        ----------
        phase
            Additional phase offset in *degrees*, applied to ``other``.
            Default 0.0 puts the standard "tip-to-root, root-to-tip" mesh
            into place at the contact line.

        Notes
        -----
        The phase math used here is the standard external-mesh rule for a
        pair of involute gears sharing module and pressure angle:

        * Anchor ``self`` so a tooth tip points along +X.
        * Rotate ``other`` by (half a tooth pitch) + (180° — i.e. flip so
          its tooth pocket faces ``self``'s tip), then add ``phase`` for
          fine-tuning.

        This produces a visually-meshed pair for any gear count, but is
        intended for layout / SVG preview only; it does not drive a
        motion simulation.  For heavily shifted pairs without external
        addendum modification (``tip_shortening``), a ``UserWarning`` is
        emitted when tip-to-root clearance at the operating centre distance
        drops to ``<= 0``.
        """
        cd = self.center_distance_to(other)
        tip_clr_1 = cd - self.tip_radius - other.root_radius
        tip_clr_2 = cd - other.tip_radius - self.root_radius
        if tip_clr_1 <= 0.0 or tip_clr_2 <= 0.0:
            warnings.warn(
                f"Gear.mesh_with: non-positive tip-to-root clearance at operating "
                f"center distance {cd:.4f} mm (clr_1={tip_clr_1:.4f} mm, "
                f"clr_2={tip_clr_2:.4f} mm); heavily shifted gears require "
                "addendum shortening to avoid root collision.",
                UserWarning,
                stacklevel=2,
            )
        self_solid = self.solid

        # Half-pitch of the OTHER gear in degrees plus a 180° flip so its
        # nearest tooth pocket faces self's tip.  Then add user phase.
        half_pitch_other_deg = 180.0 / other.teeth
        other_rot = half_pitch_other_deg + 180.0 + float(phase)
        # Rotate CCW degrees about +Z at the origin, THEN translate to the mesh
        # centre.
        other_solid = (
            other.solid
            .rotate("Z", other_rot)
            .translate((cd, 0.0, 0.0))
        )
        return self_solid, other_solid

    # ------------------------------------------------------------------
    # Factory: from_iso — validate against ISO standard module series (T6.9)
    # ------------------------------------------------------------------

    @classmethod
    def from_iso(
        cls,
        module: float,
        teeth: int,
        face_width: float,
        bore: float | Bore | None = None,
        pressure_angle: float = 20.0,
        **kwargs,
    ) -> "Gear":
        """Construct a gear after validating *module* against the ISO series.

        ``cls`` must be a concrete subclass (e.g. ``SpurGear.from_iso(...)``);
        calling ``Gear.from_iso`` directly raises ``TypeError`` because
        :class:`Gear` is abstract.  Extra ``**kwargs`` are forwarded to the
        concrete constructor so subclass-specific arguments (e.g.
        ``helix_angle`` for :class:`HelicalGear`, ``n_flank`` for both)
        flow through cleanly.

        Raises
        ------
        ValueError
            If *module* is not one of the values in
            :data:`ISO_STANDARD_MODULES`.
        """
        if not any(math.isclose(float(module), v, rel_tol=0, abs_tol=1e-9)
                   for v in ISO_STANDARD_MODULES):
            raise ValueError(
                f"module={module} is not in the ISO standard series "
                f"{list(ISO_STANDARD_MODULES)}; use the plain constructor "
                "for non-standard modules."
            )
        return cls(
            module=module,
            teeth=teeth,
            face_width=face_width,
            bore=bore,
            pressure_angle=pressure_angle,
            **kwargs,
        )


def _legacy_round_bore(diameter: float) -> Bore:
    """Adapter: wrap a plain diameter float in a :class:`RoundBore`.

    Kept private and at module level so the import graph stays one-way
    (``base.py`` → ``bore.py``) and we don't create a circular import by
    importing :class:`RoundBore` at the top of :class:`Gear`'s methods.
    """
    from .bore import RoundBore
    return RoundBore(diameter=diameter)
