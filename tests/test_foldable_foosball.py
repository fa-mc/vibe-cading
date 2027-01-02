# SPDX-License-Identifier: Apache-2.0

"""Unit, flat-net clearance, real-fold kinematics, and UX tests for FoldableFoosball."""

from __future__ import annotations

from functools import lru_cache
import inspect
import math
import re

import pytest

from parts.foldable_foosball import FoldableFoosball
from parts.foldable_foosball.foosball import _TAN_ALPHA_5, _TAN_ALPHA_6
from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design import (
    BBoxSelector,
    DesignProtocol,
    ManufacturingIntentProtocol,
    ParamValidationError,
    extract_intent_from_3mf,
    get_design_spec,
    get_manufacturing_intent,
)
from vibe_cading.geometry import Solid
from vibe_cading.protocols import AssemblyProtocol
from vibe_cading.tools.dfam_check import check_bridges, check_overhangs, check_wall_thickness
from vibe_cading.tools.structural_check import check_cantilever_strain


@lru_cache(maxsize=None)
def _cached_foosball_keyed(
    bound_items: tuple[tuple[str, object], ...],
) -> FoldableFoosball:
    return FoldableFoosball(**dict(bound_items))


def _cached_foosball(**kwargs: object) -> FoldableFoosball:
    """Return a module-cached immutable FoldableFoosball keyed by live __init__ defaults."""
    bound = inspect.signature(FoldableFoosball.__init__).bind(None, **kwargs)
    bound.apply_defaults()
    items = tuple(sorted((k, v) for k, v in bound.arguments.items() if k != "self"))
    return _cached_foosball_keyed(items)


@lru_cache(maxsize=None)
def _cached_folded_solids(model: FoldableFoosball) -> tuple[Solid, ...]:
    return tuple(model.folded_solids())


def _place_unfused_half_tiles(model: FoldableFoosball) -> list[Solid]:
    """Place the 16 tiles of a half-net using exact 2D net coordinates."""
    tile_specs, _, _ = model._half_specs("H2")
    return [
        model._tile_roles[role].rotate("Z", rot_deg).translate((cx, cy, 0.0))
        for _, cx, cy, rot_deg, role in tile_specs
    ]


def _fold_flat_half_via_hinges(model: FoldableFoosball, fraction: float) -> list[Solid]:
    """Fold the 16 flat-placed tiles around their ``hinges_spec`` axes at Z=H."""
    bd = require_build123d("test_foldable_foosball")
    flat_tiles = _place_unfused_half_tiles(model)
    _, hinges_spec = model._tile_placements_2d()
    h = model.wall_thickness

    theta_hp_deg = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
    theta_hh_deg = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))

    def _hinge_axis(idx: int):
        mx, my, ang_deg = hinges_spec[idx]
        ang = math.radians(ang_deg)
        return bd.Axis((mx, my, h), (-math.sin(ang), math.cos(ang), 0.0))

    folded: list[Solid] = [flat_tiles[0]]
    for k in range(5):
        ax_p0_h1 = _hinge_axis(3 * k)
        ax_h1_p2 = _hinge_axis(3 * k + 1)
        ax_h1_h2 = _hinge_axis(3 * k + 2)

        h1_shape = flat_tiles[1 + 3 * k].to_build123d().rotate(ax_p0_h1, fraction * theta_hp_deg)
        p2_shape = (
            flat_tiles[2 + 3 * k]
            .to_build123d()
            .rotate(ax_h1_p2, fraction * theta_hp_deg)
            .rotate(ax_p0_h1, fraction * theta_hp_deg)
        )
        h2_shape = (
            flat_tiles[3 + 3 * k]
            .to_build123d()
            .rotate(ax_h1_h2, fraction * theta_hh_deg)
            .rotate(ax_p0_h1, fraction * theta_hp_deg)
        )
        folded.extend(
            [
                Solid.from_native(h1_shape),
                Solid.from_native(p2_shape),
                Solid.from_native(h2_shape),
            ]
        )
    return folded


def _pairwise_interference(solids: list[Solid] | tuple[Solid, ...]) -> float:
    bboxes = [s.bounding_box() for s in solids]
    total = 0.0
    for i in range(len(solids)):
        bi = bboxes[i]
        for j in range(i + 1, len(solids)):
            bj = bboxes[j]
            if (
                bi.xmax < bj.xmin - 0.05
                or bj.xmax < bi.xmin - 0.05
                or bi.ymax < bj.ymin - 0.05
                or bj.ymax < bi.ymin - 0.05
                or bi.zmax < bj.zmin - 0.05
                or bj.zmax < bi.zmin - 0.05
            ):
                continue
            total += solids[i].intersect(solids[j]).volume
    return total


def _max_cross_pair_interference(
    group_a: list[Solid] | tuple[Solid, ...],
    group_b: list[Solid] | tuple[Solid, ...],
) -> float:
    bboxes_a = [a.bounding_box() for a in group_a]
    bboxes_b = [b.bounding_box() for b in group_b]
    max_ov = 0.0
    for a, ba in zip(group_a, bboxes_a):
        for b, bb in zip(group_b, bboxes_b):
            if (
                ba.xmax < bb.xmin - 0.05
                or bb.xmax < ba.xmin - 0.05
                or ba.ymax < bb.ymin - 0.05
                or bb.ymax < ba.ymin - 0.05
                or ba.zmax < bb.zmin - 0.05
                or bb.zmax < ba.zmin - 0.05
            ):
                continue
            ov = a.intersect(b).volume
            if ov > max_ov:
                max_ov = ov
    return max_ov


def _max_self_pair_interference(
    solids: list[Solid] | tuple[Solid, ...],
) -> tuple[float, float]:
    """Return ``(max_volume_mm3, max_min_bbox_extent_mm)`` across all pairs."""
    bboxes = [s.bounding_box() for s in solids]
    max_ov = 0.0
    max_depth = 0.0
    for i in range(len(solids)):
        bi = bboxes[i]
        for j in range(i + 1, len(solids)):
            bj = bboxes[j]
            if (
                bi.xmax < bj.xmin - 0.05
                or bj.xmax < bi.xmin - 0.05
                or bi.ymax < bj.ymin - 0.05
                or bj.ymax < bi.ymin - 0.05
                or bi.zmax < bj.zmin - 0.05
                or bj.zmax < bi.zmin - 0.05
            ):
                continue
            inter = solids[i].intersect(solids[j])
            ov = inter.volume
            if ov > 1e-6:
                bb = inter.bounding_box()
                depth = min(bb.xmax - bb.xmin, bb.ymax - bb.ymin, bb.zmax - bb.zmin)
                max_ov = max(max_ov, ov)
                max_depth = max(max_depth, depth)
    return max_ov, max_depth


def test_default_35mm_one_piece_and_half_symmetry() -> None:
    model = _cached_foosball(profile="petg")
    assert model.layout == "one_piece"
    assert model.wall_thickness == pytest.approx(3.2)
    assert model.seam_fixers == "snap"

    solid = model.solid
    assert solid.solid_count == 1
    bb = solid.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(model.wall_thickness + model.hex_dome_height, abs=1e-4)
    assert model.estimated_mass_grams() == pytest.approx(14.96, rel=0.02)

    # Single half retains exact 5-fold rotational symmetry around (0, 0)
    half = _cached_foosball(layout="single_half", profile="petg")
    assert half.solid.solid_count == 1
    com_x, com_y, com_z = half.solid.center_of_mass
    assert abs(com_x) < 1e-4
    assert abs(com_y) < 1e-4
    assert 0.0 < com_z < bb.zmax


