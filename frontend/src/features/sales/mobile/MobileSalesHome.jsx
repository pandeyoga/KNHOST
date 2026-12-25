import { useEffect, useState, useCallback } from "react";
import { RefreshCw, ShoppingBag, Sparkles } from "lucide-react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import axios, { API } from "../../../services/apiClient";
import WaitingQueueBoard from "../../../components/WaitingQueueBoard";
import { boardLook, boardRowLink, boardTitle, isLinkBoard, LINK_BOARD_PRESET, selectWaitingBoards } from "../../../config/waitingBoards";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import MetricRow from "../../../components/MetricRow";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import { getStage, stageMeta } from "../../../utils/soStatus";
import KeepPendingPanel from "../../sales_admin/KeepPendingPanel";
import { can, dataScopeOf } from "../../../config/roles";
import KartuHariIni from "../../kunjungan/KartuHariIni";   // G6-D
import KartuReturBelumKembali from "./returns/KartuReturBelumKembali";   // G6-C
import MobileCashHoldingCard from "./MobileCashHoldingCard";   // PM-T4 — kartu "Titipan Saya" (tunai belum disetor)
import MyIncentiveCard from "../../incentive/MyIncentiveCard";   // KM-T5
import { MODE_TANPA_MESIN } from "../../incentive/incentiveModes";   // KA-9 — satu tempat konstanta mode
import { jenisRincian, kelasNilaiKomisi, nilaiKomisi } from "../../incentive/rincianKomisi";   // BTP-5 / M6 — koreksi & saldo potongan

function Bagian({ judul, testId, aksi, children }) {
  return (
    <section className="m-card" data-testid={testId}>
      <div className="flex min-h-touch items-center justify-between gap-2 border-b border-kn-divider px-4">
        <h2 className="text-fs-16 font-bold">{judul}</h2>{aksi}
      </div>
      <div className="px-4 py-1">{children}</div>
    </section>
  );
}
/** Baris daftar beranda: judul + keterangan di kiri, angka di kanan. */
function Baris({ judul, ket, nilai, nada = "", testId, nilaiTestId, onClick }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag type={onClick ? "button" : undefined} onClick={onClick} data-testid={testId} className="m-list-row min-h-touch w-full text-left">
      <span className="min-w-0 flex-1"><b className="block truncate text-fs-14">{judul}</b><span className="block text-fs-14 text-kn-text-2">{ket}</span></span>
      <b className={`shrink-0 text-fs-14 tabular-nums ${nada}`} data-testid={nilaiTestId}>{nilai}</b>
    </Tag>
  );
}
const kpiId = (label) => `m-kpi-${label.toLowerCase().replace(/\s+/g, "-")}`;

// Papan "giliran Anda" menunjuk view desktop → di HP dibuka layar HP bila ada, selain itu tampilan penuh.
const BOARD_SUB = { "price-approvals": "price-status", "special-orders": "special", "internal-requests": "internal", returns: "returns", amendments: "amendments", "customers-crm": "crm" };
const KREDIT = { ok: "", warning: "Kredit hampir habis", blocked: "Kredit ditahan" };

// Audit UI 24 Okt — label grafik tren komisi (HP Beranda sales).
const COMPACT = new Intl.NumberFormat("id-ID", { notation: "compact", maximumFractionDigits: 1 });
const BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const monthLabel = (p) => {
  const m = /^(\d{4})-(\d{2})/.exec(String(p || ""));
  return m ? BULAN[Number(m[2]) - 1] || p : p;
};

