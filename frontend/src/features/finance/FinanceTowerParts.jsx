/**
 * FinanceTowerParts (FINANCE) — sub-panel dashboard Control Tower.
 * Dipisah agar FinanceTowerView tetap < 500 baris (batas guardrail).
 *
 * Pola UI 16 Nov (04_POLA_UI §1.5 · masukan pemilik M32): tiap kartu/panel angka punya jalan ke daftar sumbernya —
 * rasio → Laporan Keuangan (Laba-Rugi/Neraca), umur & terbesar → Piutang / Tagihan Pemasok, nama → kartu pelanggan/
 * pemasok, rincian kas → Rekening & Saldo. `onOpen` / `openReport(tab)` dari layar induk = `undefined` bila peran tidak
 * boleh membuka layar itu (kartu tampil tanpa tautan, bukan tombol mati).
 */
import {
  ChevronRight, TrendingUp, PieChart as PieIcon, Users, Truck, Scale, Landmark, Percent, PiggyBank,
} from "lucide-react";
import { FC, Panel, EmptyState, formatCurrency } from "./financeShared";
import { isZeroMetric, MetricRow } from "../../components/ListPageParts";
import Grafik from "../../components/Grafik";
import { WARNA_UANG, WARNA_UMUR } from "../../utils/warnaGrafik";
import { CustomerCardLink, SupplierCardLink } from "./cards/partyCards";
import FinReportLink from "./FinReportLink";

/** Tautan baku di kepala panel ("Buka Piutang ›"); tanpa `onClick` (peran tak boleh membuka) → tidak dirender. */
export function PanelLink({ onClick, label, testId }) {
  if (!onClick) return null;
  return (
    <button type="button" className="link-button text-left" onClick={onClick} data-testid={testId}>
      {label} <ChevronRight size={12} aria-hidden="true" />
    </button>
  );
}

export function MonthlyTrendPanel({ monthly }) {
  const rows = monthly || [];
  const empty = rows.length === 0 || !rows.some((m) => m.revenue || m.expense || m.net_income);
  const withExpense = rows.map((m) => ({ ...m, expense: (m.cogs || 0) + (m.opex || 0) }));
  return (
    <Panel title="Tren bulanan" icon={TrendingUp} testId="tower-monthly"
      actions={<FinReportLink testId="tower-monthly-link" label="Laba rugi" />}>
      {empty ? (
        <EmptyState icon={TrendingUp} title="Belum ada pendapatan atau beban tahun ini" testId="tower-monthly-empty" />
      ) : (
        <Grafik testId="tower-grafik" label="Tren bulanan" data={withExpense} tinggi={280} judulKolom="Bulan" seri={[
          { key: "revenue", nama: "Pendapatan", warna: WARNA_UANG.masuk, ringkas: "jumlah" },
          { key: "expense", nama: "Beban", warna: WARNA_UANG.keluar, ringkas: "jumlah" },
          { key: "net_income", nama: "Laba bersih", jenis: "garis", warna: WARNA_UANG.hasil, ringkas: "jumlah" }]} />
      )}
    </Panel>
  );
}

