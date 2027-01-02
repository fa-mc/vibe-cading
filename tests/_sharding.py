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
# (measured on GitHub-hosted ubuntu-latest zero-CadQuery build123d runners,
# adjusted for module-scoped fixture caching). Entries are pure scheduling
# hints: stale keys are ignored and newly added files fall back to
# ``max(1.0, test_count * DEFAULT_WEIGHT_PER_TEST)``.
FILE_WEIGHT_HINTS: dict[str, float] = {
    "tests/mechanical/test_wave1b_threads_clamp.py": 291.0,
    "tests/test_foldable_foosball.py": 272.0,
    "tests/mechanical/test_hinged_storage_box.py": 241.0,
    "tests/test_rc_wheels.py": 143.0,
    "tests/test_threads.py": 142.0,
    "tests/lego_adapters/test_injs2065_servo_mount.py": 125.0,
    "tests/lego_adapters/test_servo_manufacturing_intent.py": 111.0,
    "tests/mechanical/test_fastener_threads.py": 107.0,
    "tests/mechanical/test_hero_models_manufacturing_intent.py": 97.0,
    "tests/mechanical/test_wave1a_enclosures.py": 93.0,
    "tests/test_technic_diff_65414_coupler.py": 90.0,
    "tests/tools/test_surface_diff.py": 88.0,
    "tests/lego_adapters/test_servo_saver.py": 85.0,
    "tests/mechanical/test_planetary_gearbox.py": 83.0,
    "tests/lego_adapters/test_servo_mount_two_piece.py": 79.0,
    "tests/mechanical/test_bevel_gear.py": 76.0,
    "tests/mechanical/test_stepper_motor_mount.py": 54.0,
    "tests/test_technic_belt_drive.py": 52.0,
    "tests/mechanical/test_wave2_build123d.py": 50.0,
    "tests/mechanical/test_shaft_coupler.py": 46.0,
    "tests/mechanical/test_belts.py": 43.0,
    "tests/mechanical/test_pillow_block_mount.py": 43.0,
    "tests/mechanical/test_device_stand.py": 41.0,
    "tests/test_protocols.py": 34.0,
    "tests/test_build123d_pilot.py": 30.0,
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
