/** Pengaturan › Keuangan & Pajak › Bank: aturan pencocokan mutasi yang dipelajari dari kebiasaan, dan cara membaca berkas bank. */
import { useCallback, useEffect, useState } from "react";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import { StatusTabs } from "../../../components/ListControls";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import ReconRulesPanel from "./ReconRulesPanel";
import ReconFormatsPanel from "./ReconFormatsPanel";

export default function BankRulesSettingsView() {
  const [tab, setTab] = useState("rules");
  const [rules, setRules] = useState(null);
  const [formats, setFormats] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const fail = (e) => setErr(apiErrorText(e));

  const load = useCallback(async () => {
    try {
      const [rl, fm] = await Promise.all([
        axios.get(`${API}/bank-reconciliation/rules`),
        axios.get(`${API}/bank-reconciliation/formats`),
      ]);
      setRules(Array.isArray(rl.data) ? rl.data : []);
      setFormats(Array.isArray(fm.data) ? fm.data : []);
      setErr("");
    } catch (e) { setRules((r) => r || []); setFormats((f) => f || []); fail(e); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const suggested = (rules || []).filter((r) => r.status === "suggested").length;
  return (
    <div data-testid="bank-rules-settings-view">
      <StatusTabs testIdPrefix="bank-rules-tab" value={tab} onChange={setTab}
        tabs={[{ key: "rules", label: "Aturan pencocokan", count: suggested || undefined }, { key: "formats", label: "Cara baca berkas bank" }]} />
      <ErrorNotice message={err} onDismiss={() => setErr("")} onRetry={load} testId="bank-rules-error" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="bank-rules-notice" />
      {tab === "rules"
        ? <ReconRulesPanel rules={rules} onReload={load} onError={fail} onNotify={setMsg} />
        : <ReconFormatsPanel formats={formats} onReload={load} onNotify={setMsg} />}
    </div>
  );
}
