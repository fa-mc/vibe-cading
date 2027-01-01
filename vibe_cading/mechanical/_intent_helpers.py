# SPDX-License-Identifier: Apache-2.0

"""Shared ManufacturingIntent v1.0 helpers for parametric mechanical models.

Pure stdlib + ``vibe_cading.design.intent`` + ``vibe_cading.print_settings``
(strictly zero ``OCP``, ``build123d``, ``cadquery``, ``trimesh``, ``manifold3d``,
or ``vibe_cading.geometry`` imports) so backend isolation and lightweight
metadata tooling stay clean.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from vibe_cading.design.intent import (
    BBoxSelector,
    CylinderSelector,
    DesignAssumptions,
    LayerHeightRange,
    MaterialExclusion,
    MaterialIntent,
    MaterialRecommendation,
    PrinterGates,
    Selector,
    SlicingHints,
    SupportHint,
    ToleranceContract,
)
from vibe_cading.print_settings import ToleranceProfile

BBox3D = tuple[tuple[float, float, float], tuple[float, float, float]]


def r6(value: float) -> float:
    """Round coordinate to 1e-6 mm (1 nm) while eliminating negative zero."""
    val = round(float(value), 6)
    return 0.0 if val == 0.0 else val


def bbox_tuple(bb: Any) -> BBox3D:
    """Extract rounded ``((xmin, ymin, zmin), (xmax, ymax, zmax))`` from a BBox."""
    return (
        (r6(bb.xmin), r6(bb.ymin), r6(bb.zmin)),
        (r6(bb.xmax), r6(bb.ymax), r6(bb.zmax)),
    )


def rotate_point_about_x(
    point: tuple[float, float, float],
    origin_yz: tuple[float, float],
    angle_deg: float,
) -> tuple[float, float, float]:
    """Rotate *point* right-handed around the X-parallel axis through *(0, y0, z0)*."""
    x, y, z = point
    y0, z0 = origin_yz
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    dy, dz = y - y0, z - z0
    return (r6(x), r6(y0 + dy * c - dz * s), r6(z0 + dy * s + dz * c))


def rotate_vec_about_x(
    vec: tuple[float, float, float],
    angle_deg: float,
) -> tuple[float, float, float]:
    """Rotate direction vector *vec* right-handed around ``+X``."""
    x, y, z = vec
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return (r6(x), r6(y * c - z * s), r6(y * s + z * c))


def selector_bbox_mm(selector: Selector) -> BBox3D | None:
    """Return the AABB of a ``BBoxSelector`` or ``CylinderSelector``, else ``None``."""
    if isinstance(selector, BBoxSelector):
        return (selector.min_mm, selector.max_mm)
    if isinstance(selector, CylinderSelector):
        ox, oy, oz = selector.origin_mm
        ax, ay, az = selector.axis
        norm = math.sqrt(ax * ax + ay * ay + az * az)
        ux, uy, uz = ax / norm, ay / norm, az / norm
        length = selector.length_mm
        rad = selector.radius_mm
        p1x, p1y, p1z = ox + length * ux, oy + length * uy, oz + length * uz
        rx = rad * math.sqrt(max(0.0, 1.0 - ux * ux))
        ry = rad * math.sqrt(max(0.0, 1.0 - uy * uy))
        rz = rad * math.sqrt(max(0.0, 1.0 - uz * uz))
        return (
            (r6(min(ox, p1x) - rx), r6(min(oy, p1y) - ry), r6(min(oz, p1z) - rz)),
            (r6(max(ox, p1x) + rx), r6(max(oy, p1y) + ry), r6(max(oz, p1z) + rz)),
        )
    return None


def tolerance_contract_from_profile(
    profile: ToleranceProfile,
    *,
    layer_height_mm: float = 0.20,
    elephant_foot_relief_modeled: bool = False,
    max_overhang_deg: float = 45.0,
    max_bridge_mm: float = 10.0,
) -> ToleranceContract:
    """Build a baked-in ``ToleranceContract`` mirroring the resolved profile."""
    return ToleranceContract.from_profile(
        profile,
        baked_in=True,
        applied=True,
        design_assumptions=DesignAssumptions(
            nozzle_mm=0.40,
            line_width_mm=0.45,
            layer_height_mm=layer_height_mm,
            max_overhang_deg=max_overhang_deg,
            max_bridge_mm=max_bridge_mm,
        ),
        xy_compensation_policy="preserve_zero",
        elephant_foot_relief_modeled=elephant_foot_relief_modeled,
    )


def fdm_slicing_hints(
    *,
    layer_height_mm: LayerHeightRange,
    support_reason: str | None = None,
    support_policy: Literal[
        "none",
        "build_plate_only",
        "everywhere",
        "soluble_interface",
        "manual_enforcers_only",
    ] = "none",
    include_supports: bool = True,
    seam_policy: Literal[
        "aligned", "rear", "nearest", "random", "avoid_mating_surfaces"
    ] = "rear",
    scarf_seam: Literal["auto", "prefer", "forbid"] = "auto",
    wall_generator: Literal["arachne", "classic", "auto"] = "arachne",
    wall_order: Literal[
        "inner_outer", "outer_inner", "inner_outer_inner", "auto"
    ] = "inner_outer",
    avoid_crossing_walls: bool | None = None,
    cooling_note: str | None = None,
) -> SlicingHints:
    """Build standard FDM ``SlicingHints`` honoring ``dfam-fdm`` SI1 & SI2.

    Pass ``include_supports=False`` for unsplit assembled reference poses so
    the exported multi-body 3MF does not falsely claim ``supports.policy="none"``
    before bodies are split and oriented onto their print faces.
    """
    supports = (
        SupportHint(
            policy=support_policy,
            type="auto",
            interface_material=None,
            reason=support_reason or "",
        )
        if include_supports
        else None
    )
    return SlicingHints(
        max_nozzle_mm=0.40,
        layer_height_mm=layer_height_mm,
        supports=supports,
        seam_policy=seam_policy,
        scarf_seam=scarf_seam,
        wall_generator=wall_generator,
        wall_order=wall_order,
        avoid_crossing_walls=avoid_crossing_walls,
        cooling_note=cooling_note,
    )


def functional_material_intent(
    *,
    recommended: tuple[MaterialRecommendation, ...],
    excluded: tuple[MaterialExclusion, ...] = (),
    nozzle_hardness: Literal["brass", "hardened"] = "brass",
    enclosure_required: bool = False,
    ventilation_required: bool = False,
    drying_recommended: bool = False,
) -> MaterialIntent:
    """Build a ``MaterialIntent`` with explicit FDM printer hardware gates."""
    return MaterialIntent(
        recommended=recommended,
        excluded=excluded,
        printer_gates=PrinterGates(
            nozzle_hardness=nozzle_hardness,
            enclosure_required=enclosure_required,
            ventilation_required=ventilation_required,
            drying_recommended=drying_recommended,
        ),
    )
