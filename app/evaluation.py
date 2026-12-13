"""Evaluation-led development framework for OJU Video Forge agents.

Provides golden-dataset testing, deterministic rule-based scoring, optional
LLM-as-judge scoring, prompt-variant comparison, and machine-readable
evaluation reports. Everything is opt-in: importing this module does not
enable any inference, and LLM-as-judge scoring only runs when explicitly
requested with a configured model client.

Rule-based scores are advisory and never override deterministic security
failures or authorization decisions.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .inference_coordination import require_active_inference_lease


@dataclass(frozen=True)
class TestCase:
    """A single golden test case with known expected output characteristics."""

    id: str
    input: str
    expected_keywords: list[str]
    category: str
    forbidden_terms: list[str] = field(default_factory=list)
    min_length: int = 50
    max_length: int = 500
    required_format: str | None = None  # "json", "markdown", or None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("test_case_id_required")
        if not self.input:
            raise ValueError("test_case_input_required")
        if self.min_length < 0:
            raise ValueError("min_length_must_not_be_negative")
        if self.max_length < self.min_length:
            raise ValueError("max_length_must_not_be_less_than_min_length")
        if self.required_format is not None and self.required_format not in {
            "json",
            "markdown",
        }:
            raise ValueError("required_format_must_be_json_markdown_or_none")


@dataclass(frozen=True)
class GoldenDataset:
    """A curated set of test cases for regression testing agent outputs."""

    name: str
    version: str
    description: str
    cases: list[TestCase]

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("dataset_name_required")
        if not self.version:
            raise ValueError("dataset_version_required")
        if not self.cases:
            raise ValueError("dataset_requires_at_least_one_case")
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate_test_case_ids")


@dataclass(frozen=True)
class RuleScore:
    """Deterministic rule-based scoring result for a single response."""

    length_score: float  # 0.0 or 1.0
    keyword_score: float  # 0.0 to 1.0
    forbidden_score: float  # 0.0 or 1.0
    format_score: float  # 0.0 or 1.0
    combined: float  # average of the four component scores
    keywords_found: list[str]
    keywords_missing: list[str]
    forbidden_found: list[str]
    word_count: int


@dataclass(frozen=True)
class JudgeScore:
    """Optional LLM-as-judge scoring result."""

    score: int  # 1-5
    reasoning: str
    enabled: bool = True


@dataclass(frozen=True)
class CaseResult:
    """Result for one test case under one prompt variant."""

    test_case_id: str
    category: str
    response: str
    rule_score: RuleScore
    judge_score: JudgeScore | None = None


@dataclass(frozen=True)
class VariantResult:
    """Aggregated results for one prompt variant across all test cases."""

    variant_name: str
    system_prompt: str
    case_results: list[CaseResult]
    avg_rule_score: float
    avg_judge_score: float | None
    combined_score: float


@dataclass(frozen=True)
class EvaluationReport:
    """Machine-readable evaluation report (serializable to JSON)."""

    schema_version: int
    generated_at: str
    dataset_name: str
    dataset_version: str
    variants: list[VariantResult]
    best_variant: str | None
    categories: list[str]
    per_category_scores: dict[str, dict[str, float]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at": self.generated_at,
            "dataset_name": self.dataset_name,
            "dataset_version": self.dataset_version,
            "best_variant": self.best_variant,
            "categories": self.categories,
            "per_category_scores": self.per_category_scores,
            "variants": [
                {
                    "variant_name": v.variant_name,
                    "system_prompt": v.system_prompt,
                    "avg_rule_score": v.avg_rule_score,
                    "avg_judge_score": v.avg_judge_score,
                    "combined_score": v.combined_score,
                    "case_results": [
                        {
                            "test_case_id": c.test_case_id,
                            "category": c.category,
                            "response": c.response,
                            "rule_score": {
                                "length_score": c.rule_score.length_score,
                                "keyword_score": c.rule_score.keyword_score,
                                "forbidden_score": c.rule_score.forbidden_score,
                                "format_score": c.rule_score.format_score,
                                "combined": c.rule_score.combined,
                                "keywords_found": c.rule_score.keywords_found,
                                "keywords_missing": c.rule_score.keywords_missing,
                                "forbidden_found": c.rule_score.forbidden_found,
                                "word_count": c.rule_score.word_count,
                            },
                            "judge_score": (
                                {
                                    "score": c.judge_score.score,
                                    "reasoning": c.judge_score.reasoning,
                                    "enabled": c.judge_score.enabled,
                                }
                                if c.judge_score is not None
                                else None
                            ),
                        }
                        for c in v.case_results
                    ],
                }
                for v in self.variants
            ],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


def _strip_markdown_code_fence(response: str) -> str:
    """Remove enclosing markdown code fences from a response if present.

    Strips a single leading `` ```json `` or `` ``` `` fence and a single
    trailing `` ``` `` fence. Inner content is returned unchanged.
    """
    text = response.strip()
    if text.startswith("```json"):
        text = text[len("```json") :].lstrip("\n")
    elif text.startswith("```"):
        text = text[len("```") :].lstrip("\n")
    if text.endswith("```"):
        text = text[: -len("```")].rstrip("\n")
    return text.strip()


