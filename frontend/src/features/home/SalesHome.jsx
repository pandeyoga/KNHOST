/**
 * SalesHome — beranda sales: empat kartu angka, lalu dokumen saya yang tertahan di orang lain dan pelanggan yang harus ditagih,
 * lalu komisi, insentif, pelanggan, dan barang yang dipegang.
 *  - KM-T5: PT bermode Lembar Insentif / tanpa komisi (`incentive_mode` sheet/off) tidak memanggil mesin komisi (`commission`
 *    null), jadi kotak komisi, target penagihan, rincian, dan tren tidak digambar; gantinya "Capaian & Insentif Saya".
 *  - K-01: piutang di sini hanya pelanggan milik sales ini.
 */
import { useCallback, useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, ArrowUpRight, Banknote, Receipt, ShoppingBag } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { boardTitle, selectWaitingBoards } from "../../config/waitingBoards";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";
import { formatCurrency, formatPct, formatPeriod, formatQty } from "../../utils/formatters";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { MODE_TANPA_MESIN } from "../incentive/incentiveModes";   // KA-9 — satu tempat konstanta mode
import MyIncentiveCard from "../incentive/MyIncentiveCard";
import { kelasNilaiKomisi, nilaiKomisi, ringkasRincian } from "../incentive/rincianKomisi";
import KeepPendingPanel from "../sales_admin/KeepPendingPanel";
import HomeWaitingBoards from "./HomeWaitingBoards";
import { AngkaPendukung, BilahMaju, Kotak, Pesan, angka } from "../../components/Kotak";

const NADA_KREDIT = { ok: ["success", "Aman"], warning: ["warning", "Waspada"], blocked: ["danger", "Diblokir"] };

const KOLOM_TAGIH = [
  { key: "name", header: "Pelanggan", mobile: "title", lebar: 220 },
  { key: "ar_outstanding", header: "Belum lunas", align: "right", render: (c) => formatCurrency(c.ar_outstanding || 0) },
  { key: "overdue_amount", header: "Lewat tempo", align: "right", mobile: "amount",
    render: (c) => <span className="font-semibold text-kn-danger-text">{formatCurrency(c.overdue_amount || 0)}</span> },
];
const KOLOM_PESANAN = [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (o) => <span className="font-semibold">{o.number}</span> },
  { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 200 },
  { key: "status", header: "Status", mobile: "badge", render: (o) => <StatusBadge status={o.status} label={docStatusLabel(o.status)} /> },
  { key: "grand_total", header: "Total", align: "right", mobile: "amount", render: (o) => <span className="font-semibold">{formatCurrency(o.grand_total || 0)}</span> },
];
const KOLOM_PELANGGAN = [
  { key: "name", header: "Pelanggan", mobile: "title", lebar: 320 },
  { key: "ar_outstanding", header: "Belum lunas", align: "right", render: (c) => formatCurrency(c.ar_outstanding || 0) },
  { key: "overdue_amount", header: "Lewat tempo", align: "right", mobile: "amount",
    render: (c) => <span className={c.overdue_amount > 0 ? "font-semibold text-kn-danger-text" : ""}>{formatCurrency(c.overdue_amount || 0)}</span> },
  { key: "status", header: "Kredit", mobile: "badge", render: (c) => { const [tone, label] = NADA_KREDIT[c.status] || NADA_KREDIT.ok; return <StatusBadge tone={tone} label={label} />; } },
];

const CSV_PELANGGAN = [{ key: "name", header: "Pelanggan" }, { key: "ar_outstanding", header: "Belum lunas", type: "num" }, { key: "overdue_amount", header: "Lewat tempo", type: "num" },
  { header: "Kredit", get: (c) => (NADA_KREDIT[c.status] || NADA_KREDIT.ok)[1] }];