def test_32mm_layouts_and_volume_consistency() -> None:
    one_piece = _cached_foosball(
        ball_diameter=32.0, wall_thickness=3.0, layout="one_piece", profile="petg"
    )
    half = _cached_foosball(
        ball_diameter=32.0, wall_thickness=3.0, layout="single_half", profile="petg"
    )
    pair = _cached_foosball(
        ball_diameter=32.0, wall_thickness=3.0, layout="pair", profile="petg"
    )
    assert one_piece.solid.solid_count == 1
    assert half.solid.solid_count == 1
    assert pair.solid.solid_count == 2

    pbb = pair.solid.bounding_box()
    assert pbb.zmin == pytest.approx(0.0, abs=1e-4)
    assert pbb.xmin == pytest.approx(-pbb.xmax, abs=1e-4)
    assert pair.solid.volume == pytest.approx(2.0 * half.solid.volume, rel=1e-5)
    assert one_piece.solid.volume == pytest.approx(pair.solid.volume, rel=0.02)

    plain_half = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="single_half",
        seam_fixers="none",
        profile="petg",
    )
    plain_pair = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="pair",
        seam_fixers="none",
        profile="petg",
    )
    assert plain_pair.solid.volume == pytest.approx(2.0 * plain_half.solid.volume, rel=1e-5)


def test_design_presets_masses_and_manufacturing_intent_protocols(tmp_path) -> None:
    model = _cached_foosball(ball_diameter=32.0, wall_thickness=3.0, profile="petg")
    assert isinstance(model, DesignProtocol)
    assert isinstance(model, ManufacturingIntentProtocol)

    spec = get_design_spec(model)
    assert spec is not None
    assert spec.meta.slug == "foldable-foosball"
    assert spec.meta.version == "2.1.0"

    intent = get_manufacturing_intent(model)
    assert intent is not None
    assert intent.slicing_hints.supports.policy == "none"
    assert intent.slicing_hints.layer_height_mm.min_mm == pytest.approx(0.08)
    assert intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.20)
    assert intent.orientation.adhesion_hint == "brim_outer"
    assert intent.structural.min_infill_pct == 100.0
    assert intent.structural.min_wall_loops == 6

    by_id = {f.id: f for f in intent.features}
    assert {"living_hinge_zone", "spherical_domes"} <= set(by_id)

    hinge_feat = by_id["living_hinge_zone"]
    assert isinstance(hinge_feat.selector, BBoxSelector)
    assert hinge_feat.selector.min_mm[2] == pytest.approx(2.6, abs=1e-4)
    assert hinge_feat.selector.max_mm[2] == pytest.approx(3.0, abs=1e-4)
    hinge_rules = {c.rule: c for c in hinge_feat.constraints}
    assert hinge_rules["fine_layers"].strength == "forbid"

    dome_feat = by_id["spherical_domes"]
    assert isinstance(dome_feat.selector, BBoxSelector)
    assert dome_feat.selector.min_mm[2] == pytest.approx(3.0, abs=1e-4)
    assert dome_feat.selector.max_mm[2] == pytest.approx(
        model.solid.bounding_box().zmax, abs=1e-4
    )
    dome_rules = {c.rule: c for c in dome_feat.constraints}
    assert dome_rules["fine_layers"].strength == "prefer"
    assert dome_rules["fine_layers"].value == pytest.approx(0.10)

    out_3mf = tmp_path / "foosball_32mm_one_piece.3mf"
    model.solid.export_3mf(out_3mf, intent=intent)
    extracted = extract_intent_from_3mf(out_3mf)
    assert extracted is not None
    ext_by_id = {f.id: f for f in extracted.features}
    assert ext_by_id["spherical_domes"].constraints[0].rule == "fine_layers"
    assert ext_by_id["spherical_domes"].constraints[0].value == pytest.approx(0.10)

    layer_h = 0.20
    for preset in spec.presets:
        preset_model = _cached_foosball(
            **preset.values_dict(),
            profile=preset.recommended_profile,
        )
        assert preset_model.solid.solid_count == 1
        hinge_hi = preset_model.wall_thickness
        hinge_lo = preset_model.wall_thickness - preset_model.hinge_thickness
        assert hinge_hi / layer_h == pytest.approx(round(hinge_hi / layer_h), abs=1e-6)
        assert hinge_lo / layer_h == pytest.approx(round(hinge_lo / layer_h), abs=1e-6)

        match = re.search(r"~([0-9]+(?:\.[0-9]+)?)\s*g", preset.description)
        assert match is not None
        stated_g = float(match.group(1))
        assert preset_model.estimated_mass_grams() == pytest.approx(stated_g, rel=0.02)

    # Dynamic intent text reflects custom hinge_thickness & off-grid wall_thickness
    custom_intent = FoldableFoosball(
        ball_diameter=35.0,
        wall_thickness=3.5,
        seam_gap=1.2,
        hinge_thickness=0.6,
        profile="petg",
    ).manufacturing_intent()
    assert "0.6 mm / 1.2 mm" in custom_intent.material.recommended[0].reason
    assert "off the 0.20 mm layer grid" in custom_intent.slicing_hints.cooling_note
    custom_hinge = {f.id: f for f in custom_intent.features}["living_hinge_zone"]
    custom_hinge_rules = {c.rule: c for c in custom_hinge.constraints}
    assert custom_hinge_rules["fine_layers"].strength == "prefer"
    assert custom_hinge_rules["fine_layers"].value == pytest.approx(0.10)


@pytest.mark.parametrize(
    "ball_d,wall_t,seam_gap,fixers,prof",
    [
        (32.0, 3.0, 0.8, "snap", "petg"),
        (26.0, 3.4, 1.4, "snap", "tpu_95a"),
        (26.0, 3.4, 1.4, "keyed", "tpu_95a"),
    ],
)
def test_flat_net_32_tile_separation_with_fixers(
    ball_d: float, wall_t: float, seam_gap: float, fixers: str, prof: str
) -> None:
    """Every pair of unfused tiles in the 32-face one_piece net clears by >= seam_gap."""
    model = _cached_foosball(
        ball_diameter=ball_d,
        wall_thickness=wall_t,
        seam_gap=seam_gap,
        layout="one_piece",
        seam_fixers=fixers,
        profile=prof,
    )
    tile_specs, _, _ = model._one_piece_placements_2d()
    assert len(tile_specs) == 32

    native = [
        model._tile_roles[role].rotate("Z", rot_deg).translate((cx, cy, 0.0)).to_build123d()
        for _, cx, cy, rot_deg, role in tile_specs
    ]
    native_bboxes = [n.bounding_box() for n in native]
    min_dist = float("inf")
    for i in range(len(native)):
        bi = native_bboxes[i]
        for j in range(i + 1, len(native)):
            bj = native_bboxes[j]
            if (
                bi.max.X < bj.min.X - 3.0
                or bj.max.X < bi.min.X - 3.0
                or bi.max.Y < bj.min.Y - 3.0
                or bj.max.Y < bi.min.Y - 3.0
            ):
                continue
            d = native[i].distance_to(native[j])
            if d < min_dist:
                min_dist = d

    assert min_dist >= model.seam_gap - 1e-3, (
        f"Adjacent flat tiles/tongues too close ({min_dist:.4f} mm < seam_gap={model.seam_gap:.4f} mm)"
    )