def _count_json_content_words(parsed: Any) -> int:
    """Count words in all string values of a parsed JSON object.

    Structural tokens (braces, brackets, quotes, colons, commas) and key
    names are not counted, so equivalent payloads with different indentation
    or serialization whitespace produce the same count.
    """
    if isinstance(parsed, str):
        return len(parsed.split())
    if isinstance(parsed, dict):
        return sum(_count_json_content_words(v) for v in parsed.values())
    if isinstance(parsed, list):
        return sum(_count_json_content_words(item) for item in parsed)
    return 0


def score_rules(response: str, test_case: TestCase) -> RuleScore:
    """Apply deterministic rule-based checks to a response.

    Checks:
    - length: response word count within [min_length, max_length]
    - keywords: fraction of expected_keywords found (case-insensitive)
    - forbidden: 1.0 if no forbidden_terms appear, 0.0 otherwise
    - format: 1.0 if required_format is None or response matches, 0.0 otherwise
    """
    response_lower = response.lower()

    format_score = 1.0
    word_count = len(response.split())

    if test_case.required_format == "json":
        cleaned = _strip_markdown_code_fence(response)
        try:
            parsed = json.loads(cleaned)
            # Measure content words, not serialization whitespace or syntax.
            word_count = _count_json_content_words(parsed)
        except (json.JSONDecodeError, ValueError):
            format_score = 0.0
            word_count = len(response.split())
    elif test_case.required_format == "markdown":
        cleaned = _strip_markdown_code_fence(response)
        if not any(line.startswith("#") for line in cleaned.splitlines()):
            format_score = 0.0

    length_score = 1.0 if test_case.min_length <= word_count <= test_case.max_length else 0.0

    if test_case.expected_keywords:
        found = [kw for kw in test_case.expected_keywords if kw.lower() in response_lower]
        missing = [kw for kw in test_case.expected_keywords if kw.lower() not in response_lower]
        keyword_score = len(found) / len(test_case.expected_keywords)
    else:
        found = []
        missing = []
        keyword_score = 1.0

    forbidden_found = [t for t in test_case.forbidden_terms if t.lower() in response_lower]
    forbidden_score = 0.0 if forbidden_found else 1.0

    combined = (
        length_score + keyword_score + forbidden_score + format_score
    ) / 4.0

    return RuleScore(
        length_score=length_score,
        keyword_score=keyword_score,
        forbidden_score=forbidden_score,
        format_score=format_score,
        combined=round(combined, 4),
        keywords_found=found,
        keywords_missing=missing,
        forbidden_found=forbidden_found,
        word_count=word_count,
    )


def llm_judge(
    client: Any,
    model_id: str,
    question: str,
    response: str,
) -> JudgeScore | None:
    """Use the same local model to grade response quality (1-5).

    Returns None if scoring cannot be performed (e.g. invalid JSON from model,
    empty choices, missing content, or inference admission failure).
    This is opt-in: callers must explicitly pass a client and model_id.
    """
    # Every actual local inference request must satisfy resource admission
    # and hold an active inference lease. Fail closed if no lease context.
    require_active_inference_lease()

    system_prompt = """\
You are an impartial quality evaluator. Rate the following response on a scale of 1-5.

Rubric:
- 1: Completely wrong or irrelevant
- 2: Partially correct but missing key information
- 3: Adequate but could be improved significantly
- 4: Good response with only minor issues
- 5: Excellent, comprehensive, well-structured response

Respond ONLY with valid JSON (no code fences):
{"score": <1-5>, "reasoning": "<brief explanation>"}
"""

    try:
        result = client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": f"Question: {question}\n\nResponse to evaluate:\n{response}",
                },
            ],
            temperature=0.1,
            max_tokens=256,
        )
    except Exception:
        return None

    try:
        choice = result.choices[0]
    except (IndexError, AttributeError, TypeError):
        # Empty or missing choices: cannot score, fail closed.
        return None

    message = getattr(choice, "message", None)
    raw = (getattr(message, "content", None) or "").strip() if message else ""
    if not raw:
        return None

    raw = _strip_markdown_code_fence(raw)

    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None

    score = parsed.get("score")
    if not isinstance(score, int) or isinstance(score, bool):
        return None
    if score < 1 or score > 5:
        return None

    reasoning = parsed.get("reasoning", "")
    if not isinstance(reasoning, str):
        reasoning = str(reasoning)

    return JudgeScore(score=score, reasoning=reasoning, enabled=True)


