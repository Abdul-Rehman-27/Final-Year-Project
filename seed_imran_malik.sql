-- =====================================================================================================
-- CityHospital seed: Muhammad Imran Malik (from Patient_Profile_Imran_Malik_PK.pdf, synthetic data)
-- Target: PostgreSQL, database `cityhospital` (the API database, NOT `medical_assistant`).
-- Run:    psql "postgresql://cityhospital:cityhospital@localhost:5432/cityhospital" -f seed_imran_malik.sql
--
-- Properties
--   * One transaction: any error, or any failed self-check at the bottom, rolls EVERYTHING back.
--   * Idempotent: safe to run twice (every insert is guarded; the second run changes nothing).
--   * Lab data (catalogue, reports, results) is written here, in the backend/database only. There is
--     no lab role and no lab-entry screen in the app, so nothing in the frontend is touched.
--   * Numbers follow the app's own rules: APT-{id:04d}, Rx-{1000+id}, LAB-/RAD-{1000+id}.
--     (PDF refs APT-1001..1005 / RX-2001..2003 / LAB-3001.. are mapped by date, see comments.)
--
-- PRE-REQUISITES: the API has been started once (schema/migrations applied) and `python -m scripts.seed`
-- has created the doctor account. The doctor below must exist; change the email if yours differs.
-- =====================================================================================================
BEGIN;

CREATE TEMP TABLE seed_ctx (patient_id int, doctor_id int, doctor_name text) ON COMMIT DROP;

-- ---- 0. Pre-flight: fail early with a readable message -------------------------------------------
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['users','portal_appointments','portal_prescriptions','portal_prescription_items',
                           'portal_lab_tests','portal_lab_reports','portal_patient_allergies',
                           'portal_patient_allergy_history','portal_patient_diagnoses','admin_staff_profiles','admin_departments']
  LOOP
    IF to_regclass('public.' || t) IS NULL THEN
      RAISE EXCEPTION 'Table % is missing. Start the API once so the migrations run, then retry.', t;
    END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM users WHERE role = 'doctor' AND email = 'imran.malik@cityhospital.pk') THEN
    RAISE EXCEPTION 'Doctor imran.malik@cityhospital.pk not found. Run "python -m scripts.seed" or edit the email in this script.';
  END IF;
END $$;

-- ---- 1. Patient account (users) --------------------------------------------------------------------
-- Only the columns the schema has: name, email, phone, DOB, gender. Phone is stored the way the app
-- normalises it (+923XXXXXXXXX, no dashes). Password = Patient@12345 (same as SEED_DEMO_PATIENT_PASSWORD),
-- stored as a bcrypt hash. Change it after first login.
INSERT INTO users (full_name, email, password_hash, role, phone, date_of_birth, gender, is_active, created_at)
VALUES ('Muhammad Imran Malik', 'imran.malik@example.com',
        '$2b$12$lmsb4/n7lkgI.Mc69hj0puL0.b.RVPubXmZl4DX4mPzZ7YbHK/wW6',
        'patient', '+923005550142', DATE '1972-03-09', 'male', true, now())
ON CONFLICT (email, role) DO NOTHING;

INSERT INTO seed_ctx (patient_id, doctor_id, doctor_name)
SELECT p.id, d.id, d.full_name
FROM users p, users d
WHERE p.email = 'imran.malik@example.com' AND p.role = 'patient'
  AND d.email = 'imran.malik@cityhospital.pk' AND d.role = 'doctor';

-- ---- 2. Appointments (PDF "Visits and appointments") -----------------------------------------------
-- Times are Asia/Karachi (+05:00). Past visits = completed; APT-1005 (14-Dec-2026) = confirmed.
-- Written directly (the booking service refuses past times); same fields the doctor workflow leaves.
INSERT INTO portal_appointments (patient_id, doctor_id, starts_at, status, visit_status, source, room_label, reason, created_at)
SELECT c.patient_id, c.doctor_id, v.starts_at, v.status, v.visit_status, 'portal', '', v.reason, LEAST(v.starts_at, now())
FROM seed_ctx c
CROSS JOIN (VALUES
  (TIMESTAMPTZ '2025-11-18 17:00:00+05', 'completed', 'completed', 'Three-monthly diabetes and blood pressure review'),                    -- APT-1001
  (TIMESTAMPTZ '2026-02-10 17:30:00+05', 'completed', 'completed', 'Annual diabetic check-up and eye review'),                             -- APT-1002
  (TIMESTAMPTZ '2026-08-18 18:00:00+05', 'completed', 'completed', 'Burning in feet and rising sugar readings'),                           -- APT-1003
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', 'completed', 'completed', 'Chest heaviness on climbing stairs and tiredness for 2 weeks'),        -- APT-1004
  (TIMESTAMPTZ '2026-12-14 17:00:00+05', 'confirmed', 'scheduled', 'Follow-up with stress test results')                                    -- APT-1005
) AS v(starts_at, status, visit_status, reason)
WHERE NOT EXISTS (SELECT 1 FROM portal_appointments a
                  WHERE a.patient_id = c.patient_id AND a.doctor_id = c.doctor_id AND a.starts_at = v.starts_at);

