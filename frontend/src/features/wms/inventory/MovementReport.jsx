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
import { AlertTriangle, ArrowRight, FileSpreadsheet, History } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatDate, formatDateTime, todayWib } from "../../../utils/formatters";
import { buildCsv, csvFilename, downloadCsv } from "../../../utils/csvExport";
import { qtyDualRootCsvColumns } from "../../../utils/qtyDualCsv";
import { fileNameFromDisposition } from "../../../utils/exportSpec";
import DetailModal from "../../../components/DetailModal";
import KNSelect from "../../../components/KNSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import ErrorNotice from "../../../components/ErrorNotice";
import ExportMenu from "../../../components/ExportMenu";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import QtyDual, { rollsText } from "../../../components/QtyDual";
import DocLink from "../../documents/preview/DocLink";
import { useLive, LIVE_HEAVY_MIN_MS } from "../../../hooks/useLive";
import { liveLimit, useLoadTurn } from "../../../hooks/useLiveList";
import { LIVE_TOPICS_WMS } from "../liveWmsTopics";
import useMovementTypes, { movementTypeOptions } from "./useMovementTypes";
import { formatQty, movTone, CounterpartyBadge, teksLot } from "./inventoryConstants";
import StockCardPanel from "./StockCardPanel";
import ProductSelect from "../../../components/ProductSelect";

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
  { value: "pindah", label: "Pindah (saldo tetap)" }, { value: "non_fisik", label: "Pencatatan (reservasi, tahan, QC)" },
];
const PER_OPTIONS = [
  { value: "produk", label: "Ringkasan per produk" }, { value: "gudang", label: "Ringkasan per gudang" },
  { value: "lot", label: "Ringkasan per lot" },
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

function SummaryTable({ data, jumlah, loading, error, onRetry, per, selected, onSelect, onMore, moreBusy }) {
  const rows = data?.rows || [];
  const kind = listStateKind({ loading, error, count: rows.length });
  const cols = 10 + (per === "gudang" || per === "lot" ? 1 : 0);
  return (
    <div className="overflow-x-auto rounded-xl border border-kn-divider bg-white" data-testid="mutasi-ringkasan">
      <table className="data-table">
        <thead>
          <tr>
            <th>Produk</th>
            {per === "gudang" && <th>Gudang</th>}
            {per === "lot" && <th>Lot</th>}
            <th className="text-right">Saldo awal</th>
            <th className="text-right">Masuk</th>
            <th className="text-right">Keluar</th>
            <th className="text-right" title="Pindah rak/potong — tidak mengubah saldo">Pindah</th>
            <th className="text-right" title="Roll pindah ke/dari varian grade lain (ganti grade) — stok gudang tetap">Ganti varian</th>
            <th className="text-right">Saldo akhir</th>
            <th className="text-right" title="Barang di jalan (roll berstatus transit) — tidak termasuk saldo">Dalam perjalanan</th>
            <th className="text-right" title="Saldo menurut seluruh mutasi dikurangi roll fisik sekarang">Selisih buku</th>
            <th aria-label="Kartu stok" />
          </tr>
        </thead>
        <tbody>
          {kind && <EmptyState asRow colSpan={cols} kind={kind} what="mutasi di periode ini" error={error}
            onRetry={onRetry} icon={History} testId="mutasi-ringkasan-state" />}
          {rows.map((r, i) => {
            const aktif = selected && selected.product_id === r.product_id
              && (selected.warehouse_id || "") === (r.warehouse_id || "") && (selected.lot || "") === (r.lot || "");
            const selisih = Math.abs(Number(r.selisih_buku) || 0) > 0.01;
            return (
              <tr key={`${r.product_id}|${r.warehouse_id || ""}|${r.lot || ""}`} data-testid={`mutasi-ringkasan-${i}`}
                className={`cursor-pointer ${aktif ? "bg-kn-action-soft" : ""}`} onClick={() => onSelect(r)}>
                <td>
                  <p className="font-semibold text-kn-text">{r.sku || "Produk tanpa SKU"}</p>
                  <p className="text-fs-12 text-kn-text-2">{r.product_name}</p>
                </td>
                {per === "gudang" && <td>{r.warehouse_name}</td>}
                {per === "lot" && <td className="font-mono" data-testid={`mutasi-ringkasan-lot-${i}`}>{teksLot(r.lot, r.lot_label) || "Tanpa lot"}</td>}
                <td className="qty text-right"><QtyDual rolls={r.roll_awal} measure={r.saldo_awal} unit={r.unit} /></td>
                <td className="qty text-right text-kn-success-text">{signed(r.masuk)}</td>
                <td className="qty text-right text-kn-danger-text">{r.keluar ? `−${formatQty(r.keluar)}` : "0"}</td>
                <td className="qty text-right text-kn-text-2">{formatQty(r.pindah)}</td>
                <td className="qty text-right text-kn-text-2" data-testid={`mutasi-ringkasan-varian-${i}`}>{signed(r.ganti_varian || 0)}</td>
                <td className="qty text-right font-semibold" data-testid={`mutasi-ringkasan-akhir-${i}`}>
                  <QtyDual rolls={r.roll_akhir} measure={r.saldo_akhir} unit={r.unit} />
                </td>
                <td className="qty text-right">{formatQty(r.dalam_perjalanan)}</td>
                <td className={`qty text-right ${selisih ? "font-semibold text-kn-warning-text" : "text-kn-text-2"}`}
                  data-testid={`mutasi-ringkasan-selisih-${i}`}>
                  {selisih && <AlertTriangle size={12} className="mr-1 inline" aria-hidden="true" />}
                  {formatQty(r.selisih_buku)}
                </td>
                <td>
                  <button type="button" className="link-button" data-testid={`mutasi-kartu-${i}`}
                    onClick={(e) => { e.stopPropagation(); onSelect(r); }}>Kartu stok</button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {data?.lanjut && rows.length > 0 && (
        <div className="border-t border-kn-divider p-2 text-center">
          <button type="button" className="secondary-button btn-sm" data-testid="mutasi-ringkasan-berikutnya"
            disabled={moreBusy} onClick={onMore}>
            {moreBusy ? "Memuat…" : `Muat berikutnya (${formatQty(rows.length)}${jumlah === null ? "" : ` dari ${formatQty(jumlah)}`})`}
          </button>
        </div>
      )}
    </div>
  );
}

function RowsTable({ rows, total, loading, error, onRetry, filtered, onReset, onMore, moreBusy, perms, types }) {
  const kind = listStateKind({ loading, error, count: rows.length, filtered });
  return (
    <div className="overflow-x-auto rounded-xl border border-kn-divider bg-white" data-testid="mutasi-rincian">
      <table className="data-table">
        <thead>
          <tr>
            <th>Waktu</th>
            <th>Jenis</th>
            <th>Dokumen</th>
            <th>Produk · roll · lot</th>
            <th className="text-right">Qty</th>
            <th>Asal → tujuan</th>
            <th>Pelaku</th>
          </tr>
        </thead>
        <tbody>
          {kind && <EmptyState asRow colSpan={7} kind={kind} what="mutasi" error={error} onRetry={onRetry}
            onReset={onReset} icon={History} testId="mutasi-rincian-state" />}
          {rows.map((m) => {
            const tone = movTone(m.ganti_varian ? "pindah" : (m.arah || types[m.movement_type]?.arah));
            const lot = m.lot ? `lot ${teksLot(m.lot, m.lot_label)}` : "";
            return (
              <tr key={m.id} data-testid={`mutasi-row-${m.id}`}>
                <td className="whitespace-nowrap">
                  <p className="text-fs-12">{formatDateTime(m.timestamp)}</p>
                  {m.tanggal && <p className="text-fs-12 text-kn-text-2">buku {formatDate(m.tanggal)}</p>}
                </td>
                <td>
                  <span className={`inline-flex items-center gap-1.5 font-semibold ${tone.color}`}
                    data-testid={`mutasi-row-jenis-${m.id}`} data-movement-type={m.movement_type}>
                    <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${tone.dot}`} aria-hidden="true" />
                    {m.label}
                  </span>
                  {!m.fisik && <p className="text-fs-12 text-kn-text-2">tidak mengubah saldo</p>}
                  {m.ganti_varian && <p className="text-fs-12 text-kn-text-2" data-testid={`mutasi-row-varian-${m.id}`}>
                    pindah varian grade — stok gudang tetap</p>}
                  <CounterpartyBadge movement={m} className="mt-0.5" />
                </td>
                <td data-testid={`mutasi-row-dok-${m.id}`}>
                  {m.dokumen ? (
                    <DocLink docType={m.dokumen_link?.doc_type} docId={m.dokumen_link?.doc_id} number={m.dokumen}
                      link={m.dokumen_link} perms={perms} testId={`mutasi-row-doklink-${m.id}`}
                      className={m.dokumen_hilang ? "italic text-kn-warning-text" : ""} />
                  ) : <span className="text-kn-text-2">—</span>}
                </td>
                <td>
                  <p className="font-semibold">{m.sku || "Produk di luar daftar"}</p>
                  <p className="text-fs-12 text-kn-text-2">{[m.roll_no, lot, m.warehouse_name].filter(Boolean).join(" · ") || "—"}</p>
                </td>
                <td className={`qty text-right font-semibold ${Number(m.quantity) < 0 ? "text-kn-danger-text" : "text-kn-success-text"}`}>
                  {signed(m.quantity)} {m.unit}
                  {rollsText(m.qty_rolls) && <span className="ml-1 text-fs-12 font-normal text-kn-text-2">· {rollsText(m.qty_rolls)}</span>}
                </td>
                <td>
                  {m.dari || m.ke ? (
                    <span className="inline-flex flex-wrap items-center gap-1 text-fs-12">
                      <span>{m.dari || "—"}</span><ArrowRight size={12} aria-hidden="true" /><span>{m.ke || "—"}</span>
                    </span>
                  ) : <span className="text-kn-text-2">—</span>}
                </td>
                <td className="text-fs-12">{m.pelaku || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length < total && (
        <div className="border-t border-kn-divider p-2 text-center">
          <button type="button" className="secondary-button btn-sm" data-testid="mutasi-muat-berikutnya"
            disabled={moreBusy} onClick={onMore}>
            {moreBusy ? "Memuat…" : `Muat berikutnya (${formatQty(rows.length)} dari ${formatQty(total)})`}
          </button>
        </div>
      )}
    </div>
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

  const base = useMemo(() => {
    const p = { dari, sampai, location_view: 1 };
    if (warehouseId) p.warehouse_id = warehouseId;
    if (productId) p.product_id = productId;
    if (lot.trim()) p.lot = lot.trim();
    if (arah) p.arah = arah;
    if (jenis) p.jenis = jenis;
    if (cari) p.cari = cari;
    return p;
  }, [dari, sampai, warehouseId, productId, lot, arah, jenis, cari]);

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
      <div className="filter-bar" data-testid="mutasi-filter-bar">
        <div className="w-[170px]"><KNDatePicker value={dari} onChange={(v) => setDari(v || awalBulanWib())} max={sampai}
          clearable={false} data-testid="mutasi-dari" placeholder="Dari tanggal" /></div>
        <span className="text-fs-12 text-kn-text-2">s/d</span>
        <div className="w-[170px]"><KNDatePicker value={sampai} onChange={(v) => setSampai(v || todayWib())} min={dari}
          clearable={false} data-testid="mutasi-sampai" placeholder="Sampai tanggal" /></div>
        <div className="w-[220px]"><ProductSelect compact triggerTestId="mutasi-produk" value={productId} label="Semua produk" onSelect={(p) => setProductId(p.id)} onClear={() => setProductId("")} /></div>
        <input className="form-input w-[130px]" data-testid="mutasi-lot" value={lot} onChange={(e) => setLot(e.target.value)}
          placeholder="Lot" aria-label="Saring lot" />
        <div className="w-[190px]"><KNSelect data-testid="mutasi-arah" value={arah} onValueChange={setArah}
          options={ARAH_OPTIONS} aria-label="Saring arah mutasi" placeholder="Semua arah" /></div>
        <div className="w-[220px]"><KNSelect data-testid="mutasi-jenis" value={jenis} onValueChange={setJenis}
          options={typeOptions} searchable aria-label="Saring jenis mutasi" placeholder="Semua jenis mutasi" /></div>
        <div className="w-[190px]"><KNSelect data-testid="mutasi-per" value={per} onValueChange={(v) => setPer(v || "produk")}
          options={PER_OPTIONS} aria-label="Ringkasan per" /></div>
        <button type="button" className="secondary-button btn-sm ml-auto" data-testid="mutasi-xlsx" disabled={xlsxBusy}
          onClick={unduhRingkasan}>
          <FileSpreadsheet size={14} /> {xlsxBusy ? "Menyiapkan…" : "Unduh ringkasan (Excel)"}
        </button>
      </div>

      <ErrorNotice message={actionError} onDismiss={() => setActionError("")} testId="mutasi-error" />
      {peringatan.map((p, i) => (
        <div key={`${p.kode}-${i}`} role="alert" className="notice-bar warning text-fs-12"
          data-testid={`mutasi-peringatan-${p.kode}-${i}`} data-kode={p.kode}>
          <AlertTriangle size={14} aria-hidden="true" /> <span>{p.teks}</span>
        </div>
      ))}

      <div className="grid grid-cols-1 gap-3">
        <div className="flex min-w-0 flex-col gap-3">
          <SummaryTable data={summary} jumlah={periksa?.jumlah ?? null} loading={loading.ringkas} error={error.ringkas}
            onRetry={() => load()} per={summary?.per || per} selected={selected} onSelect={(r) => setSelected(r)}
            onMore={loadMoreRingkas} moreBusy={moreBusy === "ringkas"} />
          <div className="kn-list-toolbar">
            <span className="text-fs-13 font-semibold text-kn-text">Rincian mutasi</span>
            <span className="text-fs-12 text-kn-text-2" data-testid="mutasi-rincian-total">
              {loading.rincian && !total ? "Memuat…" : `${formatQty(total)} mutasi`}
            </span>
            <ExportMenu dataset="inventory_movements" label="mutasi-persediaan" locationView testId="mutasi-export"
              filters={[warehouseId && ["warehouse_id", "eq", warehouseId], productId && ["product_id", "eq", productId],
                lot.trim() && lotFilter(lot.trim(), summary?.lot_kode), jenis && ["kode_jenis", "eq", jenis], arah && ["arah", "eq", arah]]}
              dateRange={{ field: "tanggal_buku", from: dari, to: sampai }} sort={[{ key: "timestamp", dir: "desc" }]}
              unsupported={cari ? "Kata cari (nomor roll/dokumen) belum bisa diikuti berkas Excel — kosongkan kotak cari atau pakai CSV." : ""}
              legacyCsv={async () => downloadCsv(csvFilename("mutasi-persediaan", "page"), buildCsv(rows, CSV_COLUMNS))} />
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
