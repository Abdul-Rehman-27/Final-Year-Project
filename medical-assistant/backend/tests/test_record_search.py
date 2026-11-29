"""Phase 6: vector search with isolation. Real ChromaDB, stand-in embedder (plumbing only; semantic quality needs the real model).

Required by the plan: patient A cannot read patient B's records through a crafted query or crafted tool arguments; an empty patient filter is
refused; a hit whose row now belongs to someone else / is not ready / is deleted is dropped; ID-shaped queries never reach the vector store;
collections are not mixed; logs hold no query text."""
import asyncio
import logging
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDICAL_ASSISTANT_DB", str(Path(tempfile.mkdtemp()) / "test.sqlite3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from sqlalchemy import text

from app import record_search, tools
from app.agent import AgentContext, ToolCall, clean_args
from app.rag import records_store, vector_store
from app.rag.records_store import EmptyPatientFilter, RecordIndex, looks_like_id, sync_doctors, sync_records
from app.record_search import RecordSearch
from rag_test_embedder import BrokenEmbedder, StandInEmbedder
from test_records import PATIENT, ctx, world  # noqa: F401  (world is a fixture)


class SpyCollection:
    """Counts the queries that reach the real collection."""
    def __init__(self, inner):
        self.inner, self.queries = inner, 0

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def query(self, *args, **kwargs):
        self.queries += 1
        self.last_where = kwargs.get("where")
        return self.inner.query(*args, **kwargs)


@pytest.fixture
def stack(world, tmp_path):  # noqa: F811
    embedder = StandInEmbedder()
    index = RecordIndex(vector_store.open_client(tmp_path / "chroma"), embedder)
    sync_records(world["connector"], index)
    sync_doctors(world["connector"], index)
    search = RecordSearch(world["connector"], index, max_results=5, min_score=0.0)
    return {**world, "index": index, "embedder": embedder, "search": search}


def tool_map(stack, portal_on=True, search=True):
    return {t.name: t for t in tools.build_tools(connector=stack["connector"], portal_on=portal_on, search=stack["search"] if search else None)}


def run(tool, context=None, **args):
    return asyncio.run(tool.run(context or ctx(), **args))


def exec_sql(stack, sql, **params):
    with stack["engine"].begin() as c:
        c.execute(text(sql), params)


def shown(result):
    return result.get("shown_to_patient", "") + str(result.get("matches", ""))


# ------------------------------------------------------------ what is indexed
def test_only_patient_visible_records_are_indexed(stack):
    refs = set(stack["index"].stored_records())
    assert "lab:4" not in refs                                  # requested, not ready
    assert {"lab:1", "lab:2", "lab:3", "lab:5", "lab:6", "lab:7", "rx:1", "rx:2", "rx:3"} == refs
    items = stack["connector"].searchable_records()
    blob = " ".join(i["text"] for i in items)
    for secret in ("Penicillin", "Peanuts", "HISTORY-SECRET", "SECRET-BYTES", "private note", "entered by mistake"):
        assert secret not in blob                               # allergies, history, file bytes, deletion reasons never indexed


def test_chroma_holds_vectors_ids_and_three_metadata_fields_no_text(stack):
    got = stack["index"].records.get(include=["documents", "metadatas"])
    assert all(d is None for d in got["documents"])             # no record text stored in the vector store
    assert all(set(m) == {"patient_id", "kind", "ref", "h"} for m in got["metadatas"])


# ------------------------------------------------------------ isolation (required tests)
def test_patient_a_cannot_get_patient_b_records_with_a_crafted_query(stack):
    tool = tool_map(stack)["search_my_records"]
    for query in ("Other patient CBC", "OtherMed daily", "hemoglobin white cells blood count"):
        result = run(tool, query=query)                         # patient 99; patient 55 owns lab:5 and rx:3 with matching text
        out = shown(result)
        assert "LAB-0005" not in out and "RX-0003" not in out and "Other patient" not in out and "OtherMed" not in out
        assert all(m["id"] not in (5,) or m["kind"] != "lab" for m in result.get("matches", []))


