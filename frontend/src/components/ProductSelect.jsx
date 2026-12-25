/**
 * ProductSelect (M1 — Master-Inline) — pemilih produk (searchable), filter stage opsional.
 * onSelect(product). Untuk memilih input/output resep proses.
 *
 * KENAPA MODALNYA LEWAT PORTAL (bug nyata, terukur 2026-08-19)
 * Pemicu (tombol) dan modalnya lahir di komponen yang sama, dan komponen ini dipakai
 * di dalam `<Field>` yang merender **`<label>`** (Wizard Makloon, Order Makloon, Resep
 * Proses, Kontrak Mitra …). Klik di dalam sebuah `<label>` **diteruskan peramban** ke
 * kontrol yang dilabeli — yaitu tombol pemicu ini. Akibatnya: memilih produk berhasil,
 * tetapi label langsung "mengklik" pemicunya lagi sehingga **modal terbuka kembali
 * dengan kotak cari kosong**; pemakai wajib menekan × setiap kali memilih, dan aksi
 * berikutnya (mis. tombol Lanjut) tertutup lapisan modal. `e.stopPropagation()` di
 * kartu modal TIDAK menolong karena React memasang pendengarnya di akar dokumen —
 * peristiwa nyata sudah melewati `<label>` lebih dulu. Satu-satunya perbaikan yang
 * benar secara struktural: modal dirender **di luar** `<label>` lewat portal
 * (`createPortal` ke `document.body`). Dijaga gate `INV-UI-09`.
 *
 * KODE (22 Des, spec kode produk baru §5.7) — teks cari dikirim ke server (`GET /api/products?q=`): SKU seperti terlihat
 * peran (tersamar untuk sales), nama, kategori/warna/kode pemasok, ATAU kode lama yang sama persis (produk yang kodenya
 * sudah diganti) → baris itu diberi tanda "ditemukan lewat kode lama".
 *
 * G5-D — SATU pemilih barang untuk semua layar: cari, tahap, dan saringan lain dikerjakan server, 30 baris per halaman +
 * "Muat lagi". Dulu pemilih memuat daftar yang berhenti di 500 barang tanpa memberi tahu, jadi barang ke-501 tidak pernah bisa
 * dipilih. `valueName` kosong tetapi `value` terisi → namanya ditanyakan sendiri (`useNamaBarang`).
 *
 * G6-B — `params` = saringan tambahan ke server (mis. `{ orderable_only: true }` untuk barang yang boleh dipesan) dan
 * `kecuali` = id yang tidak ditawarkan (sudah ada di pesanan).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Package, Search, X, Check, ChevronDown, History } from "lucide-react";
import axios, { API } from "../services/apiClient";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";
import ProductColorChip from "./ProductColorChip";
import TitikWarna from "./TitikWarna";
import SupersedeHint from "./SupersedeHint";   // PREP-A — "SKU lama digantikan oleh …"
import { supplierCodesLabel } from "../utils/productSearch";   // MD-08 — kode versi pemasok

export const STAGE_LABELS = { yarn: "Benang", grey: "Grey", finished: "Finished", remnant: "Barang Sisa" };
const namaTahap = (s) => String(s).split(",").map((x) => STAGE_LABELS[x] || x.toUpperCase()).join(" / ");

export default function ProductSelect({
  value = "", valueName = "", onSelect, stage = "",
  label = "Pilih produk…", triggerTestId = "product-select-trigger", disabled = false, supplierId = "",
  params = null, saring = null, kecuali = null, onClear = null, compact = false,
}) {
  const [open, setOpen] = useState(false);
  const [terakhir, setTerakhir] = useState(null);   // pilihan barusan → namanya tidak perlu ditanyakan lagi
  const nama = useNamaBarang(value, valueName || (value && terakhir?.id === value ? `${terakhir.sku} — ${terakhir.name}` : ""));
  const pemicu = (
      <button type="button" data-testid={triggerTestId} disabled={disabled} onClick={() => setOpen(true)}
        className="field flex w-full items-center gap-2 text-left disabled:opacity-50">
        {!compact && <Package size={14} className="shrink-0 text-kn-special-text" />}
        <span className={`min-w-0 flex-1 truncate ${value ? "text-kn-text" : "text-kn-text-2"}`} title={value ? nama : ""}>{value ? nama : label}</span>
        <ChevronDown size={14} className="shrink-0 text-kn-text-2" />
      </button>
  );
  return (
    <>
      {onClear && value && !disabled ? (
        <span className="flex items-center gap-1">{pemicu}
          <button type="button" className="icon-button shrink-0" aria-label="Kosongkan pilihan barang" data-testid={`${triggerTestId}-clear`} onClick={onClear}><X size={14} /></button>
        </span>
      ) : pemicu}
      {open && createPortal(
        <ProductPickerModal stage={stage} selectedId={value} supplierId={supplierId} params={params} saring={saring} kecuali={kecuali}
          onClose={() => setOpen(false)} onPick={(p) => { setTerakhir(p); onSelect?.(p); setOpen(false); }} />,
        document.body)}
    </>
  );
}

/** Nama barang untuk nilai yang hanya diketahui id-nya (dokumen lama, isian bawaan). */
export function useNamaBarang(value, valueName = "") {
  const [ketemu, setKetemu] = useState({ id: "", nama: "" });
  useEffect(() => {
    if (!value || valueName) return undefined;
    let live = true;
    Promise.resolve(axios.get(`${API}/products`, { params: { ids: value, include_superseded: true, page: 1, page_size: 1 } }))
      .then((r) => {
        const p = daftarDari(r?.data)[0];
        if (live) setKetemu({ id: value, nama: p ? `${p.sku} — ${p.name}` : "Barang tidak ditemukan" });
      }).catch(() => { if (live) setKetemu({ id: value, nama: "Nama barang gagal dimuat" }); });
    return () => { live = false; };
  }, [value, valueName]);
  return valueName || (ketemu.id === value ? ketemu.nama : "Memuat nama barang…");
}

