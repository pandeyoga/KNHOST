/**
 * MovementReport — ADAPTASI P2 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.3): tab
 * "Mutasi" Operasi Gudang › Stok, ditingkatkan dari daftar 60 baris (`LedgerTable` lama) menjadi Laporan Mutasi.
 *
 *  · Saringan: periode (tanggal buku WIB, bawaan bulan berjalan), produk, lot, arah, jenis (katalog server), ringkasan
 *    per produk/gudang/lot. Gudang & kata cari (nomor roll / dokumen / lot) = bilah atas layar Stok. PT & lokasi kerja
 *    mengikuti bilah atas aplikasi (server: `entity_ctx` + `location_view`).
 *  · Ringkasan: saldo awal, masuk, keluar, ganti varian grade (KODE Task 7 — pindah varian: saldo produk berpindah,
 *    stok gudang tetap; bukan masuk/keluar), saldo akhir (qty & roll), dalam perjalanan, selisih buku. Klik baris →
 *    Kartu Stok (`StockCardPanel`) segmen itu.
 *  · Peringatan server (`SELISIH_BUKU`, `JENIS_TAK_DIKENAL`, …) tampil sebagai pita — angka tidak disembunyikan.
 *    G5-D: ringkasan dimuat per halaman menurut SKU ("Muat berikutnya" = `sesudah`), pemeriksaan seluruh buku (jumlah baris,
 *    selisih, jenis tak dikenal) dibaca SESUDAH halaman pertama tampil; berkas Excel tetap berisi semua baris.
 *  · Rincian berhalaman di server ("Muat berikutnya" = `skip`), terbaru dulu: waktu, jenis, dokumen (pratinjau), roll,
 *    lot, qty bertanda, asal → tujuan, pelaku. Unduh: Excel ringkasan (server) dan Unduh ▾ rincian (Pusat Export).
 * Semua angka & tanda dari server (`movement_report_service`) — layar tidak menjumlah mutasi sendiri.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, FileSpreadsheet } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatDate, formatDateTime, todayWib } from "../../../utils/formatters";
import { buildCsv, csvFilename, downloadCsv } from "../../../utils/csvExport";
import { qtyDualRootCsvColumns } from "../../../utils/qtyDualCsv";
import { fileNameFromDisposition } from "../../../utils/exportSpec";
import DetailModal from "../../../components/DetailModal";
import KNSelect from "../../../components/KNSelect";
import Button from "../../../components/Button";
import DateRangeFilter from "../../../components/DateRangeFilter";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import ErrorNotice from "../../../components/ErrorNotice";
import ExportMenu from "../../../components/ExportMenu";
import QtyDual, { rollsText } from "../../../components/QtyDual";
import DocLink from "../../documents/preview/DocLink";
import { useLive, LIVE_HEAVY_MIN_MS } from "../../../hooks/useLive";
import { liveLimit, useLoadTurn } from "../../../hooks/useLiveList";
import { LIVE_TOPICS_WMS } from "../liveWmsTopics";
import useMovementTypes, { movementTypeOptions } from "./useMovementTypes";
import { formatQty, movTone, CounterpartyBadge, teksLot } from "./inventoryConstants";
import StockCardPanel from "./StockCardPanel";
import ProductSelect from "../../../components/ProductSelect";
import { useEntityScope } from "../../../context/EntityScopeContext";

const PAGE = 50;
const MAX_LIMIT = 200;      // = batas `limit` server per permintaan
const MAX_RELOAD = 2000;    // muat ulang diam: baris "Muat berikutnya" yang sudah tampil dipertahankan s.d. batas ini
const RINGKAS = 25;         // baris ringkasan per halaman
const RINGKAS_MAX = 500;    // = batas `baris` server per permintaan
const ROWS_URL = `${API}/inventory/movement-report/rows`;
const SUMMARY_URL = `${API}/inventory/movement-report/summary`;

/** Rincian `jumlah` baris teratas — dipecah per `MAX_LIMIT` (batas server), digabung tanpa baris ganda. */
async function muatBaris(params, jumlah) {
  const bagian = [];
  for (let skip = 0; skip < jumlah; skip += MAX_LIMIT) bagian.push({ skip, limit: Math.min(MAX_LIMIT, jumlah - skip) });
  const res = await Promise.all(bagian.map((b) => axios.get(ROWS_URL, { params: { ...params, ...b } })));
  const seen = new Set();
  const rows = res.flatMap((r) => r.data?.rows || []).filter((m) => (seen.has(m.id) ? false : seen.add(m.id)));
  return { rows, total: Number(res[0]?.data?.total) || 0, peringatan: res[0]?.data?.peringatan || [] };
}
export const ARAH_OPTIONS = [
  { value: "", label: "Semua arah" }, { value: "masuk", label: "Masuk" }, { value: "keluar", label: "Keluar" },
  { value: "pindah", label: "Pindah, saldo tetap" }, { value: "non_fisik", label: "Pencatatan saja" },
];
const PER_OPTIONS = [
  { value: "produk", label: "Per barang" }, { value: "gudang", label: "Per gudang" },
  { value: "lot", label: "Per lot" },
];
/** Awal bulan berjalan WIB (`YYYY-MM-01`). */
export const awalBulanWib = () => `${todayWib().slice(0, 8)}01`;
const signed = (v) => `${Number(v) > 0 ? "+" : ""}${formatQty(v)}`;
/** Saringan lot untuk Unduh (Pusat Export) = kode lot yang SAMA dengan yang dipakai layar: server menerjemahkan teks lot
 *  staf ke kode ERP (`lot_kode`, teks aslinya di depan). Belum ada terjemahan untuk teks ini → kesamaan teks saja.
 *  B-8: pindah lot (koreksi roll) tercatat di lot tujuan dan menyimpan kode lot asal → baris yang sama dengan layar =
 *  `lot` ATAU `from_lot_code`. */
