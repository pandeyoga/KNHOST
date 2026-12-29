/**
 * PK-31 — bagian layar Konsolidasi Grup untuk eliminasi PER BULAN dan persen kepemilikan (K-10).
 *
 *  · `OwnershipShare` — baris **Bagian non-pengendali** dan **Bagian pemilik induk** (laba & ekuitas) di bawah
 *    matriks; tidak dirender bila semua PT 100 %.
 *  · `PeriodStaleNotice` — eliminasi bulan beku berbeda dari hitung ulang (ada jurnal mundur ke bulan tertutup).
 *  · `AutoEliminationsByMonth` — entri eliminasi otomatis antar-PT dikelompokkan per bulan; lencana **Beku** (bulan
 *    sudah ditutup di PT penjual & pembeli) dan **Bulan berjalan** (dihitung sampai tanggal laporan, tidak disimpan);
 *    kotak cari nomor transaksi/PT.
 *    G7-L5 — satu baris per bulan; klik baris = rincian transaksi dan jurnalnya.
 */
import { useMemo, useState } from "react";
import { AlertTriangle } from "lucide-react";
import { formatDate } from "../../utils/formatters";
import DetailPopup from "../../components/DetailPopup";
import { SearchInput } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { angkaRp } from "./ReportTable";

/** Baris jurnal eliminasi: akun, debit, kredit (dipakai rincian bulan dan rincian eliminasi manual). */
export function TabelJurnal({ lines, testId }) {
  return (
    <ResponsiveTable testId={testId} rows={lines || []} rowKey={(l, i) => `${l.account_code}-${i}`} empty="Tidak ada baris jurnal."
      columns={[
        { key: "akun", header: "Akun", mobile: "title", lebar: 360, render: (l) => <><span className="mr-2 text-kn-text-2">{l.account_code}</span>{l.account_name}</> },
        { key: "debit", header: "Debit (Rp)", align: "right", render: (l) => (l.debit > 0 ? angkaRp(l.debit) : "—") },
        { key: "credit", header: "Kredit (Rp)", align: "right", render: (l) => (l.credit > 0 ? angkaRp(l.credit) : "—") },
      ]} />
  );
}

/** True bila ada PT di laporan yang kepemilikannya < 100 %. */
export function hasMinority(entities) {
  return (entities || []).some((e) => Number(e.ownership_pct ?? 100) < 100);
}

export function OwnershipShare({ data, year, asOf }) {
  const k = data?.consolidated || {};
  if (!hasMinority(data?.entities)) return null;
  const rows = [
    { key: "nci", label: "Bagian non-pengendali", ni: k.nci_net_income, eq: k.nci_equity },
    { key: "parent", label: "Bagian pemilik induk", ni: k.net_income_parent, eq: k.equity_parent },
  ];
  return (
    <div className="mt-4" data-testid="cons-ownership-share">
      <h3 className="mb-2 text-fs-14 font-bold">Pembagian menurut kepemilikan</h3>
      <ResponsiveTable rows={rows} rowKey="key" rowTestId={(r) => `cons-share-${r.key}`}
        columns={[
          { key: "label", header: "Bagian", mobile: "title", render: (r) => <b>{r.label}</b> },
          { key: "ni", header: `Laba bersih ${year} (Rp)`, align: "right", render: (r) => <span data-testid={`cons-share-${r.key}-ni`}>{angkaRp(r.ni)}</span> },
          { key: "eq", header: `Ekuitas per ${formatDate(asOf)} (Rp)`, align: "right", render: (r) => <span data-testid={`cons-share-${r.key}-eq`}>{angkaRp(r.eq)}</span> },
        ]} />
      <p className="mt-1 text-fs-12 text-kn-text-2">
        Bagian non-pengendali = laba dan ekuitas tiap PT × (100% dikurangi kepemilikan grup). Eliminasi antar-PT seluruhnya ditanggung pemilik induk.
      </p>
    </div>
  );
}

const bulanDari = (rows) => [...new Set((rows || []).map((s) => s.period_label || s.period_key).filter(Boolean))];

