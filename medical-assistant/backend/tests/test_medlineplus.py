"""Phase 3 tests: MedlinePlus XML parsing, chunking, metadata, idempotent ChromaDB ingestion and retrieval PLUMBING.

Fixture text is deliberately synthetic and non-medical ("Alpha Topic ...") so no medical content is invented or stored in tests.
The fixture mirrors the structure of the real file (checked against mplus_topics_2026-12-01.xml). Tests that read the real file are
skipped when it is absent. The embedder is the TEST-ONLY spelling-based stand-in: these tests prove the pipeline, not semantic quality
(that is tests/test_medlineplus_real_model.py, which needs the genuine multilingual-e5-small).
"""
import html
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.rag import medlineplus as mp
from app.rag import medlineplus_ingest as ingest
from app.rag import medlineplus_store as store
from rag_test_embedder import StandInEmbedder

chromadb = pytest.importorskip("chromadb")
REAL_XML = mp.default_xml_path()


# ---------------------------------------------------------------- fixture builder (real element / attribute names)


def topic_xml(id, title, summary_html, language="English", url=None, also=(), see=(), groups=(), mesh=(), institute="Test Institute", meta_desc="meta", date="01/02/2003", mapped=("9001", "Spanish", "https://example.test/es")):
    attrs = f'meta-desc="{meta_desc}" title="{title}" url="{url or f"https://medlineplus.gov/t{id}.html"}" id="{id}" language="{language}" date-created="{date}"'
    body = "".join(f"<also-called>{a}</also-called>\n" for a in also)
    if summary_html is not None:
        body += f"<full-summary>{html.escape(summary_html, quote=False)}</full-summary>\n"
    body += "".join(f'<group url="https://medlineplus.gov/g.html" id="1">{g}</group>\n' for g in groups)
    body += "<language-mapped-topic url=\"%s\" id=\"%s\" language=\"%s\">Titulo</language-mapped-topic>\n" % (mapped[2], mapped[0], mapped[1])
    body += "".join(f'<mesh-heading>\n<descriptor id="D1">{m}</descriptor>\n</mesh-heading>\n' for m in mesh)
    body += f'<primary-institute url="https://example.test">{institute}</primary-institute>\n'
    body += "".join(f"<see-reference>{s}</see-reference>\n" for s in see)
    body += '<site title="Ext" url="https://example.test/x" language-mapped-url="https://example.test/y">\n<information-category>Learn More</information-category>\n<organization>Org</organization>\n</site>\n'
    return f"<health-topic {attrs}>\n{body}</health-topic>\n"


def xml_file(tmp_path, *topics, name="mplus_topics_test.xml"):
    path = tmp_path / name
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE health-topics PUBLIC "-//NLM//DTD health-topics //EN" "https://medlineplus.gov/xml/mplus_topics.dtd">\n'
                    f'<health-topics total="{len(topics)}" date-generated="12/01/2026 02:30:06">\n' + "".join(topics) + "</health-topics>\n", encoding="utf-8")
    return path


SUMMARY_A = ("<h3>What is Alpha?</h3>\n<p>Alpha is a placeholder sentence about the first <a href=\"https://medlineplus.gov/x.html\">test topic</a>.</p>\n"
             "<h3>Parts of Alpha</h3>\n<p>Alpha has parts:</p><ul>\n<li>Part one\n<ul>\n<li>Sub part</li>\n</ul>\n</li>\n<li>Part two</li>\n</ul>\n"
             '<p class="">NIH: Test Institute</p>')
SUMMARY_B = "<p>Beta is placeholder text. It is used only in tests.</p>"
SUMMARY_C = "<p>Gamma is placeholder text for a third topic.</p>"


@pytest.fixture
def small_xml(tmp_path):
    return xml_file(
        tmp_path,
        topic_xml("101", "Alpha Topic", SUMMARY_A, also=["Alpha Also"], see=["Alpha See"], groups=["Group One"], mesh=["Mesh One"]),
        topic_xml("102", "Beta Topic", SUMMARY_B),
        topic_xml("103", "Gamma Topic", SUMMARY_C, also=["Gamma Also"]),
        topic_xml("201", "Tema Espanol", "<p>Texto de prueba.</p>", language="Spanish"),
    )


