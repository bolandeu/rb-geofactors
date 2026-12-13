"""Injectable LLM adapter protocol for SaaS and CLI callers (no hard-coded provider SDKs)."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypedDict

__all__ = [
    "AsyncLLMFn",
    "LLMFn",
    "LLMResponse",
    "Message",
    "extract_json",
]


class Message(TypedDict):
    role: str
    content: str


@dataclass(slots=True)
class LLMResponse:
    """Standardized response returned by any injected LLM adapter."""

    content: str
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


LLMFn = Callable[[list[Message]], LLMResponse]
AsyncLLMFn = Callable[[list[Message]], Awaitable[LLMResponse]]

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S | re.I)


def extract_json(raw: str) -> dict[str, Any]:
    """Extract and parse the first JSON object from an LLM response string."""
    text = raw.strip()
    if not text:
        raise ValueError("empty LLM response")
    match = _CODE_FENCE_RE.search(text)
    if match:
        text = match.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("no JSON object found in LLM response") from None
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("LLM JSON payload must be an object")
    return parsed
