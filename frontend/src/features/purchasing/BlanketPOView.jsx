import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { can } from "../../config/roles";
import { formatCurrency, formatDateShort, isMasked, NOMINAL_MASK } from "../../utils/formatters";
import { domainLabels } from "../../utils/statusVocab";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import BlanketPOCreateModal from "./BlanketPOCreateModal";
import BlanketPODetailPanel from "./BlanketPODetailPanel";
import { Samping, cakupan, useDaftarBerstatus } from "./daftarBagian";

const STATUS = Object.entries(domainLabels("kontrak_po"));
const BANTUAN = "Harga dan jumlah yang disepakati dengan pemasok untuk satu masa. Barangnya ditarik bertahap: setiap penarikan menjadi "
  + "PO biasa dengan persetujuan dan penerimaan barang seperti PO lain. PO lain ke pemasok yang sama ikut memakai harga dan sisanya. "
  + "Untuk harga saja, tanpa jumlah, pakai Kontrak Harga.";
const persen = (b) => { const cap = Number(b.contract_value_cap || 0); return cap > 0 ? Math.min(100, Math.round((Number(b.value_called || 0) / cap) * 100)) : 0; };
const tertutup = (b) => [b.value_remaining, b.contract_value_cap, b.value_called].some(isMasked);   // G2-D — nilai disamarkan untuk akun ini
const sisa = (b) => (tertutup(b) ? NOMINAL_MASK : Number(b.value_remaining ?? Math.max(Number(b.contract_value_cap || 0) - Number(b.value_called || 0), 0)));

const KOLOM = [
  { key: "po_number", header: "Nomor", mobile: "title", render: (b) => <span className="font-semibold text-kn-action">{b.po_number}</span> },
  { key: "supplier_name", header: "Pemasok", mobile: "subtitle", lebar: 180 },
  { key: "barang", header: "Barang", priority: 1, lebar: 190, render: (b) => { const n = (b.contract_items || []).map((i) => i.product_name || i.sku).filter(Boolean);
    return n.length > 1 ? `${n[0]} +${n.length - 1} lainnya` : n[0]; } },
  { key: "plafon", header: "Nilai kontrak", align: "right", mobile: "amount", render: (b) => formatCurrency(b.contract_value_cap || 0) },
  { key: "sisa", header: "Sisa", align: "right", priority: 3, render: (b) => <><span className="font-semibold">{formatCurrency(sisa(b))}</span>{!tertutup(b) && <Samping>terpakai {persen(b)}%</Samping>}</> },
  { key: "valid_until", header: "Berlaku sampai", align: "right", priority: 5, render: (b) => (b.valid_until ? formatDateShort(b.valid_until) : "Tanpa batas") },
  { key: "status", header: "Status", mobile: "badge",
    render: (b) => <StatusBadge domain="kontrak_po" status={b.contract_status || "active"} testId={`blanket-status-${b.contract_status || "active"}`} /> },
];
const CSV = [
  { key: "po_number", header: "Nomor" }, { key: "supplier_name", header: "Pemasok" }, { key: "warehouse_name", header: "Gudang" },
  { header: "Jumlah Barang", type: "int", get: (b) => (b.contract_items || []).length }, { header: "Penarikan", type: "int", get: (b) => b.call_off_count || 0 },
  { header: "Nilai Kontrak", type: "num", get: (b) => b.contract_value_cap || 0 }, { header: "Terpakai", type: "num", get: (b) => b.value_called || 0 },
  { header: "Sisa", type: "num", get: sisa }, { header: "Berlaku Mulai", type: "date", get: (b) => b.valid_from },
  { header: "Berlaku Sampai", type: "date", get: (b) => b.valid_until },
  { header: "Status", get: (b) => domainLabels("kontrak_po")[b.contract_status || "active"] },
];

