/**
 * ApprovalQueuePanel — isi satu jenis antrean yang layar kerjanya bukan Pusat Persetujuan (transfer, kontrabon, cuti, …):
 * semua dokumennya terbaca di sini, dan yang boleh diputus langsung punya tombolnya di baris.
 *
 * Props: `queue` (baris ringkasan server: key, label, view, preset, count) · `fallback` (cuplikan dokumen bila isi lengkap
 * tidak terbaca) · `perms` · `target` (layar kerjanya; kosong = akun ini tidak membuka layar itu) · `onOpenQueue()` ·
 * `onOpenRow(row)` · `onDecided()` (muat ulang ringkasan).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { formatCurrency } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { apiErrorText } from "../../utils/apiError";
import { tanpaKode } from "../../utils/tanpaKode";
import { useAppNav } from "../../context/AppNavContext";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import DocLink from "../documents/preview/DocLink";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import { QUEUE_DOC_TYPE } from "./inboxTabs";
import { judulBaris, lamaTunggu, muatAntrean, nadaTunggu, namaAntrean, putuskanBaris } from "./queueActions";

const CSV = [
  { key: "number", header: "Dokumen" }, { header: "Keterangan", get: (r) => judulBaris(r.title) },
  { key: "note", header: "Catatan" }, { key: "amount", header: "Nilai", type: "num" },
  { key: "days_waiting", header: "Menunggu (hari)", type: "num" },
];

/** Kolom daftar antrean lain; dipakai juga ringkasan "paling lama menunggu" di tampilan Semua (`jenis`). */
export function kolomAntrean({ perms, base = "approval-inbox-other", jenis = false }) {
  return [
    { key: "number", header: "Dokumen", mobile: "title", lebar: 190,
      render: (o) => (QUEUE_DOC_TYPE[o.key]
        ? <DocLink docType={QUEUE_DOC_TYPE[o.key]} docId={o.id} number={o.number} entityId={o.entity_id} perms={perms}
            className="font-semibold" testId={`${base}-doc-${o.id}`} />
        : <span className="font-semibold">{o.number}</span>) },
    jenis && { key: "queue_label", header: "Jenis", mobile: "subtitle", lebar: 190, render: (o) => namaAntrean(o.queue_label) },
    { key: "title", header: "Keterangan", mobile: jenis ? "field" : "subtitle", lebar: 340,
      render: (o) => [judulBaris(o.title), jenis ? "" : tanpaKode(o.note)].filter(Boolean).join(" · ") },
    !jenis && { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (o) => (o.amount > 0 ? formatCurrency(o.amount) : null) },
    { key: "days_waiting", header: "Menunggu", align: "right", mobile: "badge",
      render: (o) => <span className={nadaTunggu(o.days_waiting)}>{lamaTunggu(o.days_waiting)}</span> },
  ];
}

export default function ApprovalQueuePanel({ queue, fallback = [], perms, target, onOpenQueue, onOpenRow, onDecided, base = "approval-inbox-other" }) {
  const nav = useAppNav();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [salah, setSalah] = useState("");
  const [sibuk, setSibuk] = useState("");
  const urut = useRef(0);
  const key = queue?.key || "";

  const muat = useCallback(async () => {
    const n = ++urut.current;
    setLoading(true); setError(null);
    try {
      const isi = await muatAntrean(key);
      if (n === urut.current) setData(isi);
    } catch (e) { if (n === urut.current) setError(e); } finally { if (n === urut.current) setLoading(false); }
  }, [key]);
  useEffect(() => { setData(null); setSalah(""); muat(); return () => { urut.current += 1; }; }, [muat]);

  const rows = (data?.rows || fallback).map((r) => ({ ...r, key }));
  const d = useDaftarLokal(rows, ["number", "title", "note"], { reset: key });
  const nama = namaAntrean(queue?.label);

  async function putuskan(row) {
    setSalah(""); setSibuk(row.id);
    try {
      const hasil = await putuskanBaris(row, "approval-inbox-queue-confirm");
      if (!hasil) return;
      notifySuccess(`${row.number}: ${hasil.label.toLowerCase()} tersimpan`);
      await muat();
      onDecided?.();
    } catch (e) { setSalah(apiErrorText(e, `${row.number} belum bisa diputus.`)); } finally { setSibuk(""); }
  }
  // Klik baris: ringkasan dokumennya bila ada, selain itu layar kerjanya.
  const buka = (row) => {
    const jenis = QUEUE_DOC_TYPE[key];
    if (jenis && nav.previewsEnabled && canPreview(perms, jenis)) {
      nav.openDocPreview({ docType: jenis, docId: row.id, number: row.number, entityId: row.entity_id });
    } else onOpenRow?.(row);
  };

  return (
    <div data-testid="approval-inbox-queue">
      <ErrorNotice message={salah} onDismiss={() => setSalah("")} testId="approval-inbox-queue-error" />
      <ListToolbar testId="approval-inbox-queue-bar" count={`${d.shown.length} ${nama.toLowerCase()}`}
        actions={<Button icon={ExternalLink} disabled={!target} testId="approval-inbox-queue-open" onClick={onOpenQueue}
          title={target ? undefined : "Layar ini tidak termasuk menu akun Anda"}>Buka layarnya</Button>}>
        <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari nomor atau keterangan" testId="approval-inbox-queue-search" />
      </ListToolbar>
      <ResponsiveTable testId="approval-inbox-queue-table" rows={d.pageRows} rowTestId={(r) => `${base}-${r.id}`} what="dokumen"
        columns={kolomAntrean({ perms, base })} loading={loading} error={rows.length ? null : error} onRetry={muat}
        filtered={!!d.q} onReset={() => d.setQ("")}
        empty={<EmptyState title="Tidak ada yang menunggu." text={`Semua ${nama.toLowerCase()} sudah diputus.`} compact />}
        onRowClick={target || QUEUE_DOC_TYPE[key] ? buka : undefined}
        actions={(r) => (r.action ? (
          <Button kecil sibuk={sibuk === r.id} disabled={!!r.action.blocked_reason} title={r.action.blocked_reason || undefined}
            testId={`${base}-act-${r.id}`} onClick={() => putuskan(r)}>{r.action.label}</Button>
        ) : (
          <Button kecil disabled={!target && !r.link} testId={`${base}-open-${r.id}`} onClick={() => onOpenRow?.(r)}>Buka</Button>
        ))}
        footer={d.shown.length > 0 && (
          <PaginationBar {...d.pager} label="dokumen" testId="approval-inbox-queue-pager"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: `menunggu-${key.replace(/_/g, "-")}` }} />
        )} />
      {data?.hidden > 0 && (
        <p className="mt-2 text-fs-13 text-kn-text-2" data-testid="approval-inbox-queue-hidden">
          {data.hidden} dokumen lain tidak muat di sini. Buka layarnya untuk melihat semuanya.
        </p>
      )}
    </div>
  );
}
