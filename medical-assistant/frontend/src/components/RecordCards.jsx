import { openReportImage, parentOrigin } from "../lib/portalBridge";

const hasUrdu = (value) => /[\u0600-\u06ff]/.test(value || "");

// Phase 5: a report from the patient's own record. The text is built by the server from the database (report number, stored results, or the fixed
// "image only" line); this card only shows it. The button appears only when a radiology image exists, and it opens the portal's report image page.
export function LabReportCard({ report, message }) {
  const canOpen = Boolean(report?.has_image) && Boolean(parentOrigin) && window.parent !== window;
  return (
    <div className="space-y-4" data-testid="lab-report-card">
      <div dir="auto" className={`whitespace-pre-wrap break-words text-[16px] leading-7 ${hasUrdu(message) ? "font-urdu leading-9" : ""}`}>{message}</div>
      {canOpen && (
        <button type="button" data-testid="view-report-image" onClick={() => openReportImage(report.report_id)}
          className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-6 py-3 text-[16px] font-bold text-white hover:bg-brand-800 focus:outline-none focus:ring-2 focus:ring-brand-600 focus:ring-offset-2">
          {report.view_image_label || "View report image"}
        </button>
      )}
    </div>
  );
}
