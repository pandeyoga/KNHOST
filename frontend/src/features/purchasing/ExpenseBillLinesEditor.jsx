/**
 * ExpenseBillLinesEditor (G6-C) — editor baris tagihan biaya yang dipakai BERSAMA form "Buat tagihan biaya" (Hutang,
 * `ExpenseBillModal`) dan "Buat tagihan biaya dari mutasi ini" (Rekonsiliasi Bank, `TagihanDariMutasiForm`): uraian +
 * akun beban + nilai per baris. Satu tempat supaya aturan baris (dan jenis baris aset, AT-2) tidak tersalin dua kali.
 * `testId` menjadi awalan id uji (`<testId>-line-…`).
 */
import { Plus, Trash2 } from "lucide-react";
import KNSelect from "../../components/KNSelect";

export const BARIS_KOSONG = { description: "", expense_account_code: "", amount: "" };

export default function ExpenseBillLinesEditor({ lines, onChange, akun = [], akunBawaan = "", testId = "expense-bill" }) {
  const setBaris = (i, k, v) => onChange(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  return (
    <div className="mt-3 rounded-md border border-kn-divider" data-testid={`${testId}-lines`}>
      <div className="grid grid-cols-[1.4fr_1.2fr_140px_32px] gap-2 border-b border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-11 font-bold uppercase text-kn-text-2">
        <span>Uraian</span><span>Akun beban</span><span className="text-right">Nilai (Rp)</span><span />
      </div>
      {lines.map((l, i) => (
        <div key={i} className="grid grid-cols-[1.4fr_1.2fr_140px_32px] items-center gap-2 px-2.5 py-1.5" data-testid={`${testId}-line-${i}`}>
          <input className="field" data-testid={`${testId}-line-desc-${i}`} value={l.description}
            onChange={(e) => setBaris(i, "description", e.target.value)} placeholder="mis. Sewa ruang November" />
          <KNSelect data-testid={`${testId}-line-akun-${i}`} value={l.expense_account_code} className="field"
            onValueChange={(v) => setBaris(i, "expense_account_code", v || "")} placeholder="Pilih akun"
            options={[{ value: "", label: "— Pilih akun —" }, ...akun.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} />
          <input className="field text-right tabular-nums" inputMode="decimal" data-testid={`${testId}-line-amount-${i}`}
            value={l.amount} onChange={(e) => setBaris(i, "amount", e.target.value)} />
          <button type="button" className="icon-button" aria-label={`Hapus baris ${i + 1}`} disabled={lines.length === 1}
            data-testid={`${testId}-line-remove-${i}`} onClick={() => onChange(lines.filter((_, j) => j !== i))}>
            <Trash2 size={13} />
          </button>
        </div>
      ))}
      <div className="px-2.5 py-1.5">
        <button type="button" className="link-button" data-testid={`${testId}-line-add`}
          onClick={() => onChange([...lines, { ...BARIS_KOSONG, expense_account_code: akunBawaan || "" }])}>
          <Plus size={12} /> Tambah baris
        </button>
      </div>
    </div>
  );
}