# ---------------------------------------------------------------- XML parsing


def test_parse_counts_languages_and_skips_non_english(small_xml):
    parsed = mp.parse_xml(small_xml)
    assert parsed.language_counts == {"English": 3, "Spanish": 1}
    assert parsed.skipped_other_language == 1
    assert [t.id for t in parsed.topics] == ["101", "102", "103"]
    assert parsed.errors == []
    assert parsed.dataset_generated == "12/01/2026 02:30:06" and parsed.declared_total == 4


def test_parse_preserves_identifiers_and_fields(small_xml):
    topic = mp.parse_xml(small_xml).topics[0]
    assert (topic.id, topic.title, topic.language, topic.date_created) == ("101", "Alpha Topic", "English", "01/02/2003")
    assert topic.url == "https://medlineplus.gov/t101.html"
    assert topic.also_called == ["Alpha Also"] and topic.see_references == ["Alpha See"]
    assert topic.groups == ["Group One"] and topic.mesh == ["Mesh One"] and topic.primary_institute == "Test Institute"
    assert (topic.mapped_topic_id, topic.mapped_topic_language) == ("9001", "Spanish")
    assert "<h3>What is Alpha?</h3>" in topic.summary_html  # the escaped HTML was unescaped once


def test_bad_records_are_reported_not_fatal(tmp_path):
    path = xml_file(
        tmp_path,
        topic_xml("1", "Good", SUMMARY_B),
        topic_xml("2", "No Summary", None),
        topic_xml("3", "Empty Summary", "   "),
        topic_xml("1", "Duplicate Id", SUMMARY_C),
        topic_xml("4", "No Url", SUMMARY_B, url=" "),
        topic_xml("5", "Good Two", SUMMARY_C),
    )
    parsed = mp.parse_xml(path)
    assert [t.id for t in parsed.topics] == ["1", "5"]
    problems = {e["id"] + ":" + e["problem"] for e in parsed.errors}
    assert problems == {"2:no full-summary text", "3:no full-summary text", "1:duplicate topic id", "4:missing url"}


def test_corrupt_xml_fails_cleanly_in_the_cli(tmp_path, capsys):
    bad = tmp_path / "mplus_topics_bad.xml"
    bad.write_text("<health-topics><health-topic id='1'", encoding="utf-8")
    assert ingest.main(["--xml", str(bad), "--dry-run", "--report-dir", str(tmp_path / "r")]) == 2
    assert "Nothing was written" in capsys.readouterr().err


def test_ignored_elements_never_reach_the_chunks(small_xml):
    for topic in mp.parse_xml(small_xml).topics:
        for chunk in mp.build_chunks(topic):
            assert "example.test" not in chunk.document and "Learn More" not in chunk.document


# ---------------------------------------------------------------- HTML -> text


def test_html_to_blocks_structure_and_no_added_words():
    blocks = mp.html_to_blocks(SUMMARY_A)
    assert blocks[0] == ("heading", "What is Alpha?")
    assert blocks[1] == ("para", "Alpha is a placeholder sentence about the first test topic.")  # link markup dropped, link text kept
    assert ("item1", "Part one") in blocks and ("item2", "Sub part") in blocks and ("item1", "Part two") in blocks
    assert blocks[-1] == ("para", "NIH: Test Institute")


def test_table_rows_and_entities():
    blocks = mp.html_to_blocks("<table><tr><th>Level</th><th>Meaning</th></tr><tr><td>A&nbsp;B</td><td>x &amp; y</td></tr></table>")
    assert blocks == [("row", "Level | Meaning"), ("row", "A B | x & y")]


