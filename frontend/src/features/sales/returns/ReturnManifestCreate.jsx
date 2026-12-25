/** RQC-T13 — isian "Kiriman baru": asal (toko / gudang), tujuan (gudang area QC), cara kirim, ekspedisi/resi/sopir. */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import PemilikBarang, { usePemilikBarang } from "../../../components/PemilikBarang";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { apiErrorText } from "../../../utils/apiError";
import { MANIFEST_MODES } from "./qc2Labels";

const QC_ROLES = ["inspection", "return"];
const LBL = "block text-fs-12 font-semibold text-kn-text-2";

export default function ReturnManifestCreate({ busy, error, onSubmit, formId = "krt-create-form" }) {
  const [warehouses, setWarehouses] = useState([]);
  const [f, setF] = useState({ kind: "toko", origin_wh: "", dest: "", mode: "own_fleet", carrier: "", tracking_no: "", driver: "", vehicle: "", note: "" });
  const [loadErr, setLoadErr] = useState("");
  const set = (p) => setF((x) => ({ ...x, ...p }));
  useEffect(() => {
    axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : r.data?.items || []))
      .catch((e) => setLoadErr(apiErrorText(e)));
  }, []);
  const opt = (w) => ({ value: w.id, label: [w.code, w.name].filter(Boolean).join(" · ") });
  const qc = warehouses.filter((w) => (w.roles || []).some((r) => QC_ROLES.includes(r)));
  const tujuan = (qc.length ? qc : warehouses).map(opt);
  const third = f.mode === "third_party";
  const pemilik = usePemilikBarang();   // G3-A — satu kiriman = barang satu PT
  const valid = f.dest && (f.kind === "toko" || f.origin_wh) && !pemilik.kurang;
  const kirim = (e) => {
    e?.preventDefault?.();
    if (!valid || busy) return;
    onSubmit({ ...pemilik.isian(), origin: { kind: f.kind, warehouse_id: f.kind === "gudang" ? f.origin_wh : "", customer_id: "" },
      destination_warehouse_id: f.dest, mode: f.mode, carrier: f.carrier, tracking_no: f.tracking_no, driver: f.driver, vehicle: f.vehicle, note: f.note });
  };
  return (
    <form id={formId} onSubmit={kirim} className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="krt-create">
      <label className={LBL}>Asal barang
        <KNSelect data-testid="krt-origin-kind" searchable={false} className="field mt-1" value={f.kind} onValueChange={(v) => set({ kind: v })}
          options={[{ value: "toko", label: "Toko pelanggan atau dibawa pemegang" }, { value: "gudang", label: "Gudang" }]} /></label>
      {f.kind === "gudang"
        ? <label className={LBL}>Gudang asal<KNSelect data-testid="krt-origin-wh" className="field mt-1" value={f.origin_wh} onValueChange={(v) => set({ origin_wh: v })} options={warehouses.map(opt)} placeholder="Pilih gudang" /></label>
        : <span />}
      <PemilikBarang pemilik={pemilik} testId="krt-pemilik" className={LBL} labelClassName="" selectClassName="field mt-1" />
      <label className={LBL}>Tujuan (area QC retur)
        <KNSelect data-testid="krt-dest" className="field mt-1" value={f.dest} onValueChange={(v) => set({ dest: v })} options={tujuan} placeholder="Pilih gudang tujuan" /></label>
      <label className={LBL}>Cara kirim
        <KNSelect data-testid="krt-mode" searchable={false} className="field mt-1" value={f.mode} onValueChange={(v) => set({ mode: v })}
          options={Object.entries(MANIFEST_MODES).map(([value, label]) => ({ value, label }))} /></label>
      {third ? (<>
        <label className={LBL}>Ekspedisi<input data-testid="krt-carrier" className="field mt-1" value={f.carrier} onChange={(e) => set({ carrier: e.target.value })} /></label>
        <label className={LBL}>No. resi<input data-testid="krt-tracking" className="field mt-1" value={f.tracking_no} onChange={(e) => set({ tracking_no: e.target.value })} /></label>
      </>) : (<>
        <label className={LBL}>Sopir<input data-testid="krt-driver" className="field mt-1" value={f.driver} onChange={(e) => set({ driver: e.target.value })} /></label>
        <label className={LBL}>Kendaraan<input data-testid="krt-vehicle" className="field mt-1" value={f.vehicle} onChange={(e) => set({ vehicle: e.target.value })} /></label>
      </>)}
      <label className={`${LBL} sm:col-span-2`}>Catatan (opsional)<input data-testid="krt-note" className="field mt-1" value={f.note} onChange={(e) => set({ note: e.target.value })} /></label>
      <div className="sm:col-span-2"><ErrorNotice message={error || loadErr} testId="krt-create-error" /></div>
      <div className="sm:col-span-2">
        <Button jenis="utama" type="submit" disabled={!valid} sibuk={busy} testId="krt-create-submit">Buat kiriman</Button>
      </div>
    </form>
  );
}