export const lotFilter = (teks, kode) => {
  const [cmp, nilai] = Array.isArray(kode) && kode.length > 1 && kode[0] === teks ? ["in", kode] : ["eq", teks];
  return { op: "or", items: [["lot", cmp, nilai], ["from_lot_code", cmp, nilai]] };
};

// Unduh CSV kolom-layar (baris yang sudah dimuat) — kolom Roll & Jumlah lewat helper bersama (INV-QTY-01).
const CSV_COLUMNS = [
  { key: "timestamp", header: "Waktu", type: "datetime" },
  { key: "tanggal", header: "Tanggal buku" },
  { key: "label", header: "Jenis" },
  { key: "dokumen", header: "Dokumen" },
  { key: "roll_no", header: "Roll" },
  { key: "lot_label", header: "Lot label/Excel" },
  { key: "lot", header: "Lot ERP" },
  ...qtyDualRootCsvColumns({ rollHeader: "Jumlah roll", measureHeader: "Qty (bertanda)" }),
  { key: "dari", header: "Dari" },
  { key: "ke", header: "Ke" },
  { key: "pelaku", header: "Pelaku" },
  { key: "sku", header: "SKU" },
  { key: "warehouse_name", header: "Gudang" },
];

function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Tombol "Muat berikutnya" di kaki tabel (halaman berikutnya dimuat server). */
const Berikutnya = ({ sibuk, onClick, testId, teks }) => (
  <div className="mt-2 text-center">
    <Button kecil testId={testId} disabled={sibuk} onClick={onClick}>{sibuk ? "Memuat…" : teks}</Button>
  </div>
);
const Kosong = () => <span className="text-kn-text-2">Tidak ada</span>;
const beda = (v) => Math.abs(Number(v) || 0) > 0.01;

