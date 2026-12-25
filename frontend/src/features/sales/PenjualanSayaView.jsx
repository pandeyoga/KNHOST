/**
 * PenjualanSayaView (G4-E, N2-b) — layar "Penjualan Saya": pesanan, retur, dan outstanding MILIK pelaku, satu layar dengan tab
 * di hub Penjualan (view `my-sales`). Sumber: `/api/penjualan-saya/{ringkasan,pesanan,retur,outstanding}` — kepemilikan,
 * status kerja (Keep, Menunggu ACC, …), saring, urut, dan halaman semuanya dikerjakan SERVER; layar tidak menyalin daftar
 * status dan tidak menghitung ulang uang (nominal tersamar tampil "Rp ••••" lewat `formatCurrency`).
 *
 * Pola UI 04 §2.A: kepala satu baris (+ ?), bilah (cari · kelompok status · urut · jumlah),
 * tabel berhalaman. Outstanding: pilihan per SO | per pelanggan; baris co-sales diberi tanda "co-sales" (melihat, tidak menagih).
 */
import { useEffect, useMemo, useState } from "react";
import { UserRound } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import KNSelect from "../../components/KNSelect";
import PaginationBar from "../../components/PaginationBar";
import StatusBadge from "../../components/StatusBadge";
import { ListToolbar, MetricRow, PageHeader, SearchInput, StatusTabs } from "../../components/ListPageParts";
import { usePagedList } from "../../hooks/usePagedList";
import { can } from "../../config/roles";
import { sortFromParam } from "../../utils/exportSpec";
import { formatCurrency, formatDate } from "../../utils/formatters";
import DocLink from "../documents/preview/DocLink";
import { ReturnStatusPill } from "./ReturnShared";

const URUT_PESANAN = [
  { value: "-created_at", label: "Urut: terbaru" },
  { value: "created_at", label: "Urut: terlama" },
  { value: "-grand_total", label: "Urut: nilai terbesar", uang: true },
  { value: "customer_name", label: "Urut: pelanggan A–Z" },
  { value: "number", label: "Urut: nomor" },
];
const URUT_RETUR = [
  { value: "-created_at", label: "Urut: terbaru" },
  { value: "created_at", label: "Urut: terlama" },
  { value: "customer_name", label: "Urut: pelanggan A–Z" },
  { value: "status", label: "Urut: status" },
];
const URUT_SO = [
  { value: "-days_late", label: "Urut: paling terlambat" },
  { value: "-outstanding", label: "Urut: sisa terbesar", uang: true },
  { value: "due_date", label: "Urut: jatuh tempo terdekat" },
  { value: "customer_name", label: "Urut: pelanggan A–Z" },
];
const URUT_PEL = [
  { value: "-max_days_late", label: "Urut: paling terlambat" },
  { value: "-outstanding", label: "Urut: sisa terbesar", uang: true },
  { value: "nearest_due", label: "Urut: jatuh tempo terdekat" },
  { value: "customer_name", label: "Urut: pelanggan A–Z" },
  { value: "-so_count", label: "Urut: jumlah SO" },
];
const TAB = [
  { key: "pesanan", label: "Pesanan" },
  { key: "retur", label: "Retur" },
  { key: "outstanding", label: "Sisa tagihan" },
];
/** Kolom CSV per tab (kolom layar; uang tetap "Rp ••••" bila tersamar — formatter yang sama). */
const CSV = {
  pesanan: [{ key: "number", header: "Nomor" }, { key: "customer_name", header: "Pelanggan" }, { key: "status", header: "Status" },
    { key: "grand_total", header: "Total" }, { key: "created_at", header: "Dibuat", type: "date" }],
  retur: [{ key: "number", header: "Nomor" }, { key: "order_number", header: "Pesanan" }, { key: "customer_name", header: "Pelanggan" },
    { key: "status", header: "Status" }, { key: "created_at", header: "Dibuat", type: "date" }],
  outstanding: [{ key: "order_number", header: "SO" }, { key: "customer_name", header: "Pelanggan" },
    { key: "outstanding", header: "Sisa tagihan" }, { key: "due_date", header: "Jatuh tempo", type: "date" },
    { key: "days_late", header: "Hari lewat" }],
};
const FILE = { pesanan: "penjualan-saya-pesanan", retur: "penjualan-saya-retur", outstanding: "penjualan-saya-outstanding" };
/** Excel per tab lewat Pusat Export; saringan "milik saya" + kelompok status dihitung server (G1-C). */
const UNDUH = { pesanan: { dataset: "sales_orders" }, retur: { dataset: "sales_returns" } };
const TEKS_BANTU = "Pesanan, retur, dan sisa tagihan yang menjadi milik Anda: pesanan buatan Anda, atas nama Anda, atau tempat "
  + "Anda co-sales. Sisa tagihan = yang Anda tagih (penanggung jawab tagih) atau yang Anda lihat sebagai co-sales. "
  + "Keep = barangnya ada dan ditahan; Pending = barangnya belum ada; Belum diverifikasi Admin Sales = pesanannya belum diperiksa. Pantau seluruh tim di daftar Pesanan (SO).";

