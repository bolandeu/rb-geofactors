"""Public Python API for rb-geofactors: GEO factor catalog, deterministic + LLM analysis, and bundle aggregation."""

from .core.analysis import MAX_CHARS, MISSING, PRESENT, UNCHECKED, analyze, analyze_async, score
from .core.bundle import ONPAGE_GEO_GROUPS, extract_comm_trust, extract_onpage_geo
from .core.cache import DEFAULT_TTL_SECONDS, ResponseCache, make_cache_key
from .core.catalog import AUTO_TYPES, GROUP_ORDER, LLM_TYPES, catalog, catalog_markdown, factor, factors, groups, slug
from .core.checks import CheckOutcome, run_auto_check
from .core.llm import AsyncLLMFn, LLMFn, LLMResponse, Message, extract_json
from .core.parser import ParsedPage, parse_content, parse_html, parse_text
from .core.prompts import fingerprint, list_prompts, prompt_for, prompt_path, render_prompt

__all__ = [
    "AUTO_TYPES",
    "DEFAULT_TTL_SECONDS",
    "GROUP_ORDER",
    "LLM_TYPES",
    "MAX_CHARS",
    "MISSING",
    "ONPAGE_GEO_GROUPS",
    "PRESENT",
    "UNCHECKED",
    "AsyncLLMFn",
    "CheckOutcome",
    "LLMFn",
    "LLMResponse",
    "Message",
    "ParsedPage",
    "ResponseCache",
    "analyze",
    "analyze_async",
    "catalog",
    "catalog_markdown",
    "extract_comm_trust",
    "extract_json",
    "extract_onpage_geo",
    "factor",
    "factors",
    "fingerprint",
    "groups",
    "list_prompts",
    "make_cache_key",
    "parse_content",
    "parse_html",
    "parse_text",
    "prompt_for",
    "prompt_path",
    "render_prompt",
    "run_auto_check",
    "score",
    "slug",
]