function SummaryTable({ data, jumlah, loading, error, onRetry, per, selected, onSelect, onMore, moreBusy }) {
  const rows = data?.rows || [];
  const kunci = (r) => `${r.product_id}|${r.warehouse_id || ""}|${r.lot || ""}`;
  // Kolom yang jarang berisi hanya tampil bila ada barisnya yang berisi: satu baris per produk tetap muat.
  const ada = (k) => rows.some((r) => beda(r[k]));
  return (
    <ResponsiveTable halaman={false} testId="mutasi-ringkasan" rows={rows} rowKey={kunci} rowTestId={(r, i) => `mutasi-ringkasan-${i}`} loading={loading}
      error={error} onRetry={onRetry} what="mutasi" empty="Tidak ada mutasi di periode ini." onRowClick={onSelect}
      activeKey={selected ? kunci(selected) : undefined}
      footer={data?.lanjut && rows.length > 0 ? (
        <Berikutnya testId="mutasi-ringkasan-berikutnya" sibuk={moreBusy} onClick={onMore}
          teks={`Muat berikutnya (${formatQty(rows.length)}${jumlah === null ? "" : ` dari ${formatQty(jumlah)}`})`} />) : null}
      columns={[
        { key: "sku", header: "Barang", mobile: "title", lebar: 220,
          render: (r) => <span title={`${r.sku || "Tanpa SKU"} · ${r.product_name || ""}`}><b>{r.sku || "Tanpa SKU"}</b> <span className="text-kn-text-2">{r.product_name}</span></span> },
        per === "gudang" && { key: "warehouse_name", header: "Gudang", mobile: "subtitle", lebar: 160 },
        per === "lot" && { key: "lot", header: "Lot", mobile: "subtitle", lebar: 200,
          render: (r, i) => <span data-testid={`mutasi-ringkasan-lot-${i}`}>{teksLot(r.lot, r.lot_label) || "Tanpa lot"}</span> },
        { key: "saldo_awal", header: "Saldo awal", align: "right", render: (r) => <QtyDual rolls={r.roll_awal} measure={r.saldo_awal} unit={r.unit} /> },
        { key: "masuk", header: "Masuk", align: "right", render: (r) => <span className="text-kn-success-text">{signed(r.masuk)}</span> },
        { key: "keluar", header: "Keluar", align: "right", render: (r) => (r.keluar ? <span className="text-kn-danger-text">−{formatQty(r.keluar)}</span> : "0") },
        ada("pindah") && { key: "pindah", header: <span title="Pindah rak atau potong, saldo tetap">Pindah</span>, mobileLabel: "Pindah", align: "right", render: (r) => formatQty(r.pindah) },
        ada("ganti_varian") && { key: "ganti_varian", header: <span title="Roll ganti grade, stok gudang tetap">Ganti grade</span>, mobileLabel: "Ganti grade", align: "right",
          render: (r, i) => <span data-testid={`mutasi-ringkasan-varian-${i}`}>{signed(r.ganti_varian || 0)}</span> },
        { key: "saldo_akhir", header: "Saldo akhir", align: "right", mobile: "amount",
          render: (r, i) => <b data-testid={`mutasi-ringkasan-akhir-${i}`}><QtyDual rolls={r.roll_akhir} measure={r.saldo_akhir} unit={r.unit} /></b> },
        ada("dalam_perjalanan") && { key: "dalam_perjalanan", header: <span title="Belum termasuk saldo">Di jalan</span>, mobileLabel: "Di jalan", align: "right", render: (r) => formatQty(r.dalam_perjalanan) },
        ada("selisih_buku") && { key: "selisih_buku", header: <span title="Saldo menurut mutasi dikurangi roll yang ada sekarang">Selisih</span>, mobileLabel: "Selisih", align: "right",
          render: (r, i) => <span data-testid={`mutasi-ringkasan-selisih-${i}`} className={beda(r.selisih_buku) ? "font-semibold text-kn-warning-text" : ""}>{formatQty(r.selisih_buku)}</span> },
      ].filter(Boolean)}
      actions={(r) => <Button jenis="teks" kecil testId={`mutasi-kartu-${rows.indexOf(r)}`} onClick={() => onSelect(r)}>Kartu stok</Button>} />
  );
}