def test_attribution_is_kept_in_text_and_metadata(small_xml):
    topic = mp.parse_xml(small_xml).topics[0]
    chunks = mp.build_chunks(topic)
    assert any(c.document.rstrip().endswith("NIH: Test Institute") for c in chunks)
    assert {c.metadata["summary_attribution"] for c in chunks} == {"NIH: Test Institute"}
    beta = mp.build_chunks(mp.parse_xml(small_xml).topics[1])
    assert beta[0].metadata["summary_attribution"] == ""  # nothing is inferred when the summary has none


# ---------------------------------------------------------------- chunking


def words(text):
    return re.findall(r"\w+", text)


def test_chunks_are_bounded_and_lose_no_words():
    paragraph = " ".join(f"Sentence number {i} is placeholder text for sizing." for i in range(80))  # one very long paragraph
    blocks = [("heading", "Long"), ("para", paragraph)] + [("item1", f"Item {i} " + "word " * 30) for i in range(40)]
    chunks = mp.chunk_blocks(blocks)
    assert len(chunks) > 3
    assert all(len(c["text"]) <= mp.MAX_CHARS + mp.TAIL_SLACK for c in chunks)
    original = words(" ".join(t for _, t in blocks))
    kept = words(" ".join(c["text"] for c in chunks))
    assert kept == original


def test_heading_is_never_left_alone_and_tiny_sections_merge():
    blocks = [("heading", "H1"), ("para", "short."), ("heading", "H2"), ("para", "also short."), ("heading", "H3"), ("para", "x" * 1300)]
    chunks = mp.chunk_blocks(blocks)
    for chunk in chunks:
        assert chunk["text"].split("\n")[-1] not in {"H1", "H2", "H3"}
    assert "H1" in chunks[0]["text"] and "H2" in chunks[0]["text"]  # tiny sections share a chunk


def test_a_stranded_closing_line_rejoins_the_previous_chunk():
    blocks = [("para", "a" * 1300), ("para", "NIH: Test Institute")]
    chunks = mp.chunk_blocks(blocks)
    assert len(chunks) == 1 and chunks[0]["text"].endswith("NIH: Test Institute")


def test_chunk_ids_counts_and_aliases(small_xml):
    topics = mp.parse_xml(small_xml).topics
    chunks = mp.build_chunks(topics[0], "12/01/2026", "f.xml")
    assert [c.id for c in chunks] == [f"mplus:101:{i}" for i in range(len(chunks))]
    assert {c.metadata["chunk_count"] for c in chunks} == {len(chunks)}
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    alias = [c for c in chunks if c.metadata["kind"] == "aliases"]
    assert len(alias) == 1 and alias[0].document == "Alpha Topic. Also called: Alpha Also. See also terms: Alpha See."
    assert [c.metadata["kind"] for c in mp.build_chunks(topics[1])] == ["content"]  # no synonyms -> no aliases chunk
    assert mp.build_chunks(topics[0]) == mp.build_chunks(topics[0])  # deterministic


def test_embed_text_carries_title_and_section_but_document_is_clean(small_xml):
    chunk = mp.build_chunks(mp.parse_xml(small_xml).topics[0])[0]
    assert chunk.embed_text.startswith("Alpha Topic. ") and chunk.document in chunk.embed_text
    assert not chunk.document.startswith("Alpha Topic")


# ---------------------------------------------------------------- metadata


REQUIRED = {"source", "source_name", "topic_id", "title", "url", "language", "date_created", "kind", "section", "chunk_index", "chunk_count", "content_hash", "dataset_generated", "dataset_file", "also_called", "see_references", "groups", "mesh", "primary_institute", "summary_attribution"}


def test_metadata_is_complete_and_chroma_safe(small_xml):
    parsed = mp.parse_xml(small_xml)
    for topic in parsed.topics:
        for chunk in mp.build_chunks(topic, parsed.dataset_generated, small_xml.name):
            meta = chunk.metadata
            assert REQUIRED <= set(meta)
            assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())  # ChromaDB accepts nothing else (no None, no lists)
            assert meta["source"] == "MedlinePlus" and meta["language"] == "English"
            assert meta["url"].startswith("https://medlineplus.gov/") and meta["topic_id"] == topic.id and meta["title"] == topic.title
            assert meta["dataset_generated"] == "12/01/2026 02:30:06" and meta["dataset_file"] == small_xml.name


