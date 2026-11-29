"""Phase 4 portal: allergy routes, audit trail, report cards, relaxed lab access, summary timeout mapping."""
import pytest

from app.models.portal import PortalLabReport, PortalLabReportFile, PortalLabTest, PortalPatientAllergy, PortalPatientAllergyHistory
from app.services.medical_assistant_client import MedicalAssistantError, SummaryTimeoutError


@pytest.fixture()
def setup(world):
    d1 = world.doctor("Dr. One"); d2 = world.doctor("Dr. Two", department="Cardiology"); d3 = world.doctor("Dr. Three")
    pat = world.user("patient"); world.appt(pat, d1); world.appt(pat, d2)      # d1 and d2 are related, d3 is a stranger
    return world, d1, d2, d3, pat


def url(p, tail=""): return f"/api/v1/doctor/patients/{p.id}/{tail}"


def add(world, doc, pat, **body):
    body = {"substance": "Penicillin", "reaction": "rash", "severity": "moderate", **body}
    return world.client.post(url(pat, "allergies"), json=body, headers=world.headers(doc))


def history_rows(world, pat):
    world.db.expire_all()
    return world.db.query(PortalPatientAllergyHistory).filter_by(patient_id=pat.id).order_by(PortalPatientAllergyHistory.id).all()


def test_strangers_and_unrelated_doctors_get_404_on_every_route(setup):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()["id"]
    h = world.headers(d3)
    calls = [("get", "allergies", None), ("post", "allergies", {"substance": "x"}), ("patch", f"allergies/{a}", {"reaction": "y"}),
             ("put", "allergy-status", {"no_known_allergies": False}), ("get", "allergies/history", None), ("get", "report-cards", None)]
    for method, tail, body in calls:
        r = world.client.request(method.upper(), url(pat, tail), json=body, headers=h)
        assert r.status_code == 404, (method, tail)
    assert world.client.request("DELETE", url(pat, f"allergies/{a}"), json={"reason": "long enough"}, headers=h).status_code == 404


def test_patients_are_refused_on_doctor_routes(setup):
    world, d1, d2, d3, pat = setup
    assert world.client.get(url(pat, "allergies"), headers=world.headers(pat)).status_code in (403, 404)


def test_create_edit_by_other_doctor_is_recorded_with_that_doctors_id(setup):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()
    assert a["created_by_doctor_id"] == d1.id
    r = world.client.patch(url(pat, f"allergies/{a['id']}"), json={"severity": "severe"}, headers=world.headers(d2))
    assert r.status_code == 200 and r.json()["last_changed_by_doctor_id"] == d2.id and r.json()["created_by_doctor_id"] == d1.id
    last = history_rows(world, pat)[-1]
    assert last.action == "updated" and last.changed_by_doctor_id == d2.id
    assert last.before == {"severity": "moderate"} and last.after == {"severity": "severe"}


def test_every_change_writes_exactly_one_history_row(setup):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()["id"]
    assert len(history_rows(world, pat)) == 1
    world.client.patch(url(pat, f"allergies/{a}"), json={"reaction": "hives"}, headers=world.headers(d1))
    assert len(history_rows(world, pat)) == 2
    world.client.patch(url(pat, f"allergies/{a}"), json={"reaction": "hives"}, headers=world.headers(d1))   # no real change -> no row
    assert len(history_rows(world, pat)) == 2
    world.client.request("DELETE", url(pat, f"allergies/{a}"), json={"reason": "entered by mistake"}, headers=world.headers(d2))
    assert [h.action for h in history_rows(world, pat)] == ["created", "updated", "deleted"]


@pytest.mark.parametrize("reason", [None, "", "    ", "abcd", " abcd  ", 5])
def test_delete_needs_a_reason_of_5_characters_after_trimming(setup, reason):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()["id"]
    body = {} if reason is None else {"reason": reason}
    r = world.client.request("DELETE", url(pat, f"allergies/{a}"), json=body, headers=world.headers(d1))
    assert r.status_code == 422
    assert world.db.get(PortalPatientAllergy, a).deleted_at is None and len(history_rows(world, pat)) == 1


