# Accessibility and readability

GhostFX's first rule: **the terminal must stay usable.**

* **Text protection.** Background-mode shaders only paint where the terminal
  shows its background colour (detected against Ghostty's
  `iBackgroundColor`), so glyphs, prompts and coloured cells are untouched.
  `readability` (default 0.7) additionally caps effect luminance with a
  hue-preserving soft knee (light-on-dark themes) or lifts it (light themes),
  and at quality ≥ balanced darkens a small halo around glyphs.
* **Measured contrast.** `ghostfx generate-previews` renders each shader in
  real Ghostty and estimates text-vs-background contrast (WCAG-style ratio)
  using a no-shader capture to locate glyphs. Results are in
  `tests/verification.json` and on each gallery page. The estimate is
  unreliable for shaders that move text (CRT curvature, warps) because glyphs
  no longer line up with the reference.
* **Presets.** `subtle` (intensity 0.35, speed 0.6, max readability, no text
  distortion) is meant for all-day coding; `cinematic` is for screenshots.
* **Reduced motion.** `--reduced-motion` scales the shared time helper to
  20%; direct time and frame inputs can bypass that helper.
  The gallery honours `prefers-reduced-motion` and shows a still frame.
* **Reduced flashing.** Shaders that flash are tagged `flashing` in the
  manifest and in the gallery. `--reduced-flash` attenuates uses of
  `gfx_flash()` (20% amplitude); it is not a safety guarantee.
  Defaults avoid rapid full-screen luminance changes.
* **No text distortion.** `--no-distort` (`distort_text = 0`) disables the
  shared text-displacement control. For a critical setup, check the actual
  shader and its rendered appearance.
* **Brightness / saturation** are adjustable for every shader.
* **Colour-blind friendliness.** Effects never encode information in colour
  alone. The palettes `electric-blue`, `retro-amber` and `obsidian-black`
  avoid red/green contrast and suit deuteranopia/protanopia; any shader can be
  recoloured with `--palette` or `--set primary=#...`.

## Review a Studio preset without rendering

Use `ghostfx studio SHADER --accessibility` with the same flags or explicit
preset you want to inspect. Add `--json` for the advisory data. The review
makes three different things visible: the shader's declarations, resolved
readability/motion/flash controls, and direct time/frame references in the
authored shader body. It does not analyze every helper call.

The literal foreground/background ratio is a palette comparison against the
4.5:1 reference, not a real terminal measurement: Ghostty can supply other
colors, and transparency, effects and glyph rendering can change contrast.
No rendered output is inspected, and a report without findings is not a
readability or photosensitivity certification.