def test_content_hash_changes_when_text_changes():
    topic = mp.Topic("1", "T", "u", "English", "d", "m", [], [], [], [], "", "", "", "", "<p>one</p>")
    other = mp.Topic("1", "T", "u", "English", "d", "m", [], [], [], [], "", "", "", "", "<p>two</p>")
    assert mp.build_chunks(topic)[0].metadata["content_hash"] != mp.build_chunks(other)[0].metadata["content_hash"]


# ---------------------------------------------------------------- ChromaDB: repeatable ingestion and retrieval


@pytest.fixture
def client(tmp_path):
    return chromadb.PersistentClient(path=str(tmp_path / "chroma"), settings=chromadb.config.Settings(anonymized_telemetry=False))


def run(client, xml_path, embedder, force=False):
    parsed = mp.parse_xml(xml_path)
    chunks, _ = ingest.build_all(parsed, xml_path.name)
    collection, rebuilt = store.open_collection(client, embedder.name, force=force)
    return collection, store.sync(collection, chunks, embedder), chunks, rebuilt


def test_ingest_stores_every_chunk_with_metadata(client, small_xml):
    embedder = StandInEmbedder()
    collection, report, chunks, _ = run(client, small_xml, embedder)
    assert collection.count() == len(chunks) and report["added"] == len(chunks) and report["failed"] == 0
    stored = collection.get(include=["metadatas", "documents"])
    by_id = dict(zip(stored["ids"], zip(stored["documents"], stored["metadatas"])))
    for chunk in chunks:
        document, meta = by_id[chunk.id]
        assert document == chunk.document and meta == chunk.metadata
    assert all(m["language"] == "English" for _, m in by_id.values())  # the Spanish record was not stored


def test_reingestion_creates_no_duplicates_and_re_embeds_nothing(client, small_xml):
    embedder = StandInEmbedder()
    first, _, chunks, _ = run(client, small_xml, embedder)
    ids_before = sorted(first.get()["ids"])
    embedder.passage_calls.clear()
    second, report, _, rebuilt = run(client, small_xml, embedder)
    assert sorted(second.get()["ids"]) == ids_before and second.count() == len(chunks)
    assert report == {**report, "added": 0, "updated": 0, "deleted": 0, "failed": 0, "unchanged": len(chunks)}
    assert embedder.passage_calls == [] and not rebuilt


def test_changed_topic_updates_removed_topic_deletes(client, tmp_path, small_xml):
    embedder = StandInEmbedder()
    run(client, small_xml, embedder)
    changed = xml_file(tmp_path, topic_xml("101", "Alpha Topic", SUMMARY_A, also=["Alpha Also"], see=["Alpha See"], groups=["Group One"], mesh=["Mesh One"]),
                       topic_xml("102", "Beta Topic", "<p>Beta text was revised for this test.</p>"), name="mplus_topics_changed.xml")  # 103 removed
    collection, report, chunks, _ = run(client, changed, embedder)
    assert report["updated"] >= 1 and report["deleted"] == 2  # Gamma content + Gamma aliases
    assert not collection.get(where={"topic_id": "103"})["ids"]
    assert "revised" in collection.get(ids=["mplus:102:0"])["documents"][0]
    assert collection.count() == len(chunks)


def test_topic_that_shrinks_loses_its_leftover_chunks(client, tmp_path):
    embedder = StandInEmbedder()
    long_summary = "".join(f"<p>{'word ' * 120}</p>" for _ in range(6))
    run(client, xml_file(tmp_path, topic_xml("1", "Long", long_summary), name="mplus_topics_a.xml"), embedder)
    before = client.get_collection(store.COLLECTION, embedding_function=None).count()
    collection, report, chunks, _ = run(client, xml_file(tmp_path, topic_xml("1", "Long", "<p>now short</p>"), name="mplus_topics_b.xml"), embedder)
    assert before > 1 and collection.count() == len(chunks) == 1 and report["deleted"] == before - 1


