import { useCallback, useEffect, useMemo, useRef } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../../context/AuthContext.jsx";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { patientPortalService } from "../../services/patientPortalService.js";
import { writeHandoff } from "../../services/session.js";
import { ACTION_REQUEST, parseActionRequest, parseOpenReport, rejectedAction, reportImagePath, runAction } from "../../utils/assistantBridge.js";

// Embed the existing Medical Assistant app and share the signed-in patient session.
// NEW (layout only): the page is full-bleed. PatientLayout gives this page the whole area next to the sidebar, the frame fills it (h-full)
// and draws its own top bar (history button, title + subtitle sent below, Connected pill); the chat scrolls inside the frame.
// The old measured-height code (fitFrame) is no longer needed because CSS now sizes the frame.

export default function PatientChat() {
  const { token, user, logout } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const frameRef = useRef(null);
  const handledActions = useRef(new Set());   // NEW (step 4): a request id is carried out once, however often it is sent
  const assistantUrl = useMemo(() => {
    const url = new URL(import.meta.env.VITE_MEDICAL_ASSISTANT_FRONTEND_URL || "http://localhost:5174");
    url.searchParams.set("embed", "cityhospital");
    url.searchParams.set("parentOrigin", window.location.origin);
    return url;
  }, []);

  // Pass the patient token to the Medical Assistant only after its frame is ready.
  const sendSession = useCallback(() => {
    frameRef.current?.contentWindow?.postMessage({
      type: "cityhospital-session",
      token,
      patientId: user?.id,
      patientName: user?.full_name,
      apiUrl: import.meta.env.VITE_API_URL || "http://localhost:8000/api/v1",
      title: t("patient.assistant.title"),
      subtitle: t("patient.assistant.subtitle"),
    }, assistantUrl.origin);
  }, [assistantUrl, token, user, t]);

  // Let the embedded app request the session again and handle its sign-out action.
  useEffect(() => {
    const handleMessage = (event) => {
      if (event.origin !== assistantUrl.origin || event.source !== frameRef.current?.contentWindow) return;
      if (event.data?.type === "medical-assistant-ready") sendSession();
      // NEW (step 4): the chat asks this page to book / move / cancel. This page uses the signed-in patient's own session,
      // so the hospital backend applies every booking rule; the frame never gets a way to choose the patient.
      if (event.data?.type === ACTION_REQUEST) {
        const reply = (message) => message && frameRef.current?.contentWindow?.postMessage(message, assistantUrl.origin);
        const request = parseActionRequest(event.data);
        if (!request) { reply(rejectedAction(event.data)); return; }
        if (handledActions.current.has(request.requestId)) return;
        handledActions.current.add(request.requestId);
        runAction(request, patientPortalService).then(reply);
      }
      // NEW: the chat's "Print token" button. A tab opened from inside the frame would not carry the login, so this page opens it
      // (writeHandoff passes the session to the new tab exactly like the portal's own "Token" buttons). Only a whole-number id is accepted.
      if (event.data?.type === "medical-assistant-open-token" && Number.isInteger(event.data.appointmentId) && event.data.appointmentId > 0) {
        writeHandoff();
        window.open(`/patient/print/token?id=${event.data.appointmentId}`, "_blank", "noopener");
      }
      // Phase 5: the chat's "View report image" button. Same origin and source checks as above (this handler returns early otherwise); only a whole-number id above 0 is used.
      const reportId = parseOpenReport(event.data);
      if (reportId) {
        writeHandoff();
        window.open(reportImagePath(reportId), "_blank", "noopener");
      }
      if (event.data?.type === "cityhospital-logout") {
        logout();
        navigate("/login", { replace: true });
      }
    };
    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [assistantUrl, logout, navigate, sendSession]);

  return (
    <iframe
      ref={frameRef}
      title={t("patient.assistant.title")}
      src={assistantUrl.toString()}
      onLoad={sendSession}
      className="block h-full w-full border-0 bg-transparent"
    />
  );
}
