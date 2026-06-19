"""Ollama integration for local language model calls."""

from __future__ import annotations
from urllib import response

import requests


OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen3:8b"
REQUEST_TIMEOUT_SECONDS = None


class LLMConnectionError(RuntimeError):
    """Raised when Ollama cannot be reached or returns an invalid response."""


def generate_response(prompt: str) -> str:
    """Generate text from the configured Ollama model."""
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.1,
            "num_ctx": 8192,
        },
    }

    try:
        response = requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        print(response.status_code)
        print(response.text)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise LLMConnectionError(
            f"Ollama request failed: {exc}"
        ) from exc

    data = response.json()
    generated = data.get("response")
    if not isinstance(generated, str) or not generated.strip():
        raise LLMConnectionError("Ollama returned an empty response.")
    return generated.strip()
