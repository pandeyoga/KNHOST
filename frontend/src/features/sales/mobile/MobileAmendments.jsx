import { useEffect, useMemo, useState } from "react";
import AmendmentDetailPanel from "../../finance/amendments/AmendmentDetailPanel";
import Button from "../../../components/Button";
import DetailModal from "../../../components/DetailModal";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PageTabs from "../../../components/PageTabs";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { useDaftarLanjut } from "../../../hooks/useKatalog";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { listAmendments, statusMeta } from "../../finance/amendments/amendmentApi";
import PermintaanPerubahan from "../../orders/perubahan/PermintaanPerubahan";   // G6-B: jendela yang sama dengan komputer
import { bolehAjukanPerubahan } from "../../orders/perubahan/perubahanApi";

const KEADAAN = [
  { key: "pending", label: "Menunggu", status: ["pending_approval"] },
  { key: "applied", label: "Diterapkan", status: ["applied", "auto_applied", "approved"] },
  { key: "rejected", label: "Ditolak", status: ["rejected"] },
];

const KOLOM_PESANAN = [
  { key: "pelanggan", header: "Pelanggan", mobile: "title", render: (o) => o.customer_name || "Pelanggan umum" },
  { key: "nomor", header: "Pesanan", mobile: "subtitle", render: (o) => `${o.number} · ${formatDate(o.created_at)}` },
  { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (o) => formatCurrency(o.grand_total ?? o.total_amount) },
];

const KOLOM_RIWAYAT = [
  { key: "dokumen", header: "Pesanan", mobile: "title", render: (a) => a.doc_number },
  { key: "alasan", header: "Alasan", mobile: "subtitle", render: (a) => a.reason_label },
  { key: "selisih", header: "Selisih", align: "right", mobile: "amount", render: (a) => {
    const d = Number(a.impact?.delta || 0);
    return <span className={d < 0 ? "text-kn-danger-text" : ""}>{d > 0 ? "+" : ""}{formatCurrency(d)}</span>;
  } },
  { key: "status", header: "Status", mobile: "badge", render: (a) => {
    const meta = statusMeta(a.status);
    return <span className="rounded px-1.5 py-0.5 text-fs-12 font-semibold" style={{ background: meta.bg, color: meta.fg }}>{meta.label}</span>;
  } },
  { key: "nomor", header: "Permintaan", render: (a) => a.number },
  { key: "pengaju", header: "Diajukan", render: (a) => [formatDate(a.created_at), a.proposed_by_name || a.proposed_by].filter(Boolean).join(", ") },
];

/** Ubah pesanan versi HP: pilih pesanan lalu isi permintaan; riwayat permintaan beserta statusnya. */
export default function MobileAmendments({ orders = null, user, onRefresh }) {
  const [tab, setTab] = useState("new");
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [keadaan, setKeadaan] = useState("all");
  const [sel, setSel] = useState(null);
  const [rincian, setRincian] = useState("");
  const [loadErr, setLoadErr] = useState(null);
  const load = () => { setLoadErr(null); listAmendments({ doc_type: "sales_order", limit: 100 }).then(setRows).catch((e) => { setRows([]); setLoadErr(e); }); };
  useEffect(() => { load(); }, []);
  // Pesanan dicari di server, jadi pesanan lama tetap ketemu (dulu hanya yang sudah termuat di HP).
  const daftar = useDaftarLanjut({ jalur: "/sales-orders", pageSize: 20, params: { q: q.trim() }, segar: orders });
  const bisaDiubah = useMemo(() => daftar.items.filter((o) => bolehAjukanPerubahan(user?.permissions, o) && (o.items || []).length), [daftar.items, user?.permissions]);
  const jumlah = (k) => (rows || []).filter((a) => k.status.includes(a.status)).length;
  const riwayat = useMemo(() => {
    const s = KEADAAN.find((k) => k.key === keadaan)?.status;
    return (rows || []).filter((a) => !s || s.includes(a.status));
  }, [rows, keadaan]);
  const close = (done) => { setSel(null); if (done) setTab("history"); };
  const memuat = daftar.loading && !daftar.items.length;

  return (
    <div className="space-y-3 p-3" data-testid="m-amendments">
      <ErrorNotice message={loadErr} onRetry={load} testId="m-amendments-load-error" />
      <PageTabs ariaLabel="Ubah pesanan" testId="m-amd-tab" value={tab} onChange={setTab}
        tabs={[{ key: "new", label: "Ubah pesanan" }, { key: "history", label: "Riwayat", count: rows?.length || 0 }]} />
      {tab === "new" && (<>
        <ListToolbar testId="m-amd-bilah">
          <SearchInput testId="m-amd-search" value={q} onChange={setQ} placeholder="Cari nomor atau pelanggan" />
        </ListToolbar>
        <ErrorNotice message={daftar.error} onRetry={daftar.muatUlang} testId="m-amd-orders-error" />
        {memuat && <EmptyState kind="loading" what="pesanan" />}
        {!memuat && !daftar.error && !bisaDiubah.length && (
          <EmptyState kind={q ? "filtered" : "empty"} what="pesanan" text={q ? undefined : "Belum ada pesanan yang bisa diubah."} onReset={() => setQ("")} testId="m-amd-empty" />
        )}
        {bisaDiubah.length > 0 && (
          <ResponsiveTable mode="cards" testId="m-amd-orders" what="pesanan" columns={KOLOM_PESANAN} rows={bisaDiubah} onRowClick={setSel} rowTestId={(o) => `m-amd-order-${o.id}`} />
        )}
        {daftar.hasMore && <Button className="w-full" sibuk={daftar.loading} onClick={daftar.muatLagi} testId="m-amd-more">Muat lagi</Button>}
      </>)}
      {tab === "history" && (<>
        <ListToolbar testId="m-amd-riwayat-bilah" count={rows ? `${riwayat.length} permintaan` : ""}>
          <FilterSelect testId="m-amd-filter" ariaLabel="Status permintaan" value={keadaan} onChange={setKeadaan}
            options={[{ key: "all", label: "Semua status", count: rows?.length || 0 }, ...KEADAAN.map((k) => ({ key: k.key, label: k.label, count: jumlah(k) }))]} />
        </ListToolbar>
        <ResponsiveTable mode="cards" testId="m-amd-history" what="permintaan perubahan" loading={rows === null} columns={KOLOM_RIWAYAT} rows={riwayat} cardFields={2}
          filtered={keadaan !== "all"} onReset={() => setKeadaan("all")} onRowClick={(a) => setRincian(a.id)} rowTestId={(a) => `m-amd-history-${a.id}`} />
      </>)}
      {sel && <PermintaanPerubahan order={sel} onClose={close} onDone={() => { load(); daftar.muatUlang(); onRefresh?.(); }} />}
      {rincian && (
        <DetailModal open onClose={() => setRincian("")} size="lg" label="Rincian perubahan" testId="m-amd-rincian">
          <AmendmentDetailPanel amdId={rincian} currentUser={user} onDecided={() => { load(); daftar.muatUlang(); onRefresh?.(); }} onClose={() => setRincian("")} />
        </DetailModal>)}
    </div>
  );
}
