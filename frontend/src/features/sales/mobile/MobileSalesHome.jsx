import { useEffect, useState, useCallback } from "react";
import {
  Wallet, TrendingUp, Target, Banknote, ShoppingBag, RefreshCw,
  ArrowUpRight, AlertTriangle, Users, ChevronRight, Receipt, Sparkles,
} from "lucide-react";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import axios, { API } from "../../../services/apiClient";
import WaitingQueueBoard from "../../../components/WaitingQueueBoard";
import { boardLook, boardRowLink, boardTitle, isLinkBoard, LINK_BOARD_PRESET, selectWaitingBoards } from "../../../config/waitingBoards";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatCurrency } from "../../../utils/formatters";
import { getStage, stageMeta } from "../../../utils/soStatus";
import KeepPendingPanel from "../../sales_admin/KeepPendingPanel";
import { can, dataScopeOf } from "../../../config/roles";
import KartuHariIni from "../../kunjungan/KartuHariIni";   // G6-D
import KartuReturBelumKembali from "./returns/KartuReturBelumKembali";   // G6-C
import MobileCashHoldingCard from "./MobileCashHoldingCard";   // PM-T4 — kartu "Titipan Saya" (tunai belum disetor)
import MyIncentiveCard from "../../incentive/MyIncentiveCard";   // KM-T5
import { MODE_TANPA_MESIN } from "../../incentive/incentiveModes";   // KA-9 — satu tempat konstanta mode
import { jenisRincian, kelasNilaiKomisi, nilaiKomisi } from "../../incentive/rincianKomisi";   // BTP-5 / M6 — koreksi & saldo potongan

function MiniKpi({ icon: Icon, label, value, sub, color = "#007AFF", loading }) {
  return (
    <div className="m-card p-3" data-testid={`m-kpi-${label.toLowerCase().replace(/\s+/g, "-")}`}>
      <div className="flex items-center gap-2">
        <span className="grid h-7 w-7 place-items-center rounded-lg" style={{ background: `${color}1A` }}>
          <Icon size={15} style={{ color }} />
        </span>
        <span className="text-[11px] font-semibold m-muted leading-tight">{label}</span>
      </div>
      {loading ? (
        <div className="mt-2 h-6 animate-pulse rounded bg-[#F1F2F4]" />
      ) : (
        <p className="mt-1.5 text-[18px] font-bold tabular-nums text-[#1C1C1E] leading-tight">{value}</p>
      )}
      {sub && <p className="mt-0.5 text-[10.5px] m-muted">{sub}</p>}
    </div>
  );
}

