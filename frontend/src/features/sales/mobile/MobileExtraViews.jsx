/**
 * Layar HP tambahan untuk sales & Admin Sales:
 *  - MobilePriceStatus  : status pengajuan harga khusus (menunggu/disetujui/ditolak), dipakai aplikasi HP MD.
 *  - MobileSampleOrders : Pesanan Sample (SOS-) + rinciannya.
 *  - MobileApprovalWatch: Admin Sales memantau persetujuan yang menunggu (hanya-lihat, E8.1b).
 */
import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useDaftarLokal from "../../../hooks/useDaftarLokal";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { badgeGroup, badgeLabel } from "../../sales_admin/workDeskApi";
import { askReason } from "../../../services/confirmService";
import { actorLabel } from "../../../utils/actorLabel";
import { discountInfo, deciderName } from "../priceApprovals/priceApprovalText";

const list = (d) => (Array.isArray(d) ? d : d?.items || []);
const NADA = { danger: "danger", warn: "warning", ok: "success", info: "info", mute: "neutral" };
/** Lencana status dengan kata & nada yang sama dengan Meja Admin Sales. */
const Status = ({ s, label }) => <StatusBadge status={s} tone={NADA[badgeGroup(s)]} label={label || badgeLabel(s)} />;
/** Daftar HP: cari + saringan, tampil bertahap 20 baris. */
function useDaftarHp(rows, fields, reset) {
  const d = useDaftarLokal(rows, fields, { pageSize: 20, reset });
  const [banyak, setBanyak] = useState(20);
  useEffect(() => { setBanyak(20); }, [d.q, reset]);
  const sisa = d.shown.length - banyak;
  return { ...d, tampil: d.shown.slice(0, banyak),
    kaki: sisa > 0 ? <Button className="mt-2 w-full" onClick={() => setBanyak((n) => n + 20)}>Muat lagi ({sisa.toLocaleString("id-ID")})</Button> : null };
}

const PRICE_FILTERS = [["", "Semua status"], ["pending", "Menunggu"], ["approved", "Disetujui"], ["rejected", "Ditolak"]].map(([key, label]) => ({ key, label }));

export function MobilePriceStatus({ onNew }) {
  const [rows, setRows] = useState(null);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState(null);
  const load = useCallback(() => { setErr(null); axios.get(`${API}/price-approvals`).then((r) => setRows(list(r.data))).catch((e) => { setRows([]); setErr(e); }); }, []);
  useEffect(() => { load(); }, [load]);
  const d = useDaftarHp((rows || []).filter((p) => !status || p.status === status), ["customer_name", "product_name", "sku"], status);
  return (
    <div data-testid="m-price-status">
      <ListToolbar testId="m-price-status-bilah" count={rows ? `${d.shown.length} pengajuan` : ""} actions={onNew && <Button jenis="utama" icon={Plus} onClick={onNew} testId="m-price-status-new">Ajukan</Button>}>
        <SearchInput testId="m-price-status-search" value={d.q} onChange={d.setQ} placeholder="Cari pelanggan atau barang" />
        <FilterSelect testId="m-price-status-filter" ariaLabel="Status pengajuan" value={status} onChange={setStatus} options={PRICE_FILTERS} />
      </ListToolbar>
      <ResponsiveTable mode="cards" testId="m-price-status-daftar" rows={d.tampil} rowTestId={(p) => `m-price-status-${p.id}`} loading={rows === null} error={err} onRetry={load}
        what="pengajuan harga khusus" empty="Belum ada pengajuan harga khusus." filtered={Boolean(status || d.q)} onReset={() => { setStatus(""); d.setQ(""); }} footer={d.kaki}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title" },
          { key: "product_name", header: "Barang", mobile: "subtitle", render: (p) => [p.product_name, Number(p.min_quantity) > 0 && `mulai ${formatQty(p.min_quantity)} ${p.unit || ""}`.trim()].filter(Boolean).join(" · ") },
          { key: "status", header: "Status", mobile: "badge", render: (p) => <Status s={p.is_expired ? "expired" : p.status} label={p.is_expired ? "Kedaluwarsa" : p.status_label} /> },
          { key: "requested_price", header: "Harga diminta", align: "right", render: (p) => formatCurrency(p.requested_price) },
          { key: "normal_price", header: "Harga normal", align: "right", render: (p) => formatCurrency(p.normal_price) },
          /* UAT 24 Okt (audit UI tahap 2) — G2-02: harga di atas normal ditulis "X% di atas harga normal" (dulu "−-3064%"). */
          { key: "selisih", header: "Selisih", align: "right", render: (p) => { const x = discountInfo(p.discount_percent); return x ? <span data-testid={`m-price-status-diff-${p.id}`}>{x.long}</span> : "Sama"; } },
          { key: "created_at", header: "Diajukan", render: (p) => formatDate(p.created_at) },
          { key: "valid_until", header: "Berlaku sampai", render: (p) => (p.valid_until ? formatDate(p.valid_until) : "Tidak ditentukan") },
          { key: "putusan", header: "Keputusan", mobileWrap: true, render: (p) => [deciderName(p) && `oleh ${deciderName(p)}`, p.decision_notes].filter(Boolean).join(": ") || "Belum diputuskan" },
        ]} cardFields={4} />
    </div>
  );
}