def test_hinge_driven_fold_kinematics_concentric_sphere_and_overfold_control() -> None:
    """Fold the 16 bare tiles around their hinges_spec axes (zero overlap + concentric sphere)."""
    bd = require_build123d("test_foldable_foosball")
    model = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="single_half",
        seam_fixers="none",
        profile="petg",
    )

    folded_100: list[Solid] | None = None
    for frac in (0.25, 0.60, 0.90, 1.00):
        station_tiles = _fold_flat_half_via_hinges(model, frac)
        overlap = _pairwise_interference(station_tiles)
        assert overlap == pytest.approx(0.0, abs=1e-4), (
            f"Unexpected interference {overlap:.4f} mm^3 at fold fraction {frac}"
        )
        if frac == 1.00:
            folded_100 = station_tiles

    center_z = model.wall_thickness - model.pent_face_dist
    r_expected = model.ball_radius
    assert folded_100 is not None
    sphere_faces = 0
    for tile in folded_100:
        for face in tile.to_build123d().faces():
            if face.geom_type == bd.GeomType.SPHERE:
                sphere_faces += 1
                c = face.center()
                r_actual = math.sqrt(c.X**2 + c.Y**2 + (c.Z - center_z) ** 2)
                assert r_actual == pytest.approx(r_expected, abs=1e-3)
    assert sphere_faces == 16

    overfolded = _fold_flat_half_via_hinges(model, 1.05)
    assert _pairwise_interference(overfolded) > 5.0


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "tpu_95a"])
def test_snap_tile_roles_zero_overhang_zero_bridge_printable_barb_and_c3(
    profile_name: str,
) -> None:
    """Verify support-free DfAM, >=1-line mid-layer barb section, and uncapped C3."""
    bd = require_build123d("test_foldable_foosball")
    # 1. Default 35 mm preset: ALL 8 roles pass uncapped C3 outside ONLY the 0.40 mm beam floor
    #    and >= 0.45 mm barb pin, and every barb layer is >= 0.45 x 0.88 mm (>= 1x2 extrusion lines).
    m35 = _cached_foosball(
        ball_diameter=35.0,
        wall_thickness=3.2,
        layout="one_piece",
        seam_fixers="snap",
        profile=profile_name,
    )
    m32 = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        seam_fixers="snap",
        profile=profile_name,
    )
    for model in (m35, m32):
        for kind in ("hh", "eq"):
            tongue, _ = model._build_snap_tongue_and_relief(kind)
            for z_mid in (0.50, 0.70):
                slab = Solid.from_native(
                    bd.extrude(
                        bd.Face(
                            bd.Wire.make_polygon(
                                [
                                    (-20.0, -20.0, z_mid - 0.01),
                                    (20.0, -20.0, z_mid - 0.01),
                                    (20.0, 20.0, z_mid - 0.01),
                                    (-20.0, 20.0, z_mid - 0.01),
                                ]
                            )
                        ),
                        amount=0.02,
                    )
                )
                sec_bb = tongue.intersect(slab).bounding_box()
                assert (sec_bb.xmax - sec_bb.xmin) >= 0.45 - 1e-4, (
                    f"{kind} barb at Z={z_mid} mm narrower than 1 extrusion line "
                    f"({sec_bb.xmax - sec_bb.xmin:.3f} mm) under {profile_name}"
                )
                assert (sec_bb.ymax - sec_bb.ymin) >= 0.88 - 1e-4, (
                    f"{kind} barb at Z={z_mid} mm Y-width too narrow "
                    f"({sec_bb.ymax - sec_bb.ymin:.3f} mm) under {profile_name}"
                )

    edge_map = {"H1": ("hh", 90.0), "H2": ("eq", 330.0)}

    def _non_beam_violations(model: FoldableFoosball, violations: list[dict], role_name: str) -> list[dict]:
        if role_name not in edge_map:
            return violations
        kind, ang_deg = edge_map[role_name]
        tongue, _ = model._build_snap_tongue_and_relief(kind)
        bb = tongue.rotate("Z", ang_deg).bounding_box()
        pad = 0.08
        bad = []
        for v in violations:
            pt = v["point"]
            in_xy = (
                bb.xmin - pad <= pt["x"] <= bb.xmax + pad
                and bb.ymin - pad <= pt["y"] <= bb.ymax + pad
            )
            # Exempt ONLY the intentional 0.40 mm 2-layer beam floor and >= 0.44 mm barb pin
            is_beam_floor = in_xy and pt["z"] <= 0.45 and v["kind"] == "floor"
            is_barb_pin = in_xy and v["kind"] == "pin" and v["thickness_mm"] >= 0.44
            if not (is_beam_floor or is_barb_pin):
                bad.append(v)
        return bad

    for role_name, tile_solid in m35._tile_roles.items():
        wrapped = tile_solid.to_build123d().wrapped
        oh = check_overhangs(wrapped)
        br = check_bridges(wrapped)
        assert oh["ok"] is True and oh["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-4)
        assert br["ok"] is True and br["failed_count"] == 0
        c3 = check_wall_thickness(wrapped, max_reported=500)
        assert len(c3["violations"]) == c3["fail_count"]
        if role_name not in edge_map:
            assert c3["ok"] is True, (
                f"35 mm role {role_name!r} failed C3 under {profile_name!r}: {c3['min_by_kind']}"
            )
        else:
            outside = _non_beam_violations(m35, c3["violations"], role_name)
            assert outside == [], (
                f"35 mm role {role_name!r} has non-beam C3 violations under "
                f"{profile_name!r}: {outside[:5]}"
            )

    # 2. Compact 32 mm preset: 0 overhangs, 0 failed bridges, 7 of 8 roles pass C3 outright,
    #    and H1 lower catch-bar eave stays >= 0.73 mm (0.739 mm under tpu_95a, 0.886 mm under fdm_standard).
    for role_name, tile_solid in m32._tile_roles.items():
        wrapped = tile_solid.to_build123d().wrapped
        oh = check_overhangs(wrapped)
        br = check_bridges(wrapped)
        assert oh["ok"] is True and oh["non_bridge_area_mm2"] == pytest.approx(0.0, abs=1e-4)
        assert br["ok"] is True and br["failed_count"] == 0
        c3 = check_wall_thickness(wrapped, max_reported=500)
        assert len(c3["violations"]) == c3["fail_count"]
        if role_name not in edge_map:
            assert c3["ok"] is True, (
                f"32 mm role {role_name!r} failed C3 under {profile_name!r}: {c3['min_by_kind']}"
            )
        elif role_name == "H2":
            assert _non_beam_violations(m32, c3["violations"], role_name) == []
        else:
            h1_outside = _non_beam_violations(m32, c3["violations"], "H1")
            assert len(h1_outside) > 0
            assert min(v["thickness_mm"] for v in h1_outside) >= 0.73

    # Positive control: shifting the 35 mm H1 snap socket outward by 0.35 mm thins the catch bar
    # below 0.90 mm, and our uncapped exemption filter must catch it.
    if profile_name == "petg":
        thinned_cutter = m35._build_snap_socket_cutter("hh").translate((0.35, 0.0, 0.0))
        thinned_h1 = m35._tile_roles["H1"].cut(thinned_cutter.rotate("Z", 210.0))
        c3_thin = check_wall_thickness(thinned_h1.to_build123d().wrapped, max_reported=500)
        assert len(c3_thin["violations"]) == c3_thin["fail_count"]
        assert len(_non_beam_violations(m35, c3_thin["violations"], "H1")) > 0


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "tpu_95a"])
def test_individual_tile_roles_pass_c3_wall_and_floor_checks(profile_name: str) -> None:
    """Every keyed tile and funneled socket passes DfAM C3 (>= 0.90 mm wall, >= 0.80 mm floor)."""
    model = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        seam_fixers="keyed",
        profile=profile_name,
    )
    for role_name, tile_solid in model._tile_roles.items():
        c3 = check_wall_thickness(tile_solid.to_build123d().wrapped)
        assert c3["ok"] is True, (
            f"Tile role {role_name!r} failed C3 under {profile_name!r}: {c3['min_by_kind']}"
        )


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg", "tpu_95a"])
def test_snap_lock_positive_retention_and_jam_free_closing_motions(profile_name: str) -> None:
    """Every snap seam type and every equator snap engages positively across all profiles."""
    bd = require_build123d("test_foldable_foosball")
    model = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        seam_fixers="snap",
        profile=profile_name,
    )

    # 1. Real uniform fold across full contact range (0.56..0.96): assert snap engagement on
    #    H1->H1 while keyed P2->H2 and both diagonal keyed seams stay strictly 0.0000 mm^3.
    h1h1_peak = 0.0
    for frac in (0.56, 0.64, 0.70, 0.74, 0.78, 0.84, 0.90, 0.96):
        tiles = _fold_flat_half_via_hinges(model, frac)
        h1h1_peak = max(h1h1_peak, tiles[1].intersect(tiles[4]).volume)
        ov_p2h2_key = tiles[2].intersect(tiles[3]).volume
        ov_diag_h1p2 = tiles[1].intersect(tiles[2 + 3 * 4]).volume
        ov_diag_p2h2 = tiles[2].intersect(tiles[3 + 3 * 1]).volume
        assert ov_p2h2_key == pytest.approx(0.0, abs=1e-4), (
            f"Keyed P2-H2 collision ({ov_p2h2_key:.5f} mm^3) at frac={frac} under {profile_name}"
        )
        assert ov_diag_h1p2 == pytest.approx(0.0, abs=1e-4), (
            f"Diagonal H1-P2 collision ({ov_diag_h1p2:.5f} mm^3) at frac={frac} under {profile_name}"
        )
        assert ov_diag_p2h2 == pytest.approx(0.0, abs=1e-4), (
            f"Diagonal P2-H2 collision ({ov_diag_p2h2:.5f} mm^3) at frac={frac} under {profile_name}"
        )
    assert 0.003 < h1h1_peak < 0.025, (
        f"Expected bounded H1->H1 snap peak (0.003-0.025 mm^3), got {h1h1_peak:.5f}"
    )
    ov_100, _ = _max_self_pair_interference(_fold_flat_half_via_hinges(model, 1.00))
    assert ov_100 == pytest.approx(0.0, abs=1e-4)

    folded = _cached_folded_solids(model)
    north, south = folded[:16], folded[16:]

    # 2. Straight axial press / pull-out retention along Z: free at 1.60 mm, positive barb
    #    engagement on EVERY ONE of the 4 N[H2]->S[P2] equator snaps, 0.0000 on all 5
    #    S[H2]->N[P2] keyed equator seams, and 0.0000 seated.
    assert _max_cross_pair_interference(
        [s.translate((0.0, 0.0, 1.60)) for s in north], south
    ) == pytest.approx(0.0, abs=1e-4)
    eq_snap_peaks: list[float] = []
    eq_key_peaks: list[float] = []
    for ni, a in enumerate(north):
        for si, b in enumerate(south):
            if a.to_build123d().distance_to(b.to_build123d()) >= 0.05:
                continue
            if ni in (6, 9, 12, 15) and si in (2, 5, 8, 11, 14):
                pair_peak = max(
                    a.translate((0.0, 0.0, dz)).intersect(b).volume
                    for dz in (0.65, 0.50, 0.35, 0.20, 0.10)
                )
                eq_snap_peaks.append(pair_peak)
            elif si in (3, 6, 9, 12, 15) and ni in (2, 5, 8, 11, 14):
                pair_peak = max(
                    a.translate((0.0, 0.0, dz)).intersect(b).volume
                    for dz in (0.65, 0.50, 0.35, 0.20, 0.10)
                )
                eq_key_peaks.append(pair_peak)
    assert len(eq_snap_peaks) == 4, f"Expected 4 one_piece equator snap seams, got {len(eq_snap_peaks)}"
    assert len(eq_key_peaks) == 5, f"Expected 5 one_piece equator keyed seams, got {len(eq_key_peaks)}"
    assert min(eq_snap_peaks) > 0.004 and max(eq_snap_peaks) < 0.025, (
        f"Expected every one_piece equator snap in (0.004, 0.025) mm^3, got "
        f"min={min(eq_snap_peaks):.5f}, max={max(eq_snap_peaks):.5f}"
    )
    assert max(eq_key_peaks) == pytest.approx(0.0, abs=1e-4)
    assert _max_cross_pair_interference(north, south) == pytest.approx(0.0, abs=1e-4)

    # Also verify pair/single_half carries all 10 axial equator snap-locks (once on petg)
    if profile_name == "petg":
        pair_m = _cached_foosball(
            ball_diameter=32.0,
            wall_thickness=3.0,
            layout="single_half",
            seam_fixers="snap",
            profile=profile_name,
        )
        p_folded = _cached_folded_solids(pair_m)
        p_north, p_south = p_folded[:16], p_folded[16:]
        pair_eq_peaks = [
            max(
                a.translate((0.0, 0.0, dz)).intersect(b).volume
                for dz in (0.65, 0.50, 0.35, 0.20, 0.10)
            )
            for ni, a in enumerate(p_north)
            for si, b in enumerate(p_south)
            if (
                (ni in (3, 6, 9, 12, 15) and si in (2, 5, 8, 11, 14))
                or (si in (3, 6, 9, 12, 15) and ni in (2, 5, 8, 11, 14))
            )
            and a.to_build123d().distance_to(b.to_build123d()) < 0.05
        ]
        assert len(pair_eq_peaks) == 10
        assert min(pair_eq_peaks) > 0.004 and max(pair_eq_peaks) < 0.025
        assert _max_cross_pair_interference(p_north, p_south) == pytest.approx(0.0, abs=1e-4)

    # 3. Real 31st-hinge clamshell swing: free at 16 deg, ALL 5 S[H2]->N[P2] keyed seams stay
    #    < 0.01 mm^3 (jam-free, same strict bound as keyed mode), and ALL 4 N[H2]->S[P2] snap
    #    seams clear via pure downward cantilever flex within SC3 strain limits (SF 1.5).
    h = model.wall_thickness
    a_bed_6 = model.hex_apothem - h * _TAN_ALPHA_6
    half_tiles, half_hinges = model._tile_placements_2d()
    half_ts, _, _ = model._half_specs("H2")
    z_shift = -(h - model.pent_face_dist)
    _, nh2x, nh2y, _ = half_tiles[3]
    ang_n = math.radians(-54.0)
    mx = nh2x + model.hex_apothem * math.cos(ang_n)
    my = nh2y + model.hex_apothem * math.sin(ang_n)
    tx, ty = -math.sin(ang_n), math.cos(ang_n)
    theta_hp = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
    theta_hh = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))

    def _h_ax(idx: int):
        x, y, a = half_hinges[idx]
        ar = math.radians(a)
        return bd.Axis((x, y, h), (-math.sin(ar), math.cos(ar), 0.0))

    e31 = (
        bd.Edge.make_line((mx, my, h), (mx + tx, my + ty, h))
        .rotate(_h_ax(2), theta_hh)
        .rotate(_h_ax(0), theta_hp)
        .translate((0.0, 0.0, z_shift))
    )
    p0, p1 = e31.position_at(0.0), e31.position_at(1.0)
    ax31 = bd.Axis(p0, p1 - p0)
    s0_pos = south[0].to_build123d().rotate(ax31, 10.0).center()
    s0_neg = south[0].to_build123d().rotate(ax31, -10.0).center()
    n0 = north[0].center_of_mass
    d_pos = (s0_pos.X - n0[0]) ** 2 + (s0_pos.Y - n0[1]) ** 2 + (s0_pos.Z - n0[2]) ** 2
    d_neg = (s0_neg.X - n0[0]) ** 2 + (s0_neg.Y - n0[1]) ** 2 + (s0_neg.Z - n0[2]) ** 2
    sign = 1.0 if d_pos > d_neg else -1.0

    s_16 = [Solid.from_native(s.to_build123d().rotate(ax31, sign * 16.0)) for s in south]
    assert _max_cross_pair_interference(north, s_16) == pytest.approx(0.0, abs=1e-4)

    # All 5 S[H2]->N[P2] keyed equator seams must stay < 0.01 mm^3 across the full swing
    key_swing_max = 0.0
    for si in (3, 6, 9, 12, 15):
        ni = next(
            i
            for i in (2, 5, 8, 11, 14)
            if north[i].to_build123d().distance_to(south[si].to_build123d()) < 0.05
        )
        for deg in (12.0, 8.0, 6.0, 4.0, 2.0, 1.0):
            s_rot = Solid.from_native(south[si].to_build123d().rotate(ax31, sign * deg))
            key_swing_max = max(key_swing_max, north[ni].intersect(s_rot).volume)
    assert key_swing_max < 0.01, (
        f"Keyed equator clamshell swing collision ({key_swing_max:.5f} mm^3) under {profile_name}"
    )

    # All 4 N[H2]->S[P2] snap seams must engage positively AND clear by pure downward flex
    sd_eq = model._snap_dims("eq")
    t_eq, _ = model._build_snap_tongue_and_relief("eq")
    L_eq = sd_eq["recess"] + sd_eq["x_catch_top"]
    ax_r_eq = bd.Axis((a_bed_6 - sd_eq["recess"], 0.0, sd_eq["t_beam"] / 2.0), (0.0, 1.0, 0.0))
    swing_worst_y = 0.0
    for ni in (6, 9, 12, 15):
        si = next(
            i
            for i in (2, 5, 8, 11, 14)
            if north[ni].to_build123d().distance_to(south[i].to_build123d()) < 0.05
        )
        s_idx = (ni // 3) - 1
        _, xh, yh, rh, _ = half_ts[ni]
        pair_peak = 0.0
        for deg in (10.0, 6.0, 4.0, 3.0, 2.0, 1.0):
            s_rot = Solid.from_native(south[si].to_build123d().rotate(ax31, sign * deg))

            def _nf(ym: float):
                tb = t_eq.to_build123d()
                if ym > 0.0:
                    tb = tb.rotate(ax_r_eq, math.degrees(math.atan2(ym, L_eq)))
                return (
                    tb.rotate(bd.Axis.Z, 330.0)
                    .rotate(bd.Axis.Z, rh)
                    .moved(bd.Location((xh, yh, 0.0)))
                    .rotate(_h_ax(3 * s_idx + 2), theta_hh)
                    .rotate(_h_ax(3 * s_idx), theta_hp)
                    .moved(bd.Location((0.0, 0.0, z_shift)))
                )

            ov0 = Solid.from_native(_nf(0.0)).intersect(s_rot).volume
            pair_peak = max(pair_peak, ov0)
            if ov0 <= 1e-4:
                continue
            y_clear = None
            for step in range(1, 20):
                ym = step * 0.02
                if Solid.from_native(_nf(ym)).intersect(s_rot).volume < 1e-4:
                    y_clear = ym
                    break
            assert y_clear is not None, (
                f"Equator snap N[{ni}]->S[{si}] jammed on clamshell swing at {deg} deg "
                f"under {profile_name}"
            )
            swing_worst_y = max(swing_worst_y, y_clear)
        assert 0.004 < pair_peak < 0.025, (
            f"Expected bounded clamshell snap peak (0.004-0.025 mm^3) on N[{ni}]->S[{si}], "
            f"got {pair_peak:.5f}"
        )
    sc3_swing = check_cantilever_strain(
        length_mm=L_eq,
        thickness_mm=sd_eq["t_beam"],
        deflection_mm=swing_worst_y,
        width_mm=sd_eq["w_beam"],
        E_xy=2100.0,
        eps_allow=0.04,
        safety_factor=1.5,
    )
    assert swing_worst_y <= 0.24 and (swing_worst_y / L_eq) < 0.10
    assert sc3_swing["ok"] is True and sc3_swing["eps_max"] <= 0.020


@pytest.mark.parametrize(
    "ball_d,wall_t,profile_name",
    [
        (35.0, 3.2, "fdm_standard"),
        (35.0, 3.2, "petg"),
        (32.0, 3.0, "fdm_standard"),
        (32.0, 3.0, "petg"),
        (32.0, 3.0, "tpu_95a"),
        (26.0, 3.0, "petg"),
    ],
)
def test_snap_cantilever_deflection_short_finger_fit_and_sc3_strain_limits(
    ball_d: float, wall_t: float, profile_name: str
) -> None:
    """Measure full-range real-path deflection, SC3 strain, and 0.8*slip.radial short-finger fit."""
    bd = require_build123d("test_foldable_foosball")
    model = _cached_foosball(
        ball_diameter=ball_d,
        wall_thickness=wall_t,
        layout="one_piece",
        seam_fixers="snap",
        profile=profile_name,
    )
    h = model.wall_thickness
    slip_r = model.profile.slip.radial
    a_bed_6 = model.hex_apothem - h * _TAN_ALPHA_6
    _, hinges_spec = model._tile_placements_2d()
    half_ts, _, _ = model._half_specs("H2")
    theta_hp = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
    theta_hh = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))

    def _h_ax(idx: int):
        mx, my, ang = hinges_spec[idx]
        ar = math.radians(ang)
        return bd.Axis((mx, my, h), (-math.sin(ar), math.cos(ar), 0.0))

    # 1. H1->H1 on the REAL 16-tile hinge-driven fold path + shortened-finger seated check
    sd_hh = model._snap_dims("hh")
    t_hh, _ = model._build_snap_tongue_and_relief("hh")
    L_hh = sd_hh["recess"] + sd_hh["x_catch_top"]
    ax_r_hh = bd.Axis((a_bed_6 - sd_hh["recess"], 0.0, sd_hh["t_beam"] / 2.0), (0.0, 1.0, 0.0))
    _, x1, y1, r1, _ = half_ts[1]
    _, x4, y4, r4, _ = half_ts[4]

    h1_b_seated = (
        model._tile_roles["H1"]
        .to_build123d()
        .rotate(bd.Axis.Z, r4)
        .moved(bd.Location((x4, y4, 0.0)))
        .rotate(_h_ax(3), theta_hp)
    )
    t_hh_short = (
        t_hh.translate((-0.8 * slip_r, 0.0, 0.0))
        .to_build123d()
        .rotate(bd.Axis.Z, 90.0)
        .rotate(bd.Axis.Z, r1)
        .moved(bd.Location((x1, y1, 0.0)))
        .rotate(_h_ax(0), theta_hp)
    )
    assert Solid.from_native(t_hh_short).intersect(
        Solid.from_native(h1_b_seated)
    ).volume == pytest.approx(0.0, abs=1e-4)

    y_hh = 0.0
    for frac in (0.56, 0.60, 0.64, 0.68, 0.72, 0.76, 0.80, 0.84, 0.88, 0.92, 0.96):
        h1_b = (
            model._tile_roles["H1"]
            .to_build123d()
            .rotate(bd.Axis.Z, r4)
            .moved(bd.Location((x4, y4, 0.0)))
            .rotate(_h_ax(3), frac * theta_hp)
        )
        t_a0 = (
            t_hh.to_build123d()
            .rotate(bd.Axis.Z, 90.0)
            .rotate(bd.Axis.Z, r1)
            .moved(bd.Location((x1, y1, 0.0)))
            .rotate(_h_ax(0), frac * theta_hp)
        )
        if Solid.from_native(t_a0).intersect(Solid.from_native(h1_b)).volume <= 1e-4:
            continue
        y_clear = None
        for step in range(1, 20):
            ym = step * 0.02
            tb = t_hh.to_build123d().rotate(ax_r_hh, math.degrees(math.atan2(ym, L_hh)))
            ta = (
                tb.rotate(bd.Axis.Z, 90.0)
                .rotate(bd.Axis.Z, r1)
                .moved(bd.Location((x1, y1, 0.0)))
                .rotate(_h_ax(0), frac * theta_hp)
            )
            if Solid.from_native(ta).intersect(Solid.from_native(h1_b)).volume < 1e-4:
                y_clear = ym
                break
        assert y_clear is not None, f"H1->H1 finger failed to clear real fold at frac={frac}"
        y_hh = max(y_hh, y_clear)

    # 2. H2->P2 on the REAL ball-Z axial press path + shortened-finger seated check
    sd_eq = model._snap_dims("eq")
    t_eq, _ = model._build_snap_tongue_and_relief("eq")
    L_eq = sd_eq["recess"] + sd_eq["x_catch_top"]
    ax_r_eq = bd.Axis((a_bed_6 - sd_eq["recess"], 0.0, sd_eq["t_beam"] / 2.0), (0.0, 1.0, 0.0))
    folded = _cached_folded_solids(model)
    north, south = folded[:16], folded[16:]
    _, x6, y6, r6, _ = half_ts[6]
    z_shift = -(h - model.pent_face_dist)
    p2_s = next(
        s
        for i, s in enumerate(south)
        if i in (2, 5, 8, 11, 14) and north[6].to_build123d().distance_to(s.to_build123d()) < 0.05
    )

    t_eq_short = (
        t_eq.translate((-0.8 * slip_r, 0.0, 0.0))
        .to_build123d()
        .rotate(bd.Axis.Z, 330.0)
        .rotate(bd.Axis.Z, r6)
        .moved(bd.Location((x6, y6, 0.0)))
        .rotate(_h_ax(5), theta_hh)
        .rotate(_h_ax(3), theta_hp)
        .moved(bd.Location((0.0, 0.0, z_shift)))
    )
    assert Solid.from_native(t_eq_short).intersect(p2_s).volume == pytest.approx(0.0, abs=1e-4)

    y_eq = 0.0
    for dz in (0.15, 0.25, 0.35, 0.45, 0.55):
        if north[6].translate((0.0, 0.0, dz)).intersect(p2_s).volume <= 1e-4:
            continue
        y_clear = None
        for step in range(1, 20):
            ym = step * 0.02
            tb = t_eq.to_build123d().rotate(ax_r_eq, math.degrees(math.atan2(ym, L_eq)))
            te = (
                tb.rotate(bd.Axis.Z, 330.0)
                .rotate(bd.Axis.Z, r6)
                .moved(bd.Location((x6, y6, 0.0)))
                .rotate(_h_ax(5), theta_hh)
                .rotate(_h_ax(3), theta_hp)
                .moved(bd.Location((0.0, 0.0, z_shift + dz)))
            )
            if Solid.from_native(te).intersect(p2_s).volume < 1e-4:
                y_clear = ym
                break
        assert y_clear is not None, f"H2->P2 finger failed to clear axial press at dz={dz}"
        y_eq = max(y_eq, y_clear)

    assert 0.12 <= y_hh <= 0.24 and (y_hh / L_hh) < 0.10
    assert 0.12 <= y_eq <= 0.24 and (y_eq / L_eq) < 0.10
    sc3_hh = check_cantilever_strain(
        length_mm=L_hh,
        thickness_mm=sd_hh["t_beam"],
        deflection_mm=y_hh,
        width_mm=sd_hh["w_beam"],
        E_xy=2100.0,
        eps_allow=0.04,
        safety_factor=1.5,
    )
    sc3_eq = check_cantilever_strain(
        length_mm=L_eq,
        thickness_mm=sd_eq["t_beam"],
        deflection_mm=y_eq,
        width_mm=sd_eq["w_beam"],
        E_xy=2100.0,
        eps_allow=0.04,
        safety_factor=1.5,
    )
    assert sc3_hh["ok"] is True and sc3_hh["eps_max"] <= 0.0265
    assert sc3_eq["ok"] is True and sc3_eq["eps_max"] <= 0.0265