UPDATE portal_appointments a SET booking_no = 'APT-' || lpad(a.id::text, 4, '0')
FROM seed_ctx c WHERE a.patient_id = c.patient_id AND a.booking_no IS NULL;

-- Tokens, same rule as services/portal_core.assign_token: first letter of the doctor's department
-- ('A' if none) + '-' + 2-digit per-doctor/per-day sequence.
DO $$
DECLARE r record; letter text; seq int; d date;
BEGIN
  FOR r IN SELECT a.id, a.doctor_id, a.starts_at FROM portal_appointments a
           JOIN seed_ctx c ON a.patient_id = c.patient_id WHERE a.token_no IS NULL ORDER BY a.starts_at
  LOOP
    d := (r.starts_at AT TIME ZONE 'Asia/Karachi')::date;
    SELECT coalesce(nullif(upper(left(trim(dep.name), 1)), ''), 'A') INTO letter
    FROM (SELECT 1) one
    LEFT JOIN admin_staff_profiles sp ON sp.user_id = r.doctor_id
    LEFT JOIN admin_departments dep ON dep.id = sp.department_id;
    SELECT coalesce(max(split_part(token_no, '-', 2)::int), 0) + 1 INTO seq
    FROM portal_appointments WHERE doctor_id = r.doctor_id AND token_date = d AND token_no ~ '^[A-Z]-[0-9]+$';
    UPDATE portal_appointments SET token_date = d, token_no = letter || '-' || lpad(seq::text, 2, '0') WHERE id = r.id;
  END LOOP;
END $$;

-- ---- 3. Allergies (+ the append-only history row the app writes on create) -------------------------
-- Severity is lower-case (mild|moderate|severe). The patient has allergies, so no "no known allergies" row.
INSERT INTO portal_patient_allergies (patient_id, substance, reaction, severity, note, created_by_doctor_id, created_at)
SELECT c.patient_id, v.substance, v.reaction, v.severity, v.note, c.doctor_id, now()
FROM seed_ctx c
CROSS JOIN (VALUES
  ('Diclofenac (Voltaren and other NSAIDs)', 'Hives and lip swelling',                   'moderate', 'Avoid all NSAIDs; also relevant because of kidney disease'),
  ('Penicillin / Amoxicillin',               'Skin rash',                                'moderate', 'Reaction in 2003 after Augmentin'),
  ('Ciprofloxacin',                          'Tendon pain in both heels',                'mild',     'Avoid fluoroquinolones where possible'),
  ('House dust and seasonal pollen',         'Sneezing, watery eyes, nasal congestion',  'mild',     'Worse in spring (Feb-Apr)')
) AS v(substance, reaction, severity, note)
WHERE NOT EXISTS (SELECT 1 FROM portal_patient_allergies x
                  WHERE x.patient_id = c.patient_id AND x.substance = v.substance AND x.deleted_at IS NULL);

INSERT INTO portal_patient_allergy_history (patient_id, allergy_id, action, changed_by_doctor_id, changed_by_name, changed_at, after)
SELECT al.patient_id, al.id, 'created', c.doctor_id, c.doctor_name, now(),
       json_build_object('substance', al.substance, 'reaction', al.reaction, 'severity', al.severity, 'note', al.note)
FROM portal_patient_allergies al JOIN seed_ctx c ON c.patient_id = al.patient_id
WHERE al.deleted_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM portal_patient_allergy_history h WHERE h.allergy_id = al.id AND h.action = 'created');

