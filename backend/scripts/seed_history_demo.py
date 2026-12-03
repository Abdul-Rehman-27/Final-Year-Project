"""Optional demo MEDICAL HISTORY for the demo patients (never run automatically).

Run from /backend, AFTER `python -m scripts.seed`, `python -m scripts.seed_doctor_demo` and `python -m scripts.seed_reception_demo`:
    python -m scripts.seed_history_demo

For every demo patient below it writes a past medical history with the same fields the real workflow produces:
  * 2-3 COMPLETED past visits with the right specialist (booking number APT-xxxx, token, room, reason);
  * a prescription for each visit (Rx-xxxx, 1-3 medicine rows, instructions);
  * READY lab / radiology reports with results (LAB-xxxx / RAD-xxxx), linked to a visit;
  * diagnoses (active or resolved) and allergies (with their audit-history row), or a "no known allergies" confirmation.
Idempotent: a patient who already has a diagnosis is skipped, so it is safe to run twice. Synthetic data only.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.portal import (PortalAppointment, PortalLabReport, PortalLabTest, PortalPatientAllergy, PortalPatientAllergyHistory,
                               PortalPatientAllergyStatus, PortalPatientDiagnosis, PortalPrescription, PortalPrescriptionItem)
from app.models.user import User
from app.services.portal_core import KARACHI, assign_token

DOCTORS = {"cardio": "imran.malik@cityhospital.pk", "cardio2": "sana.malik@cityhospital.pk",
           "derm": "hina.raza@cityhospital.pk", "ortho": "bilal.hussain@cityhospital.pk"}

# visit: (doctor key, days ago, local time, reason, prescription items [(medicine, dosage, timing)], duration days, instructions,
#         lab reports [(test name, kind, results, findings, impression)])
R = lambda test, result, unit, ref, flag: {"test": test, "result": result, "unit": unit, "reference": ref, "flag": flag}
PROFILES = {
    "ayesha.khan@example.com": {
        "diagnoses": [("Essential hypertension (I10)", "active", 420, "Home BP 145/92 before treatment"),
                      ("Iron deficiency anaemia (D50.9)", "resolved", 300, "Hb 10.1 g/dL, corrected with oral iron")],
        "allergies": [("Penicillin", "Skin rash and itching", "moderate", "Reaction in 2019")],
        "visits": [
            ("cardio", 300, "10:30", "Headache and high blood pressure readings at home",
             [("Amlodipine 5 mg", "1 tablet", "Once daily in the morning"), ("Ferrous sulfate 200 mg", "1 tablet", "Twice daily after meals")],
             90, "Check blood pressure at home twice a week and keep a record.",
             [("Complete blood count", "lab", [R("Haemoglobin", "10.1", "g/dL", "12.0-15.5", "low"), R("WBC", "7.2", "x10^9/L", "4.0-11.0", "normal"),
                                               R("Platelets", "265", "x10^9/L", "150-400", "normal")], "", "Mild microcytic anaemia.")]),
            ("cardio", 120, "11:00", "Blood pressure review",
             [("Amlodipine 5 mg", "1 tablet", "Once daily in the morning")], 90, "Reduce salt. Walk 30 minutes daily.",
             [("Lipid profile", "lab", [R("Total cholesterol", "192", "mg/dL", "< 200", "normal"), R("LDL", "118", "mg/dL", "< 130", "normal"),
                                        R("HDL", "48", "mg/dL", "> 40", "normal"), R("Triglycerides", "140", "mg/dL", "< 150", "normal")], "", "Lipids within target.")]),
        ]},
    "bilal.ahmed@example.com": {
        "diagnoses": [("Type 2 diabetes mellitus (E11.9)", "active", 700, "Diagnosed on HbA1c 7.9%"),
                      ("Lumbar strain (S39.012)", "resolved", 200, "After lifting at work")],
        "allergies": [],
        "visits": [
            ("cardio2", 200, "09:30", "Diabetes follow-up and tiredness",
             [("Metformin 500 mg", "1 tablet", "Twice daily with meals")], 90, "Check fasting sugar three times a week.",
             [("HbA1c", "lab", [R("HbA1c", "7.4", "%", "< 5.7 (diabetic goal < 7.0)", "high")], "", "Fair control, above goal.")]),
            ("ortho", 190, "12:00", "Lower back pain after lifting",
             [("Ibuprofen 400 mg", "1 tablet", "Three times daily after meals for 5 days"), ("Thiocolchicoside 4 mg", "1 tablet", "Twice daily for 5 days")],
             5, "Avoid heavy lifting for two weeks. Use a warm compress.",
             [("Lumbar spine X-ray", "radiology", [], "Normal alignment. Disc spaces preserved. No fracture.", "No bony abnormality.")]),
            ("cardio2", 60, "10:00", "Diabetes review",
             [("Metformin 500 mg", "1 tablet", "Twice daily with meals"), ("Empagliflozin 10 mg", "1 tablet", "Once daily in the morning")],
             90, "Drink enough water. Report burning on passing urine.",
             [("Fasting blood sugar and renal profile", "lab", [R("Fasting glucose", "132", "mg/dL", "70-99", "high"), R("Creatinine", "0.94", "mg/dL", "0.7-1.3", "normal"),
                                                                R("Urea", "29", "mg/dL", "15-45", "normal")], "", "Kidney function normal.")]),
        ]},
    "kamran.ali@example.com": {
        "diagnoses": [("Stable angina (I20.9)", "active", 250, "Chest tightness on climbing stairs"),
                      ("Dyslipidemia (E78.5)", "active", 250, "LDL 162 mg/dL")],
        "allergies": [("Aspirin", "Stomach pain and acidity", "mild", "Tolerates with a stomach protector")],
        "visits": [
            ("cardio", 250, "10:00", "Chest tightness on exertion",
             [("Atorvastatin 40 mg", "1 tablet", "Once daily at bedtime"), ("Bisoprolol 2.5 mg", "1 tablet", "Once daily in the morning"),
              ("Nitroglycerin 0.5 mg", "1 tablet under the tongue", "Only for chest pain")], 30,
             "If chest pain lasts more than 5 minutes after one tablet, go to the emergency department.",
             [("ECG", "lab", [R("Heart rate", "78", "bpm", "60-100", "normal"), R("Rhythm", "Sinus", "", "Sinus rhythm", "normal")], "", "No acute ischaemic change."),
              ("Lipid profile", "lab", [R("Total cholesterol", "238", "mg/dL", "< 200", "high"), R("LDL", "162", "mg/dL", "< 100", "high"),
                                        R("HDL", "38", "mg/dL", "> 40", "low"), R("Triglycerides", "190", "mg/dL", "< 150", "high")], "", "High LDL; statin started.")]),
            ("cardio", 90, "11:30", "Angina follow-up",
             [("Atorvastatin 40 mg", "1 tablet", "Once daily at bedtime"), ("Bisoprolol 2.5 mg", "1 tablet", "Once daily in the morning")], 60,
             "Continue walking 20 minutes daily. Stop smoking.",
             [("Exercise stress test with echocardiogram", "radiology", [], "Good exercise tolerance. No wall-motion abnormality at peak stress.",
               "Negative for inducible ischaemia.")]),
        ]},
    "mariam.siddiqui@example.com": {
        "diagnoses": [("Atopic dermatitis (L20.9)", "active", 330, "Flares in winter"),
                      ("Vitamin D deficiency (E55.9)", "resolved", 280, "25-OH vitamin D 14 ng/mL")],
        "allergies": [("Nickel", "Itchy rash where jewellery touches the skin", "mild", "")],
        "visits": [
            ("derm", 330, "10:30", "Itchy dry patches on both arms",
             [("Hydrocortisone 1% cream", "Thin layer", "Twice daily on the patches for 7 days"), ("Cetirizine 10 mg", "1 tablet", "Once daily at night")],
             14, "Use a fragrance-free moisturiser after every bath.",
             [("25-OH vitamin D", "lab", [R("25-OH Vitamin D", "14", "ng/mL", "30-100", "low")], "", "Deficient; replacement started.")]),
            ("derm", 100, "12:00", "Eczema flare follow-up",
             [("Tacrolimus 0.03% ointment", "Thin layer", "Twice daily on the face and neck"), ("Emollient cream", "Apply freely", "Three times daily")],
             30, "Avoid hot showers and wool clothing.", []),
        ]},
    "sidra.aslam@example.com": {
        "diagnoses": [("Palpitations, benign (R00.2)", "resolved", 260, "Normal ECG and thyroid tests"),
                      ("Hypothyroidism (E03.9)", "active", 240, "TSH 8.6 mIU/L")],
        "allergies": [],
        "no_known_allergies": True,
        "visits": [
            ("cardio2", 260, "09:45", "Fast heartbeat episodes",
             [("Propranolol 10 mg", "1 tablet", "Only when palpitations, up to twice daily")], 30, "Reduce tea and coffee.",
             [("ECG", "lab", [R("Heart rate", "88", "bpm", "60-100", "normal"), R("Rhythm", "Sinus", "", "Sinus rhythm", "normal")], "", "Normal ECG."),
              ("Thyroid profile", "lab", [R("TSH", "8.6", "mIU/L", "0.4-4.0", "high"), R("Free T4", "0.8", "ng/dL", "0.9-1.7", "low")], "", "Primary hypothyroidism.")]),
            ("cardio2", 80, "10:15", "Thyroid follow-up",
             [("Levothyroxine 50 mcg", "1 tablet", "Every morning on an empty stomach")], 90, "Take it 30 minutes before breakfast.", []),
        ]},
    "usman.tariq@example.com": {
        "diagnoses": [("Osteoarthritis of the right knee (M17.11)", "active", 380, "Pain on stairs, crepitus"),
                      ("Obesity, BMI 31 (E66.9)", "active", 380, "Advised weight loss")],
        "allergies": [("Diclofenac", "Swelling of lips", "severe", "Avoid all diclofenac products")],
        "visits": [
            ("ortho", 380, "11:00", "Right knee pain for six months",
             [("Paracetamol 500 mg", "2 tablets", "Up to three times daily when needed"), ("Glucosamine 1500 mg", "1 sachet", "Once daily")],
             60, "Quadriceps exercises daily. Lose weight slowly.",
             [("Right knee X-ray", "radiology", [], "Medial joint space narrowing with small osteophytes.", "Moderate osteoarthritis of the right knee.")]),
            ("ortho", 150, "10:30", "Knee pain review",
             [("Paracetamol 500 mg", "2 tablets", "Up to three times daily when needed"), ("Topical capsaicin cream", "Thin layer", "Three times daily on the knee")],
             30, "Physiotherapy twice a week for six weeks.", []),
        ]},
    "zainab.iqbal@example.com": {
        "diagnoses": [("Acne vulgaris (L70.0)", "active", 210, "Moderate, face and back")],
        "allergies": [],
        "no_known_allergies": True,
        "visits": [
            ("derm", 210, "12:30", "Acne on the face and back",
             [("Adapalene 0.1% gel", "Pea-sized amount", "Once daily at night"), ("Clindamycin 1% lotion", "Thin layer", "Twice daily")],
             60, "Use a gentle cleanser. Do not squeeze the spots.", []),
            ("derm", 70, "11:45", "Acne review",
             [("Adapalene 0.1% gel", "Pea-sized amount", "Once daily at night"), ("Doxycycline 100 mg", "1 capsule", "Once daily after breakfast for 6 weeks")],
             42, "Use sunscreen; doxycycline makes the skin sensitive to sun.", []),
        ]},
    "hira.baig@example.com": {
        "diagnoses": [("Psoriasis vulgaris (L40.0)", "active", 400, "Plaques on elbows and scalp")],
        "allergies": [("Sulfa drugs", "Hives", "moderate", "")],
        "visits": [
            ("derm", 400, "10:00", "Scaly patches on elbows and scalp",
             [("Clobetasol 0.05% ointment", "Thin layer", "Once daily on plaques for 2 weeks"), ("Coal tar shampoo", "Wash", "Three times a week")],
             30, "Keep skin moisturised.",
             [("Liver function", "lab", [R("ALT", "24", "U/L", "7-56", "normal"), R("AST", "21", "U/L", "10-40", "normal"), R("Bilirubin", "0.6", "mg/dL", "0.1-1.2", "normal")],
               "", "Normal liver function before systemic options.")]),
            ("derm", 140, "11:00", "Psoriasis review",
             [("Calcipotriol ointment", "Thin layer", "Twice daily on plaques")], 60, "Return if plaques spread.", []),
        ]},
    "adnan.shah@example.com": {
        "diagnoses": [("Fracture of left distal radius, healed (S52.502)", "resolved", 340, "Cast for 6 weeks"),
                      ("Vitamin D insufficiency (E55.9)", "active", 330, "")],
        "allergies": [],
        "no_known_allergies": True,
        "visits": [
            ("ortho", 340, "09:30", "Fall on outstretched left hand",
             [("Paracetamol 500 mg", "2 tablets", "Every 8 hours when needed"), ("Calcium + vitamin D3", "1 tablet", "Once daily")],
             42, "Keep the cast dry. Elevate the arm.",
             [("Left wrist X-ray", "radiology", [], "Undisplaced fracture of the distal radius.", "Distal radius fracture; conservative treatment.")]),
            ("ortho", 290, "10:00", "Cast removal and wrist review",
             [("Calcium + vitamin D3", "1 tablet", "Once daily")], 60, "Wrist exercises three times a day.",
             [("Left wrist X-ray", "radiology", [], "Fracture line healed with callus.", "Healed fracture."),
              ("25-OH vitamin D", "lab", [R("25-OH Vitamin D", "24", "ng/mL", "30-100", "low")], "", "Insufficient; continue supplement.")]),
        ]},
    "faisal.mehmood@example.com": {
        "diagnoses": [("Heart failure with reduced ejection fraction (I50.2)", "active", 500, "EF 35% on echo"),
                      ("Essential hypertension (I10)", "active", 900, "")],
        "allergies": [("ACE inhibitors", "Dry cough", "mild", "Switched to an ARB")],
        "visits": [
            ("cardio", 500, "10:00", "Breathlessness and ankle swelling",
             [("Furosemide 40 mg", "1 tablet", "Once daily in the morning"), ("Losartan 25 mg", "1 tablet", "Once daily"),
              ("Carvedilol 3.125 mg", "1 tablet", "Twice daily after meals")], 30, "Weigh yourself daily; report a gain of 2 kg in 3 days.",
             [("Chest X-ray", "radiology", [], "Cardiomegaly with mild pulmonary congestion.", "Findings consistent with heart failure.")]),
            ("cardio", 200, "11:00", "Heart failure review",
             [("Furosemide 20 mg", "1 tablet", "Once daily in the morning"), ("Losartan 50 mg", "1 tablet", "Once daily"),
              ("Carvedilol 6.25 mg", "1 tablet", "Twice daily after meals")], 90, "Limit fluids to 1.5 litres a day.",
             [("Fasting blood sugar and renal profile", "lab", [R("Fasting glucose", "96", "mg/dL", "70-99", "normal"), R("Creatinine", "1.21", "mg/dL", "0.7-1.3", "normal"),
                                                                R("Potassium", "4.8", "mmol/L", "3.5-5.1", "normal")], "", "Stable renal function on treatment.")]),
            ("cardio", 45, "10:30", "Routine heart failure follow-up",
             [("Furosemide 20 mg", "1 tablet", "Once daily in the morning"), ("Losartan 50 mg", "1 tablet", "Once daily"),
              ("Carvedilol 6.25 mg", "1 tablet", "Twice daily after meals")], 90, "Continue the low-salt diet.", []),
        ]},
    "nida.javed@example.com": {
        "diagnoses": [("Contact dermatitis (L25.9)", "resolved", 160, "After a new detergent")],
        "allergies": [("Latex", "Itching and redness", "moderate", "Use latex-free gloves")],
        "visits": [
            ("derm", 160, "12:00", "Red itchy hands after a new detergent",
             [("Mometasone 0.1% cream", "Thin layer", "Once daily for 7 days"), ("Loratadine 10 mg", "1 tablet", "Once daily")], 7,
             "Stop the new detergent. Wear cotton-lined gloves.", []),
            ("derm", 130, "11:30", "Follow-up of hand rash",
             [("Emollient cream", "Apply freely", "After every hand wash")], 30, "Rash settled; continue moisturiser.", []),
        ]},
    "rabia.noor@example.com": {
        "diagnoses": [("Plantar fasciitis, right foot (M72.2)", "active", 180, "Heel pain in the morning")],
        "allergies": [],
        "no_known_allergies": True,
        "visits": [
            ("ortho", 180, "10:30", "Heel pain when getting out of bed",
             [("Naproxen 250 mg", "1 tablet", "Twice daily after meals for 10 days")], 10, "Calf stretches; wear cushioned shoes.",
             [("Right foot X-ray", "radiology", [], "Small plantar calcaneal spur.", "Calcaneal spur; plantar fasciitis likely.")]),
            ("ortho", 75, "11:00", "Heel pain review",
             [("Silicone heel cups", "1 pair", "Wear in shoes every day")], 60, "Continue stretching exercises.", []),
        ]},
    "sara.bukhari@example.com": {
        "diagnoses": [("Mitral valve prolapse, mild (I34.1)", "active", 450, "Found on echo"),
                      ("Migraine without aura (G43.0)", "active", 450, "")],
        "allergies": [("Codeine", "Nausea and vomiting", "mild", "")],
        "visits": [
            ("cardio2", 450, "10:00", "Chest discomfort and palpitations",
             [("Propranolol 20 mg", "1 tablet", "Twice daily")], 60, "Avoid caffeine. Return if fainting.",
             [("Echocardiogram", "radiology", [], "Mild prolapse of the posterior mitral leaflet, trace regurgitation. EF 62%.",
               "Mild mitral valve prolapse; no significant regurgitation.")]),
            ("cardio2", 110, "09:30", "Mitral valve prolapse follow-up",
             [("Propranolol 20 mg", "1 tablet", "Twice daily")], 90, "Yearly echo.", []),
        ]},
}


def lab_test(db, name: str, kind: str) -> PortalLabTest:
    test = db.scalar(select(PortalLabTest).where(PortalLabTest.name == name))
    if not test:
        test = PortalLabTest(name=name, kind=kind, prep_note="")
        db.add(test); db.flush()
    return test


def seed(db) -> dict:
    docs = {key: db.scalar(select(User).where(User.email == email, User.role == "doctor")) for key, email in DOCTORS.items()}
    missing = [DOCTORS[k] for k, v in docs.items() if v is None]
    if missing:
        raise SystemExit(f"Doctors missing ({', '.join(missing)}): run scripts.seed and scripts.seed_reception_demo first")
    today = datetime.now(KARACHI).date()
    counts = {"patients": 0, "visits": 0, "prescriptions": 0, "reports": 0, "diagnoses": 0, "allergies": 0}
    for email, prof in PROFILES.items():
        patient = db.scalar(select(User).where(User.email == email, User.role == "patient"))
        if not patient:
            continue
        if db.scalar(select(PortalPatientDiagnosis.id).where(PortalPatientDiagnosis.patient_id == patient.id)):
            continue   # already has a history
        counts["patients"] += 1
        first_doctor = docs[prof["visits"][0][0]]
        for name, status, days_ago, note in prof["diagnoses"]:
            db.add(PortalPatientDiagnosis(patient_id=patient.id, name=name, status=status, noted_on=today - timedelta(days=days_ago),
                                          note=note, created_by_doctor_id=first_doctor.id))
            counts["diagnoses"] += 1
        for substance, reaction, severity, note in prof["allergies"]:
            row = PortalPatientAllergy(patient_id=patient.id, substance=substance, reaction=reaction, severity=severity, note=note,
                                       created_by_doctor_id=first_doctor.id)
            db.add(row); db.flush()
            db.add(PortalPatientAllergyHistory(patient_id=patient.id, allergy_id=row.id, action="created", changed_by_doctor_id=first_doctor.id,
                                               changed_by_name=first_doctor.full_name, before=None,
                                               after={"substance": substance, "reaction": reaction, "severity": severity, "note": note}))
            counts["allergies"] += 1
        if prof.get("no_known_allergies") and not db.get(PortalPatientAllergyStatus, patient.id):
            db.add(PortalPatientAllergyStatus(patient_id=patient.id, no_known_allergies=True, confirmed_by_doctor_id=first_doctor.id))
            db.add(PortalPatientAllergyHistory(patient_id=patient.id, allergy_id=None, action="status_set", changed_by_doctor_id=first_doctor.id,
                                               changed_by_name=first_doctor.full_name, before=None, after={"no_known_allergies": True}))
        for key, days_ago, hhmm, reason, items, duration, instructions, reports in prof["visits"]:
            doctor = docs[key]
            day = today - timedelta(days=days_ago)
            starts = datetime.combine(day, time(*map(int, hhmm.split(":"))), tzinfo=KARACHI)
            a = PortalAppointment(patient_id=patient.id, doctor_id=doctor.id, starts_at=starts, status="completed", visit_status="completed",
                                  checked_in_at=starts - timedelta(minutes=10), called_at=starts, completed_at=starts + timedelta(minutes=15),
                                  reason=reason, source="portal", room_label="", duration_minutes=15)
            db.add(a); db.flush()
            a.booking_no = f"APT-{a.id:04d}"
            assign_token(db, a)
            counts["visits"] += 1
            rx = PortalPrescription(appointment_id=a.id, patient_id=patient.id, doctor_id=doctor.id, issued_on=day, duration_days=duration,
                                    status="active", instructions=instructions)
            db.add(rx); db.flush()
            rx.rx_no = f"Rx-{1000 + rx.id}"
            for pos, (medicine, dosage, timing) in enumerate(items, start=1):
                db.add(PortalPrescriptionItem(prescription_id=rx.id, position=pos, medicine=medicine, dosage=dosage, timing=timing))
            counts["prescriptions"] += 1
            for test_name, kind, results, findings, impression in reports:
                test = lab_test(db, test_name, kind)
                performed = starts + timedelta(hours=2)
                rep = PortalLabReport(test_id=test.id, test_name=test.name, kind=kind, patient_id=patient.id, requested_by_doctor_id=doctor.id,
                                      appointment_id=a.id, status="ready", scheduled_for=performed, results=results, findings=findings,
                                      impression=impression, reported_by_name="Dr. Asma Rauf (Pathology)" if kind == "lab" else "Dr. Tariq Jamil (Radiology)",
                                      performed_at=performed, notes="")
                db.add(rep); db.flush()
                rep.report_no = f"{'LAB' if kind == 'lab' else 'RAD'}-{1000 + rep.id}"
                counts["reports"] += 1
        db.commit()
    return counts


def main():
    with SessionLocal() as db:
        print("seeded medical history demo", seed(db))


if __name__ == "__main__":
    main()
