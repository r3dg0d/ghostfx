"""Offline Studio exports for explicitly selected and resolved shader builds."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import stat
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

from .meta import COMMON_PARAMS, Shader

WIDTH, HEIGHT = 480, 270
BUNDLE_SCHEMA = "ghostfx.ghostty-bundle/1"
BUNDLE_FILES = ("ghostty.conf", "shader.glsl")
BUNDLE_BYTE_LIMIT = 4 * 1024 * 1024
BUNDLE_CONFIG = b"""# Standalone GhostFX Studio bundle. Keep shader.glsl beside this file.
gtk-single-instance = false
shell-integration = none
custom-shader = ./shader.glsl
custom-shader-animation = false
"""


def _luminance(hex_color: str) -> float:
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in channels]
    return sum(channel * weight for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))


def accessibility_review(shader: Shader, parameters: dict, colors: dict) -> dict:
    """Evaluate literal controls and authored source only, never rendered output."""
    body = re.sub(r"/\*.*?\*/|//[^\n]*", " ", shader.body, flags=re.DOTALL)
    time_inputs = sorted(set(re.findall(r"\b(?:iTime|iTimeDelta|iTimeFocus|iFrame|iFrameRate|iDate|GFX_TIME_FOCUS)\b", body)))
    foreground = colors["FOREGROUND"]
    background = colors["BACKGROUND"]
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    ratio = (lighter + 0.05) / (darker + 0.05)

    controls = {key: parameters[key]["value"] for key in
                ("INTENSITY", "READABILITY", "DISTORT_TEXT", "SPEED", "REDUCED_MOTION", "REDUCED_FLASH")}
    findings = []
    if ratio < 4.5:
        findings.append({"code": "palette-low-contrast",
                         "message": "This literal foreground/background pair is below the 4.5:1 reference. Try higher-contrast colors."})
    if controls["READABILITY"] < 1:
        findings.append({"code": "text-protection",
                         "message": "Text protection is below maximum. Try --high-readability and review the resolved settings."})
    if shader.distorts_text and controls["DISTORT_TEXT"]:
        findings.append({"code": "text-distortion",
                         "message": "The shader declares text distortion and it is enabled. Try --no-distort or a background effect."})
    if shader.animated and controls["SPEED"] > 0 and not controls["REDUCED_MOTION"]:
        findings.append({"code": "motion",
                         "message": "Animation is declared and the reduced-motion helper is off. Try --reduced-motion or a static effect."})
    if time_inputs:
        findings.append({"code": "direct-time-input",
                         "message": "Authored source reads time or frame input directly. Helper controls alone do not prove motion stops or slows."})
    if shader.flashing:
        msg = "The shader is declared flashing; reduced-flash settings do not establish photosensitivity safety."
        if not controls["REDUCED_FLASH"]:
            msg += " Consider choosing a shader not tagged flashing."
        findings.append({"code": "declared-flashing", "message": msg})

    return {
        "scope": "literal palette, resolved controls, and authored shader source only",
        "palette_comparison": {
            "foreground": foreground, "background": background,
            "ratio": round(ratio, 4), "reference_ratio": 4.5, "below_reference": ratio < 4.5,
        },
        "controls": controls,
        "authored_time_inputs": time_inputs,
        "findings": findings,
        "limitation": "No rendered glyph contrast, flicker or motion measurement. This is not an accessibility or photosensitivity certification.",
    }

@contextmanager
def software_egl():
    """Do not use the active window's OpenGL context or accept a hardware renderer."""
    overrides = {"GHOSTFX_GL_BACKEND": "egl", "LIBGL_ALWAYS_SOFTWARE": "1",
                 "GALLIUM_DRIVER": "llvmpipe", "GHOSTFX_REQUIRE_GL_RENDERER": "llvmpipe"}
    previous = {key: os.environ.get(key) for key in overrides}
    try:
        os.environ.update(overrides)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _font():
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=15)
    except TypeError:  # Pillow 10.0 lacks the embedded font size option.
        return ImageFont.load_default()


