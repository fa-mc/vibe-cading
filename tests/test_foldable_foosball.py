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
from vibe_cading.tools.dfam_check import check_wall_thickness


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
    assert model.seam_fixers == "keyed"

    solid = model.solid
    assert solid.solid_count == 1
    bb = solid.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(model.wall_thickness + model.hex_dome_height, abs=1e-4)
    assert model.estimated_mass_grams() == pytest.approx(15.07, rel=0.02)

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
    assert spec.meta.version == "2.0.0"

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
    "ball_d,wall_t,seam_gap,prof",
    [
        (32.0, 3.0, 0.8, "petg"),
        (26.0, 3.4, 1.4, "tpu_95a"),
    ],
)
def test_flat_net_32_tile_separation_with_keyed_fixers(
    ball_d: float, wall_t: float, seam_gap: float, prof: str
) -> None:
    """Every pair of unfused tiles in the 32-face one_piece net clears by >= seam_gap."""
    model = _cached_foosball(
        ball_diameter=ball_d,
        wall_thickness=wall_t,
        seam_gap=seam_gap,
        layout="one_piece",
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
    """Full 32-tile ball verifies exact 49/50 active alignment keys, 0 seated overlap, & CoM."""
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
    # Near-exact 0 CoM (tiny offset solely from omitting 1 bridge fixer on the 31st hinge)
    assert math.sqrt((cx / total_vol) ** 2 + (cy / total_vol) ** 2 + (cz / total_vol) ** 2) < 0.01

    # Strictly zero interference across all 90 touching tile pairs
    assert _pairwise_interference(folded) == pytest.approx(0.0, abs=1e-4)

    # Exact per-seam fixer verification: ALL 49 alignment tongues must individually penetrate
    # their mating plain tile by > 0.50 mm^3 (removing even 1 tongue fails immediately).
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
    assert model.seam_fixers == "keyed"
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
