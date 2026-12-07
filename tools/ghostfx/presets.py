"""Palettes and preset files.

A preset file is a small TOML document (GhostFX's own format, not Ghostty
syntax) that the build step compiles into #defines:

    [shader]
    name = "ender-portal"
    base = "balanced"          # subtle | balanced | cinematic | shader-specific
    intensity = 0.55
    speed = 1.0
    quality = "balanced"       # eco | balanced | ultra
    palette = "cyberpunk-purple"
    reduced_motion = false

    [colors]
    primary = "#8B5CF6"

    [params]                   # shader-specific parameters
    depth = 1.2
"""

from __future__ import annotations

import os
import stat
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

from .meta import COMMON_COLORS, COMMON_PARAMS, MetaError, Shader
from .paths import data_root, user_preset_dir

_SHADER_KEYS = {k.lower() for k in COMMON_PARAMS}
MAX_PRESET_BYTES = 65_536


@dataclass
class PresetFile:
    shader: str
    base: str = "balanced"
    overrides: dict = field(default_factory=dict)
    palette: str | None = None
    path: Path | None = None


def list_palettes() -> dict[str, dict]:
    out = {}
    for p in sorted((data_root() / "themes").glob("*.toml")):
        data = tomllib.loads(p.read_text(encoding="utf-8"))
        out[p.stem] = {"name": data.get("name", p.stem), "colors": data.get("colors", {})}
    return out


def load_palette(name: str) -> dict[str, str]:
    pals = list_palettes()
    if name not in pals:
        raise MetaError(f"unknown palette '{name}' (available: {', '.join(pals)})")
    return {k.upper(): v for k, v in pals[name]["colors"].items() if k.upper() in COMMON_COLORS}


def parse_preset(text: str, path: Path | None = None) -> PresetFile:
    where = str(path or "preset")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise MetaError(f"{where}: invalid TOML: {e}") from e
    extra = set(data) - {"shader", "params", "colors"}
    if extra:
        raise MetaError(f"{where}: unknown table or key '{sorted(extra)[0]}'")

    def table(key: str) -> dict:
        section = data.get(key, {})
        if not isinstance(section, dict):
            raise MetaError(f"{where}: [{key}] must be a table")
        return section

    def identifier(sh: dict, key: str, default: str | None = None) -> str | None:
        val = sh.get(key, default)
        if val is None and key == "palette":
            return None
        if not isinstance(val, str) or not val.strip():
            raise MetaError(f"{where}: [shader] {key} must be a non-empty string")
        return val

    sh = table("shader")
    if "name" not in sh:
        raise MetaError(f"{where}: [shader] name is required")
    pf = PresetFile(shader=identifier(sh, "name"), base=identifier(sh, "base", "balanced"),
                    palette=identifier(sh, "palette"), path=path)
    for k, v in sh.items():
        if k in ("name", "base", "palette"):
            continue
        if k not in _SHADER_KEYS:
            raise MetaError(f"{where}: unknown [shader] key '{k}'")
        pf.overrides[k.upper()] = v
    for k, v in table("colors").items():
        color = k.upper()
        if color not in COMMON_COLORS:
            raise MetaError(f"{where}: unknown colour '{k}'")
        if color in pf.overrides:
            raise MetaError(f"{where}: duplicate colour '{k}'")
        pf.overrides[color] = v
    for k, v in table("params").items():
        key = k.upper()
        if key in COMMON_PARAMS or key in COMMON_COLORS:
            raise MetaError(f"{where}: {k} belongs in [shader] or [colors], not [params]")
        if key in pf.overrides:
            raise MetaError(f"{where}: duplicate parameter '{k}'")
        pf.overrides[key] = v
    return pf


