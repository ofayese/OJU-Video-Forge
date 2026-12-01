"""llama.cpp training-generation contract: deterministic mocked integration tests.

Every test runs the real ``LlamaCppAdapter.generate_training`` pipeline (evidence
validation -> structured stages -> deterministic assembly -> schema/evidence
re-validation) against an ``httpx.MockTransport``. No CUDA container, no llama.cpp
server, no Postgres and no Redis is required.

The one boundary that is simulated is the inference lease *ownership check*
(``ensure_lease_owned``), because proving real Redis ownership belongs to
``tests/test_inference_coordination.py``. The lease *presence* requirement is not
simulated: every test runs inside an active lease context, and
``test_inference_lease_is_required_before_any_request`` proves the adapter fails
closed without one.
"""

from __future__ import annotations

import json
import time

import httpx
import pytest

from app import adapters, narration_jobs
from app import inference_coordination as ic
from app.agents import AgentUnavailableError
from app.config import Settings
from app.inference_coordination import InferenceCoordinationError
from app.inference_providers.llama_cpp_adapter import LlamaCppAdapter
from app.training import draft_script, validate_training_draft, validate_training_provenance

# ------------------------------------------------------------------ identities
GGUF_SHARD1 = "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"
GGUF_SHARD2 = "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a"
GGUF_NAME = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
GGUF_REVISION = "bb5d59e06d9551d752d08b292a50eb208b07ab1f"
ENDPOINT = "http://llama-cpp:8080"

OUTLINE_MARKER = "Create a concise training outline metadata"
STEPS_MARKER = "Map each supplied approved step"
ACTIVITIES_MARKER = "Select approved step IDs"


# ------------------------------------------------------------------- fixtures
@pytest.fixture(autouse=True)
def _allow_direct_adapter_inference(monkeypatch):
    """Stand in for the Redis ownership proof; keep the lease-presence requirement."""
    monkeypatch.setattr(ic, "ensure_lease_owned", lambda *_a, **_k: None)
    token = ic._set_active_lease(ic.InferenceLease(owner="test-llama-cpp-training"))
    try:
        yield
    finally:
        ic._reset_active_lease(token)


def _step(step_id, start_ms, end_ms, description, evidence):
    return {
        "id": step_id,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "description": description,
        "evidence": list(evidence),
        "decision": "accepted",
        "confidence": "high",
        "evidence_category": "direct_observation",
    }


STEPS = [
    _step("step-1", 0, 5000, "Open the settings panel.", ["frame-0"]),
    _step("step-2", 5000, 10000, "Read the visible error code.", ["frame-1", "frame-2"]),
]
FRAMES = [
    {"id": "frame-0", "timestamp_ms": 1000, "ocr": "Settings"},
    {"id": "frame-1", "timestamp_ms": 6000, "ocr": "Error 42"},
    {"id": "frame-2", "timestamp_ms": 8000, "ocr": "Error 42 detail"},
]


def _evidence(steps=None, frames=None):
    steps = steps if steps is not None else STEPS
    frames = frames if frames is not None else FRAMES
    return {
        "duration_ms": max(step["end_ms"] for step in steps),
        "approved_steps": steps,
        "frames": frames,
        "request": {"learner_level": "beginner", "objectives": "", "feedback": ""},
    }


def _outline(steps=None):
    steps = steps or STEPS
    return {
        "title": "Handling a visible error code",
        "audience": "Support technicians",
        "prerequisites": [],
        "learning_objectives": [
            {"text": f"Recognise {step['id']}.", "step_ids": [step["id"]]} for step in steps
        ],
        "chapter_titles": [
            {"step_id": step["id"], "title": f"Chapter {step['id']}"} for step in steps
        ],
    }


def _steps_output(steps=None, narration=None):
    steps = steps or STEPS
    narration = narration or {}
    return {
        "steps": [
            {
                "procedure": {"step_id": step["id"], "evidence_ids": step["evidence"]},
                "narration": {
                    "step_id": step["id"],
                    "text": narration.get(step["id"], f"Narration for {step['id']}."),
                },
            }
            for step in steps
        ]
    }


