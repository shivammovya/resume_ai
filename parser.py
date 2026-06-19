"""Resume parser agent backed by the local LLM."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from llm import LLMConnectionError, generate_response
from utils import extract_json_object, load_prompt_template


PROMPT_PATH = Path(__file__).parent / "prompts" / "parser_prompt.txt"


class ResumeParsingError(RuntimeError):
    """Raised when resume parsing fails."""


def _normalize_education(edu_list: list) -> list[dict[str, Any]]:
    """Normalize education entries into structured dicts."""
    normalized = []
    for entry in edu_list:
        if isinstance(entry, dict):
            normalized.append({
                "degree": entry.get("degree", "") or "",
                "institution": entry.get("institution", "") or "",
                "year": entry.get("year", "") or "",
                "cgpa": entry.get("cgpa", "") or "",
                "sgpa": entry.get("sgpa", "") or "",
                "spi": entry.get("spi", "") or "",
                "cpi": entry.get("cpi", "") or "",
                "gpa": entry.get("gpa", "") or "",
                "percentage": entry.get("percentage", "") or "",
            })
        elif isinstance(entry, str) and entry.strip():
            normalized.append({
                "degree": entry.strip(),
                "institution": "",
                "year": "",
                "cgpa": "",
                "sgpa": "",
                "spi": "",
                "cpi": "",
                "gpa": "",
                "percentage": "",
            })
    return normalized


def _normalize_projects(proj_list: list) -> list[dict[str, Any]]:
    """Normalize project entries into structured dicts."""
    normalized = []
    for entry in proj_list:
        if isinstance(entry, dict):
            normalized.append({
                "name": entry.get("name", "") or "",
                "description": entry.get("description", "") or "",
                "technologies": entry.get("technologies", []) or [],
            })
        elif isinstance(entry, str) and entry.strip():
            normalized.append({
                "name": entry.strip(),
                "description": "",
                "technologies": [],
            })
    return normalized


def _normalize_resume(data: dict[str, Any]) -> dict[str, Any]:
    """Ensure the parser output has the expected top-level shape."""
    return {
        "name": data.get("name", "") or "",
        "email": data.get("email", "") or "",
        "phone": data.get("phone", "") or "",
        "skills": data.get("skills", []) or [],
        "education": _normalize_education(data.get("education", []) or []),
        "experience": data.get("experience", []) or [],
        "projects": _normalize_projects(data.get("projects", []) or []),
        "certifications": data.get("certifications", []) or [],
    }


def parse_resume(resume_text: str) -> dict[str, Any]:
    """Parse OCR resume text into structured JSON."""
    if not resume_text.strip():
        raise ResumeParsingError("Resume text is empty.")

    prompt_template = load_prompt_template(PROMPT_PATH)
    prompt = prompt_template.replace("{{RESUME_TEXT}}", resume_text.strip())

    try:
        response = generate_response(prompt)
        parsed = extract_json_object(response)
    except LLMConnectionError as exc:
        raise ResumeParsingError(str(exc)) from exc
    except ValueError as exc:
        raise ResumeParsingError(f"The LLM did not return valid JSON: {exc}") from exc

    return _normalize_resume(parsed)
