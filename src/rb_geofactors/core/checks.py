"""Deterministic mechanical checks for `auto` and `auto+llm` GEO factors (zero network, zero LLM)."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from .parser import ParsedPage

__all__ = ["CheckOutcome", "run_auto_check"]

_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+")

_CONTEXT_REF_RE = re.compile(
    r"\b(как\s+(мы\s+)?говорили\s+выше|в\s+предыдущем\s+(разделе|абзаце|пункте)|"
    r"как\s+упоминалось\s+(выше|ранее)|см\.\s*выше|о\s+ч[её]м\s+мы\s+писали\s+выше|"
    r"as\s+mentioned\s+above|in\s+the\s+previous\s+section)\b",
    re.I,
)

_TLDR_RE = re.compile(
    r"\b(tl;dr|tldr|коротко|краткий\s+ответ|короткий\s+ответ|главное\s+за|"
    r"главный\s+вывод|резюме|суть\s+в\s+двух\s+словах|key\s+takeaways?|summary)\b",
    re.I,
)

_QUESTION_START_RE = re.compile(
    r"^(как|что\s+такое|что\s+значит|почему|зачем|сколько|когда|где|какой|какие|можно\s+ли|нужно\s+ли|"
    r"чем\s+отличается|стоит\s+ли|how|what|why|when|where|which|can|should|is\s+it)\b",
    re.I,
)

_DANGLING_START_RE = re.compile(
    r"^(он|она|оно|они|этот\s+сервис|эта\s+платформа|данная\s+платформа|данный\s+сервис|"
    r"данное\s+решение|это\s+решение|it|they|this\s+platform|this\s+service|this\s+tool)\b",
    re.I,
)

_GEO_REGION_RE = re.compile(
    r"\b(москв\w*|санкт-петербург\w*|спб|росси\w*|рф|казан\w*|новосибирск\w*|екатеринбург\w*|"
    r"краснодар\w*|беларус\w*|казахстан\w*|руб\.?|₽|usd|\$|eur|€|г\.\s*[А-ЯЁ][а-яё]+|"
    r"ул\.\s*[А-ЯЁ][а-яё]+)\b",
    re.I,
)

_STAT_UNIT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(%|процент\w*|руб\.?|₽|\$|€|млн|тыс\.?|млрд|раз[а]?|x\b|мс|ms|сек|мин|час\w*|дн\w*|лет|год\w*)",
    re.I,
)

_UNVERIFIED_CLAIM_RE = re.compile(
    r"\b(уч[её]ные\s+доказали|по\s+данным\s+исследований|как\s+показывают\s+исследования|"
    r"эксперты\s+считают|многие\s+эксперты\s+утверждают|доказано,\s+что|"
    r"studies\s+show|experts\s+say|research\s+proves)\b",
    re.I,
)

_AUTHOR_TEXT_RE = re.compile(
    r"\b(автор|редактор|эксперт|проверил[а]?|рецензент|написал[а]?|подготовил[а]?|author|written\s+by|reviewed\s+by)\s*[:—-]",
    re.I,
)

_BIO_ROLE_RE = re.compile(
    r"\b(руководител\w*|директор\w*|основател\w*|специалист\w*|инженер\w*|архитектор\w*|"
    r"врач\w*|юрист\w*|адвокат\w*|аналитик\w*|маркетолог\w*|seo|cto|ceo|lead|senior|"
    r"опыт\s+\d+|стаж\s+\d+|кандидат\s+наук|к\.м\.н\.|к\.э\.н\.)\b",
    re.I,
)

_AUTHOR_PROFILE_DOMAINS = (
    "t.me",
    "telegram.me",
    "linkedin.com",
    "habr.com",
    "vc.ru",
    "github.com",
    "vk.com",
    "youtube.com",
    "orcid.org",
    "scholar.google",
    "x.com",
    "twitter.com",
    "tenchat.ru",
)

_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.20\d{2}|"
    r"\d{1,2}\s+(?:январ[яь]|феврал[яь]|март[а]?|апрел[яь]|ма[яй]|июн[яь]|июл[яь]|"
    r"август[а]?|сентябр[яь]|октябр[яь]|ноябр[яь]|декабр[яь])\s+20\d{2})\b",
    re.I,
)

_UPDATE_RE = re.compile(
    r"\b(обновлен[оа]?|актуально\s+на|последнее\s+обновление|дата\s+обновления|updated|last\s+modified)\b",
    re.I,
)

_DISCLAIMER_RE = re.compile(
    r"\b(дисклеймер|не\s+является\s+(индивидуальной|медицинской|юридической|публичной)|"
    r"источники\s+данных|фактчекинг|проверено\s+редакцией|disclaimer|fact[- ]check)\b",
    re.I,
)

_STEP_RE = re.compile(r"\b(шаг\s*\d+|этап\s*\d+|чек-?лист|алгоритм|пошагов\w+|step\s*\d+|checklist)\b", re.I)

_YEAR_RE = re.compile(r"\b(20[12]\d)\b")


@dataclass(slots=True)
class CheckOutcome:
    present: bool
    detail: str
    metrics: dict[str, Any] | None = None


def _words(text: str) -> int:
    return len(_WORD_RE.findall(text))


def _iter_jsonld_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in nodes:
        out.append(node)
        graph = node.get("@graph")
        if isinstance(graph, list):
            out.extend(item for item in graph if isinstance(item, dict))
    return out


def _check_answer_units(page: ParsedPage) -> CheckOutcome:
    good = [p for p in page.paragraphs if 30 <= _words(p) <= 130]
    total = len(page.paragraphs)
    ok = len(good) >= 3 and total > 0 and (len(good) / total) >= 0.4
    return CheckOutcome(
        present=ok,
        detail=f"{len(good)}/{total} абзацев в диапазоне 30–130 слов",
        metrics={"good_paragraphs": len(good), "total_paragraphs": total},
    )


def _check_liftability(page: ParsedPage) -> CheckOutcome:
    refs = _CONTEXT_REF_RE.findall(page.text)
    ok = len(refs) == 0 and len(page.paragraphs) >= 2
    detail = "контекстных отсылок («как выше») не найдено" if not refs else f"найдено {len(refs)} контекстных отсылок"
    return CheckOutcome(present=ok, detail=detail, metrics={"context_refs": len(refs)})


def _check_direct_answer(page: ParsedPage) -> CheckOutcome:
    head_text = " ".join([*page.h2[:2], *page.paragraphs[:3]])
    has_marker = bool(_TLDR_RE.search(head_text))
    lead_ok = bool(page.paragraphs) and 20 <= _words(page.paragraphs[0]) <= 95
    ok = has_marker or lead_ok
    detail = "найден блок выжимки/TL;DR" if has_marker else (
        f"первый абзац {_words(page.paragraphs[0])} слов" if page.paragraphs else "нет вводных абзацев"
    )
    return CheckOutcome(present=ok, detail=detail, metrics={"has_tldr_marker": has_marker})


def _check_question_headings(page: ParsedPage) -> CheckOutcome:
    headings = [*page.h2, *page.h3]
    q_headings = [h for h in headings if "?" in h or _QUESTION_START_RE.search(h)]
    ok = len(q_headings) >= 2
    return CheckOutcome(
        present=ok,
        detail=f"{len(q_headings)}/{len(headings)} подзаголовков H2/H3 в формате вопроса",
        metrics={"question_headings": len(q_headings), "total_headings": len(headings)},
    )


def _check_structured_lists(page: ParsedPage) -> CheckOutcome:
    meaningful = [lst for lst in page.list_items if len(lst) >= 3]
    ok = len(meaningful) >= 1
    return CheckOutcome(
        present=ok,
        detail=f"найдено списков (≥3 пункта): {len(meaningful)}",
        metrics={"lists_count": len(meaningful)},
    )


def _check_comparison_tables(page: ParsedPage) -> CheckOutcome:
    meaningful = [rows for rows in page.table_rows if rows >= 2]
    ok = len(meaningful) >= 1
    return CheckOutcome(
        present=ok,
        detail=f"найдено таблиц (≥2 строки): {len(meaningful)}, заголовков <th>: {page.table_headers}",
        metrics={"tables_count": len(meaningful), "th_count": page.table_headers},
    )


def _check_faq(page: ParsedPage) -> CheckOutcome:
    has_faq_schema = any(
        str(n.get("@type", "")).lower() == "faqpage"
        or (isinstance(n.get("@type"), list) and any(str(t).lower() == "faqpage" for t in n["@type"]))
        for n in _iter_jsonld_nodes(page.json_ld)
    )
    has_faq_heading = any(
        re.search(r"\b(faq|частые\s+вопросы|вопросы\s+и\s+ответы)\b", h, re.I) for h in [*page.h2, *page.h3]
    )
    details_ok = [d for d in page.details_blocks if 20 <= _words(d[1]) <= 180]
    ok = has_faq_schema or len(details_ok) >= 2 or (has_faq_heading and len(page.h3) >= 2)
    return CheckOutcome(
        present=ok,
        detail=(
            f"FAQPage={has_faq_schema}, <details>={len(page.details_blocks)} "
            f"(оптим. длины: {len(details_ok)}), заголовок FAQ={has_faq_heading}"
        ),
        metrics={"faq_schema": has_faq_schema, "details_count": len(page.details_blocks)},
    )


def _check_chunk_length(page: ParsedPage) -> CheckOutcome:
    lengths = [_words(p) for p in page.paragraphs if _words(p) >= 5]
    if not lengths:
        return CheckOutcome(present=False, detail="нет текстовых абзацев для оценки", metrics={"paragraphs": 0})
    too_long = [n for n in lengths if n > 140]
    avg = round(sum(lengths) / len(lengths), 1)
    ok = (len(too_long) / len(lengths)) <= 0.15 and 15 <= avg <= 100
    return CheckOutcome(
        present=ok,
        detail=f"средняя длина абзаца {avg} слов, абзацев >140 слов: {len(too_long)}/{len(lengths)}",
        metrics={"avg_words": avg, "too_long": len(too_long), "total": len(lengths)},
    )


def _check_explicit_entities(page: ParsedPage) -> CheckOutcome:
    paras = [p for p in page.paragraphs if _words(p) >= 8]
    if not paras:
        return CheckOutcome(present=False, detail="нет абзацев для проверки", metrics={"dangling": 0})
    dangling = [p for p in paras if _DANGLING_START_RE.search(p)]
    ratio = len(dangling) / len(paras)
    ok = ratio <= 0.15
    return CheckOutcome(
        present=ok,
        detail=f"абзацев с висячим местоимением/указателем в начале: {len(dangling)}/{len(paras)}",
        metrics={"dangling_starts": len(dangling), "total_paragraphs": len(paras)},
    )


def _check_brand_binding(page: ParsedPage) -> CheckOutcome:
    org_names: list[str] = []
    for node in _iter_jsonld_nodes(page.json_ld):
        t = str(node.get("@type", "")).lower()
        if any(k in t for k in ("organization", "localbusiness", "brand")) and isinstance(node.get("name"), str):
            org_names.append(node["name"].strip())
    domain_root = page.domain.split(".")[0] if page.domain else ""
    found = any(name.lower() in page.text.lower() for name in org_names if len(name) >= 3) or (
        bool(domain_root) and len(domain_root) >= 3 and domain_root in page.text.lower()
    )
    detail = (
        f"бренд/организация упомянуты в тексте (JSON-LD: {org_names or 'нет'})"
        if found
        else "явное упоминание бренда из домена/JSON-LD в тексте не подтверждено"
    )
    return CheckOutcome(present=found, detail=detail, metrics={"org_names": org_names})


def _check_regional_clarity(page: ParsedPage) -> CheckOutcome:
    matches = _GEO_REGION_RE.findall(page.text)
    ok = len(matches) >= 1
    return CheckOutcome(
        present=ok,
        detail=f"найдено гео/региональных маркеров: {len(matches)}",
        metrics={"geo_markers": len(matches)},
    )


def _check_concrete_statistics(page: ParsedPage) -> CheckOutcome:
    matches = _STAT_UNIT_RE.findall(page.text)
    ok = len(matches) >= 3
    return CheckOutcome(
        present=ok,
        detail=f"найдено числовых показателей с единицами измерения: {len(matches)} (порог ≥ 3)",
        metrics={"stats_count": len(matches)},
    )


def _check_primary_sources(page: ParsedPage) -> CheckOutcome:
    own = page.domain
    external: list[str] = []
    for link in page.links:
        if not link.href.startswith(("http://", "https://")):
            continue
        host = urlparse(link.href).netloc.lower().removeprefix("www.")
        if host and host != own:
            external.append(host)
    unique_hosts = sorted(set(external))
    ok = len(unique_hosts) >= 2
    return CheckOutcome(
        present=ok,
        detail=f"внешних доменов-источников в тексте: {len(unique_hosts)}",
        metrics={"external_domains": unique_hosts[:10], "count": len(unique_hosts)},
    )


def _check_expert_quotations(page: ParsedPage) -> CheckOutcome:
    quotes = len(page.blockquotes)
    ok = quotes >= 1
    return CheckOutcome(
        present=ok,
        detail=f"найдено блоков <blockquote>: {quotes}",
        metrics={"blockquotes": quotes},
    )


def _check_no_unverified_claims(page: ParsedPage) -> CheckOutcome:
    hits = _UNVERIFIED_CLAIM_RE.findall(page.text)
    ok = len(hits) == 0
    detail = "голословных штампов («по данным исследований» без источника) не найдено" if ok else (
        f"найдено {len(hits)} потенциально голословных отсылок"
    )
    return CheckOutcome(present=ok, detail=detail, metrics={"unverified_hits": len(hits)})


def _check_visual_data_mirror(page: ParsedPage) -> CheckOutcome:
    if not page.images:
        return CheckOutcome(present=True, detail="контентных изображений нет (текстовая страница)", metrics={"images": 0})
    described = [img for img in page.images if img.has_figcaption or _words(img.alt) >= 4]
    ratio = len(described) / len(page.images)
    ok = ratio >= 0.5 or len(page.figcaptions) >= 1
    return CheckOutcome(
        present=ok,
        detail=f"изображений с <figcaption> или информативным alt: {len(described)}/{len(page.images)}",
        metrics={"described": len(described), "total_images": len(page.images), "figcaptions": len(page.figcaptions)},
    )


def _check_author_identified(page: ParsedPage) -> CheckOutcome:
    ld_author = any(
        bool(n.get("author")) or str(n.get("@type", "")).lower() == "person"
        for n in _iter_jsonld_nodes(page.json_ld)
    )
    html_author = bool(page.author_blocks) or bool(_AUTHOR_TEXT_RE.search(page.text))
    ok = ld_author or html_author
    return CheckOutcome(
        present=ok,
        detail=f"JSON-LD author={ld_author}, HTML/текст автора={html_author}",
        metrics={"jsonld_author": ld_author, "html_author": html_author},
    )


def _check_author_bio(page: ParsedPage) -> CheckOutcome:
    author_text = " ".join(page.author_blocks)
    has_bio = bool(author_text) and _words(author_text) >= 10 and bool(_BIO_ROLE_RE.search(author_text))
    if not has_bio and _AUTHOR_TEXT_RE.search(page.text) and _BIO_ROLE_RE.search(page.text):
        has_bio = True
    return CheckOutcome(
        present=has_bio,
        detail="найдены признаки должности/квалификации автора" if has_bio else "развёрнутая биография/должность автора не найдена",
        metrics={"author_blocks": len(page.author_blocks)},
    )


def _check_author_external_links(page: ParsedPage) -> CheckOutcome:
    same_as_links: list[str] = []
    for node in _iter_jsonld_nodes(page.json_ld):
        t = str(node.get("@type", "")).lower()
        author = node.get("author")
        candidates = [node] if t == "person" else ([author] if isinstance(author, dict) else [])
        for person in candidates:
            sa = person.get("sameAs")
            if isinstance(sa, str):
                same_as_links.append(sa)
            elif isinstance(sa, list):
                same_as_links.extend(str(x) for x in sa if x)

    html_author_links = [
        lnk.href
        for lnk in page.links
        if lnk.in_author_block
        and any(dom in lnk.href.lower() for dom in _AUTHOR_PROFILE_DOMAINS)
    ]
    all_links = sorted(set(same_as_links + html_author_links))
    ok = len(all_links) >= 1
    return CheckOutcome(
        present=ok,
        detail=f"найдено внешних ссылок профиля автора: {len(all_links)}",
        metrics={"author_links": all_links[:5]},
    )


def _check_visible_publish_date(page: ParsedPage) -> CheckOutcome:
    has_time = any(bool(dt_val or txt) for dt_val, txt in page.time_tags)
    has_text_date = bool(_DATE_RE.search(page.text[:1500]))
    ok = has_time or has_text_date
    return CheckOutcome(
        present=ok,
        detail=f"<time> тегов: {len(page.time_tags)}, дата в начале текста: {has_text_date}",
        metrics={"time_tags": len(page.time_tags), "text_date": has_text_date},
    )


def _check_visible_update_date(page: ParsedPage) -> CheckOutcome:
    has_ld_mod = any(bool(n.get("dateModified")) for n in _iter_jsonld_nodes(page.json_ld))
    has_text_upd = bool(_UPDATE_RE.search(page.text))
    ok = has_ld_mod or has_text_upd
    return CheckOutcome(
        present=ok,
        detail=f"маркер обновления в тексте={has_text_upd}, dateModified в JSON-LD={has_ld_mod}",
        metrics={"text_update": has_text_upd, "jsonld_date_modified": has_ld_mod},
    )


def _check_temporal_freshness(page: ParsedPage) -> CheckOutcome:
    years = [int(y) for y in _YEAR_RE.findall(page.text)]
    if not years:
        return CheckOutcome(present=False, detail="в тексте нет привязки к годам", metrics={"years": []})
    latest = max(years)
    current_year = dt.date.today().year
    ok = latest >= current_year - 1
    return CheckOutcome(
        present=ok,
        detail=f"самый свежий год в тексте: {latest} (текущий: {current_year})",
        metrics={"latest_year": latest, "current_year": current_year},
    )


def _check_editorial_transparency(page: ParsedPage) -> CheckOutcome:
    found = bool(_DISCLAIMER_RE.search(page.text))
    return CheckOutcome(
        present=found,
        detail="найден дисклеймер/блок о проверке фактов" if found else "дисклеймер/источники проверки не найдены",
    )


def _check_actionable_steps(page: ParsedPage) -> CheckOutcome:
    has_step_marker = bool(_STEP_RE.search(page.text))
    has_list = any(len(lst) >= 3 for lst in page.list_items)
    ok = has_step_marker and has_list
    return CheckOutcome(
        present=ok,
        detail=f"маркеры шагов/чек-листа={has_step_marker}, списки ≥3 пунктов={has_list}",
    )


_REGISTRY: dict[str, Callable[[ParsedPage], CheckOutcome]] = {
    "answer_units_structure": _check_answer_units,
    "paragraph_liftability": _check_liftability,
    "direct_answer_block": _check_direct_answer,
    "question_headings": _check_question_headings,
    "structured_lists": _check_structured_lists,
    "comparison_tables": _check_comparison_tables,
    "faq_self_contained": _check_faq,
    "chunk_paragraph_length": _check_chunk_length,
    "explicit_entities": _check_explicit_entities,
    "brand_product_binding": _check_brand_binding,
    "regional_entity_clarity": _check_regional_clarity,
    "concrete_statistics": _check_concrete_statistics,
    "primary_source_citations": _check_primary_sources,
    "expert_quotations": _check_expert_quotations,
    "no_unverified_claims": _check_no_unverified_claims,
    "visual_data_text_mirror": _check_visual_data_mirror,
    "author_identified": _check_author_identified,
    "author_credentials_bio": _check_author_bio,
    "author_external_links": _check_author_external_links,
    "visible_publish_date": _check_visible_publish_date,
    "visible_update_date": _check_visible_update_date,
    "temporal_freshness": _check_temporal_freshness,
    "editorial_transparency": _check_editorial_transparency,
    "actionable_checklists_steps": _check_actionable_steps,
}


def run_auto_check(key: str, page: ParsedPage) -> CheckOutcome | None:
    """Run the deterministic check for `key`, or return `None` for pure-LLM factors."""
    fn = _REGISTRY.get(key)
    return fn(page) if fn is not None else None
