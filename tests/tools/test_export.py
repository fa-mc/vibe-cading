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

"""Tests for the on-demand exporter CLI (``vibe_cading/tools/export.py``)."""

from __future__ import annotations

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
""".lstrip(),
        encoding="utf-8",
    )

    rc = export.main(["--list", "--user-config", str(usr), "--backend", "build123d", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert {e["id"] for e in payload} == {"cable_clip", "my_clip"}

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


def test_export_preset_cadquery_step_stl_and_pinned_warning(tmp_path, capsys):
    pytest.importorskip("cadquery")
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