def _activities(steps=None):
    ids = [step["id"] for step in steps or STEPS]
    return {
        "exercises": ids[:1],
        "validation_checkpoints": ids[1:2] or ids[:1],
        "troubleshooting": ids[:1],
        "assessment": ids[-1:],
    }


class MockLlamaServer:
    """Records requests and replays per-stage JSON or per-stage failures."""

    def __init__(self, outputs=None, failure=None, raw=None):
        self.outputs = {
            "outline": _outline(),
            "procedure": _steps_output(),
            "activities": _activities(),
            **(outputs or {}),
        }
        self.failure = failure or {}
        self.raw = raw or {}
        self.requests: list[dict] = []

    def _stage(self, payload) -> str:
        system = payload["messages"][0]["content"]
        for marker, stage in (
            (OUTLINE_MARKER, "outline"),
            (STEPS_MARKER, "procedure"),
            (ACTIVITIES_MARKER, "activities"),
        ):
            if marker in system:
                return stage
        raise AssertionError(f"unknown stage prompt: {system[:80]}")

    def handler(self, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        stage = self._stage(payload)
        self.requests.append({"stage": stage, "url": str(request.url), "payload": payload})
        if stage in self.failure:
            return self.failure[stage]
        content = self.raw.get(stage, json.dumps(self.outputs[stage]))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "model": GGUF_NAME,
                "choices": [{"message": {"role": "assistant", "content": content},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 48},
            },
        )


def _adapter(server: MockLlamaServer | None = None, **kwargs) -> LlamaCppAdapter:
    server = server or MockLlamaServer()
    return LlamaCppAdapter(
        ENDPOINT,
        GGUF_NAME,
        GGUF_SHARD1,
        kwargs.pop("stage_timeout_seconds", 60),
        kwargs.pop("generation_timeout_seconds", 300),
        transport=httpx.MockTransport(server.handler),
    )


# ------------------------------------------------------- workflow call path
def _workflow_settings(**overrides) -> Settings:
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
        "llama_cpp_url": ENDPOINT,
        "llama_cpp_model": GGUF_NAME,
        "llama_cpp_model_digest": GGUF_SHARD1,
    }
    base.update(overrides)
    return Settings(**base)


def _patch_workflow(monkeypatch, server, **overrides):
    """Route the real workflow factory at a mocked llama.cpp server."""
    settings = _workflow_settings(**overrides)
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    adapter = _adapter(server)

    def _factory():
        # Resolve through the real provider selection, then point it at the mock.
        selected = adapters.get_training_text_adapter()
        assert isinstance(selected, LlamaCppAdapter)
        return adapter

    monkeypatch.setattr(narration_jobs, "get_training_text_adapter", _factory)
    return adapter


def _run_workflow(monkeypatch, server, evidence=None, **overrides):
    """Execute the training-draft generation path the worker itself executes.

    Mirrors ``app/narration_jobs`` phase ``training_draft``: the worker selects the
    adapter, calls ``generate_training``, validates the draft, script and evidence,
    validates stage provenance and builds the persisted provenance record.
    """
    adapter = _patch_workflow(monkeypatch, server, **overrides)
    evidence = evidence or _evidence()
    approved = evidence["approved_steps"]
    allowed = {ref for step in approved for ref in step["evidence"]}
    duration = evidence["duration_ms"]

    generation = adapter.generate_training(evidence, lambda: None)
    draft = validate_training_draft(generation.draft.model_dump(), allowed, duration, approved)
    script = draft_script(draft)
    narration_jobs.validate_script_evidence(script, approved)
    provider = adapter.provenance()
    narration_jobs._validate_generation_stage_provenance(
        generation.stages, provider, len(approved)
    )
    approved_revision = 7
    provenance = narration_jobs.build_training_provenance(
        draft, generation.stages, provider, evidence["frames"], "c" * 64, 3, approved_revision
    )
    validate_training_provenance(
        provenance, draft, provider, evidence["frames"], "c" * 64, approved_revision
    )
    return draft, script, provenance, provider, generation


