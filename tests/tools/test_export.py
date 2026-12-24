# SPDX-License-Identifier: Apache-2.0

"""Tests for the on-demand exporter CLI (``vibe_cading/tools/export.py``)."""

from __future__ import annotations

import hashlib
import json

import pytest

from vibe_cading.tools import export


def test_list_text_and_json_zero_cad(tmp_path, capsys):
    """--list emits public and local presets without loading CAD kernels."""
    usr = tmp_path / "presets.toml"
    usr.write_text(
        """
[presets.my_clip]
model = "vibe_cading.mechanical.enclosures.cable_clip.CableClip"
description = "Custom clip"
backend = "build123d"
format = "stl"
tags = ["custom"]

[presets.my_legacy]
model = "experiments.slipper_gear.directional.steep.SlipperGearSteep"
description = "Legacy CadQuery experiment"
backend = "cadquery"
format = "step"
tags = ["legacy"]
""".lstrip(),
        encoding="utf-8",
    )

    rc = export.main(["--list", "--user-config", str(usr), "--backend", "build123d", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    ids = {e["id"] for e in payload}
    assert {"cable_clip", "my_clip", "technic_beam_5stud"}.issubset(ids)
    assert "my_legacy" not in ids

    rc_cq = export.main(["--list", "--user-config", str(usr), "--backend", "cadquery", "--json"])
    assert rc_cq == 0
    cq_payload = json.loads(capsys.readouterr().out)
    assert {e["id"] for e in cq_payload} == {"my_legacy"}

    rc_txt = export.main(["--list", "--user-config", str(usr), "--tag", "custom"])
    assert rc_txt == 0
    out = capsys.readouterr().out
    assert "my_clip" in out
    assert "Custom clip" in out


def test_format_precedence_and_cli_errors(tmp_path, capsys):
    assert export._resolve_format("step", tmp_path / "a.stl", "stl") == "step"
    assert export._resolve_format(None, tmp_path / "a.stl", "step") == "stl"
    assert export._resolve_format(None, tmp_path / "a.out", "stl") == "stl"
    assert export._resolve_format(None, None, None) == "step"

    with pytest.raises(SystemExit):
        export.main([])
    with pytest.raises(SystemExit):
        export.main(["--preset", "cable_clip", "vibe_cading.lego.technic_beam.LegoTechnicBeam"])

    rc = export.main(["--preset", "nonexistent_preset_xyz"])
    assert rc == 1
    assert "Unknown preset" in capsys.readouterr().err


def test_export_preset_step_stl_and_pinned_warning(tmp_path, capsys):
    pytest.importorskip("build123d")
    pub = tmp_path / "pub.toml"
    pub.write_text(
        """
[presets.esc_pinned]
model = "vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount"
format = "step"
[presets.esc_pinned.params]
base_thickness = 7.0
accessory_thickness = 5.0
material = "petg"
""".lstrip(),
        encoding="utf-8",
    )

    # Requesting a conflicting --profile warns when merged params still pin 'petg'.
    out_step = tmp_path / "esc.step"
    rc = export.main(
        [
            "--config", str(pub),
            "--preset", "esc_pinned",
            "--profile", "fdm_standard",
            "--out", str(out_step),
            "--check-topology",
        ]
    )
    assert rc == 0
    assert out_step.exists() and out_step.stat().st_size > 0
    err = capsys.readouterr().err
    assert "WARNING:" in err and "petg" in err

    # Overriding material=<profile> clears the warning; explicit --format stl wins.
    out_stl = tmp_path / "beam.out"
    rc2 = export.main(
        [
            "vibe_cading.lego.technic_beam.LegoTechnicBeam",
            "--params", "length_in_studs=3",
            "--format", "stl",
            "--out", str(out_stl),
            "--profile", "fdm_standard",
            "--check-topology",
        ]
    )
    assert rc2 == 0
    assert out_stl.exists() and out_stl.stat().st_size > 0
    assert "WARNING:" not in capsys.readouterr().err


def test_export_preset_cable_clip_build123d(tmp_path):
    """Exporting the build123d pilot preset works with zero CadQuery."""
    pytest.importorskip("build123d")
    out_stl = tmp_path / "clip.stl"
    rc = export.main(["--preset", "cable_clip", "--out", str(out_stl), "--check-topology"])
    assert rc == 0
    assert out_stl.exists() and out_stl.stat().st_size > 0


def test_preset_top_level_profile_drives_build_without_env_leak(tmp_path, monkeypatch, capsys):
    """Top-level preset `profile = ...` selects a user profile per build cleanly."""
    pytest.importorskip("build123d")
    import os
    from vibe_cading.geometry import import_step

    profiles_file = tmp_path / "print_profiles_user.json"
    profiles_file.write_text(
        json.dumps({
            "my_tight_tpu": {
                "process": "fdm",
                "free": {"radial": 0.01, "axial": 0.05},
                "slip": {"radial": 0.01, "axial": 0.05, "slot": 0.02},
                "press": {"radial": 0.01, "axial": 0.05},
            },
            "my_loose_petg": {
                "process": "fdm",
                "free": {"radial": 0.35, "axial": 0.35},
                "slip": {"radial": 0.35, "axial": 0.35, "slot": 0.25},
                "press": {"radial": 0.20, "axial": 0.35},
            },
            "elegoo_saturn4__tough_resin": {
                "process": "sla",
                "free": {"radial": 0.04, "axial": 0.05},
                "slip": {"radial": 0.02, "axial": 0.05},
                "press": {"radial": 0.01, "axial": 0.05},
            },
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(profiles_file))
    monkeypatch.setenv("PRINT_PROFILE", "fdm_standard")

    usr_presets = tmp_path / "presets.toml"
    usr_presets.write_text(
        """
[presets.beam_tight]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "my_tight_tpu"
format = "step"
[presets.beam_tight.params]
length_in_studs = 3

[presets.beam_loose]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "my_loose_petg"
format = "step"
[presets.beam_loose.params]
length_in_studs = 3

[presets.esc_custom]
model = "vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount"
profile = "my_tight_tpu"
format = "step"
""".lstrip(),
        encoding="utf-8",
    )

    # --list displays top-level profile=<name>
    rc_list = export.main(["--list", "--user-config", str(usr_presets), "--source", "local"])
    assert rc_list == 0
    assert "profile=my_tight_tpu" in capsys.readouterr().out

    out_tight = tmp_path / "tight.step"
    out_loose = tmp_path / "loose.step"
    assert export.main(["--user-config", str(usr_presets), "--preset", "beam_tight", "--out", str(out_tight)]) == 0
    assert "Profile: my_tight_tpu" in capsys.readouterr().out
    assert export.main(["--user-config", str(usr_presets), "--preset", "beam_loose", "--out", str(out_loose)]) == 0
    assert "Profile: my_loose_petg" in capsys.readouterr().out

    # Larger radial clearance removes more hole material -> strictly smaller solid volume.
    assert import_step(out_loose).volume < import_step(out_tight).volume

    # Also propagates to classes with a non-None literal `material="petg"` default.
    out_esc_tight = tmp_path / "esc_tight.step"
    out_esc_loose = tmp_path / "esc_loose.step"
    assert export.main(["--user-config", str(usr_presets), "--preset", "esc_custom", "--out", str(out_esc_tight)]) == 0
    assert export.main([
        "--user-config", str(usr_presets),
        "--preset", "esc_custom",
        "--profile", "my_loose_petg",
        "--out", str(out_esc_loose),
    ]) == 0
    assert import_step(out_esc_loose).volume < import_step(out_esc_tight).volume

    # Custom SLA profile propagates profile.process='sla' into embedded 3MF ManufacturingIntent.
    from vibe_cading.geometry.threemf import read_3mf_intent

    out_sla_3mf = tmp_path / "beam_sla.3mf"
    assert export.main([
        "--user-config", str(usr_presets),
        "--preset", "beam_tight",
        "--profile", "elegoo_saturn4__tough_resin",
        "--format", "3mf",
        "--out", str(out_sla_3mf),
    ]) == 0
    sla_intent = read_3mf_intent(out_sla_3mf)
    assert sla_intent is not None
    assert sla_intent.tolerances.profile_name == "elegoo_saturn4__tough_resin"
    assert sla_intent.tolerances.process == "sla"

    # Global PRINT_PROFILE must remain untouched (no env leak).
    assert os.environ["PRINT_PROFILE"] == "fdm_standard"

    # Unknown explicit --profile, blank --profile, and unknown preset profile fail loudly.
    assert export.main([
        "--user-config", str(usr_presets),
        "--preset", "beam_tight",
        "--profile", "definitely_missing_profile_xyz",
        "--out", str(tmp_path / "missing_cli.step"),
    ]) == 1
    assert "Unknown print profile" in capsys.readouterr().err

    for bad_cli_profile in ("", "   "):
        assert export.main([
            "--user-config", str(usr_presets),
            "--preset", "beam_tight",
            "--profile", bad_cli_profile,
            "--out", str(tmp_path / "blank_cli.step"),
        ]) == 1
        assert "non-empty" in capsys.readouterr().err

    typo_presets = tmp_path / "typo_presets.toml"
    typo_presets.write_text(
        """
[presets.beam_typo]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "definitely_missing_profile_xyz"
format = "step"
[presets.beam_typo.params]
length_in_studs = 3
""".lstrip(),
        encoding="utf-8",
    )
    assert export.main([
        "--user-config", str(typo_presets),
        "--preset", "beam_typo",
        "--out", str(tmp_path / "typo_preset.step"),
    ]) == 1
    assert "Unknown print profile" in capsys.readouterr().err
    assert not (tmp_path / "typo_preset.step").exists()


def test_instantiate_profile_persists_on_lazy_models_and_check_topology_batch(tmp_path, monkeypatch):
    """Profile forwarding works on lazy-resolving models and check_topology --config."""
    pytest.importorskip("build123d")
    from vibe_cading.tools import check_topology, model_loader

    monkeypatch.setenv("PRINT_PROFILE", "fdm_standard")

    # Lazy-resolving ClearanceHole must retain 'cnc' after instantiate() exits.
    hole = model_loader.instantiate(
        "vibe_cading.mechanical.holes.ClearanceHole",
        {"diameter": 3.2, "depth": 8.0},
        profile="cnc",
    )
    assert hole.tolerance.name == "cnc"

    # ArrmaGraniteWingSpacer must not split-brain .solid vs .tolerance / .bore_diameter.
    spacer = model_loader.instantiate(
        "vibe_cading.rc.arrma_granite_wing_spacer.ArrmaGraniteWingSpacer",
        {},
        profile="cnc",
    )
    assert spacer.tolerance.name == "cnc"
    assert abs(spacer.bore_diameter - 3.24) < 1e-6

    # check_topology.run_config_batch forwards preset top-level profile cleanly.
    cfg = tmp_path / "batch.toml"
    cfg.write_text(
        """
[presets.cnc_beam]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "cnc"
[presets.cnc_beam.params]
length_in_studs = 3
""".lstrip(),
        encoding="utf-8",
    )
    seen_profiles: list[str | None] = []
    orig_load = check_topology.load_target

    def _spy_load(target, kwargs, *, profile=None):
        seen_profiles.append(profile)
        return orig_load(target, kwargs, profile=profile)

    monkeypatch.setattr(check_topology, "load_target", _spy_load)
    assert check_topology.run_config_batch(cfg, {}) == 0
    assert seen_profiles == ["cnc"]

    # Explicit unknown profile passed to model_loader fails loudly (strict=True).
    with pytest.raises(ValueError, match="Unknown print profile"):
        model_loader.instantiate(
            "vibe_cading.mechanical.holes.ClearanceHole",
            {"diameter": 3.2, "depth": 8.0},
            profile="definitely_missing_profile_xyz",
        )


def test_export_3mf_and_step_manufacturing_intent(tmp_path, capsys):
    """export.py embeds ManufacturingIntent in .3mf and .step, and honors flags."""
    pytest.importorskip("build123d")
    from vibe_cading.design import (
        extract_intent_from_step_file,
        read_intent_file,
        sidecar_path_for,
    )
    from vibe_cading.geometry.threemf import (
        inspect_3mf,
        read_3mf_intent,
        read_3mf_source_step,
    )

    assert export._resolve_format(None, tmp_path / "a.3mf", "step") == "3mf"

    # 1. .3mf export with --embed-step and --intent-sidecar
    out_3mf = tmp_path / "clip.3mf"
    rc = export.main(
        [
            "--preset",
            "cable_clip",
            "--out",
            str(out_3mf),
            "--embed-step",
            "--intent-sidecar",
            "--profile",
            "petg",
            "--check-topology",
        ]
    )
    assert rc == 0
    assert out_3mf.is_file()
    info = inspect_3mf(out_3mf)
    assert info["has_intent"] is True
    assert info["has_source_step"] is True
    intent_3mf = read_3mf_intent(out_3mf)
    assert intent_3mf is not None
    assert intent_3mf.tolerances.profile_name == "petg"
    assert intent_3mf.tolerances.baked_in is True
    assert intent_3mf.tolerances.grades is not None
    assert intent_3mf.provenance is not None
    assert intent_3mf.provenance.preset_id == "cable_clip"
    embedded_step = read_3mf_source_step(out_3mf)
    assert embedded_step is not None
    assert intent_3mf.geometry_ref is not None
    assert intent_3mf.geometry_ref.source_sha256 == hashlib.sha256(embedded_step).hexdigest()
    extracted_step_path = tmp_path / "extracted_from_export.step"
    extracted_step_path.write_bytes(embedded_step)
    embedded_step_intent = extract_intent_from_step_file(extracted_step_path)
    assert embedded_step_intent is not None
    assert embedded_step_intent.geometry_ref is not None
    assert embedded_step_intent.geometry_ref.source_sha256 is None

    sidecar = sidecar_path_for(out_3mf)
    assert sidecar.is_file()
    assert read_intent_file(sidecar) == intent_3mf

    # 2. .step export embeds intent by default; --no-intent omits it.
    out_step = tmp_path / "clip.step"
    rc_step = export.main(["--preset", "cable_clip", "--out", str(out_step)])
    assert rc_step == 0
    intent_step = extract_intent_from_step_file(out_step)
    assert intent_step is not None
    assert intent_step.part.name == "cable_clip"

    out_bare = tmp_path / "clip_bare.step"
    rc_bare = export.main(["--preset", "cable_clip", "--out", str(out_bare), "--no-intent"])
    assert rc_bare == 0
    assert extract_intent_from_step_file(out_bare) is None

    out_bare_3mf = tmp_path / "clip_bare.3mf"
    rc_bare_3mf = export.main(["--preset", "cable_clip", "--out", str(out_bare_3mf), "--no-intent"])
    assert rc_bare_3mf == 0
    assert inspect_3mf(out_bare_3mf)["has_intent"] is False
    assert read_3mf_intent(out_bare_3mf) is None

    out_bare_step_3mf = tmp_path / "clip_bare_step.3mf"
    rc_bare_step_3mf = export.main(
        ["--preset", "cable_clip", "--out", str(out_bare_step_3mf), "--no-intent", "--embed-step"]
    )
    assert rc_bare_step_3mf == 0
    bare_info = inspect_3mf(out_bare_step_3mf)
    assert bare_info["has_intent"] is False
    assert bare_info["has_source_step"] is True
    bare_step = read_3mf_source_step(out_bare_step_3mf)
    assert bare_step is not None
    bare_step_file = tmp_path / "bare_from_3mf.step"
    bare_step_file.write_bytes(bare_step)
    assert extract_intent_from_step_file(bare_step_file) is None

    out_stl = tmp_path / "clip.stl"
    rc_stl_sc = export.main(["--preset", "cable_clip", "--out", str(out_stl), "--intent-sidecar"])
    assert rc_stl_sc == 0
    assert out_stl.is_file()
    stl_sc = sidecar_path_for(out_stl)
    assert stl_sc.is_file()
    stl_intent = read_intent_file(stl_sc)
    assert stl_intent.geometry_ref is not None
    assert stl_intent.geometry_ref.source_format == "stl"
    assert stl_intent.geometry_ref.source_sha256 == hashlib.sha256(out_stl.read_bytes()).hexdigest()

    # 3. --embed-step on non-3mf fails cleanly; --no-intent + --intent-sidecar fails cleanly.
    rc_err = export.main(["--preset", "cable_clip", "--format", "stl", "--embed-step", "--out", str(tmp_path / "x.stl")])
    assert rc_err == 1
    assert "--embed-step" in capsys.readouterr().err

    with pytest.raises(SystemExit):
        export.main(["--preset", "cable_clip", "--no-intent", "--intent-sidecar"])


def test_export_preserves_declared_model_manufacturing_intent(tmp_path, monkeypatch):
    """export.py merges a model's declared ManufacturingIntent without overwriting its profile."""
    pytest.importorskip("build123d")
    import sys
    from vibe_cading.geometry.threemf import read_3mf_intent

    mod_dir = tmp_path / "intent_mod"
    mod_dir.mkdir()
    mod_name = "_test_declared_intent_model"
    (mod_dir / f"{mod_name}.py").write_text(
        "from vibe_cading.design import (\n"
        "    ManufacturingIntent, MaterialIntent, MaterialRecommendation,\n"
        "    PartIdentity, ToleranceContract,\n"
        ")\n"
        "from vibe_cading.mechanical.enclosures.cable_clip import CableClip\n"
        "class AnnotatedClip:\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return CableClip(profile='petg').solid\n"
        "    def manufacturing_intent(self) -> ManufacturingIntent:\n"
        "        return ManufacturingIntent(\n"
        "            part=PartIdentity(name='annotated_clip', title='Annotated Clip'),\n"
        "            tolerances=ToleranceContract(baked_in=False, xy_compensation_policy='slicer_managed'),\n"
        "            material=MaterialIntent(\n"
        "                recommended=(MaterialRecommendation(family='PETG', reason='Snap elasticity'),),\n"
        "            ),\n"
        "        )\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        out_3mf = tmp_path / "annotated.3mf"
        rc = export.main([f"{mod_name}.AnnotatedClip", "--out", str(out_3mf)])
        assert rc == 0
        loaded = read_3mf_intent(out_3mf)
        assert loaded is not None
        assert loaded.part.name == "annotated_clip"
        assert loaded.material is not None
        assert loaded.material.recommended[0].family == "PETG"
        assert loaded.tolerances.baked_in is False
        assert loaded.tolerances.applied is False
        assert loaded.tolerances.grades is None
        assert loaded.geometry_ref is not None
    finally:
        sys.modules.pop(mod_name, None)


def test_load_solid_profile_none_preserves_outer_track_profile_reads(tmp_path, monkeypatch):
    """load_solid(..., profile=None) must preserve outer track_profile_reads override & log."""
    pytest.importorskip("build123d")
    import sys
    from vibe_cading.print_settings import get_profile, track_profile_reads
    from vibe_cading.tools.model_loader import load_solid

    mod_dir = tmp_path / "nested_prof_mod"
    mod_dir.mkdir()
    mod_name = "_test_nested_prof_probe"
    (mod_dir / f"{mod_name}.py").write_text(
        "from vibe_cading.print_settings import get_profile\n"
        "from vibe_cading.mechanical.enclosures.cable_clip import CableClip\n"
        "class NestedProbe:\n"
        "    def __init__(self):\n"
        "        self.used = get_profile(None)\n"
        "        self.solid = CableClip(profile=self.used).solid\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        petg = get_profile("petg")
        with track_profile_reads(default_profile=petg) as outer_reads:
            inst, _solid = load_solid(f"{mod_name}.NestedProbe", profile=None)
        assert inst.used.name == "petg"
        assert any(p.name == "petg" for p in outer_reads)
    finally:
        sys.modules.pop(mod_name, None)


def test_export_multi_profile_warns_and_records_profiles_observed(tmp_path, monkeypatch, capsys):
    """Multi-profile composite builds warn on stderr and record all profiles in extensions."""
    pytest.importorskip("build123d")
    import sys
    from vibe_cading.geometry.threemf import read_3mf_intent

    mod_dir = tmp_path / "multi_prof_mod"
    mod_dir.mkdir()
    mod_name = "_test_multi_profile_export_model"
    (mod_dir / f"{mod_name}.py").write_text(
        "from vibe_cading.print_settings import get_profile\n"
        "from vibe_cading.mechanical.enclosures.cable_clip import CableClip\n"
        "class MultiProfClip:\n"
        "    def __init__(self):\n"
        "        p1 = get_profile('fdm_standard')\n"
        "        _p2 = get_profile('petg')\n"
        "        self.solid = CableClip(profile=p1).solid\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        out_3mf = tmp_path / "multi_prof.3mf"
        rc = export.main([f"{mod_name}.MultiProfClip", "--out", str(out_3mf)])
        assert rc == 0
        err = capsys.readouterr().err
        assert "WARNING: multiple tolerance profiles observed" in err
        assert "fdm_standard" in err and "petg" in err
        loaded = read_3mf_intent(out_3mf)
        assert loaded is not None
        assert loaded.tolerances.profile_name == "fdm_standard"
        assert loaded.tolerances.process == "fdm"
        obs = loaded.extensions_dict()["x-vibe-cading"]["profiles_observed"]
        assert [(p["name"], p["process"]) for p in obs] == [
            ("fdm_standard", "fdm"),
            ("petg", "fdm"),
        ]
    finally:
        sys.modules.pop(mod_name, None)


def test_export_refreshes_stale_declared_source_sha256(tmp_path, monkeypatch):
    """Fresh STL sidecar overwrites stale declared source_sha256; bare STEP/3MF clear it."""
    pytest.importorskip("build123d")
    import sys
    from vibe_cading.design import (
        extract_intent_from_step_file,
        read_intent_file,
        sidecar_path_for,
    )
    from vibe_cading.geometry.threemf import read_3mf_intent

    mod_dir = tmp_path / "stale_sha_mod"
    mod_dir.mkdir()
    mod_name = "_test_stale_sha_export_model"
    (mod_dir / f"{mod_name}.py").write_text(
        "from vibe_cading.design import (\n"
        "    GeometryRef, ManufacturingIntent, PartIdentity, ToleranceContract,\n"
        ")\n"
        "from vibe_cading.mechanical.enclosures.cable_clip import CableClip\n"
        "class StaleShaClip:\n"
        "    def __init__(self, fmt: str = 'stl'):\n"
        "        self._solid = CableClip(profile='fdm_standard').solid\n"
        "        self._fmt = fmt\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return self._solid\n"
        "    def manufacturing_intent(self) -> ManufacturingIntent:\n"
        "        bb = self._solid.bounding_box()\n"
        "        return ManufacturingIntent(\n"
        "            part=PartIdentity(name='stale_sha_clip'),\n"
        "            geometry_ref=GeometryRef(\n"
        "                bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),\n"
        "                bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),\n"
        "                body_count=1,\n"
        "                source_format=self._fmt,\n"
        "                source_sha256='0' * 64,\n"
        "            ),\n"
        "            tolerances=ToleranceContract(baked_in=True, profile_name='fdm_standard'),\n"
        "        )\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        # 1. STL export at two tolerances refreshes source_sha256 every time (never preserves '0'*64).
        out_fine = tmp_path / "clip_fine.stl"
        out_coarse = tmp_path / "clip_coarse.stl"
        assert (
            export.main(
                [
                    f"{mod_name}.StaleShaClip",
                    "--out",
                    str(out_fine),
                    "--stl-tolerance",
                    "0.02",
                    "--intent-sidecar",
                ]
            )
            == 0
        )
        assert (
            export.main(
                [
                    f"{mod_name}.StaleShaClip",
                    "--out",
                    str(out_coarse),
                    "--stl-tolerance",
                    "0.25",
                    "--intent-sidecar",
                ]
            )
            == 0
        )
        sha_fine = read_intent_file(sidecar_path_for(out_fine)).geometry_ref.source_sha256
        sha_coarse = read_intent_file(sidecar_path_for(out_coarse)).geometry_ref.source_sha256
        assert sha_fine == hashlib.sha256(out_fine.read_bytes()).hexdigest()
        assert sha_coarse == hashlib.sha256(out_coarse.read_bytes()).hexdigest()
        assert sha_fine != "0" * 64
        assert sha_fine != sha_coarse

        # 2. Self-embedded STEP and unbundled 3MF clear stale declared source_sha256 to None.
        out_step = tmp_path / "clip.step"
        assert (
            export.main(
                [
                    f"{mod_name}.StaleShaClip",
                    "--params",
                    "fmt=step",
                    "--out",
                    str(out_step),
                ]
            )
            == 0
        )
        step_intent = extract_intent_from_step_file(out_step)
        assert step_intent is not None and step_intent.geometry_ref is not None
        assert step_intent.geometry_ref.source_sha256 is None

        out_3mf = tmp_path / "clip.3mf"
        assert (
            export.main(
                [
                    f"{mod_name}.StaleShaClip",
                    "--params",
                    "fmt=3mf",
                    "--out",
                    str(out_3mf),
                ]
            )
            == 0
        )
        intent_3mf = read_3mf_intent(out_3mf)
        assert intent_3mf is not None and intent_3mf.geometry_ref is not None
        assert intent_3mf.geometry_ref.source_sha256 is None
    finally:
        sys.modules.pop(mod_name, None)


def test_export_assembly_preserves_names_colors_xcaf_step_and_bodies(tmp_path, monkeypatch):
    """export.py exports AssemblyProtocol classes with named/colored 3MF, XCAF STEP, and part.bodies."""
    pytest.importorskip("build123d")
    import sys
    import xml.etree.ElementTree as ET
    import zipfile

    from vibe_cading.design import extract_intent_from_step_file
    from vibe_cading.geometry import import_step
    from vibe_cading.geometry.threemf import inspect_3mf, read_3mf_intent, read_3mf_source_step

    out_3mf = tmp_path / "wheel.3mf"
    rc = export.main(
        [
            "vibe_cading.rc.wheels.assembly.RcWheel",
            "--params",
            "preset=2.2_mt",
            "--out",
            str(out_3mf),
            "--embed-step",
        ]
    )
    assert rc == 0
    info = inspect_3mf(out_3mf)
    assert info["is_assembly"] is True
    assert [o["name"] for o in info["objects"]] == ["WheelRim", "WheelHub"]
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(out_3mf, "r") as zf:
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    colors = [b.attrib["displaycolor"] for b in root.findall("./m:resources/m:basematerials/m:base", ns)]
    assert colors == ["#FFD700FF", "#4169E1FF"]

    intent_3mf = read_3mf_intent(out_3mf)
    assert intent_3mf is not None
    assert [b.name for b in intent_3mf.part.bodies] == ["WheelRim", "WheelHub"]
    step_bytes = read_3mf_source_step(out_3mf)
    assert step_bytes is not None
    assert b"WheelRim" in step_bytes and b"WheelHub" in step_bytes and b"COLOUR_RGB" in step_bytes

    out_step = tmp_path / "wheel.step"
    rc_step = export.main(
        [
            "vibe_cading.rc.wheels.assembly.RcWheel",
            "--params",
            "preset=2.2_mt",
            "--out",
            str(out_step),
        ]
    )
    assert rc_step == 0
    step_text = out_step.read_text(encoding="utf-8", errors="replace")
    assert "WheelRim" in step_text and "WheelHub" in step_text and "COLOUR_RGB" in step_text
    assert import_step(out_step).solid_count == 2
    step_intent = extract_intent_from_step_file(out_step)
    assert step_intent is not None
    assert [b.name for b in step_intent.part.bodies] == ["WheelRim", "WheelHub"]

    # AssemblyProtocol-only class (no .solid) also exports cleanly, calling to_assembly() once
    # and capturing profile reads made inside to_assembly(); dual-contract classes keep STL, 3MF
    # mesh, and 3MF intent geometry_ref consistent from a single assembly source of truth.
    mod_dir = tmp_path / "export_asm_only_mod"
    mod_dir.mkdir()
    mod_name = "_test_export_asm_only"
    (mod_dir / f"{mod_name}.py").write_text(
        "from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox\n"
        "from vibe_cading.geometry import Assembly, Solid\n"
        "from vibe_cading.print_settings import resolve_profile\n"
        "CALLS = {'count': 0}\n"
        "class AsmOnly:\n"
        "    def to_assembly(self):\n"
        "        CALLS['count'] += 1\n"
        "        _p = resolve_profile(None)\n"
        "        b1 = Solid(BRepPrimAPI_MakeBox(5.0, 5.0, 3.0).Shape())\n"
        "        b2 = Solid(BRepPrimAPI_MakeBox(3.0, 3.0, 3.0).Shape()).translate((0.0, 0.0, 4.0))\n"
        "        return Assembly('AsmOnly').add(b1, name='Lower', color='steelblue').add(b2, name='Upper', color='gold')\n"
        "    def assembly_pieces(self):\n"
        "        return self.to_assembly().assembly_pieces()\n"
        "class DualSourceAsm:\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape())\n"
        "    def to_assembly(self):\n"
        "        return Assembly('DualSourceAsm').add(\n"
        "            Solid(BRepPrimAPI_MakeBox(2.0, 2.0, 2.0).Shape()),\n"
        "            name='Small',\n"
        "            color='crimson',\n"
        "        )\n"
        "    def assembly_pieces(self):\n"
        "        return self.to_assembly().assembly_pieces()\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        out_only = tmp_path / "asm_only.3mf"
        assert export.main([f"{mod_name}.AsmOnly", "--profile", "petg", "--out", str(out_only)]) == 0
        assert [o["name"] for o in inspect_3mf(out_only)["objects"]] == ["Lower", "Upper"]
        assert sys.modules[mod_name].CALLS["count"] == 1
        only_intent = read_3mf_intent(out_only)
        assert only_intent is not None
        assert only_intent.tolerances.profile_name == "petg"
        assert only_intent.tolerances.applied is True

        # Dual-contract class: STL, 3MF mesh, and 3MF intent geometry_ref all reflect to_assembly()
        out_dual_3mf = tmp_path / "dual.3mf"
        out_dual_stl = tmp_path / "dual.stl"
        assert export.main([f"{mod_name}.DualSourceAsm", "--out", str(out_dual_3mf)]) == 0
        assert export.main([f"{mod_name}.DualSourceAsm", "--out", str(out_dual_stl)]) == 0

        dual_info = inspect_3mf(out_dual_3mf)
        assert [o["name"] for o in dual_info["objects"]] == ["Small"]
        assert dual_info["objects"][0]["bbox_mm"]["max"] == pytest.approx([2.0, 2.0, 2.0], abs=1e-3)
        dual_intent = read_3mf_intent(out_dual_3mf)
        assert dual_intent is not None and dual_intent.geometry_ref is not None
        assert dual_intent.geometry_ref.bbox_max_mm == pytest.approx((2.0, 2.0, 2.0), abs=1e-3)

        # Verify STL binary vertices max X == 2.0 (not 10.0)
        import struct

        stl_raw = out_dual_stl.read_bytes()
        n_tris = struct.unpack_from("<I", stl_raw, 80)[0]
        xs = []
        for i in range(n_tris):
            off = 84 + i * 50
            for v in range(3):
                vx = struct.unpack_from("<f", stl_raw, off + 12 + v * 12)[0]
                xs.append(vx)
        assert max(xs) == pytest.approx(2.0, abs=1e-3)
    finally:
        sys.modules.pop(mod_name, None)
