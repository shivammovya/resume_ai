"""Reusable resume processing pipeline.

This module is the integration point for manual uploads, Gmail attachments,
batch jobs, or future storage/indexing layers. It intentionally reuses the
existing OCR, parser, scorer, and output helpers without changing their logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ocr import OCRExtractionError, extract_text
from parser import ResumeParsingError, parse_resume
from roles import build_job_description, detect_role
from scorer import ResumeScoringError, score_resume
from utils import save_json_output


class ResumeProcessingError(RuntimeError):
    """Raised when the end-to-end resume pipeline fails."""


def process_resume(file_path: str | Path, role: str = "") -> dict[str, Any]:
    """Process a resume file through OCR, parsing, role detection, and scoring.

    Args:
        file_path: Local path to a downloaded or uploaded resume file.
        role: Optional role key (e.g. 'python_developer'). If empty,
              auto-detected from the candidate's parsed skills.

    Returns:
        A payload containing source_file, parsed_resume, score, role, and output_path.
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise ResumeProcessingError(f"Resume file does not exist: {path}")

    try:
        with path.open("rb") as file_obj:
            resume_text = extract_text(file_obj)
        if not resume_text.strip():
            raise OCRExtractionError("No readable text was found in the resume.")

        parsed_resume = parse_resume(resume_text)

        if not role:
            role = detect_role(parsed_resume.get("skills", []))

        job_description = build_job_description(role)
        score = score_resume(parsed_resume, job_description)

        output_path = save_json_output(
            {
                "source_file": path.name,
                "parsed_resume": parsed_resume,
                "score": score,
                "role": role,
            }
        )
    except (OCRExtractionError, ResumeParsingError, ResumeScoringError) as exc:
        raise ResumeProcessingError(str(exc)) from exc

    return {
        "source_file": path.name,
        "resume_file_path": str(path),
        "parsed_resume": parsed_resume,
        "score": score,
        "role": role,
        "output_path": str(output_path),
    }