def test_crafted_tool_arguments_cannot_change_the_patient(stack):
    spec = tool_map(stack)["search_my_records"]
    cleaned, dropped = clean_args(spec, {"query": "Other patient CBC", "patient_id": 55, "patient": "55", "filter": {"patient_id": "55"}})
    assert cleaned == {"query": "Other patient CBC"} and dropped == 3
    seen = {}
    real = stack["index"].query_patient

    def spy(patient_id, vector, k=8):
        seen["patient"] = patient_id
        return real(patient_id, vector, k)
    stack["index"].query_patient = spy
    run(spec, **cleaned)
    assert seen["patient"] == PATIENT                           # from the server's context, not from the arguments


@pytest.mark.parametrize("bad", [None, "", " ", "abc", "0", "-1", True, 0, "1; DROP", "1 OR 1=1"])
def test_empty_or_invalid_patient_filter_is_refused_before_any_query(stack, bad):
    calls = {"n": 0}
    real_collection = stack["index"]._collection

    def counting(name):
        collection = SpyCollection(real_collection(name))
        calls["spy"] = collection
        return collection
    stack["index"]._collection = counting
    with pytest.raises(EmptyPatientFilter):
        stack["index"].query_patient(bad, stack["embedder"].embed_queries(["chest"])[0])
    assert "spy" not in calls                                   # the collection was not even opened


def test_the_patient_filter_is_always_sent_to_the_store(stack):
    seen = {}
    real_collection = stack["index"]._collection

    def counting(name):
        collection = SpyCollection(real_collection(name))
        seen[name] = collection
        return collection
    stack["index"]._collection = counting
    run(tool_map(stack)["search_my_records"], query="blood count")
    assert seen[records_store.RECORDS_COLLECTION].last_where == {"patient_id": str(PATIENT)}


def test_store_hit_with_wrong_patient_metadata_is_dropped(stack):
    class Lying:
        """A store that ignores the filter and returns patient 55's vector."""
        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def query(self, **kwargs):
            kwargs.pop("where", None)
            return self.inner.query(**kwargs)
    real_collection = stack["index"]._collection
    stack["index"]._collection = lambda name: Lying(real_collection(name))
    got = stack["index"].query_patient(PATIENT, stack["embedder"].embed_queries(["Other patient CBC LAB-0005"])[0], k=20)
    assert got["dropped"] >= 1 and all(h["ref"] not in ("lab:5", "rx:3") for h in got["hits"])


def test_hits_that_no_longer_pass_the_database_check_are_dropped(stack):
    # the index still holds all of these (no re-sync); the database has moved on
    exec_sql(stack, "UPDATE portal_lab_reports SET patient_id = 55 WHERE id = 1")          # now someone else's
    exec_sql(stack, "UPDATE portal_lab_reports SET status = 'requested' WHERE id = 6")     # no longer ready
    exec_sql(stack, "DELETE FROM portal_prescriptions WHERE id = 2")                       # deleted
    tool = tool_map(stack)["search_my_records"]
    result = run(tool, query="blood count ultrasound liver ibuprofen amoxicillin paracetamol")
    ids = {(m["kind"], m["id"]) for m in result["matches"]}
    assert ("lab", 1) not in ids and ("lab", 6) not in ids and ("rx", 2) not in ids
    assert "LAB-0001" not in shown(result) and "RAD-0006" not in shown(result) and "RX-0002" not in shown(result)


def test_text_for_the_patient_comes_from_the_database_not_the_index(stack):
    exec_sql(stack, "UPDATE portal_lab_reports SET test_name = 'Renamed panel' WHERE id = 1")
    result = run(tool_map(stack)["search_my_records"], query="CBC hemoglobin WBC")
    out = shown(result)
    assert "Renamed panel" in out and "LAB-0001" in out


