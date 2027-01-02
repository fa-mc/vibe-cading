# SPDX-License-Identifier: Apache-2.0

"""Deterministic file-level weighted LPT sharding for CI test matrices.

Partitioning at the **file/module** level keeps every module-scoped fixture and
``functools.lru_cache`` warm on a single shard (avoiding N-way cross-shard
B-Rep rebuilds), while Longest-Processing-Time (LPT) bin-packing spreads the
heaviest test files evenly across shards.

New test files need zero manual registration: any file not listed in
``FILE_WEIGHT_HINTS`` automatically receives a fallback weight proportional to
its collected test count and is placed into the lightest shard.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import TypeVar

T = TypeVar("T")

# Approximate relative worker-second weights for the heaviest test modules
# (measured from live GitHub-hosted ubuntu-latest zero-CadQuery build123d CI
# run #53237331470 with module-scoped fixture caching). Entries are pure
# scheduling hints: stale keys are ignored and newly added files fall back to
# ``max(1.0, test_count * DEFAULT_WEIGHT_PER_TEST)``.
FILE_WEIGHT_HINTS: dict[str, float] = {
    "tests/mechanical/test_hinged_storage_box.py": 346.5,
    "tests/mechanical/test_wave1b_threads_clamp.py": 244.4,
    "tests/test_foldable_foosball.py": 228.1,
    "tests/test_threads.py": 177.3,
    "tests/test_rc_wheels.py": 156.4,
    "tests/mechanical/test_fastener_threads.py": 142.7,
    "tests/lego_adapters/test_servo_saver.py": 113.6,
    "tests/lego_adapters/test_injs2065_servo_mount.py": 99.3,
    "tests/mechanical/test_hero_models_manufacturing_intent.py": 95.1,
    "tests/mechanical/test_bevel_gear.py": 95.0,
    "tests/lego_adapters/test_servo_manufacturing_intent.py": 90.2,
    "tests/test_technic_diff_65414_coupler.py": 88.4,
    "tests/mechanical/test_wave1a_enclosures.py": 77.1,
    "tests/lego_adapters/test_servo_mount_two_piece.py": 70.7,
    "tests/test_technic_belt_drive.py": 68.0,
    "tests/mechanical/test_planetary_gearbox.py": 63.5,
    "tests/mechanical/test_belts.py": 59.5,
    "tests/mechanical/test_stepper_motor_mount.py": 55.6,
    "tests/tools/test_surface_diff.py": 48.5,
    "tests/mechanical/test_wave2_build123d.py": 43.3,
    "tests/mechanical/test_shaft_coupler.py": 41.4,
    "tests/test_build123d_pilot.py": 40.4,
    "tests/mechanical/test_pillow_block_mount.py": 35.4,
    "tests/tools/test_render_3d.py": 34.9,
    "tests/mechanical/test_device_stand.py": 33.7,
    "tests/test_protocols.py": 32.2,
    "tests/mechanical/test_mounting_bracket.py": 28.7,
    "tests/test_wave3_build123d.py": 28.2,
    "tests/test_diff_pulley_42124.py": 28.1,
    "tests/test_wave5_build123d.py": 20.5,
    "tests/test_wave4_build123d.py": 16.2,
    "tests/lego_adapters/test_poweredup_hub_kinematic.py": 15.2,
    "tests/mechanical/test_helical_gear.py": 15.2,
    "tests/lego_adapters/test_poweredup_hub_housing.py": 14.8,
    "tests/tools/test_render_png.py": 11.8,
    "tests/rc/test_arrma_granite_wing_spacer.py": 11.8,
    "tests/mechanical/test_profile_calibration_gauge.py": 11.2,
    # Fast core contract suites with high test-function counts whose actual
    # runtime is far below ``test_count * DEFAULT_WEIGHT_PER_TEST``.
    "tests/tools/test_engine_api_allowed_values.py": 5.0,
    "tests/test_ci_sharding.py": 1.5,
    "tests/test_select_affected_tests.py": 1.5,
    "tests/test_tolerance_profile.py": 1.0,
    "tests/test_imports.py": 1.0,
    "tests/tools/test_engine_api_schema_1_4.py": 1.0,
    "tests/tools/test_demo_colors.py": 1.0,
    "tests/design/test_intent.py": 1.0,
}

DEFAULT_WEIGHT_PER_TEST: float = 0.35


def validate_shard_args(shard_index: int | None, shard_count: int | None) -> bool:
    """Validate optional ``(--shard-index, --shard-count)`` flags.

    Returns ``True`` when sharding is active, ``False`` when neither flag was
    supplied, and raises ``ValueError`` for partial or out-of-range arguments.
    """
    if shard_index is None and shard_count is None:
        return False
    if shard_index is None or shard_count is None:
        raise ValueError("--shard-index and --shard-count must be supplied together.")
    if shard_count < 1:
        raise ValueError(f"--shard-count must be >= 1, got {shard_count}.")
    if not (0 <= shard_index < shard_count):
        raise ValueError(
            f"--shard-index must satisfy 0 <= shard_index < shard_count ({shard_count}), "
            f"got {shard_index}."
        )
    return True


def assign_files_to_shards(
    file_item_counts: Mapping[str, int],
    shard_count: int,
    weight_hints: Mapping[str, float] | None = None,
) -> dict[str, int]:
    """Deterministically assign each test file to a shard in ``0..shard_count-1``.

    Uses greedy Longest-Processing-Time-first (LPT) bin packing with canonical
    lexicographic tie-breaking so every pytest-xdist worker computes the exact
    same assignment independent of filesystem walk order.
    """
    if shard_count < 1:
        raise ValueError(f"shard_count must be >= 1, got {shard_count}.")
    hints = FILE_WEIGHT_HINTS if weight_hints is None else weight_hints

    def _weight(path: str) -> float:
        if path in hints:
            return float(hints[path])
        return max(1.0, float(file_item_counts[path]) * DEFAULT_WEIGHT_PER_TEST)

    ordered_files = sorted(file_item_counts.keys(), key=lambda p: (-_weight(p), p))
    loads = [0.0] * shard_count
    assignment: dict[str, int] = {}
    for rel_path in ordered_files:
        target = min(range(shard_count), key=lambda idx: (loads[idx], idx))
        assignment[rel_path] = target
        loads[target] += _weight(rel_path)
    return assignment


def select_shard_items(
    items: Sequence[T],
    *,
    key_fn: Callable[[T], str],
    shard_index: int,
    shard_count: int,
    weight_hints: Mapping[str, float] | None = None,
) -> tuple[list[T], list[T]]:
    """Partition ``items`` into ``(selected, deselected)`` for ``shard_index``.

    Preserves the original item ordering within both returned lists. Across
    ``shard_index = 0..shard_count-1``, the selected subsets are strictly
    disjoint and their union equals ``items``.
    """
    validate_shard_args(shard_index, shard_count)
    keys = [key_fn(item) for item in items]
    counts = Counter(keys)
    assignment = assign_files_to_shards(counts, shard_count, weight_hints=weight_hints)

    selected: list[T] = []
    deselected: list[T] = []
    for item, key in zip(items, keys):
        if assignment[key] == shard_index:
            selected.append(item)
        else:
            deselected.append(item)
    return selected, deselected
