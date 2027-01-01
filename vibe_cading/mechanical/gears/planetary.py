# SPDX-License-Identifier: Apache-2.0

"""PlanetaryGearbox — parametric epicyclic planetary gearset assembly.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and implements both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``)
and :class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``) returning named colored pieces:

* ``"Sun Gear"`` — central external involute input gear with coaxial through-bore.
* ``"Planet Gear 1"`` .. ``"Planet Gear N"`` — ``N`` equally-spaced external
  involute planet gears, accurately phased to simultaneously mesh with both the
  sun and internal ring gear.
* ``"Ring Gear"`` — stationary outer internal involute ring gear built via
  :class:`~vibe_cading.mechanical.gears.ring.InternalRingGear`.
* ``"Planet Carrier"`` — flat-bottomed support-free carrier disc sitting below
  the gear plane with ``profile.free.axial`` clearance, coaxial output through-bore,
  and ``N`` integral chamfered planet axle pins sized with ``profile.free.radial``
  running clearance inside the planet bores.

Matched Operating Center Distance (ISO 21771 / DIN 3960)
--------------------------------------------------------
Whenever ``sun_teeth < 17`` or ``planet_teeth < 17``, positive profile shifts
``x_s`` and ``x_p`` are automatically computed to avoid undercut, and the ring
shift is set to ``x_r = x_s + 2 * x_p``.  Because ``z_r = z_s + 2 * z_p`` gives
``z_r - z_p == z_s + z_p``, this choice makes the sun-planet and planet-ring
operating pressure angles identical (``alpha_w_sp == alpha_w_pr``), yielding an
exact single carrier orbit radius ``a'_sp == a'_pr == carrier_radius`` with
zero radial mismatch and standard DIN 3960 addendum modification ``k``.

Coordinate system
-----------------
* Coaxial gear axis is ``+Z``, centered on ``(0, 0)``.
* Sun, planets, and ring span ``Z ∈ [0, face_width]`` (flat bottom on ``Z = 0``).
* Planet carrier plate spans
  ``Z ∈ [-axial_clearance - carrier_plate_thickness, -axial_clearance]`` with
  integral axle pins extending up to ``Z = face_width``.
"""

from __future__ import annotations

import math
import warnings
from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BodySelector,
    BodySpec,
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
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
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
    _MIN_GEAR_TEETH,
    Gear,
    _compute_external_gear_radii,
    _inv_involute,
    _involute_fn,
    _require_finite_float,
    _require_int,
)
from .ring import InternalRingGear

if TYPE_CHECKING:
    from vibe_cading.geometry import Assembly, Solid
    from vibe_cading.protocols import AssemblyPiece


_PRESSURE_ANGLE_DEG: float = 20.0
_VALID_NUM_PLANETS: tuple[int, ...] = (3, 4, 5)
_UNDERCUT_AUTO_SHIFT_TEETH: int = 17

_API_RELATIONS = {
    "PlanetaryGearbox": {
        "assembly_members": [
            "vibe_cading.mechanical.gears.ring.InternalRingGear",
        ],
        "related_classes": [
            "vibe_cading.mechanical.gears.spur.SpurGear",
        ],
        "mating_plane": (
            "Coaxial +Z gear axis centered at (0, 0); sun, planet, and ring "
            "gears span Z in [0, face_width] with flat bottoms on Z=0; planet "
            "carrier plate sits below Z=0 with axial clearance and integral "
            "axle pins rising through Z in [0, face_width]"
        ),
    },
}


def _nearby_valid_tooth_counts(
    fixed_other: int,
    num_planets: int,
    target: int,
    *,
    min_teeth: int = _MIN_GEAR_TEETH,
) -> list[int]:
    """Return up to two nearest valid tooth counts satisfying ``2*(z + fixed) % N == 0``."""
    candidates: list[tuple[int, int]] = []
    for delta in range(1, num_planets + 2):
        for z in (target - delta, target + delta):
            if z >= min_teeth and (2 * (z + fixed_other)) % num_planets == 0:
                candidates.append((abs(z - target), z))
    candidates.sort()
    seen: list[int] = []
    for _, z in candidates:
        if z not in seen:
            seen.append(z)
        if len(seen) == 2:
            break
    return sorted(seen)


