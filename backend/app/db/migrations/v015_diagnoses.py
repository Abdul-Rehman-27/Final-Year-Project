"""Doctor-typed diagnoses: creates `portal_patient_diagnoses` (idempotent; touches no existing table)."""
from app.models.portal import PortalPatientDiagnosis


def upgrade(engine):
    PortalPatientDiagnosis.__table__.create(bind=engine, checkfirst=True)
