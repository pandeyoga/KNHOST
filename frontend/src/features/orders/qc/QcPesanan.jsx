/**
 * QcPesanan (GQ-1) — QC yang diminta sales untuk satu pesanan, di rincian pesanan komputer dan HP sales: sudah sampai mana, roll mana
 * yang tidak lolos dan kenapa, siapa yang memeriksa, dan tombol untuk meminta, mengubah, atau membatalkannya.
 *
 * Aturannya di server (`services/qc_pesanan.py`). Batas ubah = sampai barangnya berangkat (`boleh_diubah`, `sebab`).
 */
import { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import QcRequestPicker, { qcPayload } from "../../../components/QcRequestPicker";
import { kemajuanQc, QcStatusBadge, TandaQcRoll } from "../../../components/QcStatusBadge";
import { useLive } from "../../../hooks/useLiveList";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDateTime, formatQty } from "../../../utils/formatters";

const SAMPAI = 6;   // roll yang langsung terlihat; sisanya dibuka dengan satu tombol
const TOPIK = ["inspections", "sales-orders", "outbound"];

/** Kalimat keadaan, dari yang paling perlu diketahui sales. */
export function kalimatQc(k) {
  if (!k) return "";
  const r = k.ringkas || {};
  if (!r.total) return k.status === "passed" ? "Semua roll yang diperiksa sudah lolos." : "Diperiksa begitu barangnya ada di gudang.";
  const belumAda = k.spk?.length > 0 && !k.spk.some((s) => s.assigned_name) ? "Belum ada petugas QC yang mengambilnya." : "";
  if (k.status === "passed") return "Sudah lulus, boleh dikirim.";
  return [k.status === "failed" ? "Ada roll yang tidak lolos dan sedang diganti." : "", belumAda || (k.spk?.length ? `Diperiksa ${[...new Set(k.spk.map((s) => s.assigned_name).filter(Boolean))].join(", ")}.` : ""),
    "Barang belum bisa berangkat."].filter(Boolean).join(" ");
}

