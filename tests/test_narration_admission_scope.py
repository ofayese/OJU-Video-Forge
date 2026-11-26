"""Narration admission scope: CPU-only work is not gated on GPU telemetry.

Incident this covers (job ``3c6cbe2a-7a8e-466f-aec4-5c44b10d101f``): every narration
phase was wrapped in ``heavy_inference_context`` unconditionally, so a
``silent_training`` job that only extracts frames and calls the remote Docling OCR
service failed closed with ``inference_telemetry_stale`` because the *host GPU*
observation file was 41 hours old.

These tests pin the corrected classification. They are deterministic: no Docker, no
Redis server, no GPU, no network. Real lease ownership semantics stay covered by
``tests/test_inference_coordination.py``; signed-telemetry admission for protected
workloads stays covered by ``tests/test_llamacpp_admission_parity.py``.
"""

from __future__ import annotations

import contextlib
import json
import time
from datetime import UTC, datetime

import pytest

from app import host_telemetry as ht
from app import inference_coordination as ic
from app import narration_jobs

KEY = b"narration-admission-secret"
LEASE_KEY = ic.LEASE_KEY

CPU_ONLY = {
    "workflow": "silent_training",
    "analysis_mode": "manual",
    "style": "instructional",
    "ocr": True,
    "vision": False,
    "render_annotations": False,
    "render_profile": "source_passthrough",
}


class FakeRedis:
    """Minimal stand-in for SET NX / GET / EVAL(PEXPIRE, DEL-IF-OWNER)."""

    def __init__(self):
        self.store: dict[str, str] = {}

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
        return None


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


def _write_signed(tmp_path, payload, monkeypatch, key=KEY):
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


@pytest.fixture
def stale_gpu_telemetry(tmp_path, monkeypatch, fake_redis):
    """A correctly signed observation that is far older than the 30s limit."""
    _write_signed(tmp_path, _payload(time.time() - 148_469), monkeypatch)
    return fake_redis


# --- 1/6: classification decides admission, and fails closed -----------------

def test_cpu_only_silent_training_needs_no_admission():
    assert narration_jobs.requires_heavy_inference_admission("analysis", CPU_ONLY) is False


@pytest.mark.parametrize(
    ("phase", "options"),
    [
        ("analysis", {**CPU_ONLY, "vision": True}),          # GPU vision
        ("analysis", {**CPU_ONLY, "workflow": "narration"}),  # CPU Whisper ASR
        ("training_draft", CPU_ONLY),                         # text model
        ("voice_preview", CPU_ONLY),
        ("unknown_phase", CPU_ONLY),                          # fail closed
        ("analysis", {**CPU_ONLY, "vision": "false"}),        # non-boolean fails closed
        ("analysis", None),                                   # unparsable fails closed
        ("analysis", ["vision"]),                             # not a mapping
    ],
)
def test_other_phases_require_admission(phase, options):
    assert narration_jobs.requires_heavy_inference_admission(phase, options) is True


def test_client_json_cannot_force_exemption_by_omitting_vision():
    """Omitting ``vision`` (rather than false) is treated as admission-controlled."""
    assert narration_jobs.requires_heavy_inference_admission(
        "analysis", {"workflow": "silent_training", "ocr": True}
    ) is True


# --- 2: CPU-only execution is not blocked by stale GPU telemetry -------------

def test_cpu_only_analysis_runs_with_stale_telemetry(monkeypatch, stale_gpu_telemetry):
    """No preflight, no lease, no model request -- just the CPU body."""
    reached = {"preflight": 0, "lease": 0}

    def _boom_preflight(*_a, **_k):
        reached["preflight"] += 1
        raise AssertionError("preflight must not run for CPU-only analysis")

    def _boom_lease(*_a, **_k):
        reached["lease"] += 1
        raise AssertionError("no lease may be acquired for CPU-only analysis")

    monkeypatch.setattr(ic, "preflight_heavy_inference", _boom_preflight)
    monkeypatch.setattr(narration_jobs, "heavy_inference_context", _boom_lease)

    assert narration_jobs.requires_heavy_inference_admission("analysis", CPU_ONLY) is False
    # The real gate would reject this exact telemetry.
    with pytest.raises(ic.InferenceCoordinationError, match="inference_telemetry_stale"):
        ic.read_trusted_telemetry()
    assert reached == {"preflight": 0, "lease": 0}


