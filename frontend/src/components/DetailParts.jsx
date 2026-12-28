/** Kerangka halaman rincian seragam (gaya rincian Pesanan Khusus): kepala, kartu panel, sel angka, riwayat. */
import { useEffect, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { useAppNav } from "../context/AppNavContext";
import { AngkaSebaris, Kotak } from "./Kotak";

export const K = ({ children }) => <p className="text-fs-12 font-semibold text-kn-text-2">{children}</p>;

/** "Kembali ke Daftar Order Makloon" → "Daftar Order Makloon"; "Kembali ke daftar" → "Daftar". */
export const listLabelOf = (label) => {
  const t = String(label || "").replace(/^Kembali(\s+ke)?\s*/i, "").trim() || "daftar";
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/**
 * DetailBack — SATU tombol kembali rincian dokumen. Tanpa layar asal: "← {label}" ke daftar (seperti dulu, kelas
 * `className`). Sesudah melompat dari layar lain (PK-44, `useAppNav().origin`): satu baris "← Kembali ke {asal}"
 * (utama, `back-to-origin`) + tautan kecil "{Daftar …}" (`testId`), dan bilah asal di atas layar tidak dirender
 * (cek layar 16 Nov: dua "Kembali" bertumpuk).
 */
export function DetailBack({ onBack, label = "Kembali", testId, className = "back-button", iconSize = 14 }) {
  const { origin, goBack, registerDetailBack } = useAppNav();
  const active = Boolean(onBack && origin);
  useEffect(() => (active ? registerDetailBack() : undefined), [active, registerDetailBack]);
  if (!onBack) return null;
  if (!origin) {
    return (
      <button type="button" className={className} onClick={onBack} data-testid={testId}>
        <ArrowLeft size={iconSize} /> {label}
      </button>
    );
  }
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1" data-testid="detail-back-row">
      <button type="button" className="link-button" data-testid="back-to-origin" onClick={goBack}>
        <ArrowLeft size={14} aria-hidden="true" /> Kembali ke {origin.label || "layar sebelumnya"}
      </button>
      <span className="text-kn-text-2" aria-hidden="true">·</span>
      <button type="button" className="link-button text-fs-12 text-kn-text-2" data-testid={testId} onClick={onBack}>
        {listLabelOf(label)}
      </button>
    </div>
  );
}

/**
 * DetailHeader — kepala halaman DETAIL SEBARIS baku (object page): bilah "← Kembali ke daftar …" + judul + lencana +
 * aksi. FIX-8 (B1b UI-60, B4 §3.7) — pola tunggal untuk dokumen kerja bertahap (GRN, Perbaikan, Retur, Makloon);
 * `dangerActions` (batalkan/tolak) dirender TERPISAH di ujung kanan bergaris pemisah, tidak bersebelahan dengan aksi
 * utama atau "Tanya KN".
 */
export function DetailHeader({ onBack, backLabel = "Kembali", backTestId, icon: Icon, iconClass = "text-kn-action",
  title, titleTestId, badges, subtitle, actions, dangerActions }) {
  return (
    <>
      <DetailBack onBack={onBack} label={backLabel} testId={backTestId} />
      <div className="detail-header">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="detail-title flex items-center gap-2" data-testid={titleTestId}>
              {Icon && <Icon size={18} className={iconClass} />} {title}
            </h2>
            {badges}
          </div>
          {subtitle && <p className="detail-subtitle">{subtitle}</p>}
        </div>
        {(actions || dangerActions) && (
          <div className="detail-actions">
            {actions}
            {dangerActions && <span className="kn-detail-danger" data-testid="detail-danger-actions">{dangerActions}</span>}
          </div>
        )}
      </div>
    </>
  );
}

/**
 * KepalaKartu — kepala rincian sebagai SATU kartu (T-12, U12): gambar, nama, kode, angka pokok, tombol, dan tab isinya menempel di kakinya.
 * Tidak ada yang melayang di latar. Bentuknya mengikuti lebar kartunya sendiri (`.kn-kepala` di styles/components.css): satu baris di
 * komputer, dua baris bila sempit, bertumpuk di HP.
 *
 *   <KepalaKartu gambar={…} onBack={…} backLabel="Semua produk" title="CERUTY" badges={<StatusBadge …/>} kode="CT-WV26000004-L-GST"
 *     ket="Tenun · Kain jadi" angka={[{ nama: "Varian", nilai: "29", ket: "29 ada stok" }]} aksi={<Button …/>} tabs={<PageTabs className="kn-tab-kepala" …/>} />
 */
/** Nama di kepala rincian: paling banyak dua baris, supaya tombol dan angkanya tidak terdorong; selebihnya terbaca saat ditekan. */
function JudulKepala({ title, testId }) {
  const ref = useRef(null);
  const [utuh, setUtuh] = useState(false), [terpotong, setTerpotong] = useState(false);
  useEffect(() => { setUtuh(false); }, [title]);
  useEffect(() => {
    const el = ref.current;
    if (!el || utuh) return undefined;
    const ukur = () => setTerpotong(el.scrollHeight > el.clientHeight + 2);
    ukur();
    if (typeof ResizeObserver !== "function") return undefined;
    const pantau = new ResizeObserver(ukur); pantau.observe(el);
    return () => pantau.disconnect();
  }, [title, utuh]);
  return (
    <>
      <h2 ref={ref} className={`detail-title min-w-0 break-words ${utuh ? "" : "line-clamp-2"}`} title={terpotong && !utuh && typeof title === "string" ? title : undefined} data-testid={testId}>{title}</h2>
      {(terpotong || utuh) && <button type="button" className="link-button -my-0.5" aria-expanded={utuh} data-testid={testId ? `${testId}-utuh` : undefined} onClick={() => setUtuh((x) => !x)}>{utuh ? "Ringkas" : "Nama lengkap"}</button>}
    </>
  );
}

export function KepalaKartu({ gambar, onBack, backLabel, backTestId, title, titleTestId, badges, kode, kodeTestId, ket, ketTestId, angka = [], angkaTestId, aksi, tabs, testId }) {
  return (
    <section className="section-card kn-kepala-rincian" data-testid={testId}>
      <div className="kn-kepala">
        {gambar}
        <div className="kn-kepala-nama">
          {onBack && <DetailBack onBack={onBack} label={backLabel} testId={backTestId} className="link-button -ml-1" />}
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <JudulKepala title={title} testId={titleTestId} />
            {badges}
          </div>
          {(kode || ket) && (
            <p className="flex flex-wrap items-baseline gap-x-2.5 text-fs-13 text-kn-text-2">
              {kode && <code className="break-all font-mono text-fs-12 text-kn-neutral" data-testid={kodeTestId}>{kode}</code>}
              {ket && <span data-testid={ketTestId}>{ket}</span>}
            </p>
          )}
        </div>
        {angka.filter(Boolean).length > 0 && <AngkaSebaris items={angka} testId={angkaTestId} />}
        {aksi && <div className="kn-kepala-aksi">{aksi}</div>}
      </div>
      {tabs}
    </section>
  );
}

/** Panel rincian = `Kotak` (satu bentuk kotak berjudul di seluruh layar). `tepi` = isi menempel tepi (daftar, tabel). */
export function Panel({ icon, title, right, children, testId, className = "", tepi = false }) {
  return <Kotak ikon={icon} judul={title} kanan={right || null} testId={testId} className={className} tepi={tepi}>{children}</Kotak>;
}

export function Cell({ label, children, testId, sub, tone }) {
  return (
    <div className="rounded-lg border border-kn-divider bg-white p-2" data-testid={testId}>
      <K>{label}</K>
      <div className="mt-0.5 text-fs-12 font-semibold tabular-nums" style={tone ? { color: tone } : undefined}>{children}</div>
      {sub && <p className="text-fs-12 text-kn-text-2">{sub}</p>}
    </div>
  );
}

export function Timeline({ items, testId, empty = "Belum ada aktivitas." }) {
  if (!items?.length) return <p className="text-fs-12 italic text-kn-text-2" data-testid={testId}>{empty}</p>;
  return (
    <ol className="grid gap-1.5" data-testid={testId}>
      {items.map((it, i) => {
        const Icon = it.icon;
        return (
          <li key={i} className="flex items-start gap-2 text-fs-12">
            {Icon ? <Icon size={13} className="mt-0.5 shrink-0 text-kn-text-2" /> : <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-kn-action" />}
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{it.title}{it.note && <span className="font-normal text-kn-neutral"> — {it.note}</span>}</p>
              {it.meta && <p className="text-fs-12 text-kn-text-2">{it.meta}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
