from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ghostfx import presets
from ghostfx.cli import main


def preset(path: Path, *, shader="ender-portal", speed="1.0", foreground="#FFFFFF", background="#000000"):
    path.write_text(f'[shader]\nname = "{shader}"\nspeed = {speed}\n'
                    f'[colors]\nforeground = "{foreground}"\nbackground = "{background}"\n')
    return str(path)


def test_exact_comparison_is_path_free_and_does_not_use_implicit_settings(tmp_path, monkeypatch, capsys):
    def forbid():
        pytest.fail("comparison must not access implicit presets or Ghostty")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    first = preset(tmp_path / "private-baseline.toml")
    second = preset(tmp_path / "private-candidate.toml", speed="0.0", foreground="#000000")
    out = tmp_path / "preview.html"
    args = ["studio-compare", first, second, "--html", str(out), "--json"]
    assert main(args) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert data["schema"] == "ghostfx.studio-compare/1"
    assert data["changed_controls"] == [{"name": "SPEED", "type": "float", "before": 1.0, "after": 0.0}]
    assert data["changed_colors"] == [{"name": "FOREGROUND", "type": "color", "before": "#FFFFFF", "after": "#000000"}]
    assert data["before"]["accessibility"]["palette_comparison"]["ratio"] == 21.0
    assert data["after"]["accessibility"]["palette_comparison"]["ratio"] == 1.0
    assert not data["same_glsl"]
    assert "private-" not in output
    raw = out.read_bytes()
    assert b"default-src 'none'" in raw and b"<script" not in raw and b"private-" not in raw
    assert main(args) == 1
    assert "no file is overwritten" in capsys.readouterr().err
    assert out.read_bytes() == raw


@pytest.mark.parametrize(("left", "right", "same"), [("1.0", "1.0", True), ("1.0", "1.0000001", True), ("0.0", "-0.0", False)])
def test_controls_and_exact_glsl_distinguish_rounding_and_signed_zero(tmp_path, capsys, left, right, same):
    first = preset(tmp_path / "first.toml", speed=left)
    second = preset(tmp_path / "second.toml", speed=right)
    assert main(["studio-compare", first, second, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["same_glsl"] == same
    assert bool(data["changed_controls"]) == (left != right)


def test_bad_candidate_never_publishes(tmp_path, capsys):
    first = preset(tmp_path / "before.toml")
    second = tmp_path / "candidate.toml"
    out = tmp_path / "comparison.html"
    cmd = ["studio-compare", first, str(second), "--json", "--html", str(out)]
    preset(second, shader="vhs-horror")
    assert main(cmd) == 1
    assert "same shader" in capsys.readouterr().err
    second.write_bytes(b"x" * (presets.MAX_PRESET_BYTES + 1))
    assert main(cmd) == 1
    assert "exceeds" in capsys.readouterr().err
    second.unlink()
    os.mkfifo(second)
    assert main(cmd) == 1
    assert "not a regular file" in capsys.readouterr().err
    assert not out.exists()