# ------------------------------------------------------------ ids and names never reach the vector store
@pytest.mark.parametrize("query", ["LAB-0001", "show me RAD-0002", "RX 0002", "rx2", "#123", "booking 4821", "report 12", "prescription number 5", "4821", "TK-20481", "lab_0001"])
def test_id_shaped_queries_never_reach_the_vector_store(stack, query):
    assert looks_like_id(query)
    stack["index"].query_patient = lambda *a, **k: pytest.fail("the vector store was queried for an id")
    result = run(tool_map(stack)["search_my_records"], query=query)
    assert result["error"] == "use_exact_lookup"
    assert stack["embedder"].query_calls == []                  # not even embedded


@pytest.mark.parametrize("query", ["the report about my chest", "something I was prescribed for sugar", "blood test from last month", "x-ray of my knee"])
def test_meaning_queries_are_not_mistaken_for_ids(query):
    assert not looks_like_id(query)


def test_doctor_names_do_not_use_the_doctor_vector_search(stack):
    assert stack["search"].search_doctors("RX-0001") == [] and stack["search"].search_doctors("") == []
    assert stack["embedder"].query_calls == []
    assert "find_doctors" in tool_map(stack)                    # names stay with the SQL lookup


# ------------------------------------------------------------ collections
def test_collections_are_separate_and_never_mixed(stack):
    records_ids, doctor_ids = set(stack["index"].records.get(include=[])["ids"]), set(stack["index"].doctors.get(include=[])["ids"])
    assert records_ids and doctor_ids and not records_ids & doctor_ids
    assert all(r.startswith(("lab:", "rx:")) for r in records_ids) and all(d.startswith("doc:") for d in doctor_ids)
    vector = stack["embedder"].embed_queries(["cardiology Sana Malik chest hemoglobin"])[0]
    assert all(h["ref"].startswith("doc:") for h in stack["index"].query_doctors(vector))
    assert all(h["ref"].startswith(("lab:", "rx:")) for h in stack["index"].query_patient(PATIENT, vector)["hits"])
    assert records_store.RECORDS_COLLECTION != records_store.DOCTORS_COLLECTION != vector_store.COLLECTION


def test_doctor_directory_holds_public_data_only(stack):
    got = stack["index"].doctors.get(include=["documents", "metadatas"])
    assert all(d is None for d in got["documents"]) and all(set(m) == {"ref", "kind", "h"} for m in got["metadatas"])
    assert stack["index"].stored_doctors() == {"doc:10"}        # off duty, inactive and no-department doctors are not bookable, so not indexed


def test_doctor_search_returns_live_bookable_doctors_only(stack):
    tool = tool_map(stack)["search_doctors"]
    result = run(tool, query="Cardiology Cardiologist")
    assert [d["name"] for d in result["doctors"]] == ["Dr. Sana Malik"]
    assert tools.doctor_cards([ToolCall("search_doctors", True, result)])[0]["id"] == 10      # same card path as find_doctors
    exec_sql(stack, "UPDATE users SET is_active = 0 WHERE id = 10")                           # the vector is stale, the live list decides
    assert run(tool, query="Cardiology Cardiologist")["doctors"] == []


# ------------------------------------------------------------ sync
def test_sync_is_idempotent_and_removes_what_is_no_longer_visible(stack):
    again = sync_records(stack["connector"], stack["index"])
    assert again["upserted"] == 0 and again["removed"] == 0     # unchanged content is not re-embedded
    exec_sql(stack, "UPDATE portal_lab_reports SET status = 'cancelled' WHERE id = 2")
    exec_sql(stack, "DELETE FROM portal_prescriptions WHERE id = 1")
    result = sync_records(stack["connector"], stack["index"])
    assert result["removed"] == 2 and "lab:2" not in stack["index"].stored_records() and "rx:1" not in stack["index"].stored_records()


def test_sync_one_patient_touches_only_that_patient(stack):
    exec_sql(stack, "UPDATE portal_lab_reports SET comments = 'changed' WHERE id = 5")      # patient 55
    exec_sql(stack, "UPDATE portal_lab_reports SET status = 'cancelled' WHERE id = 1")      # patient 99
    result = sync_records(stack["connector"], stack["index"], patient_id=99)
    stored = stack["index"].stored_records()
    assert result["removed"] == 1 and "lab:1" not in stored and "lab:5" in stored
    assert stack["index"].stored_records(55)["lab:5"]["h"] != records_store.content_hash("x")


