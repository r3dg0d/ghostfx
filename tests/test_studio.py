"""GhostFX Studio is a pure configuration preview, not a renderer/client."""

import hashlib
import json
import os
import zipfile

import pytest

from ghostfx import build, meta, presets
from ghostfx.cli import main
from ghostfx.meta import MetaError
from ghostfx.studio import BUNDLE_BYTE_LIMIT


def test_studio_explicit_preset_is_typed_and_never_reads_desktop(monkeypatch, tmp_path, capsys):
    def forbid():
        pytest.fail("Studio read implicit user state or Ghostty config")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    preset = tmp_path / "explicit.toml"
    preset.write_text('''[shader]
name = "ender-portal"
base = "subtle"
quality = "eco"
reduced_motion = true
[colors]
primary = "#aa33f1"
[params]
depth = 1.25
''')
    args = ["studio", "--preset", str(preset), "--set", "intensity=4.5e-1", "--no-distort"]
    assert main([*args, "--json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["schema"] == "ghostfx.studio/1"
    assert preview["shader"] == "ender-portal"
    values = preview["parameters"]
    assert values["QUALITY"]["value"] == 0 and values["QUALITY"]["choices"]["eco"] == 0
    assert values["REDUCED_MOTION"]["value"] is True
    assert values["DISTORT_TEXT"]["value"] is False
    assert values["COLORSPACE"]["value"] == 0
    assert values["INTENSITY"]["value"] == 0.45
    assert values["DEPTH"]["value"] == 1.25
    assert preview["colors"]["PRIMARY"] == "#AA33F1"
    assert main([*args, "--glsl"]) == 0
    source = capsys.readouterr().out
    assert hashlib.sha256(source.encode()).hexdigest() == preview["glsl_sha256"]
    assert "#define P_DEPTH 1.25" in source
    assert "#define GFX_INTENSITY 0.45" in source


@pytest.mark.parametrize(("key", "value", "error"), [
    ("quality", "1.5", "whole number"),
    ("reduced_motion", "0.5", "true/false or 0/1"),
    ("intensity", "on", "needs a number"),
    ("intensity", "nan", "must be finite"),
    ("intensity", "loud", "needs a number"),
    ("primary", "#AGB123", "#RRGGBB"),
    ("primary", "13", "#RRGGBB"),
    ("missing", "#RRGGBB", "has no parameter"),
])
def test_invalid_studio_controls_return_diagnostic_without_output(capsys, key, value, error):
    assert main(["studio", "ender-portal", "--set", f"{key}={value}", "--json"]) == 1
    output = capsys.readouterr()
    assert not output.out and error in output.err and "Traceback" not in output.err


@pytest.mark.parametrize(("text", "message"), [
    ('shader = "ender-portal"', "[shader] must be a table"),
    ('[shader]\nname = 12', "name must be a non-empty string"),
    ('[shader]\nname = "ender-portal"\nbase = []', "base must be a non-empty string"),
    ('[shader]\nname = "ender-portal"\n[params]\nreadability = 1', "not [params]"),
    ('[shader]\nname = "ender-portal"\n[palette]\nx = 1', "unknown table or key"),
    ('[shader]\nname = "ender-portal"\n[colors]\nprimary = 3\nPRIMARY = 5', "duplicate colour"),
])
def test_malformed_preset_tables_are_rejected(text, message):
    with pytest.raises(MetaError) as exc:
        presets.parse_preset(text)
    assert message in str(exc.value)


def test_studio_validates_file_even_if_override_would_mask_error(tmp_path, capsys):
    path = tmp_path / "invalid.toml"
    path.write_text('[shader]\nname = "ender-portal"\nquality = 1.5')
    assert main(["studio", "--preset", str(path), "--quality", "eco"]) == 1
    assert "whole number" in capsys.readouterr().err


def test_explicit_colorspace_can_reproduce_export_build(capsys):
    assert main(["studio", "ender-portal", "--colorspace", "linear", "--legacy", "--glsl"]) == 0
    assert capsys.readouterr().out == build.build_shader(meta.find("ender-portal"),
                                                        overrides={"COLORSPACE": 2}, legacy=True)


def test_proof_passes_exact_resolved_source_to_offline_renderer(monkeypatch, tmp_path, capsys):
    import os

    from ghostfx import render

    Image = pytest.importorskip("PIL.Image")
    calls = []

    class Renderer:
        def __init__(self, source, w, h, linear, terminal_image):
            calls.append(source)
            assert (w, h) == (480, 270)
            assert terminal_image.size == (w, h)
            assert os.environ["GHOSTFX_GL_BACKEND"] == "egl"
            assert os.environ["GHOSTFX_REQUIRE_GL_RENDERER"] == "llvmpipe"
            assert os.environ["LIBGL_ALWAYS_SOFTWARE"] == "1"
            assert not linear
            self.ctx = type("Context", (), {"info": {"GL_RENDERER": "llvmpipe test"}})()

        def image(self, time):
            assert time == 2.75
            return Image.new("RGB", (480, 270), "#cc00aa")

        def release(self):
            calls.append("release")

    monkeypatch.setattr(render, "Renderer", Renderer)
    monkeypatch.setenv("GHOSTFX_GL_BACKEND", "original")
    target = tmp_path / "proof.png"
    assert main(["studio", "ender-portal", "--colorspace", "native", "--proof",
                 str(target), "--proof-time", "2.75", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert hashlib.sha256(calls[0].encode()).hexdigest() == report["glsl_sha256"]
    assert calls[1] == "release"
    assert os.environ["GHOSTFX_GL_BACKEND"] == "original"
    with Image.open(target) as sheet:
        assert sheet.size == (996, 318)
        assert sheet.getpixel((505, 37)) == (204, 0, 170)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == report["visual_proof"]["sha256"]


@pytest.mark.parametrize("options,message", [
    (["--proof-time", "1"], "requires --proof"),
    (["--glsl", "--proof", "ignored.png"], "cannot be combined"),
    (["--proof-time", "nan", "--proof", "ignored.png"], "between 0 and 60"),
])
def test_visual_proof_invalid_arguments_fail_without_artifact(capsys, options, message):
    assert main(["studio", "ender-portal", *options]) == 1
    report = capsys.readouterr()
    assert message in report.err and not report.out


def test_visual_proof_does_not_replace_existing_output(tmp_path, capsys):
    target = tmp_path / "existing.png"
    target.write_bytes(b"original")
    assert main(["studio", "ender-portal", "--proof", str(target)]) == 1
    assert "no file is overwritten" in capsys.readouterr().err
    assert target.read_bytes() == b"original"


def test_save_resolved_preset_roundtrips_with_literals_and_no_profile_access(monkeypatch, tmp_path, capsys):
    import tomllib

    def forbid():
        pytest.fail("Studio read implicit user state or Ghostty config")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    target = tmp_path / "resolved.toml"
    assert main(["studio", "ender-portal", "--preset", "subtle", "--palette", "arctic-ice",
                 "--quality", "eco", "--colorspace", "linear", "--no-distort", "--reduced-flash",
                 "--set", "depth=1.25", "--set", "primary=#112233", "--save-preset", str(target),
                 "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    exported = tomllib.loads(target.read_text())
    assert exported["shader"]["base"] == "subtle"
    assert exported["shader"]["quality"] == 0
    assert exported["shader"]["colorspace"] == 2
    assert exported["shader"]["distort_text"] is False
    assert exported["shader"]["reduced_flash"] is True
    assert "palette" not in exported["shader"]
    assert exported["colors"]["primary"] == "#112233"
    assert exported["params"]["depth"] == 1.25
    assert hashlib.sha256(target.read_bytes()).hexdigest() == report["saved_preset"]["sha256"]
    assert report["saved_preset"]["exact_glsl_roundtrip"]
    assert main(["studio", "--preset", str(target), "--glsl"]) == 0
    assert hashlib.sha256(capsys.readouterr().out.encode()).hexdigest() == report["glsl_sha256"]


@pytest.mark.parametrize(("extra", "error"), [
    (["--legacy"], "cannot encode --legacy"),
    (["--glsl"], "cannot be combined"),
    (["--proof", "ignore.png"], "cannot be combined"),
    (["--set", "depth=900"], "outside"),
])
def test_save_preset_invalid_requests_leave_destination_absent(tmp_path, capsys, extra, error):
    target = tmp_path / "new.toml"
    assert main(["studio", "ender-portal", "--save-preset", str(target), *extra]) == 1
    assert error in capsys.readouterr().err
    assert not target.exists()


def test_save_preset_never_clobbers_existing_paths(tmp_path, capsys):
    target = tmp_path / "preset.toml"
    target.write_bytes(b"original preset")
    request = ["studio", "ender-portal", "--save-preset", str(target)]
    assert main(request) == 1
    assert "no file is overwritten" in capsys.readouterr().err
    assert target.read_bytes() == b"original preset"
    target.unlink()
    target.symlink_to(tmp_path / "missing.toml")
    assert main(request) == 1
    assert target.is_symlink() and not (tmp_path / "missing.toml").exists()


def test_save_preset_loses_concurrent_publish_without_overwrite(tmp_path, capsys, monkeypatch):
    from ghostfx import studio

    target = tmp_path / "preset.toml"
    link = studio.os.link

    def concurrent_save(source, destination, **kwargs):
        destination.write_bytes(b"other writer")
        return link(source, destination, **kwargs)

    monkeypatch.setattr(studio.os, "link", concurrent_save)
    assert main(["studio", "ender-portal", "--save-preset", str(target)]) == 1
    assert "appeared during save" in capsys.readouterr().err
    assert target.read_bytes() == b"other writer"
    assert list(tmp_path.iterdir()) == [target]


def test_accessibility_advisories_use_effective_source_and_literal_palette_without_desktop(monkeypatch, capsys):
    def forbid():
        pytest.fail("Studio accessibility read implicit user state or Ghostty config")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    args = ["studio", "vhs-horror", "--accessibility", "--json", "--set", "speed=0",
            "--reduced-motion", "--reduced-flash", "--no-distort", "--high-readability",
            "--set", "foreground=#000000", "--set", "background=#000000"]
    assert main(args) == 0
    preview = json.loads(capsys.readouterr().out)
    data = preview["accessibility"]
    assert preview["shader_declarations"]["flashing"]
    assert data["controls"]["SPEED"] == 0 and data["controls"]["READABILITY"] == 1
    assert data["controls"]["REDUCED_FLASH"] and not data["controls"]["DISTORT_TEXT"]
    assert data["palette_comparison"]["ratio"] == 1 and data["palette_comparison"]["below_reference"]
    assert "iTime" in data["authored_time_inputs"]
    codes = {item["code"] for item in data["findings"]}
    assert codes == {"palette-low-contrast", "direct-time-input", "declared-flashing"}
    assert "not an accessibility" in data["limitation"]


def test_accessibility_token_review_ignores_comments_and_reference_ratio_is_exact(monkeypatch, capsys):
    from dataclasses import replace

    shader = replace(meta.find("ender-portal"), body="// iTime\n/* iFrame and GFX_TIME_FOCUS */\nfloat static_clock = 1.0;\n")
    monkeypatch.setattr(meta, "find", lambda _id: shader)
    assert main(["studio", "ender-portal", "--accessibility", "--json", "--set", "foreground=#ffffff",
                 "--set", "background=#000000", "--no-distort", "--reduced-motion", "--high-readability"]) == 0
    data = json.loads(capsys.readouterr().out)["accessibility"]
    assert data["palette_comparison"]["ratio"] == 21
    assert not data["palette_comparison"]["below_reference"]
    assert data["authored_time_inputs"] == []
    assert data["findings"] == []


@pytest.mark.parametrize("incompatible", [["--glsl"], ["--proof", "not-created.png"]])
def test_accessibility_is_a_source_only_action(capsys, incompatible):
    assert main(["studio", "vhs-horror", "--accessibility", *incompatible]) == 1
    report = capsys.readouterr()
    assert "source-only report" in report.err and not report.out


def test_editor_writes_private_offline_html_only_to_new_path(monkeypatch, tmp_path, capsys):
    import base64
    import re
    import stat

    def forbid():
        pytest.fail("editor read desktop or implicit presets")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    dest = tmp_path / "studio.html"
    args = ["studio", "ender-portal", "--editor", str(dest), "--json"]
    assert main(args) == 0
    data = json.loads(capsys.readouterr().out)
    content = dest.read_text()
    assert data["editor"]["executes_shader"] is False
    assert stat.S_IMODE(dest.stat().st_mode) == 0o600
    model = json.loads(re.search(r'id="model">(.*?)</script>', content, re.S)[1])
    assert model["shader"] == "ender-portal"
    assert model["parameters"]["DEPTH"] == data["parameters"]["DEPTH"]
    assert model["colors"] == data["colors"]
    script = content.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in content
    assert "default-src 'none'" in content
    assert '<p id="status" role="status">' in content
    assert '<textarea id="output" rows="10" aria-describedby="status" readonly>' in content
    assert main(args) == 1
    assert "no file is overwritten" in capsys.readouterr().err
    assert dest.read_text() == content


@pytest.mark.parametrize("conflict", [("--glsl",), ("--legacy",), ("--proof", "test.png"), ("--save-preset", "test.toml")])
def test_editor_refuses_ambiguous_mode(tmp_path, capsys, conflict):
    dest = tmp_path / "studio.html"
    assert main(["studio", "ender-portal", "--editor", str(dest), *conflict]) == 1
    assert "--editor cannot be combined" in capsys.readouterr().err
    assert not dest.exists()


def test_ghostty_bundle_is_exact_reproducible_and_never_clobbers(tmp_path, capsys, monkeypatch):
    def forbid():
        pytest.fail("Studio read implicit user state or Ghostty config")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    args = ["studio", "ender-portal", "--preset", "subtle", "--legacy"]
    assert main([*args, "--glsl"]) == 0
    reference = capsys.readouterr().out.encode()
    assert main([*args, "--json", "--ghostty-bundle", str(first)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert main([*args, "--ghostty-bundle", str(second)]) == 0
    capsys.readouterr()
    raw = first.read_bytes()
    assert raw == second.read_bytes()
    assert first.stat().st_mode & 0o777 == 0o600
    assert report["ghostty_bundle"]["sha256"] == hashlib.sha256(raw).hexdigest()
    with zipfile.ZipFile(first) as z:
        assert z.namelist() == ["ghostty.conf", "shader.glsl", "manifest.json"]
        assert z.read("shader.glsl") == reference
        assert b"custom-shader = ./shader.glsl\n" in z.read("ghostty.conf")
        assert str(tmp_path).encode() not in b"".join(z.read(name) for name in z.namelist())
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["legacy"] is True
        assert manifest["sha256"] == {
            member: hashlib.sha256(z.read(member)).hexdigest() for member in ("ghostty.conf", "shader.glsl")
        } == report["ghostty_bundle"]["files"]
    assert main([*args, "--ghostty-bundle", str(first)]) == 1
    assert "no file is overwritten" in capsys.readouterr().err
    assert first.read_bytes() == raw
    dangling = tmp_path / "dangling.zip"
    dangling.symlink_to(tmp_path / "missing.zip")
    assert main([*args, "--ghostty-bundle", str(dangling)]) == 1
    assert dangling.is_symlink() and not dangling.exists()


@pytest.mark.parametrize("modifier", ["--glsl", "--save-preset", "--proof", "--editor"])
def test_ghostty_bundle_rejects_combined_output_actions(tmp_path, capsys, modifier):
    target = tmp_path / "new.zip"
    extra = [modifier] if modifier == "--glsl" else [modifier, str(tmp_path / "conflict")]
    assert main(["studio", "ender-portal", "--ghostty-bundle", str(target), *extra]) == 1
    assert "cannot be combined" in capsys.readouterr().err
    assert not target.exists() and list(tmp_path.iterdir()) == []


def test_verify_ghostty_bundle_requires_independent_digest_and_leaves_bundle_untouched(tmp_path, capsys, monkeypatch):
    target = tmp_path / "bundle.zip"
    assert main(["studio", "ender-portal", "--ghostty-bundle", str(target)]) == 0
    capsys.readouterr()
    original = target.read_bytes()
    digest = hashlib.sha256(original).hexdigest()

    def forbid():
        pytest.fail("bundle verification read implicit GhostFX or Ghostty settings")

    monkeypatch.setattr(presets, "user_presets", forbid)
    monkeypatch.setattr("ghostfx.cli.ghostty_config_path", forbid)
    verify = ["studio-verify-bundle", str(target), "--sha256"]
    assert main([*verify, digest, "--json"]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["sha256"] == digest
    assert receipt["shader"] == "ender-portal"
    assert receipt["legacy"] is False
    assert str(tmp_path) not in json.dumps(receipt)
    assert main([*verify, "0" * 64]) == 1
    assert "trusted SHA-256" in capsys.readouterr().err
    assert target.read_bytes() == original and list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("change", ["append-member", "shader", "config", "invalid-manifest"])
def test_verify_ghostty_bundle_rejects_invalid_layout_or_contents(tmp_path, capsys, change):
    target = tmp_path / "bundle.zip"
    assert main(["studio", "ender-portal", "--ghostty-bundle", str(target)]) == 0
    capsys.readouterr()
    with zipfile.ZipFile(target) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    if change == "append-member":
        files["extra.txt"] = b"extra"
    if change == "shader":
        files["shader.glsl"] += b"// edit\n"
    if change == "config":
        files["ghostty.conf"] += b"# edit\n"
        manifest = json.loads(files["manifest.json"])
        manifest["sha256"]["ghostty.conf"] = hashlib.sha256(files["ghostty.conf"]).hexdigest()
        files["manifest.json"] = json.dumps(manifest).encode()
    if change == "invalid-manifest":
        files["manifest.json"] = b"[]"
    with zipfile.ZipFile(target, "w") as archive:
        for name, payload in files.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, payload)
    changed = target.read_bytes()
    asserted_digest = hashlib.sha256(changed).hexdigest()
    assert main(["studio-verify-bundle", str(target), "--sha256", asserted_digest, "--json"]) == 1
    result = capsys.readouterr()
    assert "could not verify Ghostty bundle" in result.err
    assert result.out == ""
    assert target.read_bytes() == changed


def test_verify_ghostty_bundle_rejects_oversized_and_nonregular_input(tmp_path, capsys):
    target = tmp_path / "bundle.zip"
    verify = ["studio-verify-bundle", str(target), "--sha256", "0" * 64]
    with target.open("wb") as stream:
        stream.truncate(BUNDLE_BYTE_LIMIT + 1)
    assert main(verify) == 1
    assert "exceeds 4 MiB" in capsys.readouterr().err
    target.unlink()
    os.mkfifo(target)
    assert main(verify) == 1
    assert "expected a regular bundle file" in capsys.readouterr().err
