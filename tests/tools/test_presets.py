# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the layered declarative preset registry (stdlib-only)."""

from __future__ import annotations

import pytest

from vibe_cading.tools import presets


def test_load_and_overlay_merge(tmp_path):
    """Local entries override public entries on matching IDs; pinned_profile derived."""
    pub = tmp_path / "public.toml"
    usr = tmp_path / "user.toml"
    pub.write_text(
        """
[presets.beam]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
description = "Public 5-stud beam"
tags = ["lego", "example"]
format = "step"
backend = "cadquery"
[presets.beam.params]
length_in_studs = 5

[presets.esc]
model = "vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount"
tags = ["rc"]
[presets.esc.params]
material = "petg"
""".lstrip(),
        encoding="utf-8",
    )
    usr.write_text(
        """
[presets.beam]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
description = "My custom beam"
tags = ["lego", "mine"]
format = "stl"
backend = "cadquery"
[presets.beam.params]
length_in_studs = 7
profile = "bambu_p1s__petg"

[presets.clip]
model = "vibe_cading.mechanical.enclosures.cable_clip.CableClip"
backend = "build123d"
format = "3mf"
profile = "bambu_p1s__tpu72d"
tags = ["enclosure"]
""".lstrip(),
        encoding="utf-8",
    )

    merged = presets.load_presets(public_path=pub, user_path=usr)
    assert set(merged) == {"beam", "esc", "clip"}
    assert merged["beam"]["source"] == "local"
    assert merged["beam"]["format"] == "stl"
    assert merged["beam"]["backend"] == "cadquery"
    assert merged["beam"]["params"]["length_in_studs"] == 7
    assert merged["beam"]["profile"] is None
    assert merged["beam"]["pinned_profile"] == "bambu_p1s__petg"
    assert merged["esc"]["source"] == "public"
    assert merged["esc"]["backend"] == "build123d"
    assert merged["esc"]["profile"] is None
    assert merged["esc"]["pinned_profile"] == "petg"
    assert merged["clip"]["backend"] == "build123d"
    assert merged["clip"]["profile"] == "bambu_p1s__tpu72d"
    assert merged["clip"]["pinned_profile"] is None

    # Filtering by source="public" omits entries shadowed by local overrides.
    pub_only = presets.list_presets(source="public", public_path=pub, user_path=usr)
    assert [e["id"] for e in pub_only] == ["esc"]

    local_only = presets.list_presets(source="local", public_path=pub, user_path=usr)
    assert [e["id"] for e in local_only] == ["beam", "clip"]

    bd_only = presets.list_presets(backend="build123d", public_path=pub, user_path=usr)
    assert [e["id"] for e in bd_only] == ["clip", "esc"]

    cq_only = presets.list_presets(backend="cadquery", public_path=pub, user_path=usr)
    assert [e["id"] for e in cq_only] == ["beam"]

    tag_hit = presets.list_presets(tag="MINE", public_path=pub, user_path=usr)
    assert [e["id"] for e in tag_hit] == ["beam"]

    query_hit = presets.list_presets(query="custom", public_path=pub, user_path=usr)
    assert [e["id"] for e in query_hit] == ["beam"]

    assert presets.get_preset("clip", public_path=pub, user_path=usr)["backend"] == "build123d"
    with pytest.raises(KeyError):
        presets.get_preset("missing_id", public_path=pub, user_path=usr)


@pytest.mark.parametrize(
    "bad_toml",
    [
        '[presets."bad id"]\nmodel = "a.B"\n',
        '[presets.x]\nmodel = "NoDot"\n',
        '[presets.x]\nmodel = "a.B"\nformat = "obj"\n',
        '[presets.x]\nmodel = "a.B"\nbackend = "blender"\n',
        '[presets.x]\nmodel = "a.B"\ntags = "not_a_list"\n',
        '[presets.x]\nmodel = "a.B"\nprofile = ""\n',
        '[presets.x]\nmodel = "a.B"\nprofile = 123\n',
        '[presets.x]\nmodel = "a.B"\nparams = [1, 2]\n',
        'presets = "not_a_table"\n',
    ],
)
def test_schema_validation_rejects_malformed_manifests(tmp_path, bad_toml):
    bad = tmp_path / "bad.toml"
    bad.write_text(bad_toml, encoding="utf-8")
    with pytest.raises(ValueError):
        presets.load_presets(public_path=bad, include_local=False)


def test_missing_file_semantics(tmp_path, monkeypatch):
    """Explicit missing paths fail loudly; absent default manifests return {}."""
    missing = tmp_path / "does_not_exist.toml"
    with pytest.raises(FileNotFoundError):
        presets.load_presets(public_path=missing, include_local=False)
    with pytest.raises(FileNotFoundError):
        presets.load_presets(include_public=False, user_path=missing)

    monkeypatch.setenv("VIBE_PRESETS_PATH", str(missing))
    with pytest.raises(FileNotFoundError):
        presets.load_presets(include_public=False, include_local=True)

    # Absent default public manifest (e.g. wheel-only install) returns {}.
    monkeypatch.setenv("VIBE_PRESETS_PATH", "")
    monkeypatch.setattr(presets, "DEFAULT_PUBLIC_MANIFEST", missing)
    monkeypatch.setattr(presets, "resolve_user_config_dir", lambda _root: None)
    assert presets.load_presets() == {}