class PlanetaryGearbox:
    """Parametric planetary (epicyclic) gearbox assembly with auto profile shift.

    Zero required constructor arguments; defaults produce a compact, FDM-ready
    4:1 reduction gearbox (``12T`` sun / ``12T`` planets / ``36T`` ring,
    ``module = 1.25 mm``, 3 planets) demonstrating automatic positive profile
    shift and tolerance-profile-driven running clearances.

    Parameters
    ----------
    module:
        Gear module in mm (default ``1.25``).
    sun_teeth:
        Number of teeth on the central sun gear (``>= 6``, 8T+ explicitly
        supported via automatic profile shift; default ``12``).
    planet_teeth:
        Number of teeth on each planet gear (``>= 6``; default ``12``).
    num_planets:
        Number of equally spaced planet gears: ``3``, ``4``, or ``5``
        (default ``3``).  Must divide ``sun_teeth + ring_teeth``.
    face_width:
        Axial thickness of the sun, planet, and ring gears in mm (default ``8.0``).
    bore_diameter:
        Nominal shaft bore diameter in mm for both the sun input bore and the
        matching planet-carrier central output bore (default ``5.0``).
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None``
        resolves via :func:`~vibe_cading.print_settings.resolve_profile`.

    Notes
    -----
    Design scope & limitations:

    * **No axial planet retention:** Planet axle pins terminate flush at
      ``Z = face_width`` with a 45° top lead-in chamfer for drop-in assembly;
      add an external housing lid, washer, or retaining clip when axial
      containment under load is required.
    * **Plain round slip-fit bores:** Both the sun input bore and the planet
      carrier's central output bore are plain round bores
      (``bore_diameter + 2 * profile.slip.radial``) without keys or D-flats;
      pair with an external hub/coupler, set-screw collar, or adhesive fit to
      transmit significant torque.
    * **Contact ratio on very small pinions:** Configurations with very low
      tooth counts (e.g. 6T–8T) may yield transverse contact ratio ``< 1.0``
      and emit a ``UserWarning`` (check :attr:`sun_planet_contact_ratio` and
      :attr:`planet_ring_contact_ratio`).
    """

    def __init__(
        self,
        module: float = 1.25,
        sun_teeth: int = 12,
        planet_teeth: int = 12,
        num_planets: int = 3,
        face_width: float = 8.0,
        bore_diameter: float = 5.0,
        profile: ProfileSpec = None,
    ) -> None:
        self.module: float = _require_finite_float("module", module)
        self.sun_teeth: int = _require_int("sun_teeth", sun_teeth)
        self.planet_teeth: int = _require_int("planet_teeth", planet_teeth)
        self.num_planets: int = _require_int("num_planets", num_planets)
        self.face_width: float = _require_finite_float("face_width", face_width)
        self.bore_diameter: float = _require_finite_float(
            "bore_diameter", bore_diameter
        )
        self.pressure_angle: float = _PRESSURE_ANGLE_DEG

        if self.module <= 0.0:
            raise ValueError(f"module must be positive, got {self.module}")
        if self.face_width <= 0.0:
            raise ValueError(f"face_width must be positive, got {self.face_width}")
        if self.bore_diameter <= 0.0:
            raise ValueError(
                f"bore_diameter must be positive, got {self.bore_diameter}"
            )
        if self.sun_teeth < _MIN_GEAR_TEETH:
            raise ValueError(
                f"sun_teeth must be >= {_MIN_GEAR_TEETH}, got {self.sun_teeth}"
            )
        if self.planet_teeth < _MIN_GEAR_TEETH:
            raise ValueError(
                f"planet_teeth must be >= {_MIN_GEAR_TEETH}, got {self.planet_teeth}"
            )
        if self.num_planets not in _VALID_NUM_PLANETS:
            raise ValueError(
                f"num_planets must be one of {_VALID_NUM_PLANETS}, "
                f"got {self.num_planets}"
            )

        ring_t = self.sun_teeth + 2 * self.planet_teeth
        if (self.sun_teeth + ring_t) % self.num_planets != 0:
            near_sun = _nearby_valid_tooth_counts(
                self.planet_teeth, self.num_planets, self.sun_teeth
            )
            near_planet = _nearby_valid_tooth_counts(
                self.sun_teeth, self.num_planets, self.planet_teeth
            )
            valid_n = [
                n for n in _VALID_NUM_PLANETS if (self.sun_teeth + ring_t) % n == 0
            ]
            raise ValueError(
                f"Assembly symmetry violated: (sun_teeth + ring_teeth) = "
                f"({self.sun_teeth} + {ring_t}) = {self.sun_teeth + ring_t} "
                f"is not divisible by num_planets={self.num_planets}. "
                f"Nearby symmetry-valid choices: sun_teeth in {near_sun} "
                f"(with planet_teeth={self.planet_teeth}), "
                f"planet_teeth in {near_planet} "
                f"(with sun_teeth={self.sun_teeth})"
                + (f", or num_planets in {valid_n}" if valid_n else "")
                + "."
            )

        prof: ToleranceProfile = resolve_profile(profile)
        self.profile: ToleranceProfile = prof

        # --- Auto profile shift & exact matched center distance (a'_sp == a'_pr) ---
        phi = math.radians(self.pressure_angle)
        z_undercut = 2.0 / (math.sin(phi) ** 2)
        self.sun_profile_shift: float = (
            1.0 - self.sun_teeth / z_undercut
            if self.sun_teeth < _UNDERCUT_AUTO_SHIFT_TEETH
            else 0.0
        )
        self.planet_profile_shift: float = (
            1.0 - self.planet_teeth / z_undercut
            if self.planet_teeth < _UNDERCUT_AUTO_SHIFT_TEETH
            else 0.0
        )
        # x_r = x_s + 2 * x_p guarantees (x_r - x_p) / (z_r - z_p) == (x_s + x_p) / (z_s + z_p),
        # so sun-planet and planet-ring share the exact same operating center distance!
        self.ring_profile_shift: float = (
            self.sun_profile_shift + 2.0 * self.planet_profile_shift
        )

        a_std = self.module * (self.sun_teeth + self.planet_teeth) / 2.0
        x_sum = self.sun_profile_shift + self.planet_profile_shift
        if x_sum == 0.0:
            alpha_w = phi
            self.carrier_radius: float = a_std
            self._tip_shortening: float = 0.0
        else:
            inv_aw = _involute_fn(phi) + (
                2.0 * math.tan(phi) * x_sum / (self.sun_teeth + self.planet_teeth)
            )
            alpha_w = _inv_involute(inv_aw)
            self.carrier_radius = a_std * math.cos(phi) / math.cos(alpha_w)
            y_cd = (self.carrier_radius - a_std) / self.module
            # Standard DIN 3960 addendum modification factor k = (x1 + x2) - y
            # preserves full 0.25 * m tip-to-root bottom clearance at a'.
            self._tip_shortening = max(0.0, x_sum - y_cd)
        self.operating_pressure_angle: float = math.degrees(alpha_w)

        # Split profile.free.radial evenly across each meshing flank pair so
        # total normal backlash equals prof.free.radial on both Sun-Planet and
        # Planet-Ring meshes.
        self._gear_backlash: float = 0.5 * float(prof.free.radial)

        (
            self.sun_pitch_radius,
            self.sun_base_radius,
            self.sun_root_radius,
            self.sun_tip_radius,
            _sun_hb,
        ) = _compute_external_gear_radii(
            module=self.module,
            teeth=self.sun_teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=self.sun_profile_shift,
            backlash=self._gear_backlash,
            tip_shortening=self._tip_shortening,
        )
        (
            self.planet_pitch_radius,
            self.planet_base_radius,
            self.planet_root_radius,
            self.planet_tip_radius,
            _planet_hb,
        ) = _compute_external_gear_radii(
            module=self.module,
            teeth=self.planet_teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=self.planet_profile_shift,
            backlash=self._gear_backlash,
            tip_shortening=self._tip_shortening,
        )

        # Planet-to-planet tip collision check.
        planet_chord = 2.0 * self.carrier_radius * math.sin(
            math.pi / self.num_planets
        )
        planet_tip_clearance = max(2.0 * float(prof.free.radial), 0.25 * self.module)
        min_chord = 2.0 * self.planet_tip_radius + planet_tip_clearance
        if planet_chord <= min_chord:
            raise ValueError(
                f"Planet-to-planet tip collision: adjacent planet center "
                f"distance {planet_chord:.3f} mm <= 2 * planet_tip_radius + "
                f"clearance ({min_chord:.3f} mm) for sun_teeth={self.sun_teeth}, "
                f"planet_teeth={self.planet_teeth}, num_planets={self.num_planets}. "
                "Increase sun_teeth, reduce planet_teeth, or use fewer planets."
            )

        # Sun input bore (and matching carrier output bore) hub-wall guard.
        self._effective_bore_radius: float = (
            self.bore_diameter / 2.0 + float(prof.slip.radial)
        )
        min_sun_hub_wall = max(0.8, 0.6 * self.module)
        if self._effective_bore_radius + min_sun_hub_wall > self.sun_root_radius:
            max_bore_d = max(
                0.0,
                2.0
                * (self.sun_root_radius - min_sun_hub_wall - float(prof.slip.radial)),
            )
            raise ValueError(
                f"bore_diameter={self.bore_diameter:.2f} mm is too large for "
                f"the sun gear root_radius={self.sun_root_radius:.2f} mm "
                f"(leaves less than {min_sun_hub_wall:.2f} mm hub wall under "
                f"profile {prof.name!r}; maximum bore_diameter is "
                f"<= {max_bore_d:.2f} mm)."
            )

        # Ring gear (lazy; zero CAD kernel load in __init__).
        self.ring_rim_thickness: float = max(2.4, 2.2 * self.module)
        self._ring_gear = InternalRingGear(
            module=self.module,
            teeth=ring_t,
            face_width=self.face_width,
            rim_thickness=self.ring_rim_thickness,
            pressure_angle=self.pressure_angle,
            profile_shift=self.ring_profile_shift,
            backlash=self._gear_backlash,
            profile=prof,
        )

        # Planet carrier plate + integral axle pin sizing.
        # Use prof.free.axial when > 0; fall back to prof.free.radial on CNC
        # (where free.axial == 0.0) so mating planes stay strictly separated.
        self.axial_clearance: float = (
            float(prof.free.axial)
            if float(prof.free.axial) > 0.0
            else float(prof.free.radial)
        )
        self.carrier_plate_thickness: float = max(
            2.4, min(4.5, 0.4 * self.face_width)
        )
        min_planet_wall = max(0.8, 0.75 * self.module)
        max_planet_bore_r = self.planet_root_radius - min_planet_wall
        self.planet_pin_radius: float = min(
            0.45 * self.planet_root_radius,
            max_planet_bore_r - float(prof.free.radial),
        )
        if self.planet_pin_radius < 0.5:
            raise ValueError(
                f"planet root_radius={self.planet_root_radius:.2f} mm is too "
                f"small for a printable planet axle pin under profile "
                f"{prof.name!r} (computed pin radius={self.planet_pin_radius:.2f} mm); "
                "increase module or planet_teeth."
            )
        self.planet_bore_radius: float = (
            self.planet_pin_radius + float(prof.free.radial)
        )
        self.carrier_outer_radius: float = min(
            self.carrier_radius
            + self.planet_pin_radius
            + max(1.8, 1.5 * self.module),
            self._ring_gear.outer_radius,
        )
        carrier_web = (
            self.carrier_radius
            - self._effective_bore_radius
            - self.planet_pin_radius
        )
        if carrier_web < 0.8:
            raise ValueError(
                f"Insufficient radial carrier web ({carrier_web:.2f} mm < 0.8 mm) "
                "between central output bore and planet axle pins; reduce "
                "bore_diameter or increase gear size."
            )

        # Base fillet at each planet axle pin junction (eliminates sharp 90-deg
        # cantilever root stress riser when radial clearance on the planet hub
        # permits; paired with a matching 45-deg bottom entry chamfer on each
        # planet bore for zero interference and FDM elephant's-foot relief).
        planet_chamfer_room = (
            self.planet_root_radius
            - self.planet_bore_radius
            - max(0.8, 0.7 * self.module)
        )
        carrier_outer_room = (
            self.carrier_outer_radius
            - (self.carrier_radius + self.planet_pin_radius)
            - 0.5
        )
        carrier_inner_room = carrier_web - 0.5
        target_pin_fillet = min(
            0.27 * self.carrier_plate_thickness,
            0.25 * self.face_width,
            planet_chamfer_room,
            carrier_outer_room,
            carrier_inner_room,
        )
        self.pin_base_fillet_radius: float = (
            target_pin_fillet if target_pin_fillet >= 0.25 else 0.0
        )

        # ISO 21771 transverse contact ratios for both sun-planet and planet-ring meshes.
        base_pitch = math.pi * self.module * math.cos(phi)
        a_sin_aw = self.carrier_radius * math.sin(alpha_w)
        sun_active = math.sqrt(
            max(0.0, self.sun_tip_radius ** 2 - self.sun_base_radius ** 2)
        )
        planet_active = math.sqrt(
            max(0.0, self.planet_tip_radius ** 2 - self.planet_base_radius ** 2)
        )
        ring_active = math.sqrt(
            max(
                0.0,
                self._ring_gear.tip_radius ** 2 - self._ring_gear.base_radius ** 2,
            )
        )
        self.sun_planet_contact_ratio: float = (
            sun_active + planet_active - a_sin_aw
        ) / base_pitch
        self.planet_ring_contact_ratio: float = (
            planet_active + a_sin_aw - max(ring_active, a_sin_aw)
        ) / base_pitch

        if (
            self.sun_planet_contact_ratio < 1.0
            or self.planet_ring_contact_ratio < 1.0
        ):
            warnings.warn(
                f"Low transverse contact ratio for {self.sun_teeth}/{self.planet_teeth}/"
                f"{self.ring_teeth} planetary gearset: sun-planet="
                f"{self.sun_planet_contact_ratio:.2f}, planet-ring="
                f"{self.planet_ring_contact_ratio:.2f} (< 1.0 may run roughly "
                "under load; increase tooth counts for smoother continuous mesh).",
                UserWarning,
                stacklevel=2,
            )

        if self.module < _FDM_FINE_MODULE_THRESHOLD:
            warnings.warn(
                f"module={self.module} mm is below {_FDM_FINE_MODULE_THRESHOLD} mm "
                "and produces very fine gear teeth for standard 0.4 mm FDM nozzles.",
                UserWarning,
                stacklevel=2,
            )

        self._sun_solid: Solid | None = None
        self._planet_solids: tuple[Solid, ...] | None = None
        self._ring_solid: Solid | None = None
        self._carrier_solid: Solid | None = None

    @property
    def ring_teeth(self) -> int:
        """Number of teeth on the internal ring gear (``sun_teeth + 2 * planet_teeth``)."""
        return self.sun_teeth + 2 * self.planet_teeth

    @property
    def gear_ratio(self) -> float:
        """Planetary reduction ratio (stationary ring, sun input, carrier output):
        ``1 + ring_teeth / sun_teeth``.
        """
        return 1.0 + self.ring_teeth / self.sun_teeth

    def _build_external_gear(
        self,
        teeth: int,
        profile_shift: float,
        bore_radius: float,
        *,
        bottom_bore_chamfer: float = 0.0,
    ) -> Solid:
        bd = require_build123d("PlanetaryGearbox")
        from OCP.TopoDS import TopoDS

        from vibe_cading.geometry import Solid

        _r_p, r_b, r_f, r_a, half_base = _compute_external_gear_radii(
            module=self.module,
            teeth=teeth,
            pressure_angle=self.pressure_angle,
            profile_shift=profile_shift,
            backlash=self._gear_backlash,
            tip_shortening=self._tip_shortening,
        )
        t_tip = math.sqrt((r_a / r_b) ** 2 - 1.0)
        inv_at_tip = t_tip - math.atan(t_tip)
        if r_f >= r_b:
            t_root = math.sqrt((r_f / r_b) ** 2 - 1.0)
            inv_at_root = t_root - math.atan(t_root)
            use_stub = False
        else:
            t_root = 0.0
            inv_at_root = 0.0
            use_stub = True

        n_spline = 12
        pitch_angle = 2.0 * math.pi / teeth
        edges = []
        for i in range(teeth):
            tc = i * pitch_angle
            theta_rb = tc - half_base
            theta_lb = tc + half_base
            theta_rt = tc - half_base + inv_at_tip
            theta_lt = tc + half_base - inv_at_tip
            theta_rs = tc + half_base - inv_at_root
            theta_re = tc + pitch_angle - half_base + inv_at_root

            r_flank = [
                (
                    *Gear._rotate_pt(
                        Gear._involute(
                            t_root + (t_tip - t_root) * j / (n_spline - 1), r_b
                        ),
                        tc - half_base,
                    ),
                    0.0,
                )
                for j in range(n_spline)
            ]
            l_flank = [
                (
                    *Gear._rotate_pt((p[0], -p[1]), tc + half_base),
                    0.0,
                )
                for j in range(n_spline)
                for p in [
                    Gear._involute(
                        t_tip - (t_tip - t_root) * j / (n_spline - 1), r_b
                    )
                ]
            ]

            if use_stub:
                p_rb_root = (
                    r_f * math.cos(theta_rb),
                    r_f * math.sin(theta_rb),
                    0.0,
                )
                edges.append(bd.Edge.make_line(p_rb_root, r_flank[0]))
            edges.append(bd.Edge.make_spline(r_flank))

            theta_tm = 0.5 * (theta_rt + theta_lt)
            p_tm = (r_a * math.cos(theta_tm), r_a * math.sin(theta_tm), 0.0)
            edges.append(bd.Edge.make_three_point_arc(r_flank[-1], p_tm, l_flank[0]))
            edges.append(bd.Edge.make_spline(l_flank))

            if use_stub:
                p_lb_root = (
                    r_f * math.cos(theta_lb),
                    r_f * math.sin(theta_lb),
                    0.0,
                )
                edges.append(bd.Edge.make_line(l_flank[-1], p_lb_root))
                root_p0 = p_lb_root
                next_rb = tc + pitch_angle - half_base
                root_p1 = (
                    r_f * math.cos(next_rb),
                    r_f * math.sin(next_rb),
                    0.0,
                )
            else:
                root_p0 = l_flank[-1]
                root_p1 = (
                    r_f * math.cos(theta_re),
                    r_f * math.sin(theta_re),
                    0.0,
                )
            theta_rm = 0.5 * (theta_rs + theta_re)
            p_rm = (r_f * math.cos(theta_rm), r_f * math.sin(theta_rm), 0.0)
            edges.append(bd.Edge.make_three_point_arc(root_p0, p_rm, root_p1))

        outer_wire = bd.Wire(edges)
        bore_cw = bd.Wire(
            TopoDS.Wire_s(bd.Wire.make_circle(bore_radius).wrapped.Reversed())
        )
        gear_face = bd.Face(outer_wire, inner_wires=[bore_cw])
        gear = Solid.from_native(bd.extrude(gear_face, amount=self.face_width))

        if bottom_bore_chamfer > 0.0:
            # 45-deg bottom bore chamfer clears the carrier pin base fillet
            # and provides B1 elephant's-foot relief on the print-bed entry.
            ov = 0.2
            c = bottom_bore_chamfer
            chamfer_profile = [
                (0.0, -ov),
                (bore_radius + c + ov, -ov),
                (bore_radius, c),
                (0.0, c),
            ]
            with bd.BuildPart() as ch_bp:
                with bd.BuildSketch(bd.Plane.XZ):
                    bd.Polygon(*chamfer_profile, align=None)
                bd.revolve(axis=bd.Axis.Z)
            gear = gear.cut(Solid.from_native(ch_bp))

        assert gear.solid_count == 1, (
            f"PlanetaryGearbox external gear ({teeth}T) expected 1 solid, "
            f"got {gear.solid_count}"
        )
        return gear

    def _build_carrier(self) -> Solid:
        bd = require_build123d("PlanetaryGearbox")
        from vibe_cading.geometry import Solid

        z_plate_top = -self.axial_clearance
        z_plate_bot = z_plate_top - self.carrier_plate_thickness
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        # Flat-bottom circular carrier plate sitting strictly below Z = 0.
        plate = Solid.from_native(
            bd.Pos(0.0, 0.0, z_plate_bot)
            * bd.Cylinder(
                radius=self.carrier_outer_radius,
                height=self.carrier_plate_thickness,
                align=align_min,
            )
        )

        # Integral revolved planet axle pin with tangential base fillet (when
        # space permits) and 45-degree top assembly lead-in chamfer; starts
        # mid-plate so union with the disc has full overlap.
        z_pin_bot = z_plate_bot + 0.5 * self.carrier_plate_thickness
        r_pin = self.planet_pin_radius
        r_fil = self.pin_base_fillet_radius
        c_pin = min(0.4, 0.25 * r_pin, 0.2 * self.face_width)
        with bd.BuildPart() as pin_bp:
            with bd.BuildSketch(bd.Plane.XZ):
                with bd.BuildLine():
                    if r_fil > 0.0:
                        p0 = (0.0, z_pin_bot)
                        p1 = (r_pin + r_fil, z_pin_bot)
                        p2 = (r_pin + r_fil, z_plate_top)
                        p3 = (r_pin, z_plate_top + r_fil)
                        mid = (
                            r_pin + r_fil * (1.0 - math.sqrt(0.5)),
                            z_plate_top + r_fil * (1.0 - math.sqrt(0.5)),
                        )
                        p4 = (r_pin, self.face_width - c_pin)
                        p5 = (r_pin - c_pin, self.face_width)
                        p6 = (0.0, self.face_width)
                        bd.Line(p0, p1)
                        bd.Line(p1, p2)
                        bd.ThreePointArc(p2, mid, p3)
                        bd.Line(p3, p4)
                        bd.Line(p4, p5)
                        bd.Line(p5, p6)
                        bd.Line(p6, p0)
                    else:
                        bd.Polyline(
                            (0.0, z_pin_bot),
                            (r_pin, z_pin_bot),
                            (r_pin, self.face_width - c_pin),
                            (r_pin - c_pin, self.face_width),
                            (0.0, self.face_width),
                            close=True,
                        )
                bd.make_face()
            bd.revolve(axis=bd.Axis.Z)
        base_pin = Solid.from_native(pin_bp)

        carrier = plate
        for k in range(self.num_planets):
            theta = 2.0 * math.pi * k / self.num_planets
            px = self.carrier_radius * math.cos(theta)
            py = self.carrier_radius * math.sin(theta)
            carrier = carrier.union(base_pin.translate((px, py, 0.0)))

        # Central coaxial output bore through the carrier plate (matches sun bore).
        bore_overcut = 0.2
        out_bore = Solid.from_native(
            bd.Pos(0.0, 0.0, z_plate_bot - bore_overcut)
            * bd.Cylinder(
                radius=self._effective_bore_radius,
                height=self.carrier_plate_thickness + 2.0 * bore_overcut,
                align=align_min,
            )
        )
        carrier = carrier.cut(out_bore)
        assert carrier.solid_count == 1, (
            f"PlanetaryGearbox carrier expected 1 solid, got {carrier.solid_count}"
        )
        return carrier

    def _ensure_built(self) -> None:
        if self._sun_solid is not None:
            return

        # 1. Sun gear centered at (0, 0), Tooth 0 pointing along +X.
        sun = self._build_external_gear(
            teeth=self.sun_teeth,
            profile_shift=self.sun_profile_shift,
            bore_radius=self._effective_bore_radius,
        )

        # 2. Canonical planet gear centered at (0, 0) with running-clearance
        #    bore and matching 45-deg bottom chamfer clearing pin base fillet.
        base_planet = self._build_external_gear(
            teeth=self.planet_teeth,
            profile_shift=self.planet_profile_shift,
            bore_radius=self.planet_bore_radius,
            bottom_bore_chamfer=self.pin_base_fillet_radius,
        )

        # Pose all N planets at orbit angle theta_k = 2*pi*k/N with exact
        # planetary rolling phase phi_pk = phi_p0 + theta_k * (1 + z_s / z_p)
        # so every planet meshes simultaneously with both sun and ring.
        phi_p0_deg = 180.0 / self.planet_teeth + 180.0
        planets: list[Solid] = []
        for k in range(self.num_planets):
            theta_k_deg = 360.0 * k / self.num_planets
            theta_k_rad = math.radians(theta_k_deg)
            phi_pk_deg = phi_p0_deg + theta_k_deg * (
                1.0 + self.sun_teeth / self.planet_teeth
            )
            px = self.carrier_radius * math.cos(theta_k_rad)
            py = self.carrier_radius * math.sin(theta_k_rad)
            planets.append(
                base_planet.rotate("Z", phi_pk_deg).translate((px, py, 0.0))
            )

        # 3. Stationary ring gear: Planet 0 has a space facing -X (sun); at +X
        #    (ring) Planet 0 has a space when planet_teeth is even (ring needs a
        #    solid tooth -> rotate by half a ring pitch) and a tooth when
        #    planet_teeth is odd (ring keeps Space 0 on +X -> rotate 0 deg).
        ring = self._ring_gear.solid
        if self.planet_teeth % 2 == 0:
            ring = ring.rotate("Z", 180.0 / self.ring_teeth)
        assert ring.solid_count == 1, (
            f"PlanetaryGearbox ring expected 1 solid, got {ring.solid_count}"
        )

        # 4. Planet carrier below Z = 0 with integral axle pins.
        carrier = self._build_carrier()

        self._sun_solid = sun
        self._planet_solids = tuple(planets)
        self._ring_solid = ring
        self._carrier_solid = carrier

    @property
    def sun_solid(self) -> Solid:
        """Monolithic Sun Gear solid (``solid_count == 1``)."""
        self._ensure_built()
        assert self._sun_solid is not None
        return self._sun_solid

    @property
    def planet_solids(self) -> tuple[Solid, ...]:
        """Tuple of ``num_planets`` posed Planet Gear solids (each ``solid_count == 1``)."""
        self._ensure_built()
        assert self._planet_solids is not None
        return self._planet_solids

    @property
    def ring_solid(self) -> Solid:
        """Monolithic internal Ring Gear solid (``solid_count == 1``)."""
        self._ensure_built()
        assert self._ring_solid is not None
        return self._ring_solid

    @property
    def carrier_solid(self) -> Solid:
        """Monolithic Planet Carrier solid with integral axle pins (``solid_count == 1``)."""
        self._ensure_built()
        assert self._carrier_solid is not None
        return self._carrier_solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of all gearbox pieces."""
        from vibe_cading.geometry import Assembly

        asm = Assembly(name="PlanetaryGearbox")
        asm.add(
            self.sun_solid,
            name="Sun Gear",
            color="gold",
            explosion_vector=(0.0, 0.0, 1.6),
            material_role="structural",
        )
        for idx, p_solid in enumerate(self.planet_solids, start=1):
            asm.add(
                p_solid,
                name=f"Planet Gear {idx}",
                color="royalblue",
                explosion_vector=(0.0, 0.0, 0.8),
                material_role="structural",
            )
        asm.add(
            self.ring_solid,
            name="Ring Gear",
            color="slategray",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.carrier_solid,
            name="Planet Carrier",
            color="darkorange",
            explosion_vector=(0.0, 0.0, -1.2),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for every gearbox piece."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Multi-body compound combining all gearbox pieces without fusing them."""
        return self.to_assembly().solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this planetary gearbox."""
        prof = self.profile
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)

        bodies_list: list[BodySpec] = [
            BodySpec(id="sun_gear", name="Sun Gear", role="structural"),
        ]
        for k in range(1, self.num_planets + 1):
            bodies_list.append(
                BodySpec(id=f"planet_gear_{k}", name=f"Planet Gear {k}", role="structural")
            )
        bodies_list.append(BodySpec(id="ring_gear", name="Ring Gear", role="structural"))
        bodies_list.append(
            BodySpec(id="planet_carrier", name="Planet Carrier", role="structural")
        )

        z_plate_bot = -self.axial_clearance - self.carrier_plate_thickness

        bore_constraints = (
            FeatureConstraint(
                rule="precise_wall",
                strength="must",
                reason="Preserves concentric running/slip bore clearance around shafts and carrier pins.",
            ),
            FeatureConstraint(
                rule="no_seam",
                strength="must",
                reason="Z-seam ridges inside gear bores cause runout and eccentric binding.",
            ),
            FeatureConstraint(
                rule="no_supports",
                strength="must",
                reason="Vertical coaxial bores print cleanly support-free when flat on Z=0.",
            ),
        )

        features: list[FeatureIntent] = [
            FeatureIntent(
                id="sun_input_bore",
                label="Sun Gear central input shaft bore",
                kind="mating_bore",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, 0.0),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=r6(self._effective_bore_radius),
                    length_mm=r6(self.face_width),
                ),
                constraints=bore_constraints,
            ),
            FeatureIntent(
                id="carrier_output_bore",
                label="Planet Carrier central output shaft bore",
                kind="mating_bore",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, r6(z_plate_bot)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=r6(self._effective_bore_radius),
                    length_mm=r6(self.carrier_plate_thickness),
                ),
                constraints=bore_constraints,
            ),
        ]

        for k in range(self.num_planets):
            theta = 2.0 * math.pi * k / self.num_planets
            px = self.carrier_radius * math.cos(theta)
            py = self.carrier_radius * math.sin(theta)
            features.append(
                FeatureIntent(
                    id=f"planet_gear_{k + 1}_hub_bore",
                    label=f"Planet Gear {k + 1} running hub bore",
                    kind="mating_bore",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(r6(px), r6(py), 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=r6(self.planet_bore_radius),
                        length_mm=r6(self.face_width),
                    ),
                    constraints=bore_constraints,
                )
            )

        features.append(
            FeatureIntent(
                id="gear_mesh_teeth_zone",
                label="Sun-planet-ring involute meshing teeth zone",
                kind="print_in_place_gap",
                fit_grade="free",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, 0.0),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=r6(self._ring_gear.root_radius),
                    length_mm=r6(self.face_width),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Involute tooth profiles require accurate XY outer wall placement for backlash.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on involute tooth flanks cause gear-mesh roughness and binding.",
                    ),
                    FeatureConstraint(
                        rule="fine_layers",
                        value=0.16,
                        strength="prefer",
                        reason="Finer layer height yields smoother involute tooth contact and pin chamfers.",
                    ),
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Vertical extruded involute teeth and chamfered carrier pins print 100% support-free.",
                    ),
                    FeatureConstraint(
                        rule="slow_speed",
                        strength="prefer",
                        reason="Reduced outer-wall speed prevents corner ringing on fine involute tips.",
                    ),
                ),
            )
        )

        return ManufacturingIntent(
            part=PartIdentity(
                name="planetary_gearbox",
                title=(
                    f"Planetary Gearbox ({self.sun_teeth}T/{self.planet_teeth}T/"
                    f"{self.ring_teeth}T, {self.gear_ratio:.2f}:1)"
                ),
                summary=(
                    f"Epicyclic {self.gear_ratio:.2f}:1 planetary gearbox assembly "
                    f"(m={self.module:g} mm, {self.num_planets} planets, "
                    f"{self.sun_teeth}/{self.planet_teeth}/{self.ring_teeth}T)."
                ),
                tags=("gearbox", "planetary", "gears", "involute", "assembly"),
                bodies=tuple(bodies_list),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=len(bodies_list),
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
                            "Open-frame friendly, tough, low-friction gear teeth "
                            "(HDT @ 1.8 MPa 60-68 C -> 45 C MC1 ceiling)."
                        ),
                        rule_ref="material-selection:MAT1,MAT3",
                    ),
                    MaterialRecommendation(
                        family="PA",
                        strength="prefer",
                        reason=(
                            "Low-friction, high-wear engineering nylon for continuous-duty "
                            "gearboxes (dry PA6 HDT @ 1.8 MPa 60-80 C -> <=45 C MC1 ceiling; "
                            "PA12 <=35 C; moisture conditioning lowers effective HDT; "
                            "enclosure + pre-dry/dry-box feed + calibrated user "
                            "ToleranceProfile key required, MAT1/MAT6/MAT7)."
                        ),
                        rule_ref="material-selection:MAT1,MAT3,MAT6,MAT7",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "Stiff, low-creep enclosed option for warm drivetrains up to "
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
                        strength="avoid",
                        reason=(
                            "Assembled coaxial reference pose cannot print support-free "
                            "as a rigid unit (gears float at Z=0 above Planet Carrier at "
                            "Z<0); split and lay Sun Gear, Planet Gears, Ring Gear, and "
                            "Planet Carrier separately flat on Z=0 before slicing so "
                            "involute teeth lie in XY (O2) and print 100% support-free."
                        ),
                        rule_ref="dfam-fdm:O1,O2,O3",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.8,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=40.0,
                preferred_infill_patterns=("gyroid", "cubic", "concentric"),
                load_cases=(
                    LoadCase(
                        label="planetary_output_torsion",
                        kind="torsion",
                        axis=(0.0, 0.0, 1.0),
                        duty="cyclic",
                        reason=(
                            f"Transmits {self.gear_ratio:.2f}:1 torque reduction coaxially "
                            f"around +Z from Sun Gear through {self.num_planets} planets to "
                            "Planet Carrier against Ring Gear (accepted "
                            "structural-integrity:ST12 trade-off because involute teeth must "
                            "lie in XY per O2, mitigated by 100% solid Sun Gear and >=4-wall "
                            "Planet Carrier)."
                        ),
                        rule_ref="structural-integrity:ST8,ST12",
                    ),
                    LoadCase(
                        label="planet_axle_pin_shear",
                        kind="shear",
                        axis=(0.0, 0.0, 1.0),
                        duty="cyclic",
                        reason=(
                            "Integral carrier axle pins react tangential gear-mesh shear "
                            "across XY layer planes at the pin root (accepted "
                            "structural-integrity:ST12 trade-off for flat Z=0 carrier "
                            "printing, mitigated by root base fillets, >=5 wall loops, "
                            "and 50% infill)."
                        ),
                        rule_ref="structural-integrity:ST1,ST12",
                    ),
                ),
                reinforced_regions=(
                    ReinforcedRegion(
                        label="sun_gear_solid",
                        selector=BodySelector("Sun Gear"),
                        requirement=RegionRequirement(
                            min_wall_loops=4,
                            min_infill_pct=100.0,
                            solid=True,
                        ),
                        reason="Solid fill maximizes tooth-root bending and shaft torque capacity on small sun gear.",
                        strength="must",
                    ),
                    ReinforcedRegion(
                        label="planet_carrier_pins",
                        selector=BodySelector("Planet Carrier"),
                        requirement=RegionRequirement(
                            min_wall_loops=5,
                            min_infill_pct=50.0,
                        ),
                        reason="Reinforces integral planet axle pins against shear and bending fatigue.",
                        strength="must",
                    ),
                ),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.16, max_mm=0.20),
                include_supports=False,
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=(
                    "Split and lay Sun Gear, Planet Gears, Ring Gear, and Planet Carrier "
                    "separately flat on Z=0 before slicing for 100% support-free involute "
                    "gears and chamfered carrier pins."
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.gears.planetary.PlanetaryGearbox",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready planetary gearbox assembly demo."""
        gearbox = cls(**kwargs)
        return gearbox.assembly_pieces()