const SAMPLE_STATUS = ["waiting_approval", "approved", "confirmed", "shipped", "done", "cancelled"];

export function MobileSampleOrders({ canCancel = false, onBuat }) {
  const [rows, setRows] = useState(null);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => { setErr(""); return axios.get(`${API}/sample-orders`).then((r) => setRows(list(r.data))).catch((e) => { setRows([]); setErr(apiErrorText(e, "Pesanan sample gagal dimuat.")); }); }, []);
  useEffect(() => { load(); }, [load]);
  const cancel = async (o) => {
    const note = await askReason({ title: `Batalkan ${o.number}?`, danger: true });
    if (!note) return;
    try { await axios.post(`${API}/sample-orders/${o.id}/cancel`, { note }); notifySuccess(`${o.number} dibatalkan.`); setOpen(null); load(); }
    catch (e) { setErr(apiErrorText(e, "Pesanan sample gagal dibatalkan.")); }
  };
  const semua = rows || [];
  const d = useDaftarHp(semua.filter((o) => !status || o.status === status), (o) => [o.number, o.customer_name, ...(o.items || []).map((i) => i.product_name)], status);
  const bayar = (o) => (o.sample_billing === "free" ? "Gratis" : `Berbayar, ${badgeLabel(o.sample_payment_status || "pending").toLowerCase()}`);
  return (
    <div data-testid="m-sample-orders">
      <ListToolbar testId="m-sample-bilah" count={rows ? `${d.shown.length} pesanan sample` : ""} actions={onBuat && <Button jenis="utama" icon={Plus} onClick={onBuat} testId="m-sample-new">Buat sample</Button>}>
        <SearchInput testId="m-sample-search" value={d.q} onChange={d.setQ} placeholder="Cari nomor, pelanggan, atau barang" />
        <FilterSelect testId="m-sample-filter" ariaLabel="Status sample" value={status} onChange={setStatus}
          options={[{ key: "", label: "Semua status", count: semua.length }, ...SAMPLE_STATUS.map((k) => ({ key: k, label: badgeLabel(k), count: semua.filter((o) => o.status === k).length }))]} />
      </ListToolbar>
      {semua.length > 0 && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="m-sample-error" />}
      <ResponsiveTable mode="cards" testId="m-sample-daftar" rows={d.tampil} rowTestId={(o) => `m-sample-${o.id}`} onRowClick={setOpen} loading={rows === null} error={semua.length ? null : err || null} onRetry={load}
        what="pesanan sample" empty="Belum ada pesanan sample. Pilih kain di katalog lalu Order sample." filtered={Boolean(status || d.q)} onReset={() => { setStatus(""); d.setQ(""); }} footer={d.kaki}
        columns={[
          { key: "customer_name", header: "Pelanggan", mobile: "title" },
          { key: "grand_total", header: "Nilai", mobile: "amount", render: (o) => (o.sample_billing === "free" ? "Gratis" : formatCurrency(o.grand_total)) },
          { key: "number", header: "Nomor", mobile: "subtitle", render: (o) => `${o.number} · ${formatDate(o.created_at)}` },
          { key: "status", header: "Status", mobile: "badge", render: (o) => <Status s={o.status} /> },
        ]} />
      {open && (
        <DetailPopup open onClose={() => setOpen(null)} title={open.number} subtitle={open.customer_name} badges={<Status s={open.status} />} testId={`m-sample-detail-${open.id}`}
          footer={canCancel && ["waiting_approval", "approved"].includes(open.status) ? <Button jenis="bahaya" onClick={() => cancel(open)} testId={`m-sample-cancel-${open.id}`}>Batalkan sample</Button> : null}>
          <ErrorNotice message={err} onDismiss={() => setErr("")} testId="m-sample-detail-error" />
          <dl className="divide-y divide-kn-divider text-fs-14">
            {(open.items || []).map((it, i) => <div key={i} className="flex justify-between gap-3 py-2"><dt>{it.product_name}</dt><dd className="shrink-0 tabular-nums">{formatQty(it.quantity)} {it.unit}</dd></div>)}
            <div className="flex justify-between gap-3 py-2"><dt className="text-kn-text-2">Pembayaran</dt><dd>{bayar(open)}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="text-kn-text-2">Tanggal</dt><dd>{formatDate(open.created_at)}</dd></div>
          </dl>
          <p className="mt-3 text-fs-14 text-kn-text-2">Gudang memotong sample sesudah {open.sample_billing === "paid" ? "pembayarannya disetujui Finance dan " : ""}Admin Sample mengonfirmasi.</p>
        </DetailPopup>
      )}
    </div>
  );
}

