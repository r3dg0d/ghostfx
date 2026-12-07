"""Single-file, palette-only Studio editor; no shader or remote code runs."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from .meta import COMMON_PARAMS
from .studio import publish_studio_file

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-__EDITOR_SCRIPT_HASH__'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>GhostFX Studio editor</title>
<style>
:root { color-scheme: dark; font: 1rem system-ui, sans-serif; background: #171923; color: #f1f5ff }
body { max-width: 64rem; margin: auto; padding: 1.25rem }
h1,h2 { line-height: 1.15 } p { max-width: 68ch }
main { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,22rem),1fr)); gap: 1rem }
section { padding: 1rem; border: 1px solid #8f96ac; border-radius: .75rem; min-width: 0 }
label { display: block; margin-top: .65rem; font-weight: 600 }
small { display: block; margin-bottom: .35rem }
input,select,button,textarea { font: inherit; margin: .25rem 0 }
input,select { max-width: 100% } button { padding: .4rem .75rem }
textarea { width: 100%; box-sizing: border-box }
:focus-visible { outline: .2rem solid #b7d3ff; outline-offset: .2rem }
#fixture { padding: 1rem; min-height: 5rem; white-space: pre-wrap; overflow-wrap: anywhere; border: 1px solid #8f96ac }
#status { min-height: 2.5em }
</style></head><body>
<h1>GhostFX Studio editor</h1>
<p id="shader"></p>
<p>Palette-only preview on synthetic text. No shader execution, motion, flashing, live Ghostty settings, or network service.</p>
<noscript>Enable JavaScript to edit and export; this file works offline.</noscript>
<main><section><h2>Terminal palette</h2>
<pre id="fixture">$ ghostfx studio
<span id="primary">→ Synthetic terminal sample</span>
<span id="secondary">  No session data loaded</span></pre>
<p id="ratio"></p><div id="palette"></div></section>
<section><h2>Shader controls</h2><div id="params"></div></section></main>
<section><h2>Export candidate</h2>
<p>Copy the preset or download it, then check it with <code>ghostfx studio --preset ./ghostfx-candidate.toml --json</code>.
A download does not install or apply a preset.</p>
<button id="reset" type="button">Reset edits</button>
<button id="download" type="button" disabled>Download TOML</button>
<p id="status" role="status"></p>
<label for="output">Candidate TOML</label><textarea id="output" rows="10" aria-describedby="status" readonly></textarea>
</section>
<script type="application/json" id="model">__GHOSTFX_MODEL__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const model = JSON.parse(get("model").textContent);
get("shader").textContent = model.shader + " · " + model.preset;
const fields = [];
function field(container, key, item) {
  const label = document.createElement("label");
  const id = "edit-" + key;
  label.htmlFor = id;
  label.textContent = key;
  const choices = item.choices && Object.values(item.choices).includes(item.value) ? item.choices : null;
  const element = document.createElement(choices ? "select" : "input");
  element.id = id;
  if (choices) {
    for (const [text,value] of Object.entries(choices)) element.add(new Option(text, value));
  } else {
    element.type = item.type === "bool" ? "checkbox" : item.type === "color" ? "color" : "number";
    if (element.type === "number") {
      element.step = item.type === "int" ? "1" : "any";
      if (item.min != null) element.min = item.min;
      if (item.max != null) element.max = item.max;
    }
  }
  function reset() {
    if (element.type === "checkbox") element.checked = item.value;
    else element.value = Object.is(item.value, -0) ? "-0.0" : item.value;
  }
  const hint = document.createElement("small");
  hint.id = "hint-" + key;
  hint.textContent = [
    item.description,
    !choices && item.min != null && item.max != null ? "Range: " + item.min + " to " + item.max : ""
  ].filter(Boolean).join(" ");
  element.setAttribute("aria-describedby", hint.id);
  reset();
  get(container).append(label, element, hint);
  fields.push({key,item,element,reset});
  element.addEventListener("input", refresh);
}
for (const [key,item] of Object.entries(model.parameters)) field("params",key,item);
for (const [key,value] of Object.entries(model.colors)) field("palette",key,{type:"color",value});
function luminance(color) {
  return [0.2126,0.7152,0.0722].reduce((sum,weight,index) => {
    const s = parseInt(color.slice(1 + 2*index, 3 + 2*index), 16) / 255;
    return sum + weight * (s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4);
  }, 0);
}
function refresh() {
  const common = [], params = [], colors = [], bad = [], palette = {};
  for (const {key,item,element} of fields) {
    let value;
    if (item.type === "color") {
      palette[key] = element.value;
      value = JSON.stringify(element.value.toUpperCase());
    } else if (item.type === "bool") {
      value = String(element.checked);
    } else {
      const number = Number(element.value);
      const invalid = !element.validity.valid || element.value === "" || !Number.isFinite(number)
          || (item.type === "int" && !Number.isSafeInteger(number));
      element.setAttribute("aria-invalid", String(invalid));
      if (invalid) bad.push(key);
      value = Object.is(number, -0) ? "-0.0" : String(number);
    }
    const target = item.type === "color" ? colors : model.common.includes(key) ? common : params;
    target.push(key.toLowerCase() + " = " + value);
  }
  const invalidDraft = bad.length > 0;
  const message = invalidDraft
    ? "Correct these controls to download: " + bad.join(", ") +
      ". The preview and TOML show the last valid candidate."
    : "Candidate ready.";
  const status = get("status");
  if (status.textContent !== message) status.textContent = message;
  get("download").disabled = invalidDraft;
  if (invalidDraft) return;

  get("fixture").style.backgroundColor = palette.BACKGROUND;
  get("fixture").style.color = palette.FOREGROUND;
  get("primary").style.color = palette.PRIMARY;
  get("secondary").style.color = palette.SECONDARY;
  const a = luminance(palette.BACKGROUND), b = luminance(palette.FOREGROUND);
  get("ratio").textContent = "Literal foreground/background contrast: " +
    ((Math.max(a,b) + .05) / (Math.min(a,b) + .05)).toFixed(2) + ":1";
  get("output").value = [
    "# GhostFX Studio candidate; not a Ghostty config.", "[shader]",
    "name = " + JSON.stringify(model.shader), "base = " + JSON.stringify(model.preset),
    ...common, "", "[colors]", ...colors, "", ...(params.length ? ["[params]", ...params, ""] : [])
  ].join("\\n");
}
get("reset").addEventListener("click", () => { fields.forEach(field => field.reset()); refresh(); });
get("download").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([get("output").value], {type:"application/toml"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "ghostfx-candidate.toml";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
refresh();
</script></body></html>
"""


def save_editor(path: Path, data: dict) -> dict:
    model = {key: data[key] for key in ("shader", "preset", "parameters", "colors")}
    model["common"] = sorted(COMMON_PARAMS)
    # JSON in a raw-text script element; never let data terminate that element.
    payload = json.dumps(model, allow_nan=False).replace("<", "\\u003c")
    script = _PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    raw = _PAGE.replace("__EDITOR_SCRIPT_HASH__", digest).replace("__GHOSTFX_MODEL__", payload).encode("utf-8")
    publish_studio_file(path, ".html", raw)
    return {"output": str(path), "format": "ghostfx-palette-editor-html", "executes_shader": False}
