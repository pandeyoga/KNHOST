/**
 * MakloonPartnerScorePanel — bagian "Skor mitra" di Kinerja Mitra Makloon (fase 3 · P5, D-22).
 *
 * Dulu skor mitra tampil di TIGA tempat: kartu "Skor Mitra Makloon" di Klaim Selisih Makloon, tab "Skor Mitra" di
 * detail Mitra Makloon (360°), dan rekap susut & klaim — tiap tempat dengan potongan metrik berbeda. Kini satu
 * layar: tabel skor (turunan klaim, `/makloon-partners/scorecard`), klik mitra → pop-up skor PROSES per mitra
 * (`/makloons/{id}/scorecard`: yield realisasi, pencapaian yield, input/output — dulu di tab 360°).
 * U06 (28 Des) — skor satu mitra tampil di rincian mitranya (`SkorSatuMitra`), rekapnya di sini. `focusPartner` (preset tautan) membuka
 * pop-up mitra itu.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import DetailPopup from "../../../components/DetailPopup";
import { Bagian } from "../../../components/Kotak";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatCurrency, formatPct, formatQty } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { partnerScorecard } from "./makloonApi";
import { isZeroMetric } from "../../../components/ListPageParts";

const pct = (v) => (v == null ? "—" : formatPct(Number(v) * 100));   // P-06 — koma desimal id-ID

// Fase 4 · R3 (L-08) — nilai 0 (mis. selisih "0%") tampil NETRAL, bukan hijau/merah (sama dengan MetricRow baku).
function Kpi({ label, value, tone = "var(--kn-text)", testId }) {
  return (
    <div className="min-w-0" data-testid={testId}>
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <p className="text-fs-16 font-bold tabular-nums leading-tight" style={{ color: isZeroMetric(value) ? "var(--kn-text-2)" : tone }}>{value ?? "—"}</p>
    </div>
  );
}

/** Isi skor satu mitra: hasil terima dibanding target dan hasil prosesnya. Dipakai jendela di rekap dan tab Kinerja rincian mitra. */
function IsiSkorMitra({ partner }) {
  const [card, setCard] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/makloons/${partner.makloon_id}/scorecard`)
      .then((r) => { if (alive) setCard(r.data); })
      .catch((e) => { if (alive) setErr(e.response?.data?.detail || "Gagal memuat skor proses mitra."); });
    return () => { alive = false; };
  }, [partner.makloon_id]);
  const sc = card?.metrics || {};
  return (
      <div className="grid gap-4">
        <section className="grid gap-1.5">
          <h3 className="text-fs-14 font-bold">Hasil terima dibanding target</h3>
          <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
            <Kpi label="Langkah selesai" value={partner.steps} />
            <Kpi label="Rata-rata selisih" value={formatPct(partner.avg_variance_pct, 2, { trim: true })}
              tone={(partner.avg_variance_pct ?? 0) < 0 ? "var(--kn-danger-text)" : "var(--kn-success-text)"} />
            <Kpi label="Sesuai target" value={formatPct(partner.on_target_pct, 1, { trim: true })} />
            <Kpi label="Klaim" value={partner.claims} />
            <Kpi label="Nilai klaim" value={formatCurrency(partner.claim_amount || 0)} />
          </div>
        </section>
        <section className="grid gap-1.5" data-testid="mkl-partner-score-process">
          <h3 className="text-fs-14 font-bold">Hasil proses</h3>
          {err ? <p className="text-fs-12 text-kn-danger-text">{err}</p>
            : !card ? <p className="text-fs-12 text-kn-text-2">Memuat…</p>
            : !card.has_data ? (
              <p className="py-4 text-center text-fs-12 text-kn-text-2">Belum ada data proses (mulai terisi setelah Order Makloon dijalankan).</p>
            ) : (
              <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                <Kpi label="Total pesanan" value={sc.total_orders} />
                <Kpi label="Langkah diterima" value={sc.received_steps} />
                <Kpi label="Hasil nyata" value={pct(sc.realized_yield)} tone="var(--kn-action)" />
                <Kpi label="Pencapaian hasil" value={pct(sc.yield_attainment)} />
                <Kpi label="Total bahan" value={formatQty(sc.total_input_qty)} />
                <Kpi label="Total hasil" value={formatQty(sc.total_output_qty)} />
                {/* G2-F — tepat waktu dari tenggat langkah (lead time kontrak/mitra); langkah tanpa tenggat tidak dihitung */}
                <Kpi label="Tepat waktu" value={sc.due_steps ? `${pct(sc.on_time_rate)} (${sc.on_time_steps}/${sc.due_steps})` : "—"} />
                {/* G5-D (N10-07) — satuan berbeda tidak dijumlah: hasil per bahan & capaian per pasangan satuan. */}
                {sc.satuan_campur && (
                  <div className="col-span-2 sm:col-span-3" data-testid="mkl-partner-score-per-satuan">
                    <p className="text-fs-12 font-bold text-kn-text-2">Per satuan, tanpa angka gabungan</p>
                    {(sc.per_satuan || []).map((x) => (
                      <p key={`${x.satuan_bahan}-${x.satuan_hasil}`} className="text-fs-12 tabular-nums">
                        {x.satuan_bahan} → {x.satuan_hasil}: {x.langkah} langkah · bahan {formatQty(x.bahan)} · hasil {formatQty(x.hasil)}
                        {" "}· hasil per bahan {x.hasil_per_bahan == null ? "—" : formatQty(x.hasil_per_bahan)} · capaian {pct(x.capaian)}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            )}
        </section>
      </div>
  );
}

function PartnerScoreModal({ partner, onClose }) {
  return (
    <DetailPopup open onClose={onClose} testId="mkl-partner-score-modal" maxWidth="max-w-2xl" subtitle="Skor mitra makloon"
      title={<span data-testid="mkl-partner-score-name">{partner.makloon_name || partner.makloon_id}</span>}>
      <IsiSkorMitra partner={partner} />
    </DetailPopup>
  );
}

/** U06 — tab Kinerja di rincian mitra: skor mitra itu saja, dari sumber yang sama dengan rekap semua mitra. */
export function SkorSatuMitra({ makloonId, selectedEntity }) {
  const [baris, setBaris] = useState(null);
  const [galat, setGalat] = useState("");
  useEffect(() => {
    let hidup = true;
    setBaris(null); setGalat("");
    partnerScorecard(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {})
      .then((r) => { if (hidup) setBaris((Array.isArray(r) ? r : []).find((x) => x.makloon_id === makloonId) || { makloon_id: makloonId }); })
      .catch((e) => { if (hidup) setGalat(apiErrorText(e, "Skor mitra tidak bisa dimuat.")); });
    return () => { hidup = false; };
  }, [makloonId, selectedEntity]);
  if (galat) return <p className="text-fs-14 text-kn-danger-text" role="alert">{galat}</p>;
  if (!baris) return <p className="text-fs-14 text-kn-text-2" role="status">Memuat…</p>;
  return <IsiSkorMitra partner={baris} />;
}

const COLUMNS = [
  { key: "makloon_name", header: "Mitra", mobile: "title", render: (s) => <span className="font-semibold">{s.makloon_name || s.makloon_id}</span> },
  { key: "steps", header: "Langkah selesai", align: "right", priority: 3 },
  { key: "avg_variance_pct", header: "Rata-rata selisih", align: "right", priority: 1,
    render: (s) => <span className={(s.avg_variance_pct ?? 0) < 0 ? "text-kn-danger-text" : "text-kn-success-text"}>{formatPct(s.avg_variance_pct, 2, { trim: true })}</span> },
  { key: "on_target_pct", header: "Sesuai target", align: "right", priority: 2, render: (s) => formatPct(s.on_target_pct, 1, { trim: true }) },
  { key: "claims", header: "Klaim", align: "right", priority: 4 },
  { key: "claim_amount", header: "Nilai klaim", align: "right", priority: 5, render: (s) => formatCurrency(s.claim_amount || 0) },
];

export default function MakloonPartnerScorePanel({ selectedEntity, focusPartner = "", onFocusConsumed }) {
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(null);
  // FIX-8 (B1b UI-49) — dulu `.catch(() => setRows([]))`: finance ditolak 403 lalu layar menulis "Belum ada penerimaan
  // makloon untuk dinilai" padahal peran lain melihat 2 mitra. Kini galat dibawa → "Anda tidak punya akses …".
  const [loadErr, setLoadErr] = useState(null);
  const load = () => {
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    setRows(null); setLoadErr(null);
    partnerScorecard(params).then((r) => setRows(Array.isArray(r) ? r : [])).catch((e) => { setLoadErr(e); setRows([]); });
  };
  useEffect(load, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps
  // Tautan "Skor mitra" dari detail Mitra Makloon (360°) → langsung buka pop-up mitra itu.
  useEffect(() => {
    if (!focusPartner || rows === null) return;
    setOpen(rows.find((r) => r.makloon_id === focusPartner) || { makloon_id: focusPartner, makloon_name: "" });
    onFocusConsumed?.();
  }, [focusPartner, rows]); // eslint-disable-line

  return (
    <Bagian testId="mkl-partner-score" judul="Skor mitra" ket="klik mitra untuk skor prosesnya">
        <ResponsiveTable testId="partner-scorecard" rows={rows || []} rowKey="makloon_id" loading={rows === null}
          error={loadErr} onRetry={load} what="skor mitra makloon"
          rowTestId={(s) => `scorecard-row-${s.makloon_id}`} columns={COLUMNS} onRowClick={setOpen}
          empty={<span data-testid="scorecard-empty">Belum ada penerimaan makloon untuk dinilai.</span>} />
      {open && <PartnerScoreModal partner={open} onClose={() => setOpen(null)} />}
    </Bagian>
  );
}
