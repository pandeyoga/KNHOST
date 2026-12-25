/** RQC-T13 — kiriman retur ke Rancamalang (KRT-): buat · pindai roll · berangkatkan · terima di Rancamalang · biaya
 *  (spec §5.5(4), §10.2, §12). Galat server (mis. 409 `ROLL_SUDAH_DI_KIRIMAN`, `BARANG_TIDAK_DI_TEMPAT`) tampil apa
 *  adanya lewat `apiErrorText`. Pindai = `QrCameraScan` HP (kamera bila ada, selalu ada isian ketik). */
import { useCallback, useEffect, useRef, useState } from "react";
import { Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { LEGACY_TONE } from "../../../utils/statusVocab";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { askReason } from "../../../services/confirmService";
import QrCameraScan from "../mobile/returns/QrCameraScan";
import ReturnManifestCreate from "./ReturnManifestCreate";
import ReturnManifestCost from "./ReturnManifestCost";
import { MANIFEST_STATUS_LABEL, MANIFEST_STATUS_TONE } from "./qc2Labels";

const BASE = `${API}/sales-returns-manifests`;

export default function ReturnManifestModal({ open, manifestId, currentUser, onClose, onChanged }) {
  const [m, setM] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [trip, setTrip] = useState({ carrier: "", tracking_no: "", driver: "", vehicle: "" });
  const lock = useRef(false);
  const perms = currentUser?.permissions;
  const canCost = can(perms, "sales_return", "post_logistics");

  const terapkan = useCallback((doc) => {
    setM(doc);
    setTrip({ carrier: doc?.carrier || "", tracking_no: doc?.tracking_no || "", driver: doc?.driver || "", vehicle: doc?.vehicle || "" });
  }, []);
  useEffect(() => {
    setErr(""); setM(null);
    if (!open || !manifestId) return;
    axios.get(`${BASE}/${manifestId}`).then((r) => terapkan(r.data)).catch((e) => setErr(apiErrorText(e)));
  }, [open, manifestId, terapkan]);

  /** Satu aksi dalam satu waktu; hasil = dokumen kiriman terbaru. */
  async function jalankan(fn) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setErr("");
    try { const res = await fn(); if (res?.data) { terapkan(res.data); onChanged?.(res.data); } return res; }
    catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  const buat = (payload) => jalankan(() => axios.post(BASE, payload));
  const pindai = (kode) => jalankan(() => (m.status === "draft"
    ? axios.post(`${BASE}/${m.id}/rolls`, { codes: [kode] })
    : axios.post(`${BASE}/${m.id}/receive`, { codes: [kode], warehouse_id: m.destination_warehouse_id })));
  const lepas = (r) => jalankan(() => axios.delete(`${BASE}/${m.id}/rolls/${r.roll_id}`));
  const berangkat = () => jalankan(() => axios.post(`${BASE}/${m.id}/dispatch`, trip));
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan kiriman ${m.number}?`, danger: true, reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan kiriman" });
    if (alasan !== null) jalankan(() => axios.post(`${BASE}/${m.id}/cancel`, { reason: alasan }));
  };

  const draft = m?.status === "draft";
  const jalan = m && ["dispatched", "partially_arrived"].includes(m.status);
  const third = m?.mode === "third_party";
  const isian = (kunci, label) => (
    <label className="block"><span className="field-label">{label}</span>
      <input className="field w-full" data-testid={`krt-trip-${kunci === "tracking_no" ? "tracking" : kunci}`} value={trip[kunci]} onChange={(e) => setTrip({ ...trip, [kunci]: e.target.value })} /></label>
  );
  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
    { key: "retur", header: "Retur", mobile: "subtitle", render: (r) => r.return_number },
    { key: "pelanggan", header: "Pelanggan", render: (r) => r.customer_name || "—" },
    { key: "tiba", header: "Tiba", render: (r) => (r.arrived_at ? "Sudah" : "Belum") },
  ];
  return (
    <FormModal open={open} onClose={onClose} size="lg" icon={Truck} testId="krt-modal"
      title={m ? `Kiriman ${m.number}` : "Kiriman baru ke Rancamalang"}
      subtitle={m ? `${m.origin?.kind === "gudang" ? `Gudang ${m.origin.warehouse_name || ""}` : "Toko atau pemegang barang"} ke ${m.destination_warehouse_name || "gudang tujuan"}${m.mode_label ? `, ${m.mode_label}` : ""}` : "Satu roll hanya boleh ada di satu kiriman terbuka."}
      footer={draft ? (
        <div className="kn-modal-actions">
          <Button disabled={busy} testId="krt-cancel" onClick={batal}>Batalkan kiriman</Button>
          <Button jenis="utama" disabled={busy || !(m.rolls || []).length} testId="krt-dispatch" onClick={berangkat}>Berangkatkan</Button>
        </div>
      ) : undefined}>
      {!manifestId && <ReturnManifestCreate busy={busy} error={err} onSubmit={buat} />}
      {manifestId && <ErrorNotice message={err} testId="krt-error" />}
      {manifestId && !m && !err && <p className="text-fs-13 text-kn-text-2">Memuat kiriman…</p>}
      {m && (
        <div className="space-y-4 text-fs-13" data-testid="krt-detail">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <StatusBadge testId="krt-status" status={m.status} tone={LEGACY_TONE[MANIFEST_STATUS_TONE[m.status]] || "neutral"} label={MANIFEST_STATUS_LABEL[m.status] || m.status} />
            {third && m.carrier && <span>Ekspedisi {m.carrier}{m.tracking_no ? `, resi ${m.tracking_no}` : ""}</span>}
            {!third && m.driver && <span>Sopir {m.driver}{m.vehicle ? `, ${m.vehicle}` : ""}</span>}
          </div>
          {(draft || jalan) && (
            <div data-testid={draft ? "krt-scan-add" : "krt-scan-receive"}>
              <p className="field-label">{draft ? "Pindai roll yang masuk kiriman" : `Pindai roll yang tiba di ${m.destination_warehouse_name || "Rancamalang"}`}</p>
              <QrCameraScan testId="krt-scan" disabled={busy} onCode={pindai} />
            </div>
          )}
          <ResponsiveTable testId="krt-rolls" columns={KOLOM} rows={m.rolls || []} rowKey="roll_id" rowTestId={(r) => `krt-roll-${r.roll_no}`} what="roll" empty="Belum ada roll."
            actions={draft ? (r) => <Button jenis="teks" kecil disabled={busy} testId={`krt-remove-${r.roll_no}`} onClick={() => lepas(r)}>Hapus</Button> : undefined} />
          {draft && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="krt-trip">
              {third ? <>{isian("carrier", "Ekspedisi")}{isian("tracking_no", "No. resi")}</> : <>{isian("driver", "Sopir")}{isian("vehicle", "Kendaraan")}</>}
            </div>
          )}
          {canCost && !draft && m.status !== "cancelled" && <ReturnManifestCost key={`${m.id}:${m.cost?.rev || 0}`} manifest={m} onSaved={(doc) => { terapkan(doc); onChanged?.(doc); }} />}
        </div>
      )}
    </FormModal>
  );
}