const daftarDari = (d) => (Array.isArray(d) ? d : Array.isArray(d?.items) ? d.items : []);
const PER_HALAMAN = 30;

function ProductPickerModal({ stage, selectedId, onClose, onPick, supplierId = "", params = null, saring = null, kecuali = null }) {
  // Esc menutup PEMILIH ini saja (lapisan teratas) — pop-up induknya tetap terbuka
  // dan isian yang sudah diketik tidak hilang. INV-UI-10.
  useEscapeClose(true, onClose);
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const seq = useRef(0);
  const syarat = JSON.stringify({ ...(params || {}), ...(stage ? { stage } : {}) });

  const muat = useCallback(async (kata, hal) => {
    const id = ++seq.current;
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/products`, {
        params: { ...JSON.parse(syarat), ...(kata ? { q: kata } : {}), page: hal, page_size: PER_HALAMAN } });
      if (id !== seq.current) return;   // jawaban pencarian lama yang datang terlambat
      const baru = daftarDari(res.data);
      setRows((lama) => (hal === 1 ? baru : [...lama, ...baru]));
      setTotal(Number.isFinite(res.data?.total) ? res.data.total : baru.length);
      setHasMore(Boolean(res.data?.has_more)); setPage(hal);
    } catch (e) {
      if (id !== seq.current) return;
      setError(e.response?.data?.detail || "Gagal memuat produk."); setHasMore(false);
      if (hal === 1) setRows([]);
    } finally { if (id === seq.current) setLoading(false); }
  }, [syarat]);
  useEffect(() => {
    const s = q.trim();
    if (!s) { muat("", 1); return undefined; }
    const t = setTimeout(() => muat(s, 1), 250);
    return () => clearTimeout(t);
  }, [q, muat]);
  // Syarat khusus layar yang tidak dikenal server, dan barang yang sudah dipilih.
  const tampil = rows.filter((p) => !(kecuali || []).includes(p.id) && (!saring || saring(p)));

  return (
    <div data-testid="product-select-modal" className="fixed inset-0 z-[200] flex items-center justify-center bg-black/50 p-4" {...overlayDismiss(onClose)}>
      <div className="flex max-h-[85vh] w-full max-w-[560px] flex-col overflow-hidden rounded-xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-kn-divider px-4 py-3">
          <h2 className="flex items-center gap-2 text-fs-16 font-bold"><Package size={16} className="text-kn-special-text" /> Pilih Produk {stage && <span className="rounded bg-kn-special-soft px-1.5 text-fs-12 font-bold text-kn-special-text">{namaTahap(stage)}</span>}</h2>
          <button className="icon-button" onClick={onClose} aria-label="Tutup"><X size={18} /></button>
        </div>
        <div className="border-b border-kn-divider px-4 py-2.5">
          <div className="relative">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-kn-text-2" />
            <input data-testid="product-select-search" autoFocus className="field w-full pl-8" placeholder="Cari SKU, nama, kategori, atau warna…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-2">
          {loading && rows.length === 0 ? <div className="py-8 text-center text-fs-12 text-kn-text-2">Memuat…</div>
           : error ? <div data-testid="product-select-error" className="py-8 text-center text-fs-12 text-kn-danger-text">{error}{" "}
              <button type="button" className="link-button" onClick={() => muat(q.trim(), 1)}>Coba lagi</button></div>
           : tampil.length === 0 && !hasMore ? <div data-testid="product-select-empty" className="space-y-2 py-8 text-center text-fs-12 text-kn-text-2">Tidak ada produk{stage ? ` tahap ${namaTahap(stage)}` : ""}.
              <SupersedeHint query={q} params={JSON.parse(syarat)} onPick={onPick} testId="product-select-supersede" /></div>
           : tampil.map((p) => (
            <button key={p.id} data-testid={`product-select-item-${p.id}`} onClick={() => onPick(p)}
              className={`flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left transition ${p.id === selectedId ? "border-kn-action bg-kn-action-soft" : "border-transparent hover:bg-kn-neutral-soft"}`}>
              {p.color ? <TitikWarna barang={p} ukuran={20} /> : <span className="h-5 w-5 shrink-0" />}
              <div className="min-w-0 flex-1">
                <p className="truncate text-fs-13 font-semibold">{p.name} <span className="text-fs-12 font-normal text-kn-action">{p.sku}</span></p>
                {p.ditemukan_lewat === "kode_lama" && (
                  <p data-testid={`product-select-kode-lama-${p.id}`} className="flex items-center gap-1 text-fs-12 font-semibold text-kn-warning-text">
                    <History size={11} aria-hidden="true" /> ditemukan lewat kode lama <span className="font-mono">{q.trim().toUpperCase()}</span> — kode sekarang {p.sku}
                  </p>
                )}
                <p className="truncate text-fs-12 text-kn-text-2">{supplierCodesLabel(p).replace(/^ · /, "")}{supplierCodesLabel(p) ? " · " : ""}{p.category} · {STAGE_LABELS[p.stage || "finished"]} · {p.base_unit}</p>
                <ProductColorChip product={p} supplierId={supplierId} className="mt-0.5" />
              </div>
              {p.id === selectedId && <Check size={15} className="text-kn-action" />}
            </button>
          ))}
          {hasMore && !error && (
            <button type="button" data-testid="product-select-more" disabled={loading} onClick={() => muat(q.trim(), page + 1)}
              className="link-button min-h-[44px] w-full py-2 text-fs-12">
              {loading ? "Memuat…" : `Muat lagi (${rows.length.toLocaleString("id-ID")} dari ${total.toLocaleString("id-ID")} barang)`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