// Papan "giliran Anda" menunjuk view desktop → di HP dibuka layar HP bila ada, selain itu tampilan penuh.
const BOARD_SUB = { "price-approvals": "price-status", "special-orders": "special", "internal-requests": "internal", returns: "returns", amendments: "amendments", "customers-crm": "crm" };
const CREDIT_TONE = { ok: ["Aman", "#1B7F4B", "#E6F6EC"], warning: ["Waspada", "#8A5300", "#FFF4E5"], blocked: ["Blokir", "#C0392B", "#FDEDE7"] };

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
  const achievement = Math.min(target.achievement_pct || 0, 100);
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

  return (
    <div className="space-y-3" data-testid="mobile-sales-home">
      <button data-testid="m-home-new-order" onClick={onNewOrder}
        className="primary-button m-press w-full justify-center py-3 text-[14px]">
        <ShoppingBag size={16} /> Buat Pesanan Baru
      </button>

      {onAskKn && (
        <button data-testid="m-home-ask-kn" onClick={onAskKn} className="m-card m-press flex w-full items-center gap-3 p-3 text-left">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-[#6B219A1A]"><Sparkles size={17} className="text-[#6B219A]" /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-[13px] font-bold">Tanya KN</span>
            <span className="block truncate text-[11px] m-muted">Laporan penjualan, pelanggan terbesar, piutang — langsung dari HP</span>
          </span>
          <ChevronRight size={16} className="text-[#C7C7CC]" />
        </button>
      )}

      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="m-home-error" />

      <MobileCashHoldingCard selectedEntity={selectedEntity} />
      <KartuHariIni onBuka={() => onOpenSub?.("visits")} />
      {can(user?.permissions, "sales_return", "view") && <KartuReturBelumKembali onBuka={(fokus) => (fokus && onOpenSubWith ? onOpenSubWith("returns", fokus) : onOpenSub?.("returns"))} />}

      {boards.length > 0 && (
        <div className="space-y-2" data-testid="m-home-boards">
          {boards.map((b) => {
            const look = boardLook(b.key);
            const asLink = isLinkBoard(b.key);
            return (
              <WaitingQueueBoard key={b.key} board={b} loading={loading && !data} unreadable={boardsUnreadable} onRetry={load}
                mode={asLink ? "link" : "act"}
                /* G6-B R3 (b) — mode keputusan: hanya baris bertautan sendiri (`row.link`, mis. selisih faktur → Order Makloon). */
                onOpenRow={asLink ? (row) => openBoardRow(b, row)
                  : (onOpenDocument ? (row) => onOpenDocument(boardRowLink(b, row)) : undefined)}
                onNavigate={(view) => goBoard(view, asLink ? LINK_BOARD_PRESET[b.key] : null)} onActed={load} icon={look.icon} accent={look.accent} gotoLabel={look.goto}
                emptyText={isSalesRole && b.owner_scoped && b.key === "special_order" ? "Tidak ada PO custom pelanggan Anda yang menunggu keputusan" : look.empty}
                title={boardTitle(b, look)} testIdBase={`m-home-board-${b.key}`} rowTestIdBase={`m-home-board-${b.key}-row`} />
            );
          })}
        </div>
      )}

      <div className="flex items-center justify-between px-0.5">
        <h2 className="m-section-title">Performa Saya{data?.period ? ` — ${data.period}` : ""}</h2>
        <button onClick={load} className="text-[#6B6B73]" data-testid="m-home-refresh" aria-label="Muat ulang">
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
        </button>
      </div>

      <div className="grid grid-cols-2 gap-2.5">
        {!tanpaMesin && <MiniKpi icon={Wallet} label="Komisi MTD" value={isi(formatCurrency(comm.mtd_accrual))} sub="Akrual berjalan" color="#34C759" loading={loading} />}
        {!tanpaMesin && <MiniKpi icon={TrendingUp} label="Proyeksi" value={isi(formatCurrency(comm.projection_month_end))} sub="Akhir bulan" color="#007AFF" loading={loading} />}
        <MiniKpi icon={Banknote} label="Pesanan bulan ini, termasuk PPN" value={isi(formatCurrency(kpi.total_sales))} sub={isi(`${kpi.orders_count || 0} pesanan`)} color="#FF9500" loading={loading} />
        <MiniKpi icon={ArrowUpRight} label="Tertagih" value={isi(formatCurrency(kpi.total_collected))} sub={isi(`${Math.round((kpi.collection_rate || 0) * 1000) / 10}% tertagih`)} color="#30D158" loading={loading} />
        <MiniKpi icon={Receipt} label="Belum Lunas" value={isi(formatCurrency(kpi.ar_outstanding))} sub={isi(`Tercatat ${formatCurrency(kpi.ar_ledger || 0)} · belum dikirim ${formatCurrency(kpi.exposure || 0)}`)} color="#007AFF" loading={loading} />
        <MiniKpi icon={AlertTriangle} label="Lewat Jatuh Tempo" value={isi(formatCurrency(kpi.overdue_amount))} sub="Lewat ≥ 1 hari (definisi Piutang)" color="#FF3B30" loading={loading} />
        <MiniKpi icon={Users} label="Pelanggan Saya" value={isi(kpi.customers_count || 0)} sub={isi(`${kpi.new_customers || 0} baru bulan ini`)} color="#8E8E93" loading={loading} />
        {!tanpaMesin && <MiniKpi icon={Target} label="Capaian Target" value={isi(`${target.achievement_pct || 0}%`)} sub={isi(formatCurrency(target.amount))} color="#5856D6" loading={loading} />}
      </div>

      {tanpaMesin && <MyIncentiveCard variant="mobile" testId="m-home-my-incentive" />}

      {/* Target progress */}
      {!tanpaMesin && <div className="m-card p-4">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-[13px] font-bold">Capaian Target Penagihan</h3>
          <span className="text-[12px] font-bold tabular-nums text-[#5856D6]">{isi(`${target.achievement_pct || 0}%`)}</span>
        </div>
        <div className="h-2.5 overflow-hidden rounded-full bg-[#EFF0F2]">
          <div className="h-full rounded-full bg-[#5856D6] transition-all" style={{ width: `${achievement}%` }} />
        </div>
        <div className="mt-2 flex items-center justify-between text-[11px] m-muted">
          <span>Tertagih {isi(formatCurrency(kpi.total_collected))}</span>
          <span>Target {isi(formatCurrency(target.amount))}</span>
        </div>
      </div>}

      {/* Rincian komisi per SKU + tren (setara desktop) */}
      {!tanpaMesin && comm.strategy === "per_sku" && (
        <div className="m-card" data-testid="m-home-commission-breakdown">
          <div className="flex items-center justify-between border-b border-[#EFF0F2] px-4 py-2.5">
            <h3 className="text-[13px] font-bold">Rincian Komisi per SKU</h3>
            <span className="text-[10.5px] m-muted">saat tertagih</span>
          </div>
          <div className="px-4 py-1">
            {(comm.breakdown || []).length === 0 ? (
              <p className="py-5 text-center text-[12px] m-muted">Belum ada komisi bulan ini. Komisi terbentuk saat pembayaran masuk.</p>
            ) : comm.breakdown.map((b, i) => (
              <div key={`${b.sku}-${i}`} className="m-list-row" data-testid={`m-home-commission-row-${i}`}>
                <div className="min-w-0 flex-1"><p className="truncate text-[12.5px] font-semibold">{b.name}</p><p className="text-[10.5px] m-muted">{jenisRincian(b) === "biasa" ? `${b.category || "—"} · ${b.sku} · ${Number(b.qty_base || 0).toLocaleString("id-ID")} terbayar` : b.price_reason_label}</p></div>
                <span className={`text-[12px] font-bold tabular-nums ${kelasNilaiKomisi(b)}`} data-testid={`m-home-commission-amount-${i}`}>{formatCurrency(nilaiKomisi(b).nilai)}</span>
              </div>
            ))}
            <div className="flex justify-between py-2 text-[12px] font-bold"><span>Total akrual MTD</span><span className="tabular-nums text-[#1B7F4B]" data-testid="m-home-commission-total">{formatCurrency(comm.mtd_accrual)}</span></div>
          </div>
        </div>
      )}
      {!tanpaMesin && <div className="m-card p-4" data-testid="m-home-trend">
        <h3 className="mb-2 text-[13px] font-bold">Tren Komisi (6 bulan)</h3>
        {/* Audit UI 24 Okt (HP Beranda) — grafik datar bernilai 0 dulu berlabel "0k" lima kali & sumbu bulan "05…10";
            kini: tanpa komisi → pesan kosong; sumbu Y ringkas (rb/jt), sumbu X nama bulan. */}
        {riwayat === null && !error ? <div className="h-28 animate-pulse rounded bg-[#F1F2F4]" /> : history.some((h) => Number(h.incentive) > 0) ? (
          <ResponsiveContainer width="100%" height={130}>
            <LineChart data={history} margin={{ top: 4, right: 6, left: -10, bottom: 0 }}>
              <XAxis dataKey="period" tick={{ fontSize: 10 }} tickFormatter={monthLabel} />
              <YAxis tick={{ fontSize: 10 }} tickFormatter={(v) => COMPACT.format(v)} allowDecimals={false} />
              <Tooltip formatter={(v) => [formatCurrency(v), "Insentif"]} />
              <Line type="monotone" dataKey="incentive" stroke="#34C759" strokeWidth={2} dot={{ r: 2 }} />
            </LineChart>
          </ResponsiveContainer>
        ) : !riwayat ? <p className="py-6 text-center text-[12px] m-muted" data-testid="m-home-trend-error">Grafik belum bisa dimuat. Ketuk tombol muat ulang untuk mencoba lagi.</p>
          : <p className="py-6 text-center text-[12px] m-muted" data-testid="m-home-trend-empty">Belum ada komisi dalam 6 bulan terakhir — komisi terbentuk saat pembayaran pelanggan masuk.</p>}
      </div>}

      {/* Recent orders */}
      <div className="m-card">
        <div className="flex items-center justify-between border-b border-[#EFF0F2] px-4 py-2.5">
          <h3 className="text-[13px] font-bold">Pesanan Terbaru</h3>
          <button onClick={() => onOpenTab && onOpenTab("orders")} className="inline-flex items-center gap-0.5 text-[12px] font-semibold text-[#0058CC]" data-testid="m-home-see-orders">
            Semua <ChevronRight size={14} />
          </button>
        </div>
        <div className="px-4 py-1">
          {loading ? (
            <div className="py-6 text-center text-[12px] m-muted">Memuat…</div>
          ) : recent.length === 0 ? (
            <div className="py-6 text-center text-[12px] m-muted">Belum ada pesanan.</div>
          ) : recent.slice(0, 5).map((o) => (
            <div key={o.id} className="m-list-row">
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12.5px] font-semibold">{o.number}</p>
                <div className="flex items-center gap-1.5 mt-0.5">
                  <span className={`status-pill ${stageMeta(getStage(o)).cls}`}>{stageMeta(getStage(o)).label}</span>
                  <p className="truncate text-[10.5px] m-muted">{o.customer_name}</p>
                </div>
              </div>
              <span className="text-[12px] font-bold tabular-nums text-[#0058CC]">{formatCurrency(o.grand_total)}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Trial 22 Okt — "sales keep, sales pending": dulu hanya di beranda Sales desktop; Sales memakai HP.
          Data dibatasi ke pesanan milik sales ini (server: sales_ownership). */}
      <KeepPendingPanel selectedEntity={selectedEntity} testPrefix="m-sales-kp" onOpenDocument={(l) => onOpenOrder?.(l.focus_id)} />

      {/* Overdue collections */}
      {collections.length > 0 && (
        <div className="m-card">
          <div className="flex items-center gap-2 border-b border-[#EFF0F2] px-4 py-2.5">
            <Banknote size={15} className="text-[#FF3B30]" />
            <h3 className="text-[13px] font-bold">Penagihan (Lewat Tempo)</h3>
          </div>
          <div className="px-4 py-1">
            {collections.slice(0, 5).map((c) => (
              <div key={c.id} className="m-list-row">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[12.5px] font-semibold">{c.name}</p>
                  <p className="text-[10.5px] m-muted">AR {formatCurrency(c.ar_outstanding)}</p>
                </div>
                <span className="text-[12px] font-bold tabular-nums text-[#C0392B]">{formatCurrency(c.overdue_amount)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Pelanggan saya & kredit */}
      {customers.length > 0 && (
        <div className="m-card" data-testid="m-home-customers">
          <div className="flex items-center justify-between border-b border-[#EFF0F2] px-4 py-2.5">
            <div className="flex items-center gap-2"><Users size={15} className="text-[#5856D6]" /><h3 className="text-[13px] font-bold">Pelanggan Saya & Kredit</h3></div>
            {onOpenSub && <button onClick={() => onOpenSub("crm")} className="inline-flex items-center gap-0.5 text-[12px] font-semibold text-[#0058CC]" data-testid="m-home-see-customers">Semua <ChevronRight size={14} /></button>}
          </div>
          <div className="px-4 py-1">
            {customers.slice(0, 6).map((c) => {
              const [label, fg, bg] = CREDIT_TONE[c.status] || CREDIT_TONE.ok;
              return (
                <div key={c.id} className="m-list-row" data-testid={`m-home-customer-${c.id}`}>
                  <div className="min-w-0 flex-1"><p className="truncate text-[12.5px] font-semibold">{c.name}</p><p className="text-[10.5px] m-muted">AR {formatCurrency(c.ar_outstanding)}{c.overdue_amount > 0 ? ` · lewat ${formatCurrency(c.overdue_amount)}` : ""}</p></div>
                  <span className="rounded px-1.5 py-0.5 text-[10px] font-bold" style={{ color: fg, background: bg }}>{label}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
