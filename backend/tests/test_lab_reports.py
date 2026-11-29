import pytest

from app.models.portal import PortalLabReport, PortalLabReportFile, PortalLabTest
from app.services.lab_reports import ReportNotReadyError, mark_report_ready, report_has_content


def make_report(world, **kw):
    pat = world.user("patient")
    test = world.db.query(PortalLabTest).first() or PortalLabTest(name="CBC", kind="lab")
    world.db.add(test); world.db.flush()
    r = PortalLabReport(test_id=test.id, test_name=test.name, kind=test.kind, patient_id=pat.id, status="requested", **kw)
    world.db.add(r); world.db.commit()
    return r


def test_empty_report_refused_and_status_unchanged(world):
    r = make_report(world)
    with pytest.raises(ReportNotReadyError):
        mark_report_ready(world.db, r)
    assert r.status == "requested"


@pytest.mark.parametrize("kw", [
    {"results": [{}]}, {"results": [""]}, {"results": [{"name": "  ", "value": ""}]},
    {"findings": "   "}, {"impression": "\n"},
])
def test_blank_content_still_refused(world, kw):
    r = make_report(world, **kw)
    with pytest.raises(ReportNotReadyError):
        mark_report_ready(world.db, r)
    assert r.status == "requested"


@pytest.mark.parametrize("kw", [
    {"results": [{"name": "Hb", "value": "13"}]}, {"findings": "Clear lungs"}, {"impression": "Normal"},
])
def test_each_content_kind_allows_ready(world, kw):
    r = make_report(world, **kw)
    mark_report_ready(world.db, r)
    world.db.commit()
    assert world.db.get(PortalLabReport, r.id).status == "ready"


def test_file_alone_allows_ready(world):
    r = make_report(world)
    assert not report_has_content(world.db, r)
    world.db.add(PortalLabReportFile(report_id=r.id, name="PA view", content_type="image/png", size=3, data=b"abc"))
    world.db.commit()
    mark_report_ready(world.db, r)
    assert r.status == "ready"
