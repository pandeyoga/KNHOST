/**
 * TagihanDariMutasiForm (G6-C, RB-2) — isian "Buat tagihan biaya dari mutasi ini" di pop-up Catat dari mutasi.
 *
 * Tagihan biaya dibuat dari baris mutasi keluar lalu DIBAYAR dari mutasi yang sama dalam satu aksi (server:
 * `bank_line_booking_service._catat_tagihan_biaya`). Aturan isian sama dengan form Hutang (`ExpenseBillModal`): pemasok
 * non-produk, baris uraian + akun beban + nilai, PPN masukan opsional (≤ batas tarif PT). Totalnya WAJIB sama dengan
 * nominal mutasi (tagihan dibayar penuh dari mutasi ini) dan tanggal tagihan tidak sesudah tanggal mutasi. Di atas batas
 * orang kedua (`kontrol.tagihan_biaya`) tagihan diajukan dan dibayar dari mutasi ini sesudah disetujui orang lain.
 * Pilihan & isian dari `GET …/catat-pilihan` (jenis `tagihan_biaya_baru`: `pemasok`, `akun_beban`, `kontrol`, tarif PPN).
 */
import KNSelect from "../../../components/KNSelect";
import { formatCurrency } from "../../../utils/formatters";
import ExpenseBillLinesEditor, { BARIS_KOSONG } from "../../purchasing/ExpenseBillLinesEditor";
import { barisKirim, catatanBatas, hitungTagihan, periksaBaris } from "../../purchasing/ExpenseBillModal";
import KNDatePicker from "../../../components/KNDatePicker";
import MoneyInput from "../../../components/MoneyInput";
import { teksBaku } from "../../../utils/decimalInput";

const sen = (v) => Math.round((Number(v) || 0) * 100);

/** Isian awal: satu baris senilai nominal mutasi, tanggal tagihan = tanggal mutasi. */
export const tagihanAwal = (line) => ({ vendor_id: "", supplier_invoice_no: "", bill_date: line?.stmt_date || "",
  tax_mode: "non_ppn", ppn_amount: "", lines: [{ ...BARIS_KOSONG, amount: line?.amount ? teksBaku(line.amount) : "" }] });

/** "" = isian siap dikirim; selain itu kalimat yang menahan tombol. */
export function cekTagihan(t, line, ppnRate) {
  if (!t?.vendor_id) return "Pilih pemasok non-produk.";
  const jumlah = hitungTagihan(t.lines, t.tax_mode, t.ppn_amount, ppnRate);
  const salah = periksaBaris(t.lines, t.tax_mode, jumlah);
  if (salah) return salah;
  if (line?.stmt_date && t.bill_date && t.bill_date > line.stmt_date) {
    return "Tanggal tagihan tidak boleh sesudah tanggal mutasi.";
  }
  if (sen(jumlah.total) !== sen(line?.amount)) {
    return `Total tagihan ${formatCurrency(jumlah.total)} harus sama dengan nominal mutasi ${formatCurrency(line?.amount)}.`;
  }
  return "";
}

/** Isian `tagihan` untuk `POST …/catat` (PPN = nominal faktur; tanpa PPN → 0). */
export function kirimTagihan(t, ppnRate) {
  const jumlah = hitungTagihan(t.lines, t.tax_mode, t.ppn_amount, ppnRate);
  return { vendor_id: t.vendor_id, supplier_invoice_no: String(t.supplier_invoice_no || "").trim(),
    bill_date: t.bill_date, tax_mode: t.tax_mode, ppn_amount: t.tax_mode === "ppn" ? jumlah.ppn : 0,
    lines: barisKirim(t.lines) };
}

/** Tagihan senilai `nominal` diajukan ke orang kedua? (`kontrol` = `{min_orang, batas_nominal}` PT mutasi). */
export function perluOrangKedua(kontrol, nominal) {
  if (!kontrol) return false;
  if (String(kontrol.min_orang) === "2") return true;
  const batas = Number(kontrol.batas_nominal) || 0;
  return batas > 0 && Number(nominal) > batas;
}

