"""Golden dataset for OJU training text generation agent decisions.

Each test case represents an agent input (procedure evidence + approved steps)
with expected output characteristics used for regression testing.
"""

from __future__ import annotations

import json

from app.evaluation import GoldenDataset, TestCase

TRAINING_GENERATION_DATASET = GoldenDataset(
    name="training_generation",
    version="1.0.0",
    description="Golden cases for training text generation agent: outline, procedure, narration, activities.",
    cases=[
        TestCase(
            id="tg-001",
            input=json.dumps(
                {
                    "request": {
                        "learner_level": "beginner",
                        "objectives": "Learn how to create a new project",
                        "feedback": "",
                    },
                    "approved_steps": [
                        {
                            "id": "step-001",
                            "start_ms": 0,
                            "end_ms": 5000,
                            "description": "Click the New Project button",
                            "evidence": ["frame-001"],
                        },
                        {
                            "id": "step-002",
                            "start_ms": 5000,
                            "end_ms": 10000,
                            "description": "Enter a project name in the dialog",
                            "evidence": ["frame-002"],
                        },
                    ],
                }
            ),
            expected_keywords=["project", "step", "evidence", "chapter"],
            category="training_generation",
            min_length=100,
            max_length=2000,
            required_format="json",
        ),
        TestCase(
            id="tg-002",
            input=json.dumps(
                {
                    "request": {
                        "learner_level": "intermediate",
                        "objectives": "Render a video with annotations",
                        "feedback": "",
                    },
                    "approved_steps": [
                        {
                            "id": "step-001",
                            "start_ms": 0,
                            "end_ms": 3000,
                            "description": "Select the timeline track",
                            "evidence": ["frame-010"],
                        },
                    ],
                }
            ),
            expected_keywords=["timeline", "annotation", "render"],
            category="training_generation",
            min_length=100,
            max_length=2000,
            required_format="json",
        ),
        TestCase(
            id="tg-003",
            input=json.dumps(
                {
                    "request": {
                        "learner_level": "beginner",
                        "objectives": "Export the finished video",
                        "feedback": "Make the narration shorter",
                    },
                    "approved_steps": [
                        {
                            "id": "step-001",
                            "start_ms": 0,
                            "end_ms": 4000,
                            "description": "Click Export in the menu",
                            "evidence": ["frame-020"],
                        },
                        {
                            "id": "step-002",
                            "start_ms": 4000,
                            "end_ms": 8000,
                            "description": "Choose H.264 format",
                            "evidence": ["frame-021"],
                        },
                    ],
                }
            ),
            expected_keywords=["export", "format", "narration"],
            category="training_generation",
            min_length=100,
            max_length=2000,
            required_format="json",
        ),
    ],
)
