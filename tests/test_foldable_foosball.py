# SPDX-License-Identifier: Apache-2.0

"""Unit, flat-net clearance, hinge-fold kinematics, and UX tests for FoldableFoosball."""

from __future__ import annotations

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


def _place_unfused_flat_tiles(model: FoldableFoosball) -> list[Solid]:
    """Place the 16 individual tiles using the generator's exact 2D net coordinates."""
    pent_master = model._build_master_tile(5)
    hex_master = model._build_master_tile(6)
    p2_tile = model._p2_tile if model._p2_tile is not None else pent_master
    h2_tile = model._h2_tile if model._h2_tile is not None else hex_master
    tiles_spec, _ = model._tile_placements_2d()
    placed: list[Solid] = []
    for idx, (_, cx, cy, rot_deg) in enumerate(tiles_spec):
        if idx == 0:
            master = pent_master
        else:
            sub = (idx - 1) % 3
            master = hex_master if sub == 0 else (p2_tile if sub == 1 else h2_tile)
        placed.append(master.rotate("Z", rot_deg).translate((cx, cy, 0.0)))
    return placed


def _fold_flat_net_via_hinges(model: FoldableFoosball, fraction: float) -> list[Solid]:
    """Fold the actual 16 flat-placed tiles around their ``hinges_spec`` axes at Z=H."""
    bd = require_build123d("test_foldable_foosball")
    flat_tiles = _place_unfused_flat_tiles(model)
    _, hinges_spec = model._tile_placements_2d()
    h = model.wall_thickness

    theta_hp_deg = math.degrees(math.atan(_TAN_ALPHA_5) + math.atan(_TAN_ALPHA_6))
    theta_hh_deg = math.degrees(2.0 * math.atan(_TAN_ALPHA_6))

    def _hinge_axis(idx: int):
        mx, my, ang_deg = hinges_spec[idx]
        ang = math.radians(ang_deg)
        # Tangent 90 deg CCW from outward radial normal folds child tile downward (-Z)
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


def _pairwise_interference(solids: list[Solid]) -> float:
    total = 0.0
    for i in range(len(solids)):
        bi = solids[i].bounding_box()
        for j in range(i + 1, len(solids)):
            bj = solids[j].bounding_box()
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


def test_default_35mm_single_half_topology_and_balance() -> None:
    model = FoldableFoosball(profile="petg")
    solid = model.solid
    assert solid.solid_count == 1

    bb = solid.bounding_box()
    assert bb.zmin == pytest.approx(0.0, abs=1e-4)
    assert bb.zmax == pytest.approx(model.wall_thickness + model.hex_dome_height, abs=1e-4)

    # Exact 5-fold rotational symmetry places 2D center of mass at (0, 0)
    com_x, com_y, com_z = solid.center_of_mass
    assert abs(com_x) < 1e-4
    assert abs(com_y) < 1e-4
    assert 0.0 < com_z < bb.zmax

    # Tight mass check against computed 35 mm PETG target (~19.86 g)
    assert model.estimated_mass_grams() == pytest.approx(19.86, rel=0.02)


def test_32mm_small_table_and_pair_layout() -> None:
    half = FoldableFoosball(ball_diameter=32.0, wall_thickness=4.8, profile="petg")
    pair = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
        layout="pair",
        profile="petg",
    )
    assert half.solid.solid_count == 1
    assert pair.solid.solid_count == 2
    assert pair.solid.volume == pytest.approx(2.0 * half.solid.volume, rel=1e-5)

    pbb = pair.solid.bounding_box()
    assert pbb.zmin == pytest.approx(0.0, abs=1e-4)
    # Pair is centered symmetrically along X around (0, 0)
    assert pbb.xmin == pytest.approx(-pbb.xmax, abs=1e-4)


