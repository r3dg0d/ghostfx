<div align="center">

# `ghost`fx

**Make your terminal another universe.**

253 original, animated GLSL shaders for the [Ghostty](https://ghostty.org) terminal,
with a CLI that installs them safely, a Home Manager module, and a live gallery.

[![CI](https://github.com/r3dg0d/ghostfx/actions/workflows/ci.yml/badge.svg)](https://github.com/r3dg0d/ghostfx/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-8b5cf6.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/r3dg0d/ghostfx?include_prereleases&color=8b5cf6)](https://github.com/r3dg0d/ghostfx/releases)

<img src="previews/ender-portal.webp" width="32%" alt="Ender Portal"> <img src="previews/matrix-rain.webp" width="32%" alt="Matrix Rain"> <img src="previews/northern-lights.webp" width="32%" alt="Northern Lights">

</div>

```sh
nix run github:r3dg0d/ghostfx -- apply ender-portal      # or: pipx install git+https://github.com/r3dg0d/ghostfx
```

## Why GhostFX

* **253 distinct shaders in 18 categories**: ocean, fire, particles, Minecraft-inspired, CRT,
  glitch, alien, space, glass, electricity, metal, cyberpunk, matrix, nature, liquid,
  geometric, portals and experimental. Every one is original procedural code, with no
  textures, and a test guards against near-duplicates.
* **Your text stays readable.** Background effects only paint where Ghostty draws its
  background colour, so glyphs and coloured cells sit on top untouched. A hue-preserving
  luminance cap and a halo keep contrast up. Contrast is measured for every shader.
* **Built for Ghostty's real pipeline.** Every shader goes through the same chain as
  Ghostty: glslang → SPIR-V → SPIRV-Cross GLSL 4.30 (Linux) and Metal MSL (macOS).
  Every shader has also been rendered in a real Ghostty 1.3.1 instance.
* **Safe installs.** GhostFX edits only a marked block in your config, writes atomically,
  backs up first and can roll back. It never deletes your own `custom-shader` lines, and
  it reloads Ghostty for you.
* **Tunable.** Subtle/balanced/cinematic presets, 12 palettes, eco/balanced/ultra quality
  profiles, plus per-shader parameters. Accessibility switches: reduced motion, reduced
  flashing, no text distortion and high readability.
* **Declarative on NixOS.** A Home Manager module compiles the shader into the Nix store.

## Install

| | |
|---|---|
| **Nix** | `nix run github:r3dg0d/ghostfx -- list` · `nix profile install github:r3dg0d/ghostfx` |
| **Home Manager** | see [below](#nixos--home-manager) |
| **pipx** (Linux/macOS) | `pipx install "git+https://github.com/r3dg0d/ghostfx"` |
| **single file** | download `ghostfx.pyz` from a release, then `python3 ghostfx.pyz list` |
| **no tooling** | copy `dist/<category>/<id>.glsl` and add `custom-shader = /path/to/it.glsl` |

Requires **Ghostty 1.3+**. Use `--legacy` builds for 1.2. Python ≥ 3.11 with no runtime
dependencies. Optional: `glslang` and `spirv-cross` for `ghostfx validate`, and
`moderngl numpy pillow` for offscreen previews and benchmarks.

## Quick start

```sh
ghostfx list                         # browse by category
ghostfx search purple portal         # fuzzy search
ghostfx info ender-portal            # parameters, presets, colours
ghostfx apply ender-portal           # build, install, edit config, reload Ghostty
ghostfx apply nebula --preset subtle --palette arctic-ice --quality eco
ghostfx apply matrix-rain --set intensity=0.4 --set primary=#00ff88
ghostfx tui                          # interactive browser (or just `ghostfx`)
ghostfx disable                      # remove the effect (backup kept)
ghostfx rollback                     # restore the previous config
```

Ghostty on Linux reloads automatically (GhostFX sends `SIGUSR2`). On macOS, press
**cmd+shift+,**.

`ghostfx rollback` restores the latest backup recorded for the selected config
(`--config PATH` or the usual Ghostty config). It restores the original bytes,
including line endings, and saves the outgoing config first. Use
`ghostfx rollback --list` to inspect other backups and pass the desired backup
path explicitly to restore its recorded origin. If you also pass
`--config PATH`, that path must match the recorded origin. GhostFX reads
regular backup files up to 4 MiB. Older backups with an ambiguous
relative origin are rejected. After inspecting one, copy it without its
`.origin` sidecar and name the intended target with `--config PATH`.

New applies keep each distinct GLSL build under `ghostfx/shaders/applied/`
using its SHA-256. Rolling back a config restores the build it referenced.
A changed or missing build stops rollback before the config is edited.
Keep this directory with the config backups. Disable and uninstall
retain those builds for rollback. Older backups can point to a mutable
shader filename. They restore the saved config bytes and need the shader
file it referenced at the time.

## CLI

```
ghostfx list [--category C] [--tag T]       ghostfx favorites | favorite <id> [--remove]
ghostfx search <query>                       ghostfx random [--favorites] [--apply]
ghostfx info <id>                            ghostfx categories | palettes
ghostfx preview <id> [--window | --out x.png]
ghostfx install <id> [build options]         ghostfx preset list [id]
ghostfx apply <id> [build options]           ghostfx preset apply <id> <preset> | <user-preset>
ghostfx export <id> -o file.glsl             ghostfx preset create <name> --shader <id>
ghostfx current | disable [--restore]        ghostfx config show | edit | validate | path
ghostfx uninstall <id>                       ghostfx rollback [--list]
ghostfx validate [paths...]                  ghostfx benchmark <id...> | --all
ghostfx performance <dataset.json>           ghostfx doctor | update | version | tui
```

Build options: `--preset`, `--palette`, `--quality eco|balanced|ultra`, `--set key=value`,
`--reduced-motion`, `--reduced-flash`, `--high-readability`, `--no-distort`, `--legacy`,
`--colorspace auto|native|linear`. Global flags: `--json`, `--dry-run`, `--yes`, `--config PATH`.

If you already have your own `custom-shader` lines, `apply` stops and asks. `--replace`
comments them out in a way `disable --restore` can undo. `--chain` keeps them, and Ghostty
then runs both shaders.
A refused apply (foreign shader conflict or malformed managed block)
does not write the shader, config, backups, or state. When applying to
an explicit config, automatic colorspace follows that selected file;
an explicit colorspace still takes precedence.
GhostFX checks that the selected regular config (up to 4 MiB) still matches
the prepared file before editing, disabling or rolling it back. If it
changed, retry with the current file. GhostFX commands cooperate through
an advisory lock; unrelated editors do not have to honor it, so do not
edit the same config simultaneously. A successful apply is still not
an atomic transaction across shader, config and state.


## Presets and palettes

| Preset | Use |
|---|---|
| `subtle` | all-day coding: intensity 0.35, slower, maximum text protection, text never moves |
| `balanced` | the default |
| `cinematic` | screenshots and demos: full intensity, ultra quality |

Palettes: `cyberpunk-purple`, `matrix-green`, `electric-blue`, `inferno-red`,
`obsidian-black`, `midnight-ocean`, `synthwave-pink`, `gold-chrome`, `arctic-ice`,
`alien-emerald`, `retro-amber`, `neon-rainbow`.

Your own presets are TOML files (GhostFX's format, compiled into the shader; Ghostty itself
never reads them):

```toml
# ~/.config/ghostty/ghostfx/presets/my-portal.toml  ->  ghostfx preset apply my-portal
[shader]
name = "ender-portal"
base = "balanced"
intensity = 0.55
speed = 0.8
quality = "eco"
palette = "cyberpunk-purple"

[params]
depth = 1.4
```

## Studio: offline configuration and visual preview

```bash
ghostfx studio ender-portal --preset subtle --palette arctic-ice --json
ghostfx studio vhs-horror --reduced-motion --reduced-flash --accessibility --json
ghostfx studio --preset ./my-portal.toml --set intensity=0.42 --no-distort --glsl > preview.glsl
ghostfx studio --preset ./my-portal.toml --proof ./preview.png --proof-time 1.25 --json
ghostfx studio --preset ./my-portal.toml --set intensity=0.42 --save-preset ./resolved.toml --json
```

Studio exposes the resolved parameter types, values, allowed ranges,
palette, shader capability declarations, and the SHA-256 of the exact
built GLSL. The optional preset must be an explicit TOML file or a built-in
name; Studio never looks up your named user presets, reads your Ghostty
configuration, or opens a window. Colour space defaults to the shader's
auto mode unless your explicit inputs select another value. Set
`--colorspace native` or `--colorspace linear` if matching a known target.

Numbers, integer controls, boolean toggles and `#RRGGBB` colours are
validated by the same builder. Quoted numeric strings in TOML are not
numeric values; use native TOML numbers and booleans. By default Studio only
inspects source and parameters. The opt-in `--proof` output shows a synthetic
terminal beside the exact resolved shader at a fixed time. It needs the
`preview` dependencies, glslangValidator, SPIRV-Cross, and Mesa llvmpipe EGL
with OpenGL 4.3. It refuses a renderer other than llvmpipe and never opens a
window or replaces an existing PNG. This is a single software-rendered frame,
not live Ghostty output or a readability certification.

For an interactive, dependency-free palette and preset editor, run:

```sh
ghostfx studio ender-portal --preset subtle --editor ./studio.html
# Open studio.html locally in a browser. Edit, then download or copy the TOML.
ghostfx studio --preset ./ghostfx-candidate.toml --json
```

You can also start the editor from an explicit preset TOML. The standalone
HTML has no remote assets and shows palette changes and literal contrast on
synthetic terminal text. Numeric bounds, booleans and dropdowns use the
resolved shader's control schema. Invalid edits block downloading while the
preview and read-only TOML keep showing the last valid candidate. The preview
does not execute GLSL and can't show shader motion, glyph distortion or
the actual Ghostty appearance. No server, Ghostty session or install is
needed. The output must be a new `.html` path with an existing parent.

Compare two saved or edited Studio presets for the same shader without
applying either:

```sh
ghostfx studio-compare ./baseline.toml ./candidate.toml --html ./comparison.html
ghostfx studio-compare ./baseline.toml ./candidate.toml --json
```

The report distinguishes changed resolved controls from changes to the
actual generated GLSL (small numeric differences can round to the same
shader source). Open the optional standalone HTML for before/after synthetic
terminal palettes, literal contrast and source-only advisories. The report
does not include preset file paths or execute shaders; it is not a check
of actual Ghostty appearance, motion, contrast, or performance. HTML
output requires a new path and never overwrites an earlier comparison.

Use `--accessibility` for a [source-only advisory review](docs/ACCESSIBILITY.md#review-a-studio-preset-without-rendering)
of resolved controls, literal palette contrast, and direct time/frame inputs.
It is not a substitute for rendered readability or flicker testing.

Use `--save-preset` to write resolved controls and literal colors to a new
standalone TOML, without installing it. Studio rebuilds the generated TOML
before publishing to verify that it reproduces the same GLSL in this GhostFX
version. Reload it with `ghostfx studio --preset ./resolved.toml`. The target
directory must exist and support hard links; existing paths are never
overwritten. A saved preset does not pin the GhostFX shader catalog version.
Choose `--legacy` when rebuilding if needed; preset TOML cannot encode that
build flag, so saving with it is rejected.

For a reproducible handoff to Ghostty, use a new ZIP:

```sh
ghostfx studio ender-portal --preset subtle --ghostty-bundle ./portal.zip --json
ghostfx studio-verify-bundle ./portal.zip --sha256 "$TRUSTED_SHA256"
unzip ./portal.zip -d ./portal
ghostty --config-default-files=false --config-file="$PWD/portal/ghostty.conf"
```

The archive contains the exact resolved GLSL, a standalone relative-path
config, and SHA-256 checksums for both. Keep the two files together. Studio
does not launch Ghostty or read, merge, or change your personal settings.
Save the export report's bundle SHA-256 separately and supply it as
`TRUSTED_SHA256` before opening a transferred bundle. Verification checks
the ZIP, exact standalone configuration and member hashes without
extracting files. It establishes byte integrity against the provided
digest. Review the shader's source and provenance separately.
The archive is deterministic for the same resolved GLSL and target, and
opening it is a deliberate separate step. Animation is disabled in the
generated config; this is a portable reproduction of shader inputs, not a
claim about pixel output on another Ghostty build or display.

## NixOS / Home Manager

```nix
# flake.nix
inputs.ghostfx.url = "github:r3dg0d/ghostfx";

# home.nix
imports = [ inputs.ghostfx.homeManagerModules.default ];
programs.ghostty.enable = true;
programs.ghostfx = {
  enable = true;
  shader = "ender-portal";
  preset = "balanced";            # subtle | balanced | cinematic
  palette = "cyberpunk-purple";   # optional
  quality = "eco";                # optional
  settings = { intensity = 0.5; };
};
```

The module builds the shader as a Nix derivation and adds it to
`programs.ghostty.settings.custom-shader`. Run `ghostfx` on such a system and it detects
the read-only, Home Manager-generated config, so it prints the Nix snippet instead of
editing anything. The snippet includes the resolved controls, colours,
colour space and animation setting. `nix build github:r3dg0d/ghostfx#shaders` gives you every shader with
every preset. See [`examples/`](examples) for NixOS, Home Manager and Hyprland setups.

## Categories

| | | |
|---|---|---|
| 🌊 Ocean & Water (14) | 🔥 Fire & Plasma (12) | ✨ Particles (16) |
| ⛏ Minecraft-Inspired (12) | 📺 CRT & Retro (21) | 👾 Glitch (15) |
| 👽 Alien & Sci-Fi (15) | 🌌 Space & Cosmos (23) | 🔮 Glass & Glossy (17) |
| ⚡ Electricity & Energy (18) | ⚙ Metallic & Industrial (15) | 🌆 Cyberpunk (13) |
| 💚 Matrix & Code (4) | 🌲 Nature & Atmosphere (19) | 🫧 Liquid Art (5) |
| 🔷 Geometric Art (11) | 🌀 Portals (7) | 🧪 Experimental (16) |

Browse them all, with live WebGL previews and parameter controls, in the gallery
(`website/`, deployed to GitHub Pages).

## Performance

Fragment shaders cost GPU time on every pixel of every frame. By default Ghostty animates
only while the window is focused (`custom-shader-animation = true`). Use `--quality eco`
on laptops.

`ghostfx benchmark <id> --sizes 1920x1080,2560x1440,3440x1440,3840x2160` measures GPU time
offscreen through the same GLSL that Ghostty's OpenGL renderer runs. The
[retained RTX 4090 sweep](benchmarks/results-rtx4090.json) covers 253 shaders at
four target sizes. Classify the saved measurements without starting a renderer:

```sh
ghostfx performance benchmarks/results-rtx4090.json --resolution 3440x1440 --fps 180
```

This is measured shader p95 versus a chosen frame-time budget, **not measured
Ghostty FPS**. See [method, thresholds and limitations](docs/PERFORMANCE.md).

## How it works

* `glsl/common/core.glsl`: the compatibility layer between GhostFX and Ghostty's real
  interface. It handles colour space (Ghostty passes linear colour when
  `alpha-blending = linear*`), text masking, readability, compositing modes and
  reduced-motion/flash handling.
* `docs/GHOSTTY_SHADER_API.md`: what Ghostty actually provides. For example, `iMouse` is
  always zero, there's no previous-frame feedback, and shaders that fail to compile are
  dropped silently. All of this was established from Ghostty's source and real runs.
* `docs/SHADER_FORMAT.md`: how to write a shader. `docs/ARCHITECTURE.md`: how the pieces
  fit together.

## Verification status

* All 253 shaders compile through Ghostty's pipeline: SPIR-V, GLSL 430, MSL, the legacy
  1.2 prefix, and GLSL ES 3.00 for the gallery. CI runs this on Linux and macOS.
* All 253 were rendered in **Ghostty 1.3.1 on Linux** (OpenGL via Mesa llvmpipe under
  Xvfb). Results, including animation and text-contrast checks, are in
  [`tests/verification.json`](tests/verification.json). Thumbnails come from those
  captures.
* **macOS/Metal**: the shaders cross-compile to MSL exactly as Ghostty does, but no run on
  real Mac hardware has been recorded yet.

See [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) for the full picture.

## Contributing

New shaders are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md), then:

```sh
nix develop            # or: pip install -e ".[dev,preview]" + glslang + spirv-cross
$EDITOR shaders/space/my-shader.glsl
python3 -m ghostfx validate shaders/space/my-shader.glsl
python3 -m ghostfx preview my-shader --window
pytest -q
```

## Roadmap

* Benchmarks on real GPUs (RTX 4090 at 3440×1440 is the primary target) and Apple Silicon
* Runtime verification on macOS (Metal)
* Animated previews for every shader in the gallery
* More cursor-reactive shaders (Ghostty exposes cursor position, colour and change time)

## License

MIT for all code and shaders. See [LICENSE](LICENSE) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Minecraft-inspired shaders are original
procedural interpretations with no game assets. GhostFX is a community project, not
affiliated with Ghostty or Mojang.