-- ---- 4. Diagnoses (PDF "Diagnoses" table; status active|resolved) ----------------------------------
INSERT INTO portal_patient_diagnoses (patient_id, name, status, noted_on, note, created_by_doctor_id, created_at)
SELECT c.patient_id, v.name, v.status, v.noted_on, v.note, c.doctor_id, now()
FROM seed_ctx c
CROSS JOIN (VALUES
  ('Type 2 diabetes mellitus (E11.9)',                          'active',   DATE '2014-07-12', 'Found on fasting glucose 238 mg/dL. HbA1c 8.1% now, above target.'),
  ('Essential hypertension (I10)',                              'active',   DATE '2015-01-20', 'Home BP often 140-150/90 on telmisartan'),
  ('Dyslipidemia, high LDL and triglycerides (E78.2)',          'active',   DATE '2015-01-20', 'On atorvastatin 40 mg'),
  ('Obesity class I, BMI 30.4 (E66.9)',                         'active',   DATE '2017-05-02', 'Central obesity, waist 104 cm'),
  ('Early diabetic nephropathy, CKD stage 2 (E11.21 / N18.2)',  'active',   DATE '2025-03-18', 'eGFR 78, urine ACR 52 mg/g'),
  ('Non-alcoholic fatty liver disease (K76.0)',                 'active',   DATE '2019-09-10', 'Grade 2 fatty liver on ultrasound; ALT mildly raised'),
  ('Vitamin D deficiency (E55.9)',                              'active',   DATE '2023-02-14', '25-OH vitamin D 18 ng/mL'),
  ('GERD (K21.9)',                                              'active',   DATE '2018-08-22', 'Controlled with esomeprazole'),
  ('Chronic hepatitis C, genotype 3 (B18.2)',                   'resolved', DATE '2018-06-04', 'Treated with sofosbuvir + daclatasvir for 12 weeks in 2019; sustained virologic response confirmed'),
  ('Pulmonary tuberculosis (A15.0)',                            'resolved', DATE '1994-09-15', 'Completed 6-month DOTS course; no residual lung damage on recent X-ray'),
  ('Typhoid fever (A01.0)',                                     'resolved', DATE '2021-08-03', 'Treated as outpatient with azithromycin')
) AS v(name, status, noted_on, note)
WHERE NOT EXISTS (SELECT 1 FROM portal_patient_diagnoses x
                  WHERE x.patient_id = c.patient_id AND x.name = v.name AND x.deleted_at IS NULL);

-- ---- 5. Prescriptions and items (PDF RX-2001 / RX-2002 / RX-2003) ----------------------------------
-- Limits enforced by the API: 1-10 items, medicine <=100, dosage <=60, timing <=80, duration 1-365.
-- RX-2001/2002 are stored as 'completed' (their duration has ended); RX-2003 is 'active' (30 days from 23-Nov-2026).
INSERT INTO portal_prescriptions (appointment_id, patient_id, doctor_id, issued_on, duration_days, status, instructions, created_at)
SELECT a.id, c.patient_id, c.doctor_id, v.issued_on, v.duration_days, v.status, v.instructions, a.starts_at
FROM seed_ctx c
CROSS JOIN (VALUES
  (TIMESTAMPTZ '2025-11-18 17:00:00+05', DATE '2025-11-18',  90, 'completed',
   'Continue same medicines. Check fasting sugar daily and bring the diary.'),
  (TIMESTAMPTZ '2026-08-18 18:00:00+05', DATE '2026-08-18',  60, 'completed',
   'Added kidney-protective tablet. Drink adequate water, report genital itching or burning urine.'),
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', DATE '2026-11-23',  30, 'active',
   'Place nitroglycerin under the tongue only for chest pain; if pain lasts more than 5 minutes after the first tablet, go to the nearest emergency department. Avoid heavy exertion until the stress test.')
) AS v(appt_start, issued_on, duration_days, status, instructions)
JOIN portal_appointments a ON a.patient_id = c.patient_id AND a.doctor_id = c.doctor_id AND a.starts_at = v.appt_start
WHERE NOT EXISTS (SELECT 1 FROM portal_prescriptions p WHERE p.appointment_id = a.id)
ORDER BY v.issued_on;     -- ids (and so Rx numbers) follow the calendar

