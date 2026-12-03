from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, String, Text, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class PortalHospitalSettings(Base):
    __tablename__ = "portal_hospital_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    name: Mapped[str] = mapped_column(String(100), default="Careon")
    address: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    open_hours: Mapped[str] = mapped_column(String(100), default="Open 24 hours")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Karachi")
    grace_minutes: Mapped[int] = mapped_column(Integer, default=5)
    emergency_number: Mapped[str] = mapped_column(String(50), default="")
    # Structured operating hours (same window every day). open_hours above stays as the derived display text.
    open_24h: Mapped[bool] = mapped_column(Boolean, default=True)
    opens_at: Mapped[str | None] = mapped_column(String(5), nullable=True)      # "HH:MM" hospital local
    closes_at: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Optional lab/radiology override; both NULL = lab follows hospital hours.
    lab_opens_at: Mapped[str | None] = mapped_column(String(5), nullable=True)
    lab_closes_at: Mapped[str | None] = mapped_column(String(5), nullable=True)


class PortalAppointment(Base):
    __tablename__ = "portal_appointments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    visit_status: Mapped[str] = mapped_column(String(20), default="scheduled")
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_no: Mapped[str | None] = mapped_column(String(16))
    token_date: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(40), default="portal")
    room_label: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    # Visit length chosen from the session's slot size when booked; NULL on legacy rows (derived from the schedule).
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Doctor-initiated cancellation record (mandatory reason).
    cancel_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancelled_by_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cancelled_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Reception check-in audit fields. NULL when not checked in at reception.
    checked_in_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    check_in_method: Mapped[str | None] = mapped_column(String(10), nullable=True)  # qr | manual | desk
    # Receptionist who booked a walk-in at the desk (source = "reception"). NULL for online / doctor bookings.
    booked_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Follow-ups (P5d): flagged + optional link to the earlier visit; doctor-direct ones record who/consent/when.
    is_followup: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    followup_of_appointment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_doctor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    patient_agreed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    agreed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        UniqueConstraint("doctor_id", "token_date", "token_no", name="uq_portal_doctor_token"),
        Index("ix_portal_appointment_doctor_starts", "doctor_id", "starts_at"),
        Index("uq_portal_active_slot", "doctor_id", "starts_at", unique=True,
              postgresql_where=text("status IN ('pending','confirmed')"), sqlite_where=text("status IN ('pending','confirmed')")),
        Index("uq_portal_one_in_progress", "doctor_id", unique=True,
              postgresql_where=text("visit_status = 'in_progress'"), sqlite_where=text("visit_status = 'in_progress'")),
    )


class PortalDoctorSchedule(Base):
    __tablename__ = "portal_doctor_schedules"
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    start_time: Mapped[str | None] = mapped_column(String(5))
    end_time: Mapped[str | None] = mapped_column(String(5))
    slot_minutes: Mapped[int] = mapped_column(Integer, default=15)
    room_label: Mapped[str] = mapped_column(String(40), default="")
    # NULL = legacy single-window row (start/end/slot/room above). A list (possibly empty) = authoritative sessions:
    # [{"start_time","end_time","slot_minutes","room_label"}]. breaks: [{"start_time","end_time"}] (each inside a session).
    sessions_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    breaks_json: Mapped[list | None] = mapped_column(JSON, nullable=True)


class PortalScheduleException(Base):
    """Date-specific override of the weekly template. One row per doctor per date.
    kind: leave (no slots) | custom_hours (replaces the template for that date) | extra_session (adds to the template)."""
    __tablename__ = "portal_schedule_exceptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))
    sessions_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    breaks_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("doctor_id", "day", name="uq_portal_exception_doctor_day"),)