function UbahQc({ data, onClose, onSaved }) {
  const qr = data.qc_request || {};
  const ada = ["full", "sampling"].includes(qr.mode);
  const [v, setV] = useState({ mode: ada ? qr.mode : "full", pct: Number(qr.sample_pct) || 10 });
  const [alasan, setAlasan] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const batal = v.mode === "none";
  const sama = ada && v.mode === qr.mode && (v.mode !== "sampling" || Number(v.pct) === Number(qr.sample_pct));
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const { qc_request: mode, qc_sample_pct: sample_pct } = qcPayload(v);
      const r = await axios.put(`${API}/sales-orders/${data.order_id}/qc-request`, { mode, sample_pct, reason: alasan.trim() });
      notifySuccess(batal ? "Permintaan QC dibatalkan" : ada ? "Permintaan QC diubah" : "QC diminta", data.order_number);
      onSaved(r.data);
    } catch (e) { setGalat(apiErrorText(e, "Permintaan QC belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`${ada ? "Ubah QC" : "Minta QC"} ${data.order_number}`} icon={ShieldCheck} testId="ubah-qc" size="sm" busy={sibuk} error={galat}
      onSubmit={simpan} submitLabel={batal ? "Batalkan QC" : ada ? "Simpan" : "Minta QC"} submitDisabled={sama || (batal && alasan.trim().length < 5)}>
      <div className="grid gap-3">
        <QcRequestPicker value={v} onChange={setV} judul="Yang diperiksa" polos tanpaNone={!ada} />
        {batal && (
          <label className="block"><span className="field-label">Alasan dibatalkan</span>
            <textarea className="field" rows={2} value={alasan} onChange={(e) => setAlasan(e.target.value)} placeholder="Contoh: pelanggan setuju tanpa pemeriksaan" data-testid="ubah-qc-alasan" />
            <span className="mt-1 block text-fs-12 text-kn-text-2">Barangnya boleh langsung dikirim. Roll yang sudah tidak lolos tetap ditahan.</span></label>)}
      </div>
    </FormModal>
  );
}

export default function QcPesanan({ order, onChanged, testId = "qc-pesanan" }) {
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [ubah, setUbah] = useState(false);
  const [semua, setSemua] = useState(false);
  const jalan = order.order_type !== "sample";
  const muat = useCallback(async ({ quiet = false } = {}) => {
    try { if (!quiet) setGalat(""); setData((await axios.get(`${API}/sales-orders/${order.id}/qc-request`)).data); setGalat(""); }
    catch (e) { if (!quiet) setGalat(apiErrorText(e, "Keadaan QC pesanan ini belum bisa dimuat.")); }
  }, [order.id]);
  useEffect(() => { if (jalan) muat(); }, [jalan, muat, order.updated_at, order.status]);
  useLive(TOPIK, muat, { enabled: jalan, anyEntity: true });
  if (!jalan) return null;
  if (galat) return <ErrorNotice message={galat} onRetry={muat} testId={`${testId}-galat`} />;
  if (!data) return null;
  const k = data.keadaan;
  const dibatalkan = data.qc_request?.dibatalkan;
  if (!k && !data.boleh_diubah && !dibatalkan) return null;   // tidak diminta dan tidak bisa diminta lagi: tidak ada yang perlu dibaca
  const rolls = (k?.rolls || []).filter((r) => r.qc);
  const maju = kemajuanQc(k?.ringkas);
  return (
    <section className="rounded-lg border border-kn-divider bg-white p-3" data-testid={testId} aria-label="QC sebelum kirim">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-14 font-semibold text-kn-text"><ShieldCheck size={16} aria-hidden="true" />QC sebelum kirim
          {k && <QcStatusBadge status={k.status} testId={`${testId}-status`} />}</h3>
        {data.boleh_diubah && <Button kecil testId={`${testId}-ubah`} onClick={() => setUbah(true)}>{k ? "Ubah" : "Minta QC"}</Button>}
      </div>
      {!k ? (
        <p className="mt-1 text-fs-13 text-kn-text-2" data-testid={`${testId}-tidak`}>{dibatalkan ? `Dibatalkan ${dibatalkan.oleh}: ${dibatalkan.alasan}` : "Tidak diminta. Barang langsung disiapkan dan dikirim."}</p>
      ) : (
        <div className="mt-2 grid grid-cols-1 gap-2">
          <p className="text-fs-13 text-kn-text" data-testid={`${testId}-kalimat`}>{[k.sebutan, maju].filter(Boolean).join(", ")}. {kalimatQc(k)}</p>
          {k.naik && <p className="text-fs-12 text-kn-warning-text" data-testid={`${testId}-naik`}>Contohnya ada yang tidak lolos, jadi semua roll pesanan ini diperiksa.</p>}
          {maju && (
            <div className="h-2 w-full overflow-hidden rounded bg-kn-neutral-soft" role="progressbar" aria-label={maju} aria-valuenow={k.ringkas.lulus} aria-valuemin={0} aria-valuemax={k.ringkas.wajib}>
              <div className={`h-full rounded ${k.status === "passed" ? "bg-kn-success-solid" : "bg-kn-action"}`} style={{ width: `${Math.round((k.ringkas.lulus / k.ringkas.wajib) * 100)}%` }} /></div>)}
          {rolls.length > 0 && (
            <ul className="divide-y divide-kn-divider" data-testid={`${testId}-roll`}>
              {(semua ? rolls : rolls.slice(0, SAMPAI)).map((r) => (
                <li key={r.roll_id} className="flex items-center justify-between gap-2 py-1.5 text-fs-13">
                  <span className="min-w-0"><b>{r.roll_no}</b> <span className="text-kn-text-2 tabular-nums">{formatQty(r.panjang)} {r.unit}</span></span>
                  <TandaQcRoll qc={r.qc} testId={`${testId}-roll-${r.roll_no}`} />
                </li>))}
            </ul>)}
          {rolls.length > SAMPAI && <Button jenis="teks" kecil className="justify-self-start" onClick={() => setSemua((x) => !x)} testId={`${testId}-semua`}>{semua ? "Ringkas lagi" : `Lihat ${rolls.length} roll`}</Button>}
          {k.tolakan?.length > 0 && (
            <div data-testid={`${testId}-tolakan`}>
              <p className="text-fs-12 font-semibold text-kn-text-2">Tidak lolos</p>
              <ul className="grid gap-1">{k.tolakan.map((t) => (
                <li key={`${t.spk}-${t.roll_id}`} className="text-fs-13 text-kn-text"><b>{t.roll_no}</b>: {t.alasan || "tanpa alasan"}
                  <span className="block text-fs-12 text-kn-text-2">{[t.oleh, t.at && formatDateTime(t.at), t.spk].filter(Boolean).join(", ")}</span></li>))}</ul>
            </div>)}
          {!data.boleh_diubah && data.sebab && k.status !== "passed" && <p className="text-fs-12 text-kn-text-2">{data.sebab}</p>}
        </div>
      )}
      {ubah && <UbahQc data={data} onClose={() => setUbah(false)} onSaved={(d) => { setUbah(false); setData(d); onChanged?.(); }} />}
    </section>
  );
}
