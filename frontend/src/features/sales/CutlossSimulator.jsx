/**
 * CutlossSimulator (LN-092) — contoh hitung potongan cacat (KLR-01/02) dan diskon nominal (KLR-06/07); tidak menyimpan apa pun.
 * G7-L6 — isi jendela "Coba hitung potongan" di Kebijakan Retur (dulu kartu terbuka di atas daftar).
 */
import { useState } from "react";
import { Calculator } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import MoneyInput from "../../components/MoneyInput";
import DecimalInput from "../../components/DecimalInput";
import { formatCurrency, formatQty } from "../../utils/formatters";
import Rincian from "../settings/Rincian";

export default function CutlossSimulator() {
  const [c, setC] = useState({ roll_length: 120, defect_from: 46, defect_to: 60, unit_price: 50000 });
  const [d, setD] = useState({ qty_affected: 15, amount: 250000 });
  const [res, setRes] = useState(null);
  const [disc, setDisc] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setErr(null); setBusy(true);
    try {
      const [a, b] = await Promise.all([axios.post(`${API}/sales-returns/cutloss/simulate`, c), axios.post(`${API}/sales-returns/discount/simulate`, d)]);
      setRes(a.data); setDisc(b.data);
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const num = (obj, set, k, label, tid, uang = false) => (
    <label className="grid content-start gap-1"><span className="form-label">{label}</span>
      {uang ? <MoneyInput testId={tid} value={obj[k]} showPreview={false} onChange={(v) => set({ ...obj, [k]: Number(v) || 0 })} />
        : <DecimalInput data-testid={tid} value={obj[k]} className="field"
          onChange={(v) => set({ ...obj, [k]: Number(v) })} />}
    </label>
  );
  return (
    <div className="grid gap-4" data-testid="cutloss-simulator">
      <section>
        <h4 className="cfg-section-title">Bagian cacat dipotong</h4>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {num(c, setC, "roll_length", "Panjang roll (yd)", "cutloss-length")}
          {num(c, setC, "defect_from", "Cacat dari yd", "cutloss-from")}
          {num(c, setC, "defect_to", "Sampai yd", "cutloss-to")}
          {num(c, setC, "unit_price", "Harga jual per yd", "cutloss-price", true)}
        </div>
      </section>
      <section>
        <h4 className="cfg-section-title">Diskon untuk barang cacat</h4>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {num(d, setD, "qty_affected", "Jumlah cacat (yd)", "discount-qty")}
          {num(d, setD, "amount", "Nilai diskon", "discount-amount", true)}
        </div>
      </section>
      <div><Button jenis="utama" icon={Calculator} sibuk={busy} testId="cutloss-simulate" onClick={run}>Hitung</Button></div>
      <ErrorNotice message={err} testId="cutloss-error" onDismiss={() => setErr(null)} />
      {res && (
        <div data-testid="cutloss-result">
          <Rincian testId="cutloss-pieces" isi={[
            ["Diterima pelanggan", `${res.customer_pieces.join(" yd + ")} yd`],
            ["Bagian cacat", `${formatQty(res.defect_qty)} yd`],
            ["Ganti rugi", formatCurrency(res.compensation_value)],
            ["Panjang cocok", res.reconciles ? "Ya, jumlah potongan sama dengan panjang roll" : "Tidak, periksa lagi angkanya"],
            disc ? ["Diskon", `${formatCurrency(disc.discount_value)} untuk ${formatQty(disc.qty_affected)} yd cacat, stok tidak berubah`] : null,
          ].filter(Boolean)} />
          <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="cutloss-note">{[res.note, disc?.note].filter(Boolean).join(" ")}</p>
        </div>
      )}
    </div>
  );
}
