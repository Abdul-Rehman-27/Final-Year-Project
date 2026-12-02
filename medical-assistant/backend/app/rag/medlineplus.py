"""Phase 3: parse the MedlinePlus Health Topic XML and cut it into citation-ready chunks. Pure Python, standard library only.

Everything here was written against the real file (`mplus_topics_*.xml`, DTD "health-topics"), not against documentation:

  <health-topics total= date-generated=>
    <health-topic title= url= id= language= date-created= meta-desc=>      (attributes on the topic element)
      <also-called>, <see-reference>                                        synonym vocabulary (text)
      <full-summary>                                                         HTML, XML-escaped (&lt;p&gt;...), may contain h3/p/ul/li/table/a/strong/em/br
      <group url= id=>title</group>
      <mesh-heading><descriptor id=>..</descriptor><qualifier id=>..</qualifier></mesh-heading>
      <primary-institute url=>name</primary-institute>
      <language-mapped-topic url= id= language=>title in the other language</language-mapped-topic>
      <related-topic url= id=/> <other-language/> <site>...</site>           links only: NOT ingested (see IGNORED_ELEMENTS)

What is ingested: English topics only (language="English"). Spanish topics are counted and skipped; nothing is translated.
Only text that MedlinePlus wrote is stored: the summary (markup removed, nothing added or reworded) and the title / "also called" /
"see" terms. Links, images and external-site entries are not copied.

Attribution (NLM asks that data from the XML files is identified as coming from MedlinePlus.gov, and the logo must not be used):
every chunk carries source, url, title and the dataset date. 475 summaries end with a paragraph "NIH: <institute>"; it stays in the
text and is also kept in the `summary_attribution` field.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

SOURCE = "MedlinePlus"
SOURCE_NAME = "MedlinePlus.gov (U.S. National Library of Medicine)"
CHUNKER_VERSION = 1  # bump when parsing / chunking changes, so stored chunks are re-written
MAX_CHARS = 1400     # target upper bound per chunk (about 350 tokens: well inside the 512-token limit of multilingual-e5-small)
TAIL_SLACK = 200    # how far a heading or a closing fragment may push a chunk past MAX_CHARS
MIN_CHARS = 250      # a section shorter than this is kept together with the text that follows it
ENGLISH = "English"
# Elements that exist in the file but are deliberately not ingested (links / navigation, no MedlinePlus-written body text).
IGNORED_ELEMENTS = ("site", "related-topic", "other-language", "qualifier")
_ATTRIBUTION = re.compile(r"^NIH:\s+\S.{0,150}$")


@dataclass
class Topic:
    id: str
    title: str
    url: str
    language: str
    date_created: str
    meta_desc: str
    also_called: list[str]
    see_references: list[str]
    groups: list[str]
    mesh: list[str]
    primary_institute: str
    mapped_topic_id: str
    mapped_topic_language: str
    mapped_topic_url: str
    summary_html: str  # the XML-unescaped HTML of <full-summary>; "" when the record has none


@dataclass
class Chunk:
    id: str            # "mplus:<topic id>:<index>" (stable across runs: re-ingestion upserts, never duplicates)
    document: str      # the stored text (what a citation may show)
    embed_text: str    # what is embedded: title and section heading in front of the document
    metadata: dict     # primitives only (ChromaDB requirement); no None values
    topic_id: str = ""


@dataclass
class ParseResult:
    dataset_generated: str = ""
    declared_total: int = 0
    topics: list[Topic] = field(default_factory=list)       # English topics with a usable summary
    language_counts: dict = field(default_factory=dict)      # every record in the file, by language
    skipped_other_language: int = 0
    errors: list[dict] = field(default_factory=list)         # {id, title, problem}: records that could not be ingested
    warnings: list[dict] = field(default_factory=list)       # {id, title, note}: ingested, but worth knowing


# ------------------------------------------------------------------------------------------------ XML -> Topic


def _text(element) -> str:
    return re.sub(r"\s+", " ", (element.text or "")).strip()


def parse_xml(path: str | Path) -> ParseResult:
    """Stream the XML. Never raises for a bad record: it is reported in `errors` and the rest continues."""
    result = ParseResult()
    languages: dict[str, int] = {}
    seen_ids: set[str] = set()
    context = ET.iterparse(str(path), events=("start", "end"))
    for event, element in context:
        if event == "start" and element.tag == "health-topics":
            result.dataset_generated = element.get("date-generated", "")
            try:
                result.declared_total = int(element.get("total", "0"))
            except ValueError:
                result.declared_total = 0
            continue
        if event != "end" or element.tag != "health-topic":
            continue
        topic_id, title, url, language = (element.get(k, "").strip() for k in ("id", "title", "url", "language"))
        languages[language or "(missing)"] = languages.get(language or "(missing)", 0) + 1
        try:
            if language != ENGLISH:
                result.skipped_other_language += 1
                continue
            missing = [name for name, value in (("id", topic_id), ("title", title), ("url", url)) if not value]
            if missing:
                result.errors.append({"id": topic_id, "title": title, "problem": f"missing {', '.join(missing)}"})
                continue
            if topic_id in seen_ids:
                result.errors.append({"id": topic_id, "title": title, "problem": "duplicate topic id"})
                continue
            seen_ids.add(topic_id)
            summary = element.find("full-summary")
            summary_html = html.unescape(summary.text or "").strip() if summary is not None else ""
            if not summary_html:
                result.errors.append({"id": topic_id, "title": title, "problem": "no full-summary text"})
                continue
            if not element.get("meta-desc"):
                result.warnings.append({"id": topic_id, "title": title, "note": "no meta-desc attribute"})
            mapped = element.find("language-mapped-topic")
            institute = element.find("primary-institute")
            result.topics.append(Topic(
                id=topic_id, title=title, url=url, language=language,
                date_created=element.get("date-created", ""),
                meta_desc=(element.get("meta-desc") or "").strip(),
                also_called=[v for v in (_text(e) for e in element.findall("also-called")) if v],
                see_references=[v for v in (_text(e) for e in element.findall("see-reference")) if v],
                groups=[v for v in (_text(e) for e in element.findall("group")) if v],
                mesh=[v for v in (_text(e) for e in element.findall("mesh-heading/descriptor")) if v],
                primary_institute=_text(institute) if institute is not None else "",
                mapped_topic_id=mapped.get("id", "") if mapped is not None else "",
                mapped_topic_language=mapped.get("language", "") if mapped is not None else "",
                mapped_topic_url=mapped.get("url", "") if mapped is not None else "",
                summary_html=summary_html,
            ))
        except Exception as error:  # a defect in one record must not stop the run
            result.errors.append({"id": topic_id, "title": title, "problem": f"{type(error).__name__}: {error}"})
        finally:
            element.clear()
    result.language_counts = languages
    return result


# ------------------------------------------------------------------------------------------------ HTML -> blocks


class _Blocks(HTMLParser):
    """Turns the summary HTML into [(kind, text)] with kind in heading / para / item / row. Markup is dropped, words are kept as written."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str]] = []
        self._buffer: list[str] = []
        self._kind = "para"
        self._depth = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self._buffer).replace("\xa0", " ")).strip()
        self._buffer = []
        if text:
            self.blocks.append((self._kind if self._kind != "item" else f"item{max(self._depth, 1)}", text))

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush(); self._kind = "heading"
        elif tag == "p":
            self._flush(); self._kind = "para"
        elif tag in ("ul", "ol"):
            self._flush(); self._depth += 1
        elif tag == "li":
            self._flush(); self._kind = "item"
        elif tag == "tr":
            self._flush(); self._row = []
        elif tag in ("td", "th"):
            self._cell = []
        elif tag == "br":
            (self._cell if self._cell is not None else self._buffer).append(" ")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li"):
            self._flush(); self._kind = "item" if (tag == "li" and self._depth) else "para"
        elif tag in ("ul", "ol"):
            self._flush(); self._depth = max(0, self._depth - 1); self._kind = "item" if self._depth else "para"
        elif tag in ("td", "th"):
            if self._cell is not None and self._row is not None:
                self._row.append(re.sub(r"\s+", " ", "".join(self._cell).replace("\xa0", " ")).strip())
            self._cell = None
        elif tag == "tr":
            if self._row and any(self._row):
                self.blocks.append(("row", " | ".join(cell for cell in self._row if cell)))
            self._row = None

    def handle_data(self, data):
        (self._cell if self._cell is not None else self._buffer).append(data)

    def close(self):
        super().close()
        self._flush()


