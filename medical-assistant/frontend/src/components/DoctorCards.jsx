import { openTokenPage, parentOrigin } from "../lib/portalBridge";
import { CheckIcon, PlusIcon, PrinterIcon } from "./Icons";

// Real doctors and free slots from the hospital database. Step 4: when the portal can book (`bookingEnabled`), a slot or "Book now"
// sends a normal chat message ("Book Dr. X on 2026-11-30 at 10:30"); a named doctor + time is booked at once (no yes / no).
export const bookMessage = (doctor, slot) => `Book ${doctor.name} on ${doctor.date} at ${slot}`;
// Slots travel as 24-hour "14:30" (the booking message and the portal use that); patients see "2:30 PM".
export const clock12 = (hhmm) => {
  const match = /^\s*(\d{1,2}):(\d{2})\s*$/.exec(hhmm || "");
  if (!match || Number(match[1]) > 23) return hhmm;
  const hour = Number(match[1]);
  return `${hour % 12 || 12}:${match[2]} ${hour < 12 ? "AM" : "PM"}`;
};
const initials = (name) => name.replace(/^dr\.?\s+/i, "").split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() || "").join("");

function dayLabel(iso) {
  if (!iso) return "";
  const date = new Date(`${iso}T12:00:00`);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function DoctorCard({ t, doctor, bookingEnabled, busy, onBook }) {
  const first = doctor.slots[0];
  const detail = doctor.specialty || doctor.department;
  const live = bookingEnabled && !busy && typeof onBook === "function";
  return (
    <div className="rounded-2xl border border-line bg-white p-4">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-brand-tint text-[14px] font-bold text-brand-800">{initials(doctor.name)}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[16px] font-bold text-ink">{doctor.name}</p>
          <p className="text-[14px] text-ink-soft">{detail}{first ? ` · ${t("nextSlot")} ${dayLabel(doctor.date)} ${clock12(first)}` : ` · ${t("noSlots")}`}</p>
        </div>
        <button type="button" disabled={!live || !first} onClick={() => onBook(bookMessage(doctor, first))} title={bookingEnabled ? undefined : t("bookingSoon")}
          className={`shrink-0 rounded-xl bg-brand-700 px-5 py-3 text-[15px] font-bold text-white ${live && first ? "hover:bg-brand-800" : "cursor-not-allowed opacity-50"}`}>{t("bookNow")}</button>
      </div>
      {doctor.slots.length > 0 && (
        <div className="mt-3 border-t border-divider pt-3">
          <p className="mb-2 text-[14px] text-ink-soft">{t("slotsOn")} {dayLabel(doctor.date)}{doctor.room ? ` · ${doctor.room}` : ""}</p>
          <div className="flex flex-wrap gap-2">
            {doctor.slots.map((slot) => (
              <button key={slot} type="button" disabled={!live} onClick={() => onBook(bookMessage(doctor, slot))} title={bookingEnabled ? undefined : t("bookingSoon")}
                className={`rounded-xl border border-brand-700 px-4 py-2 text-[15px] font-bold text-brand-800 ${live ? "hover:bg-brand-tint" : "cursor-not-allowed opacity-50"}`}>{clock12(slot)}</button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function DoctorCards({ t, heading, doctors, bookingEnabled = false, busy = false, onBook }) {
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="text-[16px] text-ink">{heading}</p>}
      {doctors.map((doctor) => <DoctorCard key={doctor.id} t={t} doctor={doctor} bookingEnabled={bookingEnabled} busy={busy} onBook={onBook} />)}
      {!bookingEnabled && <p className="text-[13px] text-ink-soft">{t("bookingSoon")}</p>}
    </div>
  );
}

export function HospitalCard({ t, heading, hospital }) {
  const rows = [["address", hospital.address], ["phone", hospital.phone], ["emergency", hospital.emergency_number], ["hours", hospital.open_hours], ["email", hospital.email]].filter(([, value]) => value);
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="text-[16px] text-ink">{heading}</p>}
      <div className="rounded-2xl border border-line bg-white p-4">
        <p className="mb-2 text-[16px] font-bold text-ink">{hospital.name}</p>
        <dl className="space-y-1 text-[15px]">
          {rows.map(([key, value]) => (
            <div key={key} className="flex gap-3"><dt className="w-24 shrink-0 text-ink-soft">{t(`hospital_${key}`)}</dt><dd className="min-w-0 break-words text-ink"><bdi>{value}</bdi></dd></div>
          ))}
        </dl>
      </div>
    </div>
  );
}

// Outcome of a booking / move, drawn like the printed token slip (token number, status, details panel, arrival note).
// All values come from the portal's own record. "Print token" asks the portal page to open the real token page (where it is printed / saved as PDF).
export function AppointmentCard({ t, heading, appointment }) {
  const patient = appointment.patient?.name ? `${appointment.patient.name}${appointment.patient.age != null ? ` · ${appointment.patient.age} y` : ""}` : "";
  const when = appointment.date ? `${dayLabel(appointment.date)}${appointment.time ? ` · ${clock12(appointment.time)}` : ""}` : clock12(appointment.time);
  const details = [["apptPatient", patient], ["apptBooking", appointment.booking_no], ["apptDoctor", appointment.doctor_name], ["apptDepartment", appointment.department], ["apptDateTime", when], ["apptRoom", appointment.room]].filter(([, value]) => value);
  const status = appointment.status ? (t(`status_${appointment.status}`) !== `status_${appointment.status}` ? t(`status_${appointment.status}`) : appointment.status) : "";
  const canPrint = Boolean(appointment.id && appointment.token_no && parentOrigin && window.parent !== window);
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="flex items-center gap-2 text-[16px] font-bold text-ink"><span className="grid h-6 w-6 place-items-center rounded-full bg-brand-700 text-white"><CheckIcon width={14} height={14} /></span>{heading}</p>}
      <article className="overflow-hidden rounded-2xl border border-line bg-white">
        <div className="flex items-center gap-3 border-b-[3px] border-brand-700 px-5 py-3.5">
          <span aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-xl bg-brand-700 text-white"><PlusIcon width={18} height={18} strokeWidth={3} /></span>
          <span className="text-[19px] font-bold text-brand-700">CityHospital</span>
        </div>
        {appointment.token_no && (
          <div className="px-5 pt-6 text-center">
            <p className="text-[12px] font-bold uppercase tracking-[1.4px] text-ink-soft">{t("tokenNumber")}</p>
            <p data-testid="appointment-token" className="mt-1 text-[64px] font-bold leading-[1.05] tracking-wide text-brand-700 sm:text-[76px]"><bdi>{appointment.token_no}</bdi></p>
            {status && <span className="mt-2 inline-block rounded-full bg-brand-tint px-3.5 py-1 text-[13px] font-bold text-brand-800">{status}</span>}
          </div>
        )}
        <div className="px-5 pb-5 pt-5">
          <dl className="grid gap-x-8 gap-y-4 rounded-2xl bg-surface p-5 sm:grid-cols-2">
            {details.map(([key, value]) => (
              <div key={key} className="min-w-0"><dt className="text-[12px] font-bold uppercase tracking-[0.9px] text-ink-soft">{t(key)}</dt><dd dir="auto" className="mt-0.5 break-words text-[16px] font-bold text-ink"><bdi>{value}</bdi></dd></div>
            ))}
          </dl>
          {appointment.token_no && <p dir="auto" className="mt-4 rounded-xl border border-dashed border-brand-600 px-4 py-3 text-[15px] font-bold text-brand-800">{t("apptArrive")}</p>}
          {canPrint && (
            <div className="mt-4 flex justify-center">
              <button type="button" data-testid="print-token" onClick={() => openTokenPage(appointment.id)} className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-6 py-3 text-[16px] font-bold text-white hover:bg-brand-800 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2"><PrinterIcon width={18} height={18} />{t("printToken")}</button>
            </div>
          )}
        </div>
      </article>
    </div>
  );
}

// Tap-to-choose appointment cards (instead of typing a number). Tapping sends a message that names the appointment exactly.
export const appointmentMessage = (t, cancel, a) => t(cancel ? "msgCancel" : "msgMove").replace("{ref}", a.ref).replace("{doctor}", a.doctor_name).replace("{date}", a.date).replace("{time}", a.time);

function AppointmentLine({ a }) {
  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      <span aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-brand-tint text-[14px] font-bold text-brand-800">{initials(a.doctor_name)}</span>
      <div className="min-w-0">
        <p className="truncate text-[16px] font-bold text-ink">{a.doctor_name}</p>
        <p className="truncate text-[14px] text-ink-soft">{dayLabel(a.date)} · {a.time}{a.token_no ? ` · ${a.token_no}` : ""}</p>
      </div>
    </div>
  );
}

export function AppointmentPick({ t, heading, action, appointments, live, onPick }) {
  const cancel = action === "cancel";
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="text-[16px] text-ink">{heading}</p>}
      <div className="space-y-2">
        {appointments.map((a) => (
          <div key={a.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-white p-3.5">
            <AppointmentLine a={a} />
            <button type="button" disabled={!live} onClick={() => onPick(appointmentMessage(t, cancel, a))} aria-label={`${cancel ? t("cancelAppt") : t("moveAppt")} ${a.doctor_name} ${a.date} ${a.time}`}
              className={`shrink-0 rounded-xl px-5 py-2.5 text-[15px] font-bold focus:outline-none focus:ring-2 focus:ring-offset-2 ${cancel ? "border border-red-300 bg-red-50 text-red-700 hover:bg-red-100 focus:ring-red-400" : "bg-brand-700 text-white hover:bg-brand-800 focus:ring-brand-600"} disabled:cursor-not-allowed disabled:opacity-50`}>
              {cancel ? t("cancelAppt") : t("moveAppt")}
            </button>
          </div>
        ))}
      </div>
      {live && <p dir="auto" className="text-[13px] text-ink-soft">{t("tapOne")}</p>}
    </div>
  );
}

