"""Prompt templates as data: bundled defaults per GEO factor group with project-local override support."""

from __future__ import annotations

import hashlib
from importlib import resources
from pathlib import Path

from .errors import InvalidArguments

__all__ = ["DEFAULT_DIR_NAME", "fingerprint", "list_prompts", "prompt_for", "prompt_path", "render_prompt"]

_PACKAGE = __name__.split(".")[0]
DEFAULT_DIR_NAME = "prompts"
BUNDLED = "data/prompts"


def list_prompts() -> list[str]:
    """Return all bundled prompt file names (`system.md` + one per factor group)."""
    folder = resources.files(_PACKAGE).joinpath(BUNDLED)
    return sorted(item.name for item in folder.iterdir() if item.name.endswith(".md"))


def prompt_path(
    name: str,
    *,
    prompts_dir: Path | None = None,
) -> Path:
    """Resolve a prompt file: `prompts_dir` override first, bundled default otherwise."""
    file_name = name if name.endswith(".md") else f"{name}.md"
    if prompts_dir is not None:
        candidate = prompts_dir / file_name
        if candidate.is_file():
            return candidate
    bundled = resources.files(_PACKAGE).joinpath(BUNDLED).joinpath(file_name)
    if not bundled.is_file():
        known = ", ".join(list_prompts())
        raise InvalidArguments(f"no prompt '{file_name}'; bundled prompts: {known}")
    return Path(str(bundled))


def prompt_for(
    name: str,
    *,
    prompts_dir: Path | None = None,
) -> tuple[Path, str]:
    """Return `(path, template_text)` for one prompt."""
    path = prompt_path(name, prompts_dir=prompts_dir)
    return path, path.read_text(encoding="utf-8")


def render_prompt(template: str, variables: dict[str, str]) -> str:
    """Render simple Mustache `{{var}}` placeholders without external template dependencies."""
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", value)
    return rendered


def fingerprint(paths: list[Path]) -> str:
    """Return a short SHA-256 fingerprint of the prompt files used in a run."""
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]