UPDATE portal_prescriptions p SET rx_no = 'Rx-' || (1000 + p.id)
FROM seed_ctx c WHERE p.patient_id = c.patient_id AND p.rx_no IS NULL;

INSERT INTO portal_prescription_items (prescription_id, position, medicine, dosage, timing)
SELECT p.id, v.position, v.medicine, v.dosage, v.timing
FROM seed_ctx c
CROSS JOIN (VALUES
  (TIMESTAMPTZ '2025-11-18 17:00:00+05', 0, 'Janumet 50/1000 mg',                      '1 tablet', 'Twice daily after meals'),
  (TIMESTAMPTZ '2025-11-18 17:00:00+05', 1, 'Micardis 80 mg',                          '1 tablet', 'Once daily'),
  (TIMESTAMPTZ '2026-08-18 18:00:00+05', 0, 'Jardiance 10 mg',                         '1 tablet', 'Once daily in the morning'),
  (TIMESTAMPTZ '2026-08-18 18:00:00+05', 1, 'Methylcobalamin (B12) 500 mcg',           '1 tablet', 'Once daily for 2 months'),
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', 0, 'Lipiget (atorvastatin) 40 mg',            '1 tablet', 'Once daily at bedtime'),
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', 1, 'Loprin (aspirin) 75 mg',                  '1 tablet', 'Once daily after lunch'),
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', 2, 'Concor (bisoprolol) 2.5 mg',              '1 tablet', 'Once daily in the morning'),
  (TIMESTAMPTZ '2026-11-23 17:30:00+05', 3, 'Nitroglycerin (GTN) sublingual 0.5 mg',   '1 tablet', 'As needed for chest pain, up to 3 doses 5 min apart')
) AS v(appt_start, position, medicine, dosage, timing)
JOIN portal_appointments a ON a.patient_id = c.patient_id AND a.doctor_id = c.doctor_id AND a.starts_at = v.appt_start
JOIN portal_prescriptions p ON p.appointment_id = a.id
WHERE NOT EXISTS (SELECT 1 FROM portal_prescription_items i WHERE i.prescription_id = p.id AND i.position = v.position);

-- ---- 6. LAB: test catalogue (backend only) -----------------------------------------------------------
-- The existing catalogue has CBC, Lipid profile, Blood sugar, Liver function, Chest X-ray, ECG.
-- These tests from the PDF are not in it, so they are added (name is UNIQUE, so re-runs do nothing).
INSERT INTO portal_lab_tests (name, kind, prep_note) VALUES
  ('HbA1c',                                  'lab',       ''),
  ('Fasting blood sugar and renal profile',  'lab',       ''),
  ('Urine albumin-to-creatinine ratio',      'lab',       ''),
  ('Troponin I (high sensitivity)',          'lab',       ''),
  ('25-OH vitamin D',                        'lab',       ''),
  ('Exercise stress test with echocardiogram','radiology','')
ON CONFLICT (name) DO NOTHING;

-- ---- 7. LAB: reports and results (backend only) ----------------------------------------------------
-- results rows use the keys the app reads: test, result, unit, reference, flag (normal|high|low).
-- Ready reports are linked to the visit of the same date (23-Nov-2026 -> APT-1004; vitamin D 10-Feb-2026 -> APT-1002).
-- created_at = visit time so the report date shows correctly in Karachi time and in UTC.
INSERT INTO portal_lab_reports
  (test_id, test_name, kind, patient_id, requested_by_doctor_id, appointment_id, status, scheduled_for, notes,
   results, findings, impression, comments, technique, created_at)
SELECT t.id, t.name, t.kind, c.patient_id, c.doctor_id, a.id, v.status, v.scheduled_for, v.notes,
       v.results::json, v.findings, v.impression, '', v.technique, a.starts_at
