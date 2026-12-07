#!/usr/bin/env python3
"""Summarize compositor presentation feedback from a private Wayland client trace.

Only one application's xdg-toplevel feedback is counted. Never launches a client
or compositor, reads desktop settings, or interprets frame callbacks as presents.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path

MAKE_SURFACE = re.compile(r"-> xdg_wm_base#\d+\.get_xdg_surface\(new id xdg_surface#(\d+), wl_surface#(\d+)\)")
MAKE_TOPLEVEL = re.compile(r"-> xdg_surface#(\d+)\.get_toplevel\(")
OUTPUT_BIND = re.compile(r'-> wl_registry#\d+\.bind\((\d+), "wl_output", \d+, new id (?:wl_output|\[unknown\])#(\d+)\)')
SYNC_OUTPUT = re.compile(r"wp_presentation_feedback#(\d+)\.sync_output\(wl_output#(\d+)\)")
REQUEST = re.compile(r"-> wp_presentation#\d+\.feedback\(wl_surface#(\d+), new id wp_presentation_feedback#(\d+)\)")
PRESENTED = re.compile(
    r"wp_presentation_feedback#(\d+)\.presented\((\d+), (\d+), (\d+), (\d+), (\d+), (\d+), (0x[\da-fA-F]+|\d+)\)"
)
DISCARDED = re.compile(r"wp_presentation_feedback#(\d+)\.discarded\(")
VENDOR = re.compile(r"EGL vendor\s*[:=]\s*(.+)")


_FIXED_RATE = 0x10
_VARIABLE_RATE = 0x20


def _pacing_output(frames: list[tuple[int, int, frozenset[tuple[str, int]], int, int]]) -> dict:
    """Distinguish compositor hints from a known constant/variable refresh mode."""
    modes = {
        "fixed-rate" if flags & _FIXED_RATE else "variable-rate" if flags & _VARIABLE_RATE else "unspecified"
        for _, _, _, _, flags in frames
    }
    mode = next(iter(modes)) if len(modes) == 1 else "mixed"
    outputs = {outputs for _, _, outputs, _, _ in frames}
    if any(len(ids) > 1 for ids in outputs) or len(set().union(*outputs)) > 1:
        output_status = "switched-or-ambiguous"
    elif len(outputs) == 1 and all(len(ids) == 1 for ids in outputs):
        output_status = "stable"
    else:
        output_status = "unidentified"

    refreshes = {refresh for _, refresh, _, _, _ in frames}
    refresh_hint = next(iter(refreshes)) / 1_000_000 if len(refreshes) == 1 and 0 not in refreshes else None
    usable_budget = refresh_hint if output_status == "stable" and mode in {"fixed-rate", "unspecified"} else None

    by_timestamp: dict[int, set[int]] = {}
    for stamp, _, _, seq, _ in frames:
        by_timestamp.setdefault(stamp, set()).add(seq)
    gaps = None
    if usable_budget is not None and mode == "fixed-rate" and all(
        len(values) == 1 and 0 not in values for values in by_timestamp.values()
    ):
        counters = [next(iter(by_timestamp[stamp])) for stamp in sorted(by_timestamp)]
        if all(a < b for a, b in pairwise(counters)):
            gaps = sum(b - a - 1 for a, b in pairwise(counters))
    return {
        "compositor_refresh_mode": mode,
        "synchronized_output_status": output_status,
        "reported_refresh_interval_ms": refresh_hint,
        "usable_cadence_reference_ms": usable_budget,
        "cadence_reference_kind": (
            "fixed-rate" if usable_budget is not None and mode == "fixed-rate"
            else "legacy-or-unspecified-hint" if usable_budget is not None else None
        ),
        "unobserved_retraces_between_presentations": gaps,
    }


def report(lines: Iterable[str], warmup_s: float = 1.0) -> dict:
    """Extract only unique protocol presentation timestamps from a single surface."""
    if not math.isfinite(warmup_s) or not 0 <= warmup_s <= 86_400:
        raise ValueError("warm-up duration must be between 0 and 86400 seconds")
    xdg_surfaces = {}
    toplevels = []
    output_ids = {}
    requests = {}
    by_surface = {}
    discarded: dict[int, int] = {}
    vendor: str | None = None
    cpu_fallback = False

    for line in lines:
        if match := VENDOR.search(line):
            value = match[1].strip()
            if value.isprintable():
                vendor = value
        if ("asking renderer for CPU presentation" in line
                or "falling back to CPU presentation" in line):
            cpu_fallback = True
        if match := OUTPUT_BIND.search(line):
            global_id, binding = map(int, match.groups())
            output_ids[binding] = global_id
        elif match := MAKE_SURFACE.search(line):
            xdg_surfaces[int(match[1])] = int(match[2])
        elif match := MAKE_TOPLEVEL.search(line):
            if (surface := xdg_surfaces.get(int(match[1]))) is not None:
                toplevels.append(surface)
        elif match := REQUEST.search(line):
            surface, callback = map(int, match.groups())
            requests[callback] = (surface, set())
        elif match := SYNC_OUTPUT.search(line):
            callback, binding = map(int, match.groups())
            if request := requests.get(callback):
                # Multiple client wl_output bindings may refer to one global.
                output = ("global", output_ids[binding]) if binding in output_ids else ("binding", binding)
                request[1].add(output)
        elif match := PRESENTED.search(line):
            callback, sec_hi, sec_lo, nsec, refresh, seq_hi, seq_lo = map(int, match.groups()[:-1])
            raw_flags = match[8]
            flags = int(raw_flags, 16 if raw_flags.startswith("0x") else 10)
            if request := requests.pop(callback, None):
                surface, outputs = request
                if nsec >= 1_000_000_000 or max(sec_hi, sec_lo, refresh, seq_hi, seq_lo, flags) > 0xffffffff:
                    raise ValueError("invalid unsigned fields in presentation feedback")
                rate_flags = flags & (_FIXED_RATE | _VARIABLE_RATE)
                if rate_flags and (not refresh or rate_flags == (_FIXED_RATE | _VARIABLE_RATE)):
                    raise ValueError("inconsistent presentation refresh mode flags")
                time_ns = ((sec_hi << 32) | sec_lo) * 1_000_000_000 + nsec
                seq = (seq_hi << 32) | seq_lo
                by_surface.setdefault(surface, []).append((time_ns, refresh, frozenset(outputs), seq, flags))
        elif match := DISCARDED.search(line):
            if request := requests.pop(int(match[1]), None):
                surface = request[0]
                discarded[surface] = discarded.get(surface, 0) + 1

    if len(toplevels) != 1:
        raise ValueError("trace must contain exactly one xdg-toplevel; use one private client window")
    surface = toplevels[0]
    frames = by_surface.get(surface, [])
    if not frames:
        raise ValueError("no compositor presentation feedback for the toplevel; callbacks are not presents")
    warmup_end = min(stamp for stamp, *_ in frames) + round(warmup_s * 1_000_000_000)
    steady = [frame for frame in frames if frame[0] >= warmup_end]
    timestamps = sorted({frame[0] for frame in steady})
    if len(timestamps) < 3:
        raise ValueError("fewer than three unique presentations remain after warm-up")
    intervals = sorted((b - a) / 1_000_000 for a, b in pairwise(timestamps))
    provenance = _pacing_output(steady)
    cadence_reference = provenance["usable_cadence_reference_ms"]
    return {
        "client_egl_vendor": vendor,
        "cpu_presentation_fallback_logged": cpu_fallback,
        "wayland_surface_id": surface,
        "warmup_seconds_discarded": warmup_s,
        "unique_presentations": len(timestamps),
        "duplicate_timestamp_events": len(steady) - len(timestamps),
        "discarded_feedback_entire_trace": discarded.get(surface, 0),
        "measured_span_seconds": round((timestamps[-1] - timestamps[0]) / 1_000_000_000, 6),
        **provenance,
        "presentation_interval_ms": {
            "median": statistics.median(intervals),
            "p95": intervals[math.ceil(0.95 * len(intervals)) - 1],
            "max": intervals[-1],
        },
        "intervals_over_1_5_refresh": (
            sum(interval > 1.5 * cadence_reference for interval in intervals) if cadence_reference is not None else None
        ),
        "limitation": ("Compositor feedback for this client surface, not GPU draw time, "
                       "input latency, physical monitor measurement or proof of scanout."),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--warmup-seconds", type=float, default=1.0)
    args = parser.parse_args()
    try:
        with args.trace.open(encoding="utf-8", errors="replace") as source:
            print(json.dumps(report(source, args.warmup_seconds), indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