function RowsTable({ rows, total, loading, error, onRetry, filtered, onReset, onMore, moreBusy, perms, types }) {
  return (
    <ResponsiveTable halaman={false} testId="mutasi-rincian" rows={rows} rowKey="id" rowTestId={(m) => `mutasi-row-${m.id}`} loading={loading} error={error}
      onRetry={onRetry} filtered={filtered} onReset={onReset} what="mutasi" empty="Belum ada mutasi." cardFields={3}
      footer={rows.length < total ? (
        <Berikutnya testId="mutasi-muat-berikutnya" sibuk={moreBusy} onClick={onMore} teks={`Muat berikutnya (${formatQty(rows.length)} dari ${formatQty(total)})`} />) : null}
      columns={[
        { key: "timestamp", header: "Waktu", mobile: "subtitle",
          render: (m) => <span title={m.tanggal ? `Tanggal buku ${formatDate(m.tanggal)}` : undefined}>{formatDateTime(m.timestamp)}</span> },
        { key: "label", header: "Jenis", mobile: "badge", lebar: 145, render: (m) => {
          const tone = movTone(m.ganti_varian ? "pindah" : (m.arah || types[m.movement_type]?.arah));
          return (
            <span className="inline-flex items-center gap-1.5" title={m.fisik ? undefined : "Tidak mengubah saldo"}>
              <span className={`font-semibold ${tone.color}`} data-testid={`mutasi-row-jenis-${m.id}`} data-movement-type={m.movement_type}>{m.label}</span>
              {m.ganti_varian && <span className="text-kn-text-2" data-testid={`mutasi-row-varian-${m.id}`}>stok gudang tetap</span>}
              <CounterpartyBadge movement={m} />
            </span>
          );
        } },
        { key: "dokumen", header: "Dokumen", lebar: 140, render: (m) => (
          <span data-testid={`mutasi-row-dok-${m.id}`}>
            {m.dokumen ? (
              <DocLink docType={m.dokumen_link?.doc_type} docId={m.dokumen_link?.doc_id} number={m.dokumen} link={m.dokumen_link} perms={perms}
                testId={`mutasi-row-doklink-${m.id}`} className={m.dokumen_hilang ? "italic text-kn-warning-text" : ""} />
            ) : <Kosong />}
          </span>) },
        { key: "sku", header: "Barang", mobile: "title", lebar: 130, render: (m) => <b title={m.product_name || undefined}>{m.sku || "Barang di luar daftar"}</b> },
        { key: "roll_no", header: "Roll dan lot", lebar: 145, render: (m) => [m.roll_no, m.lot ? `lot ${teksLot(m.lot, m.lot_label)}` : ""].filter(Boolean).join(", ") || <Kosong /> },
        { key: "quantity", header: "Jumlah", align: "right", mobile: "amount", render: (m) => (
          <b className={Number(m.quantity) < 0 ? "text-kn-danger-text" : "text-kn-success-text"} title={rollsText(m.qty_rolls) || undefined}>{signed(m.quantity)} {m.unit}</b>) },
        { key: "dari", header: "Dari dan ke", lebar: 150, render: (m) => (m.dari || m.ke
          ? <span className="inline-flex items-center gap-1">{m.dari || "luar"}<ArrowRight size={12} aria-label="ke" />{m.ke || "luar"}</span>
          : m.warehouse_name || <Kosong />) },
        { key: "pelaku", header: "Oleh", lebar: 90, render: (m) => m.pelaku || "Sistem" },
      ]} />
  );
}