class PortalRescheduleProposal(Base):
    """Doctor-proposed move of an appointment. The appointment changes ONLY when the patient accepts.
    status: pending | accepted | declined | withdrawn | superseded."""
    __tablename__ = "portal_reschedule_proposals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    appointment_id: Mapped[int] = mapped_column(ForeignKey("portal_appointments.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    original_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    proposed_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    room_label: Mapped[str] = mapped_column(String(80), default="")
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    response_note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalFollowupRecommendation(Base):
    """Doctor's follow-up recommendation (exact date+time). It is NOT an appointment until the patient accepts.
    status: pending | accepted | declined | withdrawn | superseded | expired."""
    __tablename__ = "portal_followup_recommendations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_appointment_id: Mapped[int] = mapped_column(ForeignKey("portal_appointments.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    proposed_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    room_label: Mapped[str] = mapped_column(String(80), default="")
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    response_note: Mapped[str] = mapped_column(String(300), default="")
    resulting_appointment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalNotification(Base):
    """In-app notification (bell). `kind` + `data` let the UI localise; `message` is the English fallback text."""
    __tablename__ = "portal_notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PortalPrescription(Base):
    __tablename__ = "portal_prescriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rx_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("portal_appointments.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    issued_on: Mapped[date] = mapped_column(Date)
    duration_days: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active")
    instructions: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # last edit by the doctor
    updated_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PortalPrescriptionRevision(Base):
    """One row per edit: the prescription as it was BEFORE the edit (items, duration, instructions) + who/when."""
    __tablename__ = "portal_prescription_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prescription_id: Mapped[int] = mapped_column(ForeignKey("portal_prescriptions.id", ondelete="CASCADE"), index=True)
    edited_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    previous: Mapped[dict] = mapped_column(JSON)


class PortalPrescriptionItem(Base):
    __tablename__ = "portal_prescription_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prescription_id: Mapped[int] = mapped_column(ForeignKey("portal_prescriptions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    medicine: Mapped[str] = mapped_column(String(100))
    dosage: Mapped[str] = mapped_column(String(60))
    timing: Mapped[str] = mapped_column(String(80))


class PortalLabTest(Base):
    __tablename__ = "portal_lab_tests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    prep_note: Mapped[str] = mapped_column(String(500), default="")


class PortalLabReport(Base):
    __tablename__ = "portal_lab_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_no: Mapped[str | None] = mapped_column(String(32), unique=True)
    test_id: Mapped[int] = mapped_column(ForeignKey("portal_lab_tests.id"), index=True)
    test_name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    requested_by_doctor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)  # NULL = booked by the patient
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("portal_appointments.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="requested")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str] = mapped_column(String(500), default="")
    results: Mapped[list] = mapped_column(JSON, default=list)
    findings: Mapped[str] = mapped_column(Text, default="")
    impression: Mapped[str] = mapped_column(Text, default="")
    comments: Mapped[str] = mapped_column(Text, default="")
    reported_by_name: Mapped[str | None] = mapped_column(String(100))
    technique: Mapped[str] = mapped_column(Text, default="")
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # radiology performed / lab sample collected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PortalLabReportFile(Base):
    __tablename__ = "portal_lab_report_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("portal_lab_reports.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class PortalClinicalSummary(Base):
    __tablename__ = "portal_clinical_summaries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("portal_appointments.id"), index=True)
    source_hash: Mapped[str] = mapped_column(String(64), index=True)
    fields: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PortalPatientAllergy(Base):
    """One allergy of a patient, edited by related doctors. Never physically removed: delete sets deleted_at."""
    __tablename__ = "portal_patient_allergies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    substance: Mapped[str] = mapped_column(String(120))
    reaction: Mapped[str] = mapped_column(String(200), default="")
    severity: Mapped[str] = mapped_column(String(20), default="")          # "", mild, moderate, severe
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by_doctor_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_by_doctor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_doctor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deletion_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PortalPatientAllergyStatus(Base):
    """'No known allergies' confirmation. Row exists only while the doctor's confirmation stands."""
    __tablename__ = "portal_patient_allergy_status"
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    no_known_allergies: Mapped[bool] = mapped_column(Boolean, default=True)
    confirmed_by_doctor_id: Mapped[int] = mapped_column(Integer)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PortalPatientAllergyHistory(Base):
    """Append-only audit trail. No route or code path updates or deletes these rows."""
    __tablename__ = "portal_patient_allergy_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    allergy_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(20))   # created, updated, deleted, status_set, status_cleared
    changed_by_doctor_id: Mapped[int] = mapped_column(Integer)
    changed_by_name: Mapped[str] = mapped_column(String(100))   # snapshot: stays readable if the name changes later
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PortalPatientDiagnosis(Base):
    """A current or past diagnosis typed by a doctor for a patient. Never physically removed: delete sets deleted_at."""
    __tablename__ = "portal_patient_diagnoses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")        # active, resolved
    noted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by_doctor_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_by_doctor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class PortalCheckinScan(Base):
    """Audit every reception scan or manual check-in attempt, including failures."""
    __tablename__ = "portal_checkin_scans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    receptionist_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    raw_input: Mapped[str] = mapped_column(String(200), default="")
    method: Mapped[str] = mapped_column(String(10), default="qr")
    result: Mapped[str] = mapped_column(String(20))
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("portal_appointments.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)
