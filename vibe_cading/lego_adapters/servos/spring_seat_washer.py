# SPDX-License-Identifier: Apache-2.0

"""SpringSeatWasher — Part 3 of the FDM-optimized 3-lobe servo-saver assembly.

Converts :class:`~vibe_cading.lego_adapters.servos.shaft_body.ShaftBody`'s
self-supporting 44 deg conical flare into a dead-flat horizontal spring seat
at world ``Z = 14.40 mm``, giving a ``5.80 mm`` assembled rest spring gap up to
:class:`ServoMountBase`'s ``Z = 20.20 mm`` pocket ceiling (and ``4.40 mm`` min
compressed height at full ``1.40 mm`` cam lift -> ``+0.35 to +0.90 mm``
anti-bind margin for both ``1.0 x 10 x 8 mm`` and ``0.9 x 10 x 10 mm`` metric
compression springs).

Print orientation (``.solid``)
------------------------------
Flat spring-seat face on the print bed (``Z_print = 0``), mating 44 deg inner
cone facing UP (``+Z``). Zero overhangs (C1), zero bridges (C2), zero floating
islands (C5), exact 7 x 0.20 mm layers (``1.40 mm`` tall), and a ``0.80 mm``
(4-layer) full-thickness cylindrical base ring supporting the spring coils.
The upper ``0.60 mm`` (3-layer) 44 deg mating bevel tapers the outer rim flat
to ``0.47 mm`` (``> 1e``, one clean perimeter backed directly by the solid
``1.05 mm`` base ring below it) — tripling the conical bearing surface right
out to the spring centerline (``R = 4.48 mm`` vs ``4.50 mm``) to prevent PETG
cupping under load. Accepted DfAM deviation: ``run_dfam_check`` flags C3
wall-thickness hits strictly on this upper bevel taper (``Z_print > 0.80 mm``)
where the rim transitions from ``1.05 mm`` down to ``0.47 mm`` (``< 0.90 mm``
general threshold, ``>= 0.45 mm`` M1 single-perimeter floor).

Preview via::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher
"""

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LoadCase,
    ManufacturingIntent,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    Provenance,
    StructuralIntent,
    slugify_part_name,
)
from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.servos._intent_helpers import (
    FINE_LAYER_HEIGHT_RANGE,
    PETG_FINE_COOLING_NOTE,
    petg_slicing_extension,
    petg_slicing_hints,
    servo_environment,
    servo_petg_material,
    servo_tolerance_contract,
)
from vibe_cading.lego_adapters.servos.cam_utils import CAM_R_OUTER
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "SpringSeatWasher": {
        "related_classes": [
            "ShaftCrown",
            "ShaftBody",
            "ServoMountBase",
            "Injs2065ServoMountBase",
        ],
        "mating_plane": (
            "Print .solid: flat spring-seat face on Z_print=0, 44-deg inner cone up; "
            ".assembled_solid(): seats on ShaftBody flare at world Z=13.00 (SG90, "
            "flat spring seat Z=14.40) or world Z=15.00 (INJS2065, flat spring seat Z=16.40)"
        ),
    },
}