def fixture():
    """Make a stable, intentionally synthetic terminal, never from screen capture."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (WIDTH, HEIGHT), "#171b27")
    # Draw embedded-font glyphs without loading user fonts.
    draw = ImageDraw.Draw(image)
    font = _font()
    draw.rounded_rectangle((14, 16, WIDTH - 14, HEIGHT - 16), 12, fill="#0e121a", outline="#45516c")
    draw.line((15, 50, WIDTH - 15, 50), fill="#45516c")
    for index, color in enumerate(("#ff7198", "#ffd586", "#8bf5c0")):
        x = 31 + index * 17
        draw.ellipse((x, 29, x + 9, 38), fill=color)
    draw.text((95, 23), "Synthetic terminal", font=font, fill="#afbdd8")
    lines = [
        ("dev@fixture:~$ ghostfx studio", "#8bf5c0"),
        ("Rendering an offline colour and text sample", "#d9e1f2"),
        ("Aa Bb Cc  0123456789  [] {} <>  !? / +", "#d9e1f2"),
        ("warning: representative amber status text", "#ffd586"),
        ("success: representative green status text", "#8bf5c0"),
        ("dev@fixture:~$ _", "#96baff"),
    ]
    for index, (line, color) in enumerate(lines):
        draw.text((31, 69 + index * 26), line, font=font, fill=color)
    return image


def render_proof(path: Path, source: str, *, time: float, linear: bool) -> dict:
    if not math.isfinite(time) or not 0 <= time <= 60:
        raise ValueError("proof time must be between 0 and 60 seconds")
    if path.suffix.lower() != ".png" or os.path.lexists(path):
        raise ValueError("choose an unused PNG path; no file is overwritten")
    if not path.parent.is_dir():
        raise ValueError("the proof output directory must already exist")

    from PIL import Image, ImageDraw

    from .render import Renderer

    input_image = fixture()
    try:
        with software_egl():
            renderer = Renderer(source, WIDTH, HEIGHT, linear=linear, terminal_image=input_image)
            try:
                output_image = renderer.image(time)
                renderer_name = renderer.ctx.info["GL_RENDERER"]
            finally:
                renderer.release()
    except Exception as exc:
        raise RuntimeError(f"llvmpipe EGL render failed: {exc}") from exc

    gap, header = 12, 36
    sheet = Image.new("RGB", (WIDTH * 2 + gap * 3, HEIGHT + header + gap), "#202634")
    sheet.paste(input_image, (gap, header))
    sheet.paste(output_image, (gap * 2 + WIDTH, header))
    draw = ImageDraw.Draw(sheet)
    font = _font()
    draw.text((gap, 9), "Synthetic terminal / unshaded", font=font, fill="#eeeef7")
    draw.text((gap * 2 + WIDTH, 9), f"Resolved shader / t={time:g}s", font=font, fill="#eeeef7")
    with tempfile.TemporaryDirectory(prefix=".ghostfx-proof-", dir=path.parent) as temp:
        pending = Path(temp) / "proof.png"
        sheet.save(pending, format="PNG")
        sha = hashlib.sha256(pending.read_bytes()).hexdigest()
        try:
            os.link(pending, path, follow_symlinks=False)
        except FileExistsError as exc:
            raise ValueError("proof path appeared during rendering; refusing to overwrite") from exc
    return {
        "output": str(path),
        "renderer": renderer_name,
        "time_seconds": time,
        "fixture": "synthetic-terminal",
        "size": [sheet.width, sheet.height],
        "sha256": sha,
        "limitation": "Single offscreen software frame; not Ghostty output, FPS, or a readability guarantee.",
    }


def save_resolved_preset(
    path: Path, shader: Shader, base: str, values: dict, colors: dict, expected_glsl: str,
) -> dict:
    """Persist all resolved controls as standalone TOML, proving exact source on reload."""
    from .build import build_shader
    from .presets import parse_preset

    lines = ["# Standalone GhostFX Studio preset (not a Ghostty config).", "[shader]",
             f"name = {json.dumps(shader.id)}", f"base = {json.dumps(base)}"]

    def literal(kind, value) -> str:
        if kind == "bool" and not (value == 0 and math.copysign(1.0, value) < 0):
            value = bool(value)
        elif kind == "int":
            value = int(value)
        return json.dumps(value, allow_nan=False)

    for key, (kind, value) in values.items():
        if key in COMMON_PARAMS:
            lines.append(f"{key.lower()} = {literal(kind, value)}")
    lines += ["", "[colors]"]
    lines.extend(f"{key.lower()} = {json.dumps(value)}" for key, value in colors.items())
    extra = {key: item for key, item in values.items() if key not in COMMON_PARAMS}
    if extra:
        lines += ["", "[params]"]
        lines.extend(f"{key.lower()} = {literal(kind, value)}" for key, (kind, value) in extra.items())
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    reloaded = parse_preset(raw.decode("utf-8"))
    rebuilt = build_shader(shader, reloaded.base, reloaded.overrides)
    if reloaded.shader != shader.id or rebuilt != expected_glsl:
        raise ValueError("saved preset would change the rebuilt GLSL; no file was written")

    publish_studio_file(path, ".toml", raw)
    return {"output": str(path), "format": "ghostfx-preset-toml",
            "sha256": hashlib.sha256(raw).hexdigest(), "exact_glsl_roundtrip": True}


def save_ghostty_bundle(path: Path, source: str, *, shader: str, legacy: bool) -> dict:
    """Publish exact GLSL and a relocatable Ghostty config without loading any user settings."""
    glsl = source.encode("utf-8")
    files = dict(zip(BUNDLE_FILES, (BUNDLE_CONFIG, glsl), strict=True))
    hashes = {name: hashlib.sha256(payload).hexdigest() for name, payload in files.items()}
    manifest = {
        "schema": BUNDLE_SCHEMA, "shader": shader, "legacy": legacy,
        "sha256": hashes,
    }
    files["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, payload in files.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, payload)
    raw = memory.getvalue()
    if len(raw) > BUNDLE_BYTE_LIMIT:
        raise ValueError("Ghostty bundle exceeds 4 MiB")
    publish_studio_file(path, ".zip", raw)
    return {"output": str(path), "format": "ghostfx-ghostty-zip",
            "sha256": hashlib.sha256(raw).hexdigest(), "files": hashes}


def verify_ghostty_bundle(path: Path, expected_sha256: str) -> dict:
    """Check the exact portable bundle against a separately supplied hash without extracting it."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise ValueError("provide a trusted SHA-256 of 64 hex digits")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("expected a regular bundle file")
        raw = stream.read(BUNDLE_BYTE_LIMIT + 1)
    if len(raw) > BUNDLE_BYTE_LIMIT:
        raise ValueError("Ghostty bundle exceeds 4 MiB")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256.lower():
        raise ValueError("bundle does not match the trusted SHA-256")

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        expected = {*BUNDLE_FILES, "manifest.json"}
        if len(entries) != len(expected) or {entry.orig_filename for entry in entries} != expected:
            raise ValueError("expected exactly the three GhostFX bundle files")
        if any(entry.compress_type != zipfile.ZIP_STORED or entry.compress_size != entry.file_size
               or not stat.S_ISREG(entry.external_attr >> 16) or entry.flag_bits != 0 for entry in entries):
            raise ValueError("unsupported encoding or type for bundle files")
        if sum(entry.file_size for entry in entries) > len(raw):
            raise ValueError("bundle files exceed archive size")
        if archive.getinfo("manifest.json").file_size > 4096:
            raise ValueError("bundle manifest exceeds 4 KiB")
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except (ValueError, RecursionError) as exc:
            raise ValueError("invalid GhostFX bundle manifest") from exc
        if (not isinstance(manifest, dict) or set(manifest) != {"schema", "shader", "legacy", "sha256"}
                or manifest["schema"] != BUNDLE_SCHEMA or type(manifest["legacy"]) is not bool
                or not isinstance(manifest["shader"], str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", manifest["shader"])):
            raise ValueError("invalid GhostFX bundle manifest")
        files = {name: archive.read(name) for name in BUNDLE_FILES}

    if files["ghostty.conf"] != BUNDLE_CONFIG:
        raise ValueError("expected the standalone GhostFX configuration")
    hashes = {name: hashlib.sha256(payload).hexdigest() for name, payload in files.items()}
    if hashes != manifest["sha256"]:
        raise ValueError("bundle file hashes differ from the manifest")
    return {"schema": BUNDLE_SCHEMA, "shader": manifest["shader"], "legacy": manifest["legacy"],
            "sha256": digest, "files": hashes}


def publish_studio_file(path: Path, suffix: str, raw: bytes) -> None:
    """Publish a completed local artifact without replacing any existing path."""
    if path.suffix != suffix or os.path.lexists(path):
        raise ValueError(f"choose an unused {suffix} path; no file is overwritten")
    if not path.parent.is_dir():
        raise ValueError("the output directory must already exist")
    with tempfile.TemporaryDirectory(prefix=".ghostfx-studio-", dir=path.parent) as temp:
        pending = Path(temp) / "candidate"
        pending.write_bytes(raw)
        try:
            os.chmod(pending, 0o600)
            os.link(pending, path, follow_symlinks=False)
        except FileExistsError as exc:
            raise ValueError("output appeared during save; refusing to overwrite") from exc