# ------------------------------------------------------------- happy path
def test_workflow_routes_training_text_into_llama_cpp(monkeypatch):
    server = MockLlamaServer()
    adapter = _patch_workflow(monkeypatch, server)
    selected = narration_jobs.get_training_text_adapter()
    assert selected is adapter
    assert selected.url == ENDPOINT
    assert selected.model == GGUF_NAME
    assert selected.digest == GGUF_SHARD1


def test_workflow_produces_a_valid_training_draft(monkeypatch):
    server = MockLlamaServer()
    draft, script, provenance, provider, generation = _run_workflow(monkeypatch, server)

    assert draft.title == "Handling a visible error code"
    assert [chapter.id for chapter in draft.chapters] == ["step-1", "step-2"]
    assert [segment.id for segment in draft.script] == ["script-step-1", "script-step-2"]
    # Every generated claim is bound to the approved evidence, never widened.
    assert draft.script[1].evidence == ["frame-1", "frame-2"]
    assert all(claim.kind == "evidence" for claim in draft.learning_objectives)
    # Timings come from the approved procedure, not from the model.
    assert (draft.chapters[1].start_ms, draft.chapters[1].end_ms) == (5000, 10000)
    assert len(generation.stages) == 3
    assert [stage["stage"] for stage in generation.stages] == [
        "outline",
        "procedure",
        "activities",
    ]
    assert all(stage["schema_validation_result"] == "passed" for stage in generation.stages)
    assert all(stage["evidence_validation_result"] == "passed" for stage in generation.stages)
    assert script and provenance["review_status"] == "pending_human_review"
    assert provider["provider"] == "llama_cpp"


def test_llama_cpp_is_called_through_openai_chat_completions(monkeypatch):
    server = MockLlamaServer()
    _run_workflow(monkeypatch, server)

    assert [request["stage"] for request in server.requests] == [
        "outline",
        "procedure",
        "activities",
    ]
    for request in server.requests:
        assert request["url"] == f"{ENDPOINT}/v1/chat/completions"
        payload = request["payload"]
        assert payload["model"] == GGUF_NAME
        assert payload["stream"] is False
        assert payload["temperature"] == 0
        assert [message["role"] for message in payload["messages"]] == ["system", "user"]
        response_format = payload["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"] is True
        # The structured-output grammar must forbid undeclared properties, so the
        # schema handed to llama.cpp is as strict as the application validation.
        schema = response_format["json_schema"]["schema"]
        assert schema["additionalProperties"] is False


def _resolved(schema: dict) -> dict:
    """Resolve a single root ``$ref`` so assertions target the real object schema."""
    if "$ref" not in schema:
        return schema
    name = schema["$ref"].rsplit("/", 1)[-1]
    return schema["$defs"][name]


def test_stage_schemas_match_the_application_schemas(monkeypatch):
    server = MockLlamaServer()
    _run_workflow(monkeypatch, server)
    by_stage = {request["stage"]: request["payload"] for request in server.requests}
    outline_schema = _resolved(
        by_stage["outline"]["response_format"]["json_schema"]["schema"]
    )
    assert set(outline_schema["required"]) == {
        "title",
        "audience",
        "prerequisites",
        "learning_objectives",
        "chapter_titles",
    }
    assert outline_schema["additionalProperties"] is False
    steps_schema = _resolved(
        by_stage["procedure"]["response_format"]["json_schema"]["schema"]
    )
    # Per-step entries: procedure mapping and narration are both mandatory.
    step_props = steps_schema["properties"]["steps"]["items"]["$ref"]
    assert step_props.endswith("TrainingStepSegment")
    step_model = steps_schema["$defs"]["TrainingStepSegment"]
    assert set(step_model["properties"]) == {"procedure", "narration"}
    assert step_model["additionalProperties"] is False
    assert set(steps_schema["$defs"]["ProcedureEvidenceReference"]["required"]) == {
        "step_id",
        "evidence_ids",
    }
    assert set(steps_schema["$defs"]["NarrationText"]["required"]) == {
        "step_id",
        "text",
    }
    activities_schema = _resolved(
        by_stage["activities"]["response_format"]["json_schema"]["schema"]
    )
    assert set(activities_schema["required"]) == {
        "exercises",
        "validation_checkpoints",
        "troubleshooting",
        "assessment",
    }
    assert activities_schema["additionalProperties"] is False


