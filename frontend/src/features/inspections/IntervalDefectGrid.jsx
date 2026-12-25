/** L05 LN-051 — form cacat per interval (bawaan 15 yard, 0–150, berlanjut bila roll lebih panjang). Satu baris = satu
 * kejadian. KF-T7 — jarak titik & jumlah minimum dari server (`/inspections/meta` → `policy.inspection_points`,
 * pengaturan `qc.inspection_interval_yard` / `qc.inspection_min_points`); 15 / 10 hanya cadangan bila belum dimuat. */
import { Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import { Angka, Isian } from "../purchasing/daftarBagian";
import KNSelect from "../../components/KNSelect";
import { rapikanKode } from "./kodeCacat";
import { formatQty } from "../../utils/formatters";

export const intervalCount = (len, iv = 15, minPoints = 10) =>
  Math.max(minPoints, Math.ceil((Number(len) || 0) / iv - 1e-9));

export default function IntervalDefectGrid({ length, setLength, rows, setRows, stockUnit, stockQty,
  intervalYard, minPoints }) {
  const IV = Number(intervalYard) > 0 ? Number(intervalYard) : 15;
  const MIN = Number(minPoints) > 0 ? Number(minPoints) : 10;
  const ivLabel = (i) => `${i * IV}–${(i + 1) * IV}`;
  const n = intervalCount(length, IV, MIN);
  const upd = (i, patch) => setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const byIv = rows.reduce((m, r) => { if (r.interval !== "" && Number(r.count) > 0) m[r.interval] = (m[r.interval] || 0) + Number(r.count); return m; }, {});
  return (
    <div className="grid gap-3" data-testid="ins-interval-grid">
      <div>
        <Isian label="Panjang yang diperiksa, yard" className="sm:w-64"><Angka penuh testId="ins-inspect-length" min="0" step="0.01" value={length} placeholder="Contoh: 124" onChange={(v) => {
          const m = intervalCount(v, IV, MIN);
          setLength(v);
          if (rows.some((r) => r.interval !== "" && r.interval >= m)) setRows(rows.map((r) => (r.interval !== "" && r.interval >= m ? { ...r, interval: "" } : r)));
        }} /></Isian>
        <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="ins-stock-unit-note">Posisi cacat dalam yard: {n} bagian × {IV} yard. Stok roll tetap {formatQty(stockQty)} {stockUnit || ""}.</p>
      </div>
      {Object.keys(byIv).length > 0 && (
        <p className="text-fs-12 text-kn-text-2" data-testid="ins-interval-summary">
          {Object.keys(byIv).sort((a, b) => a - b).map((k) => <span key={k} data-testid={`ins-interval-chip-${k}`} className="mr-3">Yard {ivLabel(Number(k))}: {byIv[k]} cacat</span>)}
        </p>
      )}
      {rows.map((r, i) => (
        <div key={`d${i}`} className="grid grid-cols-2 items-end gap-2 sm:grid-cols-[1.3fr_1fr_0.9fr_0.7fr_1.4fr_auto]" data-testid={`ins-defect-row-${i}`}>
          <Isian label="Yard ke"><KNSelect className="field" value={r.interval === "" || r.interval == null ? "" : String(r.interval)}
            onValueChange={(v) => upd(i, { interval: v === "" ? "" : Number(v) })} data-testid={`ins-defect-interval-${i}`}
            options={[{ value: "", label: "Pilih" }, ...Array.from({ length: n }, (_, k) => ({ value: String(k), label: ivLabel(k) }))]} /></Isian>
          <Isian label="Kode cacat"><input className="field" value={r.code} onChange={(e) => upd(i, { code: rapikanKode(e.target.value) })} data-testid={`ins-defect-code-${i}`} /></Isian>
          <Isian label="Poin"><KNSelect className="field" value={String(r.point_value ?? "")} onValueChange={(v) => upd(i, { point_value: Number(v) })}
            data-testid={`ins-defect-point-${i}`} options={[1, 2, 3, 4].map((p) => ({ value: String(p), label: `${p} poin` }))} /></Isian>
          <Isian label="Jumlah"><Angka penuh min="1" value={r.count} onChange={(v) => upd(i, { count: v })} testId={`ins-defect-count-${i}`} /></Isian>
          <Isian label="Keterangan"><input className="field" value={r.note} onChange={(e) => upd(i, { note: e.target.value })} data-testid={`ins-defect-note-${i}`} /></Isian>
          <IconButton icon={Trash2} label="Hapus cacat ini" testId={`ins-defect-remove-${i}`} onClick={() => setRows(rows.filter((_, k) => k !== i))} />
        </div>
      ))}
      <div><Button kecil testId="ins-defect-add" onClick={() => setRows([...rows, { interval: "", code: "", point_value: 1, count: 1, note: "" }])}>Tambah cacat</Button></div>
    </div>
  );
}
