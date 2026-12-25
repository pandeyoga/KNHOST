/**
 * StockAnalyticsView — Analitik Stok: ringkasan di atas (nilai, kelas laju jual, umur), lalu semua barang dalam tabel berhalaman.
 * Klik satu kelas = saring tabelnya; klik satu barang = rinciannya. Kelas dihitung server (K-05) dari moving average penjualan,
 * diperingkat per satuan. 07-G1 — nilai persediaan (turunan harga pokok) disembunyikan server untuk yang tanpa izinnya.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Info, Minus, TrendingDown, TrendingUp } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { AngkaPendukung, BilahMaju, Kotak, Pesan, angka } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { formatCurrency, formatQty, formatDecimal } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";

const fmt = new Intl.NumberFormat("id-ID");
const fmtQty = formatQty;
const rupiah = (v) => formatCurrency(Math.round(v || 0));
// K-05 (keputusan pemilik 26 Okt) — coverage TIDAK menentukan kelas; nilai ekstrem dibatasi tampilannya
// (angka hari asli tetap di tooltip). Dulu "2.708.316,9 hr" ditulis apa adanya.
export function fmtCoverage(days, cap = 365) {
  if (days == null) return null;
  if (days > cap) return `> ${fmt.format(cap)} hari`;
  return `${fmtQty(days)} hari`;
}
// Moving average per hari: kecil-kecil tetap terbaca ("< 0,01"), bukan "0".
export function fmtMa(v) {
  const n = Number(v) || 0;
  if (n <= 0) return "0";
  if (n < 0.01) return "< 0,01";
  return n.toLocaleString("id-ID", { maximumFractionDigits: n < 10 ? 2 : 1 });
}
function fmtSinceSale(days) {
  if (days == null) return null;
  if (days <= 0) return "hari ini";
  if (days === 1) return "kemarin";
  return `${fmt.format(days)} hari lalu`;
}
const unitText = (u) => u || "(satuan belum diisi)";

// K-05 — lima kelas laju jual (label dari server bila ada; ini cadangan & nadanya).
export const CLASS_META = {
  best: { label: "Best seller", tone: "success" },
  normal: { label: "Normal", tone: "info" },
  slow: { label: "Slow moving", tone: "warning" },
  dead: { label: "Tidak bergerak", tone: "danger" },
  new: { label: "Baru", tone: "special" },
};
const CLASS_KEYS = ["best", "normal", "slow", "dead", "new"];
const TREND_META = {
  naik: { label: "Naik", icon: TrendingUp, kelas: "text-kn-success-text" },
  turun: { label: "Turun", icon: TrendingDown, kelas: "text-kn-danger-text" },
  stabil: { label: "Tetap", icon: Minus, kelas: "text-kn-text-2" },
};

function ClassBadge({ cls, labels }) {
  const m = CLASS_META[cls] || CLASS_META.normal;
  return <StatusBadge tone={m.tone} label={labels?.[cls] || m.label} testId={`sa-class-${cls}`} />;
}

function Tren({ r }) {
  const tm = TREND_META[r.trend];
  if (!tm) return "—";
  return <span className={`inline-flex items-center gap-1 ${tm.kelas}`} data-testid={`sa-trend-${r.product_id}`}><tm.icon size={14} aria-hidden="true" /> {tm.label}</span>;
}

const lajuJual = (r) => <span data-testid={`sa-ma-${r.product_id}`}>{fmtMa(r.ma_daily)} {unitText(r.unit)}/hari</span>;
const cukupUntuk = (r, capDays) => (r.days_of_supply == null ? <span className="text-kn-text-2">tanpa penjualan</span>
  : <span data-testid={`sa-cover-${r.product_id}`} title={`${fmtQty(r.days_of_supply)} hari`}>{fmtCoverage(r.days_of_supply, capDays)}</span>);
const terjualTerakhir = (r) => (r.days_since_sale == null ? <span className="text-kn-text-2">belum pernah</span> : fmtSinceSale(r.days_since_sale));

/** Jendela rincian satu barang: semua angka laju jual, peringkat, dan gudangnya. */
function RincianBarang({ r, labels, w, th, capDays, hideValue, onClose }) {
  const hariTren = th.trend_window_days ?? 30;
  return (
    <DetailPopup open onClose={onClose} title={r.product_name} subtitle={r.sku} badges={<ClassBadge cls={r.classification} labels={labels} />} testId="sa-detail">
      <AngkaPendukung items={[
        { nama: "Stok fisik", nilai: r.stock_out ? "Stok habis" : `${fmtQty(r.on_hand_qty)} ${unitText(r.unit)}` },
        !hideValue && { nama: "Nilai persediaan", nilai: rupiah(r.value) },
        { nama: "Cukup untuk", nilai: cukupUntuk(r, capDays) },
        { nama: `Terjual ${w} hari`, nilai: `${fmtQty(r.sold_qty_window)} ${unitText(r.unit)}` },
        { nama: `Rata-rata ${w} hari`, nilai: `${fmtMa(r.ma_daily)} ${unitText(r.unit)}/hari` },
        { nama: `Rata-rata ${hariTren} hari`, nilai: `${fmtMa(r.ma_trend_daily)} ${unitText(r.unit)}/hari` },
        { nama: "Peringkat laju jual", testId: `sa-pct-${r.product_id}`, nilai: r.percentile == null
          ? (r.classification === "new" ? "Belum diperingkat" : "—") : `P${fmt.format(Math.round(r.percentile))} dari ${fmt.format(r.rank_group_size || 0)} SKU ${unitText(r.unit)}`,
        ket: r.percentile == null ? "" : "100 = paling laku di antara barang bersatuan sama" },
        { nama: "Terjual terakhir", nilai: terjualTerakhir(r) },
        r.category && { nama: "Kategori", nilai: r.category },
      ]} />
      <p className="mt-4 text-fs-12 text-kn-text-2">Gudang</p>
      <p className="text-fs-14">{r.warehouses?.length ? r.warehouses.join(", ") : "Tidak ada stok di gudang mana pun"}</p>
    </DetailPopup>
  );
}

