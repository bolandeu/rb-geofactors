# Geofactors (`rb-geofactors`)

Измеримые **GEO-факторы (Generative Engine Optimization)** страницы: детерминированные проверки готовности контента к RAG, сущностям, доказательности и редакционному E-E-A-T + опциональная оценка через LLM и DRY-агрегация отчётов `rb-onpage` и `rb-commfactors`.

## Границы ответственности (DRY)

Пакет намеренно **не дублирует** соседние инструменты экосистемы:

| Пакет | За что отвечает |
| --- | --- |
| `rb-onpage` | Техническая обвязка страницы: `robots.txt` для AI-ботов, `llms.txt`, SSR, CWV, Schema.org, индексация, AI-трафик из панелей |
| `rb-commfactors` | Коммерческие факторы и бизнес-доверие: цены, корзина, CTA, реквизиты, контакты, отзывы |
| `rb-textfactors` | Офлайн SEO-математика текста: объёмы, плотности, тошнота, вхождения ключей |
| `rb-textcheck` | Детерминированный редакционный линтинг и автофиксы по `quality.yml` |
| **`rb-geofactors` (этот)** | **Контентный GEO, RAG-извлекаемость, Entity-First, доказательность (Princeton GEO), редакционный E-E-A-T и Information Gain** + сводный GEO Score поверх готовых бандлов `rb-onpage` / `rb-commfactors` |

Внешний PR, дистрибуция и упоминания на сторонних площадках сюда не входят — здесь только то, что честно и воспроизводимо измеряется по странице (`auto`, `auto+llm`, `llm`).

## Самодокументируемый каталог факторов

Каталог — данные пакета (`src/rb_geofactors/data/factors.json`): **5 групп, 36 факторов**. Каждый фактор содержит `description` (что это), `why` (зачем для GEO), `how_to_fix` (как исправить), `evidence` (что проверяется), `weight` (1–5) и `type` (`auto` / `auto+llm` / `llm`):

1. **I. Чанкинг и RAG-извлекаемость** (`i-chanking-i-rag-izvlekaemost`, 9 факторов) — Answer Units, BLUF, Liftability, TL;DR, вопросные H2/H3, списки, таблицы, FAQ (50–150 слов), длина абзацев-чанков.
2. **II. Сущности и семантическая ясность** (`ii-sushchnosti-i-semanticheskaya-yasnost`, 6 факторов) — явное именование сущностей, определение в лиде, связка «бренд ↔ продукт ↔ задача», региональность, терминология, разговорные follow-up интенты.
3. **III. Доказательность и Princeton GEO** (`iii-dokazatelnost-i-princeton-geo`, 8 факторов) — статистика и цифры, первоисточники, цитаты экспертов, реальные кейсы, методология, нейтральный экспертный тон, отсутствие голословных ссылок, текстовое дублирование графиков.
4. **IV. Редакционный E-E-A-T и свежесть** (`iv-redaktsionnyy-e-e-a-t-i-svezhest`, 7 факторов) — автор, должность/биография, внешние профили автора (`sameAs`), даты публикации и обновления, актуальность годов/данных, дисклеймеры.
5. **V. Информационная уникальность (Information Gain)** (`v-informatsionnaya-unikalnost-information-gain`, 6 факторов) — уникальные факты vs топ-конкуренты, оригинальные данные, пошаговые чек-листы, ограничения и риски, сравнение альтернатив, плотность смысла.

## CLI

```bash
geofactors analyze --file page.html --url https://example.com/guide --json
geofactors analyze --file page.html --onpage onpage.json --comm comm.json --json
geofactors catalog --json
geofactors catalog --markdown > GEO_FACTORS.md
geofactors explain answer_units_structure --json
```

## Python / SaaS API

