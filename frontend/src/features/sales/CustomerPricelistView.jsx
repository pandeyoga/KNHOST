/**
 * CustomerPricelistView (F1b · D-14) — **Daftar Harga per Pelanggan**.
 *
 * Menjawab pertanyaan pemilik: "berapa harga langganan pelanggan ini untuk tiap produk,
 * dan dari mana harga itu datang?". Satu tabel memperlihatkan RANTAI harga apa adanya:
 *     harga umum → harga PT → harga pelanggan → harga khusus disetujui → harga EFEKTIF
 *
 * Harga di bawah batas bawah (harga PT / biaya pokok) TIDAK bisa diberlakukan sendiri:
 * ia masuk antrean **Persetujuan Harga** yang sudah ada (alur Harga Khusus) — satu mesin
 * persetujuan, satu jejak keputusan.
 *
 * PRODUK-1 (T-17) — tanpa pelanggan terpilih layar ini langsung berisi pelanggan yang SUDAH punya harga sendiri di PT ini
 * (`PelangganBerharga`); menekan namanya membuka harganya. Dulu hanya perintah "Pilih pelanggan dulu".
 *
 * Sumber data: `/api/customer-prices/*`. Akses: `pricelist.manage` menetapkan, `price_approval.create` mengajukan (diputus manajer).
 */
import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityRequiredNotice from "../../components/EntityRequiredNotice";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import usePriceEntity from "./usePriceEntity";
import { usePagedList } from "../../hooks/usePagedList";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { can } from "../../config/roles";
import TokoPicker from "../crm/picker/TokoPicker";
import { GuardBanner, kolomHarga } from "./customerPricelist/CustomerPriceParts";
import SetCustomerPriceModal from "./customerPricelist/SetCustomerPriceModal";
import CustomerPriceHistoryModal from "./customerPricelist/CustomerPriceHistoryModal";
import ImportCustomerPriceModal from "./customerPricelist/ImportCustomerPriceModal";
import PelangganBerharga from "./customerPricelist/PelangganBerharga";

const KOLOM_UNDUH = [
  { key: "sku", header: "SKU" }, { key: "product_name", header: "Produk" }, { key: "category", header: "Kategori" },
  { key: "base_unit", header: "Satuan" }, { key: "global_price", header: "Harga umum", type: "num" },
  { key: "entity_price", header: "Harga PT", type: "num" }, { key: "customer_price", header: "Harga pelanggan", type: "num" },
  { key: "special_price", header: "Harga khusus", type: "num" }, { key: "effective_price", header: "Harga efektif", type: "num" },
];