@pytest.mark.parametrize("profile_name", ["fdm_standard", "petg"])
def test_real_assembly_closing_motions_across_profiles(profile_name: str) -> None:
    """Real uniform fold (0.80-0.96), axial press, and 31st-hinge swing clear without jamming."""
    bd = require_build123d("test_foldable_foosball")
    model = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        seam_fixers="keyed",
        profile=profile_name,
    )

    # 1. Real uniform fold of 16-tile half across 0.80..0.96 (bounds BOTH volume & depth)
    for frac in (0.80, 0.86, 0.90, 0.92, 0.96):
        ov, depth = _max_self_pair_interference(_fold_flat_half_via_hinges(model, frac))
        assert ov < 0.005 and depth < 0.12, (
            f"Intra-half fold collision ({ov:.5f} mm^3, depth={depth:.3f} mm) at "
            f"frac={frac} under {profile_name}"
        )
    ov_100, _ = _max_self_pair_interference(_fold_flat_half_via_hinges(model, 1.00))
    assert ov_100 == pytest.approx(0.0, abs=1e-4)

    folded = _cached_folded_solids(model)
    north, south = folded[:16], folded[16:]

    # 2. Straight axial press of the two folded cups along Z (strictly collision-free)
    for dz in (2.0, 1.25, 1.0, 0.5, 0.2):
        ov = _max_cross_pair_interference([s.translate((0.0, 0.0, dz)) for s in north], south)
        assert ov == pytest.approx(0.0, abs=1e-4), (
            f"Axial press collision ({ov:.5f} mm^3) at Z={dz} mm under {profile_name}"
        )
    assert _max_cross_pair_interference(north, south) == pytest.approx(0.0, abs=1e-4)

    # 3. Real 31st-hinge clamshell swing around the North H2_0 <-> South P2_1 bridge axis
    h = model.wall_thickness
    half_tiles, half_hinges = model._tile_placements_2d()
    _, nh2x, nh2y, _ = half_tiles[3]
    ang_n = math.radians(-54.0)
    mx = nh2x + model.hex_apothem * math.cos(ang_n)
    my = nh2y + model.hex_apothem * math.sin(ang_n)
    tx, ty = -math.sin(ang_n), math.cos(ang_n)
    theta_hp = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
    theta_hh = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))

    def _h_ax(idx: int):
        x, y, a = half_hinges[idx]
        ar = math.radians(a)
        return bd.Axis((x, y, h), (-math.sin(ar), math.cos(ar), 0.0))

    e31 = (
        bd.Edge.make_line((mx, my, h), (mx + tx, my + ty, h))
        .rotate(_h_ax(2), theta_hh)
        .rotate(_h_ax(0), theta_hp)
        .translate((0.0, 0.0, -(h - model.pent_face_dist)))
    )
    p0, p1 = e31.position_at(0.0), e31.position_at(1.0)
    ax31 = bd.Axis(p0, p1 - p0)
    s0_pos = south[0].to_build123d().rotate(ax31, 10.0).center()
    s0_neg = south[0].to_build123d().rotate(ax31, -10.0).center()
    n0 = north[0].center_of_mass
    d_pos = (s0_pos.X - n0[0]) ** 2 + (s0_pos.Y - n0[1]) ** 2 + (s0_pos.Z - n0[2]) ** 2
    d_neg = (s0_neg.X - n0[0]) ** 2 + (s0_neg.Y - n0[1]) ** 2 + (s0_neg.Z - n0[2]) ** 2
    sign = 1.0 if d_pos > d_neg else -1.0

    for deg in (16.0, 12.0, 8.0, 4.0, 2.0):
        s_rot = [Solid.from_native(s.to_build123d().rotate(ax31, sign * deg)) for s in south]
        ov = _max_cross_pair_interference(north, s_rot)
        assert ov < 0.01, (
            f"Clamshell swing collision ({ov:.5f} mm^3) at {deg} deg under {profile_name}"
        )