def test_delete_is_soft_hidden_from_reads_and_kept_in_history(setup):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()["id"]
    r = world.client.request("DELETE", url(pat, f"allergies/{a}"), json={"reason": "wrong patient"}, headers=world.headers(d2))
    assert r.status_code == 204
    world.db.expire_all()
    row = world.db.get(PortalPatientAllergy, a)
    assert row is not None and row.deleted_at is not None and row.deleted_by_doctor_id == d2.id and row.deletion_reason == "wrong patient"
    assert world.client.get(url(pat, "allergies"), headers=world.headers(d1)).json()["items"] == []
    top = world.client.get(url(pat, "allergies/history"), headers=world.headers(d1)).json()["items"][0]
    assert top["action"] == "deleted" and top["deleted"] is True and top["reason"] == "wrong patient"
    assert top["changed_by_name"] == d2.full_name and top["changed_by_doctor_id"] == d2.id and top["details"]["substance"] == "Penicillin"
    assert world.client.patch(url(pat, f"allergies/{a}"), json={"reaction": "x"}, headers=world.headers(d1)).status_code == 404


def test_history_shows_who_what_when_newest_first_and_both_doctors_can_read_it(setup):
    world, d1, d2, d3, pat = setup
    a = add(world, d1, pat).json()["id"]
    world.client.patch(url(pat, f"allergies/{a}"), json={"severity": "severe"}, headers=world.headers(d2))
    for doc in (d1, d2):
        items = world.client.get(url(pat, "allergies/history"), headers=world.headers(doc)).json()["items"]
        assert [i["action"] for i in items] == ["edited", "created"]
        assert items[0]["changes"] == [{"field": "severity", "from": "moderate", "to": "severe"}]
        assert items[0]["changed_by_name"] == d2.full_name and items[0]["changed_at"]


def test_doctor_name_snapshot_survives_a_rename(setup):
    world, d1, d2, d3, pat = setup
    add(world, d1, pat)
    d1.full_name = "Dr. Renamed"; world.db.commit()
    item = world.client.get(url(pat, "allergies/history"), headers=world.headers(d2)).json()["items"][0]
    assert item["changed_by_name"] == "Dr. One"


def test_no_known_allergies_rules(setup):
    world, d1, d2, d3, pat = setup
    r = world.client.put(url(pat, "allergy-status"), json={"no_known_allergies": True}, headers=world.headers(d1))
    assert r.status_code == 200 and r.json()["no_known_allergies"] is True and r.json()["status"]["confirmed_by_doctor_id"] == d1.id
    add(world, d2, pat)                                                   # adding a row clears the status
    got = world.client.get(url(pat, "allergies"), headers=world.headers(d1)).json()
    assert got["no_known_allergies"] is False and got["status"] is None and len(got["items"]) == 1
    assert [h.action for h in history_rows(world, pat)] == ["status_set", "status_cleared", "created"]
    assert world.client.put(url(pat, "allergy-status"), json={"no_known_allergies": True}, headers=world.headers(d1)).status_code == 409
    assert world.client.put(url(pat, "allergy-status"), json={"no_known_allergies": "yes"}, headers=world.headers(d1)).status_code == 422


def test_validation(setup):
    world, d1, d2, d3, pat = setup
    for body in ({}, {"substance": "  "}, {"substance": "x" * 121}, {"substance": "a", "severity": "extreme"}, {"substance": 4}):
        assert world.client.post(url(pat, "allergies"), json=body, headers=world.headers(d1)).status_code == 422


def test_logs_carry_ids_not_allergy_text(setup, caplog):
    world, d1, d2, d3, pat = setup
    with caplog.at_level("INFO", logger="allergies"):
        add(world, d1, pat, substance="Zzyzx-secret")
    assert "Zzyzx-secret" not in caplog.text and "allergy created" in caplog.text


# ---- report cards and relaxed lab access ------------------------------------------------------------------------------
def make_report(world, pat, doc, status="ready", findings="Clear", with_file=False):
    test = world.db.query(PortalLabTest).first() or PortalLabTest(name="Chest X-ray", kind="radiology")
    world.db.add(test); world.db.flush()
    r = PortalLabReport(test_id=test.id, test_name=test.name, kind=test.kind, patient_id=pat.id, requested_by_doctor_id=doc.id, status=status, findings=findings)
    world.db.add(r); world.db.flush(); r.report_no = f"RAD-{1000 + r.id}"
    if with_file:
        world.db.add(PortalLabReportFile(report_id=r.id, name="PA view", content_type="application/pdf", size=4, data=b"%PDF"))
    world.db.commit(); return r


def test_report_cards_only_ready_reports_from_any_doctor_without_file_bytes(setup):
    world, d1, d2, d3, pat = setup
    ready = make_report(world, pat, d2, with_file=True); make_report(world, pat, d2, status="requested")
    items = world.client.get(url(pat, "report-cards"), headers=world.headers(d1)).json()["items"]
    assert [i["id"] for i in items] == [ready.id] and items[0]["report_no"] == ready.report_no
    assert items[0]["files"] == [{"id": items[0]["files"][0]["id"], "kind": "pdf", "caption": "PA view"}]
    assert "data" not in str(items)