/** Kontrak Pembelian: kesepakatan harga & jumlah dengan pemasok yang ditarik bertahap menjadi PO (dulu "Blanket PO"). */
export default function BlanketPOView({ currentUser, selectedEntity }) {
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [ragu, setRagu] = useState(false);   // PP-07 — hanya kontrak yang harganya sama dengan harga jual dan belum dipastikan
  const [buat, setBuat] = useState(false);
  const [rinci, setRinci] = useState(null);
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const h = useDaftarBerstatus("/purchase-orders/blanket", { params: { ...cakupan(selectedEntity), ...(ragu ? { harga_ragu: true } : {}) }, status, search: cari });
  const perluPasti = Number(h.raw?.harga_ragu || 0);
  useEffect(() => { setRinci(null); }, [selectedEntity]);
  const bolehBuat = can(currentUser?.permissions, "purchase_order", "create");   // POST /purchase-orders/blanket
  const semua = STATUS.reduce((n, [k]) => n + h.jumlah(k), 0);
  const kartu = (key, label, hint) => ({ label, hint, value: key ? h.jumlah(key) : semua, active: status === key, testId: `blanket-tab-${key || "all"}`,
    onClick: () => setStatus(status === key ? "" : key) });

  return (
    <div data-testid="blanket-po-view" className="view-container">
      <PageHeader title="Kontrak Pembelian" testId="blanket-title" help={BANTUAN} />
      <MetricRow testId="blanket-angka" items={[kartu("", "Semua kontrak"), kartu("active", "Aktif"), kartu("exhausted", "Habis"),
        kartu("expired", "Lewat masa berlaku")]} />
      {(perluPasti > 0 || ragu) && (
        <div className="notice-bar warning" data-testid="blanket-harga-ragu"><span className="min-w-0">{perluPasti > 0
          ? `Harga beli di ${perluPasti} kontrak sama persis dengan harga jual barangnya, jadi belum dipakai di PO mana pun. Buka kontraknya, lalu pastikan harganya.`
          : "Semua harga kontrak sudah dipastikan."}</span>
          <Button kecil testId="blanket-harga-ragu-tampil" onClick={() => setRagu(!ragu)}>{ragu ? "Tampilkan semua kontrak" : "Tampilkan kontraknya"}</Button></div>
      )}
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="blanket-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="blanket-error" />
      <ListToolbar testId="blanket-toolbar" count={`${h.total} kontrak`}
        actions={bolehBuat && <Button jenis="utama" icon={Plus} testId="blanket-create-button" onClick={() => setBuat(true)}>Buat kontrak</Button>}>
        <SearchInput testId="blanket-search" placeholder="Cari nomor, pemasok, atau barang" value={cari} onChange={setCari} />
        <FilterSelect testId="blanket-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={[{ key: "", label: "Semua status", count: semua }, ...STATUS.map(([key, label]) => ({ key, label, count: h.jumlah(key) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="blanket-list" what="kontrak pembelian" rows={h.items} columns={KOLOM} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(b) => setRinci(b.id)} activeKey={rinci} rowTestId={(b) => `blanket-row-${b.id}`}
        filtered={Boolean(cari || status || ragu)} onReset={() => { setCari(""); setStatus(""); setRagu(false); }}
        empty="Belum ada kontrak. Buat kontrak untuk mengunci harga dan jumlah dengan pemasok."
        footer={<PaginationBar testId="blanket-pager" label="kontrak" {...propHalaman(h)}
          exportConfig={{ filename: "kontrak-pembelian", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      <BlanketPODetailPanel blanketId={rinci} currentUser={currentUser} onClose={() => setRinci(null)}
        onChanged={(pesan) => { if (pesan) setNotice(pesan); h.refresh(); }} />
      <BlanketPOCreateModal open={buat} selectedEntity={selectedEntity} onClose={() => setBuat(false)} onError={setGalat}
        onCreated={(b) => { setBuat(false); setNotice(`Kontrak ${b.po_number} dibuat.`); h.refresh(); setRinci(b.id); }} />
    </div>
  );
}
