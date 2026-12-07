from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "wayland-pacing.py"
report = runpy.run_path(str(SCRIPT))["report"]
TOPLEVEL = [
    "-> xdg_wm_base#7.get_xdg_surface(new id xdg_surface#8, wl_surface#12)",
    "-> xdg_surface#8.get_toplevel(new id xdg_toplevel#9)",
]


def event(stamp, surface=12, callback=30, refresh=16_666_666, outputs=(15,), seq=0, flags=0):
    sec, nanos = divmod(stamp, 1_000_000_000)
    return [
        f"-> wp_presentation#7.feedback(wl_surface#{surface}, new id wp_presentation_feedback#{callback})",
        *(f"wp_presentation_feedback#{callback}.sync_output(wl_output#{output})" for output in outputs),
        f"wp_presentation_feedback#{callback}.presented({sec >> 32}, {sec & 0xffffffff}, {nanos}, {refresh}, "
        f"{seq >> 32}, {seq & 0xffffffff}, {flags})",
    ]


def test_counts_only_unique_presentations_of_the_toplevel_and_reused_ids():
    data = TOPLEVEL + ["info(opengl): EGL vendor=NVIDIA", "asking renderer for CPU presentation"]
    origin = (1 << 32) * 1_000_000_000
    for n in (0, 16, 16, 33, 66):
        data.extend(event(origin+n*1_000_000))
        data.extend(event(origin+n*1_000_000+3_000_000, surface=31))
    data.extend([
        "-> wl_surface#12.frame(new id wl_callback#31)",
        "wl_callback#31.done(200)",
        "-> wp_presentation#7.feedback(wl_surface#12, new id wp_presentation_feedback#30)",
        "wp_presentation_feedback#30.discarded()",
    ])
    result = report(data, warmup_s=0)
    assert result["unique_presentations"] == 4
    assert result["duplicate_timestamp_events"] == 1
    assert result["discarded_feedback_entire_trace"] == 1
    assert result["presentation_interval_ms"] == {"median": 17, "p95": 33, "max": 33}
    assert result["intervals_over_1_5_refresh"] == 1
    assert result["cadence_reference_kind"] == "legacy-or-unspecified-hint"
    assert result["unobserved_retraces_between_presentations"] is None
    assert result["client_egl_vendor"] == "NVIDIA" and result["cpu_presentation_fallback_logged"] is True


def test_cli_reports_protocol_intervals_without_inventing_refresh(tmp_path):
    trace = tmp_path / "private.log"
    trace.write_text("\n".join(TOPLEVEL + sum(
        (event(t, refresh=0) for t in (0, 1_000_000_000, 1_033_000_000, 1_067_000_000)), [])))
    output = subprocess.check_output([sys.executable, str(SCRIPT), str(trace)], text=True)
    result = json.loads(output)
    assert result["unique_presentations"] == 3
    assert result["presentation_interval_ms"]["p95"] == 34
    assert result["reported_refresh_interval_ms"] is None
    assert result["intervals_over_1_5_refresh"] is None
    assert "not GPU draw time" in result["limitation"]


def test_rejects_callback_only_or_ambiguous_traces():
    with pytest.raises(ValueError, match="callbacks are not presents"):
        report(TOPLEVEL + ["wl_callback#31.done(200)"])
    with pytest.raises(ValueError, match="exactly one"):
        report(TOPLEVEL + [
            "-> xdg_wm_base#7.get_xdg_surface(new id xdg_surface#18, wl_surface#22)",
            "-> xdg_surface#18.get_toplevel(new id xdg_toplevel#19)",
        ])

@pytest.mark.parametrize(("outputs", "flags", "mode", "status"), [
    ([(15,)] * 3, 0x20, "variable-rate", "stable"),
    ([(15,), (19,), (15,)], 0x10, "fixed-rate", "switched-or-ambiguous"),
    ([(15,), (), (15,)], 0x10, "fixed-rate", "unidentified"),
])
def test_never_applies_same_nonzero_hint_across_vrr_or_unknown_output(outputs, flags, mode, status):
    frames = TOPLEVEL + sum(
        (event(n * 30_000_000, outputs=ids, flags=flags, seq=n + 1) for n, ids in enumerate(outputs)), [],
    )
    result = report(frames, warmup_s=0)
    assert result["reported_refresh_interval_ms"] == 16.666666
    assert result["usable_cadence_reference_ms"] is None
    assert result["cadence_reference_kind"] is None
    assert result["presentation_interval_ms"]["p95"] == 30.0
    assert result["intervals_over_1_5_refresh"] is None
    assert result["unobserved_retraces_between_presentations"] is None
    assert result["compositor_refresh_mode"] == mode
    assert result["synchronized_output_status"] == status


def test_fixed_rate_can_use_multiple_bindings_and_the_full_retrace_counter():
    frames = TOPLEVEL + [
        '-> wl_registry#2.bind(21, "wl_output", 4, new id [unknown]#15)',
        '-> wl_registry#2.bind(21, "wl_output", 4, new id wl_output#19)',
    ]
    for ms, outputs, counter in [
        (0, (15, 19), (1 << 32) - 1),
        (16, (15,), 1 << 32),
        (50, (19,), (1 << 32) + 2),
    ]:
        frames.extend(event(ms * 1_000_000, outputs=outputs, flags="0x10", seq=counter))
    result = report(frames, warmup_s=0)
    assert result["synchronized_output_status"] == "stable"
    assert result["cadence_reference_kind"] == "fixed-rate"
    assert result["unobserved_retraces_between_presentations"] == 1
    assert result["intervals_over_1_5_refresh"] == 1


def test_mixed_modes_or_inconsistent_counters_do_not_invent_fixed_pacing():
    def frames(flags, seqs):
        return TOPLEVEL + sum(
            (event(n * 20_000_000, flags=flag, seq=seq) for n, (flag, seq) in enumerate(zip(flags, seqs, strict=True))), [],
        )
    mixed = report(frames([0, 0x10, 0x20], [1, 2, 4]), warmup_s=0)
    assert mixed["compositor_refresh_mode"] == "mixed"
    assert mixed["intervals_over_1_5_refresh"] is None
    invalid = report(frames([0x10] * 3, [1, 1, 2]), warmup_s=0)
    assert invalid["unobserved_retraces_between_presentations"] is None
    with pytest.raises(ValueError, match="refresh mode flags"):
        report(frames([0x30] * 3, [1, 2, 3]), warmup_s=0)


def test_refuses_second_toplevel_even_when_wayland_reuses_its_object_ids():
    with pytest.raises(ValueError, match="exactly one"):
        report(TOPLEVEL + event(0) + TOPLEVEL, warmup_s=0)

def test_independent_wayland_dmabuf_fallback_warning_is_not_lost():
    frames = TOPLEVEL + ["info(opengl): EGL vendor=Mesa Project",
                        "warning(opengl): failed to export DMABUF, falling back to CPU presentation"]
    for n in range(3):
        frames.extend(event(n * 16_666_666))
    result = report(frames, warmup_s=0)
    assert result["cpu_presentation_fallback_logged"] is True
    assert result["client_egl_vendor"] == "Mesa Project"