class SpringSeatWasher:
    """Part 3 — Conical-seat spring washer for the 3-lobe FDM servo saver.

    Print-frame cross-section (``Z_print = 0`` = flat spring seat on bed):

    - Outer cylinder: ``R = 4.95 mm`` (clears ``ServoMountBase`` ``R = 5.15 mm``
      pocket by 0.20 mm even in PETG), height ``1.40 mm`` (7 x 0.20 mm layers).
    - Inner bore: ``R = 3.90 mm`` (clears ``ShaftBody`` ``R = 3.60 mm`` barrel
      by 0.30 mm and supports 100% of ``OD 10 / ID 8.0-8.2 mm`` spring coils),
      cylindrical height ``0.80 mm`` (4 x 0.20 mm layers -> satisfies DfAM floor
      ``>= 4h`` and ``1.05 mm >= 2e`` wall everywhere in the load-bearing base).
    - Mating inner cone: ``Z_print = 0.80 -> 1.40 mm`` (3 x 0.20 mm layers),
      widening from ``R = 3.90`` to ``R = 4.48 mm`` (``44.0 deg``, matching
      ``ShaftBody``'s ``44.0 deg`` flare right out to the ``R = 4.50 mm`` spring
      centerline while keeping a crisp ``0.47 mm > 1e`` outer rim flat).

    Assembled world datum inside :class:`ServoMountBase`:
    call :meth:`assembled_solid` and translate to world ``Z = 13.00 mm``
    (bottom rim at ``13.00 mm``, dead-flat spring seat at ``Z = 14.40 mm``).

    Parameters
    ----------
    outer_r
        Outer radius of the washer (mm). Default ``CAM_R_OUTER`` (4.95).
    inner_bore_r
        Minimum inner bore radius at the flat spring-seat face (mm). Default 3.90.
    cone_outer_r
        Outer radius of the mating inner cone at the rim face (mm). Default 4.48.
    height
        Total axial height of the washer (mm). Default 1.40 (7 x 0.20 mm layers).
    cone_height
        Axial height of the mating inner cone (mm). Default 0.60 (leaving 0.80 mm
        cylindrical bore floor).
    shaft_r
        Nominal outer radius of the mating :class:`ShaftBody` barrel (mm).
        Default 3.60.
    profile
        Manufacturing tolerance profile resolved via :func:`resolve_profile`
        (guarantees ``effective_inner_bore_r >= shaft_r + free.radial``).
    """

    OUTER_R: float        = CAM_R_OUTER   # 4.95 mm
    INNER_BORE_R: float   = 3.9           # supports spring ID 8.0-8.2 mm; 0.80 mm floor over 44 deg flare
    CONE_OUTER_R: float   = 4.48          # 44.0 deg mating cone to spring centerline (0.47 mm rim flat > 1e)
    HEIGHT: float         = 1.4           # 7 x 0.20 mm FDM layers
    CONE_HEIGHT: float    = 0.6           # Z_print 0.80 -> 1.40 mm (assembled Z 13.60 -> 13.00 mm)
    SHAFT_R: float        = 3.6           # mating ShaftBody barrel radius
    SEATED_Z_BOTTOM: float = 13.0         # assembled world Z of washer bottom rim at rest
    SEATED_Z_TOP: float    = 14.4         # assembled world Z of dead-flat spring seat at rest

    def __init__(
        self,
        outer_r: float       = OUTER_R,
        inner_bore_r: float  = INNER_BORE_R,
        cone_outer_r: float  = CONE_OUTER_R,
        height: float        = HEIGHT,
        cone_height: float   = CONE_HEIGHT,
        shaft_r: float       = SHAFT_R,
        profile: ProfileSpec = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_r      = outer_r
        self.shaft_r      = shaft_r
        self.inner_bore_r = max(inner_bore_r, shaft_r + self.profile.free.radial)
        self.cone_outer_r = max(cone_outer_r, self.inner_bore_r)
        self.height       = height
        self.cone_height  = cone_height

        if self.outer_r <= self.cone_outer_r:
            raise ValueError(
                f"outer_r ({self.outer_r}) must be > cone_outer_r ({self.cone_outer_r})"
            )
        if self.height <= self.cone_height or self.cone_height < 0.0:
            raise ValueError(
                f"height ({self.height}) must be > cone_height ({self.cone_height}) >= 0"
            )

        self._solid: Solid = self._build_print()
        self._assembled_solid: Solid = self._to_assembled_orientation(self._solid)

    def _build_print(self) -> Solid:
        """Build washer in print orientation (flat spring seat on ``Z = 0``, cone UP)."""
        bd = require_build123d("SpringSeatWasher")
        z_cone_start = self.height - self.cone_height
        has_cone = (
            self.cone_height > 1e-6
            and self.cone_outer_r > self.inner_bore_r + 1e-6
        )
        pts = [
            (self.inner_bore_r, 0.0),
            (self.outer_r, 0.0),
            (self.outer_r, self.height),
        ]
        if has_cone:
            pts.extend([(self.cone_outer_r, self.height), (self.inner_bore_r, z_cone_start)])
        else:
            pts.append((self.inner_bore_r, self.height))
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        part = Solid.from_native(bd.revolve(bd.Face(wire), axis=bd.Axis.Z))
        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _to_assembled_orientation(self, print_solid: Solid) -> Solid:
        """Flip 180 deg around X so inner cone faces ``-Z`` and flat spring seat is at ``Z = height``."""
        return print_solid.rotate("X", 180.0).translate((0.0, 0.0, self.height))

    @property
    def solid(self) -> Solid:
        """Print-ready solid (flat spring-seat face on bed ``Z = 0``, inner cone UP)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Assembled-orientation solid (inner cone facing ``-Z``, flat spring seat at ``Z = height``)."""
        return self._assembled_solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 in print orientation (``.solid``)."""
        bb = self._solid.bounding_box()
        r_out = round(float(self.outer_r), 6)
        h = round(float(self.height), 6)
        part_slug = slugify_part_name(f"spring_seat_washer_{self.height:g}mm")

        return ManufacturingIntent(
            part=PartIdentity(
                name=part_slug,
                title=f"Servo-Saver SpringSeatWasher ({self.height:g} mm)",
                summary=(
                    f"{self.height:g} mm tall conical-seat spring washer converting "
                    "ShaftBody's 44 deg flare into a flat compression-spring seat "
                    "(prints flat seat on Z=0, 44 deg inner cone UP)."
                ),
                tags=(
                    "servo",
                    "servo-saver",
                    "washer",
                    "spring-seat",
                    "lego-technic",
                ),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
                bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
                body_count=1,
            ),
            tolerances=servo_tolerance_contract(
                self.profile,
                layer_height_mm=0.10,
                elephant_foot_relief_modeled=False,
            ),
            environment=servo_environment(load_type="sustained_clamp"),
            material=servo_petg_material(
                role_note="conical spring seat under sustained compression-spring preload"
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
                            "Flat spring-seat face on Z=0 keeps the 44 deg inner mating "
                            "cone facing +Z with zero overhangs and clean concentric rings."
                        ),
                        rule_ref="dfam-fdm:O1,O2",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_thickness_mm=1.0,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=0.8,
                min_infill_pct=100.0,
                preferred_infill_patterns=("concentric",),
                load_cases=(
                    LoadCase(
                        label="spring_seat_compression",
                        kind="compression",
                        axis=(0.0, 0.0, 1.0),
                        duty="sustained_clamp",
                        reason=(
                            "Sustains continuous compression-spring preload without "
                            "cupping across the 44 deg mating cone."
                        ),
                        rule_ref="structural-integrity:ST1",
                    ),
                ),
            ),
            features=(
                FeatureIntent(
                    id="spring_seat_washer_cone",
                    label=f"Conical spring-seat ring & 44 deg inner cone (H={self.height:g} mm)",
                    kind="mating_plane",
                    fit_grade="slip",
                    selector=BBoxSelector(
                        min_mm=(-r_out, -r_out, 0.0),
                        max_mm=(r_out, r_out, h),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="solid_region",
                            strength="must",
                            reason="100% solid ring resists PETG cupping under continuous spring preload.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Outer R=4.95 mm clears R=5.15 mm pocket and inner bore clears ShaftBody barrel.",
                        ),
                        FeatureConstraint(
                            rule="fine_layers",
                            value=0.10,
                            strength="must",
                            reason="0.10 mm layers refine the 0.60 mm tall 44 deg inner cone into 6 smooth steps for flush bearing contact.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="prefer",
                            reason="Avoid Z-seam bumps on the inner bore and outer pocket clearance wall.",
                        ),
                    ),
                ),
            ),
            slicing_hints=petg_slicing_hints(
                layer_height_mm=FINE_LAYER_HEIGHT_RANGE,
                support_reason="100% support-free flat on Z=0 with upward-facing 44 deg inner cone.",
                cooling_note=PETG_FINE_COOLING_NOTE,
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher",
            ),
            extensions=(petg_slicing_extension(cooling_note=PETG_FINE_COOLING_NOTE),),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show SpringSeatWasher in print orientation (flat spring seat on bed)."""
        washer = cls(**kwargs)
        return [(washer.solid, "SpringSeatWasher", "silver")]
