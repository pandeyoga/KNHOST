/**
 * AdminAuditList — tab "Catatan audit" (Pengaturan › Sistem › Integrasi & Audit).
 *
 * G7-L6 — halaman, pencarian, dan saringan dikerjakan server (`GET /audit-logs?page=…`; dulu 500 baris dimuat sekaligus dan
 * saringannya diabaikan server). Pilihan saringan berasal dari catatan PT ini. Klik baris = rincian, termasuk isi
 * sebelum dan sesudah. Kode aksi dan id hanya di keterangan sorot (UAT 24 Okt, G5-01).
 */
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import KNDatePicker from "../../components/KNDatePicker";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { auditActionInfo, moduleLabel } from "../../config/auditLabels";   // X-2 · G0-16
import { roleLabel } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { usePagedList } from "../../hooks/usePagedList";
import { actorLabel } from "../../utils/actorLabel";
import { docStatusLabel } from "../../utils/docStatus";
import { formatCurrency, formatDateTime } from "../../utils/formatters";
import Rincian from "../settings/Rincian";

const AUDIT_RES_LABEL = {
  user: "Akun pengguna", sales_order: "Pesanan penjualan", purchase_order: "Pesanan pembelian", uom: "Satuan",
  document_template: "Template dokumen", product: "Produk", customer: "Pelanggan", wms_task: "Tugas gudang",
  design_gallery: "Galeri desain", journal_entry: "Jurnal", vendor_bill: "Tagihan pemasok", settings: "Pengaturan",
};
const auditResource = (t) => (t ? AUDIT_RES_LABEL[t] || moduleLabel(t) : "");
const AUDIT_FIELD_LABEL = {
  email: "Email", role: "Peran", status: "Status", name: "Nama", number: "Nomor", order_number: "Nomor pesanan",
  po_number: "Nomor PO", code: "Kode", amount: "Nilai", grand_total: "Total", quantity: "Jumlah", reason: "Alasan",
  customer_name: "Pelanggan", supplier_name: "Pemasok", grade: "Grade", perangkat_keluar: "Perangkat lain yang keluar",
};
const auditFieldValue = (k, v) => (k === "role" ? roleLabel(v) : k === "status" ? docStatusLabel(v)
  : ["amount", "grand_total"].includes(k) && Number.isFinite(Number(v)) ? formatCurrency(v) : String(v));
/** Ringkasan satu baris: isian yang dikenal saja; sisanya dibaca di rincian. */
export function auditSummary(log) {
  const src = log.after ?? log.details ?? {};
  const isi = src && typeof src === "object" && !Array.isArray(src)
    ? Object.keys(src).filter((k) => AUDIT_FIELD_LABEL[k] && src[k] != null && src[k] !== "" && typeof src[k] !== "object").slice(0, 3)
      .map((k) => `${AUDIT_FIELD_LABEL[k]}: ${auditFieldValue(k, src[k])}`) : [];
  return [log.reason && `Alasan: ${log.reason}`, ...isi].filter(Boolean).join(", ");
}
/** Isian yang berubah (dikenal labelnya): [label, sebelum, sesudah]. */
export function auditChanges(log) {
  const b = log.before && typeof log.before === "object" ? log.before : {};
  const a = log.after && typeof log.after === "object" ? log.after : {};
  return Object.keys(AUDIT_FIELD_LABEL).filter((k) => (k in a || k in b) && typeof (a[k] ?? b[k]) !== "object" && String(a[k] ?? "") !== String(b[k] ?? ""))
    .map((k) => [AUDIT_FIELD_LABEL[k], b[k] == null || b[k] === "" ? "" : auditFieldValue(k, b[k]), a[k] == null || a[k] === "" ? "" : auditFieldValue(k, a[k])]);
}
/** Peran pelaku: "system/demo" bukan peran — login mencatat peran akun di `after.role`; job sistem = "Sistem". */
const auditRole = (log) => {
  const r = String(log.role || "");
  if (r && !r.startsWith("system")) return roleLabel(r);
  if (log.action === "login" && log.after?.role) return roleLabel(log.after.role);
  return actorLabel(log.actor) === "Sistem" ? "Sistem" : "";
};
const auditTech = (log) => `Kunci aksi: ${log.action} · ${log.entity_type || "-"}: ${log.entity_id || "-"}`;
// Fase 4 · R6 (G5-01) — server kini mengirim `doc_number` (nomor dokumen/nama yang bisa dibaca, bukan id teknis):
// "Pesanan penjualan KSC/SO-00012" alih-alih hanya jenis datanya.
const auditDoc = (log) => [auditResource(log.entity_type), log.doc_number].filter(Boolean).join(" ");
/** Isi berkas unduhan: sama dengan kolom di layar, ditambah alasan. */
const KOLOM_UNDUH = [
  { key: "timestamp", header: "Waktu", type: "datetime" }, { key: "actor", header: "Pelaku", get: (l) => actorLabel(l.actor) },
  { key: "action", header: "Kejadian", get: (l) => auditActionInfo(l.action).label }, { key: "doc_number", header: "Data", get: auditDoc },
  { key: "scope_entity_name", header: "PT", get: (l) => (l.scope_entity_id ? l.scope_entity_name : "Semua PT") },
  { key: "reason", header: "Alasan" }, { key: "after", header: "Keterangan", get: auditSummary },
];
const KOSONG = { actor: "", module: "", action: "", date_from: "", date_to: "" };
/** Kunci berlabel sama digabung jadi satu pilihan (kunci tak dikenal semuanya "Aksi lain"). */
export function gabungLabel(keys, label) {
  const m = new Map();
  (keys || []).forEach((k) => { const l = label(k); m.set(l, [...(m.get(l) || []), k]); });
  return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], "id")).map(([l, ks]) => ({ key: ks.join(","), label: l }));
}