FROM seed_ctx c
CROSS JOIN (SELECT row_number() OVER () AS ord, x.* FROM (VALUES
 -- LAB-3001
 ('HbA1c', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"HbA1c","result":"8.1","unit":"%","reference":"< 5.7 (diabetic goal < 7.0)","flag":"high"}]',
  '', 'Poor glycemic control; treatment intensification needed.', ''),
 -- LAB-3002
 ('Fasting blood sugar and renal profile', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"Fasting glucose","result":"164","unit":"mg/dL","reference":"70-99","flag":"high"},
    {"test":"Urea","result":"38","unit":"mg/dL","reference":"15-45","flag":"normal"},
    {"test":"Creatinine","result":"1.08","unit":"mg/dL","reference":"0.7-1.3","flag":"normal"},
    {"test":"eGFR","result":"78","unit":"mL/min/1.73m2","reference":">= 90","flag":"low"},
    {"test":"Sodium","result":"140","unit":"mmol/L","reference":"135-145","flag":"normal"},
    {"test":"Potassium","result":"4.5","unit":"mmol/L","reference":"3.5-5.1","flag":"normal"},
    {"test":"Uric acid","result":"7.4","unit":"mg/dL","reference":"3.5-7.2","flag":"high"}]',
  '', 'Raised fasting glucose; mildly reduced eGFR consistent with CKD stage 2.', ''),
 -- LAB-3003
 ('Lipid profile', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"Total cholesterol","result":"206","unit":"mg/dL","reference":"< 200","flag":"high"},
    {"test":"LDL cholesterol","result":"118","unit":"mg/dL","reference":"< 70 (very high risk goal)","flag":"high"},
    {"test":"HDL cholesterol","result":"36","unit":"mg/dL","reference":"> 40","flag":"low"},
    {"test":"Triglycerides","result":"210","unit":"mg/dL","reference":"< 150","flag":"high"}]',
  '', 'LDL far above goal for a diabetic with probable coronary disease.', ''),
 -- LAB-3004
 ('Complete blood count', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"WBC","result":"7.2","unit":"x10^3/uL","reference":"4.0-11.0","flag":"normal"},
    {"test":"Hemoglobin","result":"14.6","unit":"g/dL","reference":"13.5-17.5","flag":"normal"},
    {"test":"Hematocrit","result":"43.8","unit":"%","reference":"41-53","flag":"normal"},
    {"test":"Platelets","result":"248","unit":"x10^3/uL","reference":"150-400","flag":"normal"}]',
  '', 'Within normal limits.', ''),
 -- LAB-3005
 ('Liver function', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"ALT","result":"58","unit":"U/L","reference":"7-55","flag":"high"},
    {"test":"AST","result":"41","unit":"U/L","reference":"8-48","flag":"normal"},
    {"test":"Alkaline phosphatase","result":"92","unit":"U/L","reference":"40-129","flag":"normal"},
    {"test":"Total bilirubin","result":"0.8","unit":"mg/dL","reference":"0.1-1.2","flag":"normal"}]',
  '', 'Mild ALT elevation consistent with fatty liver. Statin can continue with monitoring.', ''),
 -- LAB-3006
 ('Urine albumin-to-creatinine ratio', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"Urine ACR","result":"52","unit":"mg/g","reference":"< 30","flag":"high"}]',
  '', 'Moderately increased albuminuria; continue telmisartan and empagliflozin.', ''),
 -- LAB-3007
 ('Troponin I (high sensitivity)', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"hs-Troponin I","result":"8","unit":"ng/L","reference":"< 34","flag":"normal"}]',
  '', 'No evidence of acute myocardial injury.', ''),
 -- LAB-3008 (earlier visit, 10-Feb-2026)
 ('25-OH vitamin D', TIMESTAMPTZ '2026-02-10 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[{"test":"25-OH Vitamin D","result":"18","unit":"ng/mL","reference":"30-100","flag":"low"}]',
  '', 'Deficient. 50,000 IU weekly for 12 weeks, then maintenance.', ''),
 -- RAD-4001 (text report only; the PDF image is a generic sample, not this patient, so no file is attached)
 ('Chest X-ray', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[]',
  'Both lung fields are clear. No consolidation, nodule, cavity or fibrosis; no residual changes of old tuberculosis. Cardiac size is within normal limits (cardiothoracic ratio about 0.5). Mediastinum central. Costophrenic angles sharp, no pleural effusion. Bony thorax intact.',
  'Normal chest radiograph. No acute cardiopulmonary disease.', 'Erect PA view of the chest'),
 -- CARD-4002
 ('ECG', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'ready', NULL::timestamptz, '',
  '[]',
  'Normal sinus rhythm, rate 86. Mild ST depression (0.5 mm) with T-wave flattening in V4-V6. No Q waves.',
  'Nonspecific ST-T changes; exercise stress test advised.', '12-lead'),
 -- CARD-4003 (scheduled, no results yet)
 ('Exercise stress test with echocardiogram', TIMESTAMPTZ '2026-11-23 17:30:00+05', 'scheduled', TIMESTAMPTZ '2026-12-10 09:00:00+05',
  'Hold Janumet and Jardiance on the morning of the test. Fast 4 hours. Wear comfortable shoes.',
  '[]', '', '', '')
) AS x(test_name, appt_start, status, scheduled_for, notes, results, findings, impression, technique)) AS v
JOIN portal_lab_tests t ON t.name = v.test_name
JOIN portal_appointments a ON a.patient_id = c.patient_id AND a.doctor_id = c.doctor_id
                          AND a.starts_at = CASE WHEN v.test_name = '25-OH vitamin D'
                                                 THEN TIMESTAMPTZ '2026-02-10 17:30:00+05' ELSE TIMESTAMPTZ '2026-11-23 17:30:00+05' END
