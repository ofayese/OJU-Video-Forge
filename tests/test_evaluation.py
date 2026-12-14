"""Tests for the OJU Video Forge evaluation-led development framework.

Covers golden datasets, deterministic rule-based scoring, optional
LLM-as-judge scoring, prompt-variant comparison, and machine-readable
evaluation reports. LLM-as-judge tests use mocked clients so no real
inference is required.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app import inference_coordination as ic
from app.evaluation import (
    CaseResult,
    EvaluationReport,
    GoldenDataset,
    JudgeScore,
    RuleScore,
    TestCase,
    dataset_digest,
    evaluate_variant,
    llm_judge,
    run_agent,
    run_evaluation,
    score_rules,
    write_report,
)
from tests.data.golden.render_proposal import RENDER_PROPOSAL_DATASET
from tests.data.golden.training_generation import TRAINING_GENERATION_DATASET

# ── TestCase validation ──────────────────────────────────────────────────


def test_test_case_valid() -> None:
    tc = TestCase(
        id="tc-001",
        input="What is the capital of France?",
        expected_keywords=["paris"],
        category="geography",
    )
    assert tc.id == "tc-001"
    assert tc.expected_keywords == ["paris"]


def test_test_case_rejects_empty_id() -> None:
    with pytest.raises(ValueError, match="test_case_id_required"):
        TestCase(id="", input="x", expected_keywords=[], category="c")


def test_test_case_rejects_empty_input() -> None:
    with pytest.raises(ValueError, match="test_case_input_required"):
        TestCase(id="tc-001", input="", expected_keywords=[], category="c")


# ── GoldenDataset validation ─────────────────────────────────────────────


def test_golden_dataset_valid() -> None:
    ds = GoldenDataset(
        name="ds-001",
        version="1.0.0",
        description="A test dataset",
        cases=[
            TestCase(id="a", input="x", expected_keywords=["y"], category="c"),
        ],
    )
    assert ds.name == "ds-001"
    assert len(ds.cases) == 1


def test_golden_dataset_rejects_empty_cases() -> None:
    with pytest.raises(ValueError, match="dataset_requires_at_least_one_case"):
        GoldenDataset(name="ds", version="1", description="d", cases=[])


def test_golden_dataset_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate_test_case_ids"):
        GoldenDataset(
            name="ds",
            version="1",
            description="d",
            cases=[
                TestCase(id="a", input="x", expected_keywords=[], category="c"),
                TestCase(id="a", input="y", expected_keywords=[], category="c"),
            ],
        )


# ── Rule-based scoring ───────────────────────────────────────────────────


def test_score_rules_perfect_match() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=["saw", "drill"],
        category="c",
        min_length=10,
        max_length=100,
    )
    score = score_rules("You need a saw and a drill to build this.", tc)
    assert score.length_score == 1.0
    assert score.keyword_score == 1.0
    assert score.forbidden_score == 1.0
    assert score.combined == 1.0
    assert score.keywords_found == ["saw", "drill"]
    assert score.keywords_missing == []
    assert score.forbidden_found == []


def test_score_rules_missing_keywords() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=["saw", "drill", "hammer"],
        category="c",
        min_length=10,
        max_length=100,
    )
    score = score_rules("You need a saw.", tc)
    assert score.keyword_score == pytest.approx(1 / 3)
    assert score.keywords_found == ["saw"]
    assert score.keywords_missing == ["drill", "hammer"]


def test_score_rules_forbidden_term() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=["saw"],
        category="c",
        forbidden_terms=["home depot"],
        min_length=10,
        max_length=100,
    )
    score = score_rules("Buy it at Home Depot.", tc)
    assert score.forbidden_score == 0.0
    assert score.forbidden_found == ["home depot"]


def test_score_rules_length_out_of_range() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=["saw"],
        category="c",
        min_length=10,
        max_length=20,
    )
    score = score_rules("A very long response with many words that far exceeds the maximum allowed length limit because it keeps going and going and going far beyond what is reasonable for this test case which only allows up to twenty words total.", tc)
    assert score.length_score == 0.0


def test_score_rules_required_format_json() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=[],
        category="c",
        required_format="json",
        min_length=1,
        max_length=1000,
    )
    good = score_rules('{"key": "value"}', tc)
    assert good.format_score == 1.0
    bad = score_rules("not json at all", tc)
    assert bad.format_score == 0.0


def test_score_rules_empty_keywords() -> None:
    tc = TestCase(
        id="tc-001",
        input="q",
        expected_keywords=[],
        category="c",
        min_length=1,
        max_length=1000,
    )
    score = score_rules("anything at all", tc)
    assert score.keyword_score == 1.0


# ── dataset_digest ───────────────────────────────────────────────────────


def test_dataset_digest_is_deterministic() -> None:
    ds = TRAINING_GENERATION_DATASET
    d1 = dataset_digest(ds)
    d2 = dataset_digest(ds)
    assert d1 == d2
    assert len(d1) == 64  # SHA-256 hex


def test_dataset_digest_changes_with_version() -> None:
    ds = TRAINING_GENERATION_DATASET
    d1 = dataset_digest(ds)
    modified = GoldenDataset(
        name=ds.name,
        version="2.0.0",
        description=ds.description,
        cases=ds.cases,
    )
    d2 = dataset_digest(modified)
    assert d1 != d2


# ── Variant evaluation with mocked client ────────────────────────────────


class _MockChoice:
    def __init__(self, content: str):
        self.message = SimpleNamespace(content=content)


class _MockResponse:
    def __init__(self, content: str):
        self.choices = [_MockChoice(content)]


class _MockCompletions:
    def __init__(self, content: str):
        self._content = content

    def create(self, **kwargs: object) -> _MockResponse:
        return _MockResponse(self._content)


class _MockClient:
    def __init__(self, content: str):
        self.chat = SimpleNamespace(completions=_MockCompletions(content))


def test_evaluate_variant_with_mock_client(monkeypatch) -> None:
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("You need a saw and a drill to build a deck.")
    dataset = GoldenDataset(
        name="test",
        version="1.0.0",
        description="t",
        cases=[
            TestCase(
                id="tc-001",
                input="What tools for a deck?",
                expected_keywords=["saw", "drill"],
                category="product-recommendation",
                min_length=10,
                max_length=500,
            ),
        ],
    )
    result = evaluate_variant(
        client=client,
        model_id="test-model",
        variant_name="baseline",
        system_prompt="You are a helpful assistant.",
        dataset=dataset,
        use_judge=False,
    )
    assert result.variant_name == "baseline"
    assert len(result.case_results) == 1
    cr = result.case_results[0]
    assert cr.test_case_id == "tc-001"
    assert cr.rule_score.keyword_score == 1.0
    assert cr.judge_score is None
    assert result.avg_rule_score == 1.0
    assert result.avg_judge_score is None
    assert result.combined_score == 1.0


def test_run_evaluation_multiple_variants(monkeypatch) -> None:
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("saw drill hammer level")
    variants = {
        "baseline": "You are a helpful assistant.",
        "specialised": "You are a DIY expert with tool recommendations.",
    }
    report = run_evaluation(
        client=client,
        model_id="test-model",
        variants=variants,
        dataset=RENDER_PROPOSAL_DATASET,
        use_judge=False,
    )
    assert isinstance(report, EvaluationReport)
    assert report.schema_version == 1
    assert report.dataset_name == "render_proposal"
    assert report.dataset_version == "1.0.0"
    assert len(report.variants) == 2
    assert report.best_variant is not None
    assert "product-recommendation" in report.categories or "render_proposal" in report.categories


def test_run_evaluation_with_judge(monkeypatch) -> None:
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    judge_content = json.dumps({"score": 4, "reasoning": "Good response"})
    client = _MockClient(judge_content)
    variants = {"baseline": "You are helpful."}
    report = run_evaluation(
        client=client,
        model_id="test-model",
        variants=variants,
        dataset=RENDER_PROPOSAL_DATASET,
        use_judge=True,
    )
    vr = report.variants[0]
    assert vr.avg_judge_score is not None
    assert vr.avg_judge_score == 4.0


def test_write_report_creates_json_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("saw drill")
    report = run_evaluation(
        client=client,
        model_id="test-model",
        variants={"baseline": "You are helpful."},
        dataset=RENDER_PROPOSAL_DATASET,
        use_judge=False,
    )
    out = tmp_path / "eval-report.json"
    write_report(report, out)
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["dataset_name"] == "render_proposal"
    assert len(data["variants"]) == 1
    assert "best_variant" in data
    assert "per_category_scores" in data


def test_best_variant_selection(monkeypatch) -> None:
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("saw drill hammer")
    variants = {
        "good": "prompt A",
        "bad": "prompt B",
    }
    report = run_evaluation(
        client=client,
        model_id="test-model",
        variants=variants,
        dataset=RENDER_PROPOSAL_DATASET,
        use_judge=False,
    )
    assert report.best_variant in {"good", "bad"}


# ── Golden dataset fixtures load correctly ───────────────────────────────


def test_training_generation_dataset_loads() -> None:
    assert TRAINING_GENERATION_DATASET.name == "training_generation"
    assert TRAINING_GENERATION_DATASET.version == "1.0.0"
    assert len(TRAINING_GENERATION_DATASET.cases) == 3
    for case in TRAINING_GENERATION_DATASET.cases:
        assert case.required_format == "json"
        assert case.category == "training_generation"


def test_render_proposal_dataset_loads() -> None:
    assert RENDER_PROPOSAL_DATASET.name == "render_proposal"
    assert RENDER_PROPOSAL_DATASET.version == "1.0.0"
    assert len(RENDER_PROPOSAL_DATASET.cases) == 3
    # The forbidden case should have forbidden terms
    forbidden_case = RENDER_PROPOSAL_DATASET.cases[2]
    assert "delete" in forbidden_case.forbidden_terms


# ── CaseResult / VariantResult dataclass checks ──────────────────────────


def test_case_result_structure() -> None:
    rs = RuleScore(
        length_score=1.0,
        keyword_score=0.5,
        forbidden_score=1.0,
        format_score=1.0,
        combined=0.875,
        keywords_found=["saw"],
        keywords_missing=["drill"],
        forbidden_found=[],
        word_count=10,
    )
    cr = CaseResult(
        test_case_id="tc-001",
        category="c",
        response="response text",
        rule_score=rs,
    )
    assert cr.test_case_id == "tc-001"
    assert cr.rule_score.combined == 0.875


def test_judge_score_defaults() -> None:
    js = JudgeScore(score=3, reasoning="adequate")
    assert js.enabled is True
    assert js.score == 3


# ── Inference coordination tests ──────────────────────────────────────────

def _no_lease() -> None:
    raise ic.InferenceCoordinationError("inference_coordination_required")


def _fake_lease() -> ic.InferenceLease:
    return ic.InferenceLease(owner="test-owner:123")


def test_run_agent_denied_without_active_lease(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _no_lease)
    client = _MockClient("hello")
    with pytest.raises(ic.InferenceCoordinationError, match="inference_coordination_required"):
        run_agent(client, "model", "system", "input")


def test_llm_judge_denied_without_active_lease(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _no_lease)
    client = _MockClient('{"score": 4, "reasoning": "good"}')
    with pytest.raises(ic.InferenceCoordinationError, match="inference_coordination_required"):
        llm_judge(client, "model", "q", "r")


def test_run_agent_with_lease(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("hello world")
    result = run_agent(client, "model", "system", "input")
    assert result == "hello world"


def test_llm_judge_with_lease(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"score": 4, "reasoning": "good response"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is not None
    assert result.score == 4
    assert result.enabled is True


def test_evaluate_variant_judge_returns_none(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    monkeypatch.setattr("app.evaluation.llm_judge", lambda *a, **k: None)
    client = _MockClient("saw drill")
    dataset = GoldenDataset(
        name="test",
        version="1.0.0",
        description="t",
        cases=[
            TestCase(
                id="tc-1",
                input="q",
                expected_keywords=["saw"],
                category="c",
                min_length=1,
                max_length=100,
            ),
        ],
    )
    result = evaluate_variant(
        client=client,
        model_id="model",
        variant_name="v",
        system_prompt="p",
        dataset=dataset,
        use_judge=True,
    )
    assert result.avg_judge_score is None
    assert result.case_results[0].judge_score is None
    assert result.combined_score == result.avg_rule_score


# ── LLM judge validation tests ────────────────────────────────────────────

def test_llm_judge_empty_choices(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(choices=[])
            )
        )
    )
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_empty_content(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=""))]
                )
            )
        )
    )
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_missing_score(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"reasoning": "no score here"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_invalid_score_type(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"score": "4", "reasoning": "good"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_score_out_of_range_low(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"score": 0, "reasoning": "bad"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_score_out_of_range_high(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"score": 6, "reasoning": "great"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_boolean_score(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('{"score": true, "reasoning": "bool"}')
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_invalid_json(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient("not json at all")
    result = llm_judge(client, "model", "q", "r")
    assert result is None


def test_llm_judge_markdown_code_fence(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = _MockClient('```json\n{"score": 5, "reasoning": "excellent"}\n```')
    result = llm_judge(client, "model", "q", "r")
    assert result is not None
    assert result.score == 5


def test_llm_judge_client_error(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)

    def boom(**kwargs: object):
        raise ConnectionError("model down")

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=boom))
    )
    result = llm_judge(client, "model", "q", "r")
    assert result is None


# ── Run agent edge cases ──────────────────────────────────────────────────

def test_run_agent_empty_choices(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(choices=[])
            )
        )
    )
    result = run_agent(client, "model", "system", "input")
    assert result == ""


def test_run_agent_missing_content(monkeypatch):
    monkeypatch.setattr("app.evaluation.require_active_inference_lease", _fake_lease)
    client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kwargs: SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=None))]
                )
            )
        )
    )
    result = run_agent(client, "model", "system", "input")
    assert result == ""


# ── JSON formatting equivalence tests ─────────────────────────────────────

def test_score_rules_json_whitespace_equivalence() -> None:
    tc = TestCase(
        id="tc-1",
        input="q",
        expected_keywords=[],
        category="c",
        required_format="json",
        min_length=1,
        max_length=1000,
    )
    compact = '{"tool":"create_render_job","operation":"render_test"}'
    pretty = '{\n  "tool": "create_render_job",\n  "operation": "render_test"\n}'
    s1 = score_rules(compact, tc)
    s2 = score_rules(pretty, tc)
    assert s1.format_score == s2.format_score == 1.0
    assert s1.word_count == s2.word_count
    assert s1.combined == s2.combined


def test_score_rules_json_markdown_fence() -> None:
    tc = TestCase(
        id="tc-1",
        input="q",
        expected_keywords=[],
        category="c",
        required_format="json",
        min_length=1,
        max_length=1000,
    )
    fenced = '```json\n{"tool": "create_render_job"}\n```'
    score = score_rules(fenced, tc)
    assert score.format_score == 1.0


def test_score_rules_json_invalid() -> None:
    tc = TestCase(
        id="tc-1",
        input="q",
        expected_keywords=[],
        category="c",
        required_format="json",
        min_length=1,
        max_length=1000,
    )
    score = score_rules("not json", tc)
    assert score.format_score == 0.0


# ── Required format validation tests ──────────────────────────────────────

def test_test_case_rejects_invalid_required_format() -> None:
    with pytest.raises(ValueError, match="required_format_must_be_json_markdown_or_none"):
        TestCase(
            id="tc-1",
            input="q",
            expected_keywords=[],
            category="c",
            required_format="xml",
        )


def test_test_case_uppercase_json_rejected() -> None:
    with pytest.raises(ValueError, match="required_format_must_be_json_markdown_or_none"):
        TestCase(
            id="tc-1",
            input="q",
            expected_keywords=[],
            category="c",
            required_format="JSON",
        )


# ── Compact render proposal tests ─────────────────────────────────────────

def test_score_rules_compact_render_proposal_not_penalized() -> None:
    tc = TestCase(
        id="rp-1",
        input="Create render job",
        expected_keywords=["create_render_job", "render_test"],
        category="render_proposal",
        required_format="json",
        min_length=1,
        max_length=1000,
    )
    compact = '{"tool":"create_render_job","operation":"render_test"}'
    score = score_rules(compact, tc)
    assert score.format_score == 1.0
    assert score.keyword_score == 1.0
    assert score.combined == 1.0