export default function AdminAuditList() {
  const { selectedEntity } = useEntityScope();
  const [f, setF] = useState(KOSONG);
  const [q, setQ] = useState("");
  const [pilihan, setPilihan] = useState({});
  const [buka, setBuka] = useState(null);
  const params = useMemo(() => ({ ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}) }), [f, selectedEntity]);
  const list = usePagedList("/audit-logs", { pageSize: 50, search: q, params });
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/audit-logs`, { params: { page: 1, page_size: 1, pilihan: 1 } }).then((r) => { if (hidup) setPilihan(r.data?.pilihan || {}); }).catch(() => {});
    return () => { hidup = false; };
  }, [selectedEntity]);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v || "" }));
  const opsi = (semua, isi) => [{ key: "", label: semua }, ...isi];
  const kolom = [
    { key: "timestamp", header: "Waktu", mobile: "subtitle", render: (l) => formatDateTime(l.timestamp) },
    { key: "actor", header: "Pelaku", mobile: "field", render: (l) => actorLabel(l.actor) },
    { key: "action", header: "Kejadian", mobile: "title", render: (l) => <span className="font-semibold" title={auditTech(l)}>{auditActionInfo(l.action).label}</span> },
    { key: "doc_number", header: "Data", mobile: "field", wrap: true, render: (l) => <span data-testid={`audit-row-doc-${l.id}`}>{auditDoc(l)}</span> },
    { key: "scope_entity_name", header: "PT", mobile: "field", render: (l) => (l.scope_entity_id ? l.scope_entity_name : "Semua PT") },
    { key: "after", header: "Keterangan", mobile: "field", wrap: true, render: (l) => auditSummary(l) },
  ];
  const ubah = buka ? auditChanges(buka) : [];
  return (
    <div data-testid="audit-history-records">
      <ListToolbar testId="audit-bilah" count={list.loading ? "" : `${list.total.toLocaleString("id-ID")} catatan`}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari nama, nomor, atau alasan" testId="audit-search" />
        <FilterSelect testId="audit-actor-filter" ariaLabel="Pelaku" value={f.actor} onChange={set("actor")} options={opsi("Semua pelaku", (pilihan.actor || []).map((k) => ({ key: k, label: actorLabel(k) })))} />
        <FilterSelect testId="audit-module-filter" ariaLabel="Jenis data" value={f.module} onChange={set("module")} options={opsi("Semua jenis data", gabungLabel(pilihan.entity_type, auditResource))} />
        <FilterSelect testId="audit-action-filter" ariaLabel="Kejadian" value={f.action} onChange={set("action")} options={opsi("Semua kejadian", gabungLabel(pilihan.action, (k) => auditActionInfo(k).label))} />
        <KNDatePicker className="w-44" data-testid="audit-date-from-input" placeholder="Dari tanggal" max={f.date_to} value={f.date_from} onChange={set("date_from")} />
        <KNDatePicker className="w-44" data-testid="audit-date-to-input" placeholder="Sampai tanggal" min={f.date_from} value={f.date_to} onChange={set("date_to")} />
      </ListToolbar>
      <ResponsiveTable testId="audit-tabel" rows={list.items} columns={kolom} loading={list.loading && !list.items.length} error={list.error} onRetry={list.refresh} what="catatan"
        rowTestId={(l) => `audit-row-${l.id}`} onRowClick={setBuka} activeKey={buka?.id}
        filtered={!!(q.trim() || Object.values(f).some(Boolean))} onReset={() => { setQ(""); setF(KOSONG); }}
        empty={(q.trim() || Object.values(f).some(Boolean)) ? null : <span data-testid="audit-empty">Belum ada catatan untuk PT ini.</span>}
        footer={<PaginationBar testId="audit-pager" label="catatan" page={list.page} pageSize={list.pageSize} total={list.total} hasMore={list.hasMore} loading={list.loading}
          onPrev={list.prev} onNext={list.next} onPageSize={list.setPageSize}
          exportConfig={{ columns: KOLOM_UNDUH, rows: list.items, fetchAll: list.fetchAll, filename: "catatan-audit" }} />} />
      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka ? auditActionInfo(buka.action).label : ""} subtitle={buka ? formatDateTime(buka.timestamp) : ""} testId="audit-rincian" maxWidth="max-w-xl">
        {buka ? (
          <>
            <Rincian isi={[["Pelaku", [actorLabel(buka.actor), auditRole(buka)].filter((x, i, a) => x && a.indexOf(x) === i).join(", ")],
              ["Jenis data", auditResource(buka.entity_type) || "Tidak tercatat"], buka.doc_number ? ["Nomor atau nama", buka.doc_number] : null,
              ["PT", buka.scope_entity_id ? buka.scope_entity_name : "Semua PT"], buka.reason ? ["Alasan", buka.reason] : null]} />
            {ubah.length ? (
              <>
                <h4 className="cfg-section-title mt-4">Yang tercatat</h4>
                <Rincian testId="audit-rincian-ubah" isi={ubah.map(([l, b, a]) => [l, b ? `${b} menjadi ${a || "kosong"}` : a])} />
              </>
            ) : null}
          </>
        ) : null}
      </DetailPopup>
    </div>
  );
}
