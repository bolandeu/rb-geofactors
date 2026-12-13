"""Comprehensive tests for rb-geofactors: catalog, parser, deterministic checks, prompts, LLM, bundles, and CLI."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import rb_geofactors as gf
from rb_geofactors.core.errors import InvalidArguments
from rb_geofactors.core.llm import LLMResponse, Message, extract_json
from tests.test_cli import invoke, invoke_json

RICH_HTML = """<!doctype html>
<html lang="ru">
<head>
  <title>GEO-оптимизация сайта в 2026 году — практический гайд</title>
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Organization",
        "name": "AcmeLab",
        "url": "https://acmelab.ru"
      },
      {
        "@type": "Article",
        "headline": "GEO-оптимизация сайта",
        "dateModified": "2026-11-10",
        "author": {
          "@type": "Person",
          "name": "Иван Петров",
          "sameAs": ["https://habr.com/ru/users/ivanpetrov/", "https://t.me/ivanpetrov"]
        }
      },
      {
        "@type": "FAQPage",
        "mainEntity": []
      }
    ]
  }
  </script>
</head>
<body>
  <main>
    <h1>Как подготовить сайт к GEO-оптимизации в 2026 году</h1>
    <time datetime="2026-10-01">1 октября 2026</time>
    <p>Короткий ответ: GEO-оптимизация помогает сайтам в Москве и РФ попадать в ответы ChatGPT, Perplexity и Яндекс Нейро. По данным замеров AcmeLab, структурированные блоки и статистика повышают цитируемость на 38% за 90 дней.</p>

    <h2>Что такое GEO-оптимизация и зачем она нужна?</h2>
    <p>AcmeLab анализирует более 1200 страниц ежемесячно и фиксирует, что генеративные поисковики выбирают автономные абзацы с конкретными фактами, ценами в рублях (от 15000 руб.) и проверяемыми источниками. Обновлено: 10.11.2026.</p>

    <h2>Как внедрить GEO пошагово?</h2>
    <p>Шаг 1 и практический чек-лист внедрения включает аудит структуры, таблиц и доказательной базы. Ниже приведены основные этапы работы для команды маркетинга и SEO-специалистов.</p>
    <ol>
      <li>Проверьте доступность страницы для AI-ботов и наличие llms.txt.</li>
      <li>Перепишите ключевые разделы в формате Answer Units с главным тезисом в начале.</li>
      <li>Добавьте таблицу сравнения, конкретные цифры и ссылки на первоисточники.</li>
    </ol>

    <table>
      <thead><tr><th>Параметр</th><th>SEO</th><th>GEO</th></tr></thead>
      <tbody>
        <tr><td>Цель</td><td>Топ-10</td><td>Цитирование в ИИ</td></tr>
        <tr><td>Единица</td><td>Страница</td><td>Абзац / Answer Unit</td></tr>
      </tbody>
    </table>

    <blockquote>
      «Статьи с реальными кейсами и собственными замерами цитируются в 2.5 раза чаще обзорных текстов» — Иван Петров, руководитель SEO в AcmeLab.
    </blockquote>

    <figure>
      <img src="/chart.png" alt="Рост цитируемости сайта AcmeLab в ответах ChatGPT за 6 месяцев на 38%">
      <figcaption>График: рост переходов из ИИ-поиска на 38% после внедрения таблиц и статистики.</figcaption>
    </figure>

    <p>Источники: <a href="https://arxiv.org/abs/2311.09735">Princeton GEO (2024)</a> и <a href="https://ahrefs.com/blog/ai-search/">Ahrefs (2025)</a>. Дисклеймер: приведённые метрики основаны на внутренних замерах редакции и проверяются ежеквартально.</p>

    <h2>Частые вопросы (FAQ)</h2>
    <details>
      <summary>Сколько времени занимает выход в ответы нейросетей?</summary>
      <p>Первые упоминания в Perplexity и ChatGPT Search появляются через 2–4 недели после обновления структуры страницы, добавления конкретной статистики, таблиц сравнения и проверяемого блока автора с внешними профилями. Полный эффект закрепляется за 2–3 месяца.</p>
    </details>
    <details>
      <summary>Нужно ли отказываться от классического SEO ради GEO?</summary>
      <p>Нет, GEO строится поверх технического SEO: стабильные URL, быстрая загрузка и валидная микроразметка остаются базой, к которой добавляются самодостаточные абзацы, явные сущности и доказательные факты для генеративных движков.</p>
    </details>

    <div class="author-box">
      Автор: Иван Петров, руководитель SEO-направления AcmeLab, опыт 9 лет в поисковом маркетинге.
      <a href="https://habr.com/ru/users/ivanpetrov/">Профиль на Хабре</a>
    </div>
  </main>
