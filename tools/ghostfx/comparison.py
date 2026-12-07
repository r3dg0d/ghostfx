"""Compare two validated Studio presets without desktop state or shader execution."""
from __future__ import annotations

import hashlib
import math
from html import escape
from pathlib import Path

from . import build, meta, presets
from .studio import accessibility_review, publish_studio_file

LIMITATION = "Synthetic palette samples only. No shader was executed: no measured glyph contrast, motion, flicker or performance."


def _resolve(path: Path) -> tuple[str, dict[str, tuple[str, float]], dict]:
    preset = presets.load_preset_file(path)
    shader = meta.find(preset.shader)
    palette = presets.load_palette(preset.palette) if preset.palette else None
    source = build.build_shader(shader, preset.base, preset.overrides, palette)
    values, colors = build.resolve_values(shader, preset.base, preset.overrides, palette)
    controls = {key: {"value": bool(value) if kind == "bool" else value} for key, (kind, value) in values.items()}
    return shader.id, values, {
        "base": preset.base,
        "glsl_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "colors": colors,
        "accessibility": accessibility_review(shader, controls, colors),
    }


def _control_value(kind: str, value: float) -> bool | int | float:
    # Preserve negative zero for comparison: it can change the emitted GLSL.
    if value == 0 and math.copysign(1.0, value) < 0 and kind != "int":
        return -0.0
    return {"bool": bool, "int": int, "float": float}[kind](value)


def _same_control(kind: str, a: float, b: float) -> bool:
    return a == b and (kind == "int" or a != 0 or math.copysign(1.0, a) == math.copysign(1.0, b))


def compare_presets(before: Path, after: Path) -> dict:
    shader, before_values, first = _resolve(before)
    other, after_values, second = _resolve(after)
    if shader != other:
        raise ValueError("compare two presets for the same shader so controls are directly comparable")
    controls = []
    for key, (kind, one) in sorted(before_values.items()):
        _, two = after_values[key]
        if not _same_control(kind, one, two):
            controls.append({"name": key, "type": kind, "before": _control_value(kind, one),
                             "after": _control_value(kind, two)})
    colors = [{"name": key, "type": "color", "before": one, "after": second["colors"][key]}
              for key, one in sorted(first["colors"].items()) if one != second["colors"][key]]
    return {
        "schema": "ghostfx.studio-compare/1",
        "shader": shader,
        "before": first,
        "after": second,
        "same_glsl": first["glsl_sha256"] == second["glsl_sha256"],
        "changed_controls": controls,
        "changed_colors": colors,
        "limitation": LIMITATION,
    }


def _text(value: str | bool | float) -> str:
    return escape(str(value).lower() if isinstance(value, bool) else str(value))


def _palette_panel(label: str, side: dict) -> str:
    colors = side["colors"]
    review = side["accessibility"]
    ratio = review["palette_comparison"]["ratio"]
    findings = "".join(f"<li>{_text(finding['message'])}</li>" for finding in review["findings"])
    return f"""<section aria-label="{label}">
<h2>{label} · {_text(side["base"])}</h2>
<pre class="sample" style="background:{colors['BACKGROUND']};color:{colors['FOREGROUND']}">$ ghostfx studio
<span style="color:{colors['PRIMARY']}">→ Synthetic terminal sample</span>
No session data loaded</pre>
<p>Literal foreground/background contrast: {ratio:g}:1</p>
<p class="hash">GLSL SHA-256: {_text(side["glsl_sha256"])}</p>
{"<ul>" + findings + "</ul>" if findings else "<p>No source-only advisories.</p>"}
</section>"""


def save_comparison(path: Path, result: dict) -> None:
    rows = "".join(
        f"<tr><th scope='row'>{_text(row['name'])}</th><td>{_text(row['before'])}</td><td>{_text(row['after'])}</td></tr>"
        for row in result["changed_controls"] + result["changed_colors"]
    )
    changes = (f"<table><caption>Changed resolved values</caption><thead><tr><th scope='col'>Control</th>"
               f"<th scope='col'>Before</th><th scope='col'>After</th></tr></thead><tbody>{rows}</tbody></table>"
               if rows else "<p>No resolved values changed.</p>")
    build_status = "Identical generated GLSL" if result["same_glsl"] else "Generated GLSL differs"
    content = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>GhostFX preset comparison</title>
<style>
:root {{ color-scheme:dark; background:#171923; color:#f1f5ff; font:1rem system-ui,sans-serif }}
body {{ max-width:64rem; margin:auto; padding:1rem; line-height:1.5 }}
.samples {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,22rem),1fr)); gap:1rem }}
section {{ border:1px solid #818a9e; border-radius:.75rem; padding:1rem; min-width:0 }}
.sample {{ white-space:pre-wrap; overflow-wrap:anywhere; padding:.75rem; border-radius:.35rem }}
.hash {{ overflow-wrap:anywhere; font-family:monospace }}
table {{ width:100%; table-layout:fixed; border-collapse:collapse; text-align:left }}
caption {{ font-weight:600; margin-bottom:.5rem; text-align:left }}
th,td {{ border-bottom:1px solid #818a9e; overflow-wrap:anywhere; vertical-align:top; padding:.4rem }}
</style></head><body><main>
<h1>GhostFX preset comparison</h1><p>{_text(result["shader"])} · {build_status}</p>
<p>{_text(result["limitation"])}</p>
<div class="samples">{_palette_panel("Before", result["before"])}{_palette_panel("After", result["after"])}</div>
<h2>Preset changes</h2>{changes}
</main></body></html>
"""
    publish_studio_file(path, ".html", content.encode("utf-8"))
