# Performance

> **The first results table comes from software rendering, not a GPU.** They were measured with Mesa
> `llvmpipe (LLVM 20.1.2, 256 bits)` on a 4-vCPU cloud VM (Intel Xeon @ 2.10 GHz, no GPU), under Xvfb, on 2026-10-19.
> llvmpipe runs the fragment shader on the CPU, so absolute times say nothing about GPU
> frame rates. Use this table only to **rank shaders against each other**. Its results
> are separate from the headless hardware procedure below.

## Method

`benchmarks/run.sh` calls `ghostfx benchmark`. For each shader it:

1. builds the balanced preset and prepends Ghostty 1.3's real shader prefix;
2. compiles it the way Ghostty does (glslang → SPIR-V → SPIRV-Cross GLSL 4.30);
3. draws a full-screen pass with a real Ghostty capture as `iChannel0`;
4. times each frame with `GL_TIME_ELAPSED` queries. The table shows 10 frames after warm-up,
   as median / p95 in milliseconds per frame.

Raw data: [`benchmarks/results.json`](../benchmarks/results.json). The published run used
older timing summaries (upper middle sample for the median and a rounded-down
p95 rank). New runs use the conventional median and nearest-rank p95.

## Results (llvmpipe, ms per frame, median / p95)

| Shader | 1920x1080 | 2560x1440 | 3440x1440 | 3840x2160 |
|---|---:|---:|---:|---:|
| digital-glitch | 42.4 / 42.8 | 79.5 / 85.3 | 101.6 / 107.3 | 157.7 / 163.4 |
| alien-interface | 60.5 / 62.6 | 107.5 / 109.8 | 147.2 / 157.4 | 229.0 / 234.2 |
| matrix-rain | 64.0 / 71.1 | 111.8 / 119.1 | 153.2 / 163.1 | 238.7 / 248.8 |
| hexagonal-grid | 71.3 / 77.9 | 109.2 / 115.7 | 152.9 / 155.6 | 249.4 / 265.3 |
| black-hole | 71.8 / 74.4 | 129.1 / 138.0 | 190.1 / 203.7 | 283.8 / 294.4 |
| starfield | 72.8 / 75.9 | 141.8 / 144.1 | 181.3 / 202.2 | 285.5 / 300.8 |
| classic-crt | 73.1 / 77.4 | 131.8 / 146.6 | 179.3 / 189.2 | 286.7 / 291.9 |
| liquid-gradient | 73.6 / 77.5 | 125.9 / 129.9 | 165.3 / 171.4 | 283.3 / 287.1 |
| liquid-metal | 73.6 / 83.8 | 135.8 / 136.9 | 182.9 / 196.1 | 292.3 / 308.7 |
| liquid-glass | 76.2 / 79.1 | 128.4 / 134.1 | 178.3 / 183.3 | 287.5 / 297.4 |
| northern-lights | 81.4 / 84.6 | 157.5 / 176.8 | 189.4 / 197.7 | 322.9 / 339.8 |
| lightning | 88.3 / 93.7 | 139.4 / 146.5 | 192.5 / 202.6 | 330.4 / 349.5 |
| realistic-fire | 95.2 / 99.2 | 178.1 / 190.8 | 229.1 / 241.1 | 379.9 / 398.6 |
| fog | 101.6 / 106.4 | 171.8 / 175.4 | 238.3 / 253.3 | 407.2 / 442.0 |
| ender-portal | 102.8 / 108.7 | 184.9 / 199.4 | 254.1 / 260.9 | 431.6 / 458.2 |
| nebula | 106.5 / 108.7 | 191.7 / 199.0 | 241.1 / 252.2 | 402.0 / 413.0 |
| underwater-caustics | 107.5 / 112.1 | 177.6 / 179.7 | 246.5 / 249.7 | 403.4 / 407.9 |
| reality-break | 120.9 / 127.1 | 214.0 / 266.2 | 300.2 / 327.2 | 492.7 / 534.7 |
| fractal-zoom | 126.9 / 133.7 | 235.8 / 253.5 | 269.2 / 279.0 | 476.2 / 486.1 |
| ocean-waves | 130.1 / 137.4 | 217.6 / 226.2 | 290.7 / 302.3 | 503.4 / 515.3 |