def test_design_presets_masses_and_manufacturing_intent_protocols(tmp_path) -> None:
    model = FoldableFoosball(ball_diameter=32.0, wall_thickness=4.8, profile="petg")
    assert isinstance(model, DesignProtocol)
    assert isinstance(model, ManufacturingIntentProtocol)

    spec = get_design_spec(model)
    assert spec is not None
    assert spec.meta.slug == "foldable-foosball"

    intent = get_manufacturing_intent(model)
    assert intent is not None
    assert intent.slicing_hints.supports.policy == "none"
    assert intent.slicing_hints.layer_height_mm.min_mm == pytest.approx(0.08)
    assert intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.20)
    assert intent.orientation.adhesion_hint == "brim_outer"
    assert intent.structural.min_infill_pct == 100.0
    assert intent.structural.min_wall_loops == 6

    # Regional feature metadata: keep 0.20 mm across living hinges, use 0.10 mm fine
    # layers strictly above Z=wall_thickness on the spherical domes.
    by_id = {f.id: f for f in intent.features}
    assert {"living_hinge_zone", "spherical_domes"} <= set(by_id)

    hinge_feat = by_id["living_hinge_zone"]
    assert isinstance(hinge_feat.selector, BBoxSelector)
    assert hinge_feat.selector.min_mm[2] == pytest.approx(4.4, abs=1e-4)
    assert hinge_feat.selector.max_mm[2] == pytest.approx(4.8, abs=1e-4)
    hinge_rules = {c.rule: c for c in hinge_feat.constraints}
    assert hinge_rules["fine_layers"].strength == "forbid"

    dome_feat = by_id["spherical_domes"]
    assert isinstance(dome_feat.selector, BBoxSelector)
    assert dome_feat.selector.min_mm[2] == pytest.approx(4.8, abs=1e-4)
    assert dome_feat.selector.max_mm[2] == pytest.approx(
        model.solid.bounding_box().zmax, abs=1e-4
    )
    dome_rules = {c.rule: c for c in dome_feat.constraints}
    assert dome_rules["fine_layers"].strength == "prefer"
    assert dome_rules["fine_layers"].value == pytest.approx(0.10)

    # Round-trip embedded 3MF metadata to confirm slicer-facing payload carries fine_layers
    out_3mf = tmp_path / "foosball_32mm.3mf"
    model.solid.export_3mf(out_3mf, intent=intent)
    extracted = extract_intent_from_3mf(out_3mf)
    assert extracted is not None
    ext_by_id = {f.id: f for f in extracted.features}
    assert ext_by_id["spherical_domes"].constraints[0].rule == "fine_layers"
    assert ext_by_id["spherical_domes"].constraints[0].value == pytest.approx(0.10)

    # Every declared preset must build cleanly, land both hinge Z faces on the
    # 0.20 mm layer grid, and match its published PETG mass within 2%.
    layer_h = 0.20
    for preset in spec.presets:
        preset_model = FoldableFoosball(
            **preset.values_dict(),
            profile=preset.recommended_profile,
        )
        assert preset_model.solid.solid_count == 1

        hinge_hi = preset_model.wall_thickness
        hinge_lo = preset_model.wall_thickness - preset_model.hinge_thickness
        assert hinge_hi / layer_h == pytest.approx(round(hinge_hi / layer_h), abs=1e-6), (
            f"Preset {preset.id!r} hinge top Z={hinge_hi} off 0.20 mm layer grid"
        )
        assert hinge_lo / layer_h == pytest.approx(round(hinge_lo / layer_h), abs=1e-6), (
            f"Preset {preset.id!r} hinge bottom Z={hinge_lo} off 0.20 mm layer grid"
        )

        match = re.search(r"~([0-9]+(?:\.[0-9]+)?)\s*g", preset.description)
        assert match is not None, f"Preset {preset.id!r} missing mass figure in description"
        stated_g = float(match.group(1))
        assert preset_model.estimated_mass_grams() == pytest.approx(stated_g, rel=0.02)

    # Dynamic intent text reflects custom hinge_thickness & off-grid wall_thickness
    custom_intent = FoldableFoosball(
        ball_diameter=35.0,
        wall_thickness=5.5,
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


def test_flat_net_tile_separation_prevents_fusion_or_overlap() -> None:
    """Every pair of unfused flat-placed tiles must be separated by >= seam_gap."""
    model = FoldableFoosball(ball_diameter=32.0, wall_thickness=4.8, profile="petg")
    flat_tiles = _place_unfused_flat_tiles(model)
    assert len(flat_tiles) == 16

    native = [t.to_build123d() for t in flat_tiles]
    min_dist = float("inf")
    for i in range(len(native)):
        for j in range(i + 1, len(native)):
            d = native[i].distance_to(native[j])
            if d < min_dist:
                min_dist = d

    assert min_dist >= model.seam_gap - 1e-3, (
        f"Adjacent flat tiles too close ({min_dist:.4f} mm < seam_gap={model.seam_gap:.4f} mm)"
    )


def test_hinge_driven_fold_kinematics_concentric_sphere_and_overfold_control() -> None:
    """Fold the 16 bare 2D tiles around their hinges_spec axes (zero tile interference)."""
    bd = require_build123d("test_foldable_foosball")
    model = FoldableFoosball(ball_diameter=32.0, wall_thickness=4.8, profile="petg")

    # Sweep fold trajectory (25%, 60%, 90%, 100% folded) — zero interference at every station
    for frac in (0.25, 0.60, 0.90, 1.00):
        station_tiles = _fold_flat_net_via_hinges(model, frac)
        overlap = _pairwise_interference(station_tiles)
        assert overlap == pytest.approx(0.0, abs=1e-4), (
            f"Unexpected interference {overlap:.4f} mm^3 at fold fraction {frac}"
        )

    # At 100% folded, all 16 spherical caps must be concentric on the true sphere
    center_z = model.wall_thickness - model.pent_face_dist
    r_expected = model.ball_radius
    folded_100 = _fold_flat_net_via_hinges(model, 1.00)
    sphere_faces = 0
    for tile in folded_100:
        for face in tile.to_build123d().faces():
            if face.geom_type == bd.GeomType.SPHERE:
                sphere_faces += 1
                c = face.center()
                r_actual = math.sqrt(c.X**2 + c.Y**2 + (c.Z - center_z) ** 2)
                assert r_actual == pytest.approx(r_expected, abs=1e-3)
    assert sphere_faces == 16

    # Positive control: over-folding to 105% must produce strong solid interference
    overfolded = _fold_flat_net_via_hinges(model, 1.05)
    assert _pairwise_interference(overfolded) > 10.0


def test_folded_32_tile_full_ball_balance_and_equator_clearance() -> None:
    """Full 32-tile folded ball has exact (0, 0, 0) CoM and zero inter-half overlap."""
    model = FoldableFoosball(ball_diameter=32.0, wall_thickness=4.8, profile="petg")
    folded = model.folded_solids()
    assert len(folded) == 32

    total_vol = 0.0
    cx = cy = cz = 0.0
    north: list[Solid] = []
    south: list[Solid] = []
    for tile in folded:
        v = tile.volume
        tx, ty, tz = tile.center_of_mass
        total_vol += v
        cx += v * tx
        cy += v * ty
        cz += v * tz
        if tz > 0.0:
            north.append(tile)
        else:
            south.append(tile)
    assert len(north) == 16
    assert len(south) == 16
    assert abs(cx / total_vol) < 1e-4
    assert abs(cy / total_vol) < 1e-4
    assert abs(cz / total_vol) < 1e-4

    # Zero interference across all touching North-South equator pairs
    equator_overlap = 0.0
    for nt in north:
        bn = nt.bounding_box()
        for st in south:
            bs = st.bounding_box()
            if (
                bn.xmax < bs.xmin - 0.05
                or bs.xmax < bn.xmin - 0.05
                or bn.ymax < bs.ymin - 0.05
                or bs.ymax < bn.ymin - 0.05
                or bn.zmax < bs.zmin - 0.05
                or bs.zmax < bn.zmin - 0.05
            ):
                continue
            equator_overlap += nt.intersect(st).volume
    assert equator_overlap == pytest.approx(0.0, abs=1e-4)

    # Positive control: rotating Southern hemisphere by 36 deg misaligns the
    # zigzag equator and must produce heavy inter-half overlap (> 100 mm^3).
    rotated_south = [st.rotate("Z", 36.0) for st in south]
    misaligned_overlap = 0.0
    for nt in north:
        bn = nt.bounding_box()
        for st in rotated_south:
            bs = st.bounding_box()
            if (
                bn.xmax < bs.xmin - 0.05
                or bs.xmax < bn.xmin - 0.05
                or bn.ymax < bs.ymin - 0.05
                or bs.ymax < bn.ymin - 0.05
                or bn.zmax < bs.zmin - 0.05
                or bs.zmax < bn.zmin - 0.05
            ):
                continue
            misaligned_overlap += nt.intersect(st).volume
    assert misaligned_overlap > 100.0

    # Equator alignment pin engagement controls:
    # 1. Removing sockets from South causes North H2 lugs to penetrate South P2 (> 1.0 mm^3).
    plain_model = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
        equator_pins=False,
        profile="petg",
    )
    plain_north = plain_model.folded_solids()[:16]
    plain_south = plain_model.folded_solids()[16:]
    no_socket_overlap = sum(
        north[3 + 3 * k].intersect(st).volume for k in range(5) for st in plain_south
    )
    assert no_socket_overlap > 2.0

    # 2. Isolated lug-only engagement control: extract ONLY the protruding H2 lugs
    #    (excluding the H2 tile body) so the test proves the lugs themselves engage the
    #    socket sidewalls on a 4 deg twist while remaining strictly clear when seated.
    north_lugs = [north[3 + 3 * k].cut(plain_north[3 + 3 * k]) for k in range(5)]
    south_p2s = [south[2 + 3 * k] for k in range(5)]
    seated_lug_overlap = sum(
        lug.intersect(sp).volume for lug in north_lugs for sp in south_p2s
    )
    assert seated_lug_overlap == pytest.approx(0.0, abs=1e-4)

    twisted_south_p2s = [sp.rotate("Z", 4.0) for sp in south_p2s]
    lug_twist_overlap = sum(
        lug.intersect(sp).volume for lug in north_lugs for sp in twisted_south_p2s
    )
    assert lug_twist_overlap > 0.5

    # 3. Axial closing path sweep: closing the two halves along the polar Z axis from
    #    2.0 mm separation down to 0.0 mm seated must remain interference-free.
    for z_sep in (2.0, 1.0, 0.5, 0.2):
        lifted_north = [nt.translate((0.0, 0.0, z_sep)) for nt in north]
        path_overlap = sum(
            nt.intersect(st).volume
            for nt in lifted_north
            for st in south
            if not (
                nt.bounding_box().xmax < st.bounding_box().xmin - 0.05
                or st.bounding_box().xmax < nt.bounding_box().xmin - 0.05
                or nt.bounding_box().ymax < st.bounding_box().ymin - 0.05
                or st.bounding_box().ymax < nt.bounding_box().ymin - 0.05
                or nt.bounding_box().zmax < st.bounding_box().zmin - 0.05
                or st.bounding_box().zmax < nt.bounding_box().zmin - 0.05
            )
        )
        assert path_overlap == pytest.approx(0.0, abs=1e-4), (
            f"Interference {path_overlap:.4f} mm^3 at axial separation {z_sep} mm"
        )


