/**
 * GrnOcrUsagePanel — tab "Biaya baca otomatis": pemakaian dan biaya membaca surat jalan per bulan, sisa anggaran, per mesin
 * baca dan PT (hak `goods_receipt.approve`, `GET /goods-receipts/usage`). G7-L6 — kartu angka & tabel baku.
 */
import { useCallback, useEffect, useState } from "react";
import { useEntityScope } from "../../../context/EntityScopeContext";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNMonthPicker from "../../../components/KNMonthPicker";
import ListToolbar from "../../../components/ListToolbar";
import MetricRow from "../../../components/MetricRow";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { entityShortById } from "../../../utils/entityLabel";
import { todayWib } from "../../../utils/formatters";
import Rincian from "../../settings/Rincian";
import { errText, grnApi } from "./grnApi";

// UAT 24 Okt (audit UI tahap 2) — dulu "US$12.34" (toFixed, titik) berhuruf mono; kini format id-ID.
const usd = (v) => (v == null ? "Belum diatur" : Number(v).toLocaleString("id-ID", {
  style: "currency", currency: "USD", minimumFractionDigits: Number(v) >= 1 || !Number(v) ? 2 : 4, maximumFractionDigits: Number(v) >= 1 ? 2 : 4 }));
const n = (v) => Number(v || 0).toLocaleString("id-ID");

export default function GrnOcrUsagePanel() {
  const [month, setMonth] = useState(todayWib().slice(0, 7));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [buka, setBuka] = useState(null);
  const { entities } = useEntityScope();
  // UX-03 — nama PT, bukan ID teknis; catatan lama tanpa PT dikenal diberi label jelas.
  const entName = (id) => (id ? entityShortById(entities, id, "PT tidak dikenal") : "Tanpa PT");
  const muat = useCallback(() => {
    setErr(""); setLoading(true);
    return grnApi.usage(month).then(setData).catch((e) => { setData(null); setErr(errText(e)); }).finally(() => setLoading(false));
  }, [month]);
  useEffect(() => { muat(); }, [muat]);
  const rows = (data?.rows || []).map((r) => ({ ...r, id: `${r.model}-${r.entity_id || "none"}` }));
  const pct = data?.budget_usd ? Math.min(100, ((data.budget_usd - (data.remaining_usd ?? 0)) / data.budget_usd) * 100) : 0;
  const kolom = [
    { key: "entity_id", header: "PT", mobile: "title", render: (r) => <span data-testid={`grn-ocr-usage-entity-${r.model}-${r.entity_id || "none"}`}>{entName(r.entity_id)}</span> },
    { key: "model", header: "Mesin baca", mobile: "subtitle" },
    { key: "pages", header: "Lembar", align: "right", mobile: "field", render: (r) => n(r.pages) },
    { key: "calls", header: "Kali baca", align: "right", mobile: "field", render: (r) => n(r.calls) },
    { key: "ok", header: "Berhasil", align: "right", mobile: "field", render: (r) => n(r.ok) },
    { key: "cost_per_page", header: "Biaya per lembar", align: "right", mobile: "field", render: (r) => usd(r.cost_per_page) },
    { key: "cost_usd", header: "Biaya", align: "right", mobile: "amount", render: (r) => usd(r.cost_usd) },
  ];
  return (
    <div data-testid="grn-ocr-usage">
      {data && (
        <MetricRow testId="grn-ocr-usage-angka" items={[
          { label: "Anggaran bulan ini", value: usd(data.budget_usd), testId: "grn-ocr-usage-budget" },
          { label: "Dipakai PT ini", value: usd(data.spent_usd), testId: "grn-ocr-usage-spent" },
          { label: "Sisa untuk semua PT", value: usd(data.remaining_usd), testId: "grn-ocr-usage-remaining",
            hint: data.budget_usd > 0 ? `${Math.round(pct)}% sudah terpakai` : "", tone: pct >= 80 ? "var(--kn-danger-text)" : undefined },
          { label: "Kali baca", value: n(rows.reduce((s, r) => s + r.calls, 0)), testId: "grn-ocr-usage-calls" },
        ]} />
      )}
      <ErrorNotice message={err} onRetry={muat} testId="grn-ocr-usage-error" />
      <ListToolbar testId="grn-ocr-usage-bilah" count={loading ? "" : `${rows.length} baris`}>
        <KNMonthPicker data-testid="grn-ocr-usage-month" aria-label="Bulan" value={month} onChange={(v) => v && setMonth(v)} className="!w-44" />
      </ListToolbar>
      <ResponsiveTable testId="grn-ocr-usage-table" rows={rows} columns={kolom} loading={loading} what="pemakaian"
        rowTestId={(r) => `grn-ocr-usage-row-${r.model}`} onRowClick={setBuka} activeKey={buka?.id}
        empty={<span data-testid="grn-ocr-usage-empty">Belum ada surat jalan yang dibaca otomatis pada bulan ini.</span>} />
      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka ? entName(buka.entity_id) : ""} subtitle={buka?.model}
        testId="grn-ocr-usage-rincian" maxWidth="max-w-md">
        {buka ? <Rincian isi={[["Lembar dibaca", n(buka.pages)], ["Kali baca", n(buka.calls)], ["Berhasil", n(buka.ok)],
          ["Teks masuk", `${n(buka.input)} satuan hitung mesin baca`], ["Teks keluar", `${n(buka.output)} satuan hitung mesin baca`],
          ["Biaya", usd(buka.cost_usd)], ["Biaya per lembar", usd(buka.cost_per_page)]]} /> : null}
      </DetailPopup>
    </div>
  );
}
