export function buildTokenQrValue({ bookingNo, token }) {
  return `careon:appointment:${bookingNo}:token:${token}`;
}

export function buildPrescriptionQrValue({ rxNo }) {
  return `careon:prescription:${rxNo}`;
}

export function buildReportQrValue({ reportNo }) {
  return `careon:report:${reportNo}`;
}

// NEW: used by the doctor "Patient profile" print so it carries a QR like the other documents.
export function buildPatientQrValue({ patientId }) {
  return `careon:patient:${patientId}`;
}