export default function CustomerPricelistView({
  entities = [], selectedEntity, currentUser, onNavigate,
}) {
  const canManage = can(currentUser?.permissions, "pricelist", "manage");   // Sisir gerbang peran (2026-10-20) — tulis daftar harga
  const bolehAjukan = !canManage && can(currentUser?.permissions, "price_approval", "create");   // PP-08 (A14) — sales mengajukan dari sini
  // Fase 3 · P3 (D-14) — PT = PT di kepala aplikasi (pemilih lokal `cpl-entity-select` dihapus; dulu juga tidak
  // ikut berganti saat header diganti). Header "Semua" → kartu "Pilih badan usaha" yang mengganti header.
  const entityId = usePriceEntity(selectedEntity, entities);
  const [customer, setCustomer] = useState(null);   // G5-D — dicari di server; dulu hanya 500 pelanggan pertama
  const customerId = customer?.id || "";
  const [search, setSearch] = useState("");
  const [hanya, setHanya] = useState("");   // "" semua · "ada" punya harga pelanggan · "khusus" harga khususnya berlaku
  const [cariLain, setCariLain] = useState(false);
  const [error, setError] = useState("");
  const [priceModal, setPriceModal] = useState(null);
  const [historyRow, setHistoryRow] = useState(null);
  const [importOpen, setImportOpen] = useState(false);

  // Pelanggan dipilih lebih dulu (dulu pelanggan pertama terpilih sendiri, jadi harganya mudah terisi untuk toko yang salah).
  useEffect(() => { setCustomer(null); setCariLain(false); }, [entityId]);
  // Dari daftar pelanggan berharga: yang punya harga khusus dibuka di harga khususnya dulu, bukan di 700 barang lain.
  const pilih = (c, saring = "") => { setCariLain(false); setSearch(""); setHanya(saring); setCustomer(c); };

  // G5-D — satu halaman dari server; hitungan di kartu atas SEMUA barang (dulu hanya 1.000 barang pertama).
  const daftar = usePagedList("/customer-prices", { pageSize: 25, search, enabled: Boolean(customerId && entityId),
    params: { customer_id: customerId, entity_id: entityId, ...(hanya === "ada" ? { only_with_price: true } : hanya === "khusus" ? { only_with_special: true } : {}) } });
  const { items: rows, loading, refresh: load } = daftar;
  const grid = customerId ? daftar.raw : null;

  const exportCsv = async () => {
    setError("");
    try {
      const res = await axios.get(`${API}/customer-prices/export`, {
        params: { customer_id: customerId, entity_id: entityId, only_with_price: hanya === "ada" },
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `harga-pelanggan-${(customer?.name || "pelanggan").replace(/\s+/g, "-").toLowerCase()}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      notifySuccess("Berkas CSV harga pelanggan sudah diunduh.");
    } catch (e) {
      setError(apiErrorText(e, "Gagal mengunduh CSV harga pelanggan."));
    }
  };

  const goApprovals = () => {
    if (typeof onNavigate === "function") onNavigate("price-approvals");
  };

  const withCustomer = grid?.with_customer_price ?? 0;
  const pendingCount = grid?.pending_count ?? 0;
  const specialCount = grid?.with_special_price ?? 0;

  return (
    <>
      <div data-testid="customer-pricelist-view" className="space-y-3">
        <EntityRequiredNotice what="harga per pelanggan" testId="cpl-entity-required" />
        {!customerId ? entityId && <PelangganBerharga entityId={entityId} onPilih={(r) => pilih({ id: r.customer_id, name: r.name, city: r.city }, r.khusus > 0 ? "khusus" : r.berlaku > 0 || r.menunggu > 0 ? "ada" : "")}
          onLain={() => setCariLain(true)} bolehAtur={canManage || bolehAjukan} /> : <>
          <MetricRow testId="cpl-angka" items={[
            { label: "Punya harga pelanggan", value: withCustomer, testId: "cpl-kpi-customer", onClick: () => setHanya((v) => (v === "ada" ? "" : "ada")), active: hanya === "ada" },
            { label: "Menunggu persetujuan", value: pendingCount, testId: "cpl-kpi-pending", onClick: pendingCount > 0 ? goApprovals : undefined, hint: pendingCount > 0 ? "Buka persetujuan harga" : "" },
            { label: "Harga khusus berlaku", value: specialCount, testId: "cpl-kpi-special", onClick: () => setHanya((v) => (v === "khusus" ? "" : "khusus")), active: hanya === "khusus" },
          ]} />
          <GuardBanner guard={grid?.guard} />
          <ErrorNotice message={error} onDismiss={() => setError("")} testId="cpl-error" />
          <ListToolbar testId="cpl-bilah" count={<span data-testid="cpl-kpi-products">{daftar.total} produk</span>}
            actions={<RowMenu teks="Impor dan ekspor" label="Impor dan ekspor harga" testId="cpl-berkas-menu" items={[
              { key: "ekspor", label: "Unduh CSV untuk diisi", testId: "cpl-export", onClick: exportCsv },
              canManage && { key: "impor", label: "Impor CSV", testId: "cpl-import-open", onClick: () => setImportOpen(true) },
            ]} />}>
            <Button icon={ArrowLeft} testId="cpl-kembali" onClick={() => setCustomer(null)}>Semua pelanggan</Button>
            <div className="w-full sm:w-[260px]">
              <TokoPicker testId="cpl-customer-select" label="Pilih pelanggan" value={customer} onPick={(c) => pilih(c)} daftar={{ entity_id: entityId }} disabled={!entityId} compact />
            </div>
            <SearchInput value={search} onChange={setSearch} placeholder="Cari kode, nama, atau kategori" testId="cpl-search" />
            <FilterSelect value={hanya} onChange={(v) => setHanya(v || "")} ariaLabel="Harga pelanggan" testId="cpl-only-with-price"
              options={[{ key: "", label: "Semua produk" }, { key: "ada", label: "Punya harga pelanggan" }, { key: "khusus", label: "Punya harga khusus" }]} />
            <HelpTip text={`"Harga yang dipakai" terisi otomatis saat membuat pesanan dan POS untuk ${customer.name}. Harga khusus lama yang masih berlaku menang di atas harga pelanggan, sampai harga pelanggan baru menggantikannya.`} />
          </ListToolbar>
          <ResponsiveTable testId="cpl" rows={rows} rowKey="product_id" rowTestId={(r) => `cpl-row-${r.product_id}`} what="produk"
            loading={loading} error={daftar.error} onRetry={load} filtered={Boolean(search || hanya)} onReset={() => { setSearch(""); setHanya(""); }}
            empty="Belum ada produk." columns={kolomHarga({ onOpenApprovals: goApprovals })} onRowClick={setHistoryRow}
            actions={(r) => (
              <div className="flex items-center justify-end gap-1">
                {(canManage || bolehAjukan) && <Button kecil testId={`cpl-setprice-${r.product_id}`} onClick={() => setPriceModal(r)}>{bolehAjukan ? "Ajukan harga" : r.customer_price != null ? "Ubah harga" : "Atur harga"}</Button>}
                <Button jenis="teks" kecil testId={`cpl-history-${r.product_id}`} onClick={() => setHistoryRow(r)}>Riwayat</Button>
              </div>
            )}
            footer={<PaginationBar {...propHalaman(daftar)} pageSizeOptions={[25, 50, 100]} label="produk" testId="customer-pricelist-pager"
              exportSpec={{ tabel: true }} exportConfig={{ columns: KOLOM_UNDUH, rows, fetchAll: daftar.fetchAll, filename: `harga-${customer?.name || "pelanggan"}` }} />} />
        </>}
      </div>

      {cariLain && (
        <DetailPopup open onClose={() => setCariLain(false)} title={canManage ? "Atur harga pelanggan lain" : bolehAjukan ? "Ajukan harga pelanggan lain" : "Lihat harga pelanggan lain"} subtitle="Pilih pelanggan yang belum punya harga sendiri" testId="cpl-lain" maxWidth="max-w-lg">
          <TokoPicker testId="cpl-customer-select" onPick={(c) => pilih(c)} daftar={{ entity_id: entityId }} />
        </DetailPopup>
      )}
      {priceModal && customer && (
        <SetCustomerPriceModal row={priceModal} customer={customer} entityId={entityId} pengaju={bolehAjukan}
          onClose={() => setPriceModal(null)}
          onSaved={(rec) => {
            setPriceModal(null);
            notifySuccess(rec?.approval_required
              ? `Harga ${rec.product_name} ${formatCurrency(rec.sell_price)} diajukan dan menunggu persetujuan manajer.`
              : `Harga ${rec.product_name} ${formatCurrency(rec.sell_price)} berlaku sekarang.`);
            load();
          }} />
      )}
      {historyRow && customer && (
        <CustomerPriceHistoryModal row={historyRow} customer={customer} entityId={entityId}
          canManage={canManage} onClose={() => setHistoryRow(null)} onChanged={load} />
      )}
      {importOpen && customer && (
        <ImportCustomerPriceModal customer={customer} entityId={entityId}
          onClose={() => { setImportOpen(false); load(); }}
          onDone={() => load()} />
      )}
    </>
  );
}
