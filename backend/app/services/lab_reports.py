"""Lab report status rules.

`mark_report_ready` is the only function that should set a lab report to
"ready". A report with no results, no findings, no impression and no
attached file would show the patient an empty "ready" report, so it is refused.
Any route that saves results must call this function (it does not commit; the
caller commits).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.portal import PortalLabReport, PortalLabReportFile


class ReportNotReadyError(ValueError):
    """The report has no content, so it cannot be marked ready."""


def _has_text(value) -> bool:
    return bool(value is not None and str(value).strip())


def _has_results(results) -> bool:
    """True when `results` holds at least one entry that is not empty."""
    if not results:
        return False
    for item in results:
        if isinstance(item, dict):
            if any(_has_text(v) for v in item.values()):
                return True
        elif _has_text(item):
            return True
    return False


def report_has_content(db: Session, report: PortalLabReport) -> bool:
    if _has_results(report.results) or _has_text(report.findings) or _has_text(report.impression):
        return True
    if report.id is None:
        return False
    file_id = db.scalar(select(PortalLabReportFile.id).where(PortalLabReportFile.report_id == report.id).limit(1))
    return file_id is not None


def mark_report_ready(db: Session, report: PortalLabReport) -> PortalLabReport:
    """Set status to "ready", or raise ReportNotReadyError if the report is empty."""
    if not report_has_content(db, report):
        raise ReportNotReadyError("A report needs results, findings, an impression or a file before it is ready.")
    report.status = "ready"
    db.flush()
    return report
