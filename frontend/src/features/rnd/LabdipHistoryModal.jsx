/**
 * LabdipHistoryModal (MD-06) — riwayat labdip per WARNA pustaka / BARANG lintas
 * permintaan: tanggal butuh per ronde, hasil, nilai, mitra — klik baris membuka
 * rincian ronde (deep-link `openRnd`).
 *
 * Fase 3 · P6 (L-03) — cangkang kartu pop-up buatan sendiri → `DetailModal` baku (layar penuh di HP, Esc &
 * klik latar lewat tumpukan lapisan).
 */
import { useEffect, useState } from "react";
import { labdipHistory } from "./rndApi";
import { errMsg, ROUND_RESULT_META, SAMPLE_STATUS_META } from "./rndMeta";
import { openRnd } from "./rndDeepLink";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatDate } from "../../utils/formatters";

export default function LabdipHistoryModal({ colorId = "", productId = "", label = "", entityId, onClose }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    const params = { color_id: colorId, product_id: productId };
    if (entityId && entityId !== "all") params.entity_id = entityId;
    labdipHistory(params).then(setData).catch((e) => setErr(errMsg(e, "Riwayat labdip belum bisa dimuat.")));
  }, [colorId, productId, entityId]);

  const rows = data?.items || [];
  // UAT 24 Okt (audit UI tahap 2) — G5-48: permintaan tanpa putaran (belum dikirim ke supplier) ikut tampil & bisa
  // dibuka; KPI "Permintaan" = jumlah permintaan yang tampil (dulu 10 permintaan vs tabel "Belum ada putaran").
  const waiting = data?.waiting || [];
  const s = data?.summary || {};
  const go = (r) => { openRnd({ view: "rnd-samples", sampleId: r.sample_id, roundId: r.round_id }); onClose?.(); };
  const isi = [...rows.map((r) => ({ ...r, kunci: r.round_id })), ...waiting.map((w) => ({ ...w, kunci: `w-${w.sample_id}`, tunggu: true, due_date: w.target_date }))];
  const ringkas = [`${s.samples_shown ?? s.samples ?? 0} permintaan`, `${s.rounds || 0} ronde`, `${s.acc || 0} ACC`, `${s.revisi || 0} revisi`, `${s.tolak || 0} ditolak`, s.best_score != null && `nilai terbaik ${s.best_score}`].filter(Boolean).join(", ");
  return (
    <DetailModal framed size="lg" onClose={onClose} label="Riwayat labdip" testId="labdip-history-modal">
      <h3 className="text-fs-16 font-semibold">Riwayat labdip</h3>
      <p className="text-fs-14 text-kn-text-2" data-testid="labdip-history-label">{label || "—"}</p>
      {err && <ErrorNotice message={err} testId="labdip-history-error" />}
      {!data && !err && <p className="mt-4 text-fs-14 text-kn-text-2" data-testid="labdip-history-loading">Memuat</p>}
      {data && isi.length === 0 && <p className="mt-4 text-fs-14 text-kn-text-2" data-testid="labdip-history-empty">Belum pernah ada labdip untuk {label || "warna ini"}.</p>}
      {data && isi.length > 0 && (
        <div className="mt-3 grid gap-2">
          <p className="text-fs-14 text-kn-text-2" data-testid="labdip-history-summary">{ringkas}</p>
          <ResponsiveTable testId="labdip-history" what="ronde" rows={isi} rowKey="kunci" onRowClick={go}
            rowTestId={(r) => (r.tunggu ? `labdip-history-waiting-${r.sample_id}` : `labdip-history-row-${r.round_id}`)} columns={[
              { key: "sample_number", header: "Permintaan", mobile: "title", render: (r) => <b>{r.sample_number}</b> },
              { key: "sample_title", header: "Judul", mobile: "subtitle", lebar: 200 },
              { key: "supplier_name", header: "Pemasok", lebar: 170, render: (r) => r.supplier_name || (r.tunggu && r.sample_status === "draft" ? "Belum dikirim" : "—") },
              { key: "round_no", header: "Ronde", align: "right", render: (r) => r.round_no },
              { key: "performed_by", header: "Dikerjakan", render: (r) => (r.performed_by ? <span data-testid={`labdip-history-performer-${r.round_id}`} title={r.recorded_by && r.recorded_by !== r.performed_by ? `Dicatat ${r.recorded_by}` : undefined}>{r.performed_by}</span> : "—") },
              { key: "due_date", header: "Tenggat", render: (r) => <span data-testid={`labdip-history-due-${r.kunci}`} className={r.overdue ? "text-kn-danger-text" : ""}>{r.due_date ? formatDate(r.due_date) : "—"}</span> },
              { key: "received_at", header: "Diterima", render: (r) => (r.received_at ? formatDate(r.received_at) : "—") },
              { key: "result", header: "Hasil", mobile: "badge", render: (r) => {
                if (r.tunggu) return SAMPLE_STATUS_META[r.sample_status]?.label || "Belum ada ronde";
                const rm = ROUND_RESULT_META[r.result || ""] || ROUND_RESULT_META[""];
                return <StatusBadge tone={rm.nada || "neutral"} label={`${rm.label}${r.score != null ? `, ${r.score}` : ""}`} />; } },
            ]} />
        </div>
      )}
    </DetailModal>
  );
}
