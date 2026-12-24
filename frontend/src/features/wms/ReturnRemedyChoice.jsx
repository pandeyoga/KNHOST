/**
 * FIX-6 (keputusan pemilik 10 Nov 2026, D2) — TOLAK QC + RETUR KE SUPPLIER: penyelesaian dipilih PER KASUS.
 * Wajib dipilih & beralasan (K-14, ≥ 5 huruf; ditegakkan juga di server) setiap kali disposisi roll ditolak =
 * "retur ke supplier". Dipakai antrean karantina (QCInspection) dan tutup SPK penerimaan (InspectionDetailPanel).
 */
export const REMEDY_OPTIONS = [
  { value: "replace", label: "Ganti barang",
    hint: "PO dibuka lagi untuk menerima penggantinya. Tagihan pemasok tetap." },
  { value: "bill_cut", label: "Potong tagihan",
    hint: "PO ditutup dengan jumlah kurang. Tagihan pemasok dikurangi lewat nota debit." },
];

const letters = (t) => (String(t || "").match(/\p{L}/gu) || []).length;

/** Kalimat galat (kosong = sah). */
export function remedyProblem(remedy, reason) {
  if (!REMEDY_OPTIONS.some((o) => o.value === remedy)) return "Pilih penyelesaian dengan pemasok: Ganti barang atau Potong tagihan.";
  if (letters(reason) < 5) return "Alasan memilih penyelesaiannya wajib diisi, minimal 5 huruf.";
  return "";
}

export default function ReturnRemedyChoice({ value, reason, onChange, onReason, testId = "return-remedy" }) {
  return (
    <div className="grid gap-2" data-testid={testId}>
      <span className="field-label">Penyelesaian dengan pemasok *</span>
      <div className="grid gap-2" role="radiogroup" aria-label="Penyelesaian dengan pemasok">
        {REMEDY_OPTIONS.map((o) => (
          <label key={o.value} className="flex cursor-pointer items-start gap-2 text-fs-14">
            <input type="radio" name={`${testId}-choice`} value={o.value} checked={value === o.value}
              onChange={() => onChange(o.value)} data-testid={`${testId}-${o.value}`} className="mt-1 h-4 w-4 accent-kn-action" />
            <span><b>{o.label}</b><span className="block text-fs-12 text-kn-text-2">{o.hint}</span></span>
          </label>
        ))}
      </div>
      <input data-testid={`${testId}-reason`} className="field" value={reason || ""} aria-label="Alasan memilih penyelesaian"
        placeholder="Alasan memilih, minimal 5 huruf" onChange={(e) => onReason(e.target.value)} />
    </div>
  );
}