export default function TagihanDariMutasiForm({ pilih, line, value, onChange }) {
  const pemasok = Array.isArray(pilih?.pemasok) ? pilih.pemasok : [];
  const akun = Array.isArray(pilih?.akun_beban) ? pilih.akun_beban : [];
  const tarif = pilih?.ppn_efektif ?? pilih?.ppn_rate;
  const jumlah = hitungTagihan(value.lines, value.tax_mode, value.ppn_amount, tarif);
  const vendor = pemasok.find((p) => p.id === value.vendor_id);
  const set = (p) => onChange({ ...value, ...p });
  function pilihPemasok(id) {
    const p = pemasok.find((x) => x.id === id);
    const akunBawaan = p?.default_expense_account_code || "";
    set({ vendor_id: id || "", lines: value.lines.map((l) => (l.expense_account_code || !akunBawaan ? l
      : { ...l, expense_account_code: akunBawaan })) });
  }
  const selisih = sen(jumlah.total) - sen(line?.amount);
  const batas = catatanBatas(pilih?.kontrol);
  return (
    <div className="grid grid-cols-1 gap-3" data-testid="recon-tb-form">
      {batas && <p className="text-fs-12 text-kn-text-2" data-testid="recon-tb-batas">{batas}</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="field-label">Pemasok non-produk <span className="req">*</span></label>
          <KNSelect data-testid="recon-tb-vendor" value={value.vendor_id} className="field" searchable
            onValueChange={pilihPemasok} placeholder="Pilih pemasok"
            options={[{ value: "", label: "— Pilih pemasok —" },
              ...pemasok.map((p) => ({ value: p.id, label: p.code ? `${p.code} · ${p.name}` : p.name }))]} />
        </div>
        <div>
          <label className="field-label" htmlFor="recon-tb-invoice">No. faktur pemasok</label>
          <input id="recon-tb-invoice" className="field" data-testid="recon-tb-invoice" maxLength={80}
            value={value.supplier_invoice_no} onChange={(e) => set({ supplier_invoice_no: e.target.value })} />
        </div>
        <div>
          <label className="field-label" htmlFor="recon-tb-date">Tanggal tagihan</label>
          <KNDatePicker className="mt-1" data-testid="recon-tb-date" value={value.bill_date} max={line?.stmt_date || undefined} onChange={(v) => set({ bill_date: v })} />
        </div>
        <div>
          <label className="field-label">Pajak</label>
          <KNSelect data-testid="recon-tb-tax" value={value.tax_mode} className="field"
            onValueChange={(v) => set({ tax_mode: v || "non_ppn",
              ppn_amount: v === "ppn" && !value.ppn_amount ? teksBaku(jumlah.batasPpn || "") : value.ppn_amount })}
            options={[{ value: "non_ppn", label: "Tanpa PPN" }, { value: "ppn", label: "Dengan PPN masukan" }]} />
        </div>
        {value.tax_mode === "ppn" && (
          <div>
            <label className="field-label" htmlFor="recon-tb-ppn">PPN sesuai faktur (paling banyak {formatCurrency(jumlah.batasPpn)})</label>
            <MoneyInput id="recon-tb-ppn" className="field text-right tabular-nums" testId="recon-tb-ppn"
              value={value.ppn_amount} onChange={(v) => set({ ppn_amount: v })} />
          </div>
        )}
      </div>
      <ExpenseBillLinesEditor lines={value.lines} onChange={(lines) => set({ lines })} akun={akun}
        akunBawaan={vendor?.default_expense_account_code || ""} testId="recon-tb" opsiAset={pilih} />
      <div className="rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-12" data-testid="recon-tb-totals">
        <p className="flex justify-between"><span>Total tagihan</span><b className="tabular-nums" data-testid="recon-tb-total">{formatCurrency(jumlah.total)}</b></p>
        <p className="flex justify-between"><span>Nominal mutasi</span><b className="tabular-nums">{formatCurrency(line?.amount)}</b></p>
        {selisih !== 0 && (
          <p className="text-kn-warning-text" data-testid="recon-tb-selisih">
            Selisih {formatCurrency(Math.abs(selisih) / 100)} — total tagihan harus sama dengan nominal mutasi.
          </p>
        )}
      </div>
    </div>
  );
}
