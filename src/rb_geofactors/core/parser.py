"""Pure-stdlib HTML and plain-text parser for deterministic GEO feature extraction.

Extracts headings, paragraphs, lists, tables, FAQ blocks, quotes, links, images/figcaptions, dates, JSON-LD blocks,
and author signals without requiring lxml, BeautifulSoup, or a browser.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

__all__ = ["ParsedPage", "parse_content", "parse_html", "parse_text"]

_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "template"})
_NOISE_CONTAINER_TAGS = frozenset({"nav", "footer", "header"})
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:[-'][A-Za-zА-Яа-яЁё0-9]+)?")


@dataclass(slots=True)
class LinkInfo:
    href: str
    text: str
    rel: str = ""
    in_author_block: bool = False


@dataclass(slots=True)
class ImageInfo:
    alt: str
    has_figcaption: bool = False


@dataclass(slots=True)
class ParsedPage:
    url: str | None = None
    is_html: bool = True
    title: str = ""
    h1: list[str] = field(default_factory=list)
    h2: list[str] = field(default_factory=list)
    h3: list[str] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    list_items: list[list[str]] = field(default_factory=list)
    table_rows: list[int] = field(default_factory=list)
    table_headers: int = 0
    blockquotes: list[str] = field(default_factory=list)
    details_blocks: list[tuple[str, str]] = field(default_factory=list)
    links: list[LinkInfo] = field(default_factory=list)
    images: list[ImageInfo] = field(default_factory=list)
    figcaptions: list[str] = field(default_factory=list)
    time_tags: list[tuple[str, str]] = field(default_factory=list)
    json_ld: list[dict[str, Any]] = field(default_factory=list)
    author_blocks: list[str] = field(default_factory=list)
    text: str = ""

    @property
    def word_count(self) -> int:
        return len(_WORD_RE.findall(self.text))

    @property
    def domain(self) -> str:
        if not self.url:
            return ""
        host = urlparse(self.url).netloc.lower()
        return host.removeprefix("www.")


def _clean_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _is_author_attr(attrs: dict[str, str]) -> bool:
    combined = " ".join(
        attrs.get(k, "") for k in ("class", "id", "itemprop", "rel", "data-testid", "aria-label")
    ).lower()
    return any(tok in combined for tok in ("author", "byline", "writer", "expert", "reviewer"))


class _GeoHTMLParser(HTMLParser):
    def __init__(self, url: str | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.page = ParsedPage(url=url, is_html=True)
        self._skip_depth = 0
        self._jsonld_active = False
        self._jsonld_buf: list[str] = []
        self._noise_depth = 0
        self._author_depth = 0
        self._author_buf: list[str] = []
        self._tag_stack: list[str] = []
        self._capture_tag: str | None = None
        self._capture_buf: list[str] = []
        self._current_list: list[str] | None = None
        self._li_buf: list[str] | None = None
        self._table_row_count = 0
        self._in_table = False
        self._in_details = False
        self._details_summary = ""
        self._details_body: list[str] = []
        self._in_figure = False
        self._figure_imgs: list[ImageInfo] = []
        self._figure_has_caption = False
        self._link_href: str | None = None
        self._link_rel = ""
        self._link_buf: list[str] = []
        self._time_dt = ""
        self._time_buf: list[str] | None = None
        self._all_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        self._tag_stack.append(t)

        if t == "script" and attr_map.get("type", "").lower().startswith("application/ld+json"):
            self._jsonld_active = True
            self._jsonld_buf = []
            self._skip_depth += 1
            return

        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return

        if self._skip_depth > 0:
            return

        if t in _NOISE_CONTAINER_TAGS:
            self._noise_depth += 1

        if _is_author_attr(attr_map):
            self._author_depth += 1
            if self._author_depth == 1:
                self._author_buf = []

        if t in {"title", "h1", "h2", "h3", "p", "blockquote", "figcaption", "summary"}:
            self._capture_tag = t
            self._capture_buf = []
        elif t in {"ul", "ol"} and self._noise_depth == 0:
            self._current_list = []
        elif t == "li" and self._current_list is not None:
            self._li_buf = []
        elif t == "table" and self._noise_depth == 0:
            self._in_table = True
            self._table_row_count = 0
        elif t == "tr" and self._in_table:
            self._table_row_count += 1
        elif t == "th" and self._in_table:
            self.page.table_headers += 1
        elif t == "details":
            self._in_details = True
            self._details_summary = ""
            self._details_body = []
        elif t == "figure":
            self._in_figure = True
            self._figure_imgs = []
            self._figure_has_caption = False
        elif t == "img" and self._noise_depth == 0:
            img = ImageInfo(alt=_clean_ws(attr_map.get("alt", "")))
            self.page.images.append(img)
            if self._in_figure:
                self._figure_imgs.append(img)
        elif t == "a" and attr_map.get("href"):
            self._link_href = attr_map["href"].strip()
            self._link_rel = attr_map.get("rel", "").lower()
            self._link_buf = []
        elif t == "time":
            self._time_dt = attr_map.get("datetime", "").strip()
            self._time_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._tag_stack and self._tag_stack[-1] == t:
            self._tag_stack.pop()

        if t == "script" and self._jsonld_active:
            self._jsonld_active = False
            self._skip_depth = max(0, self._skip_depth - 1)
            raw_ld = "".join(self._jsonld_buf).strip()
            if raw_ld:
                try:
                    parsed = json.loads(raw_ld)
                    if isinstance(parsed, list):
                        self.page.json_ld.extend(x for x in parsed if isinstance(x, dict))
                    elif isinstance(parsed, dict):
                        self.page.json_ld.append(parsed)
                except json.JSONDecodeError:
                    pass
            return

        if t in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return

        if self._skip_depth > 0:
            return

        if t == self._capture_tag:
            text = _clean_ws("".join(self._capture_buf))
            self._capture_tag = None
            if text:
                if t == "title" and not self.page.title:
                    self.page.title = text
                elif t == "h1":
                    self.page.h1.append(text)
                elif t == "h2":
                    self.page.h2.append(text)
                elif t == "h3":
                    self.page.h3.append(text)
                elif t == "p" and self._noise_depth == 0:
                    self.page.paragraphs.append(text)
                elif t == "blockquote" and self._noise_depth == 0:
                    self.page.blockquotes.append(text)
                elif t == "figcaption":
                    self.page.figcaptions.append(text)
                    if self._in_figure:
                        self._figure_has_caption = True
                elif t == "summary" and self._in_details:
                    self._details_summary = text

        if t == "li" and self._li_buf is not None and self._current_list is not None:
            item_text = _clean_ws("".join(self._li_buf))
            if item_text:
                self._current_list.append(item_text)
            self._li_buf = None
        elif t in {"ul", "ol"} and self._current_list is not None:
            if self._current_list:
                self.page.list_items.append(self._current_list)
            self._current_list = None
        elif t == "table" and self._in_table:
            if self._table_row_count > 0:
                self.page.table_rows.append(self._table_row_count)
            self._in_table = False
        elif t == "details" and self._in_details:
            body_text = _clean_ws("".join(self._details_body))
            if self._details_summary or body_text:
                self.page.details_blocks.append((self._details_summary, body_text))
            self._in_details = False
        elif t == "figure" and self._in_figure:
            if self._figure_has_caption:
                for img in self._figure_imgs:
                    img.has_figcaption = True
            self._in_figure = False
        elif t == "a" and self._link_href is not None:
            self.page.links.append(
                LinkInfo(
                    href=self._link_href,
                    text=_clean_ws("".join(self._link_buf)),
                    rel=self._link_rel,
                    in_author_block=self._author_depth > 0 or "author" in self._link_rel,
                )
            )
            self._link_href = None
        elif t == "time" and self._time_buf is not None:
            self.page.time_tags.append((self._time_dt, _clean_ws("".join(self._time_buf))))
            self._time_buf = None

        if self._author_depth > 0 and t in {"div", "section", "aside", "span", "p", "article", "a"}:
            self._author_depth -= 1
            if self._author_depth == 0:
                block = _clean_ws("".join(self._author_buf))
                if block:
                    self.page.author_blocks.append(block)

        if t in _NOISE_CONTAINER_TAGS and self._noise_depth > 0:
            self._noise_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._jsonld_active:
            self._jsonld_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        if self._noise_depth == 0:
            self._all_text.append(data)
        if self._capture_tag is not None:
            self._capture_buf.append(data)
        if self._li_buf is not None:
            self._li_buf.append(data)
        if self._in_details and self._capture_tag != "summary":
            self._details_body.append(data)
        if self._link_href is not None:
            self._link_buf.append(data)
        if self._time_buf is not None:
            self._time_buf.append(data)
        if self._author_depth > 0:
            self._author_buf.append(data)

    def finalize(self) -> ParsedPage:
        self.page.text = _clean_ws(" ".join(self._all_text))
        return self.page


def parse_html(html: str, *, url: str | None = None) -> ParsedPage:
    """Parse an HTML string into a `ParsedPage` structure."""
    parser = _GeoHTMLParser(url=url)
    parser.feed(html)
    parser.close()
    return parser.finalize()


def parse_text(text: str, *, url: str | None = None) -> ParsedPage:
    """Parse Markdown or plain text into a `ParsedPage` structure."""
    page = ParsedPage(url=url, is_html=False)
    lines = text.splitlines()
    paragraphs: list[str] = []
    buf: list[str] = []
    cur_list: list[str] = []

    def flush_para() -> None:
        if buf:
            joined = _clean_ws(" ".join(buf))
            if joined:
                paragraphs.append(joined)
            buf.clear()

    def flush_list() -> None:
        if cur_list:
            page.list_items.append(list(cur_list))
            cur_list.clear()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_para()
            flush_list()
            continue
        if line.startswith("### "):
            flush_para()
            flush_list()
            page.h3.append(line[4:].strip())
        elif line.startswith("## "):
            flush_para()
            flush_list()
            page.h2.append(line[3:].strip())
        elif line.startswith("# "):
            flush_para()
            flush_list()
            page.h1.append(line[2:].strip())
        elif line.startswith("> "):
            flush_para()
            flush_list()
            page.blockquotes.append(line[2:].strip())
        elif re.match(r"^([-*•]|\d+[.)])\s+", line):
            flush_para()
            cur_list.append(re.sub(r"^([-*•]|\d+[.)])\s+", "", line).strip())
        else:
            flush_list()
            buf.append(line)

    flush_para()
    flush_list()
    page.paragraphs = paragraphs
    page.text = _clean_ws(text)

    # Extract markdown/bare URLs as links
    for match in re.finditer(r"https?://[^\s)\]>\"']+", text):
        page.links.append(LinkInfo(href=match.group(0), text=""))
    return page


def parse_content(
    *,
    html: str | None = None,
    text: str | None = None,
    url: str | None = None,
) -> ParsedPage:
    """Parse either HTML or plain/Markdown text into a `ParsedPage`."""
    if html is not None:
        return parse_html(html, url=url)
    if text is not None:
        return parse_text(text, url=url)
    raise ValueError("either html or text must be provided")
