/**
 * PricelistView (F1a → FASE E-4 · E4.7) — HARGA JUAL PER BADAN USAHA.
 *
 * Keputusan pemilik #4: harga master GLOBAL + **override per badan usaha**, dan
 * "UI override harus jelas, nilai yang berasal dari global WAJIB berlabel".
 *
 * Karena itu layar ini menampilkan TIGA angka bersebelahan, bukan satu:
 *      Harga global   ·   Harga badan usaha ini   ·   Harga efektif (+ lencana asal)
 * Tanpa itu, pengguna melihat satu angka dan tidak tahu apakah ia sedang mengubah
 * harga seluruh grup atau harga satu badan usaha saja — kesalahan yang mahal.
 *
 * Yang bisa dilakukan di sini:
 *   · **Set harga** badan usaha ini atau semua PT sekaligus (dengan masa berlaku; record lama ditutup otomatis). PP-08 (A13): satu-satunya
 *     tempat mengganti harga barang yang sudah ada; kartu barang dan Koreksi Harga menuju ke sini.
 *   · **Kembalikan ke global** — melepas override tanpa menghapus riwayat
 *   · **Riwayat harga** per produk (termasuk yang terjadwal & kadaluarsa)
 *   · **Ekspor/impor CSV** lewat server: diperiksa dulu (perubahan yang tak wajar disorot), dan satu impor bisa dibatalkan
 *
 * Urutan harga di pesanan/POS: harga khusus disetujui → pelanggan → badan usaha →
 * global. Layar ini mengelola lapisan **badan usaha**; lapisan pelanggan ada di
 * "Harga per Pelanggan".
 */
import { useRef, useState } from "react";
import { AlertTriangle, Info, RotateCcw } from "lucide-react";
import { HistoryModal, ImporHargaModal, RiwayatImporModal, SetPriceModal } from "./PricelistModals";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import SamplePriceMaster from "../samples/SamplePriceMaster";
import { usePagedList } from "../../hooks/usePagedList";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import { entityShortById } from "../../utils/entityLabel";
import usePriceEntity, { isActiveEntity } from "./usePriceEntity";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { can } from "../../config/roles";

// Asal harga — kata yang sama dengan POS/keranjang (`hooks/useEffectivePrices.PRICE_SOURCE_META`). Produk yang belum punya
// harga jual sama sekali (mis. barang sisa / kain grey) ditulis apa adanya, bukan "Rp 0" yang seolah-olah harga sah.
const SOURCE_META = {
  entity: { label: "Badan usaha ini", tone: "special" },
  global: { label: "Global", tone: "neutral" },
  none: { label: "Belum ada harga", tone: "danger" },
};
const JENIS = [{ key: "jual", label: "Harga jual" }, { key: "sample", label: "Harga sample" }];

const KOLOM_UNDUH = [
  { key: "sku", header: "SKU" }, { key: "product_name", header: "Produk" }, { key: "category", header: "Kategori" },
  { key: "base_unit", header: "Satuan" }, { key: "global_price", header: "Harga global", type: "num" },
  { key: "entity_price", header: "Harga badan usaha", type: "num" },
  { key: "effective_price", header: "Harga efektif", type: "num" },
  { key: "price_source", header: "Asal harga", get: (r) => (SOURCE_META[r.price_source] || SOURCE_META.global).label },
];

/** Angka rupiah, tetapi 0/kosong ditulis apa adanya: belum ditetapkan. */
const harga = (v) => (v == null || Number(v) === 0 ? <span className="text-kn-danger-text">Belum ada harga</span> : formatCurrency(v));
const selisih = (d) => (d === 0 ? "sama dengan global" : `${formatCurrency(Math.abs(d))} lebih ${d > 0 ? "mahal" : "murah"}`);