def test_model_change_rebuilds_instead_of_mixing_vectors(client, small_xml):
    run(client, small_xml, StandInEmbedder())
    other = StandInEmbedder(); other.name = "TEST-ONLY-OTHER-MODEL"
    collection, report, chunks, rebuilt = run(client, small_xml, other)
    assert rebuilt and collection.metadata["model"] == "TEST-ONLY-OTHER-MODEL" and report["added"] == len(chunks)


def test_embedding_failure_is_recorded_and_stores_nothing_partial(client, small_xml):
    collection, report, chunks, _ = run(client, small_xml, _FailingPassages())
    assert report["failed"] == len(chunks) and collection.count() == 0 and report["errors"][0]["problem"].startswith("OSError")


class _FailingPassages(StandInEmbedder):
    name = "TEST-ONLY-FAILING-PASSAGES"

    def embed_passages(self, texts):
        raise OSError("simulated embedding failure")


def test_other_collections_are_untouched(client, small_xml):
    other = client.create_collection("kb_conditions", embedding_function=None, metadata={"hnsw:space": "cosine"})
    other.add(ids=["x"], documents=["keep me"], embeddings=[[0.1] * 256], metadatas=[{"a": 1}])
    run(client, small_xml, StandInEmbedder())
    run(client, small_xml, StandInEmbedder(), force=True)
    kept = client.get_collection("kb_conditions", embedding_function=None)
    assert kept.count() == 1 and kept.get(ids=["x"])["documents"] == ["keep me"]


def test_retrieval_returns_the_right_topic_with_citation_metadata(client, small_xml):
    embedder = StandInEmbedder()
    collection, *_ = run(client, small_xml, embedder)
    hits = store.search(collection, embedder.embed_queries(["Gamma placeholder text for a third topic"])[0], k=3)
    top = hits[0]
    assert top["metadata"]["title"] == "Gamma Topic" and top["metadata"]["topic_id"] == "103"
    assert top["metadata"]["url"] == "https://medlineplus.gov/t103.html" and top["metadata"]["language"] == "English" and top["metadata"]["source"] == "MedlinePlus"
    assert all(h["metadata"]["kind"] == "content" for h in hits)  # default search excludes alias chunks
    topics = store.search_topics(collection, embedder.embed_queries(["Alpha Also"])[0], k=3)
    assert topics[0]["title"] == "Alpha Topic" and topics[0]["chunk"]["metadata"]["kind"] == "aliases"
    assert len({t["topic_id"] for t in topics}) == len(topics)  # distinct topics


def test_report_counts_match_what_was_stored(client, small_xml, tmp_path):
    embedder = StandInEmbedder()
    parsed = mp.parse_xml(small_xml)
    chunks, chunk_errors = ingest.build_all(parsed, small_xml.name)
    collection, _ = store.open_collection(client, embedder.name)
    sync_report = store.sync(collection, chunks, embedder)
    report = ingest.make_report(small_xml, parsed, chunks, chunk_errors, sync_report, embedder.name, 0.1, "ingest")
    assert report["records"]["read"] == 4 and report["records"]["english_ingested"] == 3 and report["records"]["skipped_other_language"] == 1
    assert report["chunks"]["total"] == collection.count() == report["store"]["added"]
    assert report["chunks"]["content"] + report["chunks"]["aliases"] == report["chunks"]["total"] and report["errors"] == []
    json.dumps(report)  # serialisable


# ---------------------------------------------------------------- the real file (skipped when absent)

real = pytest.mark.skipif(REAL_XML is None, reason="MedlinePlus XML not in app/rag/source_documents/medlineplus")


@pytest.fixture(scope="module")
def real_parsed():
    return mp.parse_xml(REAL_XML)