Cost scales roughly with pixel count. 3840×2160 has 4× the pixels of 1920×1080 and costs about 3.7–4× as much.
The heaviest shaders here (ocean-waves, fractal-zoom, reality-break) cost about 3× the lightest
(digital-glitch). `--quality eco` lowers octave, step and layer counts.

## Practical guidance

* Ghostty only redraws the shader while animating. With `custom-shader-animation = true` (the
  default), that only happens while the window is focused.
* On laptops or iGPUs, use `--quality eco` or the `subtle` preset.
* For a static look (`@animated false`, e.g. classic-crt, amber-terminal), set
  `custom-shader-animation = false`: Ghostty then runs the shader only when it redraws the
  terminal, not every frame.

## Contributing measurements

```sh
benchmarks/run.sh                       # representative set, 4 resolutions
GHOSTFX_BENCH_ALL=1 benchmarks/run.sh   # every shader
```

Open a PR with the resulting `benchmarks/results.json`, plus your GPU, driver and OS. Real GPU
numbers, particularly from an RTX 4090 at 3440×1440 and from Apple Silicon, are the most-wanted
contribution before v1.0.


### Headless Linux with EGL

The renderer still uses ModernGL's default backend unless you opt into EGL.
For an RTX 4090 headless run, set the expected renderer so an accidental
software fallback fails instead of being reported as a hardware measurement:

```sh
env -u DISPLAY -u WAYLAND_DISPLAY GHOSTFX_GL_BACKEND=egl \
  GHOSTFX_REQUIRE_GL_RENDERER="RTX 4090" \
  GHOSTFX_BENCH_OUT=/tmp/ghostfx-rtx4090.json \
  GHOSTFX_BENCH_ALL=1 benchmarks/run.sh
```

If library discovery fails, set `GHOSTFX_LIBEGL` and optionally `GHOSTFX_LIBGL`
to the absolute paths of the system EGL/OpenGL loader libraries. On GLVND
systems, `__EGL_VENDOR_LIBRARY_FILENAMES` can select the NVIDIA EGL vendor JSON
for this process. The selected NVIDIA userspace must match the loaded kernel
driver; inspect `/proc/driver/nvidia/version` on Linux. Correct the benchmark
process environment rather than changing the active desktop's graphics stack.
The JSON output identifies the OpenGL renderer, vendor and driver version.

These are offscreen draw timings, not interactive Ghostty FPS. GPU timer
queries include drawing to the target and exclude shader compilation, context
creation and terminal presentation. The separately measured wall mean includes
CPU draw submission and waiting on the query results. Clocks, desktop load and
sample order can affect timings, so include the run method and driver when
reporting results.


### RTX 4090 sweep (2026-12-03 UTC)

All 253 balanced presets ran at each of four target sizes on NVIDIA driver
620.73.04: 1,012 shader/size combinations, five warm-up draws and 20 timed draws
per combination. The RTX 4090 renderer was verified for every combination.
[Raw GPU and wall timings](../benchmarks/results-rtx4090.json).

| Size | Median of shader medians (ms) | Median of shader p95s (ms) | Worst shader p95 (ms) |
| --- | ---: | ---: | ---: |
| 1920x1080 | 0.3369 | 0.3594 | 2.4494 |
| 2560x1440 | 0.7276 | 0.8387 | 3.9270 |
| 3440x1440 | 0.5591 | 0.5837 | 3.2993 |
| 3840x2160 | 0.3881 | 0.3942 | 5.2285 |