// Audit UI 24 Okt (092/093): rasio dulu "2722.02x" (desimal titik, tanpa batas). Desimal koma;
// di atas 50x angka tidak bermakna (kewajiban lancar hampir nol) → "> 50x", angka persis di tooltip.
const RATIO_CAP = 50;
const fmtRatio = (v) => {
  if (v == null || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  if (n > RATIO_CAP) return `> ${RATIO_CAP}x`;
  return `${n.toLocaleString("id-ID", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}x`;
};
const fmtPctId = (v, d = 1) => (v == null ? "—" : `${Number(v).toLocaleString("id-ID", { minimumFractionDigits: d, maximumFractionDigits: d })}%`);

/** M32 — kartu rasio = tautan ke laporan sumbernya: marjin → Laba-Rugi, rasio neraca → Neraca. `openReport(tab)` →
 *  handler klik (atau `undefined` bila peran tidak boleh membuka Laporan Keuangan). */
export function RatiosStrip({ ratios, openReport = () => undefined }) {
  const r = ratios || {};
  const capped = (v) => Number(v) > RATIO_CAP;
  const items = [
    // Fase 3 · P4 (D-10) — Marjin Bersih tampil SEKALI di dasbor (dulu juga di baris KPI Laba-Rugi).
    { k: "gross", label: "Marjin Kotor", value: fmtPctId(r.gross_margin), icon: Percent, hint: "laba kotor ÷ pendapatan, tahun berjalan", tab: "pl" },
    { k: "net", label: "Marjin Bersih", value: fmtPctId(r.net_margin), icon: Percent, hint: "laba bersih ÷ pendapatan, tahun berjalan", tab: "pl" },
    { k: "current", label: "Rasio Lancar", value: fmtRatio(r.current_ratio), icon: Scale, tab: "bs",
      hint: capped(r.current_ratio) ? "kewajiban lancar hampir nol" : "aset lancar ÷ kewajiban lancar" },
    { k: "der", label: "Hutang dibanding modal", value: fmtRatio(r.debt_to_equity), icon: Landmark, tab: "bs",
      hint: "total kewajiban ÷ modal" },
  ];
  return (
    <MetricRow testId="tower-ratios" items={items.map((it) => ({
      label: it.label, value: it.value, icon: it.icon, hint: it.hint, testId: `tower-ratio-${it.k}`,
      onClick: openReport(it.tab),
    }))} />
  );
}

function AgingBars({ data, testId }) {
  return (
    <Grafik testId={testId} label="Umur tagihan" data={data} x="name" bentuk="datar" nilaiDiUjung tabel={false} lebarNama={124}
      seri={[{ key: "value", nama: "Sisa tagihan" }]} warnaButir={(r) => r.color} kosong="Tidak ada tagihan yang belum lunas." />
  );
}

export function ArAgingPanel({ ar, onOpen }) {
  const a = ar?.aging || {};
  // PK-41 (RP-12) — judul kelompok dari `bucket_labels` server (batas `ar.aging_buckets`); bawaan 30/60/90 hari.
  const lbl = Object.fromEntries((ar?.bucket_labels || []).map((b) => [b.key, b.label]));
  const pakai = (k) => !(ar?.bucket_labels || []).length || k in lbl;   // kolom yang tidak dipakai batas PT disembunyikan
  const data = [
    { key: "current", name: lbl.current || "Belum jatuh tempo", value: a.current || 0, color: WARNA_UMUR[0] },
    { key: "b1_30", name: lbl.b1_30 || "1–30 hari", value: a.b1_30 || 0, color: WARNA_UMUR[1] },
    { key: "b31_60", name: lbl.b31_60 || "31–60 hari", value: a.b31_60 || 0, color: WARNA_UMUR[2] },
    { key: "b61_90", name: lbl.b61_90 || "61–90 hari", value: a.b61_90 || 0, color: WARNA_UMUR[3] },
    { key: "b90_plus", name: lbl.b90_plus || "> 90 hari", value: a.b90_plus || 0, color: WARNA_UMUR[4] },
  ].filter((d) => pakai(d.key));
  return (
    <Panel title="Umur piutang" icon={Users} testId="tower-ar-aging"
      actions={<PanelLink onClick={onOpen} label="Buka Piutang" testId="tower-ar-aging-open" />}>
      <AgingBars data={data} testId="tower-ar-aging-chart" />
    </Panel>
  );
}

/** Batang umur hutang: kelompok dan judulnya dari `aging_labels` server (batas `ap.aging_buckets`), pintu yang sama dengan
 *  Hutang › Tagihan, jadi susunannya kembar dengan umur piutang. Tanpa jawaban server = kelompok bawaan. */
const UMUR_HUTANG = [["not_due", "Belum jatuh tempo"], ["1-30", "1–30 hari"], ["31-60", "31–60 hari"], ["61-90", "61–90 hari"], [">90", "> 90 hari"]];
export function apAgingData(ap) {
  const lbl = Object.fromEntries((ap?.aging_labels || []).map((b) => [b.key, b.label]));
  return UMUR_HUTANG.map(([key, bawaan], i) => ({ key, name: lbl[key] || bawaan, value: ap?.aging?.[key] || 0, color: WARNA_UMUR[i] }))
    .filter((d) => !ap?.aging_labels?.length || d.key in lbl);   // kelompok yang tidak dipakai batas PT disembunyikan
}

export function ApAgingPanel({ ap, onOpen }) {
  const data = apAgingData(ap);
  return (
    <Panel title="Umur hutang" icon={Truck} testId="tower-ap-aging"
      actions={<PanelLink onClick={onOpen} label="Buka Tagihan Pemasok" testId="tower-ap-aging-open" />}>
      <AgingBars data={data} testId="tower-ap-aging-chart" />
    </Panel>
  );
}

export function TopArPanel({ ar, onOpen, perms }) {
  const rows = ar?.top || [];
  return (
    <Panel title="Piutang terbesar" icon={Users} testId="tower-top-ar"
      actions={<PanelLink onClick={onOpen} label="Buka Piutang" testId="tower-top-ar-open" />}>
      {rows.length === 0 ? <p className="text-fs-12 text-kn-text-2 py-3 text-center">Tidak ada piutang.</p> : (
        <div className="space-y-1.5">
          {rows.map((c, i) => (
            <div key={i} data-testid={`tower-ar-row-${i}`} className="flex items-center justify-between gap-2 text-fs-12 border-b border-kn-divider last:border-0 pb-1.5">
              {/* M32 — nama pelanggan membuka kartu pelanggan (piutang, tagihan, riwayat). */}
              <CustomerCardLink id={c.customer_id} name={c.customer_name} perms={perms} testId={`tower-ar-card-${i}`}
                className="min-w-0 flex-1 break-words text-left font-semibold" />
              <div className="shrink-0 text-right"><span className="tabular-nums font-semibold text-kn-success-text">{formatCurrency(c.outstanding)}</span>
                {c.oldest_days > 0 && <span className="block text-fs-12 text-kn-danger-text">telat {c.oldest_days} hari</span>}</div>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

export function TopApPanel({ ap, onOpen, perms }) {
  const rows = ap?.top || [];
  return (
    <Panel title="Hutang terbesar" icon={Truck} testId="tower-top-ap"
      actions={<PanelLink onClick={onOpen} label="Buka Tagihan Pemasok" testId="tower-top-ap-open" />}>
      {rows.length === 0 ? <p className="text-fs-12 text-kn-text-2 py-3 text-center">Tidak ada hutang.</p> : (
        <div className="space-y-1.5">
          {rows.map((b, i) => (
            <div key={i} data-testid={`tower-ap-row-${i}`} className="flex items-center justify-between gap-2 text-fs-12 border-b border-kn-divider last:border-0 pb-1.5">
              <SupplierCardLink id={b.party_id} name={b.party || b.number} perms={perms} testId={`tower-ap-card-${i}`}
                className="min-w-0 flex-1 break-words text-left font-semibold" />
              {/* G1-38 — per pemasok (bukan per tagihan): sisa + jumlah tagihan, seperti panel piutang. */}
              <div className="shrink-0 text-right"><span className="tabular-nums font-semibold text-kn-danger-text">{formatCurrency(b.amount)}</span>
                {(b.bill_count || 0) > 0 && <span className="block text-fs-12 text-kn-text-2">{b.bill_count} tagihan</span>}</div>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

// Fase 3 · P4 (D-10) — total "Posisi Kas" sudah di kartu KPI atas (label sumber K-02); panel ini hanya RINCIAN per
// akun, supaya angka yang sama tidak tampil dua kali di satu layar.
export function CashPanel({ cash, onOpen }) {
  const accounts = cash?.accounts || [];
  return (
    <Panel title="Kas per akun" icon={PieIcon} testId="tower-cash-panel"
      actions={<PanelLink onClick={onOpen} label="Rekening & Saldo" testId="tower-cash-open" />}>
      {accounts.length === 0 ? <p className="text-fs-12 text-kn-text-2 py-3 text-center">Belum ada akun kas/bank bersaldo.</p> : (
        <div className="space-y-1.5">
          {accounts.map((a) => (
            <div key={a.code} className="flex items-center justify-between gap-3 text-fs-12 border-b border-kn-divider last:border-0 pb-1.5">
              <span className="text-kn-text-2"><span className="text-fs-12 text-kn-text-2 mr-1.5">{a.code}</span>{a.name}</span>
              <span className="tabular-nums font-semibold text-kn-text">{formatCurrency(a.balance)}</span>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

/**
 * Fase 3 · P4 (D-10) — SATU kartu ringkas Laba-Rugi YTD (dulu 4 kartu KPI terpisah + Marjin Bersih ganda).
 * Rincian laba-rugi hanya di Laporan Keuangan (tautan di kepala kartu).
 */
function PlStat({ label, value, sub, tone = "text-kn-text", testId }) {
  const zero = isZeroMetric(value);
  return (
    <div className="min-w-0" data-testid={testId}>
      <p className="text-fs-12 font-bold text-kn-text-2">{label}</p>
      <p className={`text-fs-16 font-bold tabular-nums break-words ${zero ? "text-kn-text-2" : tone}`}
        data-testid={`${testId}-value`}>{value}</p>
      {sub && <p className="text-fs-12 text-kn-text-2 mt-0.5">{sub}</p>}
    </div>
  );
}

export function PlYtdCard({ ytd = {}, mtd = {}, year }) {
  const net = ytd.net_income ?? 0;
  return (
    <Panel title={`Laba rugi ${year || ""}`.trim()} icon={PiggyBank} testId="tower-pl-ytd"
      actions={<FinReportLink testId="tower-pl-link" />}>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">
        <PlStat testId="tower-kpi-rev-ytd" label="Pendapatan tahun ini" value={formatCurrency(ytd.revenue)} tone="text-kn-success-text" />
        <PlStat testId="tower-kpi-net-ytd" label={net >= 0 ? "Laba bersih tahun ini" : "Rugi bersih tahun ini"} value={formatCurrency(net)} tone={net >= 0 ? "text-kn-text" : "text-kn-danger-text"} />
        {/* Audit UI 24 Okt (085↔092): pendapatan JURNAL bulan berjalan (diakui saat kirim) — beda dengan
            "Nilai Pesanan 30 Hari" di Analitik › Ringkasan. */}
        <PlStat testId="tower-kpi-rev-mtd" label="Pendapatan bulan ini" value={formatCurrency(mtd.revenue)}
          sub={`${(mtd.net_income ?? 0) >= 0 ? "laba" : "rugi"} bersih ${formatCurrency(mtd.net_income)}`} />
      </div>
    </Panel>
  );
}
