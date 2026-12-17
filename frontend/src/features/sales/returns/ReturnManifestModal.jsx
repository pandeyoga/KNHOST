/** RQC-T13 — kiriman retur ke Rancamalang (KRT-): buat · pindai roll · berangkatkan · terima di Rancamalang · biaya
 *  (spec §5.5(4), §10.2, §12). Galat server (mis. 409 `ROLL_SUDAH_DI_KIRIMAN`, `BARANG_TIDAK_DI_TEMPAT`) tampil apa
 *  adanya lewat `apiErrorText`. Pindai = `QrCameraScan` HP (kamera bila ada, selalu ada isian ketik). */
import { useCallback, useEffect, useRef, useState } from "react";
import { Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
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
  const fld = "block text-[10.5px] font-semibold uppercase tracking-wide text-[#6B6B73]";
  return (
    <FormModal open={open} onClose={onClose} size="lg" icon={Truck} testId="krt-modal"
      title={m ? `Kiriman ${m.number}` : "Kiriman baru ke Rancamalang"}
      subtitle={m ? `${m.origin?.kind === "gudang" ? `Gudang ${m.origin.warehouse_name || ""}` : "Toko / pemegang barang"} → ${m.destination_warehouse_name || "gudang tujuan"} · ${m.mode_label || ""}` : "Satu roll hanya boleh ada di satu kiriman terbuka."}>
      {!manifestId && <ReturnManifestCreate busy={busy} error={err} onSubmit={buat} />}
      {manifestId && !m && (err ? <p className="text-[12px] text-[#A8221A]" role="alert" data-testid="krt-error">{err}</p> : <p className="text-[12px] text-muted">Memuat…</p>)}
      {m && (
        <div className="space-y-3" data-testid="krt-detail">
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <span className={`status-pill ${MANIFEST_STATUS_TONE[m.status] || "pill-muted"}`} data-testid="krt-status">{MANIFEST_STATUS_LABEL[m.status] || m.status}</span>
            {third && m.carrier && <span>Ekspedisi {m.carrier}{m.tracking_no ? ` · resi ${m.tracking_no}` : ""}</span>}
            {!third && m.driver && <span>Sopir {m.driver}{m.vehicle ? ` · ${m.vehicle}` : ""}</span>}
          </div>
          {err && <p className="rounded-md bg-[#FDECEA] px-3 py-2 text-[12px] text-[#A8221A]" role="alert" data-testid="krt-error">{err}</p>}
          {(draft || jalan) && (
            <div data-testid={draft ? "krt-scan-add" : "krt-scan-receive"}>
              <p className="mb-1 text-[11.5px] font-semibold">{draft ? "Pindai roll yang masuk kiriman" : `Pindai roll yang tiba di ${m.destination_warehouse_name || "Rancamalang"}`}</p>
              <QrCameraScan testId="krt-scan" disabled={busy} onCode={pindai} />
            </div>
          )}
          <div className="table-wrap">
            <table className="data-table" data-testid="krt-rolls">
              <thead><tr><th>Roll</th><th>Retur</th><th>Pelanggan</th><th>Tiba</th><th /></tr></thead>
              <tbody>
                {(m.rolls || []).length === 0 && <tr><td colSpan={5} className="text-muted">Belum ada roll.</td></tr>}
                {(m.rolls || []).map((r) => (
                  <tr key={r.roll_id} data-testid={`krt-roll-${r.roll_no}`}>
                    <td className="font-mono font-semibold">{r.roll_no}</td><td className="font-mono text-xs">{r.return_number}</td>
                    <td>{r.customer_name || "—"}</td><td>{r.arrived_at ? "Sudah" : "Belum"}</td>
                    <td className="text-right">{draft && <button type="button" className="link-button" disabled={busy} data-testid={`krt-remove-${r.roll_no}`} onClick={() => lepas(r)}>Hapus</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {draft && (
            <div className="grid gap-2 sm:grid-cols-2" data-testid="krt-trip">
              {third ? (<>
                <label className={fld}>Ekspedisi<input className="field mt-1" data-testid="krt-trip-carrier" value={trip.carrier} onChange={(e) => setTrip({ ...trip, carrier: e.target.value })} /></label>
                <label className={fld}>No. resi<input className="field mt-1" data-testid="krt-trip-tracking" value={trip.tracking_no} onChange={(e) => setTrip({ ...trip, tracking_no: e.target.value })} /></label>
              </>) : (<>
                <label className={fld}>Sopir<input className="field mt-1" data-testid="krt-trip-driver" value={trip.driver} onChange={(e) => setTrip({ ...trip, driver: e.target.value })} /></label>
                <label className={fld}>Kendaraan<input className="field mt-1" data-testid="krt-trip-vehicle" value={trip.vehicle} onChange={(e) => setTrip({ ...trip, vehicle: e.target.value })} /></label>
              </>)}
              <div className="flex gap-2 sm:col-span-2">
                <button type="button" className="primary-button" disabled={busy || !(m.rolls || []).length} data-testid="krt-dispatch" onClick={berangkat}>Berangkatkan</button>
                <button type="button" className="secondary-button" disabled={busy} data-testid="krt-cancel" onClick={batal}>Batalkan kiriman</button>
              </div>
            </div>
          )}
          {canCost && !draft && m.status !== "cancelled" && <ReturnManifestCost key={`${m.id}:${m.cost?.rev || 0}`} manifest={m} onSaved={(doc) => { terapkan(doc); onChanged?.(doc); }} />}
        </div>
      )}
    </FormModal>
  );
}