def test_folded_32_tile_balance_exact_fixer_counts_and_per_seam_lock() -> None:
    """Full 32-tile ball verifies exact 49/50 active seam fixers, 0 seated overlap, & CoM."""
    model = _cached_foosball(
        ball_diameter=32.0, wall_thickness=3.0, layout="one_piece", profile="petg"
    )
    plain = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        seam_fixers="none",
        profile="petg",
    )
    folded = _cached_folded_solids(model)
    plain_folded = _cached_folded_solids(plain)
    assert len(folded) == 32

    total_vol = 0.0
    cx = cy = cz = 0.0
    for tile in folded:
        v = tile.volume
        tx, ty, tz = tile.center_of_mass
        total_vol += v
        cx += v * tx
        cy += v * ty
        cz += v * tz
    # Near-exact 0 CoM (tiny ~0.01 mm offset solely from omitting 1 bridge fixer on the 31st hinge)
    assert math.sqrt((cx / total_vol) ** 2 + (cy / total_vol) ** 2 + (cz / total_vol) ** 2) < 0.015

    # Strictly zero interference across all 90 touching tile pairs
    assert _pairwise_interference(folded) == pytest.approx(0.0, abs=1e-4)

    # Exact per-seam fixer verification: ALL 49 seam fixers (14 cantilever snap-locks + 35
    # alignment keys in one_piece) must individually penetrate their mating plain tile by > 0.50 mm^3
    # (removing even 1 fixer fails immediately).
    plain_bboxes = [p.bounding_box() for p in plain_folded]
    tongues_only = [f.cut(p) for f, p in zip(folded, plain_folded)]
    engaged_seams: list[tuple[int, int, float]] = []
    for i, t_solid in enumerate(tongues_only):
        if t_solid.volume < 1e-4:
            continue
        bt = t_solid.bounding_box()
        for j, (p_solid, bp) in enumerate(zip(plain_folded, plain_bboxes)):
            if i == j:
                continue
            if (
                bt.xmax < bp.xmin - 0.05
                or bp.xmax < bt.xmin - 0.05
                or bt.ymax < bp.ymin - 0.05
                or bp.ymax < bt.ymin - 0.05
                or bt.zmax < bp.zmin - 0.05
                or bp.zmax < bt.zmin - 0.05
            ):
                continue
            ov = t_solid.intersect(p_solid).volume
            if ov > 0.05:
                engaged_seams.append((i, j, ov))
    assert len(engaged_seams) == 49
    assert min(ov for _, _, ov in engaged_seams) > 0.50

    # Positive control: isolated equator tongues engage South P2 socket walls on a 4 deg twist
    north_eq_tongues = [tongues_only[3 + 3 * k] for k in range(1, 5)]  # 4 non-bridge North H2s
    south_p2s = [folded[16 + 2 + 3 * k] for k in range(5)]
    assert _max_cross_pair_interference(north_eq_tongues, south_p2s) == pytest.approx(0.0, abs=1e-4)
    twisted_south_p2s = [sp.rotate("Z", 4.0) for sp in south_p2s]
    twist_engagement = sum(
        t.intersect(sp).volume for t in north_eq_tongues for sp in twisted_south_p2s
    )
    assert twist_engagement > 0.30

    # Positive control: rotating South hemisphere 36 deg misaligns zigzag equator (> 100 mm^3)
    north_tiles = folded[:16]
    north_bboxes = [nt.bounding_box() for nt in north_tiles]
    south_rot_36 = [s.rotate("Z", 36.0) for s in folded[16:]]
    south_rot_bboxes = [st.bounding_box() for st in south_rot_36]
    misaligned = sum(
        nt.intersect(st).volume
        for nt, bn in zip(north_tiles, north_bboxes)
        for st, bs in zip(south_rot_36, south_rot_bboxes)
        if not (
            bn.xmax < bs.xmin - 0.05
            or bs.xmax < bn.xmin - 0.05
            or bn.ymax < bs.ymin - 0.05
            or bs.ymax < bn.ymin - 0.05
            or bn.zmax < bs.zmin - 0.05
            or bs.zmax < bn.zmin - 0.05
        )
    )
    assert misaligned > 100.0

    # Identical-half layout ('single_half' x 2): exact 50 engaged alignment keys & (0, 0, 0) CoM
    half_model = _cached_foosball(
        ball_diameter=32.0, wall_thickness=3.0, layout="single_half", profile="petg"
    )
    half_folded = _cached_folded_solids(half_model)
    assert _pairwise_interference(half_folded) == pytest.approx(0.0, abs=1e-4)
    hv = sum(t.volume for t in half_folded)
    assert abs(sum(t.volume * t.center_of_mass[0] for t in half_folded) / hv) < 1e-4
    assert abs(sum(t.volume * t.center_of_mass[1] for t in half_folded) / hv) < 1e-4
    assert abs(sum(t.volume * t.center_of_mass[2] for t in half_folded) / hv) < 1e-4
    half_tongues = [f.cut(p) for f, p in zip(half_folded, plain_folded)]
    half_engaged = 0
    for i, t_s in enumerate(half_tongues):
        if t_s.volume < 1e-4:
            continue
        bt = t_s.bounding_box()
        for j, (p_s, bp) in enumerate(zip(plain_folded, plain_bboxes)):
            if i == j:
                continue
            if (
                bt.xmax < bp.xmin - 0.05
                or bp.xmax < bt.xmin - 0.05
                or bt.ymax < bp.ymin - 0.05
                or bp.ymax < bt.ymin - 0.05
                or bt.zmax < bp.zmin - 0.05
                or bp.zmax < bt.zmin - 0.05
            ):
                continue
            if t_s.intersect(p_s).volume > 0.50:
                half_engaged += 1
    assert half_engaged == 50


