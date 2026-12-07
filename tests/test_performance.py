from __future__ import annotations

import json
from pathlib import Path

import pytest

from ghostfx.cli import main
from ghostfx.performance import report

ROOT = Path(__file__).resolve().parents[1]


def data():
    trace = {"renderer": "Test GPU", "gl_vendor": "Vendor", "gl_version": "4.6 driver"}
    document = {
        "schema_version": 1, "method": "offscreen-gl-time-elapsed", "p95_method": "nearest-rank",
        "backend": "EGL", "preset": "balanced", "quality_override": None,
        "warmup_frames": 5, "measured_frames": 20, "shaders": {},
        **trace,
    }
    for name, width, p95 in [("low", 160, 2.5), ("medium", 160, 5),
                             ("high", 160, 10), ("over", 160, 10.01), ("over", 320, 4)]:
        document["shaders"].setdefault(name, {})[f"{width}x96"] = {
            **trace, "width": width, "height": 96, "frames": 20,
            "gpu_ms_median": 0.1, "gpu_ms_p95": p95,
        }
    return document


def as_json(tmp_path, document):
    path = tmp_path / "data.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_boundaries_use_p95_and_worst_is_not_assumed_highest_resolution(tmp_path):
    result = report(as_json(tmp_path, data()), fps=100)
    assert result["per_resolution"]["160x96"]["classification_counts"] == {
        "low-share": 1, "medium-share": 1, "high-share": 1, "over-budget": 1,
    }
    worst = result["worst_measured_p95_by_shader"][0]
    assert worst["shader"] == "over" and worst["resolution"] == "160x96"
    assert worst["measured_sizes"] == 2
    assert result["case_count"] == 5 and result["shader_count"] == 4


@pytest.mark.parametrize("field,value,match", [
    ("width", 161, "dimensions"),
    ("frames", 19, "frame count"),
    ("renderer", "Different GPU", "metadata"),
    ("gl_vendor", "Different vendor", "metadata"),
    ("gl_version", "Different driver", "metadata"),
    ("gpu_ms_p95", float("nan"), "finite"),
    ("gpu_ms_p95", 0.001, "below median"),
])
def test_rejects_bad_measurements(tmp_path, field, value, match):
    document = data()
    document["shaders"]["low"]["160x96"][field] = value
    with pytest.raises(ValueError, match=match):
        report(as_json(tmp_path, document), fps=60)


@pytest.mark.parametrize("field,value,match", [
    ("renderer", "llvmpipe", "software"),
    ("quality_override", "invented", "override"),
    ("method", "wall clock", "queries"),
    ("backend", "unknown", "backend"),
    ("measured_frames", True, "measured frames"),
])
def test_rejects_bad_metadata(tmp_path, field, value, match):
    document = data()
    document[field] = value
    with pytest.raises(ValueError, match=match):
        report(as_json(tmp_path, document), fps=60)


def test_refuses_unmeasured_options_and_nonfinite_budget(tmp_path):
    path = as_json(tmp_path, data())
    for options, error in [
        ({"resolution": "832x480"}, "was not measured"), ({"preset": "subtle"}, "was not measured"),
        ({"quality": "eco"}, "was not measured"), ({"fps": float("inf")}, "between"),
    ]:
        with pytest.raises(ValueError, match=error):
            report(path, **({"fps": 180} | options))


def test_actual_cli_classifies_all_1012_retained_cases(capsys):
    path = ROOT / "benchmarks" / "results-rtx4090.json"
    assert main(["performance", str(path), "--fps", "180", "--preset", "balanced",
                 "--quality", "preset-default", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["case_count"] == 1012 and result["shader_count"] == 253
    assert len(result["per_resolution"]) == 4
    assert all(len(r["cases"]) == 253 for r in result["per_resolution"].values())
    worst = result["worst_measured_p95_by_shader"][0]
    assert worst["shader"] == "neural-network" and worst["p95_ms"] == pytest.approx(5.2285)
    assert "not interactive Ghostty FPS" in result["limitation"]


def test_retained_software_data_is_not_classified(capsys):
    assert main(["performance", str(ROOT / "benchmarks" / "results.json")]) == 1
    assert "version-1" in capsys.readouterr().err


def test_benchmark_can_write_a_report_dataset_without_running_real_gpu(tmp_path, monkeypatch):
    from ghostfx import render

    row = data()["shaders"]["low"]["160x96"]

    class FakeRenderer:
        def __init__(self, src, w, h):
            assert src and (w, h) == (160, 96)

        def benchmark(self, frames):
            assert frames == 20
            return row

        def release(self):
            pass

    monkeypatch.setattr(render, "Renderer", FakeRenderer)
    monkeypatch.setenv("GHOSTFX_GL_BACKEND", "egl")
    path = tmp_path / "fresh.json"
    args = ["benchmark", "classic-crt", "--sizes", "160x96", "--frames", "20", "--save", str(path)]
    assert main([*args, "--report-format", "--quality", "eco"]) == 0
    result = report(path, fps=100, quality="eco")
    assert result["case_count"] == 1 and result["measurement"]["backend"] == "EGL"
    assert main(args) == 0
    assert "classic-crt" in json.loads(path.read_text())