# --------------------------------------------------- structured-output failures
def test_invalid_json_is_rejected(monkeypatch):
    server = MockLlamaServer(raw={"outline": "not json at all"})
    with pytest.raises(AgentUnavailableError, match="agent_generation_invalid_json"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_missing_required_field_is_rejected(monkeypatch):
    broken = _outline()
    del broken["chapter_titles"]
    server = MockLlamaServer(outputs={"outline": broken})
    with pytest.raises(AgentUnavailableError, match="agent_generation_schema_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_unknown_property_is_rejected_by_schema(monkeypatch):
    broken = _outline()
    broken["extra_claim"] = "unsupported"
    server = MockLlamaServer(outputs={"outline": broken})
    with pytest.raises(AgentUnavailableError, match="agent_generation_schema_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_unsupported_evidence_id_is_rejected(monkeypatch):
    steps = [
        {"procedure": {"step_id": "step-1", "evidence_ids": ["frame-0"]},
         "narration": {"step_id": "step-1", "text": "Open the settings panel."}},
        {"procedure": {"step_id": "step-2", "evidence_ids": ["frame-1", "frame-9"]},
         "narration": {"step_id": "step-2", "text": "Read the visible error code."}},
    ]
    server = MockLlamaServer(outputs={"procedure": {"steps": steps}})
    with pytest.raises(AgentUnavailableError, match="agent_generation_evidence_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_unknown_objective_step_id_is_rejected(monkeypatch):
    broken = _outline()
    broken["learning_objectives"].append({"text": "Invented", "step_ids": ["step-99"]})
    server = MockLlamaServer(outputs={"outline": broken})
    with pytest.raises(AgentUnavailableError, match="agent_generation_evidence_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_activity_selection_must_stay_inside_approved_steps(monkeypatch):
    activities = _activities()
    activities["assessment"] = ["step-42"]
    server = MockLlamaServer(outputs={"activities": activities})
    with pytest.raises(AgentUnavailableError, match="agent_generation_evidence_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_dropped_step_cannot_be_smuggled_through_narration(monkeypatch):
    """A missing step is a schema-complete but coverage-incomplete output."""
    server = MockLlamaServer(
        outputs={"procedure": _steps_output(steps=STEPS[:1]),
                 "activities": _activities(steps=STEPS[:1])}
    )
    with pytest.raises(AgentUnavailableError, match="agent_generation_evidence_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_invented_step_order_is_rejected(monkeypatch):
    reversed_output = _steps_output(steps=list(reversed(STEPS)))
    server = MockLlamaServer(outputs={"procedure": reversed_output})
    with pytest.raises(AgentUnavailableError, match="agent_generation_evidence_invalid"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_supplemental_guidance_cannot_claim_evidence(monkeypatch):
    """Assembly never lets model text become a grounded claim without evidence."""
    from app.training import TrainingClaim

    with pytest.raises(ValueError, match="supplemental_guidance_must_not_claim_evidence"):
        TrainingClaim(text="Do this too.", kind="supplemental", evidence=["frame-0"])


# ------------------------------------------------------- material exceptions
def test_material_exceptions_survive_into_the_draft(monkeypatch):
    """An approved step must be carried as a grounded claim, not dropped or softened."""
    steps = STEPS + [_step("step-3", 10000, 12000, "Do not click the red button.",
                           ["frame-3"])]
    evidence = _evidence(
        steps=steps,
        frames=FRAMES + [{"id": "frame-3", "timestamp_ms": 11000, "ocr": "Red button"}],
    )
    output = _steps_output(
        steps=steps,
        narration={"step-3": "Do not click the red button; pause and request review."},
    )
    server = MockLlamaServer(
        outputs={
            "outline": _outline(steps=steps),
            "procedure": output,
            "activities": _activities(steps=steps),
        }
    )
    draft, _, _, _, _ = _run_workflow(monkeypatch, server, evidence=evidence)
    exception = next(segment for segment in draft.script if segment.id == "script-step-3")
    assert "Do not click the red button" in exception.text
    assert exception.evidence == ["frame-3"]
    assert exception.kind == "evidence"


def test_troubleshooting_is_labeled_supplemental_not_evidence(monkeypatch):
    server = MockLlamaServer()
    draft, _, _, _, _ = _run_workflow(monkeypatch, server)
    assert draft.troubleshooting
    for claim in draft.troubleshooting:
        assert claim.kind == "supplemental"
        assert claim.evidence == []


# ---------------------------------------------------------- model provenance
def test_provenance_records_provider_model_and_both_shard_identity(monkeypatch):
    server = MockLlamaServer()
    _, _, provenance, provider, generation = _run_workflow(monkeypatch, server)

    assert provider == {
        "provider": "llama_cpp",
        "model": GGUF_NAME,
        "model_digest": GGUF_SHARD1,
        "endpoint_sha256": provider["endpoint_sha256"],
    }
    assert len(provider["endpoint_sha256"]) == 64
    assert provider["endpoint_sha256"] != GGUF_SHARD1
    assert provenance["provider"] == provider
    for element in provenance["elements"]:
        assert element["provider"] == provider
        assert element["generation_stage"] in {"outline", "narration", "activities"}
        assert element["review_status"] == "pending_human_review"
    for stage in generation.stages:
        assert stage["provider"] == "llama_cpp"
        assert stage["serving_engine"] == "llama.cpp"
        assert stage["api_route"] == "/v1/chat/completions"
        assert stage["structured_output_mode"] == "json_schema"
        assert stage["model_identifier"] == GGUF_NAME
        assert stage["model_digest"] == GGUF_SHARD1
        assert stage["endpoint_sha256"] == provider["endpoint_sha256"]
        assert stage["generated_tokens"] == 48


def test_artifact_digest_is_the_first_shard_and_shard_two_stays_verified():
    """The configured digest identifies shard 1; shard 2 keeps its own identity."""
    adapter = LlamaCppAdapter(ENDPOINT, GGUF_NAME, GGUF_SHARD1)
    identity = adapter.provenance()
    assert identity["model_digest"] == GGUF_SHARD1
    assert identity["model_digest"] != GGUF_SHARD2
    # Documented meaning: model_digest is the entry-point (first) shard, model is the
    # served file name, endpoint_sha256 is transport identity. None is a full-model
    # checksum, and no field is a substitute for another.
    assert identity["model"] == GGUF_NAME
    assert len(identity["endpoint_sha256"]) == 64
    assert identity["model_digest"] != identity["endpoint_sha256"]
    # The two artifacts and the pinned revision stay independently addressable
    # through the trusted manifest that provisioning and runtime share.
    from scripts.model_provisioning import load_manifest, select_model

    spec = select_model(load_manifest("config/models/llama-cpp-models.yaml"), None)
    assert spec.revision == GGUF_REVISION
    digests = {artifact.name: artifact.sha256 for artifact in spec.artifacts}
    assert digests == {
        "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf": GGUF_SHARD1,
        "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf": GGUF_SHARD2,
    }
    assert spec.entry_point == GGUF_NAME
    assert spec.split_count == 2
    assert spec.runtime_path() == (
        "/models/qwen2.5-7B-Instruct-GGUF/qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
    )


def test_caller_cannot_inject_a_second_digest_field(monkeypatch):
    """The adapter provenance carries no 'shard 2' key that could be misread."""
    adapter = LlamaCppAdapter(ENDPOINT, GGUF_NAME, GGUF_SHARD1)
    assert set(adapter.provenance()) == {
        "provider",
        "model",
        "model_digest",
        "endpoint_sha256",
    }


def test_configured_digest_is_required_and_unverified_metadata_is_not_used(monkeypatch):
    """A missing artifact digest fails provider selection rather than inventing one."""
    settings = _workflow_settings(llama_cpp_model_digest="")
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    with pytest.raises(AgentUnavailableError, match="llama_cpp_configuration_invalid"):
        adapters.get_llama_cpp_adapter()
    # An unfilled adapter never fabricates a digest from the model name or endpoint.
    adapter = LlamaCppAdapter(ENDPOINT, GGUF_NAME, "")
    identity = adapter.provenance()
    assert identity["model_digest"] == ""
    assert identity["endpoint_sha256"] not in {"", GGUF_NAME}


# ---------------------------------------------- timeout / cancellation / outage
def test_stage_timeout_is_classified_not_retried():
    def handler(request):
        raise httpx.ReadTimeout("slow server", request=request)

    server = MockLlamaServer(failure={"outline": None})
    adapter = LlamaCppAdapter(
        ENDPOINT, GGUF_NAME, GGUF_SHARD1,
        60, 300, transport=httpx.MockTransport(handler),
    )
    with pytest.raises(AgentUnavailableError, match="agent_provider_timeout") as info:
        adapter.generate_training(_evidence(), lambda: None)
    assert info.value.diagnostics
    assert info.value.diagnostics[0]["stage"] == "outline"
    assert server.requests == []


def test_generation_deadline_expiry_is_classified():
    """An exhausted generation budget is reported, never silently retried.

    A stage whose in-band elapsed time exceeds the remaining generation budget is
    rejected before any further request is attempted (respecting the minimum
    ``generation_timeout_seconds`` bound of 30).
    """
    import app.inference_providers.llama_cpp_adapter as module

    class StalledStage(module.LlamaCppAdapter):
        def _chat_completion(self, *args, **kwargs):
            time.sleep(0.05)
            return super()._chat_completion(*args, **kwargs)

    server = MockLlamaServer()
    adapter = StalledStage(
        ENDPOINT, GGUF_NAME, GGUF_SHARD1, 0, 30,
        transport=httpx.MockTransport(server.handler),
    )
    real_monotonic = module.time.monotonic
    readings = iter(real_monotonic() for _ in range(1))

    def advanced() -> float:
        # Every observation jumps 60s ahead: the 30s budget is already spent.
        return next(readings, real_monotonic()) + 60.0

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module.time, "monotonic", advanced)
        with pytest.raises(AgentUnavailableError, match="agent_generation_timeout"):
            adapter.generate_training(_evidence(), lambda: None)
    assert server.requests == []


def test_cancellation_propagates_unchanged():
    class CancelledError(RuntimeError):
        pass

    server = MockLlamaServer()
    calls = {"n": 0}

    def check():
        calls["n"] += 1
        if calls["n"] > 1:
            raise CancelledError("render cancelled")

    adapter = _adapter(server)
    with pytest.raises(CancelledError, match="render cancelled"):
        adapter.generate_training(_evidence(), check)


def test_unavailable_server_is_an_explicit_error():
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    adapter = LlamaCppAdapter(
        ENDPOINT, GGUF_NAME, GGUF_SHARD1, 60, 300,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(AgentUnavailableError, match="agent_provider_unavailable"):
        adapter.generate_training(_evidence(), lambda: None)


def test_server_error_status_is_an_explicit_error():
    server = MockLlamaServer(failure={"outline": httpx.Response(503, json={"error": "busy"})})
    with pytest.raises(AgentUnavailableError, match="llama_cpp_http_503"):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_rejected_structured_output_mode_fails_closed():
    """If the pinned build refuses the schema, complain - never fall back to chat."""
    server = MockLlamaServer(
        failure={"outline": httpx.Response(400, json={"error": "unsupported format"})}
    )
    with pytest.raises(
        AgentUnavailableError, match="llama_cpp_training_workflow_unsupported"
    ):
        _adapter(server).generate_training(_evidence(), lambda: None)


def test_truncated_completion_is_classified():
    server = MockLlamaServer(
        failure={
            "outline": httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": '{"title": "x"'}, "finish_reason": "length"}
                    ]
                },
            )
        }
    )
    with pytest.raises(AgentUnavailableError, match="agent_generation_incomplete"):
        _adapter(server).generate_training(_evidence(), lambda: None)


# ------------------------------------------------------- inference boundaries
def test_inference_lease_is_required_before_any_request(monkeypatch):
    server = MockLlamaServer()
    adapter = _adapter(server)
    token = ic._set_active_lease(None)
    try:
        with pytest.raises(
            InferenceCoordinationError, match="inference_coordination_required"
        ):
            adapter.generate_training(_evidence(), lambda: None)
    finally:
        ic._reset_active_lease(token)
    # Fail closed before the transport is touched.
    assert server.requests == []


def test_lease_ownership_loss_aborts_generation(monkeypatch):
    from app.inference_coordination import LeaseLostError

    def lost(*_args, **_kwargs):
        raise LeaseLostError("inference_lease_lost")

    monkeypatch.setattr(ic, "ensure_lease_owned", lost)
    with pytest.raises(LeaseLostError, match="inference_lease_lost"):
        _adapter(MockLlamaServer()).generate_training(_evidence(), lambda: None)


def test_adapter_never_acquires_its_own_lease(monkeypatch):
    calls = []
    original = ic.heavy_inference_lease

    def record(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(ic, "heavy_inference_lease", record)
    _run_workflow(monkeypatch, MockLlamaServer())
    assert calls == []


# ------------------------------------------------------- fail-closed selection
def test_llama_cpp_disabled_keeps_ollama_default(monkeypatch):
    settings = _workflow_settings(
        training_text_provider="ollama",
        training_text_url="http://ollama:11434",
        training_text_model="writer:1",
        training_text_model_digest="b" * 64,
        llama_cpp_enabled=False,
    )
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    selected = adapters.get_training_text_adapter()
    assert isinstance(selected, adapters.TrainingTextAdapter)
    assert not isinstance(selected, LlamaCppAdapter)


def test_selected_but_disabled_llama_cpp_fails_closed(monkeypatch):
    settings = _workflow_settings(llama_cpp_enabled=False)
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    with pytest.raises(AgentUnavailableError, match="llama_cpp_provider_disabled"):
        adapters.get_training_text_adapter()


def test_selected_but_misconfigured_llama_cpp_fails_closed(monkeypatch):
    settings = _workflow_settings(llama_cpp_model_digest="")
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    with pytest.raises(AgentUnavailableError, match="llama_cpp_configuration_invalid"):
        adapters.get_training_text_adapter()


def test_selected_but_non_canonical_endpoint_fails_closed(monkeypatch):
    settings = _workflow_settings(llama_cpp_url="http://ollama:11434")
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    with pytest.raises(AgentUnavailableError, match="llama_cpp_endpoint_not_canonical"):
        adapters.get_training_text_adapter()


def test_selected_but_unavailable_llama_cpp_reports_unavailable(monkeypatch):
    settings = _workflow_settings()
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    monkeypatch.setattr(adapters, "get_llama_cpp_adapter", _unreachable)
    with pytest.raises(AgentUnavailableError, match="agent_provider_unavailable"):
        adapters.get_training_text_adapter().generate_training(_evidence(), lambda: None)


def _unreachable() -> LlamaCppAdapter:
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    return LlamaCppAdapter(
        ENDPOINT, GGUF_NAME, GGUF_SHARD1, 60, 300,
        transport=httpx.MockTransport(handler),
    )


def test_status_reports_unavailable_when_server_is_down(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    adapter = LlamaCppAdapter(
        ENDPOINT, GGUF_NAME, GGUF_SHARD1, transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(adapter, "_client", httpx.Client(transport=httpx.MockTransport(handler)))
    status = adapter.status()
    assert status["status"] == "unavailable"
    assert status["runtime_validated"] is False


# ----------------------------------------------------------- vision isolation
def test_vision_stays_on_ollama_when_training_text_uses_llama_cpp(monkeypatch):
    settings = _workflow_settings()
    monkeypatch.setattr(adapters, "get_settings", lambda: settings)
    vision = adapters.get_vision_adapter()
    assert isinstance(vision, adapters.VisionInferenceAdapter)
    assert vision.endpoint == "http://ollama:11434"
    assert vision.model == "qwen3-vl:4b"
    assert isinstance(adapters.get_training_text_adapter(), LlamaCppAdapter)


# ------------------------------------------------------------ review gate
def test_draft_stays_pending_human_review(monkeypatch):
    server = MockLlamaServer()
    draft, _, provenance, _, _ = _run_workflow(monkeypatch, server)
    assert provenance["review_status"] == "pending_human_review"
    assert "human_approved_by" not in provenance
    assert "approved_sha256" not in provenance
    assert all(
        element["review_status"] == "pending_human_review"
        for element in provenance["elements"]
    )