export function PeriodStaleNotice({ stale }) {
  const list = Array.isArray(stale) ? stale : [];
  if (list.length === 0) return null;
  return (
    <div className="notice-bar warning !items-start" role="alert" data-testid="cons-period-stale">
      <AlertTriangle size={14} className="mt-0.5 shrink-0" />
      <div className="min-w-0">
        <p className="font-semibold">
          Eliminasi bulan {bulanDari(list).join(", ")} berbeda dari hitung ulang karena ada jurnal mundur. Periksa
          sebelum memakai laporan ini.
        </p>
        <p className="text-fs-12">
          Transaksi: {list.map((s) => s.number || "tanpa nomor").join(", ")}. Angka bulan yang sudah ditutup tetap memakai
          entri beku.
        </p>
      </div>
    </div>
  );
}

function MonthBadges({ rows }) {
  return (
    <>
      {rows.some((e) => e.frozen) && <StatusBadge testId="cons-month-frozen" tone="neutral" icon="lock" label="Beku" title="Bulan ini sudah ditutup di kedua PT" />}
      {rows.some((e) => e.partial) && <StatusBadge testId="cons-month-running" tone="info" icon="clock" label="Bulan berjalan" title="Dihitung sampai tanggal laporan" />}
    </>
  );
}

export function AutoEliminationsByMonth({ entries }) {
  const [q, setQ] = useState("");
  const [buka, setBuka] = useState("");
  const list = Array.isArray(entries) ? entries : [];
  const bulan = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const hit = (e) => !needle || [e.seller_number, e.name, e.entity_from, e.entity_to]
      .some((v) => String(v || "").toLowerCase().includes(needle));
    const by = new Map();
    list.filter(hit).forEach((e) => {
      const k = e.period_key || (e.effective_date || "").slice(0, 7);
      if (!by.has(k)) by.set(k, []);
      by.get(k).push(e);
    });
    return [...by.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1)).map(([kunci, rows]) => ({
      kunci, rows, label: rows[0]?.period_label || kunci, total: rows.reduce((s, e) => s + (Number(e.total_debit) || 0), 0) }));
  }, [list, q]);
  if (list.length === 0) return null;
  const terbuka = bulan.find((b) => b.kunci === buka);
  return (
    <section className="mb-5" data-testid="cons-auto-elims">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        <h3 className="text-fs-14 font-bold">Eliminasi otomatis per bulan</h3>
        <span className="text-fs-13 text-kn-text-2">{list.length} transaksi antar-PT</span>
        {list.length > 5 && <div className="ml-auto"><SearchInput value={q} onChange={setQ} placeholder="Cari nomor transaksi" testId="cons-auto-elims-search" /></div>}
      </div>
      <ResponsiveTable rows={bulan} rowKey="kunci" rowTestId={(b) => `cons-month-${b.kunci}`} onRowClick={(b) => setBuka(b.kunci)} activeKey={buka}
        empty={<p className="py-4 text-center" data-testid="cons-auto-elims-none">Tidak ada eliminasi yang cocok dengan pencarian.</p>}
        columns={[
          { key: "label", header: "Bulan", mobile: "title", render: (b) => <b>{b.label}</b> },
          { key: "jumlah", header: "Transaksi", align: "right", mobile: "subtitle", render: (b) => `${b.rows.length} transaksi` },
          { key: "total", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (b) => angkaRp(b.total) },
          { key: "status", header: "Status", mobile: "badge", render: (b) => <MonthBadges rows={b.rows} /> },
        ]} />
      {terbuka && (
        <DetailPopup open onClose={() => setBuka("")} testId="cons-month-detail" title={`Eliminasi ${terbuka.label}`} subtitle={`${terbuka.rows.length} transaksi antar-PT`}
          badges={<MonthBadges rows={terbuka.rows} />}>
          <div className="space-y-4">
            {terbuka.rows.map((e) => (
              <section key={`${e.source_g6_pair_id}-${terbuka.kunci}`} data-testid={`cons-auto-elim-${e.source_g6_pair_id}-${terbuka.kunci}`}>
                <h4 className="mb-1 text-fs-13 font-bold">{e.seller_number || e.source_g6_pair_id}, berlaku {formatDate(e.effective_date)}{e.partial ? " (sampai tanggal laporan)" : ""}</h4>
                <TabelJurnal lines={e.lines} />
              </section>
            ))}
          </div>
        </DetailPopup>
      )}
    </section>
  );
}