def test_positional_constructor_backward_compatibility() -> None:
    """Legacy 6-arg positional signature stays backward-compatible."""
    model = FoldableFoosball(35.0, 5.0, "single_half", 0.4, 0.8, "petg")
    assert model.ball_diameter == 35.0
    assert model.hinge_thickness == 0.4
    assert model.seam_gap == 0.8
    assert model.profile.name == "petg"
    assert model.printer_mode == "single_head"
    assert model.seam_fixers == "snap"
    assert model.solid.solid_count == 1


def test_multi_head_and_single_head_assembly_protocol(tmp_path) -> None:
    """Multi-head mode splits 3 zero-overlap dovetail bodies; single-head stays monolithic."""
    single_one = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        printer_mode="single_head",
        profile="petg",
    )
    assert isinstance(single_one, AssemblyProtocol)
    assert [p[1] for p in single_one.assembly_pieces()] == ["Foosball Net"]

    single_half = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="single_half",
        printer_mode="single_head",
        profile="petg",
    )
    assert [p[1] for p in single_half.assembly_pieces()] == ["Foosball Half"]

    single_pair = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="pair",
        printer_mode="single_head",
        profile="petg",
    )
    assert [p[1] for p in single_pair.assembly_pieces()] == [
        "Foosball Half 1",
        "Foosball Half 2",
    ]

    multi = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="one_piece",
        printer_mode="multi_head",
        profile="petg",
    )
    assert isinstance(multi, AssemblyProtocol)
    pieces = multi.assembly_pieces()
    assert [p[1] for p in pieces] == ["Pentagons", "Hexagons", "Living Hinges"]

    pent_g, hex_g, hinge_g = [p[0] for p in pieces]
    assert pent_g.solid_count == 12
    assert hex_g.solid_count == 20
    assert hinge_g.solid_count == 31

    assert pent_g.intersect(hex_g).volume == pytest.approx(0.0, abs=1e-4)
    assert pent_g.intersect(hinge_g).volume == pytest.approx(0.0, abs=1e-4)
    assert hex_g.intersect(hinge_g).volume == pytest.approx(0.0, abs=1e-4)
    assert (pent_g.volume + hex_g.volume + hinge_g.volume) == pytest.approx(
        multi.solid.volume, abs=1e-2
    )

    # Positive control: pulling a single P0-attached hinge straight out engages the bowtie tail
    p0_cut = pent_g.solids()[0]
    hinge0 = hinge_g.solids()[0]
    _, hinges_spec, _ = multi._one_piece_placements_2d()
    h0_ang = math.radians(hinges_spec[0][2])
    pull_vec = (0.35 * math.cos(h0_ang), 0.35 * math.sin(h0_ang), 0.0)
    assert p0_cut.intersect(hinge0).volume == pytest.approx(0.0, abs=1e-4)
    assert p0_cut.intersect(hinge0.translate(pull_vec)).volume > 0.04

    # Smallest legal multi-head corner (26 mm ball, 3.4 mm wall, 1.4 mm seam): >= 0.90 mm web
    tight_multi = _cached_foosball(
        ball_diameter=26.0,
        wall_thickness=3.4,
        seam_gap=1.4,
        hinge_thickness=0.4,
        layout="single_half",
        printer_mode="multi_head",
        profile="petg",
    )
    t_pent, t_hex, t_hinge = [p[0] for p in tight_multi.assembly_pieces()]
    assert t_hinge.solid_count == 15
    assert t_pent.intersect(t_hinge).volume == pytest.approx(0.0, abs=1e-4)
    assert t_hex.intersect(t_hinge).volume == pytest.approx(0.0, abs=1e-4)
    hinge_solids = [s.to_build123d() for s in t_hinge.solids()]
    min_hinge_web = min(
        hinge_solids[i].distance_to(hinge_solids[j])
        for i in range(len(hinge_solids))
        for j in range(i + 1, len(hinge_solids))
    )
    assert min_hinge_web >= 0.90 - 1e-3

    # Pair layout keeps 3 extruder groups (12 pentagons, 20 hexagons, 30 hinges)
    multi_pair = _cached_foosball(
        ball_diameter=32.0,
        wall_thickness=3.0,
        layout="pair",
        printer_mode="multi_head",
        profile="petg",
    )
    pair_pieces = multi_pair.assembly_pieces()
    assert [p[1] for p in pair_pieces] == ["Pentagons", "Hexagons", "Living Hinges"]
    assert [p[0].solid_count for p in pair_pieces] == [12, 20, 30]

    # Multi-head 3MF export round-trips per-body intent (including TPU hinge override)
    out_3mf = tmp_path / "foosball_32mm_multi.3mf"
    multi.to_assembly().export_3mf(out_3mf, intent=multi.manufacturing_intent())
    extracted = extract_intent_from_3mf(out_3mf)
    assert extracted is not None
    assert [b.id for b in extracted.part.bodies] == [
        "pentagons",
        "hexagons",
        "living_hinges",
    ]
    assert extracted.part.bodies[2].material_override is not None
    assert extracted.part.bodies[2].material_override.recommended[0].family == "TPU"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ball_diameter": 26.0, "wall_thickness": 3.4, "seam_gap": 1.4, "hinge_thickness": 0.4},
        {"ball_diameter": 50.0, "wall_thickness": 8.0, "seam_gap": 1.2, "hinge_thickness": 0.6},
        {"ball_diameter": 35.0, "wall_thickness": 3.0, "seam_gap": 0.5, "hinge_thickness": 0.2},
    ],
)
def test_legal_parameter_corners_build_monolithic(kwargs: dict) -> None:
    model = _cached_foosball(**kwargs, layout="one_piece", profile="petg")
    assert model.solid.solid_count == 1
    assert model.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)

    # Exact analytical volume conservation on plain single_half (16 disjoint tiles + 15 bridges)
    plain = _cached_foosball(**kwargs, layout="single_half", seam_fixers="none", profile="petg")
    tile_sum = (
        6.0 * plain._tile_roles["P0"].volume + 10.0 * plain._tile_roles["H1"].volume
    )
    hinge_bridge_vol = 15.0 * plain.seam_gap * plain.hinge_thickness * (0.65 * plain.edge_length)
    assert plain.solid.volume == pytest.approx(tile_sum + hinge_bridge_vol, abs=1e-2)


