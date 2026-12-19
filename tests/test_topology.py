# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Multi-backend topology regression suite (migrated from ``build.py --check-topology``).

Covers:
1. All 15 unique classes / 19 parameterizations from the pre-migration
   ``build.toml`` manifest (with the 3 documented multi-body allowlist
   overrides: ``ServoMountAssembly=1``, ``SlipperGearSteep=5``,
   ``PrintInPlaceHinge=1``).
2. Every public preset registered in root ``build.toml`` (auto-loaded via
   ``vibe_cading.tools.presets.load_presets(include_local=False)`` and
   deduplicated by ``(model, canonical_params_json)`` so overlapping entries
   are built only once per CI run).
3. Schema validation of root ``build.toml`` (zero personal keys, zero
   ``experiments.`` entries, valid preset structure).
"""

from __future__ import annotations

import importlib.util
import json
import os
from typing import Any

import pytest

from vibe_cading.tools import presets as presets_mod
from vibe_cading.tools.check_topology import check_solid
from vibe_cading.tools.model_loader import load_solid

# Explicit multi-body allowlist carried over verbatim from pre-migration ci.yml.
_IGNORE_OVERRIDES: dict[str, int] = {
    "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountAssembly": 1,
    "experiments.slipper_gear.directional.steep.SlipperGearSteep": 5,
    "vibe_cading.mechanical.hinge.PrintInPlaceHinge": 1,
}

# All 19 legacy build.toml parameterizations (15 unique classes), backend-tagged.
_LEGACY_TARGETS: tuple[tuple[str, dict[str, Any], str], ...] = (
    (
        "vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve.TechnicAxleToBearingSleeve",
        {"bearing_id": 5.0, "length": 2.5, "flange_od": 7.0, "flange_thickness": 0.8},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve.TechnicAxleToBearingSleeve",
        {"bearing_id": 8.0, "length": 3.0, "flange_od": 10.5, "flange_thickness": 1.0},
        "cadquery",
    ),
    (
        "vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount",
        {"base_thickness": 7.0, "accessory_thickness": 5.0, "material": "petg"},
        "cadquery",
    ),
    (
        "parts.arrma_vorteks_223s.motor_mount_plate.MotorMountPlate",
        {
            "gearbox_screw_size": "M2.5",
            "motor_screw_size": "M3",
            "motor_hole_dist": 17.0,
            "motor_boss_clearance_diameter": 9.0,
            "material": "PETG",
        },
        "cadquery",
    ),
    (
        "experiments.slipper_gear.directional.steep.SlipperGearSteep",
        {"teeth": 20},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown",
        {"servo_profile": "SG90"},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown",
        {"servo_profile": "SPMSA370"},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.shaft_body.ShaftBody",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.shaft.Shaft",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.sg90.servo_mount_half.ServoCase",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountAssembly",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.axle_to_pin_bore_adapter.AxleToPinBoreAdapter",
        {},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.technic_pin_hole_bushing.TechnicPinHoleBushing",
        {"bore_nominal_diameter": 2.2, "length": 3.6, "profile": "bambu_p1s__petg"},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.technic_pin_hole_bushing.TechnicPinHoleBushing",
        {"bore_nominal_diameter": 2.7, "length": 3.6, "profile": "bambu_p1s__petg"},
        "cadquery",
    ),
    (
        "vibe_cading.lego_adapters.technic_pin_hole_bushing.TechnicPinHoleBushing",
        {"length": 3.6, "profile": "bambu_p1s__petg"},
        "cadquery",
    ),
    (
        "vibe_cading.lego.technic_beam.LegoTechnicBeam",
        {"length_in_studs": 5},
        "cadquery",
    ),
    (
        "vibe_cading.lego.technic_beam_perp.PerpendicularHolesLiftarm",
        {"num_holes": 5},
        "cadquery",
    ),
    (
        "vibe_cading.mechanical.hinge.PrintInPlaceHinge",
        {
            "leaf_a_length": 20.0,
            "leaf_b_length": 20.0,
            "width": 20.0,
            "thickness": 4.0,
            "knuckle_diameter": 10.0,
        },
        "cadquery",
    ),
)


def _collect_targets() -> list[tuple[str, dict[str, Any], str, str]]:
    """Combine legacy 19 targets + public build.toml presets, deduplicated."""
    seen: set[tuple[str, str]] = set()
    targets: list[tuple[str, dict[str, Any], str, str]] = []

    def _add(model: str, params: dict[str, Any], backend: str, label: str) -> None:
        key = (model, json.dumps(params, sort_keys=True))
        if key in seen:
            return
        seen.add(key)
        targets.append((model, params, backend, label))

    for idx, (model, params, backend) in enumerate(_LEGACY_TARGETS, 1):
        _add(model, params, backend, f"legacy_{idx:02d}_{model.rsplit('.', 1)[-1]}")

    public_presets = presets_mod.load_presets(include_public=True, include_local=False)
    for preset_id in sorted(public_presets):
        entry = public_presets[preset_id]
        _add(entry["model"], entry["params"], entry["backend"], f"preset_{preset_id}")

    return targets


_ALL_TARGETS = _collect_targets()


def _backend_available(backend: str) -> bool:
    if backend == "cadquery":
        if os.environ.get("VIBE_EXPECT_NO_CADQUERY") == "1":
            return False
        return importlib.util.find_spec("cadquery") is not None
    if backend == "build123d":
        return importlib.util.find_spec("build123d") is not None
    return False


def test_public_build_toml_schema_valid():
    """Root build.toml is a clean curated public preset manifest."""
    public = presets_mod.load_presets(include_public=True, include_local=False)
    assert len(public) >= 6
    assert "cable_clip" in public
    for preset_id, entry in public.items():
        assert entry["source"] == "public", preset_id
        assert not entry["model"].startswith("experiments."), (
            f"Public build.toml must not reference experiments/: {preset_id}"
        )
        assert entry["pinned_profile"] != "bambu_p1s__petg", (
            f"Public build.toml must not pin personal profile: {preset_id}"
        )


def test_at_least_one_topology_backend_available():
    """Guard against vacuous all-skipped topology runs."""
    assert any(_backend_available(t[2]) for t in _ALL_TARGETS), (
        "Neither cadquery nor build123d is available for topology checks"
    )


@pytest.mark.parametrize(
    ("model", "params", "backend", "label"),
    _ALL_TARGETS,
    ids=[t[3] for t in _ALL_TARGETS],
)
def test_model_topology_contiguous(
    model: str,
    params: dict[str, Any],
    backend: str,
    label: str,
):
    """Every registered legacy target and public preset yields contiguous topology."""
    if not _backend_available(backend):
        pytest.skip(f"backend {backend!r} not available in this environment")
    _, solid = load_solid(model, params)
    ignore = _IGNORE_OVERRIDES.get(model, 0)
    assert check_solid(label, solid, ignore=ignore), (
        f"Topology check failed for {model} params={params!r} (ignore={ignore})"
    )
