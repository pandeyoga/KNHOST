/** Potongan kecil yang dipakai bersama layar daftar Pembelian (G7-L2). */
import { usePagedList } from "../../hooks/usePagedList";
import { formatDatesInText } from "../../utils/formatters";

/** Isian & angka di dalam tabel: satu gaya untuk teks keterangan di samping lencana. */
export const Samping = ({ children, perlu = false, testId }) => (children
  ? <span data-testid={testId} className={`ml-1.5 text-fs-12 ${perlu ? "text-kn-warning-text" : "text-kn-text-2"}`}>{children}</span> : null);

/** Isian angka di dalam baris tabel (`penuh` = selebar kolom form). Nilai dikirim apa adanya, dihitung layarnya. */
export const Angka = ({ value, onChange, label, testId, penuh = false, ...sisa }) => (
  <input type="number" inputMode="decimal" aria-label={label} data-testid={testId} value={value} {...sisa}
    className={`field text-right tabular-nums ${penuh ? "w-full" : "!h-7 !w-24 max-sm:!h-11"}`} onChange={(e) => onChange(e.target.value)} />
);

/** Satu isian berlabel di jendela. */
export const Isian = ({ label, children, className = "" }) => (
  <label className={`block min-w-0 ${className}`}><span className="field-label">{label}</span>{children}</label>
);

/** Satu bagian berjudul di jendela rincian; `kanan` = keterangan atau tombol kecil di ujung judulnya. */
export const Bagian = ({ judul, kanan, children, testId, className = "" }) => (
  <section data-testid={testId} className={className}>
    <div className="mb-1.5 flex items-center justify-between gap-3"><h4 className="text-fs-14 font-semibold">{judul}</h4>{kanan}</div>
    {children}
  </section>
);

/** Daftar "keterangan : nilai" di jendela rincian; dua kolom di komputer, satu di HP. Isi: [[label, nilai], …]. */
export function DaftarNilai({ isi, kolom = 2, testId }) {
  return (
    <dl data-testid={testId} className={`grid grid-cols-1 gap-x-8 text-fs-14 ${kolom === 1 ? "" : "sm:grid-cols-2"}`}>
      {isi.filter(Boolean).map(([label, nilai, tid]) => (
        <div key={label} className="flex min-w-0 justify-between gap-3 border-b border-kn-row py-2">
          <dt className="shrink-0 text-kn-text-2">{label}</dt>
          <dd className="min-w-0 break-words text-right font-semibold tabular-nums" data-testid={tid}>{nilai === 0 ? 0 : nilai || "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Tahap dokumen dalam satu baris; tahap sekarang tebal. `langkah` = [{ key, label }], `kini` = nomor urut tahap sekarang. */
export const Tahapan = ({ langkah, kini, testId, awalan }) => (
  <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-14 text-kn-text-2" data-testid={testId}>
    {langkah.map((s, i) => (
      <li key={s.key} data-testid={`${awalan}-${s.key}`} aria-current={i === kini ? "step" : undefined} className={i === kini ? "font-semibold text-kn-text" : ""}>
        {i > 0 && <span className="mr-2 font-normal text-kn-text-2" aria-hidden="true">›</span>}{s.label}
      </li>
    ))}
  </ol>
);

/** Riwayat dokumen: kejadian terbaru dulu. `isi` = [{ judul, catatan, oleh, kapan }]. */
export const RiwayatDaftar = ({ isi, testId }) => (
  <ol data-testid={testId} className="divide-y divide-kn-row text-fs-14">
    {isi.map((h, i) => (
      <li key={i} className="py-1.5">{formatDatesInText(h.judul)}{h.catatan ? <>: {formatDatesInText(h.catatan)}</> : ""}<span className="block text-fs-12 text-kn-text-2">{[h.oleh, h.kapan].filter(Boolean).join(", ")}</span></li>
    ))}
    {isi.length === 0 && <li className="py-1.5 text-kn-text-2">Belum ada riwayat.</li>}
  </ol>
);

/** Centang satu baris; daerah tekannya 44 px di HP. */
export function CentangBaris({ checked, onChange, label, testId }) {
  return (
    <label className="inline-flex cursor-pointer items-center justify-center max-sm:-my-2 max-sm:h-11 max-sm:w-8" onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" className="h-4 w-4 accent-kn-action" data-testid={testId} aria-label={label} checked={checked} onChange={onChange} />
    </label>
  );
}

/** Kaki tombol di dalam isi `DetailModal framed` (panel yang menyimpan aksinya sendiri): menempel di bawah, rupa kaki jendela. */
export const KakiPanel = ({ children, testId }) => (
  <div className="kn-modal-foot sticky -bottom-4 z-10 -mx-4 -mb-4 mt-4" data-testid={testId}><div className="kn-modal-actions">{children}</div></div>
);

/** Saring badan usaha untuk endpoint daftar ("all" = semua PT yang boleh dilihat). */
export const cakupan = (selectedEntity) => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {});

/**
 * Daftar berhalaman yang jawabannya membawa `by_status`: kartu angka, pilihan status, dan jumlah di tab memakai hitungan yang
 * sama dengan daftarnya (dihitung server untuk saringan & pencarian yang sama).
 */
export function useDaftarBerstatus(endpoint, { params = {}, status = "", search = "", pageSize = 20 } = {}) {
  const h = usePagedList(endpoint, { params: { ...params, ...(status ? { status } : {}) }, search, pageSize });
  const per = h.raw?.by_status || {};
  const jumlah = (v) => String(v).split(",").reduce((n, s) => n + Number(per[s] || 0), 0);
  return { ...h, per, jumlah };
}