function BarisStatus({ r }) {
  return (
    <>
      <StatusBadge status={r.status} domain="order" testId={`ps-status-${r.id}`} />
      {r.sub_status_label && <span className="mt-0.5 block text-fs-12 text-kn-text-2">{r.sub_status_label}</span>}
    </>
  );
}

const tanggal = (v) => (v ? formatDate(v) : "—");
const TABEL = { pesanan: "ps-table-pesanan", retur: "ps-table-retur", so: "ps-table-outstanding-so", pelanggan: "ps-table-outstanding-pelanggan" };
/** Kolom tiap daftar; tautan nomor membuka dokumennya menurut izin (`DocLink`). */
const KOLOM = {
  pesanan: (perms) => [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => <DocLink docType="sales_order" docId={r.id} number={r.number} entityId={r.entity_id} perms={perms} testId={`ps-open-${r.id}`} /> },
    { key: "customer_name", header: "Pelanggan", mobile: "title" },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <BarisStatus r={r} /> },
    { key: "grand_total", header: "Total", align: "right", mobile: "amount", render: (r) => <span data-testid={`ps-total-${r.id}`}>{formatCurrency(r.grand_total)}</span> },
    { key: "created_at", header: "Dibuat", render: (r) => tanggal(r.created_at) },
  ],
  retur: (perms) => [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => <DocLink docType="sales_return" docId={r.id} number={r.number} perms={perms} testId={`ps-open-${r.id}`} /> },
    { key: "customer_name", header: "Pelanggan", mobile: "title" },
    { key: "order_number", header: "Pesanan" },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <ReturnStatusPill status={r.status} flow={r.flow} goodsStage={r.goods_stage} /> },
    { key: "created_at", header: "Dibuat", render: (r) => tanggal(r.created_at) },
  ],
  so: (perms) => [
    { key: "order_number", header: "Pesanan", mobile: "subtitle", render: (r) => <DocLink docType="sales_order" docId={r.order_id} number={r.order_number} entityId={r.entity_id} perms={perms} testId={`ps-open-${r.order_id}`} /> },
    { key: "customer_name", header: "Pelanggan", mobile: "title" },
    { key: "outstanding", header: "Sisa tagihan", align: "right", mobile: "amount", render: (r) => <span data-testid={`ps-sisa-${r.order_id}`}>{formatCurrency(r.outstanding)}</span> },
    { key: "due_date", header: "Jatuh tempo", render: (r) => <>{tanggal(r.due_date)}{r.days_late > 0 && <span className="block text-fs-12 text-kn-danger-text">lewat {r.days_late} hari</span>}</> },
    { key: "peran", header: "Peran", render: (r) => (r.peran_tagih === "co_sales" ? "Co-sales, hanya melihat" : "Penagih") },
  ],
  pelanggan: () => [
    { key: "customer_name", header: "Pelanggan" },
    { key: "so_count", header: "Pesanan", align: "right" },
    { key: "outstanding", header: "Sisa tagihan", align: "right", mobile: "amount", render: (r) => <span data-testid={`ps-sisa-${r.customer_id}`}>{formatCurrency(r.outstanding)}</span> },
    { key: "nearest_due", header: "Jatuh tempo terdekat", render: (r) => tanggal(r.nearest_due) },
    { key: "terlambat", header: "Terlambat", render: (r) => (r.max_days_late > 0 ? `${r.overdue_count} pesanan, paling lama ${r.max_days_late} hari` : "—") },
  ],
};