/** K-05 — dasar metode klasifikasi, ditulis singkat untuk pemilik/pembaca layar. */
export function MethodNote({ th = {}, method = {} }) {
  const w = th.velocity_window_days ?? 90;
  const groups = method.rank_groups || [];
  return (
    <details data-testid="sa-method" className="border-y border-kn-divider py-3 text-fs-13 text-kn-text">
      <summary className="flex cursor-pointer select-none items-center gap-1.5 font-semibold text-kn-action">
        <Info size={14} aria-hidden="true" /> Cara menentukan kelas: rata-rata penjualan {w} hari, dibandingkan antarbarang bersatuan sama
      </summary>
      <ul className="mt-2 list-disc space-y-1 pl-5" data-testid="sa-method-body">
        <li><b>Ukuran laju jual</b> = rata-rata jumlah terjual per hari selama {w} hari terakhir,
          dalam satuan dasar barang, dari pesanan penjualan yang berjalan (tanpa batal, draf, kedaluwarsa, ditolak, dan
          tanpa pesanan sample). Rata-rata {th.trend_window_days ?? 30} hari ditampilkan untuk arah tren (naik/turun bila
          berbeda lebih dari {formatDecimal(th.trend_band_pct ?? 10)}%).</li>
        <li><b>Peringkat</b> = urutan di antara SKU yang terjual <b>pada satuan yang sama</b> — yard, meter, dan kg
          tidak dibandingkan. <b>Best seller</b> = {formatDecimal(th.best_seller_pct ?? 20)}% teratas, <b>Slow moving</b> = {formatDecimal(th.slow_moving_pct ?? 20)}% terbawah,
          sisanya <b>Normal</b>.</li>
        <li><b>Tidak bergerak</b> = punya stok tetapi tidak terjual sama sekali dalam {w} hari.
          <b> Baru</b> = SKU berumur kurang dari {th.new_sku_age_days ?? 90} hari (sejak produk dibuat, roll pertama, atau
          penjualan pertama — mana yang paling awal); tidak diperingkat supaya tidak dinilai tidak adil.</li>
        <li><b>Cukup untuk</b> = stok fisik dibagi rata-rata terjual per hari — ditampilkan terpisah dan <b>tidak</b> menentukan
          kelas; di atas {th.coverage_cap_days ?? 365} hari ditulis “&gt; {th.coverage_cap_days ?? 365} hari”.</li>
        <li><b>Dasar metode:</b> analisis ABC/Pareto (sebagian kecil SKU menyumbang sebagian besar penjualan) dan
          pengelompokan cepat, lambat, dan tidak bergerak (FSN) yang baku dalam pengelolaan persediaan; rata-rata dipakai
          sebagai ukuran laju permintaan karena meredam lonjakan pesanan harian.</li>
        <li><b>Cakupan:</b> kelas dihitung atas seluruh SKU badan usaha; saringan gudang & kategori hanya menyaring
          tampilan.{groups.length > 0 && <> Diperingkat: {groups.map((g) => `${unitText(g.unit)} ${fmt.format(g.ranked)} SKU`).join(" · ")}.</>}
          {" "}Ambang diatur di Pengaturan › Gudang, Pembelian &amp; Produksi › Aturan Gudang &amp; Mutu.</li>
      </ul>
    </details>
  );
}