def load_preset_file(path: Path) -> PresetFile:
    try:
        with ExitStack() as stack:
            # Pin the inode before opening for data on Linux. On other POSIX
            # systems, use a nonblocking/no-terminal open and verify its inode.
            flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0)
            if hasattr(os, "O_PATH") and Path("/proc/self/fd").is_dir():
                inode = os.open(path, os.O_PATH)
                stack.callback(os.close, inode)
                if not stat.S_ISREG(os.fstat(inode).st_mode):
                    raise MetaError(f"{path}: preset file is missing or is not a regular file")
                stream = stack.enter_context(open(f"/proc/self/fd/{inode}", "rb"))
            else:
                if not path.is_file():
                    raise MetaError(f"{path}: preset file is missing or is not a regular file")
                stream = stack.enter_context(open(path, "rb", opener=lambda name, _: os.open(name, flags)))
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise MetaError(f"{path}: preset file is missing or is not a regular file")
            raw = stream.read(MAX_PRESET_BYTES + 1)
        if len(raw) > MAX_PRESET_BYTES:
            raise MetaError(f"{path}: preset exceeds {MAX_PRESET_BYTES} bytes")
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as e:
        raise MetaError(f"{path}: cannot read preset TOML: {e}") from e
    return parse_preset(text, path)


def user_presets() -> dict[str, PresetFile]:
    d = user_preset_dir()
    out = {}
    if d.is_dir():
        for p in sorted(d.glob("*.toml")):
            try:
                out[p.stem] = load_preset_file(p)
            except MetaError:
                continue
    return out


def preset_template(shader: Shader, name: str, base: str = "balanced") -> str:
    """A commented starting point for `ghostfx preset create`."""
    from .build import resolve_values

    vals, colors = resolve_values(shader, base)
    lines = [
        f"# GhostFX user preset '{name}' for {shader.name}.",
        "# Apply with: ghostfx preset apply " + name,
        "",
        "[shader]",
        f'name = "{shader.id}"',
        f'base = "{base}"',
    ]
    for k in ("INTENSITY", "SPEED", "BRIGHTNESS", "SATURATION", "OPACITY", "READABILITY"):
        lines.append(f"{k.lower()} = {vals[k][1]}")
    lines.append(f'quality = "{["eco", "balanced", "ultra"][int(vals["QUALITY"][1])]}"')
    lines.append(f"reduced_motion = {'true' if vals['REDUCED_MOTION'][1] else 'false'}")
    lines.append(f"reduced_flash = {'true' if vals['REDUCED_FLASH'][1] else 'false'}")
    lines += ["", "[colors]"]
    for k in ("PRIMARY", "SECONDARY", "ACCENT"):
        lines.append(f'{k.lower()} = "{colors[k]}"')
    if shader.params:
        lines += ["", "[params]"]
        for p in shader.params.values():
            lines.append(f"{p.name.lower()} = {vals[p.name][1]}  # {p.description} [{p.min}..{p.max}]")
    return "\n".join(lines) + "\n"


def default_presets_toml(shader: Shader) -> str:
    """The generated presets/<category>/<id>.toml documenting built-in presets."""
    from .build import resolve_values

    out = [
        f"# GhostFX built-in presets for {shader.name} ({shader.id}).",
        "# Generated by `ghostfx build` - do not edit; copy into a user preset instead.",
        f"# Apply with: ghostfx apply {shader.id} --preset <name>",
        "",
    ]
    for pr in shader.presets:
        vals, colors = resolve_values(shader, pr)
        out.append(f"[presets.{pr}]")
        for k, (typ, v) in vals.items():
            if k.startswith("COLORSPACE"):
                continue
            if typ == "bool":
                out.append(f"{k.lower()} = {'true' if v else 'false'}")
            elif k == "QUALITY":
                out.append(f'quality = "{["eco", "balanced", "ultra"][int(v)]}"')
            else:
                out.append(f"{k.lower()} = {v}")
        out.append(f"[presets.{pr}.colors]")
        for k in ("PRIMARY", "SECONDARY", "ACCENT"):
            out.append(f'{k.lower()} = "{colors[k]}"')
        out.append("")
    return "\n".join(out)
