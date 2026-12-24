/**
 * SoTrackerCard — tabel SO aktif di setiap meja: status kini, tahap berikutnya, pemilik tahap.
 * Baris dengan `can_act` mendapat tombol aksi; selebihnya hanya info siapa yang menindaklanjuti.
 * Selesai/batal otomatis hilang (difilter server). 5 baris per halaman, paginasi di kartu.
 *
 * Meja gelombang 1 (§5.1, R7, R18): SETIAP baris bisa dibuka (termasuk yang bukan wewenang meja) di `DeskRowDetail`.
 * Klik tetikus pada baris membuka rincian; baris BUKAN kontrol (tanpa role/tabIndex) — jalur papan ketik = tombol nomor SO.
 * Tombol aksi: aksi di tempat (`inPlaceActions`, dialog meja) langsung dijalankan; aksi pindah layar membuka rincian dulu.
 * G7-L4 — tabel baku `ResponsiveTable` (satu pesanan satu baris; di HP daftar yang sama). `sisaTagihan` (Pantau Keuangan):
 * kolom uangnya sisa tagihan (`outstanding` server), bukan nilai pesanan. `pageSize` = baris per halaman.
 */
import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import usePagedRows from "@/hooks/usePagedRows";
import { isMasked } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { fmtWhen, ageTone } from "./workDeskApi";
import Button, { IconButton } from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import { Angka } from "../finance/tabelUang";
import TableFilterBar, { useTableFilter } from "../../components/TableFilter";
import { HelpTip } from "../../components/ListPageParts";
import DeskRowDetail from "../desks/DeskRowDetail";