export default function PenjualanSayaView({ currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const bolehRetur = can(perms, "sales_return", "view");
  const scoped = selectedEntity && selectedEntity !== "all";
  const [tab, setTab] = useState("pesanan");
  const [kelompok, setKelompok] = useState("semua");
  const [pilihOut, setPilihOut] = useState("so");
  const [cari, setCari] = useState("");
  const [urut, setUrut] = useState("");
  const [ringkas, setRingkas] = useState(null);
  const [err, setErr] = useState("");

  const entityParam = scoped ? { entity_id: selectedEntity } : {};
  useEffect(() => {
    let batal = false;
    (async () => {
      try {
        const r = await axios.get(`${API}/penjualan-saya/ringkasan`, { params: entityParam });
        if (!batal) setRingkas(r.data);
      } catch (e) { if (!batal) setErr(e.response?.data?.detail || "Ringkasan Penjualan Saya gagal dimuat."); }
    })();
    return () => { batal = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEntity]);

  const daftarUrut = tab === "pesanan" ? URUT_PESANAN : tab === "retur" ? URUT_RETUR : pilihOut === "so" ? URUT_SO : URUT_PEL;
  const urutAktif = daftarUrut.some((o) => o.value === urut) ? urut : daftarUrut[0].value;
  const endpoint = tab === "pesanan" ? "/penjualan-saya/pesanan" : tab === "retur" ? "/penjualan-saya/retur" : "/penjualan-saya/outstanding";
  const params = useMemo(() => ({
    ...(scoped ? { entity_id: selectedEntity } : {}), sort: urutAktif,
    ...(tab === "pesanan" ? { kelompok } : {}), ...(tab === "outstanding" ? { by: pilihOut } : {}),
  }), [scoped, selectedEntity, urutAktif, tab, kelompok, pilihOut]);
  const paged = usePagedList(endpoint, { pageSize: 20, params, search: cari });
  const rows = paged.items || [];
  const jenis = tab === "outstanding" ? pilihOut : tab;
  const kolom = useMemo(() => KOLOM[jenis](perms), [jenis, perms]);
  const uangTersamar = rows.some((r) => r.grand_total === "••••" || r.outstanding === "••••");
  const opsiUrut = daftarUrut.filter((o) => !(o.uang && uangTersamar)).map(({ value, label }) => ({ value, label }));

  // Kelompok status dan hitungannya dari server; di layar jadi satu pilihan (dulu sembilan kartu angka di atas daftar).
  const pilihanKelompok = useMemo(() => {
    const k = ringkas?.kelompok || {};
    return (ringkas?.urutan || []).map((key) => ({ key, label: key === "semua" ? "Semua status" : k[key]?.label || "Lainnya", count: k[key]?.count ?? 0 }));
  }, [ringkas]);
  const ro = ringkas?.outstanding;
  const tabs = TAB.filter((t) => t.key !== "retur" || bolehRetur).map((t) => ({
    ...t, count: t.key === "pesanan" ? ringkas?.kelompok?.semua?.count : t.key === "retur" ? ringkas?.retur?.count
      : ro?.so }));

  return (
    <div className="space-y-3" data-testid="penjualan-saya-view">
      <PageHeader icon={UserRound} title="Penjualan Saya" help={TEKS_BANTU} testId="ps-header" />
      <EntityScopeBanner testId="ps-scope" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="ps-error" />
      <StatusTabs tabs={tabs} value={tab} showZero onChange={(k) => { setTab(k); setCari(""); setUrut(""); }} testIdPrefix="ps-tab" />

      {tab === "outstanding" && ro && (
        <MetricRow testId="ps-ringkas-outstanding" items={[
          { label: "Pesanan bersisa tagihan", value: ro.so, testId: "ps-out-so" },
          { label: "Pelanggan", value: ro.pelanggan, testId: "ps-out-pelanggan" },
          { label: "Sisa tagihan", value: formatCurrency(ro.total), testId: "ps-out-total" },
          { label: "Lewat jatuh tempo", value: ro.terlambat, testId: "ps-out-terlambat" },
        ]} />
      )}

      <ListToolbar testId="ps-toolbar" count={paged.total > 0 ? <span data-testid="ps-count">{paged.total} baris</span> : null}>
        <SearchInput testId="ps-search" placeholder={tab === "outstanding" ? "Cari pelanggan atau nomor pesanan" : "Cari nomor atau pelanggan"}
          value={cari} onChange={setCari} />
        {tab === "pesanan" && pilihanKelompok.length > 0 && (
          <FilterSelect testId="ps-kelompok" ariaLabel="Status pesanan" value={kelompok} onChange={setKelompok} options={pilihanKelompok} />
        )}
        {tab === "outstanding" && (
          <KNSelect data-testid="ps-by" aria-label="Tampilan outstanding" className="field !w-auto min-w-[170px]" value={pilihOut}
            options={[{ value: "so", label: "Per pesanan" }, { value: "pelanggan", label: "Per pelanggan" }]}
            onValueChange={(v) => { setPilihOut(v || "so"); setUrut(""); }} />
        )}
        <KNSelect data-testid="ps-urut" aria-label="Urutan" className="field !w-auto min-w-[200px]" value={urutAktif}
          options={opsiUrut} onValueChange={(v) => setUrut(v || "")} />
      </ListToolbar>

      <ResponsiveTable testId={TABEL[jenis]} what={tab === "retur" ? "retur" : tab === "pesanan" ? "pesanan" : "tagihan"} columns={kolom} rows={rows} rowKey={(r) => r.id || r.order_id || r.customer_id}
        rowTestId={(r) => `ps-row-${tab === "outstanding" ? (pilihOut === "so" ? r.order_id : r.customer_id) : r.id}`}
        loading={paged.loading} error={paged.error} onRetry={paged.refresh} filtered={Boolean(cari.trim()) || (tab === "pesanan" && kelompok !== "semua")}
        onReset={() => { setCari(""); setKelompok("semua"); }} footer={paged.total > 0 ? (
          <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
              loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="ps-pager" label="baris"
              exportConfig={{ columns: tab === "outstanding" && pilihOut === "pelanggan"
                ? [{ key: "customer_name", header: "Pelanggan" }, { key: "so_count", header: "SO" }, { key: "outstanding", header: "Sisa tagihan" },
                  { key: "nearest_due", header: "Jatuh tempo terdekat", type: "date" }] : CSV[tab],
                rows, fetchAll: paged.fetchAll, filename: FILE[tab] }}
              exportSpec={UNDUH[tab] ? { ...UNDUH[tab], label: FILE[tab], search: cari, sort: sortFromParam(urutAktif),
                screenFilter: tab === "pesanan" ? `penjualan_saya:${kelompok}` : "penjualan_saya" } : null} />
        ) : null} />
    </div>
  );
}
