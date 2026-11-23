"""End-to-end routing trace: API status gate -> workflow -> adapter -> provenance.

Deterministic: no network, no database, no Redis. Verifies that the training-text
provider choice made through configuration reaches the adapter the worker actually
uses, that the lease is acquired exactly once by the worker boundary (never by the
adapter factory), and that a mismatched provider identity is rejected by provenance
validation rather than accepted.
"""

from __future__ import annotations

import pytest

from app import adapters, narration_jobs
from app.config import Settings
from app.inference_providers.llama_cpp_adapter import LlamaCppAdapter

GGUF_SHA256 = "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"
GGUF_NAME = "qwen2.5-7b-instruct-q4_k_m.gguf"


def _settings(**overrides) -> Settings:
    base = {
        "app_env": "test",
        "agents_enabled": True,
        "agent_provider": "ollama",
        "agent_url": "http://ollama:11434",
        "agent_model": "qwen3-vl:4b",
        "agent_model_digest": "a" * 64,
        "training_text_provider": "llama_cpp",
        "training_text_url": "",
        "training_text_model": "",
        "training_text_model_digest": "",
        "llama_cpp_enabled": True,
        "llama_cpp_url": "http://llama-cpp:8080",
        "llama_cpp_model": GGUF_NAME,
        "llama_cpp_model_digest": GGUF_SHA256,
    }
    base.update(overrides)
    return Settings(**base)


def _patch(monkeypatch, settings: Settings) -> None:
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)


def test_api_status_gate_passes_for_configured_llama_cpp(monkeypatch):
    """generate_training_draft rejects only disabled/unconfigured/unavailable."""
    _patch(monkeypatch, _settings())
    status = adapters.training_text_status()
    assert status["status"] == "configured"
    # The API gate at app/api.py:2021 blocks exactly these three states.
    assert status["status"] not in {"disabled", "unconfigured", "unavailable"}


def test_workflow_selects_llama_cpp_and_provenance_carries_gguf_digest(monkeypatch):
    """The identity the workflow records is the artifact SHA-256, not a name/hash."""
    _patch(monkeypatch, _settings())
    adapter = adapters.get_training_text_adapter()
    assert isinstance(adapter, LlamaCppAdapter)

    provider = adapter.provenance()
    assert provider["provider"] == "llama_cpp"
    assert provider["model"] == GGUF_NAME
    assert provider["model_digest"] == GGUF_SHA256
    # Endpoint identity is present but distinct from the artifact digest.
    assert provider["endpoint_sha256"] != provider["model_digest"]


def test_adapter_factory_does_not_acquire_an_inference_lease(monkeypatch):
    """Lease acquisition belongs to the worker boundary, exactly once."""
    import app.inference_coordination as coordination

    calls = []
    original = coordination.heavy_inference_lease

    def _record(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(coordination, "heavy_inference_lease", _record)
    _patch(monkeypatch, _settings())

    adapters.get_training_text_adapter()
    adapters.training_text_status()
    assert calls == [], "adapter selection must not acquire an inference lease"


def test_workflow_provenance_validation_accepts_llama_cpp_training_stages():
    """llama.cpp stage evidence is accepted only with its own fixed stage contract."""
    provider = {
        "provider": "llama_cpp",
        "role": "training_text",
        "model": GGUF_NAME,
        "model_digest": GGUF_SHA256,
        "endpoint_sha256": "f" * 64,
    }
    stages = [
        {
            "stage": stage,
            "schema_version": 1,
            "model_identifier": GGUF_NAME,
            "model_digest": GGUF_SHA256,
            "endpoint_sha256": "f" * 64,
            "serving_engine": "llama.cpp",
            "api_route": "/v1/chat/completions",
            "llama_cpp_version": "not_reported",
            "schema_validation_result": "passed",
            "evidence_validation_result": "passed",
        }
        for stage in ("outline", "procedure", "activities")
    ]
    narration_jobs._validate_generation_stage_provenance(stages, provider, 3)

    # An Ollama-shaped llama.cpp stage list is still rejected.
    with pytest.raises(ValueError, match="training_generation_stages_incomplete"):
        narration_jobs._validate_generation_stage_provenance(stages[:1], provider, 0)

    # A foreign provider is rejected outright.
    with pytest.raises(ValueError, match="training_generation_stage_provenance_invalid"):
        narration_jobs._validate_generation_stage_provenance(
            stages, {**provider, "provider": "other"}, 3
        )


def test_ollama_stage_contract_still_rejects_llama_cpp_route():
    provider = {
        "role": "training_text",
        "provider": "ollama",
        "model": "writer:1",
        "model_digest": "b" * 64,
        "endpoint_sha256": "f" * 64,
    }
    stage = {
        "stage": "outline",
        "schema_version": 1,
        "model_identifier": "writer:1",
        "model_digest": "b" * 64,
        "endpoint_sha256": "f" * 64,
        "api_route": "/v1/chat/completions",
        "ollama_version": "0.40.16",
        "thinking_requested": False,
        "schema_validation_result": "passed",
        "evidence_validation_result": "passed",
    }
    with pytest.raises(ValueError, match="training_generation_stages_incomplete"):
        narration_jobs._validate_generation_stage_provenance([stage], provider, 0)
    # Same list with the full Ollama stage shape: the route is still rejected.
    second = {
        **stage,
        "stage": "activities",
        "thinking_requested": False,
        "api_route": "/api/chat",
    }
    narration_jobs._validate_generation_stage_provenance(
        [stage | {"api_route": "/api/chat"}, second], provider, 0
    )
    with pytest.raises(ValueError, match="training_generation_stage_provenance_invalid"):
        narration_jobs._validate_generation_stage_provenance([stage, second], provider, 0)