def test_ready_report_of_related_patient_readable_by_other_doctor_not_ready_or_unrelated_is_404(setup):
    world, d1, d2, d3, pat = setup
    ready = make_report(world, pat, d2, with_file=True); pending = make_report(world, pat, d2, status="requested")
    fid = world.db.query(PortalLabReportFile).first().id
    assert world.client.get(f"/api/v1/doctor/lab-reports/{ready.id}", headers=world.headers(d1)).status_code == 200
    f = world.client.get(f"/api/v1/doctor/lab-reports/{ready.id}/files/{fid}", headers=world.headers(d1))
    assert f.status_code == 200 and f.headers["content-type"] == "application/pdf" and f.headers["content-disposition"] == "inline"
    assert world.client.get(f"/api/v1/doctor/lab-reports/{pending.id}", headers=world.headers(d1)).status_code == 404
    assert world.client.get(f"/api/v1/doctor/lab-reports/{ready.id}", headers=world.headers(d3)).status_code == 404
    assert world.client.get(f"/api/v1/doctor/lab-reports/{ready.id}/files/{fid}", headers=world.headers(d3)).status_code == 404


def test_doctors_own_lab_list_stays_limited_to_their_requests(setup):
    world, d1, d2, d3, pat = setup
    make_report(world, pat, d2)
    assert world.client.get("/api/v1/doctor/lab-reports", headers=world.headers(d1)).json()["total"] == 0


# ---- summary route: timeout vs unavailable, and cards keep working ---------------------------------------------------
def test_summary_timeout_is_504_other_failure_503_and_allergies_still_load(setup, monkeypatch):
    world, d1, d2, d3, pat = setup
    add(world, d1, pat); make_report(world, pat, d2)
    import app.services.medical_assistant_client as client
    async def timeout(*a, **k): raise SummaryTimeoutError("t")
    monkeypatch.setattr(client, "summarize_patient", timeout)
    r = world.client.post(url(pat, "summary"), headers=world.headers(d1))
    assert r.status_code == 504 and r.json()["detail"] == "SUMMARY_TIMEOUT"
    assert len(world.client.get(url(pat, "allergies"), headers=world.headers(d1)).json()["items"]) == 1
    assert len(world.client.get(url(pat, "report-cards"), headers=world.headers(d1)).json()["items"]) == 1
    async def down(*a, **k): raise MedicalAssistantError("x")
    monkeypatch.setattr(client, "summarize_patient", down)
    r = world.client.post(url(pat, "summary"), headers=world.headers(d1))
    assert r.status_code == 503 and r.json()["detail"] == "SUMMARY_UNAVAILABLE"


def test_summary_response_shape_unchanged(setup, monkeypatch):
    world, d1, d2, d3, pat = setup
    import app.services.medical_assistant_client as client
    async def ok(*a, **k): return {"id": "h1", "fields": {"allergies": "Penicillin"}}
    monkeypatch.setattr(client, "summarize_patient", ok)
    body = world.client.post(url(pat, "summary"), headers=world.headers(d1)).json()
    assert set(body) == {"id", "created_at", "cached", "fields"} and body["fields"]["allergies"] == "Penicillin"


def test_summary_timeout_setting_bounds():
    from app.core.config import Settings
    assert Settings().SUMMARY_TIMEOUT_SECONDS == 300
    for bad in (0, 29, 601):
        with pytest.raises(Exception):
            Settings(SUMMARY_TIMEOUT_SECONDS=bad)


def test_client_maps_httpx_timeout_and_504_to_summary_timeout(monkeypatch):
    import asyncio, httpx
    import app.services.medical_assistant_client as client
    async def raise_timeout(*a, **k):
        try: raise httpx.ReadTimeout("slow")
        except httpx.HTTPError as exc: raise MedicalAssistantError("x") from exc
    monkeypatch.setattr(client, "request", raise_timeout)
    with pytest.raises(SummaryTimeoutError): asyncio.run(client.summarize_patient("1", "2"))
    async def raise_504(*a, **k):
        e = MedicalAssistantError("HTTP 504"); e.status_code = 504; raise e
    monkeypatch.setattr(client, "request", raise_504)
    with pytest.raises(SummaryTimeoutError): asyncio.run(client.summarize_patient("1", "2"))
    async def raise_500(*a, **k):
        e = MedicalAssistantError("HTTP 500"); e.status_code = 500; raise e
    monkeypatch.setattr(client, "request", raise_500)
    with pytest.raises(MedicalAssistantError) as info: asyncio.run(client.summarize_patient("1", "2"))
    assert not isinstance(info.value, SummaryTimeoutError)