This is one uncontrolled-clock sweep per resolution, run sequentially in the
order 3440×1440, 1920×1080, 2560×1440, 3840×2160. The catalog aggregate is not
monotonic with resolution, so do not treat ratios as controlled scaling data.
At 3440×1440, the highest measured p95 was 3.2993 ms. That is GPU draw time
only, not an end-to-end frame-time or refresh-rate guarantee.


### Classify measured frame-budget use offline

```sh
ghostfx performance benchmarks/results-rtx4090.json --fps 180 --top 5
ghostfx performance benchmarks/results-rtx4090.json --resolution 3440x1440 \
  --preset balanced --quality preset-default --fps 180 --json
```

The selected FPS only sets a reference time budget: `1000 / FPS` ms. A measured
offscreen GPU p95 using up to 25% of that budget is `low-share`, up to 50%
is `medium-share`, up to 100% is `high-share`, and above 100% is
`over-budget`. These are reporting thresholds, not Ghostty performance
recommendations. With multiple measured resolutions, the shader summary uses
its highest measured p95, **not** presumed 4K performance and not the slowest
individual frame. The report never interpolates unmeasured sizes or profiles,
and JSON shows how many sizes were measured for each shader. Twenty samples
give a coarse p95. Run order, clocks, load, driver, fixture, and quality matter.

For a new dataset, use `ghostfx benchmark --all --frames 20 --report-format
--save /tmp/ghostfx-bench.json` under the intended environment. The extra
metadata includes backend, GPU/driver, preset, optional quality override, and
sample count. Legacy raw/software tables are not classified against hardware
budgets. The `performance` command only reads the file and writes to stdout;
it does not change settings or run GPU work.

### Private Ghostty Wayland presentation feedback

This is a **different measurement** from the offscreen GPU query: Ghostty
submits a window frame and a Wayland compositor reports a presentation timestamp.
Run a single window in a **disposable compositor session**, with a private
home/config, synthetic terminal text, and a finite duration. Enable
`WAYLAND_DEBUG=client` for that client only; never collect a real desktop or
work terminal trace. Record the compositor renderer, Ghostty’s EGL vendor,
driver and version, window size, nominal refresh and any CPU presentation
fallback separately. Then run:

```sh
python3 scripts/wayland-pacing.py private-client.log --warmup-seconds 1
```

The offline helper selects the only xdg-toplevel, pairs its
`wp_presentation_feedback.presented` events with their surface requests,
deduplicates equal timestamps, and reports p95/max presentation intervals
and discarded feedback separately. It refuses a callback-only or multi-window
trace. Headless compositors report virtual output timing, not physical
scanout, shader draw time, or input latency.

Equal nonzero compositor refresh hints do **not** prove a fixed display
mode. The helper distinguishes v3 fixed/variable rate flags from older or
unspecified flags, and checks the synchronized output of each measured
frame. It suppresses the 1.5× reference count for variable or mixed
modes, switched or unidentified outputs, and inconsistent/zero refresh
hints. Stable legacy output can still have a heuristic reference, marked
`legacy-or-unspecified-hint`. If a stable fixed-rate trace supplies a
consistent, nonzero vertical-retrace counter, the helper can additionally
report unobserved retraces between recorded presentations. Those are not
a count of application-rendered frames dropped or proof of hardware scanout.

A private Ghostty 1.4.0/GTK + Weston 16 headless EGL run using NVIDIA
620.73.04 verified graphics processes on RTX 4090 for an animated
minimal control and Ender Portal. At the virtual 60 Hz setpoint and after
the first second, the control had 542 presentations (p95 16.667 ms, maximum
16.667 ms) and Ender Portal 543 (p95 16.667 ms, maximum 18.422 ms) over
roughly nine seconds each. **GTK fell back to CPU presentation** after a
DMA-BUF modifier import failure, despite hardware OpenGL rendering.
Do not extrapolate this run to a physical or high-refresh display.
