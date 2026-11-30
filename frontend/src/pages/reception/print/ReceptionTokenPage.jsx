import { useSearchParams } from "react-router-dom";
import LoadState from "../../../components/patient/LoadState.jsx";
import PrintShell from "../../../components/patient/print/PrintShell.jsx";
import TokenPdf from "../../../components/patient/print/TokenPdf.jsx";
import { useLanguage } from "../../../context/LanguageContext.jsx";
import { useAsync } from "../../../hooks/useAsync.js";
import { receptionService } from "../../../services/receptionService.js";
import { tokenSlipView } from "../../../utils/patientAdapters.js";

/** /receptionist/print/token?id=<appointment id>: the same token slip the patient prints, filled from the reception API. */
export default function ReceptionTokenPage() {
  const { t, lang } = useLanguage();
  const [params] = useSearchParams();
  const id = params.get("id");
  const { data, error, loading, reload } = useAsync(() => receptionService.getToken(id), [id]);
  const slip = data ? tokenSlipView(data, lang) : null;
  return <LoadState loading={loading} error={error} onRetry={reload} hasData={!!slip}>{slip && <PrintShell title={t("patient.print.token.documentTitle").replace("{token}", slip.token)} size="600px 820px"><TokenPdf slip={slip} /></PrintShell>}</LoadState>;
}