def test_invalid_inputs_and_coupled_invariants_raise() -> None:
    with pytest.raises(ParamValidationError):
        FoldableFoosball(ball_diameter=15.0)
    with pytest.raises(ParamValidationError):
        FoldableFoosball(ball_diameter=float("nan"))
    with pytest.raises(ParamValidationError):
        FoldableFoosball(layout="invalid")  # type: ignore[arg-type]
    with pytest.raises(ParamValidationError):
        FoldableFoosball(printer_mode="invalid")  # type: ignore[arg-type]
    with pytest.raises(ParamValidationError):
        FoldableFoosball(seam_fixers="invalid")  # type: ignore[arg-type]

    # Coupled invariant: wall too thick for small 26 mm ball (collapses pentagon bed pad)
    with pytest.raises(ParamValidationError, match="bed apothem"):
        FoldableFoosball(ball_diameter=26.0, wall_thickness=7.5, profile="petg")

    # Coupled invariant: wide seam_gap + thin wall leaves < 1 mm bevel contact height
    with pytest.raises(ParamValidationError, match="bevel mating height"):
        FoldableFoosball(ball_diameter=35.0, wall_thickness=3.0, seam_gap=1.4, profile="petg")

    # Coupled invariant: hinge thicker than vertical seam wall above hex bevel knee
    with pytest.raises(ParamValidationError, match="hinge_thickness"):
        FoldableFoosball(
            ball_diameter=35.0,
            wall_thickness=5.0,
            seam_gap=0.5,
            hinge_thickness=0.8,
            profile="petg",
        )

    # Coupled invariant: excessive single-fold bending strain (0.8 mm hinge / 0.8 mm gap ~= 36%)
    with pytest.raises(ParamValidationError, match="bending strain"):
        FoldableFoosball(
            ball_diameter=35.0,
            wall_thickness=5.0,
            seam_gap=0.8,
            hinge_thickness=0.8,
            profile="petg",
        )
