/**
 * PotonganBayar (PP-13) — bagian "Dipotong dulu" di form Bayar pemasok, sama untuk tagihan dan kontrabon: barang yang sudah diretur (nota debit)
 * dan uang muka pemasok, terisi usulan server dan bisa diturunkan dengan alasan. Yang sedang dipegang kontrabon lain disebut nomornya (PG-1123).
 */
import { Info } from "lucide-react";
import MoneyInput from "../../../components/MoneyInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatDate } from "../../../utils/formatters";
import { kalimatDilewati, nomorSumber, potonganDilewati } from "./potonganBayar";

const angka = (v) => { const n = parseDecimal(v); return Number.isFinite(n) ? n : 0; };

export default function PotonganBayar({ um, ptName, rp, nota, setNota, cekNota, uangMuka, setUangMuka, cekUm, alasan, setAlasan }) {
  if (!um) return null;
  const nd = um.nota_debit || {};
  const adaNota = Number(nd.tersedia) > 0 || Number(nota) > 0;
  const adaUm = Number(um.tersedia) > 0 || Number(uangMuka) > 0;
  const perlu = cekNota.perluAlasan || cekUm.perluAlasan;
  const nanti = [...(nd.belum_berlaku || []).map((x) => `nota debit ${x.nomor}`),
    ...(um.belum_berlaku || []).map((x) => `uang muka ${x.nomor}${x.tanggal ? ` (dibayar ${formatDate(x.tanggal)})` : ""}`)];
  return (
    <>
      {(um.ditahan || []).length > 0 && (
        <div className="notice-bar warning text-fs-12" data-testid="pay-supplier-ditahan">
          <Info size={13} className="shrink-0" aria-hidden="true" />
          <span>Belum bisa dipotong di sini, sedang dipegang kontrabon: {um.ditahan.map((x) => `${x.jenis === "nota_debit" ? "nota debit" : "uang muka"} ${x.nomor || ""} ${rp(x.amount)} di ${x.kontrabon} (${x.status_label})`).join(", ")}.
            Hapus potongannya di kontrabon itu bila mau dipakai di sini.</span>
        </div>
      )}
      {nanti.length > 0 && (
        <p className="notice-bar info text-fs-12" data-testid="pay-supplier-advance-nanti">
          {nanti.join(", ").replace(/^./, (h) => h.toUpperCase())} belum ada pada tanggal bayar ini, jadi belum dipotongkan.
        </p>
      )}
      {(adaNota || adaUm) && (
        <div className="space-y-2 rounded-md bg-kn-action-soft px-2 py-2 text-fs-12" data-testid="pay-supplier-advance">
          <p className="font-semibold">Dipotong dulu, tanpa uang keluar</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {adaNota && (
              <div data-testid="pay-supplier-nota">
                <label className="field-label">Barang yang sudah diretur</label>
                <MoneyInput testId="pay-supplier-nota-amount" className="field" value={nota} onChange={setNota} />
                <p className="mt-1 text-kn-text-2">Nota debit tersedia {rp(nd.tersedia)}{nomorSumber(nd.sumber) ? ` (${nomorSumber(nd.sumber)})` : ""}.</p>
              </div>
            )}
            {adaUm && (
              <div data-testid="pay-supplier-um">
                <label className="field-label">Uang muka</label>
                <MoneyInput testId="pay-supplier-advance-amount" className="field" value={uangMuka} onChange={setUangMuka} />
                <p className="mt-1 text-kn-text-2">Tersedia di {ptName} {rp(um.tersedia)}{nomorSumber(um.sumber) ? ` (${nomorSumber(um.sumber)})` : ""}. Jaminan tidak ikut.</p>
              </div>
            )}
          </div>
          {perlu && (
            <div>
              <p className="mb-1 text-kn-warning-text" data-testid="pay-supplier-dilewati">
                {kalimatDilewati(potonganDilewati({ cekNota, nota: angka(nota), cekUm, uangMuka: angka(uangMuka), um }), "", rp)}
              </p>
              <label className="field-label">Alasan tidak dipotong (wajib)</label>
              <input data-testid="pay-supplier-advance-reason" className="field" value={alasan} onChange={(e) => setAlasan(e.target.value)}
                placeholder="Mis. pemasok minta dipotong bulan depan" />
            </div>
          )}
        </div>
      )}
    </>
  );
}