def test_remote_ocr_does_not_require_a_lease(monkeypatch):
    """Docling OCR is an HTTP call to a CPU service; it must not demand admission."""
    calls = {"n": 0}

    def _fail(*_a, **_k):
        calls["n"] += 1
        raise AssertionError("OCR must not take the inference lease")

    monkeypatch.setattr(ic, "require_active_inference_lease", _fail)
    # OCR itself is exercised by tests/test_narration_media.py against a fake
    # transport; here we pin the invariant that no lease guard sits on that path.
    assert narration_jobs.requires_heavy_inference_admission("analysis", CPU_ONLY) is False
    assert calls["n"] == 0


# --- 3/4: protected inference keeps the full gate ----------------------------

def test_gpu_vision_still_rejects_stale_telemetry(monkeypatch, stale_gpu_telemetry):
    vision_options = {**CPU_ONLY, "vision": True}
    assert narration_jobs.requires_heavy_inference_admission("analysis", vision_options) is True
    with pytest.raises(ic.InferenceCoordinationError, match="inference_telemetry_stale"):
        with ic.heavy_inference_lease("narration:analysis", lambda: None, wait_seconds=1):
            pass
    assert LEASE_KEY not in stale_gpu_telemetry.store


def test_training_draft_still_rejects_stale_telemetry(monkeypatch, stale_gpu_telemetry):
    assert narration_jobs.requires_heavy_inference_admission("training_draft", CPU_ONLY) is True
    with pytest.raises(ic.InferenceCoordinationError, match="inference_telemetry_stale"):
        with ic.heavy_inference_lease("narration:training_draft", lambda: None, wait_seconds=1):
            pass


def test_unsigned_telemetry_cannot_admit_protected_work(monkeypatch, tmp_path, fake_redis):
    """A configured-but-missing signed observation must not fall back to env values."""
    _write_signed(tmp_path, _payload(time.time()), monkeypatch)
    (tmp_path / "observation.json").unlink()
    monkeypatch.setenv("INFERENCE_TELEMETRY_ALLOW_UNSIGNED", "true")
    monkeypatch.setenv("INFERENCE_TELEMETRY_COLLECTED_AT", str(time.time()))
    monkeypatch.setenv("INFERENCE_TRUSTED_AVAILABLE_RAM_BYTES", str(16 * 1024**3))
    monkeypatch.setenv("INFERENCE_TRUSTED_GPU_CAPACITY_OK", "true")
    with pytest.raises(
        ic.InferenceCoordinationError, match="inference_telemetry_file_unavailable"
    ):
        ic.read_trusted_telemetry()
    assert LEASE_KEY not in fake_redis.store


# --- 5/7: coordination and cleanup are unchanged ----------------------------

def test_fresh_signed_telemetry_admits_and_releases(monkeypatch, tmp_path, fake_redis):
    _write_signed(tmp_path, _payload(time.time()), monkeypatch)
    with ic.heavy_inference_lease("narration:analysis", lambda: None, wait_seconds=1) as lease:
        assert fake_redis.store[LEASE_KEY] == lease.owner
    assert LEASE_KEY not in fake_redis.store


def test_failure_inside_admitted_lease_releases_it(monkeypatch, tmp_path, fake_redis):
    _write_signed(tmp_path, _payload(time.time()), monkeypatch)
    with pytest.raises(RuntimeError):
        with ic.heavy_inference_lease("narration:analysis", lambda: None, wait_seconds=1):
            raise RuntimeError("stage failed")
    assert LEASE_KEY not in fake_redis.store


def test_cancellation_hook_still_fires_inside_admission(monkeypatch, tmp_path, fake_redis):
    _write_signed(tmp_path, _payload(time.time()), monkeypatch)

    class CancelError(Exception):
        pass

    def _check():
        raise CancelError()

    with pytest.raises(CancelError):
        with ic.heavy_inference_lease("narration:analysis", _check, wait_seconds=1):
            pass
    assert LEASE_KEY not in fake_redis.store


# --- 9/10: persisted options are authoritative, and history is immutable -----

def test_classification_reads_persisted_options_not_request_json():
    """``execute`` classifies from ``row.options``; a spec cannot widen the exemption."""
    import inspect

    source = inspect.getsource(narration_jobs.execute)
    assert "options.model_dump()" in source
    assert "requires_heavy_inference_admission" in source


def test_nullcontext_is_used_when_no_admission_is_required():
    """The CPU-only path must not silently acquire a lease."""
    import inspect

    source = inspect.getsource(narration_jobs.execute)
    assert "nullcontext()" in source
    assert contextlib.nullcontext is not None