def html_to_blocks(summary_html: str) -> list[tuple[str, str]]:
    parser = _Blocks()
    parser.feed(summary_html)
    parser.close()
    return parser.blocks


def _render(kind: str, text: str) -> str:
    if kind.startswith("item"):
        return "  " * (int(kind[4:] or 1) - 1) + "- " + text
    return text


def summary_attribution(blocks: list[tuple[str, str]]) -> str:
    """The closing 'NIH: <institute>' paragraph if the summary ends with one, else ''. Nothing is inferred."""
    if blocks and blocks[-1][0] == "para" and _ATTRIBUTION.match(blocks[-1][1]):
        return blocks[-1][1]
    return ""


# ------------------------------------------------------------------------------------------------ blocks -> chunks


def _split_long(text: str, limit: int) -> list[str]:
    """Split one over-long block at sentence ends, then (last resort) at spaces."""
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit) or limit
            cut = cut if cut > 0 else limit
            if current:
                parts.append(current); current = ""
            parts.append(sentence[:cut].strip()); sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > limit:
            parts.append(current); current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def chunk_blocks(blocks: list[tuple[str, str]], max_chars: int = MAX_CHARS, min_chars: int = MIN_CHARS) -> list[dict]:
    """[{text, sections}] in reading order.

    Rules:
      - blocks (paragraph / list item / table row) are never cut, except a single block longer than `max_chars`, which is split at sentence ends;
      - a chunk stays within `max_chars`; the only exceptions are a heading kept with the block that follows it, and a short closing fragment
        (under `min_chars`, usually the "NIH: <institute>" line) joined to the previous chunk, both bounded by TAIL_SLACK;
      - a new chunk starts at a heading once the current one holds `min_chars`, so tiny sections are merged with what follows;
      - a heading is never left alone at the end of a chunk.
    """
    chunks: list[dict] = []
    lines: list[str] = []
    sections: list[str] = []
    heading = "Overview"
    size = 0
    only_heading = False  # the open chunk holds nothing but a heading

    def close():
        nonlocal lines, sections, size, only_heading
        if lines:
            chunks.append({"text": "\n".join(lines).strip(), "sections": list(dict.fromkeys(sections)) or [heading]})
        lines, sections, size, only_heading = [], [], 0, False

    for kind, text in blocks:
        if kind == "heading":
            if size >= min_chars and not only_heading:
                close()
            heading = text
            lines.append(text); sections.append(text); size += len(text) + 1
            only_heading = len(lines) == 1
            continue
        rendered = _render(kind, text)
        for piece in (_split_long(rendered, max_chars) if len(rendered) > max_chars else [rendered]):
            if size and not only_heading and size + len(piece) + 1 > max_chars:
                close()
            if not lines:
                sections = [heading]
            lines.append(piece); size += len(piece) + 1
            only_heading = False
    close()
    if len(chunks) > 1 and len(chunks[-1]["text"]) < min_chars and len(chunks[-2]["text"]) + 1 + len(chunks[-1]["text"]) <= max_chars + TAIL_SLACK:
        last = chunks.pop()
        chunks[-1]["text"] += "\n" + last["text"]
        chunks[-1]["sections"] = list(dict.fromkeys(chunks[-1]["sections"] + last["sections"]))
    return chunks


