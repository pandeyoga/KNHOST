import { useEffect, useState } from "react";
import { Ban, Check, Layers3 } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "./ui/dialog";
import { catalogApi, catalogError } from "../features/catalog/catalogApi";
import SearchInput from "./SearchInput";

const TYPES = [["", "Semua"], ["woven", "Woven"], ["knit", "Knit"]];

/** Kalimat pemilih bila isiannya memang kain dasar. Isian lain mengirim `teks` sendiri, supaya judulnya sesuai isiannya. */
const TEKS = {
  judul: "Pilih kain dasar dari master data",
  keterangan: "Kain polos/woven dari master data yang menjadi sumber bahan (mis. untuk labdip & printing).",
  kosong: "— Tidak ada —",
  ketKosong: "Produk tidak bersumber dari kain master data lain",
};

/**
 * Pemilih induk produk dari master data — klik → popup cari/filter. Dipakai untuk "kain dasar" dan isian lain yang memilih artikel.
 * `teks` — `{ judul, keterangan, kosong, ketKosong }`; `kosong` = arti nilai kosong di isian itu (mis. "Semua artikel").
 */
export default function BaseFabricPicker({ value, valueName, onChange, excludeId = "", disabled = false, testId = "base-fabric",
  allowedIds = null, teks = null }) {
  const t = { ...TEKS, ...teks };
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" data-testid={`${testId}-trigger`} disabled={disabled}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen(true); }}
      className="field flex w-full items-center justify-between gap-2 text-left disabled:opacity-60">
      <span data-testid={`${testId}-value`} className={`truncate ${value ? "font-semibold text-kn-text" : "text-kn-text-2"}`}>
        {value ? (valueName || value) : t.kosong}
      </span>
      <Layers3 size={14} className="shrink-0 text-kn-text-2" />
    </button>
    {open && <BaseFabricDialog value={value} excludeId={excludeId} testId={testId} allowedIds={allowedIds} teks={t} onClose={() => setOpen(false)}
      onPick={(tpl) => { onChange(tpl); setOpen(false); }} />}
  </>;
}

/** `allowedIds` (UAT 24 Okt P4.8) — bila diisi, hanya induk yang LOLOS (SKU berjalan / handfeel-labdip ACC) bisa dipilih. */
function BaseFabricDialog({ value, excludeId, testId, onClose, onPick, teks, allowedIds = null }) {
  const [q, setQ] = useState(""); const [type, setType] = useState("");
  const [rows, setRows] = useState(null); const [error, setError] = useState("");
  useEffect(() => {
    let live = true; setError("");
    const t = setTimeout(() => catalogApi.list({ search: q, limit: 80, paginate: true })
      .then((d) => { if (live) setRows(d.items || []); })
      .catch((e) => { if (live) setError(catalogError(e)); }), 250);
    return () => { live = false; clearTimeout(t); };
  }, [q]);
  const list = (rows || []).filter((t) => t.id !== excludeId && (!type || t.fabric_type === type));
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent data-testid={`${testId}-dialog`} closeTestId={`${testId}-close`}
        className="flex max-h-[85vh] w-[calc(100%-24px)] max-w-2xl flex-col overflow-hidden bg-white p-0">
        <div className="kn-modal-head !block shrink-0">
          <DialogTitle>{teks.judul}</DialogTitle>
          <DialogDescription className="text-fs-12 text-kn-text-2">{teks.keterangan}</DialogDescription>
        </div>
        <div className="space-y-2 border-b border-kn-divider px-4 py-3">
          <SearchInput autoFocus testId={`${testId}-search`} value={q} onChange={setQ} className="!max-w-none"
            placeholder="Cari nama induk, kategori, atau awalan SKU" />
          <div className="flex flex-wrap gap-1.5">
            {TYPES.map(([v, l]) => <button type="button" key={v} data-testid={`${testId}-type-${v || "all"}`} onClick={() => setType(v)}
              className={`rounded-full border px-3 py-1 text-fs-12 font-semibold ${type === v ? "border-kn-action bg-kn-action text-white" : "border-kn-divider bg-white text-kn-neutral"}`}>{l}</button>)}
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {error && <p data-testid={`${testId}-error`} role="alert" className="m-2 notice-bar danger">{error}</p>}
          <button type="button" data-testid={`${testId}-none`} onClick={() => onPick(null)}
            className={`mb-1 flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-fs-13 ${!value ? "border-kn-action bg-kn-action-soft" : "border-kn-divider hover:bg-kn-neutral-soft"}`}>
            <Ban size={14} className="text-kn-text-2" /><span className="font-semibold">{teks.kosong}</span>
            <span className="text-fs-12 text-kn-text-2">{teks.ketKosong}</span>
          </button>
          {rows === null && !error && <p className="p-3 text-fs-12 text-kn-text-2" data-testid={`${testId}-loading`}>Memuat master data…</p>}
          {rows !== null && !list.length && <p className="p-3 text-fs-12 text-kn-text-2" data-testid={`${testId}-empty`}>Tidak ada induk master data yang cocok.</p>}
          {list.map((t) => {
            const blocked = allowedIds && !allowedIds.has(t.id);
            return <button type="button" key={t.id} data-testid={`${testId}-option-${t.id}`} disabled={blocked} onClick={() => onPick(t)}
            className={`mb-1 flex w-full items-start justify-between gap-3 rounded-lg border px-3 py-2 text-left disabled:cursor-not-allowed disabled:opacity-50 ${value === t.id ? "border-kn-action bg-kn-action-soft" : "border-kn-divider hover:bg-kn-neutral-soft"}`}>
            <span className="min-w-0">
              <span className="block truncate text-fs-13 font-semibold">{t.name}{blocked && <span className="ml-1 text-fs-12 font-bold text-kn-warning-text">· belum lolos handfeel/labdip</span>}</span>
              <span className="block text-fs-12 text-kn-text-2">{t.category} · {t.fabric_type || "—"} · {t.motif || "—"} · {t.stage || "—"}</span>
              <span className="block text-fs-12 text-kn-text-2">{t.gramasi ? `${t.gramasi} gsm` : "— gsm"} · {t.lebar ? `lebar ${t.lebar} m` : "lebar —"} · {t.variant_count || 0} SKU</span>
            </span>
            <span className="flex shrink-0 items-center gap-1 text-fs-12 text-kn-text-2">{t.sku_prefix}{value === t.id && <Check size={13} className="text-kn-action" />}</span>
          </button>;
          })}
        </div>
      </DialogContent>
    </Dialog>
  );
}
