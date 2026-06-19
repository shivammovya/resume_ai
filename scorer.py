"""Resume scoring agent backed by the local LLM."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from llm import LLMConnectionError, generate_response
from utils import clamp_int, extract_json_object, load_prompt_template


PROMPT_PATH = Path(__file__).parent / "prompts" / "scorer_prompt.txt"


class ResumeScoringError(RuntimeError):
    """Raised when resume scoring fails."""


def _normalize_score(data: dict[str, Any]) -> dict[str, Any]:
    """Ensure scoring output uses expected keys and category limits."""
    score = {
        "skills_score": clamp_int(data.get("skills_score", 0), 0, 35),
        "experience_score": clamp_int(data.get("experience_score", 0), 0, 25),
        "education_score": clamp_int(data.get("education_score", 0), 0, 25),
        "certification_score": clamp_int(data.get("certification_score", 0), 0, 15),
        "strengths": data.get("strengths", []) or [],
        "missing_skills": data.get("missing_skills", []) or [],
        "summary": data.get("summary", "") or "",
    }
    calculated_total = (
        score["skills_score"]
        + score["experience_score"]
        + score["education_score"]
        + score["certification_score"]
    )
    score["overall_score"] = clamp_int(data.get("overall_score", calculated_total), 0, 100)
    return score


def score_resume(parsed_resume: dict[str, Any], job_description: str) -> dict[str, Any]:
    """Score a parsed resume against a job description."""
    if not parsed_resume:
        raise ResumeScoringError("Parsed resume is empty.")
    if not job_description.strip():
        raise ResumeScoringError("Job description is empty.")

    prompt_template = load_prompt_template(PROMPT_PATH)
    prompt = (
        prompt_template.replace(
            "{{PARSED_RESUME_JSON}}",
            json.dumps(parsed_resume, indent=2, ensure_ascii=False),
        )
        .replace("{{JOB_DESCRIPTION}}", job_description.strip())
    )

    try:
        response = generate_response(prompt)
        score = extract_json_object(response)
    except LLMConnectionError as exc:
        raise ResumeScoringError(str(exc)) from exc
    except ValueError as exc:
        raise ResumeScoringError(f"The LLM did not return valid JSON: {exc}") from exc

    return _normalize_score(score)
