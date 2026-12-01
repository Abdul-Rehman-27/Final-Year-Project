# Responsive audit

Date: 2026-11-29. The audit of non-chat screens is **incomplete**. The local frontends were available, but no authenticated patient/doctor/admin dataset was running for this audit, and the supplied mocked check covers only the assistant iframe. No changes were made to shared components or to any non-chat screen based on an unverified visual guess.

The assistant route was checked with mocked APIs at 1440×900, 1280×640, 1024×768, 820×1180, 390×844, 360×740, 320×700, and 844×390. It had zero horizontal overflow at every size. At 844×390 the full-bleed route intentionally grows to its 480px minimum (90px vertical overflow). The empty state rendered all four chips and had zero horizontal overflow. Screenshots are in `qa/`.

**Known design conflict at 1024×768:** the supplied implementation uses `matchMedia('(min-width: 1024px)')` inside the iframe. At a 1024px portal viewport, the portal's 244px sidebar leaves the iframe 780px wide, so the chat treats this as narrow mode and opens history as a drawer. The specification expects the desktop panel at portal viewport widths ≥1024px. Resolving this requires communicating the parent viewport breakpoint into the iframe; the hard rules allow only optional `title` and `subtitle` session fields and forbid other protocol changes. No workaround was added. This check fails the desktop history-panel expectation at 1024px, though sizing and horizontal overflow pass.

For the rows below, every listed width is **Not checked**. “Not checked” does not imply that a screen is responsive or that no fixes are needed.

Widths: 320, 360, 390, 768, 820, 1024, 1280, 1440, 1920 px.

| Screen / route | Widths | Status | Note |
|---|---|---|---|
| Login `/login` | all listed | Not checked | No authenticated data required, but no route sweep was run. |
| Register `/register` | all listed | Not checked | No route sweep was run. |
| Password reset | all listed | Not checked | No separate reset route was found in `AppRoutes.jsx`; check whether the login page provides this flow. |
| Patient dashboard `/patient` | all listed | Not checked | Requires patient data to assess cards and clipping. |
| Patient appointments `/patient/appointments` | all listed | Not checked | Requires appointments/slots data. |
| Appointment edit `/patient/appointments/:id/edit` | all listed | Not checked | Requires a real appointment record. |
| Patient prescriptions `/patient/prescriptions` | all listed | Not checked | Requires prescription data. |
| Patient lab reports `/patient/lab-reports` | all listed | Not checked | Requires lab report data. |
| Print token `/patient/print/token` | all listed | Not checked | A4 print layout not inspected. |
| Print prescription `/patient/print/prescription` | all listed | Not checked | A4 print layout not inspected. |
| Print radiology report `/patient/print/radiology-report` | all listed | Not checked | A4 print layout not inspected. |
| Print lab report `/patient/print/lab-report` | all listed | Not checked | A4 print layout not inspected. |
| Doctor dashboard `/doctor` | all listed | Not checked | Requires doctor login/data. |
| Doctor availability `/doctor/availability` | all listed | Not checked | Requires doctor login/data. |
| Doctor calendar `/doctor/calendar` | all listed | Not checked | Route exists; requires doctor login/data. |
| Doctor queue `/doctor/queue` | all listed | Not checked | Requires queue data. |
| Doctor appointment `/doctor/queue/:appointmentId` | all listed | Not checked | Requires an appointment record. |
| Doctor summary `/doctor/queue/:appointmentId/summary` | all listed | Not checked | Requires an appointment record. |
| Write prescription `/doctor/queue/:appointmentId/prescription/new` | all listed | Not checked | Requires an appointment record. |
| Doctor prescriptions `/doctor/prescriptions` | all listed | Not checked | Requires doctor login/data. |
| Doctor patients `/doctor/patients` | all listed | Not checked | Requires doctor login/data. |
| Doctor patient profile `/doctor/patients/:patientId` | all listed | Not checked | Requires a patient record. |
| Doctor patient summary `/doctor/patients/:patientId/summary` | all listed | Not checked | Requires a patient record. |
| Doctor lab tests `/doctor/lab-tests` | all listed | Not checked | Requires doctor login/data. |
| Doctor profile `/doctor/profile` | all listed | Not checked | No matching route was found in `AppRoutes.jsx`. |
| Admin overview `/admin` | all listed | Not checked | Requires admin login/data. |
| Admin staff `/admin/staff` | all listed | Not checked | Requires admin login/data. |
| Admin departments `/admin/departments` | all listed | Not checked | Requires admin login/data. |
| Admin hospital profile `/admin/hospital-profile` | all listed | Not checked | Requires admin login/data. |
| Admin roles `/admin/roles` | all listed | Not checked | Requires admin login/data. |
| Admin permissions `/admin/permissions` | all listed | Not checked | Requires admin login/data. |
| Admin evaluation `/admin/evaluation` | all listed | Not checked | Requires admin login/data. |
| Admin knowledge base `/admin/knowledge-base` | all listed | Not checked | Requires admin login/data. |
| Admin audit logs `/admin/audit-logs` | all listed | Not checked | Requires admin login/data. |
| Standalone assistant `http://localhost:5174/` | all listed | Not checked | Embedded layout edits are isolated to `EmbeddedChat`; standalone page was not visually audited. |

## Files and fixes

- Non-chat responsiveness audit fixes: none. No verified overflow issue on a non-chat screen was available to target.
- Chat layout files and the height-check script are listed in the implementation report. No files were changed for this audit beyond this report.
- Shared component screenshot comparisons were not performed because no shared components were changed.