const id = (nama, i) => `commission-breakdown-${nama}-${i}`;
/** Rincian komisi per artikel; baris saldo potongan (BTP-5) hanya berisi keterangannya, tanpa tarif dan pengali. */
const KOLOM_KOMISI = [
  { key: "category", header: "Kategori", lebar: 120, render: (b) => (ringkasRincian(b).jenis === "saldo" ? null : b.category) },
  { key: "name", header: "Barang", mobile: "title", lebar: 300, render: (b, i) => {
    const r = ringkasRincian(b);
    const ket = r.keterangan && <span data-testid={id("ket", i)}>{r.keterangan}</span>;
    return r.jenis === "saldo" ? ket : <span title={b.sku}>{b.name}{ket && <> · {ket}</>}</span>;
  } },
  { key: "qty_base", header: "Jumlah terbayar", align: "right", render: (b) => { const r = ringkasRincian(b); return r.jenis === "saldo" ? null : `${formatQty(b.qty_base || 0)} ${r.satuan}`; } },
  { key: "rate", header: "Tarif", align: "right", render: (b, i) => {
    const r = ringkasRincian(b);
    return r.jenis === "saldo" ? null : <><span data-testid={id("rate", i)}>{r.tarif}</span>{r.asal && <span className="block text-fs-12 text-kn-text-2" data-testid={id("origin", i)}>{r.asal}</span>}</>;
  } },
  { key: "price", header: "Pengali harga", align: "right", render: (b, i) => { const r = ringkasRincian(b); return r.jenis === "saldo" ? null : <span data-testid={id("price", i)}>{r.pengaliHarga}</span>; } },
  { key: "ach", header: "Pengali capaian", align: "right", render: (b, i) => { const r = ringkasRincian(b); return r.jenis === "saldo" ? null : <span data-testid={id("ach", i)}>{r.pengaliCapaian}</span>; } },
  { key: "amount", header: "Komisi", align: "right", mobile: "amount", render: (b, i) => {
    const r = ringkasRincian(b);
    return <><span className={`font-semibold ${kelasNilaiKomisi(b)}`} data-testid={id("amount", i)}>{formatCurrency(nilaiKomisi(b).nilai)}</span>{r.dibatasi && <span className="block text-fs-12 text-kn-warning-text" data-testid={id("capped", i)}>{r.catatanBatas}</span>}</>;
  } },
];