# ------------------------------------------------------------ logging
def test_logs_contain_counts_only_never_query_or_record_text(stack, caplog):
    caplog.set_level(logging.DEBUG)
    run(tool_map(stack)["search_my_records"], query="ZEBRAQUERYWORD hemoglobin amoxicillin")
    run(tool_map(stack)["search_my_records"], query="LAB-0001")
    run(tool_map(stack)["search_doctors"], query="ZEBRAQUERYWORD cardiology")
    sync_records(stack["connector"], stack["index"])
    out = caplog.text
    assert "record_search" in out and "doctor_search" in out
    for secret in ("ZEBRAQUERYWORD", "hemoglobin", "Hemoglobin", "amoxicillin", "Amoxicillin", "LAB-0001", "Penicillin"):
        assert secret not in out


# ------------------------------------------------------------ wiring
def test_search_tools_are_offered_only_when_search_exists_and_mode_allows(stack):
    assert not {"search_my_records", "search_doctors"} & set(tool_map(stack, search=False))
    assert {"search_my_records", "search_doctors"} <= set(tool_map(stack))
    standalone = tool_map(stack, portal_on=False)
    assert "search_doctors" in standalone and "search_my_records" not in standalone       # own records need the verified portal patient
    assert "search_my_records" not in {t.name for t in tools.build_tools(connector=HospitalConnectorOff(), portal_on=True, search=stack["search"])}


class HospitalConnectorOff:
    configured = False


def test_a_search_result_is_shown_from_the_server_text_and_counts_as_a_fact_tool(stack):
    result = run(tool_map(stack)["search_my_records"], query="blood count hemoglobin")
    call = ToolCall("search_my_records", True, result)
    reply = tools.assemble_reply({"type": "message", "message": "Here is what I found."}, [call], True)
    assert reply["message"] == result["shown_to_patient"] and "LAB-0001" in reply["message"]
    assert not tools.ungrounded_facts({"type": "message", "message": "It was 10:30"}, [call])


def test_no_match_gives_a_fixed_message_in_each_language(stack):
    stack["search"].min_score = 0.999
    for language in ("english", "urdu", "roman"):
        result = run(tool_map(stack)["search_my_records"], ctx(language=language), query="completely unrelated words")
        assert result["matches"] == [] and result["shown_to_patient"]
    assert run(tool_map(stack)["search_my_records"], query="completely unrelated words")["shown_to_patient"].startswith("I could not find")


def test_result_count_is_capped(stack):
    stack["search"].max_results = 2
    assert len(run(tool_map(stack)["search_my_records"], query="report prescription blood x-ray")["matches"]) <= 2


def test_model_failure_gives_not_available_not_a_guess(stack):
    stack["index"].embedder = BrokenEmbedder()
    assert run(tool_map(stack)["search_my_records"], query="my chest report") == {"error": "not_available"}
    assert run(tool_map(stack)["search_doctors"], query="heart doctor") == {"error": "not_available"}


def test_empty_query_and_missing_patient(stack):
    assert run(tool_map(stack)["search_my_records"], query="   ") == {"error": "empty_query"}
    no_patient = AgentContext(patient_id="", conversation_id="c")
    assert run(tool_map(stack)["search_my_records"], no_patient, query="chest") == {"error": "not_available"}


def test_service_is_off_unless_enabled(monkeypatch, world):  # noqa: F811
    assert record_search.get_search_service(world["connector"]) is None
    monkeypatch.setattr(record_search.settings, "RECORD_SEARCH_ENABLED", True)
    monkeypatch.setattr(record_search, "_cache", {})
    monkeypatch.setattr(record_search, "build_search_service", lambda connector: None)
    assert record_search.get_search_service(world["connector"]) is None       # not installed: tools simply not offered


def test_test_only_embedder_is_refused_outside_pytest(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    with pytest.raises(RuntimeError):
        RecordIndex(vector_store.open_client(tmp_path / "c2"), StandInEmbedder())
