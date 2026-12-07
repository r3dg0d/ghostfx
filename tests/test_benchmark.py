import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from ghostfx.cli import main
from ghostfx.render import Renderer, _ctx


@pytest.mark.parametrize(
    ("options", "error"),
    [
        (["--frames", "0"], "--frames must be positive"),
        (["--frames", "-1"], "--frames must be positive"),
        (["--sizes", "1920x0"], "invalid benchmark size"),
        (["--sizes", "1920x1080,bad"], "invalid benchmark size"),
    ],
)
def test_benchmark_rejects_bad_inputs_without_gpu(options, error, capsys):
    assert main(["benchmark", "classic-crt", *options]) == 1
    assert error in capsys.readouterr().err


def test_benchmark_even_median_and_nearest_rank_p95():
    timings = iter([7_000_000, 2_000_000])

    class Timer(nullcontext):
        def __init__(self, elapsed):
            super().__init__()
            self.elapsed = elapsed

    def query(*, time):
        assert time
        return Timer(next(timings))

    ctx = SimpleNamespace(finish=lambda: None, info={"GL_RENDERER": "test renderer"}, query=query)
    renderer = SimpleNamespace(ctx=ctx, draw=lambda *args: None, w=1, h=1)
    results = Renderer.benchmark(renderer, frames=2, warmup=0)
    assert results["gpu_ms_median"] == 4.5
    assert results["gpu_ms_p95"] == 7.0


@pytest.fixture
def standalone_context(monkeypatch):
    for var in ("GHOSTFX_GL_BACKEND", "GHOSTFX_LIBGL", "GHOSTFX_LIBEGL", "GHOSTFX_REQUIRE_GL_RENDERER"):
        monkeypatch.delenv(var, raising=False)
    calls = []
    ctx = SimpleNamespace(
        info={"GL_RENDERER": "NVIDIA GeForce RTX 4090"},
        release=lambda: calls.append("release"),
    )

    def create(**kwargs):
        calls.append(kwargs)
        return ctx

    monkeypatch.setitem(sys.modules, "moderngl", SimpleNamespace(create_standalone_context=create))
    return ctx, calls


def test_context_keeps_default_backend(standalone_context):
    ctx, calls = standalone_context
    assert _ctx() is ctx
    assert calls == [{"require": 430}]


def test_context_passes_egl_libraries_and_accepts_renderer(standalone_context, monkeypatch):
    ctx, calls = standalone_context
    monkeypatch.setenv("GHOSTFX_GL_BACKEND", "egl")
    monkeypatch.setenv("GHOSTFX_LIBGL", "/opt/driver/libGL.so.1")
    monkeypatch.setenv("GHOSTFX_LIBEGL", "/opt/driver/libEGL.so.1")
    monkeypatch.setenv("GHOSTFX_REQUIRE_GL_RENDERER", "rtx 4090")
    assert _ctx() is ctx
    assert calls == [{"require": 430, "backend": "egl", "libgl": "/opt/driver/libGL.so.1",
                      "libegl": "/opt/driver/libEGL.so.1"}]


def test_context_rejects_unexpected_renderer(standalone_context, monkeypatch):
    _, calls = standalone_context
    monkeypatch.setenv("GHOSTFX_REQUIRE_GL_RENDERER", "llvmpipe")
    with pytest.raises(RuntimeError, match="does not match"):
        _ctx()
    assert calls == [{"require": 430}, "release"]


@pytest.mark.parametrize(("var", "value"), [("GHOSTFX_GL_BACKEND", "auto"), ("GHOSTFX_LIBEGL", "libEGL.so.1")])
def test_context_rejects_invalid_backend_configuration(standalone_context, monkeypatch, var, value):
    _, calls = standalone_context
    monkeypatch.setenv(var, value)
    with pytest.raises(ValueError, match=var):
        _ctx()
    assert not calls