// Trial 22 Okt (E7) — Pelacak SO: cari + filter status + urutan.
const TRACKER_SORTS = {
  server: { label: "Bawaan" },
  idle: { label: "Paling lama diam", cmp: (a, b) => Number(b.idle_days || 0) - Number(a.idle_days || 0) },
  newest: { label: "Terbaru dibuat", cmp: (a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")) },
  value: { label: "Nilai terbesar", cmp: (a, b) => Number(b.grand_total || 0) - Number(a.grand_total || 0) },
};
const TRACKER_SORTS_SISA = { ...TRACKER_SORTS,
  value: { label: "Sisa terbesar", cmp: (a, b) => Number(b.outstanding || 0) - Number(a.outstanding || 0) } };
// G3-C (07 §3.2-4) — nilai tersamar server ("••••"): urut "Nilai terbesar" tidak ditawarkan (urutannya membuka peringkat).
const { value: _urutNilai, ...TRACKER_SORTS_MASKED } = TRACKER_SORTS;

/** Baris pelacak → baris meja umum untuk `DeskRowDetail` (aksi hanya bila meja ini berwenang). */
export function trackerRowToDeskRow(r, sisaTagihan = false) {
  return {
    ref_type: "sales_order", ref_id: r.id, number: r.number, title: r.customer_name,
    subtitle: `${r.next_step} · oleh ${r.owner_label}`, value: sisaTagihan ? r.outstanding : r.grand_total, age_days: r.idle_days, at: r.created_at,
    badge: r.status, entity_id: r.entity_id || "", sales_name: r.sales_name,
    action: r.can_act ? r.action : "", action_kind: "tracker", _tracker: r,
  };
}

const TRACKER_QUEUE = { id: "pelacak_so", title: "Pelacak SO", value_label: "Nilai", value_kind: "money" };
const TRACKER_QUEUE_SISA = { ...TRACKER_QUEUE, value_label: "Sisa tagihan" };

export default function SoTrackerCard({
  desk = "me", selectedEntity = "all", onOpen, onOpenFull, testPrefix = "desk", refreshKey = 0, showRefresh = true,
  inPlaceActions = [], currentUser, sisaTagihan = false, pageSize = 5,
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { desk };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      setData((await axios.get(`${API}/desks/so-tracker`, { params })).data); setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat pelacak SO.")); }
    finally { setLoading(false); }
  }, [desk, selectedEntity]);
  // `refreshKey` naik = meja induk baru saja mengubah SO (mis. Periksa & lepas) → muat ulang supaya status tidak basi.
  useEffect(() => { load(); }, [load, refreshKey]);
  const all = data?.rows || [];
  const masked = all.some((r) => isMasked(r.grand_total));
  const f = useTableFilter(all, {
    text: (r) => `${r.number || ""} ${r.customer_name || ""} ${r.sales_name || ""} ${r.next_step || ""} ${r.status_label || ""}`,
    status: (r) => (r.can_act ? "aksi" : r.status_label || ""),
    statusLabel: (s) => (s === "aksi" ? "Aksi di meja ini" : s), sorts: masked ? TRACKER_SORTS_MASKED : sisaTagihan ? TRACKER_SORTS_SISA : TRACKER_SORTS,
  });
  const rows = f.shown;
  const pg = usePagedRows(rows, { pageSize, testId: `${testPrefix}-so-tracker-pager` });
  const p = `${testPrefix}-so-tracker`;
  const inPlace = (row) => inPlaceActions.includes(row?._tracker?.action);
  // Tombol aksi sel: dialog meja langsung; aksi pindah layar → rincian dulu (aksinya di sana, bertanda pindah layar).
  const buka = (r) => setDetail(trackerRowToDeskRow(r, sisaTagihan));
  const act = (r) => { if (inPlaceActions.includes(r.action)) onOpen?.(r); else buka(r); };
  return (
    <section className="section-card self-start" data-testid={p}>
      <div className="section-head">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <h2>Pelacak SO aktif</h2>
          <HelpTip testId={`${p}-help`} label="Tentang Pelacak SO"
            text="SO baru muncul otomatis dan hilang setelah selesai/batal. Tombol aksi hanya muncul bila tahap berikutnya wewenang meja ini; baris lain tetap bisa dibuka untuk dilihat." />
          <span className="rounded-full bg-kn-action-soft px-2 py-0.5 text-fs-12 font-medium text-kn-action" data-testid={`${p}-count`}>{data?.count ?? 0}</span>
          <span className="rounded-full bg-kn-warning-soft px-2 py-0.5 text-fs-12 font-medium text-kn-warning-text" data-testid={`${p}-actionable`}>{data?.actionable ?? 0} aksi di meja ini</span>
        </div>
        {showRefresh && (
          <IconButton icon={RefreshCw} label="Muat ulang pelacak SO" testId={`${p}-refresh`} onClick={load} />
        )}
      </div>
      {all.length > 1 && <TableFilterBar f={f} testId={p} onChange={() => pg.setPage?.(1)} placeholder="Cari nomor, pelanggan, sales, atau tahap" />}
      <div className="max-sm:px-3">
      <ResponsiveTable testId={`${p}-tabel`} rows={pg.pageRows} rowTestId={(r) => `${p}-row-${r.id}`} what="pesanan"
        loading={loading && !data} error={data ? "" : error} onRetry={load} onRowClick={buka} activeKey={detail?.ref_id}
        filtered={f.active} onReset={f.reset} actionsHeader="Tindak lanjut"
        empty={<span data-testid={`${p}-empty`}>{f.active ? "Tidak ada pesanan yang cocok dengan saringan." : "Tidak ada pesanan aktif."}</span>}
        columns={[
          { key: "number", header: "Pesanan", mobile: "title", render: (r) => (
            <button type="button" data-testid={`${p}-number-${r.id}`} className="kn-tautan" title={r.number}
              aria-haspopup="dialog" onClick={(e) => { e.stopPropagation(); buka(r); }}>
              <span className="text-fs-13 font-semibold text-kn-action">{r.number}</span>
            </button>) },
          { key: "customer_name", header: "Pelanggan", mobile: "subtitle", lebar: 180, render: (r) => r.customer_name || "–" },
          { key: "sales_name", header: "Sales", lebar: 110, render: (r) => r.sales_name || "–" },
          { key: "status_label", header: "Status", mobile: "badge", render: (r) => (
            <span className="whitespace-nowrap rounded-full bg-kn-neutral-soft px-2 py-0.5 text-fs-12 font-medium" data-testid={`${p}-status-${r.id}`}>{r.status_label}</span>) },
          { key: "next_step", header: "Tahap berikutnya", lebar: 150, render: (r) => <span title={r.next_step}>{r.next_step}</span> },
          { key: "updated_at", header: "Berubah", render: (r) => (
            <span data-testid={`${p}-time-${r.id}`} title={`Dibuat ${fmtWhen(r.created_at)}, diperbarui ${fmtWhen(r.updated_at)}`}
              className={/danger/.test(ageTone(r.idle_days).cls || "") ? "text-kn-danger-text" : "text-kn-text-2"}>{ageTone(r.idle_days).label} lalu</span>) },
          { key: "nilai", header: sisaTagihan ? "Sisa tagihan (Rp)" : "Nilai (Rp)", align: "right", mobile: "amount",
            render: (r) => <Angka v={sisaTagihan ? r.outstanding : r.grand_total} tebal testId={`${p}-nilai-${r.id}`} /> },
        ]}
        actions={(r) => (r.can_act
          ? <Button kecil jenis="biasa" testId={`${p}-action-${r.id}`} onClick={() => act(r)}>{r.action}</Button>
          : <span className="block truncate text-fs-13 text-kn-text-2 sm:max-w-[130px]" title={`Menunggu ${r.owner_label}`} data-testid={`${p}-info-${r.id}`}><span className="sm:sr-only">Menunggu </span>{r.owner_label}</span>)} />
      </div>
      {data && error && <p className="px-3 py-2 text-fs-13 text-kn-danger-text" data-testid={`${p}-error`}>{error}</p>}
      {rows.length > pageSize && <div className="px-3 pb-2">{pg.pager}</div>}
      {detail && (
        <DeskRowDetail row={detail} queue={sisaTagihan ? TRACKER_QUEUE_SISA : TRACKER_QUEUE} testPrefix={p} inPlace={inPlace} currentUser={currentUser}
          onAction={(row) => onOpen?.(row._tracker)}
          onOpenFull={onOpenFull ? (row) => onOpenFull(row._tracker) : undefined}
          onClose={() => setDetail(null)} />
      )}
    </section>
  );
}
