/** UAT 24 Okt (P7) — menu Perbaikan: roll jadi yang cacat / warnanya meleset diperbaiki, dicelup ulang, atau
 *  di-finishing ulang (internal atau mitra makloon) lalu kembali ke stok dengan biaya dikapitalisasi. */
import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import HelpTip from "../../../components/HelpTip";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import SaringanPt from "../../../components/SaringanPt";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import RepairCreateModal from "./RepairCreateModal";
import RepairOrderDetail, { barangPerbaikan, jumlahPerbaikan, ringkasPerbaikan, StatusPill } from "./RepairOrderDetail";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote from "../ListLimitNote";   // FIX-7 (B3b LST-01)

const TABS = [["", "Semua"], ["draft", "Draf"], ["sent", "Dikirim"], ["done", "Selesai"], ["returning", "Batal, menunggu kembali"], ["cancelled", "Dibatalkan"]];
/** P1-A — bukan status dokumen: selesai, ongkosnya sudah menjadi hutang, tagihannya belum dibuat. Hanya tampil bila ada. */
const PERLU_TAGIHAN = "perlu_tagihan";

const COLUMNS = [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (ro) => <b className="text-kn-action">{ro.number}</b> },
  { key: "barang", header: "Barang", mobile: "title", lebar: 220, render: (ro) => barangPerbaikan(ro) },
  { key: "kind_label", header: "Jenis", priority: 1, lebar: 150 },
  { key: "partner_name", header: "Pelaksana", priority: 2, lebar: 180 },
  { key: "rolls", header: "Roll", align: "right", priority: 3, render: (ro) => formatQty(ro.lines.length) },
  { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (ro) => jumlahPerbaikan(ro) },
  { key: "cost", header: "Biaya", align: "right", priority: 4, render: (ro) => formatCurrency(ro.actual_cost ?? ro.cost_estimate) },
  { key: "created_at", header: "Dibuat", priority: 5, render: (ro) => <span title={ro.created_by ? `Oleh ${ro.created_by}` : undefined}>{formatDate(ro.created_at)}</span> },
  { key: "status", header: "Status", mobile: "badge", render: (ro) => <StatusPill ro={ro} /> },
];

export default function RepairOrdersView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState({ items: [], counts: {} });
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(null);
  const [create, setCreate] = useState(false);
  const [err, setErr] = useState("");           // galat aksi (muat berikutnya, buka rincian)
  const [loadErr, setLoadErr] = useState(null);  // galat memuat daftar
  const [moreBusy, setMoreBusy] = useState(false);
  // FIX-7 (B3b LST-01) — dulu 200 dokumen terbaru tanpa tanda; kini server memberi `total/truncated` → "Muat berikutnya".
  const loadMore = async () => {
    setMoreBusy(true);
    try {
      const r = await axios.get(`${API}/repair-orders`, { params: { status: status || undefined, q: q || undefined, skip: data.items.length } });
      const seen = new Set(data.items.map((x) => x.id));
      setData((d) => ({ ...r.data, items: [...d.items, ...(r.data.items || []).filter((x) => !seen.has(x.id))] }));
    } catch (e) { setErr(apiErrorText(e, "Gagal memuat perbaikan berikutnya.")); } finally { setMoreBusy(false); }
  };
  const load = useCallback(() => {
    setLoading(true);
    axios.get(`${API}/repair-orders`, { params: { status: status || undefined, q: q || undefined } })
      .then((r) => { setData(r.data); setLoadErr(null); }).catch((e) => setLoadErr(e)).finally(() => setLoading(false));
  }, [status, q]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load, selectedEntity]);
  useEffect(() => {
    if (focusDoc?.focus_type === "repair_order" && focusDoc.focus_id) {
      axios.get(`${API}/repair-orders/${focusDoc.focus_id}`).then((r) => setOpen(r.data)).catch(() => {});
      onClearFocus?.();
    }
  }, [focusDoc, onClearFocus]);
  const { [PERLU_TAGIHAN]: perluTagihan = 0, ...perStatus } = data.counts || {};
  const total = Object.values(perStatus).reduce((s, n) => s + n, 0);
  const pilihan = perluTagihan || status === PERLU_TAGIHAN ? [...TABS, [PERLU_TAGIHAN, "Perlu tagihan"]] : TABS;
  const buka = (ro) => axios.get(`${API}/repair-orders/${ro.id}`).then((r) => setOpen(r.data)).catch((e) => setErr(apiErrorText(e, "Rincian perbaikan gagal dibuka.")));
  return (
    <div data-testid="repair-orders-view">
      <ListToolbar testId="repair-header" count={loading ? "Memuat…" : `${formatQty(data.total ?? data.items.length)} perbaikan`}
        actions={(
          <>
            <HelpTip testId="repair-bantuan" text="Roll cacat atau warnanya meleset dikirim untuk diperbaiki, dicelup ulang, atau difinishing ulang, lalu kembali ke stok. Selama dikirim, roll tidak bisa dijual." />
            <ExportMenu dataset="repair_orders" label="perbaikan" testId="repair-export" search={q}
              filters={[status && status !== PERLU_TAGIHAN && ["status", "eq", status]]} sort={[{ key: "created_at", dir: "desc" }]} />
            {can(currentUser?.permissions, "repair_order", "create") && (
              <Button jenis="utama" icon={Plus} onClick={() => setCreate(true)} testId="repair-new">Perbaikan baru</Button>)}
          </>
        )}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari nomor, mitra, roll, atau SKU" testId="repair-search" />
        <SaringanPt />
        <FilterSelect value={status} onChange={setStatus} testId="repair-tab" ariaLabel="Status perbaikan"
          options={pilihan.map(([k, l]) => ({ key: k, label: k ? l : "Semua status", count: k ? data.counts?.[k] || 0 : total, testId: `repair-tab-${k || "all"}` }))} />
      </ListToolbar>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="repair-list-error" />
      <ResponsiveTable testId="repair" rows={loading ? [] : data.items} loading={loading} error={loadErr} onRetry={load} columns={COLUMNS} what="perbaikan"
        empty="Belum ada perbaikan." filtered={Boolean(q.trim() || status)} onReset={() => { setQ(""); setStatus(""); }} onRowClick={buka} activeKey={open?.id} />
      {!loading && <ListLimitNote noun="perbaikan" onMore={loadMore} loading={moreBusy} testId="repair-limit"
        meta={data.total !== undefined ? { total: data.total, truncated: data.items.length < data.total, shown: data.items.length, skip: 0 } : null} />}
      {open && (
        <DetailPopup open onClose={() => { setOpen(null); load(); }} title={open.number} subtitle={ringkasPerbaikan(open)} badges={<StatusPill ro={open} />}
          testId="repair-rinci" maxWidth="max-w-5xl">
          <RepairOrderDetail ro={open} currentUser={currentUser} onChanged={setOpen} />
        </DetailPopup>
      )}
      {create && <RepairCreateModal onClose={() => setCreate(false)} onCreated={(ro) => { setCreate(false); load(); setOpen(ro); }} />}
    </div>
  );
}
