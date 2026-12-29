/**
 * PiutangKurangKas — PP-41 (PG-550) · kekurangan kas yang ditanggung karyawan: sisa, pembayarannya, dan tombol menerimanya.
 *
 * Terima = satu kas masuk yang melunasi piutang karyawan dari opname ini (`POST /cash-counts/{id}/pelunasan`, izin `cash.approve`). Salah catat →
 * Batalkan pelunasan per baris. Opname tanpa piutang karyawan tidak menampilkan apa-apa.
 */
import { useState } from "react";
import { HandCoins } from "lucide-react";
import { API } from "../../../services/apiClient";
import BatalkanUang from "../../../components/BatalkanUang";
import Button from "../../../components/Button";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../../components/CashAccountField";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import MoneyInput from "../../../components/MoneyInput";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { teksBaku } from "../../../utils/decimalInput";
import { formatCurrency, formatDate, todayWib } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";

export default function PiutangKurangKas({ d, bolehTerima, onSesudah }) {
  const [buka, setBuka] = useState(false);
  const [nominal, setNominal] = useState("");
  const [rekening, setRekening] = useState("");
  const [keadaan, setKeadaan] = useState("memuat");
  const [tanggal, setTanggal] = useState(todayWib());
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const intent = useIntentKey("opk-lunas");
  const bayar = (d?.pelunasan || []).filter((p) => !p.voided);
  const sisa = Number(d?.sisa_piutang) || 0;
  if (d?.perlakuan !== "piutang_karyawan" || d.status !== "disetujui") return null;

  async function terima() {
    const isi = { amount: Number(nominal) || 0, account_id: rekening, txn_date: tanggal };
    setSibuk(true); setGalat("");
    try {
      const r = await intent.send({ id: d.id, ...isi }, (k) => moneyPost(`${API}/cash-counts/${d.id}/pelunasan`, isi, k));
      setBuka(false);
      onSesudah?.(`${formatCurrency(isi.amount)} dari ${d.karyawan_nama || "karyawan"} diterima. Sisa ${formatCurrency(r.data?.sisa_piutang)}.`);
    } catch (e) { setGalat(apiErrorText(e, "Pembayarannya belum tercatat. Coba lagi.")); } finally { setSibuk(false); }
  }

  return (
    <section className="mt-3 border-t border-kn-divider pt-3" data-testid={`opk-piutang-${d.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-fs-14">
        <p>{sisa > 0 ? <>{d.karyawan_nama || "Karyawan"} masih harus membayar <b className="tabular-nums" data-testid="opk-sisa-piutang">{formatCurrency(sisa)}</b></>
          : <>Kekurangan kas ini sudah dibayar {d.karyawan_nama || "karyawan"}.</>}</p>
        {sisa > 0 && bolehTerima && (
          <Button kecil icon={HandCoins} testId="opk-terima-piutang" onClick={() => { setNominal(teksBaku(sisa)); setGalat(""); setBuka(true); }}>Terima pembayaran</Button>)}
      </div>
      {bayar.length > 0 && (
        <ul className="mt-2 grid gap-1.5 text-fs-13">
          {bayar.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2" data-testid={`opk-pelunasan-${p.id}`}>
              <span>{formatDate(p.txn_date)} · <b className="tabular-nums">{formatCurrency(p.amount)}</b> · {p.cash_txn_number}</span>
              <BatalkanUang jenis="pelunasan_kurang_kas" docId={d.id} butir={p.id} label="Batalkan pelunasan" onDone={() => onSesudah?.("Pelunasannya dibatalkan. Piutangnya terbuka lagi.")} />
            </li>))}
        </ul>)}
      {buka && (
        <FormModal open onClose={() => setBuka(false)} size="sm" icon={HandCoins} title={`Terima dari ${d.karyawan_nama || "karyawan"}`} subtitle={`Kurang kas opname ${d.number || ""}, sisa ${formatCurrency(sisa)}`}
          testId="opk-terima-form" submitTestId="opk-terima-simpan" submitLabel="Terima" onSubmit={terima} busy={sibuk} error={galat} submitDisabled={cashAccountBlocked(keadaan, rekening)}>
          <div className="grid gap-3">
            <label className="grid gap-1 text-fs-13 font-semibold">Nominal
              <MoneyInput testId="opk-terima-nominal" className="field" value={nominal} onChange={setNominal} /></label>
            <CashAccountField entityId={d.entity_id} value={rekening} onChange={setRekening} onState={setKeadaan} label="Masuk ke rekening" testId="opk-terima-rekening" />
            <label className="grid gap-1 text-fs-13 font-semibold">Tanggal
              <KNDatePicker data-testid="opk-terima-tanggal" value={tanggal} onChange={setTanggal} clearable={false} /></label>
            {cashAccountBlocked(keadaan, rekening) && keadaan !== "kosong" && <p className="text-fs-13 text-kn-text-2" data-testid="opk-terima-kenapa">{cashAccountBlockReason(keadaan)}</p>}
          </div>
        </FormModal>)}
    </section>
  );
}