export default function MovementReport({ warehouseId = "", search = "", perms = {}, refreshKey = 0 }) {
  const [dari, setDari] = useState(awalBulanWib);
  const [sampai, setSampai] = useState(todayWib);
  const [productId, setProductId] = useState("");
  const [lot, setLot] = useState("");
  const [arah, setArah] = useState("");
  const [jenis, setJenis] = useState("");
  const [per, setPer] = useState("produk");
  const [cari, setCari] = useState(search);
  const [summary, setSummary] = useState(null);
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [periksa, setPeriksa] = useState(null);      // jumlah baris & peringatan seluruh buku — menyusul
  const [loading, setLoading] = useState({ ringkas: true, rincian: true });
  const [error, setError] = useState({});            // galat MUAT per tabel
  const [actionError, setActionError] = useState(""); // galat aksi (muat berikutnya, unduh)
  const [moreBusy, setMoreBusy] = useState("");      // "ringkas" | "rincian" yang sedang memuat halaman berikutnya
  const [xlsxBusy, setXlsxBusy] = useState(false);
  const [selected, setSelected] = useState(null);
  const [rowWarnings, setRowWarnings] = useState([]);   // peringatan rincian (mis. kata cari terpotong batas)
  const rowsRef = useRef(rows);
  rowsRef.current = rows;
  const summaryRef = useRef(summary);
  summaryRef.current = summary;
  const { types } = useMovementTypes();
  const typeOptions = useMemo(() => movementTypeOptions(types), [types]);
  const turn = useLoadTurn();

  // Kata cari bilah atas → saringan server, dijeda 300 ms (tidak memuat ulang tiap ketukan).
  useEffect(() => {
    const t = setTimeout(() => setCari(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const { saringPt } = useEntityScope() || {};
  const base = useMemo(() => {
    const p = { dari, sampai, location_view: 1 };
    if (warehouseId) p.warehouse_id = warehouseId;
    if (productId) p.product_id = productId;
    if (lot.trim()) p.lot = lot.trim();
    if (arah) p.arah = arah;
    if (jenis) p.jenis = jenis;
    if (cari) p.cari = cari;
    if (saringPt) p.entity_id = saringPt;   // T-41 — PT pemilik, juga untuk ringkasan yang diunduh
    return p;
  }, [dari, sampai, warehouseId, productId, lot, arah, jenis, cari, saringPt]);

  const load = useCallback(async (opts) => {
    const t = turn(opts);
    if (!t.quiet) { setLoading({ ringkas: true, rincian: true }); setPeriksa(null); }
    // Tiap tabel tampil begitu jawabannya tiba. Muat ulang diam mempertahankan baris "Muat berikutnya" yang sudah tampil
    // (pola `liveLimit`), dipecah per batas server; muat biasa (saringan baru) = halaman pertama.
    const isi = async (bagian, janji, pasang) => {
      try {
        const d = await janji;
        if (!t.current()) return;
        pasang(d);
        setError((e) => ({ ...e, [bagian]: null }));
      } catch (e) {
        if (t.current() && !t.quiet) setError((x) => ({ ...x, [bagian]: e }));
      }
      if (t.current()) setLoading((v) => ({ ...v, [bagian]: false }));
    };
    const { limit = PAGE } = t.quiet ? liveLimit(rowsRef.current.length, PAGE, MAX_RELOAD) : {};
    const { limit: jml = RINGKAS } = t.quiet ? liveLimit(summaryRef.current?.rows?.length, RINGKAS, RINGKAS_MAX) : {};
    await Promise.all([
      isi("ringkas", axios.get(SUMMARY_URL, { params: { ...base, per, bagian: "baris", baris: jml } }), (r) => setSummary(r.data)),
      isi("rincian", muatBaris(base, limit), (r) => { setRows(r.rows); setTotal(r.total); setRowWarnings(r.peringatan); }),
    ]);
    if (!t.end()) return;
    try {
      const r = await axios.get(`${API}/inventory/movement-report/check`, { params: { ...base, per } });
      if (t.current()) setPeriksa(r.data);
    } catch (e) { if (t.current() && !t.quiet) setPeriksa({ peringatan: [{ kode: "PERIKSA", teks: apiErrorText(e, "Pemeriksaan selisih buku belum bisa dimuat.") }] }); }
  }, [base, per, turn]);

  useEffect(() => { load(); }, [load, refreshKey]);
  useLive(LIVE_TOPICS_WMS.stock, (o) => load(o), { anyEntity: true, minIntervalMs: LIVE_HEAVY_MIN_MS });

  const loadMoreRingkas = async () => {
    const lama = summary;
    setMoreBusy("ringkas");
    try {
      const r = await axios.get(SUMMARY_URL, { params: { ...base, per, bagian: "baris", baris: RINGKAS, sesudah: lama.lanjut } });
      // Saringan atau data berganti selagi memuat → halaman ini milik ringkasan lama, tidak digabung.
      setSummary((kini) => (kini === lama ? { ...lama, rows: [...lama.rows, ...(r.data?.rows || [])], lanjut: r.data?.lanjut || "" } : kini));
    } catch (e) { setActionError(apiErrorText(e, "Gagal memuat ringkasan berikutnya.")); } finally { setMoreBusy(""); }
  };

  const loadMore = async () => {
    setMoreBusy("rincian");
    try {
      const r = await axios.get(ROWS_URL, { params: { ...base, skip: rows.length, limit: PAGE } });
      const seen = new Set(rows.map((m) => m.id));
      setRows([...rows, ...(r.data?.rows || []).filter((m) => !seen.has(m.id))]);
      setTotal(Number(r.data?.total) || 0);
    } catch (e) { setActionError(apiErrorText(e, "Gagal memuat mutasi berikutnya.")); } finally { setMoreBusy(""); }
  };

  const unduhRingkasan = async () => {
    setXlsxBusy(true);
    try {
      const res = await axios.get(SUMMARY_URL, {
        params: { ...base, per, format: "xlsx" }, responseType: "blob" });
      saveBlob(res.data, fileNameFromDisposition(res.headers?.["content-disposition"]) || `laporan-mutasi_${dari}_${sampai}.xlsx`);
    } catch (e) { setActionError(apiErrorText(e, "Gagal mengunduh ringkasan Excel.")); } finally { setXlsxBusy(false); }
  };

  const filtered = Boolean(productId || lot.trim() || arah || jenis || cari || warehouseId);
  const resetFilters = () => { setProductId(""); setLot(""); setArah(""); setJenis(""); };
  // Pita peringatan: ringkasan (selisih buku, jenis asing, …) + rincian (kata cari terpotong) tanpa kembar.
  const peringatan = [...(summary?.peringatan || []), ...(periksa?.peringatan || []), ...rowWarnings]
    .filter((p, i, all) => all.findIndex((x) => x.kode === p.kode && x.teks === p.teks) === i);

  return (
    <div className="flex flex-col gap-3" data-testid="movement-report">
      <ListToolbar testId="mutasi-filter-bar" actions={(
        <Button icon={FileSpreadsheet} testId="mutasi-xlsx" sibuk={xlsxBusy} onClick={unduhRingkasan}>Unduh ringkasan</Button>)}>
        <DateRangeFilter start={dari} end={sampai} startTestId="mutasi-dari" endTestId="mutasi-sampai" clearable={false}
          onChange={({ start, end }) => { setDari(start || awalBulanWib()); setSampai(end || todayWib()); }} />
        <div className="w-[190px]"><ProductSelect compact triggerTestId="mutasi-produk" value={productId} label="Semua barang" onSelect={(p) => setProductId(p.id)} onClear={() => setProductId("")} /></div>
        <input className="field !w-[110px]" data-testid="mutasi-lot" value={lot} onChange={(e) => setLot(e.target.value)} placeholder="Lot" aria-label="Lot" />
        <KNSelect data-testid="mutasi-arah" className="field w-auto" value={arah} onValueChange={setArah} options={ARAH_OPTIONS} aria-label="Arah mutasi" placeholder="Semua arah" />
        <KNSelect data-testid="mutasi-jenis" className="field w-auto" value={jenis} onValueChange={setJenis} options={typeOptions} searchable aria-label="Jenis mutasi" placeholder="Semua jenis" />
        <KNSelect data-testid="mutasi-per" className="field w-auto" value={per} onValueChange={(v) => setPer(v || "produk")} options={PER_OPTIONS} aria-label="Ringkasan per" />
      </ListToolbar>

      <ErrorNotice message={actionError} onDismiss={() => setActionError("")} testId="mutasi-error" />
      {peringatan.map((p, i) => (
        <div key={`${p.kode}-${i}`} role="alert" className="notice-bar warning text-fs-13"
          data-testid={`mutasi-peringatan-${p.kode}-${i}`} data-kode={p.kode}>
          <AlertTriangle size={14} aria-hidden="true" /> <span>{p.teks}</span>
        </div>
      ))}

      <div className="grid grid-cols-1 gap-3">
        <div className="flex min-w-0 flex-col gap-3">
          <SummaryTable data={summary} jumlah={periksa?.jumlah ?? null} loading={loading.ringkas} error={error.ringkas}
            onRetry={() => load()} per={summary?.per || per} selected={selected} onSelect={(r) => setSelected(r)}
            onMore={loadMoreRingkas} moreBusy={moreBusy === "ringkas"} />
          <div className="kn-toolbar">
            <h3 className="text-fs-14 font-bold">Rincian mutasi</h3>
            <span className="kn-toolbar-count" data-testid="mutasi-rincian-total">{loading.rincian && !total ? "Memuat…" : `${formatQty(total)} mutasi`}</span>
            <span className="kn-toolbar-actions">
            <ExportMenu dataset="inventory_movements" label="mutasi-persediaan" locationView testId="mutasi-export"
              filters={[warehouseId && ["warehouse_id", "eq", warehouseId], productId && ["product_id", "eq", productId],
                lot.trim() && lotFilter(lot.trim(), summary?.lot_kode), jenis && ["kode_jenis", "eq", jenis], arah && ["arah", "eq", arah]]}
              dateRange={{ field: "tanggal_buku", from: dari, to: sampai }} sort={[{ key: "timestamp", dir: "desc" }]}
              unsupported={cari ? "Kata cari belum bisa diikuti berkas Excel. Kosongkan kotak cari atau pakai CSV." : ""}
              legacyCsv={async () => downloadCsv(csvFilename("mutasi-persediaan", "page"), buildCsv(rows, CSV_COLUMNS))} />
            </span>
          </div>
          <RowsTable rows={rows} total={total} loading={loading.rincian} error={error.rincian} onRetry={() => load()}
            filtered={filtered} onReset={resetFilters} onMore={loadMore} moreBusy={moreBusy === "rincian"} perms={perms} types={types} />
        </div>
        {selected && (
          <DetailModal onClose={() => setSelected(null)} size="md" label="Kartu stok" testId="stock-card">
          <StockCardPanel key={[selected.product_id, selected.warehouse_id || warehouseId, selected.lot || lot.trim(),
            dari, sampai].join("|")}
            productId={selected.product_id} sku={selected.sku} productName={selected.product_name}
            warehouseId={selected.warehouse_id || warehouseId} warehouseName={selected.warehouse_name || ""}
            lot={selected.lot || lot.trim()} dari={dari} sampai={sampai} perms={perms}
            onClose={() => setSelected(null)} />
          </DetailModal>
        )}
      </div>
    </div>
  );
}
