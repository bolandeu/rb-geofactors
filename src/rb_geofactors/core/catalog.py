"""Self-documenting catalog of GEO factors: five groups, 36 factors, each `auto`, `auto+llm`, or `llm`.

Every factor carries machine-readable documentation (`description`, `why`, `how_to_fix`, `evidence`, `weight`, `type`)
so CLI tools, AI agents, and SaaS dashboards can consume the catalog directly without duplicating prose.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

from .errors import InvalidArguments

__all__ = [
    "AUTO_TYPES",
    "GROUP_ORDER",
    "LLM_TYPES",
    "catalog",
    "catalog_markdown",
    "factor",
    "factors",
    "groups",
    "load",
    "slug",
]

_PACKAGE = __name__.split(".")[0]
DATA = "data/factors.json"
AUTO_TYPES = frozenset({"auto", "auto+llm"})
LLM_TYPES = frozenset({"llm", "auto+llm"})


@cache
def load() -> dict[str, Any]:
    """Load the bundled GEO factor catalog (`schema_version`, `groups`, `factors`)."""
    text = resources.files(_PACKAGE).joinpath(DATA).read_text(encoding="utf-8")
    return json.loads(text)


def groups() -> list[dict[str, Any]]:
    """Return all five logical GEO factor groups in catalog order."""
    return [dict(group) for group in load()["groups"]]


def slug(name: str) -> str:
    """Resolve a group name or slug to its canonical ASCII group slug."""
    needle = name.strip().lower()
    for group in load()["groups"]:
        if needle in {group["slug"].lower(), group["name"].lower()}:
            return str(group["slug"])
    return needle


def factors(
    *,
    groups: list[str] | None = None,
    types: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return factors in catalog order, optionally filtered by group name/slug and check type."""
    wanted_groups = {slug(name) for name in groups} if groups else None
    wanted_types = set(types) if types else None
    chosen = [
        dict(item)
        for item in load()["factors"]
        if (wanted_groups is None or item["group_slug"] in wanted_groups)
        and (wanted_types is None or item["type"] in wanted_types)
    ]
    return sorted(chosen, key=lambda item: (item["group_order"], item["order"]))


def factor(key: str) -> dict[str, Any]:
    """Return one factor definition by its stable `key`, or raise `KeyError`."""
    for item in load()["factors"]:
        if item["key"] == key:
            return dict(item)
    raise KeyError(f"unknown factor '{key}'")


def catalog(
    *,
    groups: list[str] | None = None,
    types: list[str] | None = None,
) -> dict[str, Any]:
    """Return the full self-documenting catalog payload (`schema_version`, `groups`, `factors`)."""
    selected = factors(groups=groups, types=types)
    if groups and not selected:
        known = ", ".join(g["slug"] for g in load()["groups"])
        raise InvalidArguments(f"no factor matches groups {groups!r}; known slugs: {known}")
    active_slugs = {item["group_slug"] for item in selected}
    selected_groups = [g for g in load()["groups"] if g["slug"] in active_slugs] if (groups or types) else load()["groups"]
    return {
        "schema_version": load()["schema_version"],
        "groups": [dict(g) for g in selected_groups],
        "factors": selected,
    }


def catalog_markdown(
    *,
    groups: list[str] | None = None,
    types: list[str] | None = None,
) -> str:
    """Render the self-documenting factor catalog as Markdown for docs, agents, or export."""
    data = catalog(groups=groups, types=types)
    lines: list[str] = ["# Каталог GEO-факторов (`rb-geofactors`)", ""]
    by_group: dict[str, list[dict[str, Any]]] = {}
    for item in data["factors"]:
        by_group.setdefault(item["group_slug"], []).append(item)

    for group in data["groups"]:
        items = by_group.get(group["slug"], [])
        if not items:
            continue
        lines.append(f"## {group['name']} (`{group['slug']}`)")
        lines.append("")
        lines.append(group["description"])
        lines.append("")
        for item in items:
            lines.append(f"### `{item['key']}` — {item['name']}")
            lines.append(f"- **Тип:** `{item['type']}` | **Вес:** `{item['weight']}`")
            lines.append(f"- **Что это:** {item['description']}")
            lines.append(f"- **Зачем для GEO:** {item['why']}")
            lines.append(f"- **Как исправить:** {item['how_to_fix']}")
            lines.append(f"- **Сигналы проверки:** {item['evidence']}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


GROUP_ORDER = [group["name"] for group in load()["groups"]]