WHERE NOT EXISTS (SELECT 1 FROM portal_lab_reports r WHERE r.patient_id = c.patient_id AND r.test_id = t.id AND r.appointment_id = a.id)
ORDER BY a.starts_at, v.ord;     -- ids (and so LAB-/RAD- numbers) follow the calendar, then the PDF order

UPDATE portal_lab_reports r SET report_no = (CASE WHEN r.kind = 'lab' THEN 'LAB-' ELSE 'RAD-' END) || (1000 + r.id)
FROM seed_ctx c WHERE r.patient_id = c.patient_id AND r.report_no IS NULL;

-- ---- 8. Self-checks: any mismatch aborts and rolls back the whole script ---------------------------
DO $$
DECLARE pid int; n int;
BEGIN
  SELECT patient_id INTO pid FROM seed_ctx;
  IF pid IS NULL THEN RAISE EXCEPTION 'CHECK FAILED: patient row missing'; END IF;
  SELECT count(*) INTO n FROM portal_appointments WHERE patient_id = pid;
  IF n <> 5 THEN RAISE EXCEPTION 'CHECK FAILED: expected 5 appointments, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_appointments WHERE patient_id = pid AND (booking_no IS NULL OR token_no IS NULL);
  IF n <> 0 THEN RAISE EXCEPTION 'CHECK FAILED: % appointments without booking_no/token', n; END IF;
  SELECT count(*) INTO n FROM portal_patient_allergies WHERE patient_id = pid AND deleted_at IS NULL;
  IF n <> 4 THEN RAISE EXCEPTION 'CHECK FAILED: expected 4 allergies, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_patient_allergy_history WHERE patient_id = pid AND action = 'created';
  IF n <> 4 THEN RAISE EXCEPTION 'CHECK FAILED: expected 4 allergy history rows, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_patient_diagnoses WHERE patient_id = pid AND deleted_at IS NULL;
  IF n <> 11 THEN RAISE EXCEPTION 'CHECK FAILED: expected 11 diagnoses, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_prescriptions WHERE patient_id = pid AND rx_no IS NOT NULL;
  IF n <> 3 THEN RAISE EXCEPTION 'CHECK FAILED: expected 3 prescriptions, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_prescription_items i JOIN portal_prescriptions p ON p.id = i.prescription_id WHERE p.patient_id = pid;
  IF n <> 8 THEN RAISE EXCEPTION 'CHECK FAILED: expected 8 prescription items, found %', n; END IF;
  SELECT count(*) INTO n FROM portal_lab_reports WHERE patient_id = pid AND report_no IS NOT NULL;
  IF n <> 11 THEN RAISE EXCEPTION 'CHECK FAILED: expected 11 lab/radiology reports, found % (is a catalogue test missing?)', n; END IF;
  SELECT count(*) INTO n FROM portal_lab_reports WHERE patient_id = pid AND status = 'ready'
         AND json_array_length(results) = 0 AND findings = '' AND impression = '';
  IF n <> 0 THEN RAISE EXCEPTION 'CHECK FAILED: % ready reports have no content (app rule: ready needs content)', n; END IF;
END $$;

COMMIT;

-- ---- Optional: eyeball the result ------------------------------------------------------------------
-- SELECT report_no, test_name, kind, status FROM portal_lab_reports
--   WHERE patient_id = (SELECT id FROM users WHERE email='imran.malik@example.com' AND role='patient') ORDER BY id;