const kolomCsv = (labels, tanpaNilai) => [
  { key: "sku", header: "SKU" }, { key: "product_name", header: "Barang" }, { key: "category", header: "Kategori" }, { header: "Kelas", get: (r) => labels[r.classification] || CLASS_META[r.classification]?.label || "" },
  { key: "on_hand_qty", header: "Stok fisik", type: "num" }, { key: "unit", header: "Satuan" }, !tanpaNilai && { key: "value", header: "Nilai", type: "num" },
  { key: "ma_daily", header: "Terjual rata-rata per hari", type: "num" }, { key: "trend", header: "Tren" }, { key: "days_of_supply", header: "Cukup untuk (hari)", type: "num" },
  { key: "days_since_sale", header: "Terjual terakhir (hari lalu)", type: "num" }, { header: "Gudang", get: (r) => (r.warehouses || []).join(", ") },
].filter(Boolean);

export default function StockAnalyticsView({ selectedEntity }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [warehouses, setWarehouses] = useState([]);
  const [warehouseId, setWarehouseId] = useState("all");
  const [category, setCategory] = useState("all");
  const [classFilter, setClassFilter] = useState("all");
  const [buka, setBuka] = useState(null);

  useEffect(() => {
    axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = { entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "all" };
      if (warehouseId !== "all") params.warehouse_id = warehouseId;
      if (category !== "all") params.category = category;
      const r = await axios.get(`${API}/inventory/stock-analytics`, { params });
      setData(r.data);
    } catch (e) {
      setError(e.response?.data?.detail || e.message || "Gagal memuat Analitik Stok");
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, warehouseId, category]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  const memuat = loading && !data;
  const summary = data?.summary || {};
  const byClass = summary.by_class || {};
  const rows = useMemo(() => data?.rows || [], [data]);
  const th = data?.thresholds || {};
  const method = data?.method || {};
  const labels = method.class_labels || {};
  const w = th.velocity_window_days ?? 90;
  const capDays = th.coverage_cap_days ?? 365;
  const valueHidden = summary.value_hidden === true;

  // Pilihan kategori diingat dari muatan tanpa saringan kategori, supaya tetap lengkap sesudah satu kategori dipilih.
  const [kategori, setKategori] = useState([]);
  useEffect(() => { if (category === "all" && data) setKategori([...new Set(rows.map((r) => r.category).filter(Boolean))].sort()); }, [rows, category, data]);

  const terpilih = useMemo(() => (classFilter === "all" ? rows : rows.filter((r) => r.classification === classFilter)), [rows, classFilter]);
  const d = useDaftarLokal(terpilih, ["sku", "product_name"], { pageSize: 25, reset: `${classFilter}|${warehouseId}|${category}|${selectedEntity}` });
  const saring = classFilter !== "all" || !!d.q;

  const arti = {
    best: `${formatDecimal(th.best_seller_pct ?? 20)}% teratas di satuannya`,
    normal: "Di antara Best seller dan Slow moving",
    slow: `${formatDecimal(th.slow_moving_pct ?? 20)}% terbawah yang masih terjual`,
    dead: `Ada stok, tidak terjual ${w} hari`,
    new: `Berumur di bawah ${th.new_sku_age_days ?? 90} hari`,
  };
  const kelas = CLASS_KEYS.map((c) => ({ key: c, nama: labels[c] || CLASS_META[c].label, count: byClass[c]?.count ?? 0, value: byClass[c]?.value || 0 }));
  const umur = summary.aging_buckets || [];
  const puncakUmur = Math.max(...umur.map((b) => b.value || 0), 0);

  return (
    <div data-testid="stock-analytics-view" className="view-container">
      <ErrorNotice message={error} onRetry={load} testId="sa-error" />
      <MetricRow testId="sa-angka" items={[
        { testId: "sa-kpi-total-value", label: "Nilai persediaan", value: angka(memuat, valueHidden ? "—" : rupiah(summary.total_on_hand_value)),
          hint: valueHidden ? "Hanya untuk pemegang akses harga pokok" : memuat ? "" : `Termasuk biaya angkut dan impor ${rupiah(summary.total_landed_value)}` },
        { testId: "sa-kpi-sku", label: "Barang dianalisis", value: angka(memuat, fmt.format(summary.sku_count ?? 0)), hint: "SKU yang punya stok atau pernah terjual" },
        { testId: "sa-kpi-stockout", label: "Stok habis", value: angka(memuat, fmt.format(summary.stock_out_skus ?? 0)), hint: `SKU laku dalam ${w} hari, stoknya nol` },
        { testId: "sa-kpi-never", label: "Belum pernah terjual", value: angka(memuat, fmt.format(summary.never_sold_skus ?? 0)), hint: "SKU" },
      ]} />

      <div className={`mb-4 grid gap-4 ${valueHidden ? "" : "lg:grid-cols-[3fr_2fr]"}`}>
        <Kotak judul="Kelas laju jual" testId="sa-kelas" buka={classFilter !== "all" ? { label: "Tampilkan semua kelas", testId: "sa-kelas-semua", onClick: () => setClassFilter("all") } : undefined}>
          <ResponsiveTable testId="sa-kelas-tabel" rows={memuat ? [] : kelas} loading={memuat} rowKey="key" what="kelas" activeKey={classFilter} rowTestId={(c) => `sa-kpi-${c.key}`}
            onRowClick={(c) => setClassFilter(classFilter === c.key ? "all" : c.key)}
            columns={[
              { key: "nama", header: "Kelas", mobile: "title", render: (c) => <StatusBadge tone={CLASS_META[c.key].tone} label={c.nama} /> },
              { key: "arti", header: "Artinya", mobile: "subtitle", render: (c) => <span className="text-kn-text-2">{arti[c.key]}</span> },
              { key: "count", header: "Barang", align: "right", mobile: "badge", render: (c) => `${fmt.format(c.count)} SKU` },
              !valueHidden && { key: "value", header: "Nilai", align: "right", mobile: "amount", render: (c) => <span className="font-semibold">{rupiah(c.value)}</span> },
            ].filter(Boolean)} />
        </Kotak>
        {!valueHidden && (
          <Kotak judul="Umur persediaan" testId="sa-umur" bantuan="Dihitung dari hari sejak barang masuk gudang.">
            {memuat ? <Pesan>Memuat umur persediaan…</Pesan> : puncakUmur === 0 ? <Pesan>Belum ada nilai persediaan untuk dihitung umurnya.</Pesan> : (
              <ul className="grid gap-3">
                {umur.map((b) => (
                  <li key={b.bucket} className="grid grid-cols-[96px_minmax(0,1fr)_auto] items-center gap-3 text-fs-13">
                    <span>{b.bucket} hari</span>
                    <BilahMaju persen={puncakUmur ? ((b.value || 0) / puncakUmur) * 100 : 0} />
                    <span className="min-w-[112px] text-right font-semibold tabular-nums">{rupiah(b.value)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Kotak>
        )}
      </div>

      <ListToolbar testId="sa-toolbar" count={data ? `${fmt.format(d.shown.length)} barang` : null}>
        <SearchInput testId="sa-search" value={d.q} onChange={d.setQ} placeholder="Cari SKU atau nama barang" />
        <FilterSelect testId="sa-class-filter" ariaLabel="Kelas" value={classFilter} onChange={setClassFilter}
          options={[{ key: "all", label: "Semua kelas" }, ...kelas.map((c) => ({ key: c.key, label: c.nama, count: c.count }))]} />
        <FilterSelect testId="sa-warehouse-filter" ariaLabel="Gudang" value={warehouseId} onChange={setWarehouseId}
          options={[{ key: "all", label: "Semua gudang" }, ...warehouses.map((g) => ({ key: g.id, label: g.name }))]} />
        <FilterSelect testId="sa-category-filter" ariaLabel="Kategori" value={category} onChange={setCategory}
          options={[{ key: "all", label: "Semua kategori" }, ...kategori.map((c) => ({ key: c, label: c }))]} />
      </ListToolbar>
      {warehouseId !== "all" && (
        <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="sa-wh-note">
          Stok, nilai, dan "cukup untuk" memakai stok gudang ini; laju jual dan kelas tetap dari penjualan seluruh PT. Barang yang stoknya habis hanya tampil tanpa saringan gudang.
        </p>
      )}
      <ResponsiveTable testId="sa" rowKey="product_id" rows={d.pageRows} loading={memuat} what="barang" onRowClick={setBuka} activeKey={buka?.product_id}
        filtered={saring} onReset={() => { d.setQ(""); setClassFilter("all"); }}
        empty={saring ? "Tidak ada barang sesuai kelas atau pencarian ini." : "Belum ada barang untuk dianalisis."}
        columns={[
          { key: "product_name", header: "Barang", mobile: "title", lebar: 210, render: (r) => <span className="font-semibold" title={r.product_name}>{r.product_name}</span> },
          { key: "sku", header: "SKU", mobile: "subtitle", lebar: 170, render: (r) => <span title={r.sku}>{r.sku}</span> },
          { key: "classification", header: "Kelas", mobile: "badge", render: (r) => <ClassBadge cls={r.classification} labels={labels} /> },
          { key: "on_hand", header: "Stok fisik", align: "right", render: (r) => (r.stock_out ? <span className="font-semibold text-kn-danger-text" data-testid={`sa-stockout-${r.product_id}`}>stok habis</span> : `${fmtQty(r.on_hand_qty)} ${unitText(r.unit)}`) },
          !valueHidden && { key: "value", header: "Nilai", align: "right", mobile: "amount", render: (r) => <span className="font-semibold">{rupiah(r.value)}</span> },
          { key: "ma", header: `Terjual per hari (${w} hari)`, align: "right", render: lajuJual },
          { key: "trend", header: "Tren", render: (r) => <Tren r={r} /> },
          { key: "cover", header: "Cukup untuk", align: "right", render: (r) => cukupUntuk(r, capDays) },
        ].filter(Boolean)}
        footer={d.shown.length > 0 && <PaginationBar {...d.pager} label="barang" testId="sa-pager"
            exportConfig={{ columns: kolomCsv(labels, valueHidden), rows: d.pageRows, fetchAll: async () => d.shown, filename: "analitik-stok" }} />} />

      <div className="mt-4"><MethodNote th={th} method={method} /></div>
      {buka && <RincianBarang r={buka} labels={labels} w={w} th={th} capDays={capDays} hideValue={valueHidden} onClose={() => setBuka(null)} />}
    </div>
  );
}
