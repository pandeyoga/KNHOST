/**
 * ExpenseBillLinesEditor (G6-C) — editor baris tagihan biaya yang dipakai BERSAMA form "Buat tagihan biaya" (Hutang,
 * `ExpenseBillModal`) dan "Buat tagihan biaya dari mutasi ini" (Rekonsiliasi Bank, `TagihanDariMutasiForm`): uraian +
 * akun beban + nilai per baris. Satu tempat supaya aturan baris (dan jenis baris aset, AT-2) tidak tersalin dua kali.
 * `testId` menjadi awalan id uji (`<testId>-line-…`).
 *
 * G6-C (AT-2) — `opsiAset` (dari isian form server: `kategori_aset`, `adp`, `adp_siap`, `lokasi`) menyalakan pilihan
 * JENIS baris: Beban · Aset tetap (kategori, nama aset, nomor seri, lokasi) · Aset dalam penyelesaian (ADP baru:
 * kategori + nama; atau ADP yang sudah ada). Akun baris aset diturunkan server (akun aset kategori / akun ADP).
 */
import { Plus, Trash2 } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";

export const BARIS_KOSONG = { jenis: "biaya", description: "", expense_account_code: "", amount: "", category: "",
  asset_name: "", serial_number: "", location_id: "", adp_id: "" };

export const JENIS_BARIS = [
  { value: "biaya", label: "Beban" },
  { value: "aset", label: "Aset tetap" },
  { value: "aset_dp", label: "Aset dalam penyelesaian" },
];

/** Kalimat penahan baris berjenis aset ("" = lolos); baris beban diperiksa `periksaBaris` (akun beban). */
export function salahBarisAset(l, i) {
  const j = l?.jenis || "biaya";
  if (j === "aset" && !l.category) return `Baris ${i + 1}: pilih kategori aset.`;
  if (j === "aset_dp" && !l.adp_id && !l.category) return `Baris ${i + 1}: pilih aset dalam penyelesaian atau kategori.`;
  return "";
}