export default function SalesHome({ token, onNavigate, onOpenDocument }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);
  const [riwayat, setRiwayat] = useState(null);   // G5-D — grafik 6 bulan menyusul; null = masih dihitung, false = gagal dimuat

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const minta = (bagian) => axios.get(`${API}/home/sales`, { headers: { Authorization: `Bearer ${token}` }, params: { bagian } });
      const res = await minta("utama");
      setData(res.data);
      setError("");
      setLoading(false);
      await minta("riwayat").then((r) => setRiwayat(r.data?.history || [])).catch(() => setRiwayat(false));
    } catch (e) {
      setError(apiErrorText(e, "Beranda gagal dimuat. Coba lagi."));
    } finally {
      setLoading(false);
    }
  }, [token]);
  useEffect(() => {
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  const memuat = loading && !data;
  const tanpaMesin = !!data && (MODE_TANPA_MESIN.includes(data.incentive_mode) || data.commission === null);
  const comm = data?.commission || {};
  const target = data?.target || {};
  const kpi = data?.kpi || {};
  const history = (riwayat || []).map((h) => ({ period: formatPeriod(h.period, { short: true }), incentive: h.total_incentive ?? h.commission ?? 0 }));
  const boardsUnreadable = !loading && (!data || !!error);
  const boards = selectWaitingBoards(data, boardsUnreadable);
  const pelanggan = useDaftarLokal(data?.customers || [], ["name"], { pageSize: 10 });
  const banyakPelanggan = (data?.customers || []).length > 10;

  return (
    <div data-testid="sales-home" className="view-container">
      <div className="view-header !justify-end">
        <Button jenis="utama" icon={ShoppingBag} testId="sales-home-new-order" onClick={() => onNavigate?.("sales")}>Buat pesanan</Button>
      </div>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="sales-home-error" />

      <MetricRow testId="sales-home-kpis" items={[
        { label: "Pesanan bulan ini", value: angka(memuat, formatCurrency(kpi.total_sales || 0)), icon: Banknote, testId: "kpi-penjualan-mtd",
          hint: memuat ? "" : target.sales_amount ? `${formatPct(target.sales_pct || 0, 2, { trim: true })} dari target ${formatCurrency(target.sales_amount)}, termasuk PPN` : `${kpi.orders_count || 0} pesanan, termasuk PPN` },
        { label: "Tertagih", value: angka(memuat, formatCurrency(kpi.total_collected || 0)), icon: ArrowUpRight, testId: "kpi-tertagih",
          hint: memuat ? "" : `${formatQty(Math.round((kpi.collection_rate || 0) * 1000) / 10)}% dari pesanan` },
        { label: "Belum lunas", value: angka(memuat, formatCurrency(kpi.ar_outstanding || 0)), icon: Receipt, testId: "kpi-belum-lunas",
          hint: memuat ? "" : `Pelanggan saya; piutang tercatat ${formatCurrency(kpi.ar_ledger || 0)}, termasuk pesanan berjalan ${formatCurrency(kpi.exposure || 0)}` },
        { label: "Lewat jatuh tempo", value: angka(memuat, formatCurrency(kpi.overdue_amount || 0)), icon: AlertTriangle, testId: "kpi-lewat-jatuh-tempo",
          hint: "Pelanggan saya · lewat ≥ 1 hari, sama dengan layar Piutang" },
      ]} />

      {/* Dokumen SAYA yang tertahan di keputusan orang lain; pemilihan papan & keadaan "tidak bisa dibaca" bersama beranda lain.
          D-07 — papan PO Custom membuka pesanan khususnya; keputusannya di sana. */}
      <HomeWaitingBoards boards={boards} loading={memuat} unreadable={boardsUnreadable}
        onRetry={load} onActed={load} onNavigate={onNavigate} onOpenDocument={onOpenDocument}
        testId="sales-home-boards"
        ids={(b) => ({ testIdBase: `sales-home-board-${b.key}`, rowTestIdBase: `sales-home-board-${b.key}-row` })}
        /* K-11 (permintaan D3) — papan PO Custom yang disaring server ke pelanggan sales ini diberi label cakupan. */
        look={(b, look) => ({
          emptyText: b.owner_scoped && b.key === "special_order" ? "Tidak ada PO custom pelanggan Anda yang menunggu keputusan" : look.empty,
          title: boardTitle(b, look),
        })} />

      <div className="grid items-start gap-3 xl:grid-cols-2">
        <Kotak judul="Tagihan pelanggan saya yang lewat tempo" testId="sales-home-collections">
          <ResponsiveTable columns={KOLOM_TAGIH} rows={data?.collections || []} what="tagihan" loading={memuat} empty="Tidak ada tagihan yang lewat tempo." />
        </Kotak>
        <Kotak judul="Pesanan terbaru" testId="sales-home-recent-orders">
          <ResponsiveTable columns={KOLOM_PESANAN} rows={data?.recent_orders || []} what="pesanan" loading={memuat} empty="Belum ada pesanan." />
        </Kotak>
      </div>

      {data && <MyIncentiveCard testId="sales-home-my-incentive" />}

      {data && !tanpaMesin && (
        <Kotak judul="Komisi dan target penagihan" testId="sales-home-commission">
          <div className="mb-3 grid gap-1.5">
            <p className="flex flex-wrap justify-between gap-x-3 text-fs-13 text-kn-text-2">
              <span>Tertagih <b className="tabular-nums text-kn-text">{formatCurrency(kpi.total_collected || 0)}</b> dari target {formatCurrency(target.amount || 0)}</span>
              <b className="tabular-nums text-kn-text">{formatPct(target.achievement_pct || 0, 2, { trim: true })}</b>
            </p>
            <BilahMaju persen={target.achievement_pct || 0} />
          </div>
          <AngkaPendukung items={[
            { nama: "Komisi bulan ini", nilai: formatCurrency(comm.mtd_accrual || 0), ket: "Sampai hari ini", testId: "kpi-komisi-mtd" },
            { nama: "Perkiraan akhir bulan", nilai: formatCurrency(comm.projection_month_end || 0), testId: "kpi-proyeksi-bulan" },
            { nama: "Perkiraan bila semua lunas", nilai: formatCurrency((comm.projection_full ?? comm.projection_month_end) || 0) },
            { nama: "Dasar komisi", nilai: formatCurrency(comm.base_amount || 0) },
            comm.strategy === "per_sku" ? { nama: "Cara hitung", nilai: "Per artikel" }
              : { nama: "Tarif", nilai: `${formatQty(Math.round((comm.applied_rate || 0) * 1000) / 10)}%` },
          ]} />
          {comm.strategy === "per_sku" && (
            <div className="mt-4" data-testid="sales-home-commission-breakdown">
              <h3 className="mb-2 text-fs-13 font-semibold text-kn-text">Rincian Komisi per Artikel</h3>
              {(comm.breakdown || []).length > 0 ? (
                <ResponsiveTable testId="commission-breakdown-table" columns={KOLOM_KOMISI} rows={comm.breakdown} rowKey={(b, i) => `${b.sku || b.price_reason}-${i}`}
                  rowTestId={(_, i) => `commission-breakdown-row-${i}`}
                  footer={<p className="flex justify-between border-t border-kn-divider px-3 py-2 text-fs-13 font-semibold text-kn-text">
                    <span>Total komisi sampai hari ini</span><span className="tabular-nums" data-testid="commission-breakdown-total">{formatCurrency(comm.mtd_accrual || 0)}</span></p>} />
              ) : <Pesan testId="commission-breakdown-empty">Belum ada komisi bulan ini. Komisi terbentuk saat pembayaran pelanggan masuk.</Pesan>}
            </div>
          )}
          <h3 className="mb-2 mt-4 text-fs-13 font-semibold text-kn-text">Komisi 6 bulan terakhir</h3>
          {history.some((h) => Number(h.incentive) > 0) ? (   /* semua 0 → pesan, bukan grafik datar */
            <ResponsiveContainer width="100%" height={160}>
              <LineChart data={history} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--kn-divider)" />
                <XAxis dataKey="period" tick={{ fontSize: 12 }} />
                <YAxis tick={{ fontSize: 12 }} width={56} tickFormatter={(v) => `${formatQty(v / 1000)} rb`} />
                <Tooltip formatter={(v) => [formatCurrency(v), "Komisi"]} />
                <Line type="linear" dataKey="incentive" stroke="var(--kn-action)" strokeWidth={2} dot={{ r: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          ) : riwayat === null ? <Pesan>Memuat…</Pesan> : riwayat === false ? <Pesan>Grafik belum bisa dimuat. Muat ulang halaman untuk mencoba lagi.</Pesan> : <Pesan>Belum ada komisi dalam 6 bulan terakhir. Komisi terbentuk saat pembayaran pelanggan masuk.</Pesan>}
        </Kotak>
      )}

      <Kotak judul="Pelanggan saya" testId="sales-home-customers" jumlah={memuat ? undefined : kpi.customers_count || 0}
        bantuan={memuat ? undefined : `${kpi.new_customers || 0} pelanggan baru bulan ini.`}>
        {banyakPelanggan && <div className="mb-2 max-w-sm"><SearchInput value={pelanggan.q} onChange={pelanggan.setQ} placeholder="Cari pelanggan" testId="sales-home-customers-search" /></div>}
        <ResponsiveTable columns={KOLOM_PELANGGAN} rows={pelanggan.pageRows} what="pelanggan" loading={memuat}
          empty={pelanggan.q ? "Tidak ada pelanggan yang cocok." : "Belum ada pelanggan yang ditugaskan ke Anda."}
          footer={banyakPelanggan && <PaginationBar {...pelanggan.pager} label="pelanggan" testId="sales-home-customers-pager"
            exportConfig={{ columns: CSV_PELANGGAN, rows: pelanggan.pageRows, fetchAll: async () => pelanggan.shown, filename: "pelanggan-saya" }} />} />
      </Kotak>

      <KeepPendingPanel onOpenDocument={onOpenDocument} testPrefix="sales-kp" />
    </div>
  );
}
