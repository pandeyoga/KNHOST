/**
 * PenjualanSayaView (G4-E, N2-b) — layar "Penjualan Saya": pesanan, retur, dan outstanding MILIK pelaku, satu layar dengan tab
 * di hub Penjualan (view `my-sales`). Sumber: `/api/penjualan-saya/{ringkasan,pesanan,retur,outstanding}` — kepemilikan,
 * status kerja (Keep, Menunggu ACC, …), saring, urut, dan halaman semuanya dikerjakan SERVER; layar tidak menyalin daftar
 * status dan tidak menghitung ulang uang (nominal tersamar tampil "Rp ••••" lewat `formatCurrency`).
 *
 * Pola UI 04 §2.A: kepala satu baris (+ ?), kartu angka = saringan cepat kelompok status, bilah (cari · urut · jumlah),
 * tabel berhalaman. Outstanding: pilihan per SO | per pelanggan; baris co-sales diberi tanda "co-sales" (melihat, tidak menagih).
 */
import { useEffect, useMemo, useState } from "react";
import { Loader2, UserRound } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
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
  { key: "outstanding", label: "Outstanding" },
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
  + "Anda co-sales. Outstanding = sisa tagihan yang Anda tagih (penanggung jawab tagih) atau yang Anda lihat sebagai co-sales. "
  + "Keep = barangnya ada dan ditahan; Pending = barangnya belum ada; Belum diverifikasi Admin Sales = pesanannya belum diperiksa. Pantau seluruh tim di daftar Pesanan (SO).";