export function CancelAllCard({ t, heading, appointments, live, onChoose }) {
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="text-[16px] font-bold text-ink">{heading}</p>}
      <div className="space-y-2">{appointments.map((a) => <div key={a.id} className="rounded-2xl border border-line bg-white p-3.5"><AppointmentLine a={a} /></div>)}</div>
      <div className="flex flex-wrap gap-3 pt-1">
        <button type="button" disabled={!live} onClick={() => onChoose(t("cancelAllYes"))} className="rounded-xl bg-red-600 px-5 py-2.5 text-[15px] font-bold text-white hover:bg-red-700 focus:outline-none focus:ring-2 focus:ring-red-400 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50">{t("cancelAllYes")}</button>
        <button type="button" disabled={!live} onClick={() => onChoose(t("cancelAllNo"))} className="rounded-xl border border-field bg-white px-5 py-2.5 text-[15px] font-bold text-ink hover:bg-surface focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50">{t("cancelAllNo")}</button>
      </div>
    </div>
  );
}

// Result of "cancel all": the appointments that were cancelled.
export function CancelledList({ t, heading, appointments }) {
  return (
    <div className="space-y-3">
      {heading && <p dir="auto" className="text-[16px] font-bold text-ink">{heading}</p>}
      {appointments.length > 0 && <div className="space-y-2">{appointments.map((a) => <div key={a.id} className="rounded-2xl border border-line bg-white p-3.5 opacity-80"><AppointmentLine a={a} /></div>)}</div>}
    </div>
  );
}
