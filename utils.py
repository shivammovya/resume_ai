"""Shared helpers for the resume scoring application."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).parent
OUTPUT_DIR = BASE_DIR / "outputs"


def clean_text(text: str) -> str:
    """Normalize whitespace while preserving useful line breaks."""
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def get_file_suffix(filename: str) -> str:
    """Return a lowercase file suffix including the leading dot."""
    return Path(filename).suffix.lower()


def load_prompt_template(path: Path) -> str:
    """Load a prompt template from disk."""
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract and parse the first JSON object from an LLM response."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("No JSON object found in response.")
        data = json.loads(cleaned[start : end + 1])

    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    return data


def clamp_int(value: Any, minimum: int, maximum: int) -> int:
    """Convert a value to int and clamp it to the inclusive range."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = minimum
    return max(minimum, min(maximum, number))


def ensure_output_dir() -> None:
    """Create the output directory if needed."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def save_json_output(payload: dict[str, Any]) -> Path:
    """Save an analysis payload as a timestamped JSON file."""
    ensure_output_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = OUTPUT_DIR / f"resume_score_{timestamp}.json"
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return output_path
