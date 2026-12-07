# GhostFX Renaissance release notes

- **Preview a configuration offline.** `ghostfx studio ender-portal --preset subtle --json` shows typed controls, their ranges, the palette, and a checksum of the exact GLSL. Use `--glsl` to inspect the source or `--preset ./preset.toml` for an explicit file. No window opens and no Ghostty configuration is read. Invalid TOML, fractional integer or toggle values, and malformed colours now fail with clear errors.
- **Apply and undo more predictably.** Config rollback restores the original bytes for the intended config, including line endings. The pinned package and Home Manager output have been checked without activation. Ghostty 1.3.1 and 1.4.0 accepted the declarative config; 1.3.1 still failed to start in the private Xvfb control, whereas 1.4.0 rendered in isolated tests.
- **Keep timing claims specific.** The RTX 4090 offscreen sweep covered 253 shaders at 1080p, 1440p, 3440×1440 and 4K; `ghostfx performance` compares the recorded p95s to explicit frame budgets. The Wayland trace parser reports terminal presentation intervals separately. A private 60 Hz Ghostty 1.4.0 test rendered Ender Portal with NVIDIA OpenGL and a CPU-upload presentation fallback. Neither test proves physical display FPS, power use or high-refresh behavior.

- **Verify transferred Ghostty bundles.** `studio-verify-bundle` checks an
  exported ZIP against a separately saved digest, validates its exact
  layout and configuration, and leaves the bundle and Ghostty settings
  untouched.

Studio is a CLI source preview, not a graphical shader editor, a shader renderer or a guarantee of text readability. Repeated Studio builds and all 1,518 existing catalog preset/target outputs were byte-checked; the exact new Studio export passed the CPU shader compiler stages.