@real
def test_real_file_counts_and_integrity(real_parsed):
    assert real_parsed.declared_total == sum(real_parsed.language_counts.values())
    assert real_parsed.language_counts.get("English") == len(real_parsed.topics) + len(real_parsed.errors)
    assert real_parsed.errors == []
    ids = [t.id for t in real_parsed.topics]
    assert len(ids) == len(set(ids)) and all(t.url.startswith("https://medlineplus.gov/") and t.language == "English" for t in real_parsed.topics)


@real
def test_real_file_chunks_are_sane_and_lose_nothing(real_parsed):
    chunks, errors = ingest.build_all(real_parsed, REAL_XML.name)
    assert errors == [] and len({c.id for c in chunks}) == len(chunks)
    content = [c for c in chunks if c.metadata["kind"] == "content"]
    assert all(REQUIRED <= set(c.metadata) for c in chunks)
    assert max(len(c.document) for c in content) <= mp.MAX_CHARS + mp.TAIL_SLACK and min(len(c.document) for c in content) >= 100
    for topic in real_parsed.topics[::25]:  # every 25th topic: every block of the summary is present in the chunks
        flat = re.sub(r"\s+", " ", "\n".join(c.document for c in mp.build_chunks(topic) if c.metadata["kind"] == "content"))
        assert all(text[:60] in flat for _, text in mp.html_to_blocks(topic.summary_html))


@real
def test_real_file_target_topics_exist_with_expected_vocabulary(real_parsed):
    by_title = {t.title: t for t in real_parsed.topics}
    for title in ("Diabetes", "Asthma", "Headache", "Fever", "High Blood Pressure"):
        assert title in by_title
    assert "Hypertension" in by_title["High Blood Pressure"].also_called  # there is no topic titled "Hypertension"
    assert "Hypertension" not in by_title


@real
def test_real_file_ingest_and_retrieval_plumbing(real_parsed, tmp_path):
    """Whole real file through ChromaDB with the SPELLING stand-in: proves ids, metadata and search work at full size. Not semantic evidence."""
    embedder = StandInEmbedder()
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma"), settings=chromadb.config.Settings(anonymized_telemetry=False))
    chunks, _ = ingest.build_all(real_parsed, REAL_XML.name)
    collection, _ = store.open_collection(client, embedder.name)
    report = store.sync(collection, chunks, embedder)
    assert collection.count() == len(chunks) and report["failed"] == 0
    again = store.sync(collection, chunks, embedder)
    assert again["added"] == again["updated"] == again["deleted"] == 0 and collection.count() == len(chunks)
    for query in ingest.DEFAULT_PROBE:
        topics = store.search_topics(collection, embedder.embed_queries([query])[0], k=5)
        assert topics and all(t["url"].startswith("https://medlineplus.gov/") and t["chunk"]["metadata"]["language"] == "English" for t in topics)


@real
def test_the_meaning_gate_rejects_a_spelling_only_embedder(real_parsed, tmp_path):
    """Guards the guard: the gate must FAIL for the spelling stand-in, otherwise it proves nothing about a real model."""
    embedder = StandInEmbedder()
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma"), settings=chromadb.config.Settings(anonymized_telemetry=False))
    chunks, _ = ingest.build_all(real_parsed, REAL_XML.name)
    collection, _ = store.open_collection(client, embedder.name)
    store.sync(collection, chunks, embedder)
    passed, rows = ingest.semantic_check(collection, embedder)
    assert not passed and sum(r["found"] for r in rows if r["part"] == "english") < ingest.SEMANTIC_PASS_MARK


def test_non_english_queries_are_routed_through_phase_1_not_sent_raw():
    """The gate's part B depends on phase 1 turning Roman Urdu / Urdu into the English symptom (no model needed)."""
    from app import query_understanding

    for query, expected in {"sar mein dard": "headache", "bukhar": "fever", "mujhe bukhar hai": "fever", "سر میں درد": "headache"}.items():
        assert query_understanding.understand(query).symptoms == [expected], query