export function MobileApprovalWatch() {
  const [items, setItems] = useState(null);
  const [err, setErr] = useState(null);
  const load = useCallback(() => { setErr(null); axios.get(`${API}/approvals/my-queue`).then((r) => setItems(r.data?.items || r.data?.queue || [])).catch((e) => { setItems([]); setErr(e); }); }, []);
  useEffect(() => { load(); }, [load]);
  const d = useDaftarHp(items || [], ["number", "doc_number", "title", "doc_label", "requester"], "");
  return (
    <div data-testid="m-approval-watch">
      <ListToolbar testId="m-approval-watch-bilah" count={items ? `${d.shown.length} menunggu keputusan orang lain` : ""}>
        <SearchInput testId="m-approval-watch-search" value={d.q} onChange={d.setQ} placeholder="Cari nomor atau judul" />
      </ListToolbar>
      <ResponsiveTable mode="cards" testId="m-approval-watch-daftar" rows={d.tampil} rowTestId={(it, i) => `m-approval-watch-${it.id || i}`} loading={items === null} error={err} onRetry={load}
        what="persetujuan" empty="Tidak ada persetujuan yang menunggu." filtered={Boolean(d.q)} onReset={() => d.setQ("")} footer={d.kaki}
        columns={[
          { key: "number", header: "Dokumen", mobile: "title", render: (it) => it.title || it.doc_label || it.number || it.doc_number },
          /* Audit UI 24 Okt (HP Pantau Persetujuan) — akun teknis tidak tampil mentah; Rp 0 tidak ditampilkan. */
          { key: "amount", header: "Nilai", mobile: "amount", render: (it) => (Number(it.amount) > 0 ? formatCurrency(it.amount) : "") },
          { key: "ket", header: "Keterangan", mobile: "subtitle", render: (it) => [it.number || it.doc_number, it.stage_label || it.stage, it.requester && actorLabel(it.requester)].filter(Boolean).join(" · ") },
          { key: "umur", header: "Menunggu", mobile: "badge", render: (it) => (it.days_waiting == null ? "" : `${it.days_waiting > 0 ? `${it.days_waiting} hari` : "kurang dari 1 hari"}`) },
        ]} />
    </div>
  );
}