def _record_hash(document: str, embed_text: str, metadata: dict) -> str:
    payload = json.dumps([CHUNKER_VERSION, document, embed_text, metadata], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def build_chunks(topic: Topic, dataset_generated: str = "", dataset_file: str = "") -> list[Chunk]:
    """All chunks for one topic: the summary chunks, plus one 'aliases' chunk when the topic has also-called / see terms."""
    blocks = html_to_blocks(topic.summary_html)
    base = {
        "source": SOURCE, "source_name": SOURCE_NAME,
        "topic_id": topic.id, "title": topic.title, "url": topic.url, "language": topic.language,
        "date_created": topic.date_created, "meta_desc": topic.meta_desc,
        "also_called": " | ".join(topic.also_called), "see_references": " | ".join(topic.see_references),
        "groups": " | ".join(topic.groups), "mesh": " | ".join(topic.mesh), "primary_institute": topic.primary_institute,
        "summary_attribution": summary_attribution(blocks),
        "mapped_topic_id": topic.mapped_topic_id, "mapped_topic_language": topic.mapped_topic_language, "mapped_topic_url": topic.mapped_topic_url,
        "dataset_generated": dataset_generated, "dataset_file": dataset_file,
    }
    pieces = chunk_blocks(blocks)
    chunks: list[Chunk] = []
    total = len(pieces) + (1 if (topic.also_called or topic.see_references) else 0)

    def add(kind: str, document: str, section: str):
        meta = {**base, "kind": kind, "section": section, "chunk_index": len(chunks), "chunk_count": total, "char_count": len(document)}
        embed_text = f"{topic.title}. {section}\n{document}" if section and section != topic.title else f"{topic.title}\n{document}"
        meta["content_hash"] = _record_hash(document, embed_text, meta)
        chunks.append(Chunk(id=f"mplus:{topic.id}:{len(chunks)}", document=document, embed_text=embed_text, metadata=meta, topic_id=topic.id))

    for piece in pieces:
        add("content", piece["text"], " / ".join(piece["sections"]))
    if topic.also_called or topic.see_references:
        parts = [topic.title + "."]
        if topic.also_called:
            parts.append("Also called: " + "; ".join(topic.also_called) + ".")
        if topic.see_references:
            parts.append("See also terms: " + "; ".join(topic.see_references) + ".")
        add("aliases", " ".join(parts), "Names and synonyms")
    return chunks


def default_xml_path() -> Path | None:
    """The newest mplus_topics_*.xml next to this module's source_documents folder, or None."""
    folder = Path(__file__).resolve().parent / "source_documents" / "medlineplus"
    files = sorted(folder.glob("mplus_topics_*.xml"))
    return files[-1] if files else None