@pytest.mark.parametrize(
    "profile_name,ball_d,wall_t",
    [
        ("fdm_standard", 35.0, 5.0),
        ("fdm_standard", 35.0, 3.0),
        ("resin_precise", 35.0, 3.0),
        ("cnc", 35.0, 5.0),
        ("cnc", 35.0, 3.0),
        ("petg", 35.0, 3.0),
        ("tpu_95a", 35.0, 3.0),
    ],
)
def test_equator_pins_honor_profile_slip_clearance_across_profiles(
    profile_name: str, ball_d: float, wall_t: float
) -> None:
    """Seated H2 lugs must clear P2 sockets by >= profile.slip.radial across tight profiles."""
    pinned = FoldableFoosball(
        ball_diameter=ball_d,
        wall_thickness=wall_t,
        profile=profile_name,
        equator_pins=True,
    )
    plain = FoldableFoosball(
        ball_diameter=ball_d,
        wall_thickness=wall_t,
        profile=profile_name,
        equator_pins=False,
    )
    folded_pin = pinned.folded_solids()
    north_h2 = folded_pin[3]
    south = folded_pin[16:]
    assert sum(north_h2.intersect(s).volume for s in south) == pytest.approx(0.0, abs=1e-4)

    lug_only = north_h2.cut(plain.folded_solids()[3])
    south_p2s = [south[2 + 3 * k] for k in range(5)]
    min_gap = min(
        lug_only.to_build123d().distance_to(sp.to_build123d()) for sp in south_p2s
    )
    assert min_gap >= pinned.profile.slip.radial - 1e-4


