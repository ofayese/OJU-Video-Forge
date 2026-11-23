"""Deterministic tests for scripts/qualify_llamacpp_runtime.py (non-runtime behavior).

No Docker daemon, no GPU and no network are touched: every subprocess and every HTTP
call is replaced. These tests pin the qualification probe's contract so a live run
cannot quietly regress it - in particular the exit codes and the two checks that were
previously wrong (a tautological shard check and a lenient invalid-schema check).
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

import httpx
import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "qualify_llamacpp_runtime.py"


@pytest.fixture(scope="module")
def probe():
    spec = importlib.util.spec_from_file_location("qualify_llamacpp_runtime", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ preflight
HEALTHY = {
    "{{.MemTotal}}|{{.NCPU}}|{{.ServerVersion}}": (0, "5097078784|16|28.4.1"),
    "grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree'": (
        0,
        "MemTotal:        4860000 kB\nMemAvailable:   3280000 kB\n"
        "SwapTotal:      57700000 kB\nSwapFree:       53700000 kB",
    ),
    "nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free": (
        0, "NVIDIA GeForce RTX 5070 Ti, 16303, 1166, 14830",
    ),
    "nvidia-smi --query-gpu=memory.used": (0, "1166"),
    "oju-video-forge:inference:lease": (0, "(nil)"),
    "LLEN rq:queue:gpu": (0, "0"),
    "docker ps --format {{.Names}}": (
        0, "\n".join(f"oju-video-forge-{n}-1" for n in
                     "api redis postgres ollama comfyui frontend dispatcher "
                     "render-worker docling-ocr watchtower".split()),
    ),
}


def _fake_run(healthy: bool = True):
    def run(args, timeout=60):
        joined = " ".join(args)
        for marker, value in HEALTHY.items():
            if marker in joined:
                if not healthy and marker.startswith("nvidia-smi"):
                    return 1, "no devices"
                return value
        return 1, f"unexpected command: {joined}"
    return run


def test_preflight_reports_ready_and_writes_machine_readable_json(probe, monkeypatch, tmp_path):
    monkeypatch.setattr(probe, "_run", _fake_run())
    out = tmp_path / "preflight.json"
    assert probe.preflight(str(out)) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["verdict"] == "READY_FOR_RUNTIME_AUTHORIZATION"
    assert payload["ok"] is True
    assert payload["measurements"]["vm_mem_total_bytes"] == 4860000 * 1024
    assert payload["measurements"]["linux_swap_free_bytes"] == 53700000 * 1024
    assert payload["measurements"]["gpu_free_mib"] == 14830


def test_preflight_blocks_without_gpu(probe, monkeypatch, tmp_path):
    monkeypatch.setattr(probe, "_run", _fake_run(healthy=False))
    out = tmp_path / "blocked.json"
    assert probe.preflight(str(out)) == 3
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["verdict"] == "BLOCKED"
    assert any(not c["passed"] for c in payload["checks"])


def test_preflight_never_issues_a_starting_or_pulling_command(probe, monkeypatch, tmp_path):
    seen: list[str] = []

    def recording(args, timeout=60):
        seen.append(" ".join(args))
        return _fake_run()(args, timeout)

    monkeypatch.setattr(probe, "_run", recording)
    probe.preflight(str(tmp_path / "p.json"))
    forbidden = ("compose up", "docker run --rm --network none -v", "docker pull",
                 "docker start", "docker create")
    assert not any(word in command for command in seen for word in forbidden)


def test_preflight_identity_checks_are_not_tautological(probe, monkeypatch, tmp_path):
    """The digest check must compare real values, not assert a constant."""
    monkeypatch.setattr(probe, "_run", _fake_run())
    monkeypatch.setattr(probe, "DIGEST_SHARD2", probe.DIGEST_SHARD1)
    out = tmp_path / "dup.json"
    assert probe.preflight(str(out)) == 3
    names = [c["name"] for c in json.loads(out.read_text())["checks"] if not c["passed"]]
    assert any("first shard" in name for name in names)


def test_preflight_shard_sizes_come_from_constants(probe, monkeypatch, tmp_path):
    monkeypatch.setattr(probe, "_run", _fake_run())
    monkeypatch.setattr(probe, "SHARD2_BYTES", 1)
    assert probe.preflight(str(tmp_path / "s.json")) == 3


# -------------------------------------------------------------- qualification
def _body(request: httpx.Request) -> dict:
    """Parse a request body from a MockTransport request.

    httpx hands the handler an unread stream, so ``request.content`` raises once it
    has been consumed. ``request.read()`` is the supported accessor.
    """
    return json.loads(request.read() or b"{}")


def _server(handler):
    return httpx.MockTransport(handler)


def _patch_client(probe, monkeypatch, handler):
    original = httpx.Client

    def factory(*args, **kwargs):
        kwargs.pop("base_url", None)
        kwargs["transport"] = _server(handler)
        kwargs["timeout"] = httpx.Timeout(30.0)
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", factory)
    monkeypatch.setattr(probe, "_run", _fake_run())


def _good_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/v1/models":
        return httpx.Response(200, json={"data": [{"id": probe_id()}]})
    body = _body(request)
    fmt = body.get("response_format") or {}
    kind = fmt.get("type")
    if kind == "no_such_structured_mode":
        return httpx.Response(400, json={"error": "unsupported response_format type"})
    if kind == "json_schema":
        # A constrained server cannot be made to emit undeclared keys.
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(
                {"answer": "ok", "steps": [{"id": "step-1", "text": "Open it."}]})},
                "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 12}})
    return httpx.Response(200, json={
        "choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]})


def probe_id():
    return "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"


def test_qualify_passes_against_a_conforming_server(probe, monkeypatch, tmp_path):
    _patch_client(probe, monkeypatch, _good_handler)
    out = tmp_path / "q.json"
    assert probe.qualify("http://llama-cpp:8080", str(out)) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["verdict"] == "QUALIFIED"
    assert payload["measurements"]["structured_completion_tokens"] == 12
    # Throughput is only asserted when the clock saw a real interval; a mocked
    # sub-microsecond round trip legitimately reports 0.0.
    assert "tokens_per_second" in payload["measurements"]


def test_json_stdout_is_a_single_parseable_document(probe, monkeypatch, capsys):
    monkeypatch.setattr(probe, "_run", _fake_run())
    assert probe.preflight(to_stdout=True) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)  # the whole of stdout, not a slice
    assert payload["verdict"] == "READY_FOR_RUNTIME_AUTHORIZATION"
    assert "VERDICT=" in captured.err


def test_qualify_requires_exact_served_model_id(probe, monkeypatch, tmp_path):
    def handler(request):
        if request.url.path == "/v1/models":
            # An alias-less server advertises a derived name, not the configured file.
            return httpx.Response(200, json={"data": [{"id": "qwen2.5-7b-instruct"}]})
        return _good_handler(request)

    _patch_client(probe, monkeypatch, handler)
    out = tmp_path / "alias.json"
    assert probe.qualify("http://llama-cpp:8080", str(out)) == 1
    names = [c["name"] for c in json.loads(out.read_text())["checks"] if not c["passed"]]
    assert any("served model id" in name for name in names)


def test_qualify_fails_when_unknown_mode_is_not_rejected(probe, monkeypatch, tmp_path):
    """A server that silently serves an unknown structured mode must fail."""

    def handler(request):
        body = _body(request)
        fmt = body.get("response_format") or {}
        if fmt.get("type") == "no_such_structured_mode":
            return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})
        return _good_handler(request)

    _patch_client(probe, monkeypatch, handler)
    out = tmp_path / "lenient.json"
    assert probe.qualify("http://llama-cpp:8080", str(out)) == 1
    names = [c["name"] for c in json.loads(out.read_text())["checks"] if not c["passed"]]
    assert any("unknown response_format" in name for name in names)


def test_qualify_fails_when_schema_is_not_enforced(probe, monkeypatch, tmp_path):
    """A build that leaks prompt-injected keys is not schema-enforced."""

    def handler(request):
        body = _body(request)
        fmt = body.get("response_format") or {}
        if fmt.get("type") == "json_schema":
            system = body["messages"][0]["content"]
            content = {"answer": "ok", "steps": []}
            if "debug" in system:  # the adversarial lane leaked
                content["debug"] = "leaked"
            return httpx.Response(200, json={"choices": [{
                "message": {"content": json.dumps(content)}}],
                "usage": {"completion_tokens": 5}})
        return _good_handler(request)

    _patch_client(probe, monkeypatch, handler)
    out = tmp_path / "leak.json"
    assert probe.qualify("http://llama-cpp:8080", str(out)) == 1
    names = [c["name"] for c in json.loads(out.read_text())["checks"] if not c["passed"]]
    assert any("enforced against prompt-injected" in name for name in names)


def test_qualify_fails_when_structured_output_has_extra_keys(probe, monkeypatch, tmp_path):
    def handler(request):
        body = _body(request)
        fmt = body.get("response_format") or {}
        if fmt.get("type") == "json_schema":
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
                "answer": "ok", "steps": [], "unexpected": 1})}}],
                "usage": {"completion_tokens": 5}})
        return _good_handler(request)

    _patch_client(probe, monkeypatch, handler)
    assert probe.qualify("http://llama-cpp:8080", str(tmp_path / "x.json")) == 1


def test_qualify_reports_unreachable_server_without_crashing(probe, monkeypatch, tmp_path):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    _patch_client(probe, monkeypatch, handler)
    out = tmp_path / "down.json"
    assert probe.qualify("http://llama-cpp:8080", str(out)) == 1
    assert json.loads(out.read_text())["verdict"] == "FAILED"


# ------------------------------------------------------------ script surface
def test_usage_exit_code(probe):
    assert probe.main([]) == 2


def test_synthetic_evidence_is_deterministic_and_schema_shaped(probe):
    evidence = probe.synthetic_evidence()
    assert evidence == probe.synthetic_evidence()
    ids = [s["id"] for s in evidence["approved_steps"]]
    assert ids == ["step-1", "step-2"]
    assert all(step["decision"] == "accepted" for step in evidence["approved_steps"])
    assert {f["id"] for f in evidence["frames"]} == {
        ref for step in evidence["approved_steps"] for ref in step["evidence"]}


def test_kv_cache_estimate_scales_with_context(probe):
    assert probe._kv_cache_gib(4096, 1) == pytest.approx(0.21875, rel=1e-3)
    assert probe._kv_cache_gib(8192, 1) == pytest.approx(0.4375, rel=1e-3)
    assert probe._kv_cache_gib(4096, 2) == pytest.approx(0.4375, rel=1e-3)


def test_digest_constants_match_the_manifest(probe):
    import yaml

    manifest = yaml.safe_load(
        (SCRIPT.parents[1] / "config" / "models" / "llama-cpp-models.yaml")
        .read_text(encoding="utf-8"))
    entry = manifest["models"]["qwen2.5-7b-instruct-q4_k_m"]
    shards = {a["name"]: a for a in entry["artifacts"]}
    assert entry["source"]["revision"] == probe.REVISION
    assert shards[probe.MODEL_NAME]["sha256"] == probe.DIGEST_SHARD1
    assert shards[probe.MODEL_NAME]["size"] == probe.SHARD1_BYTES
    companion = [a for n, a in shards.items() if n != probe.MODEL_NAME]
    assert len(companion) == 1
    assert companion[0]["sha256"] == probe.DIGEST_SHARD2
    assert companion[0]["size"] == probe.SHARD2_BYTES
    assert entry["entry_point"] == probe.MODEL_NAME
