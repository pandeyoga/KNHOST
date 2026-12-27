/**
 * L05 LN-050-T01 — permintaan QC sebelum kirim: tanpa QC, seluruh roll, atau contoh. Dipakai checkout (komputer dan HP) dan jendela
 * Minta QC di rincian pesanan. Barangnya menunggu hasil petugas QC; aturannya di `backend/services/qc_pesanan.py`.
 */
import DecimalInput from "./DecimalInput";

const PILIHAN = [
  { key: "none", label: "Tanpa QC", rinci: "Barang langsung disiapkan dan dikirim." },
  { key: "full", label: "Seluruh roll", rinci: "Semua roll pesanan ini diperiksa. Roll yang tidak lolos diganti sebelum dikirim." },
  { key: "sampling", label: "Contoh", rinci: "Sebagian roll saja, paling sedikit satu per gudang. Bila ada yang tidak lolos, semua roll ikut diperiksa." },
];

export default function QcRequestPicker({ value, onChange, judul = "QC sebelum kirim", tanpaNone = false, polos = false }) {
  const v = value || { mode: "none", pct: 10 };
  const pilihan = tanpaNone ? PILIHAN.filter((p) => p.key !== "none") : PILIHAN;
  const kini = PILIHAN.find((p) => p.key === v.mode) || PILIHAN[0];
  return (
    <div className={`grid gap-2 ${polos ? "" : "rounded-lg border border-kn-divider bg-white p-3"}`} data-testid="checkout-qc-request" role="group" aria-label={judul}>
      {judul && <p className="text-fs-13 font-semibold text-kn-text">{judul}</p>}
      <div className="flex flex-wrap items-center gap-1.5">
        {pilihan.map((p) => (
          <button key={p.key} type="button" data-testid={`checkout-qc-${p.key}`} aria-pressed={v.mode === p.key} onClick={() => onChange({ ...v, mode: p.key })}
            className={`min-h-8 rounded-md border px-3 py-1 text-fs-13 font-semibold ${v.mode === p.key ? "border-kn-action bg-kn-action text-white" : "border-kn-border bg-white text-kn-text"}`}>{p.label}</button>
        ))}
        {v.mode === "sampling" && (
          <label className="flex items-center gap-1.5 text-fs-13 text-kn-text">
            <DecimalInput min="1" max="100" className="field !w-20" value={v.pct} onChange={(pct) => onChange({ ...v, pct })} data-testid="checkout-qc-pct" aria-label="Besar contoh dalam persen" />% dari roll
          </label>
        )}
      </div>
      <p className="text-fs-12 text-kn-text-2" data-testid="checkout-qc-note">{kini.rinci}{v.mode !== "none" && " Barang menunggu hasilnya."}</p>
    </div>
  );
}

export const qcPayload = (v) => ({ qc_request: v?.mode || "none", qc_sample_pct: Math.min(100, Math.max(1, Number(v?.pct) || 10)) });