function BarisStatus({ r }) {
  return (
    <>
      <StatusBadge status={r.status} domain="order" testId={`ps-status-${r.id}`} />
      {r.sub_status_label && <span className="mt-0.5 block text-fs-12 text-kn-text-2">{r.sub_status_label}</span>}
    </>
  );
}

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
  const uangTersamar = rows.some((r) => r.grand_total === "••••" || r.outstanding === "••••");
  const opsiUrut = daftarUrut.filter((o) => !(o.uang && uangTersamar)).map(({ value, label }) => ({ value, label }));

  const kartu = useMemo(() => {
    const k = ringkas?.kelompok || {};
    return (ringkas?.urutan || []).map((key) => ({
      label: k[key]?.label || key, value: k[key]?.count ?? 0, testId: `ps-kartu-${key}`, active: kelompok === key,
      onClick: () => setKelompok(key),
    }));
  }, [ringkas, kelompok]);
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

      {tab === "pesanan" && kartu.length > 0 && <MetricRow testId="ps-kartu" items={kartu.slice(0, 6)} />}
      {tab === "pesanan" && kartu.length > 6 && (
        <div className="flex flex-wrap gap-2" data-testid="ps-kartu-lain">
          {kartu.slice(6).map((c) => (
            <button key={c.testId} type="button" data-testid={c.testId} onClick={c.onClick} aria-pressed={c.active}
              className={`metric-card text-left ${c.active ? "!border-kn-action ring-1 ring-kn-action" : ""}`}>
              <span className="metric-label">{c.label}</span> <span className="metric-value tabular-nums">{c.value}</span>
            </button>
          ))}
        </div>
      )}
      {tab === "outstanding" && ro && (
        <MetricRow testId="ps-ringkas-outstanding" items={[
          { label: "SO bersisa tagihan", value: ro.so, testId: "ps-out-so" },
          { label: "Pelanggan", value: ro.pelanggan, testId: "ps-out-pelanggan" },
          { label: "Sisa tagihan", value: formatCurrency(ro.total), testId: "ps-out-total" },
          { label: "Lewat jatuh tempo", value: ro.terlambat, testId: "ps-out-terlambat" },
        ]} />
      )}

      <ListToolbar testId="ps-toolbar" count={paged.total > 0 ? <span data-testid="ps-count">{paged.total} baris</span> : null}>
        <SearchInput testId="ps-search" placeholder={tab === "outstanding" ? "Cari pelanggan / nomor SO" : "Cari nomor / pelanggan"}
          value={cari} onChange={setCari} className="min-w-[200px] flex-1 sm:max-w-[300px]" />
        {tab === "outstanding" && (
          <KNSelect data-testid="ps-by" aria-label="Tampilan outstanding" className="field !w-auto min-w-[170px]" value={pilihOut}
            options={[{ value: "so", label: "Per SO" }, { value: "pelanggan", label: "Per pelanggan" }]}
            onValueChange={(v) => { setPilihOut(v || "so"); setUrut(""); }} />
        )}
        <KNSelect data-testid="ps-urut" aria-label="Urutan" className="field !w-auto min-w-[200px]" value={urutAktif}
          options={opsiUrut} onValueChange={(v) => setUrut(v || "")} />
      </ListToolbar>

      <div className="section-card" data-testid="ps-list">
        {paged.error ? (
          <div className="section-pad"><ErrorNotice message={paged.error} onRetry={paged.refresh} testId="ps-list-error" /></div>
        ) : paged.loading && rows.length === 0 ? (
          <div className="section-pad text-fs-13 text-kn-text-2" role="status"><Loader2 size={16} className="spin" /> Memuat…</div>
        ) : rows.length === 0 ? (
          <div className="section-pad text-center text-fs-13 text-kn-text-2" data-testid="ps-empty">
            {cari.trim() ? "Tidak ada yang cocok dengan pencarian." : "Belum ada data untuk Anda di bagian ini."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            {tab === "pesanan" && (
              <table className="data-table head-wrap w-full" data-testid="ps-table-pesanan">
                <thead><tr><th>Nomor</th><th>Pelanggan</th><th>Status</th><th className="text-right">Total</th><th>Dibuat</th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={r.id} data-testid={`ps-row-${r.id}`}>
                    <td className="whitespace-nowrap"><DocLink docType="sales_order" docId={r.id} number={r.number}
                      entityId={r.entity_id} perms={perms} className="font-mono font-semibold" testId={`ps-open-${r.id}`} /></td>
                    <td>{r.customer_name}</td>
                    <td><BarisStatus r={r} /></td>
                    <td className="text-right tabular-nums" data-testid={`ps-total-${r.id}`}>{formatCurrency(r.grand_total)}</td>
                    <td className="whitespace-nowrap">{r.created_at ? formatDate(r.created_at) : "—"}</td>
                  </tr>))}</tbody>
              </table>
            )}
            {tab === "retur" && (
              <table className="data-table head-wrap w-full" data-testid="ps-table-retur">
                <thead><tr><th>Nomor</th><th>Pesanan</th><th>Pelanggan</th><th>Status</th><th>Dibuat</th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={r.id} data-testid={`ps-row-${r.id}`}>
                    <td className="whitespace-nowrap"><DocLink docType="sales_return" docId={r.id} number={r.number}
                      perms={perms} className="font-mono font-semibold" testId={`ps-open-${r.id}`} /></td>
                    <td className="font-mono">{r.order_number || "—"}</td>
                    <td>{r.customer_name}</td>
                    <td><ReturnStatusPill status={r.status} flow={r.flow} goodsStage={r.goods_stage} /></td>
                    <td className="whitespace-nowrap">{r.created_at ? formatDate(r.created_at) : "—"}</td>
                  </tr>))}</tbody>
              </table>
            )}
            {tab === "outstanding" && pilihOut === "so" && (
              <table className="data-table head-wrap w-full" data-testid="ps-table-outstanding-so">
                <thead><tr><th>SO</th><th>Pelanggan</th><th className="text-right">Sisa tagihan</th><th>Jatuh tempo</th><th>Peran</th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={r.order_id || r.id} data-testid={`ps-row-${r.order_id}`}>
                    <td className="whitespace-nowrap"><DocLink docType="sales_order" docId={r.order_id} number={r.order_number}
                      entityId={r.entity_id} perms={perms} className="font-mono font-semibold" testId={`ps-open-${r.order_id}`} /></td>
                    <td>{r.customer_name}</td>
                    <td className="text-right tabular-nums" data-testid={`ps-sisa-${r.order_id}`}>{formatCurrency(r.outstanding)}</td>
                    <td className="whitespace-nowrap">{r.due_date ? formatDate(r.due_date) : "—"}
                      {r.days_late > 0 && <span className="block text-fs-12 text-kn-danger-text">lewat {r.days_late} hari</span>}</td>
                    <td>{r.peran_tagih === "co_sales" ? <StatusBadge tone="neutral" label="Co-sales (melihat)" /> : "Penagih"}</td>
                  </tr>))}</tbody>
              </table>
            )}
            {tab === "outstanding" && pilihOut === "pelanggan" && (
              <table className="data-table head-wrap w-full" data-testid="ps-table-outstanding-pelanggan">
                <thead><tr><th>Pelanggan</th><th className="text-right">SO</th><th className="text-right">Sisa tagihan</th>
                  <th>Jatuh tempo terdekat</th><th>Terlambat</th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={r.customer_id || r.customer_name || r.id} data-testid={`ps-row-${r.customer_id}`}>
                    <td>{r.customer_name}</td>
                    <td className="text-right tabular-nums">{r.so_count}</td>
                    <td className="text-right tabular-nums" data-testid={`ps-sisa-${r.customer_id}`}>{formatCurrency(r.outstanding)}</td>
                    <td className="whitespace-nowrap">{r.nearest_due ? formatDate(r.nearest_due) : "—"}</td>
                    <td>{r.max_days_late > 0 ? `${r.overdue_count} SO · maks ${r.max_days_late} hari` : "—"}</td>
                  </tr>))}</tbody>
              </table>
            )}
          </div>
        )}
        {!paged.error && paged.total > 0 && (
          <div className="px-3 pb-3">
            <PaginationBar page={paged.page} pageSize={paged.pageSize} total={paged.total} hasMore={paged.hasMore}
              loading={paged.loading} onPrev={paged.prev} onNext={paged.next} testId="ps-pager" label="baris"
              exportConfig={{ columns: tab === "outstanding" && pilihOut === "pelanggan"
                ? [{ key: "customer_name", header: "Pelanggan" }, { key: "so_count", header: "SO" }, { key: "outstanding", header: "Sisa tagihan" },
                  { key: "nearest_due", header: "Jatuh tempo terdekat", type: "date" }] : CSV[tab],
                rows, fetchAll: paged.fetchAll, filename: FILE[tab] }}
              exportSpec={UNDUH[tab] ? { ...UNDUH[tab], label: FILE[tab], search: cari, sort: sortFromParam(urutAktif),
                screenFilter: tab === "pesanan" ? `penjualan_saya:${kelompok}` : "penjualan_saya" } : null} />
          </div>
        )}
      </div>
    </div>
  );
}
