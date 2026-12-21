/**
 * ADAPTASI P1c (tinjauan 1) — **Pilih dari stok** di formulir Barang Keluar Manual (spec §6.2: roll dipilih dengan
 * pindai/ketik, atau dari daftar roll tersedia dengan saringan produk/lot/rak).
 *
 * Sumber: `GET /inventory/rolls?status=available&warehouse_id=&owner_entity_id=&product_id=&bin_id=&q=` (berhalaman
 * `page/page_size`, izin `product.view`) — terbatas ke gudang dokumen dan PT aktif. Lot dicari lewat kotak cari (server
 * mencocokkan nomor roll, lot ERP, dan dye lot/teks lot kain), bukan kode lot persis.
 * Beberapa roll dipilih → `onTambah(rolls)`: formulir memasukkannya lewat jalur yang SAMA dengan pindai (`roll-lookup`:
 * aturan `tersedia` server + cek ganda), lalu hasilnya (ditambah / ditolak beralasan) tampil di panel ini. Roll yang
 * sudah ada di daftar keluar tidak bisa dipilih lagi.
 */
import { useMemo, useState } from "react";
import { ListPlus, X } from "lucide-react";
import BinSelect from "../../../components/BinSelect";
import KNSelect from "../../../components/KNSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { SearchInput } from "../../../components/ListPageParts";
import { usePagedList } from "../../../hooks/usePagedList";
import { formatQty } from "../../../utils/formatters";

//: INV-UI-07 — Unduh CSV kolom-layar (selain Excel lewat `exportSpec`): seluruh roll hasil saringan, bukan hanya halaman ini.
const CSV_KOLOM = [
  { key: "roll_no", header: "Roll" },
  { key: "sku", header: "SKU" },
  { key: "product_name", header: "Barang" },
  { header: "Lot", get: (r) => r.dye_lot || r.lot || "" },
  { key: "bin_code", header: "Rak" },
  { key: "length_remaining", header: "Panjang", type: "num" },
  { key: "unit", header: "Satuan" },
];