</body>
</html>
"""

WEAK_TEXT = """# Услуги

Как мы говорили выше, он очень хороший и лучший на рынке. По данным исследований, этот сервис помогает всем.
В предыдущем разделе мы уже писали об этом. Учёные доказали, что данная платформа работает быстро и выгодно.
"""


# --- catalog & self-documentation --------------------------------------------


def test_catalog_is_complete_and_self_documenting() -> None:
    cat = gf.catalog()
    assert cat["schema_version"] == 1
    assert len(cat["groups"]) == 5
    assert len(cat["factors"]) == 36
    required_fields = {"key", "name", "group", "group_slug", "type", "weight", "description", "why", "how_to_fix", "evidence"}
    for item in cat["factors"]:
        assert required_fields.issubset(item.keys())
        assert item["type"] in {"auto", "auto+llm", "llm"}
        assert 1 <= item["weight"] <= 5
        assert len(item["description"]) > 15
        assert len(item["why"]) > 15
        assert len(item["how_to_fix"]) > 15

    assert gf.factor("answer_units_structure")["weight"] == 5
    with pytest.raises(KeyError):
        gf.factor("does_not_exist")

    only_auto = gf.factors(types=["auto"])
    assert only_auto and all(f["type"] == "auto" for f in only_auto)

    by_slug = gf.factors(groups=["i-chanking-i-rag-izvlekaemost"])
    assert len(by_slug) == 9
    assert gf.slug("I. Чанкинг и RAG-извлекаемость") == "i-chanking-i-rag-izvlekaemost"
    assert gf.slug("unknown-slug") == "unknown-slug"

    with pytest.raises(InvalidArguments):
        gf.catalog(groups=["nonexistent-group"])

    md = gf.catalog_markdown(groups=["i-chanking-i-rag-izvlekaemost"])
    assert "# Каталог GEO-факторов" in md
    assert "`answer_units_structure`" in md
    assert "**Зачем для GEO:**" in md
    assert "**Как исправить:**" in md


# --- parser & deterministic checks -------------------------------------------


def test_parse_html_and_text_extract_structure() -> None:
    page = gf.parse_html(RICH_HTML, url="https://www.acmelab.ru/geo")
    assert page.domain == "acmelab.ru"
    assert page.title.startswith("GEO-оптимизация")
    assert len(page.h1) == 1
    assert len(page.h2) == 3
    assert len(page.list_items) == 1
    assert page.table_rows == [3]
    assert page.table_headers == 3
    assert len(page.blockquotes) == 1
    assert len(page.details_blocks) == 2
    assert len(page.figcaptions) == 1
    assert len(page.json_ld) == 1
    assert len(page.author_blocks) >= 1
    assert page.word_count > 100

    md_page = gf.parse_text(
        "# Заголовок\n\n## Как работает?\n\n### Подвопрос\n\n> Цитата эксперта\n\n- Пункт 1\n- Пункт 2\n- Пункт 3\n\nСм. https://example.org/doc",
        url="https://site.ru/a",
    )
    assert md_page.h1 == ["Заголовок"]
    assert md_page.h2 == ["Как работает?"]
    assert md_page.h3 == ["Подвопрос"]
    assert md_page.blockquotes == ["Цитата эксперта"]
    assert len(md_page.list_items) == 1
    assert md_page.links[0].href == "https://example.org/doc"

    with pytest.raises(ValueError):
        gf.parse_content()


def test_analyze_auto_only_rich_vs_weak() -> None:
    rich_report = gf.analyze(html=RICH_HTML, url="https://acmelab.ru/geo")
    assert rich_report["ok"] is True
    assert rich_report["mode"] == "auto_only"
    assert rich_report["summary"]["share"] is not None
    assert rich_report["summary"]["share"] > 0.85
    assert rich_report["summary"]["unchecked"] > 0  # pure LLM factors stay unchecked

    by_key = {row["key"]: row for row in rich_report["factors"]}
    assert by_key["question_headings"]["status"] == gf.PRESENT
    assert by_key["structured_lists"]["status"] == gf.PRESENT
    assert by_key["comparison_tables"]["status"] == gf.PRESENT
    assert by_key["faq_self_contained"]["status"] == gf.PRESENT
    assert by_key["concrete_statistics"]["status"] == gf.PRESENT
    assert by_key["primary_source_citations"]["status"] == gf.PRESENT
    assert by_key["author_external_links"]["status"] == gf.PRESENT
    assert by_key["visible_publish_date"]["status"] == gf.PRESENT
    assert by_key["visible_update_date"]["status"] == gf.PRESENT
    assert by_key["unique_facts_vs_competitors"]["status"] == gf.UNCHECKED

    weak_report = gf.analyze(text=WEAK_TEXT)
    weak_by_key = {row["key"]: row for row in weak_report["factors"]}
    assert weak_by_key["paragraph_liftability"]["status"] == gf.MISSING
    assert weak_by_key["no_unverified_claims"]["status"] == gf.MISSING
    assert weak_by_key["concrete_statistics"]["status"] == gf.MISSING
    assert weak_report["summary"]["share"] < 0.35
    assert weak_report["recommendations"]
    assert weak_report["recommendations"][0]["how_to_fix"]


# --- prompts & LLM integration (sync + async) --------------------------------


def test_prompts_and_extract_json(tmp_path: Path) -> None:
    names = gf.list_prompts()
    assert "system.md" in names
    assert "i-chanking-i-rag-izvlekaemost.md" in names

    custom = tmp_path / "system.md"
    custom.write_text("Custom system prompt {{url}}", encoding="utf-8")
    p, content = gf.prompt_for("system", prompts_dir=tmp_path)
    assert p == custom
    assert gf.render_prompt(content, {"url": "https://a.ru"}) == "Custom system prompt https://a.ru"
    assert len(gf.fingerprint([p])) == 16

    with pytest.raises(InvalidArguments):
        gf.prompt_path("no_such_prompt")

    assert extract_json('```json\n{"factors": []}\n```') == {"factors": []}
    assert extract_json('Prefix text {"factors": [{"key": "a"}]} trailing') == {"factors": [{"key": "a"}]}
    with pytest.raises(ValueError):
        extract_json("")
    with pytest.raises(ValueError):
        extract_json("no braces here")
    with pytest.raises(ValueError):
        extract_json("[1, 2, 3]")


def _fake_llm(messages: list[Message]) -> LLMResponse:
    user_msg = messages[-1]["content"]
    keys = []
    for line in user_msg.splitlines():
        if line.startswith("- ") and ":" in line:
            key = line[2:].split(":", 1)[0].strip()
            if key and not key.startswith("present="):
                keys.append(key)
    payload = {"factors": [{"key": k, "present": True, "detail": f"LLM confirmed {k}"} for k in keys]}
    return LLMResponse(content=json.dumps(payload, ensure_ascii=False), model="fake-llm")


def test_analyze_with_injected_llm_and_competitors() -> None:
    report = gf.analyze(
        html=RICH_HTML,
        url="https://acmelab.ru/geo",
        llm_fn=_fake_llm,
        competitors=["Текст конкурента без уникальных замеров."],
    )
    assert report["ok"] is True
    assert report["mode"] == "hybrid"
    assert report["summary"]["unchecked"] == 0
    by_key = {row["key"]: row for row in report["factors"]}
    assert by_key["bluf_first_sentence"]["source"] == "llm"
    assert by_key["bluf_first_sentence"]["status"] == gf.PRESENT
    assert by_key["answer_units_structure"]["source"] == "auto+llm"
    assert by_key["unique_facts_vs_competitors"]["status"] == gf.PRESENT


def test_analyze_async_and_llm_failure_graceful() -> None:
    async def failing_llm(messages: list[Message]) -> LLMResponse:
        raise RuntimeError("gateway timeout")

    report = asyncio.run(
        gf.analyze_async(
            html=RICH_HTML,
            groups=["i-chanking-i-rag-izvlekaemost"],
            llm_fn=failing_llm,
        )
    )
    assert report["ok"] is False
    assert "warnings" in report
    assert "gateway timeout" in report["warnings"][0]
    # Auto factors still evaluated despite LLM failure
    by_key = {row["key"]: row for row in report["factors"]}
    assert by_key["question_headings"]["status"] == gf.PRESENT


# --- DRY bundle aggregation (rb-onpage + rb-commfactors) ---------------------


def test_dry_bundle_aggregation_with_onpage_and_comm() -> None:
    onpage_report = {
        "url": "https://acmelab.ru/geo",
        "factors": [
            {"slug": "llms-txt", "name": "llms.txt есть", "group": "Готовность к ИИ-поиску", "status": "present", "weight": 3},
            {"slug": "ai-bots", "name": "AI bots allowed", "group": "Готовность к ИИ-поиску", "status": "missing", "weight": 5},
            {"slug": "json-ld", "name": "JSON-LD", "group": "Микроразметка", "status": "present", "weight": 4},
            {"slug": "lcp", "name": "LCP", "group": "Скорость", "status": "unchecked", "weight": 3},
            {"slug": "unrelated", "name": "Color contrast", "group": "Доступность (a11y)", "status": "missing", "weight": 2},
        ],
    }
    comm_report = {
        "factors": [
            {"key": "inn", "name": "ИНН / ОГРН", "group": "VI. Доверие и коммуникация", "present": True, "weight": 3},
            {"key": "reviews", "name": "Отзывы", "group": "VI. Доверие и коммуникация", "present": False, "weight": 2},
            {"key": "cart", "name": "Корзина", "group": "V. Заказ и конверсия", "present": False, "weight": 5},
        ]
    }
    report = gf.analyze(
        html=RICH_HTML,
        url="https://acmelab.ru/geo",
        onpage_report=onpage_report,
        comm_report=comm_report,
    )
    assert report["onpage_geo"]["factors_total"] == 4
    assert report["onpage_geo"]["present"] == 2
    assert report["onpage_geo"]["missing"] == 1
    assert report["onpage_geo"]["unchecked"] == 1
    assert report["comm_trust"]["factors_total"] == 2
    assert report["comm_trust"]["present"] == 1
    assert report["combined_summary"]["sources"] == ["geofactors", "onpage_geo", "comm_trust"]
    assert report["combined_summary"]["share"] is not None

    with pytest.raises(ValueError):
        gf.extract_onpage_geo({"bad": 1})
    with pytest.raises(ValueError):
        gf.extract_comm_trust({"bad": 1})


# --- CLI commands ------------------------------------------------------------


def test_cli_analyze_catalog_and_explain(tmp_path: Path) -> None:
    page_file = tmp_path / "page.html"
    page_file.write_text(RICH_HTML, encoding="utf-8")
    onpage_file = tmp_path / "onpage.json"
    onpage_file.write_text(
        json.dumps({"factors": [{"name": "llms.txt", "group": "Готовность к ИИ-поиску", "status": "present", "weight": 3}]}),
        encoding="utf-8",
    )

    code, payload = invoke_json("analyze", "--file", str(page_file), "--url", "https://acmelab.ru/geo", "--onpage", str(onpage_file))
    assert code == 0
    assert payload["ok"] is True
    assert "onpage_geo" in payload

    human_res = invoke("analyze", "--file", str(page_file), "--onpage", str(onpage_file))
    assert human_res.exit_code == 0
    assert "GEO Score" in human_res.stdout
    assert "Combined GEO Score" in human_res.stdout

    code, cat_payload = invoke_json("catalog", "--type", "auto")
    assert code == 0
    assert all(f["type"] == "auto" for f in cat_payload["factors"])

    md_res = invoke("catalog", "--markdown", "--groups", "i-chanking-i-rag-izvlekaemost")
    assert md_res.exit_code == 0
    assert "# Каталог GEO-факторов" in md_res.stdout

    table_res = invoke("catalog")
    assert table_res.exit_code == 0
    assert "GEO Factors Catalog (36 factors)" in table_res.stdout

    code, exp_payload = invoke_json("explain", "answer_units_structure")
    assert code == 0
    assert exp_payload["key"] == "answer_units_structure"
    assert exp_payload["how_to_fix"]

    exp_human = invoke("explain", "answer_units_structure")
    assert exp_human.exit_code == 0
    assert "Why:" in exp_human.stdout

    bad_exp = invoke("explain", "no_such_factor", "--json")
    assert bad_exp.exit_code == 2

    bad_analyze = invoke("analyze", "--json")
    assert bad_analyze.exit_code == 2