export default function PricelistView({ entities = [], selectedEntity, currentUser }) {
  const canManage = can(currentUser?.permissions, "pricelist", "manage");   // Sisir gerbang peran (2026-10-20) — tulis daftar harga
  const activeList = entities.filter(isActiveEntity);
  // Fase 3 · P3 (D-14) — PT = PT di kepala aplikasi (pemilih lokal `pl-entity-select` dihapus); header "Semua" →
  // kartu "Pilih badan usaha" yang mengganti header.
  const entityId = usePriceEntity(selectedEntity, entities);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [priceModal, setPriceModal] = useState(null);    // { row }
  const [historyRow, setHistoryRow] = useState(null);    // { row }
  const [busyRow, setBusyRow] = useState("");
  const [onlyOverride, setOnlyOverride] = useState(false);
  const [jenis, setJenis] = useState("jual");             // G7-L1 — harga sample dulu tabel kedua di bawah daftar ini
  const berkas = useRef(null);
  const [impor, setImpor] = useState(null);               // { nama, teks } berkas yang sedang diperiksa
  const [riwayatImpor, setRiwayatImpor] = useState(false);

  const entityName = entityShortById(activeList, entityId);

  // G5-D — satu halaman dari server; ringkasan dihitung atas SEMUA barang (dulu hanya 1.000 barang pertama).
  const daftar = usePagedList("/pricelist", { pageSize: 25, search, enabled: Boolean(entityId),
    params: { entity_id: entityId, ...(onlyOverride ? { only_with_price: true } : {}) } });
  const { items: rows, loading, refresh: load } = daftar;
  const summary = daftar.raw?.summary || null;
  // Produk tanpa harga jual di lapisan mana pun — wajib terlihat, bukan disembunyikan
  // sebagai "Rp 0" yang seolah-olah harga sah.
  const noPriceCount = summary?.without_price || 0;

  const exportCsv = async () => {
    setError("");
    try {
      const res = await axios.get(`${API}/pricelist/export`, {
        params: { entity_id: entityId, only_with_price: false }, responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `harga-${entityName}-${todayWib()}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(apiErrorText(e, "Gagal mengunduh CSV harga."));
    }
  };

  const importCsv = async (file) => {
    if (!file) return;
    setError("");
    try { setImpor({ nama: file.name, teks: await file.text() }); } catch { setError("Gagal membaca berkas CSV."); }
  };
  const imporSelesai = (d) => {
    setImpor(null);
    if (d.applied) notifySuccess(`Impor selesai: ${d.applied || 0} harga diterapkan${d.tidak_berubah ? `, ${d.tidak_berubah} tidak berubah` : ""}${d.skipped ? `, ${d.skipped} dilewati` : ""}. Bisa dibatalkan dari Impor dan ekspor.`);
    if ((d.errors || []).length) setError(`${d.applied ? "" : "Tidak ada harga yang diterapkan. "}${d.errors.slice(0, 5).join(" ")}${d.errors.length > 5 ? ` Dan ${d.errors.length - 5} baris lain.` : ""}`);
    load();
  };

  const revertToGlobal = async (row) => {
    setError(""); setBusyRow(row.product_id);
    try {
      const res = await axios.delete(`${API}/pricelist/override/${row.product_id}`,
        { params: { entity_id: entityId } });
      notifySuccess(`${row.product_name} kembali memakai harga global ${formatCurrency(res.data?.global_price || row.global_price)}.`);
      load();
    } catch (e) {
      setError(apiErrorText(e, "Gagal mengembalikan ke harga global."));
    } finally {
      setBusyRow("");
    }
  };

  const pilihJenis = <FilterSelect value={jenis} onChange={setJenis} ariaLabel="Jenis harga" testId="pl-jenis" options={JENIS} />;

  if (jenis === "sample") {
    return <div data-testid="pricelist-view"><SamplePriceMaster canEdit={can(currentUser?.permissions || {}, "product", "update")} saringan={pilihJenis} /></div>;
  }
  // D-14 — header "Semua badan usaha": harga berlaku per PT → pilih PT di kartu (= mengganti PT di kepala aplikasi).
  if (!entityId) {
    return (
      <div data-testid="pricelist-view" className="space-y-3">
        <ListToolbar testId="pl-bilah">{pilihJenis}</ListToolbar>
        <EntityRequiredNotice what="harga per badan usaha" testId="pl-entity-required"
          reason="Harga khusus badan usaha berlaku per PT. Pilihan Anda mengganti badan usaha di kepala aplikasi (berlaku di semua layar)." />
      </div>
    );
  }

  const kolom = [
    { key: "product_name", header: "Produk", wrap: true, className: "min-w-[190px]", mobile: "title", render: (r) => <b>{r.product_name}</b> },
    { key: "sku", header: "Kode", mobile: "subtitle", lebar: 150, render: (r) => r.sku },
    { key: "category", header: "Kategori", priority: 3, render: (r) => r.category || "—" },
    { key: "base_unit", header: "Satuan", priority: 2 },
    { key: "global_price", header: "Harga global", align: "right", render: (r) => <span data-testid={`pl-global-${r.product_id}`}>{harga(r.global_price)}</span> },
    { key: "entity_price", header: `Harga ${entityName}`, align: "right", render: (r) => (
      <span data-testid={`pl-entity-${r.product_id}`}>{r.entity_price == null ? (r.ikut_versi > 0 ? "Belum diisi khusus" : "Ikut global") : <>
        {formatCurrency(r.entity_price)}
        <span className="block text-fs-12 text-kn-text-2">{selisih(r.diff_vs_global)}{r.valid_until ? `, sampai ${formatDate(r.valid_until)}` : ""}</span></>}
        {r.scheduled_count > 0 && <span className="block text-fs-12 text-kn-action" data-testid={`pl-scheduled-${r.product_id}`}>{r.scheduled_count} harga terjadwal</span>}</span>) },
    { key: "effective_price", header: "Harga yang dipakai", align: "right", mobile: "amount", render: (r) => <><b data-testid={`pl-eff-${r.product_id}`}>{harga(r.effective_price)}</b>{r.ikut_versi > 0 && <span className="block text-fs-12 text-kn-text-2" data-testid={`pl-ikut-${r.product_id}`}>ikut versi {r.ikut_versi}</span>}</> },
    { key: "price_source", header: "Asal harga", mobile: "badge", render: (r) => {
      const m = r.effective_price == null || Number(r.effective_price) === 0 ? SOURCE_META.none : (SOURCE_META[r.price_source] || SOURCE_META.global);
      return <StatusBadge tone={m.tone} label={m.label} testId={`pl-source-${r.product_id}`} />;
    } },
  ];

  return (
    <>
      <div data-testid="pricelist-view" className="space-y-3">
        {!loading && (noPriceCount > 0 || summary?.scheduled > 0) && (
          <div className={`notice-bar !mb-0 ${noPriceCount > 0 ? "warning" : "info"}`}>
            {noPriceCount > 0 ? <AlertTriangle size={16} aria-hidden="true" /> : <Info size={16} aria-hidden="true" />}
            <span>
              {noPriceCount > 0 && <span data-testid="pl-noprice-hint">{noPriceCount} produk belum punya harga jual. Isi harganya sebelum dipakai di pesanan atau POS. </span>}
              {summary?.scheduled > 0 && <span data-testid="pl-kpi-scheduled">{summary.scheduled} harga terjadwal.</span>}
            </span>
          </div>
        )}
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="pl-error" />
        <ListToolbar testId="pl-bilah" count={<span data-testid="pl-kpi-products">{daftar.total} produk</span>}
          actions={<>
            {canManage && <input ref={berkas} type="file" accept=".csv" className="hidden" data-testid="pl-import-berkas"
              onChange={(e) => { importCsv(e.target.files?.[0]); e.target.value = ""; }} />}
            <RowMenu teks="Impor dan ekspor" label="Impor dan ekspor harga" testId="pl-berkas-menu" items={[
              { key: "ekspor", label: "Unduh CSV untuk diisi", testId: "pl-export", onClick: exportCsv },
              canManage && { key: "impor", label: "Impor CSV", testId: "pl-import", onClick: () => berkas.current?.click() },
              canManage && { key: "riwayat", label: "Batalkan impor", testId: "pl-import-riwayat", onClick: () => setRiwayatImpor(true) },
            ]} />
          </>}>
          {pilihJenis}
          <SearchInput value={search} onChange={setSearch} placeholder="Cari kode, nama, atau kategori" testId="pl-search" />
          <FilterSelect value={onlyOverride ? "khusus" : ""} onChange={(v) => setOnlyOverride(v === "khusus")} ariaLabel="Harga khusus" testId="pl-filter-override"
            options={[{ key: "", label: "Semua produk", count: summary?.products }, { key: "khusus", label: `Punya harga khusus ${entityName}`, count: summary?.with_entity_price }]} />
          <span data-testid="pl-explainer"><HelpTip text={`Harga global berlaku untuk semua badan usaha. Harga ${entityName} menimpanya hanya untuk badan usaha ini. Pesanan dan POS memakai kolom "Harga yang dipakai".`} /></span>
        </ListToolbar>
        <ResponsiveTable stickyActions testId="pl" rows={rows} rowKey="product_id" rowTestId={(r) => `pl-row-${r.product_id}`} columns={kolom} what="produk"
          loading={loading} error={daftar.error} onRetry={load} filtered={Boolean(search || onlyOverride)} onReset={() => { setSearch(""); setOnlyOverride(false); }}
          empty="Belum ada produk." onRowClick={setHistoryRow}
          actions={(r) => {
            const has = r.entity_price != null;
            return <div className="flex items-center justify-end gap-1">
              {canManage && <Button kecil testId={`pl-setprice-${r.product_id}`} onClick={() => setPriceModal(r)}>{has ? "Ubah harga" : "Atur harga"}</Button>}
              <RowMenu label={`Aksi lain ${r.product_name}`} testId={`pl-menu-${r.product_id}`} items={[
                { key: "riwayat", label: "Riwayat harga", testId: `pl-history-${r.product_id}`, onClick: () => setHistoryRow(r) },
                canManage && has && { key: "global", label: "Kembali ke harga global", icon: RotateCcw, testId: `pl-revert-${r.product_id}`, disabled: busyRow === r.product_id, onClick: () => revertToGlobal(r) },
              ]} />
            </div>;
          }}
          footer={<PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="produk" testId="pricelist-pager"
            exportSpec={{ tabel: true }} exportConfig={{ columns: KOLOM_UNDUH, rows, fetchAll: daftar.fetchAll, filename: `harga-${entityName}` }} />} />
      </div>

      {priceModal && (
        <SetPriceModal row={priceModal} entityId={entityId} entityName={entityName}
          onClose={() => setPriceModal(null)}
          onSaved={(semua) => { setPriceModal(null); notifySuccess(`Harga ${priceModal.product_name} tersimpan untuk ${semua ? "semua PT" : entityName}.`); load(); }} />
      )}
      {impor && <ImporHargaModal berkas={impor} entityId={entityId} entityName={entityName} onClose={() => setImpor(null)} onSelesai={imporSelesai} />}
      {riwayatImpor && <RiwayatImporModal entityId={entityId} entityName={entityName} onClose={() => setRiwayatImpor(false)} onChanged={load} />}
      {historyRow && (
        <HistoryModal row={historyRow} entityId={entityId} entities={entities} canManage={canManage}
          onClose={() => setHistoryRow(null)} onChanged={() => { load(); }} />
      )}
    </>
  );
}