export default function RollStockPicker({ warehouseId, entityId, products = [], sudahAda, onTambah, onClose }) {
  const [produk, setProduk] = useState("");
  const [rak, setRak] = useState("");
  const [cari, setCari] = useState("");
  const [pilih, setPilih] = useState({});   // roll_id → roll
  const [hasil, setHasil] = useState(null);  // { ditambah: [roll_no], ditolak: [{roll_no, teks}] }
  const [sibuk, setSibuk] = useState(false);
  const params = useMemo(() => ({
    status: "available", warehouse_id: warehouseId,
    ...(entityId && entityId !== "all" ? { owner_entity_id: entityId } : {}),
    ...(produk ? { product_id: produk } : {}), ...(rak ? { bin_id: rak } : {}),
  }), [warehouseId, entityId, produk, rak]);
  const paged = usePagedList("/inventory/rolls", { pageSize: 20, params, search: cari });
  const rows = paged.items || [];
  const opsiProduk = useMemo(() => [{ value: "", label: "Semua produk" },
    ...products.map((p) => ({ value: p.id, label: `${p.sku} — ${p.name}` }))], [products]);
  const dipilih = Object.values(pilih);
  const bisaDipilih = (r) => !sudahAda.has(r.id);
  const halamanBisa = rows.filter(bisaDipilih);
  const semuaHalaman = halamanBisa.length > 0 && halamanBisa.every((r) => pilih[r.id]);
  const ubah = (r, on) => setPilih((x) => {
    const y = { ...x };
    if (on) y[r.id] = r; else delete y[r.id];
    return y;
  });

  async function tambah() {
    setSibuk(true);
    try {
      setHasil(await onTambah(dipilih));
      setPilih({});
      await paged.refresh();
    } finally { setSibuk(false); }
  }

  const KOLOM = [
    { key: "pick", header: (
      <input type="checkbox" aria-label="Pilih semua roll di halaman ini" data-testid="bkl-pick-all"
        checked={semuaHalaman} disabled={!halamanBisa.length}
        onChange={(e) => halamanBisa.forEach((r) => ubah(r, e.target.checked))} />
    ), mobile: "badge", render: (r) => (
      <input type="checkbox" aria-label={`Pilih roll ${r.roll_no}`} data-testid={`bkl-pick-check-${r.id}`}
        checked={Boolean(pilih[r.id])} disabled={!bisaDipilih(r)} onChange={(e) => ubah(r, e.target.checked)} />
    ) },
    { key: "roll_no", header: "Roll", mobile: "title", render: (r) => (
      <span className="font-mono font-semibold">{r.roll_no}
        {!bisaDipilih(r) && <span className="block font-sans text-fs-12 font-normal text-kn-text-2">sudah di daftar</span>}</span>
    ) },
    { key: "product", header: "Barang", mobile: "subtitle", render: (r) => (
      <span>{r.sku || "—"}<span className="block text-fs-12 text-kn-text-2">{r.product_name}</span></span>
    ) },
    { key: "lot", header: "Lot", render: (r) => r.dye_lot || r.lot || "—" },
    { key: "bin", header: "Rak", render: (r) => r.bin_code || "—" },
    { key: "qty", header: "Panjang", align: "right", className: "tabular-nums whitespace-nowrap",
      render: (r) => `${formatQty(r.length_remaining)} ${r.unit || ""}` },
  ];

  return (
    <section className="mt-2 rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5" data-testid="bkl-pick">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-fs-13 font-bold text-kn-text">Pilih dari stok gudang ini</h4>
        <button type="button" className="icon-button" aria-label="Tutup daftar stok" data-testid="bkl-pick-close" onClick={onClose}>
          <X size={14} />
        </button>
      </div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <SearchInput testId="bkl-pick-search" placeholder="Cari nomor roll atau lot" value={cari} onChange={setCari}
          className="min-w-[180px] flex-1" />
        <KNSelect data-testid="bkl-pick-product" aria-label="Produk" className="field !w-auto min-w-[180px]" value={produk}
          options={opsiProduk} searchable onValueChange={(v) => setProduk(v || "")} />
        <BinSelect data-testid="bkl-pick-bin" aria-label="Rak" className="field !w-auto min-w-[160px]" warehouseId={warehouseId}
          value={rak} emptyLabel="Semua rak" onChange={(v) => setRak(v || "")} />
      </div>
      <ResponsiveTable testId="bkl-pick" rows={rows} columns={KOLOM} loading={paged.loading} error={paged.error || null}
        onRetry={paged.refresh} filtered={Boolean(cari.trim() || produk || rak)}
        onReset={() => { setCari(""); setProduk(""); setRak(""); }}
        what="roll tersedia" empty="Tidak ada roll tersedia di gudang ini."
        onRowClick={(r) => bisaDipilih(r) && ubah(r, !pilih[r.id])} />
      {!paged.error && paged.total > 0 && (
        <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
          loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="bkl-pick-pager" label="roll"
          exportConfig={{ columns: CSV_KOLOM, rows, fetchAll: paged.fetchAll, filename: "roll-tersedia" }}
          exportSpec={{ dataset: "inventory_rolls", label: "roll-tersedia", search: cari,
            filters: [["status", "eq", "available"], ["warehouse_id", "eq", warehouseId],
              ["product_id", "eq", produk], ["bin_id", "eq", rak]] }} />
      )}
      {hasil && (
        <div className="mt-2 text-fs-12" role="status" data-testid="bkl-pick-result">
          {hasil.ditambah.length > 0 && (
            <p className="font-semibold text-kn-success-text">{formatQty(hasil.ditambah.length)} roll ditambahkan: {hasil.ditambah.join(", ")}.</p>
          )}
          {hasil.ditolak.map((x) => (
            <p key={x.roll_no} className="font-semibold text-kn-danger-text">{x.teks}</p>
          ))}
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        <span className="text-fs-12 text-kn-text-2" data-testid="bkl-pick-summary">
          {formatQty(dipilih.length)} roll dipilih
          {dipilih.length ? ` · ${formatQty(dipilih.reduce((s, r) => s + (Number(r.length_remaining) || 0), 0))}` : ""}</span>
        <button type="button" className="primary-button" data-testid="bkl-pick-add" disabled={!dipilih.length || sibuk}
          onClick={tambah}>
          <ListPlus size={14} aria-hidden="true" /> {sibuk ? "Memeriksa roll…" : `Tambahkan ${formatQty(dipilih.length)} roll`}
        </button>
      </div>
    </section>
  );
}