function IsianAset({ l, i, setBaris, opsiAset, testId }) {
  const kategori = (opsiAset?.kategori_aset || []).map((k) => ({ value: k.name, label: k.name }));
  if (l.jenis === "aset") {
    return (
      <div className="grid grid-cols-1 gap-2 px-2.5 pb-2 sm:grid-cols-4" data-testid={`${testId}-line-aset-${i}`}>
        <KNSelect data-testid={`${testId}-line-kategori-${i}`} value={l.category} className="field" placeholder="Kategori aset"
          onValueChange={(v) => setBaris(i, "category", v || "")} options={[{ value: "", label: "— Kategori aset —" }, ...kategori]} />
        <input className="field" data-testid={`${testId}-line-nama-aset-${i}`} value={l.asset_name} placeholder="Nama aset"
          maxLength={120} onChange={(e) => setBaris(i, "asset_name", e.target.value)} />
        <input className="field" data-testid={`${testId}-line-seri-${i}`} value={l.serial_number} placeholder="Nomor seri"
          maxLength={60} onChange={(e) => setBaris(i, "serial_number", e.target.value)} />
        <KNSelect data-testid={`${testId}-line-lokasi-${i}`} value={l.location_id} className="field" placeholder="Lokasi"
          onValueChange={(v) => setBaris(i, "location_id", v || "")}
          options={[{ value: "", label: "— Lokasi —" }, ...(opsiAset?.lokasi || []).map((x) => ({ value: x.id, label: x.name }))]} />
      </div>
    );
  }
  if (!opsiAset?.adp_siap) {
    return (
      <p className="px-2.5 pb-2 text-fs-12 text-kn-warning-text" data-testid={`${testId}-line-adp-mati-${i}`}>
        Akun aset dalam penyelesaian belum ditetapkan di Pemetaan Akun PT ini — minta Finance memetakannya dulu.
      </p>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-2 px-2.5 pb-2 sm:grid-cols-3" data-testid={`${testId}-line-adp-${i}`}>
      <KNSelect data-testid={`${testId}-line-adp-pilih-${i}`} value={l.adp_id} className="field" placeholder="Aset dalam penyelesaian"
        onValueChange={(v) => setBaris(i, "adp_id", v || "")}
        options={[{ value: "", label: "— Baru —" }, ...(opsiAset?.adp || []).map((a) => ({ value: a.id, label: `${a.number} · ${a.name}` }))]} />
      {!l.adp_id && (
        <>
          <KNSelect data-testid={`${testId}-line-kategori-${i}`} value={l.category} className="field" placeholder="Kategori aset"
            onValueChange={(v) => setBaris(i, "category", v || "")} options={[{ value: "", label: "— Kategori aset —" }, ...kategori]} />
          <input className="field" data-testid={`${testId}-line-nama-aset-${i}`} value={l.asset_name} placeholder="Nama aset"
            maxLength={120} onChange={(e) => setBaris(i, "asset_name", e.target.value)} />
        </>
      )}
    </div>
  );
}

export default function ExpenseBillLinesEditor({ lines, onChange, akun = [], akunBawaan = "", testId = "expense-bill",
  opsiAset = null }) {
  const setBaris = (i, k, v) => onChange(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const berjenis = Boolean(opsiAset);
  // Di HP isiannya bertumpuk (nilai dan tombol hapus sebaris); empat kolom berdampingan di 390 px tidak bisa diisi.
  const kolom = berjenis ? "sm:grid-cols-[150px_1.3fr_1.1fr_130px_32px]" : "sm:grid-cols-[1.4fr_1.2fr_140px_32px]";
  const penuh = "col-span-2 sm:col-span-1";
  return (
    <div className="mt-3 rounded-md border border-kn-divider" data-testid={`${testId}-lines`}>
      <div className={`hidden sm:grid ${kolom} gap-2 border-b border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-12 font-bold text-kn-text-2`}>
        {berjenis && <span>Jenis</span>}
        <span>Uraian</span><span>Akun beban</span><span className="text-right">Nilai (Rp)</span><span />
      </div>
      {lines.map((l, i) => {
        const jenis = l.jenis || "biaya";
        return (
          <div key={i} className="border-b border-kn-divider last:border-0" data-testid={`${testId}-line-${i}`}>
            <div className={`grid grid-cols-[minmax(0,1fr)_auto] ${kolom} items-center gap-2 px-2.5 py-1.5`}>
              {berjenis && (
                <span className={penuh}>
                  <KNSelect data-testid={`${testId}-line-jenis-${i}`} value={jenis} className="field" aria-label="Jenis"
                    onValueChange={(v) => setBaris(i, "jenis", v || "biaya")} options={JENIS_BARIS} />
                </span>
              )}
              <input className={`field ${penuh}`} data-testid={`${testId}-line-desc-${i}`} value={l.description} aria-label="Uraian"
                onChange={(e) => setBaris(i, "description", e.target.value)} placeholder="mis. Sewa ruang November" />
              {jenis === "biaya" ? (
                <span className={`min-w-0 ${penuh}`}>
                  <KNSelect data-testid={`${testId}-line-akun-${i}`} value={l.expense_account_code} className="field" aria-label="Akun beban"
                    onValueChange={(v) => setBaris(i, "expense_account_code", v || "")} placeholder="Pilih akun"
                    options={[{ value: "", label: "— Pilih akun —" }, ...akun.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} />
                </span>
              ) : (
                <span className={`text-fs-12 text-kn-text-2 ${penuh}`} data-testid={`${testId}-line-akun-aset-${i}`}>
                  {jenis === "aset" ? "Akun aset kategori" : "Akun aset dalam penyelesaian"}
                </span>
              )}
              <MoneyInput className="field text-right tabular-nums" testId={`${testId}-line-amount-${i}`}
                value={l.amount} onChange={(v) => setBaris(i, "amount", v)} ribuan showPreview={false} />
              <button type="button" className="icon-button" aria-label={`Hapus baris ${i + 1}`} disabled={lines.length === 1}
                data-testid={`${testId}-line-remove-${i}`} onClick={() => onChange(lines.filter((_, j) => j !== i))}>
                <Trash2 size={13} />
              </button>
            </div>
            {berjenis && jenis !== "biaya" && (
              <IsianAset l={l} i={i} setBaris={setBaris} opsiAset={opsiAset} testId={testId} />
            )}
          </div>
        );
      })}
      <div className="px-2.5 py-1.5">
        <button type="button" className="link-button" data-testid={`${testId}-line-add`}
          onClick={() => onChange([...lines, { ...BARIS_KOSONG, expense_account_code: akunBawaan || "" }])}>
          <Plus size={12} /> Tambah baris
        </button>
      </div>
    </div>
  );
}