```python
import rb_geofactors as gf

# 1. Быстрый бесплатный детерминированный прогон (без сети и без LLM)
report = gf.analyze(html="<html>...</html>", url="https://example.com/page")
report["summary"]["share"], report["recommendations"][:3]

# 2. Гибридный прогон с инъекцией любой LLM-функции и текстами конкурентов
report = gf.analyze(
    html="<html>...</html>",
    url="https://example.com/page",
    llm_fn=my_llm_adapter,  # (messages) -> LLMResponse(content=...)
    competitors=[comp1_text, comp2_text],
    onpage_report=onpage_dict,   # DRY: подтянет тех-GEO срез из rb-onpage
    comm_report=comm_dict,       # DRY: подтянет бизнес-доверие из rb-commfactors
)
report["combined_summary"]["share"]

# 3. Самодокументируемый каталог для UI / агентов
cat = gf.catalog()
meta = gf.factor("answer_units_structure")  # description, why, how_to_fix, evidence
```

Есть также `await gf.analyze_async(...)` для FastAPI / Windmill / асинхронных воркеров.

### Промты — файлы данных, не код

Дефолтные промты лежат в `src/rb_geofactors/data/prompts/` (`system.md` + по файлу на группу) с переменными `{url}`, `{text}`, `{factors}`, `{hints}`, `{competitors}` (в файлах — в двойных фигурных скобках). Передайте `prompts_dir=Path(...)` или `--prompts-dir`, чтобы переопределить любой промт без смены версии пакета.

## Development

```bash
uv sync
uv run geofactors --help
uv run pytest --snapshot-update  # after changing a command's help; review tests/snapshots/help/
```

`pytest` fails below the coverage floor in `pyproject.toml`; `ruff` includes
the security (`S`) rules; the gate also scans the git history for committed
secrets when `gitleaks` is installed (`brew install gitleaks`) and `uv.lock`
for known vulnerabilities when `osv-scanner` is installed (`brew install
osv-scanner`), and says it skipped a scan otherwise. The gate is local and it
is the only gate: run the `[publish] gate_command` of
`.agents/antagor/antagor.toml` (`gate check`) before every commit.

## Release

The version is the git tag (`vX.Y.Z`) — `pyproject.toml` has no `version =`.
Work and releases go through Antagor.

## Install

**On this machine, from a local checkout:**

```bash
uv tool install .
```

**On any other machine (any OS), once this repo is pushed to GitHub — no
PyPI publish needed:**

```bash
uv tool install "rb-geofactors @ git+https://github.com/bolandeu/rb-geofactors.git@vX.Y.Z"
```

Replace `vX.Y.Z` with the latest release tag (never install a branch). This is also how an AI agent
bootstraps this CLI on a fresh machine/sandbox where it isn't installed
yet.

**Private repo?** The command above is unchanged — `uv` runs git under the
hood, so it authenticates the same way `git clone` does. On a machine
where the install is refused with an auth error, do one of these once:

```bash
gh auth login          # interactive login also sets up git's credential helper
gh auth setup-git      # only needed if gh was logged in with --with-token / in CI
```

or use the SSH form instead of HTTPS:

```bash
uv tool install "rb-geofactors @ git+ssh://git@github.com/bolandeu/rb-geofactors.git@vX.Y.Z"
```

**Update** an installed copy to the latest commit:

```bash
uv tool upgrade rb-geofactors
```

After install, the command `geofactors` is available globally, on
macOS, Linux and Windows alike (no shelling out, no hardcoded POSIX paths).

To pick up later architecture changes from the `cli-generator` template
itself, run `copier update` in this repo (requires this repo and the
template to both be git repos).

## Architecture

This project follows a fixed CLI architecture:

- `src/rb_geofactors/commands/` — argument parsing only, no business logic.
- `src/rb_geofactors/core/` — the real logic and the errors.
- `src/rb_geofactors/output/` — human (`rich`) and `--json` rendering.

Run `geofactors doctor` to check what the CLI needs to run, and
`geofactors --help` for the full command surface. Every command supports
`--json` for machine/agent consumption; errors are structured (`error.code`,
fixed exit codes, `error.action` telling you what to do next) and go to
stderr in human mode, so stdout is always safe to pipe.
