/**
 * MuatanTransfer — roll yang naik truk pindah gudang (PP-03, PG-918), sama dengan yang dipindai HP. Yang tidak dicentang tetap di gudang
 * asal dan tidak tertulis di surat jalannya. Belum ada yang mencatat = semuanya naik.
 */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";

/** Semua roll dokumen pindah gudang, dengan nama barang dan satuannya. */
export const rollTransfer = (t) => (t?.items || []).flatMap((it) => (it.rolls || []).map((r) => ({ ...r, unit: it.unit, product_name: it.product_name || it.sku })));
/** Id roll yang naik: catatan muatnya, atau semuanya bila belum ada yang mencatat. */
export const rollDimuat = (t, rolls = rollTransfer(t)) => {
  const ada = new Set(rolls.map((r) => r.roll_id));
  return t?.muat ? (t.muat.rolls || []).map((x) => x.roll_id).filter((x) => ada.has(x)) : [...ada];
};

export default function MuatanTransfer({ transfer, dimuat, boleh, onUbah }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const rolls = rollTransfer(transfer);
  const naik = new Set(dimuat);
  const jalan = async (isi) => {
    setSibuk(true); setGalat("");
    try { onUbah((await axios.post(`${API}/transfers/${transfer.id}/muat`, isi)).data.roll_ids); } catch (e) { setGalat(apiErrorText(e, "Daftar muat belum tersimpan. Coba lagi.")); }
    setSibuk(false);
  };
  if (!rolls.length) return null;
  return (
    <section className="grid gap-2" data-testid="transfer-muatan">
      <h4 className="font-bold">Roll yang naik truk</h4>
      <p data-testid="transfer-muatan-ringkas">{naik.size} dari {rolls.length} roll.{naik.size < rolls.length ? ` ${rolls.length - naik.size} roll tetap di ${transfer.source_warehouse_name || "gudang asal"}.` : ""}</p>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="transfer-muatan-galat" />
      <div className="max-h-72 overflow-y-auto rounded-lg border border-kn-divider px-3">
        {rolls.map((r) => (
          <label key={r.roll_id} className="flex min-h-9 items-center gap-2 border-t border-kn-divider text-fs-13 first:border-t-0" data-testid={`transfer-muatan-${r.roll_no}`}>
            <input type="checkbox" checked={naik.has(r.roll_id)} disabled={!boleh || sibuk} aria-label={`Roll ${r.roll_no} naik truk`} onChange={(e) => jalan(e.target.checked ? { tambah: [r.roll_id] } : { lepas: [r.roll_id] })} />
            <span className="min-w-0 flex-1">{r.roll_no} <span className="text-kn-text-2">{r.product_name}{r.lot ? `, lot ${r.lot}` : ""}</span></span>
            <span className="shrink-0 tabular-nums">{formatQty(r.length)} {r.unit}</span>
          </label>))}
      </div>
      {boleh && naik.size < rolls.length && <div><Button kecil sibuk={sibuk} onClick={() => jalan({ tambah: rolls.filter((r) => !naik.has(r.roll_id)).map((r) => r.roll_id) })} testId="transfer-muatan-semua">Naikkan semua</Button></div>}
    </section>
  );
}