export default function MobileSalesHome({ token, user, onNewOrder, onOpenTab, onAskKn, onOpenSub, onOpenSubWith, onOpenFull, onOpenOrder, onOpenDocument, selectedEntity = "all" }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);
  const [riwayat, setRiwayat] = useState(null);   // G5-D — grafik 6 bulan menyusul; null = masih dihitung, false = gagal dimuat

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const minta = (bagian) => axios.get(`${API}/home/sales`, { params: { bagian } });
      const res = await minta("utama");
      setData(res.data);
      setError("");
      setLoading(false);
      await minta("riwayat").then((r) => setRiwayat(r.data?.history || [])).catch(() => setRiwayat(false));
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat performa. Coba lagi.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // KM-T5 — PT bermode Lembar Insentif / tanpa komisi: server tidak memanggil mesin komisi (`commission` null) → ubin
  // Komisi MTD, Proyeksi, Capaian Target, kartu target penagihan, rincian & tren komisi diganti kartu "Capaian & Insentif
  // Saya" (versi HP). PT bermode komisi otomatis: tetap seperti dulu (kartu ada di Penagihan & Target › Target).
  const tanpaMesin = !!data && (MODE_TANPA_MESIN.includes(data.incentive_mode) || data.commission === null);
  const isi = (nilai) => (data ? nilai : "–");   // angka yang belum datang tidak ditulis sebagai nol
  const comm = data?.commission || {};
  const target = data?.target || {};
  const kpi = data?.kpi || {};
  const recent = data?.recent_orders || [];
  const collections = data?.collections || [];
  const customers = data?.customers || [];
  const history = (riwayat || []).map((h) => ({ period: (h.period || "").slice(5), incentive: h.total_incentive ?? h.commission ?? 0 }));
  const boardsUnreadable = !loading && (!data || !!error);
  // UAT 24 Okt (audit UI tahap 2) — G2-23: untuk peran SALES, papan "PO Custom — menunggu keputusan" dulu berisi
  // pesanan pelanggan rekan yang hanya bisa diputus Manajer. Keputusan pemilik K-11 (26 Okt): sales hanya melihat
  // PO Custom pelanggannya sendiri — server (`approval_backlog_service.owner_scope`) menyaring baris & hitungannya dan
  // menandai `owner_scoped`. Server lama (belum menyaring) → aturan G2-23 tetap: papan disembunyikan bila tak ada
  // satu baris pun yang bisa ditindak akun ini.
  // G2-C1 Fase 0 (S6) — "sales" = cakupan data terbatas (sifat peran `data_scope`, sama dengan
  // `approval_backlog_service.owner_scope` → `sales_ownership.is_owner_locked`), bukan nama peran Sales.
  const isSalesRole = dataScopeOf(user?.role) !== "semua";
  const boards = selectWaitingBoards(data, boardsUnreadable)
    .filter((b) => !(isSalesRole && !boardsUnreadable && b.key === "special_order" && !b.owner_scoped
      && !(b.rows || []).some((r) => r.action)));
  const goBoard = (view, preset) => {
    if (view === "orders") return onOpenTab?.("orders");
    if (BOARD_SUB[view]) return onOpenSub?.(BOARD_SUB[view]);
    return onOpenFull?.(view, view, preset ? { preset } : undefined);
  };
  // Fase 3 · P7 (D-07/D-28 HP, keputusan pemilik 26 Okt) — papan PO Custom (& Barang ditahan QC bila suatu saat tampil)
  // = TAUTAN, sama dengan beranda desktop (`isLinkBoard`): tanpa tombol Setujui/Lepas; baris membuka dokumennya —
  // PO custom di layar HP Pesanan Khusus (terfokus), selain itu layar penuh dengan preset papan (Inspeksi `{hold:true}`).
  const openBoardRow = (b, row) => {
    const sub = BOARD_SUB[b.view];
    if (sub && onOpenSubWith) return onOpenSubWith(sub, { id: row.id });
    const link = { ...boardRowLink(b, row), preset: LINK_BOARD_PRESET[b.key] };
    if (onOpenDocument) return onOpenDocument(link);
    return goBoard(b.view, LINK_BOARD_PRESET[b.key]);
  };

  const lihat = (testId, buka) => <Button jenis="teks" onClick={buka} testId={testId}>Semua</Button>;
  const adaPapan = (b) => boardsUnreadable || Number(b.count) > 0 || (b.rows || []).length > 0;   // papan kosong tidak memakan layar
  const angka = [
    { label: "Pesanan bulan ini, termasuk PPN", value: isi(formatCurrency(kpi.total_sales)), hint: isi(`${kpi.orders_count || 0} pesanan`) },
    { label: "Tertagih", value: isi(formatCurrency(kpi.total_collected)), hint: isi(`${formatDecimal(Math.round((kpi.collection_rate || 0) * 1000) / 10)}% tertagih`) },
    { label: "Belum Lunas", value: isi(formatCurrency(kpi.ar_outstanding)), hint: isi(`Tercatat ${formatCurrency(kpi.ar_ledger || 0)} · belum dikirim ${formatCurrency(kpi.exposure || 0)}`) },
    { label: "Lewat Jatuh Tempo", value: isi(formatCurrency(kpi.overdue_amount)), hint: "Lewat 1 hari atau lebih", tone: data && Number(kpi.overdue_amount) > 0 ? "var(--kn-danger-text)" : undefined },
  ].map((x) => ({ ...x, testId: kpiId(x.label) }));
  const rincian = [
    !tanpaMesin && ["Komisi MTD", "Komisi bulan ini", isi(formatCurrency(comm.mtd_accrual)), "Yang sudah terbentuk"],
    !tanpaMesin && ["Proyeksi", "Perkiraan akhir bulan", isi(formatCurrency(comm.projection_month_end)), ""],
    !tanpaMesin && ["Capaian Target", "Capaian target penagihan", isi(`${formatDecimal(target.achievement_pct || 0)}%`), isi(`Tertagih ${formatCurrency(kpi.total_collected)} dari ${formatCurrency(target.amount)}`)],
    ["Pelanggan Saya", "Pelanggan saya", isi(kpi.customers_count || 0), isi(`${kpi.new_customers || 0} baru bulan ini`)],
  ].filter(Boolean);

  return (
    <div className="space-y-3" data-testid="mobile-sales-home">
      <div className="flex gap-2">
        <Button jenis="utama" icon={ShoppingBag} className="flex-1" onClick={onNewOrder} testId="m-home-new-order">Buat pesanan baru</Button>
        {onAskKn && <Button icon={Sparkles} onClick={onAskKn} testId="m-home-ask-kn">Tanya KN</Button>}
      </div>

      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="m-home-error" />

      {/* Urutan = yang dikerjakan sales hari ini: uang titipan, tagihan lewat tempo, kunjungan, barang retur, lalu pesanan. */}
      <MobileCashHoldingCard selectedEntity={selectedEntity} />
      {collections.length > 0 && (
        <Bagian judul="Tagihan lewat tempo" testId="m-home-tagihan" aksi={onOpenSub && lihat("m-home-see-collections", () => onOpenSub("collection"))}>
          {collections.slice(0, 5).map((c) => <Baris key={c.id} judul={c.name} ket={`Belum lunas ${formatCurrency(c.ar_outstanding)}`} nilai={formatCurrency(c.overdue_amount)} nada="text-kn-danger-text" />)}
        </Bagian>
      )}
      <KartuHariIni onBuka={() => onOpenSub?.("visits")} />
      {can(user?.permissions, "sales_return", "view") && <KartuReturBelumKembali onBuka={(fokus) => (fokus && onOpenSubWith ? onOpenSubWith("returns", fokus) : onOpenSub?.("returns"))} />}

      <Bagian judul="Pesanan terbaru" aksi={lihat("m-home-see-orders", () => onOpenTab && onOpenTab("orders"))}>
        {loading && !data ? <EmptyState kind="loading" what="pesanan" compact /> : recent.length === 0 ? <p className="py-4 text-fs-14 text-kn-text-2">Belum ada pesanan.</p>
          : recent.slice(0, 5).map((o) => <Baris key={o.id} judul={o.customer_name || o.number} ket={`${o.number} · ${stageMeta(getStage(o)).label}`} nilai={formatCurrency(o.grand_total)} onClick={onOpenOrder && (() => onOpenOrder(o.id))} />)}
      </Bagian>

      <div className="flex items-center justify-between pt-1">
        <h2 className="m-section-title">Angka saya{data?.period ? `, ${data.period}` : ""}</h2>
        <IconButton icon={RefreshCw} label="Muat ulang" onClick={load} testId="m-home-refresh" />
      </div>
      <MetricRow testId="m-home-angka" items={angka} />
      <div className="m-card px-4 py-1">
        {rincian.map(([id, judul, nilai, ket]) => <Baris key={id} testId={kpiId(id)} judul={judul} ket={ket} nilai={nilai} />)}
      </div>
      {tanpaMesin && <MyIncentiveCard variant="mobile" testId="m-home-my-incentive" />}

      {/* Rincian komisi per SKU + tren (setara desktop) */}
      {!tanpaMesin && comm.strategy === "per_sku" && (
        <Bagian judul="Komisi per barang" testId="m-home-commission-breakdown">
          {(comm.breakdown || []).length === 0
            ? <p className="py-4 text-fs-14 text-kn-text-2">Belum ada komisi bulan ini. Komisi terbentuk saat pembayaran masuk.</p>
            : comm.breakdown.map((b, i) => (
              <Baris key={`${b.sku}-${i}`} testId={`m-home-commission-row-${i}`} judul={b.name} nilaiTestId={`m-home-commission-amount-${i}`}
                ket={jenisRincian(b) === "biasa" ? `${[b.category, b.sku].filter(Boolean).join(" · ")} · ${Number(b.qty_base || 0).toLocaleString("id-ID")} terbayar` : b.price_reason_label}
                nilai={formatCurrency(nilaiKomisi(b).nilai)} nada={kelasNilaiKomisi(b)} />
            ))}
          <Baris judul="Jumlah bulan ini" nilai={formatCurrency(comm.mtd_accrual)} nilaiTestId="m-home-commission-total" />
        </Bagian>
      )}
      {!tanpaMesin && <Bagian judul="Komisi 6 bulan terakhir" testId="m-home-trend">
        {/* Audit UI 24 Okt (HP Beranda) — grafik datar bernilai 0 dulu berlabel "0k" lima kali & sumbu bulan "05…10";
            kini: tanpa komisi → pesan kosong; sumbu Y ringkas (rb/jt), sumbu X nama bulan. */}
        {riwayat === null && !error ? <EmptyState kind="loading" what="grafik" compact /> : history.some((h) => Number(h.incentive) > 0) ? (
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={history} margin={{ top: 8, right: 6, left: -4, bottom: 0 }}>
              <XAxis dataKey="period" tick={{ fontSize: 12 }} tickFormatter={monthLabel} />
              <YAxis tick={{ fontSize: 12 }} tickFormatter={(v) => COMPACT.format(v)} allowDecimals={false} />
              <Tooltip formatter={(v) => [formatCurrency(v), "Komisi"]} />
              <Line type="monotone" dataKey="incentive" stroke="var(--kn-action)" strokeWidth={2} dot={{ r: 2 }} />
            </LineChart>
          </ResponsiveContainer>
        ) : !riwayat ? <p className="py-4 text-fs-14 text-kn-text-2" data-testid="m-home-trend-error">Grafik belum bisa dimuat. Ketuk tombol muat ulang untuk mencoba lagi.</p>
          : <p className="py-4 text-fs-14 text-kn-text-2" data-testid="m-home-trend-empty">Belum ada komisi dalam 6 bulan terakhir. Komisi terbentuk saat pembayaran pelanggan masuk.</p>}
      </Bagian>}

      {/* Trial 22 Okt — "sales keep, sales pending": dulu hanya di beranda Sales desktop; Sales memakai HP.
          Data dibatasi ke pesanan milik sales ini (server: sales_ownership). */}
      <KeepPendingPanel selectedEntity={selectedEntity} testPrefix="m-sales-kp" onOpenDocument={(l) => onOpenOrder?.(l.focus_id)} />

      {customers.length > 0 && (
        <Bagian judul="Pelanggan dan kredit" testId="m-home-customers" aksi={onOpenSub && lihat("m-home-see-customers", () => onOpenSub("crm"))}>
          {customers.slice(0, 6).map((c) => <Baris key={c.id} testId={`m-home-customer-${c.id}`} judul={c.name} nilai={formatCurrency(c.ar_outstanding)}
            ket={[KREDIT[c.status], c.overdue_amount > 0 && `lewat tempo ${formatCurrency(c.overdue_amount)}`].filter(Boolean).join(" · ") || "Kredit aman"} />)}
        </Bagian>
      )}

      {/* Dokumen saya yang menunggu keputusan orang lain: paling bawah, papan kosong tidak ditampilkan. */}
      {boards.some(adaPapan) && (
        <div className="space-y-2" data-testid="m-home-boards">
          {boards.filter(adaPapan).map((b) => {
            const look = boardLook(b.key);
            const asLink = isLinkBoard(b.key);
            return (
              <WaitingQueueBoard key={b.key} board={b} loading={loading && !data} unreadable={boardsUnreadable} onRetry={load}
                mode={asLink ? "link" : "act"}
                /* G6-B R3 (b) — mode keputusan: hanya baris bertautan sendiri (`row.link`, mis. selisih faktur → Order Makloon). */
                onOpenRow={asLink ? (row) => openBoardRow(b, row)
                  : (onOpenDocument ? (row) => onOpenDocument(boardRowLink(b, row)) : undefined)}
                onNavigate={(view) => goBoard(view, asLink ? LINK_BOARD_PRESET[b.key] : null)} onActed={load} icon={look.icon} gotoLabel={look.goto}
                emptyText={isSalesRole && b.owner_scoped && b.key === "special_order" ? "Tidak ada PO custom pelanggan Anda yang menunggu keputusan" : look.empty}
                title={boardTitle(b, look)} testIdBase={`m-home-board-${b.key}`} rowTestIdBase={`m-home-board-${b.key}-row`} />
            );
          })}
        </div>
      )}
    </div>
  );
}
