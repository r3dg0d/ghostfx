"""Classify recorded offscreen timings without starting a renderer."""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .meta import PROFILES

METHOD = "offscreen-gl-time-elapsed"
P95_METHOD = "nearest-rank"
CLASSES = ("low-share", "medium-share", "high-share", "over-budget")
LIMITATION = ("Offscreen shader GPU query time only: not interactive Ghostty FPS, "
              "display presentation, input latency, or a guarantee of remaining headroom.")
_SIZE = re.compile(r"[1-9][0-9]{0,4}x[1-9][0-9]{0,4}\Z")
_PRESET = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_SOFTWARE = re.compile(r"llvmpipe|softpipe|swrast|swiftshader|software raster", re.I)


def _object(pairs):
    outcome = {}
    for key, value in pairs:
        if key in outcome:
            raise ValueError(f"duplicate benchmark key: {key}")
        outcome[key] = value
    return outcome


def _string(meta: dict[str, Any], key: str) -> str:
    value = meta.get(key)
    if not isinstance(value, str) or not value.isprintable() or not value.strip() or value.strip() == "?":
        raise ValueError(f"benchmark metadata requires {key}")
    return value


def _positive(value: Any, label: str) -> float:
    if type(value) not in {int, float} or not 0 < value <= 1e9 or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite positive timing")
    return float(value)


def _classification(share: float) -> str:
    if share <= 0.25:
        return CLASSES[0]
    if share <= 0.50:
        return CLASSES[1]
    if share <= 1.00:
        return CLASSES[2]
    return CLASSES[3]


def report(path: Path, *, fps: float, resolution: str | None = None,
           preset: str | None = None, quality: str | None = None) -> dict[str, Any]:
    if not math.isfinite(fps) or not 1 <= fps <= 1000:
        raise ValueError("target frame rate must be between 1 and 1000")
    if resolution is not None and not _SIZE.fullmatch(resolution):
        raise ValueError("resolution must be WIDTHxHEIGHT, such as 3440x1440")
    source = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)
    if not isinstance(source, dict) or type(source.get("schema_version")) is not int or source["schema_version"] != 1:
        raise ValueError("expected a version-1 offscreen benchmark report dataset, not raw or software timings")
    if source.get("method") != METHOD or source.get("p95_method") != P95_METHOD:
        raise ValueError("benchmark must record offscreen GL timer queries and nearest-rank p95")
    backend = _string(source, "backend")
    if backend not in {"EGL", "ModernGL-default"}:
        raise ValueError("unrecognized benchmark backend")
    trace = {key: _string(source, key) for key in ("renderer", "gl_vendor", "gl_version")}
    if _SOFTWARE.search(trace["renderer"]):
        raise ValueError("software rendering cannot be classified against hardware frame budgets")
    used_preset = _string(source, "preset")
    if not _PRESET.fullmatch(used_preset):
        raise ValueError("invalid benchmark preset metadata")
    if "quality_override" not in source:
        raise ValueError("benchmark metadata must specify quality_override (null for preset defaults)")
    override = source["quality_override"]
    if override is not None and (not isinstance(override, str) or override not in PROFILES):
        raise ValueError("invalid benchmark quality override")
    if preset is not None and used_preset != preset:
        raise ValueError(f"preset {preset!r} was not measured in this dataset")
    if quality is not None and (override or "preset-default") != quality:
        raise ValueError(f"quality {quality!r} was not measured in this dataset")
    frames, warmup = source.get("measured_frames"), source.get("warmup_frames")
    if type(frames) is not int or frames < 20 or type(warmup) is not int or warmup < 1:
        raise ValueError("benchmark metadata must specify at least 20 measured frames and one warm-up")
    commit = source.get("source_commit")
    if commit is not None and (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{7,64}", commit)):
        raise ValueError("invalid benchmark source commit metadata")
    shaders = source.get("shaders")
    if not isinstance(shaders, dict) or not shaders:
        raise ValueError("benchmark dataset contains no shader cases")
    frame_budget = 1000 / fps
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sizes: set[str] = set()
    for sid, cases in shaders.items():
        if not _PRESET.fullmatch(sid) or not isinstance(cases, dict) or not cases:
            raise ValueError(f"invalid benchmark cases for shader {sid!r}")
        for size, row in cases.items():
            where = f"{sid} {size}"
            if not _SIZE.fullmatch(size) or not isinstance(row, dict):
                raise ValueError(f"invalid resolution or measurement for {where}")
            sizes.add(size)
            dimensions = [row.get("width"), row.get("height")]
            if any(type(v) is not int or v < 1 for v in dimensions) or size != f"{dimensions[0]}x{dimensions[1]}":
                raise ValueError(f"measured dimensions do not match {where}")
            if type(row.get("frames")) is not int or row["frames"] != frames:
                raise ValueError(f"measured frame count differs from report metadata for {where}")
            if any(row.get(k) != v for k, v in trace.items()):
                raise ValueError(f"mixed or missing renderer, vendor or driver metadata for {where}")
            median = _positive(row.get("gpu_ms_median"), where + " median")
            p95 = _positive(row.get("gpu_ms_p95"), where + " p95")
            if p95 < median:
                raise ValueError(f"p95 is below median for {where}")
            if resolution is None or resolution == size:
                share = p95 / frame_budget
                groups[size].append({"shader": sid, "median_ms": median, "p95_ms": p95,
                                     "budget_percent": round(share * 100, 3), "class": _classification(share)})
    if not groups:
        raise ValueError(f"resolution {resolution!r} was not measured; available: {', '.join(sorted(sizes))}")

    def summary(rows):
        counts = Counter(row["class"] for row in rows)
        return {key: counts[key] for key in CLASSES}

    worst: dict[str, dict[str, Any]] = {}
    case_rows = {}
    for size, rows in sorted(groups.items(), key=lambda kv: tuple(map(int, kv[0].split("x")))):
        ordered = sorted(rows, key=lambda row: (-row["p95_ms"], row["shader"]))
        case_rows[size] = {"classification_counts": summary(ordered), "cases": ordered}
        for row in ordered:
            sid = row["shader"]
            previous = worst.get(sid)
            if previous is None:
                worst[sid] = {**row, "resolution": size, "measured_sizes": 1}
            else:
                n = previous["measured_sizes"] + 1
                if row["p95_ms"] > previous["p95_ms"]:
                    worst[sid] = {**row, "resolution": size, "measured_sizes": n}
                else:
                    previous["measured_sizes"] = n
    max_rows = sorted(worst.values(), key=lambda row: (-row["p95_ms"], row["shader"]))
    return {
        "measurement": {"method": METHOD, "p95_method": P95_METHOD, "backend": backend, **trace,
                        "preset": used_preset, "quality_override": override, "measured_frames": frames,
                        "warmup_frames": warmup, "source_commit": commit},
        "target_fps_budget_only": fps, "frame_budget_ms": frame_budget,
        "thresholds_percent": {"low-share": 25, "medium-share": 50, "high-share": 100},
        "case_count": sum(len(rows) for rows in groups.values()),
        "shader_count": len(max_rows), "per_resolution": case_rows,
        "worst_measured_p95_by_shader": max_rows, "worst_case_classification_counts": summary(max_rows),
        "limitation": LIMITATION,
    }