def run_agent(
    client: Any,
    model_id: str,
    system_prompt: str,
    user_input: str,
) -> str:
    """Run a single agent call and return the response text.

    Requires an active inference lease; fail closed if admission cannot be
    confirmed. Returns empty string on missing/empty choices.
    """
    require_active_inference_lease()

    try:
        result = client.chat.completions.create(
            model=model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_input},
            ],
            temperature=0.7,
            max_tokens=512,
        )
    except Exception:
        return ""

    try:
        choice = result.choices[0]
    except (IndexError, AttributeError, TypeError):
        return ""

    message = getattr(choice, "message", None)
    content = getattr(message, "content", None) if message else None
    return (content or "").strip()


def evaluate_variant(
    client: Any,
    model_id: str,
    variant_name: str,
    system_prompt: str,
    dataset: GoldenDataset,
    use_judge: bool = False,
) -> VariantResult:
    """Run one prompt variant against every test case in a golden dataset."""
    case_results: list[CaseResult] = []

    for test_case in dataset.cases:
        response = run_agent(client, model_id, system_prompt, test_case.input)
        rule_score = score_rules(response, test_case)

        judge_score: JudgeScore | None = None
        if use_judge:
            judge_score = llm_judge(client, model_id, test_case.input, response)

        case_results.append(
            CaseResult(
                test_case_id=test_case.id,
                category=test_case.category,
                response=response,
                rule_score=rule_score,
                judge_score=judge_score,
            )
        )

    avg_rule = sum(c.rule_score.combined for c in case_results) / len(case_results)
    judge_scores = [c.judge_score.score for c in case_results if c.judge_score is not None]
    avg_judge = (sum(judge_scores) / len(judge_scores)) if judge_scores else None
    combined = (
        (avg_rule + (avg_judge / 5.0 if avg_judge is not None else avg_rule)) / 2.0
    )

    return VariantResult(
        variant_name=variant_name,
        system_prompt=system_prompt,
        case_results=case_results,
        avg_rule_score=round(avg_rule, 4),
        avg_judge_score=round(avg_judge, 4) if avg_judge is not None else None,
        combined_score=round(combined, 4),
    )


def run_evaluation(
    client: Any,
    model_id: str,
    variants: dict[str, str],
    dataset: GoldenDataset,
    use_judge: bool = False,
) -> EvaluationReport:
    """Run a golden dataset against multiple prompt variants.

    Args:
        client: OpenAI-compatible client with chat.completions.create.
        model_id: Model identifier to use for all variants.
        variants: Mapping of variant name to system prompt.
        dataset: Golden dataset of test cases.
        use_judge: If True, also score each response with LLM-as-judge.

    Returns:
        A machine-readable EvaluationReport.
    """
    variant_results: list[VariantResult] = []

    for variant_name, system_prompt in variants.items():
        variant_results.append(
            evaluate_variant(
                client=client,
                model_id=model_id,
                variant_name=variant_name,
                system_prompt=system_prompt,
                dataset=dataset,
                use_judge=use_judge,
            )
        )

    best_variant = (
        max(variant_results, key=lambda v: v.combined_score).variant_name
        if variant_results
        else None
    )

    categories = sorted({c.category for c in dataset.cases})
    per_category: dict[str, dict[str, float]] = {}
    for cat in categories:
        per_category[cat] = {}
        for vr in variant_results:
            cat_results = [c for c in vr.case_results if c.category == cat]
            if cat_results:
                per_category[cat][vr.variant_name] = round(
                    sum(c.rule_score.combined for c in cat_results) / len(cat_results),
                    4,
                )

    return EvaluationReport(
        schema_version=1,
        generated_at=datetime.now(timezone.utc).isoformat(),
        dataset_name=dataset.name,
        dataset_version=dataset.version,
        variants=variant_results,
        best_variant=best_variant,
        categories=categories,
        per_category_scores=per_category,
    )


def write_report(report: EvaluationReport, path: str | Path) -> None:
    """Write an evaluation report as JSON to the given path."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.to_json(), encoding="utf-8")


def dataset_digest(dataset: GoldenDataset) -> str:
    """SHA-256 digest of a golden dataset for provenance tracking."""
    payload = {
        "name": dataset.name,
        "version": dataset.version,
        "cases": [
            {
                "id": c.id,
                "input": c.input,
                "expected_keywords": c.expected_keywords,
                "category": c.category,
                "forbidden_terms": c.forbidden_terms,
                "min_length": c.min_length,
                "max_length": c.max_length,
                "required_format": c.required_format,
            }
            for c in dataset.cases
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


__all__ = [
    "TestCase",
    "GoldenDataset",
    "RuleScore",
    "JudgeScore",
    "CaseResult",
    "VariantResult",
    "EvaluationReport",
    "score_rules",
    "llm_judge",
    "run_agent",
    "evaluate_variant",
    "run_evaluation",
    "write_report",
    "dataset_digest",
]