def test_positional_constructor_backward_compatibility() -> None:
    """Legacy 6-arg positional signature from 0.24.x stays backward-compatible."""
    model = FoldableFoosball(35.0, 5.0, "single_half", 0.4, 0.8, "petg")
    assert model.ball_diameter == 35.0
    assert model.hinge_thickness == 0.4
    assert model.seam_gap == 0.8
    assert model.profile.name == "petg"
    assert model.printer_mode == "single_head"
    assert model.equator_pins is True
    assert model.solid.solid_count == 1


def test_multi_head_and_single_head_assembly_protocol(tmp_path) -> None:
    """Multi-head mode splits 3 zero-overlap dovetail bodies; single-head stays monolithic."""
    single = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
        printer_mode="single_head",
        profile="petg",
    )
    assert isinstance(single, AssemblyProtocol)
    assert [p[1] for p in single.assembly_pieces()] == ["Foosball Half"]

    single_pair = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
        layout="pair",
        printer_mode="single_head",
        profile="petg",
    )
    assert [p[1] for p in single_pair.assembly_pieces()] == [
        "Foosball Half 1",
        "Foosball Half 2",
    ]

    multi = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
        printer_mode="multi_head",
        profile="petg",
    )
    assert isinstance(multi, AssemblyProtocol)
    pieces = multi.assembly_pieces()
    assert [p[1] for p in pieces] == ["Pentagons", "Hexagons", "Living Hinges"]

    pent_g, hex_g, hinge_g = [p[0] for p in pieces]
    assert pent_g.solid_count == 6
    assert hex_g.solid_count == 10
    assert hinge_g.solid_count == 15

    # Strictly zero overlap among all 3 bodies + exact volume conservation with fused solid
    assert pent_g.intersect(hex_g).volume == pytest.approx(0.0, abs=1e-4)
    assert pent_g.intersect(hinge_g).volume == pytest.approx(0.0, abs=1e-4)
    assert hex_g.intersect(hinge_g).volume == pytest.approx(0.0, abs=1e-4)
    assert (pent_g.volume + hex_g.volume + hinge_g.volume) == pytest.approx(
        multi.solid.volume, abs=1e-2
    )

    # Positive control: pull a single P0-attached hinge straight OUT of P0 along its own
    # outward normal (+0.35 mm). Straight hinges slide out freely (0.0 mm^3), whereas the
    # bowtie dovetail tail engages P0's undercut shoulders (> 0.04 mm^3) while seated == 0.
    p0_cut = pent_g.solids()[0]
    hinge0 = hinge_g.solids()[0]
    _, hinges_spec = multi._tile_placements_2d()
    h0_ang = math.radians(hinges_spec[0][2])
    pull_vec = (0.35 * math.cos(h0_ang), 0.35 * math.sin(h0_ang), 0.0)
    assert p0_cut.intersect(hinge0).volume == pytest.approx(0.0, abs=1e-4)
    assert p0_cut.intersect(hinge0.translate(pull_vec)).volume > 0.04

    # Smallest legal multi-head corner (26 mm ball, 1.4 mm seam): all 15 bowtie anchors
    # must stay strictly disjoint with >= 0.85 mm solid pentagon web between neighbors.
    tight_multi = FoldableFoosball(
        ball_diameter=26.0,
        wall_thickness=4.4,
        seam_gap=1.4,
        hinge_thickness=0.4,
        printer_mode="multi_head",
        profile="petg",
    )
    t_pent, t_hex, t_hinge = [p[0] for p in tight_multi.assembly_pieces()]
    assert t_hinge.solid_count == 15
    assert t_pent.intersect(t_hinge).volume == pytest.approx(0.0, abs=1e-4)
    assert t_hex.intersect(t_hinge).volume == pytest.approx(0.0, abs=1e-4)
    assert (t_pent.volume + t_hex.volume + t_hinge.volume) == pytest.approx(
        tight_multi.solid.volume, abs=1e-2
    )
    hinge_solids = [s.to_build123d() for s in t_hinge.solids()]
    min_hinge_web = min(
        hinge_solids[i].distance_to(hinge_solids[j])
        for i in range(len(hinge_solids))
        for j in range(i + 1, len(hinge_solids))
    )
    assert min_hinge_web >= 0.90 - 1e-3

    # Pair layout keeps 3 extruder groups (12 pentagons, 20 hexagons, 30 hinges)
    multi_pair = FoldableFoosball(
        ball_diameter=32.0,
        wall_thickness=4.8,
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
        {"ball_diameter": 26.0, "wall_thickness": 3.5, "seam_gap": 0.6, "hinge_thickness": 0.4},
        {"ball_diameter": 50.0, "wall_thickness": 8.0, "seam_gap": 1.2, "hinge_thickness": 0.6},
        {"ball_diameter": 35.0, "wall_thickness": 3.0, "seam_gap": 0.5, "hinge_thickness": 0.2},
    ],
)
def test_legal_parameter_corners_build_monolithic(kwargs: dict) -> None:
    model = FoldableFoosball(**kwargs, profile="petg")
    assert model.solid.solid_count == 1
    assert model.solid.bounding_box().zmin == pytest.approx(0.0, abs=1e-4)
    # Exact analytical volume conservation: 16 disjoint tiles (P0 + 5*H1 + 5*P2 + 5*H2)
    # plus 15 free-span hinge bridges. Any tile overlap drops volume below this sum.
    assert model._pent_tile is not None and model._hex_tile is not None
    assert model._p2_tile is not None and model._h2_tile is not None
    tile_sum = (
        model._pent_tile.volume
        + 5.0 * model._p2_tile.volume
        + 5.0 * model._hex_tile.volume
        + 5.0 * model._h2_tile.volume
    )
    hinge_bridge_vol = 15.0 * model.seam_gap * model.hinge_thickness * (0.65 * model.edge_length)
    assert model.solid.volume == pytest.approx(tile_sum + hinge_bridge_vol, abs=1e-2)


def test_invalid_inputs_and_coupled_invariants_raise() -> None:
    with pytest.raises(ParamValidationError):
        FoldableFoosball(ball_diameter=15.0)
    with pytest.raises(ParamValidationError):
        FoldableFoosball(ball_diameter=float("nan"))
    with pytest.raises(ParamValidationError):
        FoldableFoosball(layout="invalid")  # type: ignore[arg-type]
    with pytest.raises(ParamValidationError):
        FoldableFoosball(printer_mode="invalid")  # type: ignore[arg-type]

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
