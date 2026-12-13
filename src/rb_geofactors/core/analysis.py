"""Core GEO analysis engine: deterministic checks, optional LLM evaluation, scoring, and DRY bundle aggregation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .bundle import extract_comm_trust, extract_onpage_geo
from .cache import DEFAULT_TTL_SECONDS, ResponseCache, make_cache_key
from .catalog import AUTO_TYPES, LLM_TYPES, factors, groups
from .checks import CheckOutcome, run_auto_check
from .errors import InvalidArguments
from .llm import AsyncLLMFn, LLMFn, Message, extract_json
from .parser import ParsedPage, parse_content
from .prompts import prompt_for, render_prompt

__all__ = [
    "MAX_CHARS",
    "MISSING",
    "PRESENT",
    "UNCHECKED",
    "analyze",
    "analyze_async",
    "score",
]

PRESENT = "present"
MISSING = "missing"
UNCHECKED = "unchecked"
MAX_CHARS = 24_000


def _prepare_llm_text(page: ParsedPage, *, max_chars: int = MAX_CHARS) -> str:
    parts: list[str] = []
    if page.title:
        parts.append(f"TITLE: {page.title}")
    if page.h1:
        parts.append("H1: " + " | ".join(page.h1))
    if page.h2:
        parts.append("H2: " + " | ".join(page.h2[:12]))
    if page.h3:
        parts.append("H3: " + " | ".join(page.h3[:16]))
    if page.author_blocks:
        parts.append("AUTHOR_BLOCKS: " + " | ".join(page.author_blocks[:3]))
    parts.append("BODY:\n" + page.text)
    combined = "\n\n".join(parts)
    if len(combined) > max_chars:
        return combined[:max_chars] + "\n...[truncated]"
    return combined


def _prepare_competitors_text(competitors: Sequence[str] | None, *, max_chars: int = 12_000) -> str:
    if not competitors:
        return "(конкуренты не переданы)"
    per_item = max(1000, max_chars // len(competitors))
    chunks = [f"--- Конкурент {idx + 1} ---\n{txt.strip()[:per_item]}" for idx, txt in enumerate(competitors) if txt.strip()]
    return "\n\n".join(chunks) if chunks else "(конкуренты не переданы)"


def _build_group_messages(
    group_slug: str,
    group_factors: list[dict[str, Any]],
    auto_hints: dict[str, CheckOutcome],
    page: ParsedPage,
    *,
    competitors: Sequence[str] | None,
    prompts_dir: Path | None,
) -> list[Message]:
    _, system_text = prompt_for("system", prompts_dir=prompts_dir)
    _, user_tmpl = prompt_for(group_slug, prompts_dir=prompts_dir)
    factors_lines = [
        f"- {item['key']}: {item['name']} — {item['description']}"
        for item in group_factors
    ]
    hint_lines: list[str] = []
    for item in group_factors:
        hint = auto_hints.get(item["key"])
        if hint is not None:
            hint_lines.append(f"- {item['key']}: present={hint.present} ({hint.detail})")
    user_text = render_prompt(
        user_tmpl,
        {
            "url": page.url or "(inline)",
            "factors": "\n".join(factors_lines),
            "hints": "\n".join(hint_lines) if hint_lines else "(нет механических подсказок)",
            "text": _prepare_llm_text(page),
            "competitors": _prepare_competitors_text(competitors),
        },
    )
    return [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]


def _parse_llm_verdicts(raw_content: str) -> dict[str, tuple[bool, str]]:
    payload = extract_json(raw_content)
    rows = payload.get("factors")
    if not isinstance(rows, list):
        raise ValueError("LLM JSON must contain a 'factors' list")
    verdicts: dict[str, tuple[bool, str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = row.get("key")
        present = row.get("present")
        detail = str(row.get("detail", "")).strip()
        if isinstance(key, str) and isinstance(present, bool):
            verdicts[key] = (present, detail)
    return verdicts


def score(rows: list[dict[str, Any]], group_catalog: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-group scores, overall content GEO score, and prioritized recommendations."""
    by_group: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_group.setdefault(row["group_slug"], []).append(row)

    group_summaries: list[dict[str, Any]] = []
    total_present_w = 0.0
    total_checked_w = 0.0
    total_present = 0
    total_missing = 0
    total_unchecked = 0

    for grp in group_catalog:
        g_rows = by_group.get(grp["slug"], [])
        if not g_rows:
            continue
        p_cnt = sum(1 for r in g_rows if r["status"] == PRESENT)
        m_cnt = sum(1 for r in g_rows if r["status"] == MISSING)
        u_cnt = sum(1 for r in g_rows if r["status"] == UNCHECKED)
        p_w = sum(float(r["weight"]) for r in g_rows if r["status"] == PRESENT)
        c_w = sum(float(r["weight"]) for r in g_rows if r["status"] in {PRESENT, MISSING})

        total_present += p_cnt
        total_missing += m_cnt
        total_unchecked += u_cnt
        total_present_w += p_w
        total_checked_w += c_w

        group_summaries.append(
            {
                "group": grp["name"],
                "group_slug": grp["slug"],
                "total": len(g_rows),
                "present": p_cnt,
                "missing": m_cnt,
                "unchecked": u_cnt,
                "weight_present": round(p_w, 2),
                "weight_checked": round(c_w, 2),
                "share": round(p_w / c_w, 4) if c_w > 0 else None,
            }
        )

    recommendations = [
        {
            "key": r["key"],
            "name": r["name"],
            "group": r["group"],
            "weight": r["weight"],
            "why": r["why"],
            "how_to_fix": r["how_to_fix"],
            "detail": r["detail"],
        }
        for r in sorted(
            (r for r in rows if r["status"] == MISSING),
            key=lambda item: (-int(item["weight"]), item["group_order"], item["order"]),
        )
    ]

    summary = {
        "total": len(rows),
        "present": total_present,
        "missing": total_missing,
        "unchecked": total_unchecked,
        "weight_present": round(total_present_w, 2),
        "weight_checked": round(total_checked_w, 2),
        "share": round(total_present_w / total_checked_w, 4) if total_checked_w > 0 else None,
    }
    return {"groups": group_summaries, "summary": summary, "recommendations": recommendations}


