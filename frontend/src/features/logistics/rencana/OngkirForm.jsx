/** OngkirForm (G4-A) — catat ongkir yang benar-benar dibayar untuk satu perjalanan/pengiriman, dibagi ke tiap kirimannya. */
import { useState } from "react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, todayWib } from "../../../utils/formatters";
import { LANGSUNG, PENANGGUNG } from "../../../utils/rencanaKirim";
import { useSaatBuka } from "../../../hooks/useSaatBuka";
import { catatOngkir, rancangOngkir } from "./rencanaApi";

/** Bagi total sebanding jumlah barang, bulat rupiah; sisanya ke kiriman terbesar. Cara yang sama dengan server. Yang dibayar pelanggan langsung ke
 *  kurirnya tidak mendapat bagian. */
export function bagiOngkir(total, semuaBaris) {
  const baris = semuaBaris.filter((r) => r.ditanggung !== LANGSUNG);
  if (baris.length < semuaBaris.length) { const n = bagiOngkir(total, baris); return semuaBaris.map((r) => (r.ditanggung === LANGSUNG ? 0 : n[baris.indexOf(r)])); }
  const semua = baris.reduce((a, r) => a + Number(r.qty || 0), 0);
  const bobot = baris.map((r) => (semua > 0 ? Number(r.qty || 0) / semua : 1 / baris.length));
  const out = bobot.map((b) => Math.floor(total * b + 1e-9));
  const besar = bobot.indexOf(Math.max(...bobot));
  if (besar >= 0) out[besar] = Math.round((out[besar] + total - out.reduce((a, x) => a + x, 0)) * 100) / 100;
  return out;
}

export default function OngkirForm({ sumber, onClose, onSaved }) {
  const [r, setR] = useState(null);
  const [amount, setAmount] = useState("");
  const [baris, setBaris] = useState([]);
  const [tangan, setTangan] = useState(false);
  const [f, setF] = useState({ tanggal: todayWib(), nomor_tagihan: "", catatan: "" });
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  useSaatBuka(`${sumber.jenis}:${sumber.id}`, () => {
    let hidup = true;
    rancangOngkir(sumber).then((x) => { if (hidup) { setR(x); setAmount(x.amount || ""); setBaris(x.baris); } })
      .catch((e) => { if (hidup) setGalat(apiErrorText(e, "Kiriman perjalanan ini belum bisa dimuat.")); });
    return () => { hidup = false; };
  });
  const isi = (k) => (v) => setF((s) => ({ ...s, [k]: v?.target ? v.target.value : v }));
  const total = Number(amount) || 0;
  const ubahTotal = (v) => {
    setAmount(v);
    if (!tangan) { const n = bagiOngkir(Number(v) || 0, baris); setBaris((b) => b.map((x, i) => ({ ...x, amount: n[i] }))); }
  };
  const ubah = (id, k, v) => {
    if (k === "amount") setTangan(true);
    setBaris((b) => {
      const baru = b.map((x) => (x.id === id ? { ...x, [k]: v, ...(v === LANGSUNG ? { amount: 0 } : {}) } : x));
      if (k !== "ditanggung" || tangan) return baru;
      const n = bagiOngkir(total, baru);      // yang ikut membayar berubah: dibagi lagi
      return baru.map((x, i) => ({ ...x, amount: n[i] }));
    });
  };
  const langsung = baris.length > 0 && baris.every((x) => x.ditanggung === LANGSUNG);
  const selisih = Math.round((total - baris.reduce((a, x) => a + (Number(x.amount) || 0), 0)) * 100) / 100;
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const rows = await catatOngkir({ jenis: sumber.jenis, sumber_id: sumber.id, amount: total, ...f,
        bagi: baris.map((x) => ({ id: x.id, amount: Number(x.amount) || 0, ditanggung: x.ditanggung })) });
      notifySuccess(`Ongkir ${r.sumber.number} tercatat.`); onSaved(rows);
    } catch (e) { setGalat(apiErrorText(e, "Ongkir belum tersimpan.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`Ongkir ${r?.sumber.number || sumber.number || ""}`.trim()} subtitle={r?.sumber.pengangkut} testId="ongkir-form" busy={sibuk} error={galat}
      onSubmit={simpan} submitLabel="Simpan ongkir" submitDisabled={!r || total <= 0 || selisih !== 0 || langsung}>
      <div className="grid gap-3 sm:grid-cols-2">
        {r?.tercatat?.length > 0 && <p className="text-fs-13 text-kn-warning-text sm:col-span-2" role="status" data-testid="ongkir-tercatat">
          Ongkirnya sudah dicatat {r.tercatat.map((x) => formatCurrency(x.amount)).join(" dan ")}. Bila salah, batalkan dulu catatan itu di daftar ongkir.</p>}
        {langsung && <p className="notice-bar warning sm:col-span-2" role="status" data-testid="ongkir-langsung"><span>Ongkirnya dibayar pelanggan langsung ke ekspedisi, jadi tidak ada yang dicatat. Bila ternyata kita yang membayar, ganti penanggungnya di bawah.</span></p>}
        <label className="block"><span className="field-label">Ongkir yang dibayar *</span><MoneyInput value={amount} onChange={ubahTotal} testId="ongkir-total" /></label>
        <label className="block"><span className="field-label">Tanggal</span><KNDatePicker value={f.tanggal} onChange={isi("tanggal")} clearable={false} data-testid="ongkir-tanggal" /></label>
        <label className="block sm:col-span-2"><span className="field-label">Nomor tagihan ekspedisi</span><input className="field" value={f.nomor_tagihan} maxLength={60} onChange={isi("nomor_tagihan")} data-testid="ongkir-nomor" /></label>
        {baris.length > 0 && (
          <fieldset className="grid gap-3 border-t border-kn-divider pt-3 sm:col-span-2">
            <legend className="field-label">Untuk kiriman</legend>
            {baris.map((x) => (
              <div key={x.id} className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_150px_230px] sm:items-end" data-testid={`ongkir-baris-${x.order_number}`}>
                <p className="min-w-0 text-fs-13 text-kn-text"><b>{x.customer_name}</b><br /><span className="text-fs-12 text-kn-text-2">{[x.order_number, x.shipment_nos.join(", ")].join(" · ")}</span></p>
                <MoneyInput value={x.ditanggung === LANGSUNG ? 0 : x.amount} disabled={x.ditanggung === LANGSUNG} onChange={(v) => ubah(x.id, "amount", v)} aria-label={`Ongkir ${x.customer_name}`} testId={`ongkir-bagian-${x.order_number}`} />
                <KNSelect className="field" value={x.ditanggung} onValueChange={(v) => ubah(x.id, "ditanggung", v)} options={PENANGGUNG} aria-label={`Penanggung ongkir ${x.customer_name}`} data-testid={`ongkir-penanggung-${x.order_number}`} />
              </div>))}
            {selisih !== 0 && total > 0 && <p className="text-fs-13 text-kn-warning-text" role="status" data-testid="ongkir-selisih">{selisih > 0 ? `${formatCurrency(selisih)} belum dibagi.` : `Pembagiannya lebih ${formatCurrency(-selisih)}.`}</p>}
          </fieldset>)}
        <label className="block sm:col-span-2"><span className="field-label">Catatan</span><input className="field" value={f.catatan} maxLength={300} onChange={isi("catatan")} /></label>
      </div>
    </FormModal>
  );
}
