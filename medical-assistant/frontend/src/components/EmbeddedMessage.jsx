import StructuredReply from "../StructuredReply";
import EmergencyNotice from "./EmergencyNotice";
import { AppointmentCard, AppointmentPick, CancelAllCard, CancelledList, DoctorCards, HospitalCard } from "./DoctorCards";
import { dictionaryFor, useT } from "../lib/i18n";
import { PlusIcon } from "./Icons";
import { LabReportCard } from "./RecordCards";

// One chat message, ChatGPT-style: the patient's message is a teal bubble on the right; the assistant answers in a wide card with its avatar.
const hasUrdu = (value) => /[\u0600-\u06ff]/.test(value || "");

export function AssistantAvatar() {
  return <span aria-hidden="true" className="mt-1 grid h-9 w-9 shrink-0 place-items-center rounded-full bg-brand-700 text-white"><PlusIcon width={18} height={18} strokeWidth={3} /></span>;
}

export default function EmbeddedMessage({ t: pageT, message, contact, canReply, onBook, busy }) {
  const replyT = useT(dictionaryFor(message.language));
  const t = message.role === "user" ? pageT : replyT;      // cards speak the language of the reply; the page chrome stays English
  const isPatient = message.role === "user";
  const structured = message.structured;
  const medical = !isPatient && structured?.type === "medical";
  const text = structured?.type === "message" ? structured.message : message.content || message.answer || "";

  if (isPatient) {
    return (
      <div className="flex max-w-[78%] flex-col items-end gap-1 self-end">
        {message.reply_to && <p className="max-w-full truncate rounded-lg bg-surface px-2.5 py-1 text-[12px] text-ink-soft opacity-80">↩ {message.reply_to}</p>}
        <div dir="auto" className={`whitespace-pre-wrap break-words rounded-3xl rounded-ee-lg bg-brand-700 px-5 py-3 text-[16px] leading-6 text-white ${hasUrdu(text) ? "font-urdu leading-9" : ""}`}>{text}</div>
      </div>
    );
  }

  const heading = String(message.content || "").split("\n")[0];
  const live = Boolean(canReply) && !busy;      // buttons on a card only work on the newest reply
  let card = null;
  if (structured?.type === "doctors" && Array.isArray(structured.doctors)) card = <DoctorCards t={t} heading={heading} doctors={structured.doctors} bookingEnabled={Boolean(structured.booking_enabled)} busy={busy} onBook={onBook} />;
  else if (structured?.type === "hospital" && structured.hospital) card = <HospitalCard t={t} heading={heading} hospital={structured.hospital} />;
  else if (structured?.type === "appointment" && structured.action !== "cancel" && structured.appointment) card = <AppointmentCard t={t} heading={heading} appointment={structured.appointment} />;
  else if (structured?.type === "appointment_pick" && Array.isArray(structured.appointments)) card = <AppointmentPick t={t} heading={heading} action={structured.action} appointments={structured.appointments} live={live} onPick={onBook} />;
  else if (structured?.type === "confirm_cancel_all" && Array.isArray(structured.appointments)) card = <CancelAllCard t={t} heading={heading} appointments={structured.appointments} live={live} onChoose={onBook} />;
  else if (structured?.type === "lab_report" && structured.report) card = <LabReportCard report={structured.report} message={structured.message || message.content || ""} />;
  else if (structured?.type === "appointment_list" && Array.isArray(structured.appointments)) card = <CancelledList t={t} heading={heading} appointments={structured.appointments} />;
  const working = structured?.type === "portal_action";

  // Plan phase 8: type "message" is an ordinary bubble (no card, no chip); the medical card only for type "medical"; emergencies look different.
  // A follow-up question is never read from a medical card: older saved replies may still carry follow_up_question, and it is simply ignored.
  const emergency = !isPatient && structured?.type === "emergency";
  return (
    <div className="flex w-full items-start gap-3 self-start">
      <AssistantAvatar />
      <div className={`min-w-0 flex-1 rounded-3xl rounded-ss-lg border border-line bg-white p-5 text-ink shadow-[0_1px_2px_rgba(15,42,39,0.04)] ${working ? "animate-pulse" : ""}`}>
        {card ? card : emergency
          ? <EmergencyNotice message={structured.message} reason={structured.emergency?.reason} language={message.language} contact={contact} />
          : medical
          ? <div className="space-y-4">
              <StructuredReply data={structured} language={message.language} contact={contact} bare />
              {Array.isArray(structured.doctors) && structured.doctors.length > 0 && <DoctorCards t={t} doctors={structured.doctors} bookingEnabled={Boolean(structured.booking_enabled)} busy={busy} onBook={onBook} />}
            </div>
          : <div dir="auto" className={`whitespace-pre-wrap break-words text-[16px] leading-7 ${hasUrdu(text) ? "font-urdu leading-9" : ""}`}>{text}</div>}
      </div>
    </div>
  );
}
