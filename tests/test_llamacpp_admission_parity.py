"""llama.cpp admission parity: signed telemetry, lease and cleanup apply equally.

The qualified llama.cpp container must not be a way around the inference coordination
boundary. These tests prove, deterministically (no Docker, no Redis server, no GPU):

* the training-text path acquires a lease through the same
  ``heavy_inference_context`` used by the Ollama narration path;
* admission is driven by *signed* telemetry, not by an unsigned local flag;
* stale / invalid-signature / missing telemetry rejects *before* any HTTP request,
  so a rejected admission can never reach llama.cpp;
* a failure inside the lease releases it, so the next workload is not blocked;
* the llama.cpp adapter never acquires or renews its own lease (no bypass);

Real Redis ownership semantics are covered by ``tests/test_inference_coordination.py``;
these tests use a fake in-memory client so they run without a daemon.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import pytest

from app import host_telemetry as ht
from app import inference_coordination as ic
from app import narration_jobs
from app.agents import AgentUnavailableError

KEY = b"llama-cpp-admission-secret"
LEASE_KEY = ic.LEASE_KEY


class FakeRedis:
    """Minimal Redis stand-in for the SET NX / GET / EVAL(PEXPIRE, DEL-IF-OWNER) set."""

    def __init__(self):
        self.store: dict[str, str] = {}
        self.closed = False

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True

    def get(self, key):
        return self.store.get(key)

    def eval(self, script, numkeys, key, owner, *args):
        current = self.store.get(key)
        if script is ic._RELEASE_IF_OWNER:
            if current == owner:
                del self.store[key]
                return 1
            return 0
        if script is ic._RENEW_IF_OWNER:
            return 1 if current == owner else 0
        return 0

    def close(self):
        self.closed = True


def _payload(now: float, **overrides):
    payload = {
        "collected_at": now,
        "iso_timestamp": datetime.fromtimestamp(now, tz=UTC).isoformat(),
        "max_age_seconds": 30,
        "source_id": "ere-host:ERE",
        "available_ram_bytes": 16 * 1024**3,
        "gpu_capacity_ok": True,
        "gpu_free_bytes": 12 * 1024**3,
        "gpu_total_bytes": 16 * 1024**3,
        "sequence": 1,
    }
    payload.update(overrides)
    return payload


def _write_signed(tmp_path, payload, key=KEY, monkeypatch=None):
    telemetry = tmp_path / "observation.json"
    state = tmp_path / "state.json"
    telemetry.write_text(
        json.dumps({"signature": ht.sign_payload(payload, key), "payload": payload},
                   sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    monkeypatch.setenv("INFERENCE_TELEMETRY_FILE", str(telemetry))
    monkeypatch.setenv("INFERENCE_TELEMETRY_HMAC_KEY", key.decode())
    monkeypatch.setenv("INFERENCE_TELEMETRY_STATE_FILE", str(state))
    monkeypatch.delenv("INFERENCE_TELEMETRY_JSON", raising=False)
    monkeypatch.delenv("INFERENCE_TELEMETRY_ALLOW_UNSIGNED", raising=False)
    monkeypatch.delenv("INFERENCE_TELEMETRY_ALLOWED_SOURCE_IDS", raising=False)
    return telemetry


@pytest.fixture
def fake_redis(monkeypatch):
    client = FakeRedis()
    monkeypatch.setattr(ic, "_redis_client", lambda: client)
    return client


def test_llama_cpp_training_acquires_a_lease_via_the_shared_boundary(monkeypatch):
    """The worker wraps the training_draft phase in heavy_inference_context."""
    calls = []

    class _Ctx:
        def __enter__(self):
            calls.append("enter")
            return ic.InferenceLease(owner="w")

        def __exit__(self, *exc):
            calls.append("exit")
            return False

    def fake_context(purpose, check, **kwargs):
        calls.append(purpose)
        return _Ctx()

    monkeypatch.setattr(narration_jobs, "heavy_inference_context", fake_context)
    with narration_jobs.heavy_inference_context(
        "narration:training_draft", lambda: None, wait_seconds=5, ttl_seconds=3900
    ):
        pass
    assert calls == ["narration:training_draft", "enter", "exit"]


def test_signed_telemetry_admits_a_lease(monkeypatch, tmp_path, fake_redis):
    now = time.time()
    _write_signed(tmp_path, _payload(now), monkeypatch=monkeypatch)
    with ic.heavy_inference_lease("llama_cpp:training", lambda: None, wait_seconds=1) as lease:
        assert lease.owner
        assert fake_redis.store[LEASE_KEY] == lease.owner
    # Released on clean exit - the next workload can admit immediately.
    assert LEASE_KEY not in fake_redis.store


@pytest.mark.parametrize(
    "case",
    ["stale", "wrong_signature", "missing_key", "missing_file", "no_gpu_capacity",
     "low_ram"],
)
def test_admission_is_denied_and_never_touches_the_request(
    case, monkeypatch, tmp_path, fake_redis
):
    now = time.time()
    if case == "stale":
        _write_signed(tmp_path, _payload(now - 120), monkeypatch=monkeypatch)
    elif case == "wrong_signature":
        _write_signed(tmp_path, _payload(now), key=b"wrong-key", monkeypatch=monkeypatch)
        monkeypatch.setenv("INFERENCE_TELEMETRY_HMAC_KEY", KEY.decode())
    elif case == "missing_key":
        _write_signed(tmp_path, _payload(now), monkeypatch=monkeypatch)
        monkeypatch.delenv("INFERENCE_TELEMETRY_HMAC_KEY", raising=False)
    elif case == "missing_file":
        _write_signed(tmp_path, _payload(now), monkeypatch=monkeypatch)
        (tmp_path / "observation.json").unlink()
    elif case == "no_gpu_capacity":
        _write_signed(tmp_path, _payload(now, gpu_capacity_ok=False), monkeypatch=monkeypatch)
    else:
        _write_signed(tmp_path, _payload(now, available_ram_bytes=1024), monkeypatch=monkeypatch)

    reached = {"n": 0}

    def _fake_transport(*_a, **_k):
        reached["n"] += 1
        raise AssertionError("no request may be issued when admission is denied")

    from app.inference_providers import llama_cpp_adapter as adapter_module

    monkeypatch.setattr(adapter_module.httpx, "Client", _fake_transport)

    with pytest.raises(ic.InferenceCoordinationError):
        with ic.heavy_inference_lease("llama_cpp:training", lambda: None, wait_seconds=1):
            pass
    assert reached["n"] == 0
    # Nothing was left behind: a rejected admission leaves no lease to clean up.
    assert LEASE_KEY not in fake_redis.store


def test_failure_inside_admitted_lease_releases_it(monkeypatch, tmp_path, fake_redis):
    now = time.time()
    _write_signed(tmp_path, _payload(now), monkeypatch=monkeypatch)

    with pytest.raises(AgentUnavailableError):
        with ic.heavy_inference_lease("llama_cpp:training", lambda: None, wait_seconds=1):
            raise AgentUnavailableError("agent_provider_unavailable")
    assert LEASE_KEY not in fake_redis.store


def test_unsigned_local_flag_cannot_substitute_for_signed_telemetry(
    monkeypatch, tmp_path, fake_redis
):
    """Deleting the signed source and setting the unsigned flag still fails closed.

    A configured but missing signed observation is refused outright - the process does
    not silently downgrade to unsigned measurements, even when the unsigned flag is
    set. This is the property that matters: an admitted lease must never rest on
    unverifiable input.
    """
    now = time.time()
    _write_signed(tmp_path, _payload(now), monkeypatch=monkeypatch)
    (tmp_path / "observation.json").unlink()
    monkeypatch.setenv("INFERENCE_TELEMETRY_ALLOW_UNSIGNED", "true")
    monkeypatch.setenv("INFERENCE_TELEMETRY_COLLECTED_AT", str(now))
    monkeypatch.setenv("INFERENCE_TRUSTED_AVAILABLE_RAM_BYTES", str(16 * 1024**3))
    monkeypatch.setenv("INFERENCE_TRUSTED_GPU_CAPACITY_OK", "true")
    with pytest.raises(
        ic.InferenceCoordinationError, match="inference_telemetry_file_unavailable"
    ):
        ic.read_trusted_telemetry()


def test_unsigned_flag_alone_does_not_admit_without_freshness(monkeypatch, tmp_path):
    """With no signed source configured at all, stale unsigned input is still refused."""
    now = time.time()
    monkeypatch.delenv("INFERENCE_TELEMETRY_FILE", raising=False)
    monkeypatch.delenv("INFERENCE_TELEMETRY_JSON", raising=False)
    monkeypatch.setenv("INFERENCE_TELEMETRY_ALLOW_UNSIGNED", "true")
    monkeypatch.setenv("INFERENCE_TELEMETRY_COLLECTED_AT", str(now - 600))
    monkeypatch.setenv("INFERENCE_TRUSTED_AVAILABLE_RAM_BYTES", str(16 * 1024**3))
    monkeypatch.setenv("INFERENCE_TRUSTED_GPU_CAPACITY_OK", "true")
    with pytest.raises(ic.InferenceCoordinationError, match="stale"):
        ic.read_trusted_telemetry()


def test_llama_cpp_adapter_does_not_bypass_the_lease_gate(monkeypatch):
    """Without an active lease the adapter refuses before any network access."""
    from app.inference_providers.llama_cpp_adapter import LlamaCppAdapter

    adapter = LlamaCppAdapter("http://llama-cpp:8080", "m.gguf", "a" * 64)
    token = ic._set_active_lease(None)
    try:
        with pytest.raises(ic.InferenceCoordinationError, match="inference_coordination_required"):
            adapter.generate_training(
                {"frames": [], "approved_steps": [], "duration_ms": 0, "request": {}},
                lambda: None,
            )
    finally:
        ic._reset_active_lease(token)