def _assemble_rows(
    selected: list[dict[str, Any]],
    auto_results: dict[str, CheckOutcome],
    llm_verdicts: dict[str, tuple[bool, str]],
    *,
    has_competitors: bool,
    llm_used: bool,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in selected:
        key = item["key"]
        ftype = item["type"]
        auto_res = auto_results.get(key)
        llm_res = llm_verdicts.get(key)

        if item.get("requires_competitors") and not has_competitors:
            status = UNCHECKED
            source = "none"
            detail = "требуются тексты конкурентов (--competitor / competitors=...)"
        elif ftype == "auto":
            if auto_res is not None:
                status = PRESENT if auto_res.present else MISSING
                source = "auto"
                detail = auto_res.detail
            else:
                status = UNCHECKED
                source = "none"
                detail = "авто-проверка не зарегистрирована"
        elif ftype == "auto+llm":
            if llm_used and llm_res is not None:
                status = PRESENT if llm_res[0] else MISSING
                source = "auto+llm"
                detail = llm_res[1] or (auto_res.detail if auto_res else "")
            elif auto_res is not None:
                status = PRESENT if auto_res.present else MISSING
                source = "auto"
                detail = auto_res.detail
            else:
                status = UNCHECKED
                source = "none"
                detail = "нет данных для оценки"
        else:  # pure llm
            if llm_used and llm_res is not None:
                status = PRESENT if llm_res[0] else MISSING
                source = "llm"
                detail = llm_res[1]
            else:
                status = UNCHECKED
                source = "none"
                detail = "требуется LLM (запущено в режиме auto_only)"

        rows.append(
            {
                "key": key,
                "name": item["name"],
                "group": item["group"],
                "group_slug": item["group_slug"],
                "group_order": item["group_order"],
                "order": item["order"],
                "type": ftype,
                "weight": item["weight"],
                "status": status,
                "present": True if status == PRESENT else (False if status == MISSING else None),
                "source": source,
                "detail": detail,
                "why": item["why"],
                "how_to_fix": item["how_to_fix"],
            }
        )
    return rows


def _combine_slices(
    content_summary: dict[str, Any],
    onpage_slice: dict[str, Any] | None,
    comm_slice: dict[str, Any] | None,
) -> dict[str, Any]:
    slices: dict[str, dict[str, Any]] = {"geofactors": content_summary}
    if onpage_slice is not None:
        slices["onpage_geo"] = onpage_slice
    if comm_slice is not None:
        slices["comm_trust"] = comm_slice

    total_p = sum(float(s["weight_present"]) for s in slices.values() if s.get("weight_checked", 0) > 0)
    total_c = sum(float(s["weight_checked"]) for s in slices.values() if s.get("weight_checked", 0) > 0)
    return {
        "sources": list(slices.keys()),
        "weight_present": round(total_p, 2),
        "weight_checked": round(total_c, 2),
        "share": round(total_p / total_c, 4) if total_c > 0 else None,
        "by_source": {
            name: {
                "share": s.get("share"),
                "present": s.get("present"),
                "missing": s.get("missing"),
                "unchecked": s.get("unchecked"),
            }
            for name, s in slices.items()
        },
    }


def _resolve_input(
    *,
    html: str | None,
    text: str | None,
    file: str | Path | None,
    url: str | None,
) -> ParsedPage:
    sources = sum(x is not None for x in (html, text, file))
    if sources != 1:
        raise InvalidArguments("pass exactly one input source: html, text, or file")
    if file is not None:
        path = Path(file)
        if not path.is_file():
            raise InvalidArguments(f"input file does not exist: {path}")
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() in {".html", ".htm", ".xhtml"}:
            return parse_content(html=raw, url=url)
        return parse_content(text=raw, url=url)
    return parse_content(html=html, text=text, url=url)


def _prepare_analysis(
    *,
    html: str | None,
    text: str | None,
    file: str | Path | None,
    url: str | None,
    selected_groups: list[str] | None,
    auto_only: bool,
    llm_fn: Any,
    competitors: Sequence[str] | None,
) -> tuple[ParsedPage, list[dict[str, Any]], dict[str, CheckOutcome], dict[str, list[dict[str, Any]]]]:
    page = _resolve_input(html=html, text=text, file=file, url=url)
    selected = factors(groups=selected_groups)
    if not selected:
        raise InvalidArguments("no GEO factor matches the requested groups")

    auto_results: dict[str, CheckOutcome] = {}
    for item in selected:
        if item["type"] in AUTO_TYPES:
            outcome = run_auto_check(item["key"], page)
            if outcome is not None:
                auto_results[item["key"]] = outcome

    llm_groups: dict[str, list[dict[str, Any]]] = {}
    if not auto_only and llm_fn is not None:
        has_comp = bool(competitors and any(c.strip() for c in competitors))
        for item in selected:
            if item["type"] in LLM_TYPES:
                if item.get("requires_competitors") and not has_comp:
                    continue
                llm_groups.setdefault(item["group_slug"], []).append(item)

    return page, selected, auto_results, llm_groups


def _finalize_report(
    page: ParsedPage,
    selected: list[dict[str, Any]],
    auto_results: dict[str, CheckOutcome],
    llm_verdicts: dict[str, tuple[bool, str]],
    warnings: list[str],
    *,
    has_competitors: bool,
    llm_used: bool,
    from_cache: bool = False,
    onpage_report: Mapping[str, Any] | None,
    comm_report: Mapping[str, Any] | None,
) -> dict[str, Any]:
    rows = _assemble_rows(
        selected,
        auto_results,
        llm_verdicts,
        has_competitors=has_competitors,
        llm_used=llm_used,
    )
    scored = score(rows, groups())
    onpage_slice = extract_onpage_geo(onpage_report) if onpage_report is not None else None
    comm_slice = extract_comm_trust(comm_report) if comm_report is not None else None
    combined = _combine_slices(scored["summary"], onpage_slice, comm_slice)

    report: dict[str, Any] = {
        "ok": len(warnings) == 0,
        "url": page.url,
        "mode": "hybrid" if llm_used else "auto_only",
        "from_cache": from_cache,
        "word_count": page.word_count,
        "factors": rows,
        **scored,
        "combined_summary": combined,
    }
    if onpage_slice is not None:
        report["onpage_geo"] = onpage_slice
    if comm_slice is not None:
        report["comm_trust"] = comm_slice
    if warnings:
        report["warnings"] = warnings
    return report


def _decode_cached_verdicts(cached: dict[str, Any] | None) -> dict[str, tuple[bool, str]] | None:
    if cached is None or not isinstance(cached.get("verdicts"), dict):
        return None
    out: dict[str, tuple[bool, str]] = {}
    for key, pair in cached["verdicts"].items():
        if isinstance(key, str) and isinstance(pair, list) and len(pair) == 2:
            out[key] = (bool(pair[0]), str(pair[1]))
    return out


def analyze(
    *,
    html: str | None = None,
    text: str | None = None,
    file: str | Path | None = None,
    url: str | None = None,
    groups: list[str] | None = None,
    auto_only: bool | None = None,
    llm_fn: LLMFn | None = None,
    competitors: Sequence[str] | None = None,
    onpage_report: Mapping[str, Any] | None = None,
    comm_report: Mapping[str, Any] | None = None,
    prompts_dir: Path | None = None,
    cache: ResponseCache | None = None,
    cache_ttl: float = DEFAULT_TTL_SECONDS,
    force: bool = False,
) -> dict[str, Any]:
    """Analyze a page for GEO factors (deterministic `auto` + optional injected LLM + optional neighbor bundles)."""
    effective_auto_only = (llm_fn is None) if auto_only is None else auto_only
    page, selected, auto_results, llm_groups = _prepare_analysis(
        html=html,
        text=text,
        file=file,
        url=url,
        selected_groups=groups,
        auto_only=effective_auto_only,
        llm_fn=llm_fn,
        competitors=competitors,
    )

    llm_verdicts: dict[str, tuple[bool, str]] = {}
    warnings: list[str] = []
    llm_used = bool(llm_groups) and llm_fn is not None
    cache_hits = 0

    if llm_used and llm_fn is not None:
        active_cache = cache if cache is not None else (ResponseCache() if cache_ttl > 0 else None)
        for group_slug, g_factors in llm_groups.items():
            messages = _build_group_messages(
                group_slug,
                g_factors,
                auto_results,
                page,
                competitors=competitors,
                prompts_dir=prompts_dir,
            )
            ck = make_cache_key(group_slug=group_slug, messages=messages)
            if active_cache is not None and not force and cache_ttl > 0:
                cached_verdicts = _decode_cached_verdicts(active_cache.get(ck, ttl_seconds=cache_ttl))
                if cached_verdicts is not None:
                    llm_verdicts.update(cached_verdicts)
                    cache_hits += 1
                    continue
            try:
                response = llm_fn(messages)
                parsed = _parse_llm_verdicts(response.content)
                llm_verdicts.update(parsed)
                if active_cache is not None and cache_ttl > 0:
                    active_cache.put(
                        ck,
                        group_slug=group_slug,
                        url=page.url or "",
                        payload={"verdicts": {k: [v[0], v[1]] for k, v in parsed.items()}},
                    )
            except Exception as exc:
                warnings.append(f"LLM evaluation failed for group '{group_slug}': {exc}")

    return _finalize_report(
        page,
        selected,
        auto_results,
        llm_verdicts,
        warnings,
        has_competitors=bool(competitors and any(c.strip() for c in competitors)),
        llm_used=llm_used,
        from_cache=llm_used and cache_hits == len(llm_groups),
        onpage_report=onpage_report,
        comm_report=comm_report,
    )


async def analyze_async(
    *,
    html: str | None = None,
    text: str | None = None,
    file: str | Path | None = None,
    url: str | None = None,
    groups: list[str] | None = None,
    auto_only: bool | None = None,
    llm_fn: AsyncLLMFn | None = None,
    competitors: Sequence[str] | None = None,
    onpage_report: Mapping[str, Any] | None = None,
    comm_report: Mapping[str, Any] | None = None,
    prompts_dir: Path | None = None,
    cache: ResponseCache | None = None,
    cache_ttl: float = DEFAULT_TTL_SECONDS,
    force: bool = False,
) -> dict[str, Any]:
    """Async variant of `analyze` for FastAPI / Windmill / concurrent SaaS workers."""
    effective_auto_only = (llm_fn is None) if auto_only is None else auto_only
    page, selected, auto_results, llm_groups = _prepare_analysis(
        html=html,
        text=text,
        file=file,
        url=url,
        selected_groups=groups,
        auto_only=effective_auto_only,
        llm_fn=llm_fn,
        competitors=competitors,
    )

    llm_verdicts: dict[str, tuple[bool, str]] = {}
    warnings: list[str] = []
    llm_used = bool(llm_groups) and llm_fn is not None
    cache_hits = 0

    if llm_used and llm_fn is not None:
        active_cache = cache if cache is not None else (ResponseCache() if cache_ttl > 0 else None)
        for group_slug, g_factors in llm_groups.items():
            messages = _build_group_messages(
                group_slug,
                g_factors,
                auto_results,
                page,
                competitors=competitors,
                prompts_dir=prompts_dir,
            )
            ck = make_cache_key(group_slug=group_slug, messages=messages)
            if active_cache is not None and not force and cache_ttl > 0:
                cached_verdicts = _decode_cached_verdicts(active_cache.get(ck, ttl_seconds=cache_ttl))
                if cached_verdicts is not None:
                    llm_verdicts.update(cached_verdicts)
                    cache_hits += 1
                    continue
            try:
                response = await llm_fn(messages)
                parsed = _parse_llm_verdicts(response.content)
                llm_verdicts.update(parsed)
                if active_cache is not None and cache_ttl > 0:
                    active_cache.put(
                        ck,
                        group_slug=group_slug,
                        url=page.url or "",
                        payload={"verdicts": {k: [v[0], v[1]] for k, v in parsed.items()}},
                    )
            except Exception as exc:
                warnings.append(f"LLM evaluation failed for group '{group_slug}': {exc}")

    return _finalize_report(
        page,
        selected,
        auto_results,
        llm_verdicts,
        warnings,
        has_competitors=bool(competitors and any(c.strip() for c in competitors)),
        llm_used=llm_used,
        from_cache=llm_used and cache_hits == len(llm_groups),
        onpage_report=onpage_report,
        comm_report=comm_report,
    )
