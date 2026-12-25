/**
 * EntityList (FASE E-3) — daftar PT: badan usaha apa, kode dokumennya, pajaknya, siapa yang bekerja di sana, dan apakah
 * sudah siap dipakai. Klik baris membuka rincian PT.
 *
 * G7-L6 — satu bilah (cari · status · jumlah · Tambah PT); saringan jenis PT/CV dilebur ke kotak cari (ketik "CV").
 * Kesiapan = satu lencana; hal yang masih kurang dibaca saat disorot dan di tab Kesiapan PT.
 */
import { useMemo, useState } from "react";
import { Archive, RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "@/hooks/usePagedRows";

import { reactivateEntity, errText } from "./entityApi";
import ArchiveEntityDialog from "./ArchiveEntityDialog";
import { formatDecimal } from "../../../utils/formatters";

/** Kesiapan PT = satu lencana: "Siap" atau "Kurang 4 hal" (rinciannya saat disorot). */
export function LencanaKesiapan({ readiness, testId }) {
  if (!readiness) return <span className="text-kn-text-2">—</span>;
  const kurang = readiness.missing || [];
  const pct = readiness.percent ?? 0;
  if (pct === 100) return <StatusBadge tone="success" icon="check" label="Siap" testId={testId} />;
  return (
    <StatusBadge tone="warning" icon="alert" testId={testId} label={kurang.length ? `Kurang ${kurang.length} hal` : `${formatDecimal(pct)}% siap`}
      title={kurang.length ? `Belum lengkap: ${kurang.join(", ")}` : undefined} />
  );
}

export default function EntityList({ entities = [], loading, canManage, onOpen, onChanged, onError, bantuan = null, aksi = null }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  const [archiving, setArchiving] = useState(null);
  const [busy, setBusy] = useState("");

  const cocok = useMemo(() => {
    const kata = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return entities.filter((e) => {
      const isi = `${e.legal_name} ${e.short_name} ${e.doc_prefix} ${e.city || ""} ${e.type || ""}`.toLowerCase();
      return kata.every((k) => isi.includes(k));
    });
  }, [entities, q]);
  const aktif = cocok.filter((e) => e.status === "active");
  const arsip = cocok.filter((e) => e.status !== "active");
  const rows = status === "active" ? aktif : status === "archived" ? arsip : cocok;
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 20, testId: "entity-list-pager" });

  const doReactivate = async (id, name) => {
    setBusy(id);
    try {
      await reactivateEntity(id);
      onChanged?.(`“${name}” aktif kembali dan bisa menerima transaksi lagi.`);
    } catch (e) {
      onError?.(errText(e, "Gagal mengaktifkan kembali badan usaha."));
    } finally {
      setBusy("");
    }
  };

  return (
    <div data-testid="entity-list-card">
      <ListToolbar testId="entity-list" count={loading ? "" : `${rows.length} PT`} actions={aksi}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari nama, kode, kota, atau jenis" testId="entity-search-input" />
        <FilterSelect testId="entity-status-filter" ariaLabel="Status PT" value={status} onChange={setStatus}
          options={[{ key: "active", label: "Aktif", count: aktif.length }, { key: "archived", label: "Terarsip", count: arsip.length },
            { key: "all", label: "Semua status", count: cocok.length }]} />
        {bantuan}
      </ListToolbar>

      <ResponsiveTable testId="entity-list-table" rows={pageRows} rowKey="id" rowTestId={(e) => `entity-row-${e.id}`} what="PT"
        loading={loading} filtered={!!q.trim() || (status !== "all" && entities.length > 0)}
        onReset={() => { setQ(""); setStatus("all"); }} empty={(q.trim() || (status !== "all" && entities.length > 0)) ? null : "Belum ada PT."}
        onRowClick={(e) => onOpen?.(e.id)} footer={rows.length > 20 ? pager : null}
        columns={[
          { key: "legal_name", header: "Nama", mobile: "title", render: (e) => <b>{e.legal_name || e.name}</b> },
          { key: "short_name", header: "Nama singkat", mobile: "subtitle",
            render: (e) => [e.short_name, e.city].filter(Boolean).join(" · ") },
          { key: "type", header: "Jenis", priority: 5 },
          { key: "doc_prefix", header: "Kode dokumen", priority: 2,
            render: (e) => (e.doc_prefix ? <span title={`Contoh: ${e.doc_prefix}/SO-00001`}>{e.doc_prefix}</span> : "—") },
          { key: "is_pkp", header: "Pajak", priority: 3,
            render: (e) => <span data-testid={`entity-pkp-${e.id}`}>{e.is_pkp ? "PKP" : "Non-PKP"}</span> },
          { key: "currency", header: "Mata uang", priority: 6,
            render: (e) => <span data-testid={`entity-currency-${e.id}`}>{e.currency || "IDR"}</span> },
          { key: "user_count", header: "Pengguna", align: "right", priority: 4, render: (e) => e.user_count ?? 0 },
          { key: "warehouses", header: "Gudang", align: "right", priority: 4,
            render: (e) => <span data-testid={`entity-warehouses-${e.id}`}>{e.readiness?.warehouse_count ?? "—"}</span> },
          { key: "readiness", header: "Kesiapan", priority: 1,
            render: (e) => <LencanaKesiapan readiness={e.readiness} testId={`entity-readiness-${e.id}`} /> },
          { key: "status", header: "Status", mobile: "badge",
            render: (e) => (e.status === "active"
              ? <StatusBadge tone="success" icon="check" label="Aktif" testId={`entity-status-pill-${e.id}`} />
              : <StatusBadge tone="neutral" icon="lock" label="Terarsip" testId={`entity-status-pill-${e.id}`} />) },
        ]}
        actions={canManage ? (e) => (e.status === "active" ? (
          <Button kecil icon={Archive} testId={`entity-archive-${e.id}`} onClick={() => setArchiving(e)}>Arsipkan</Button>
        ) : (
          <Button kecil icon={RotateCcw} testId={`entity-reactivate-${e.id}`} sibuk={busy === e.id}
            onClick={() => doReactivate(e.id, e.legal_name || e.short_name)}>Aktifkan</Button>
        )) : undefined} />

      {archiving && (
        <ArchiveEntityDialog
          entity={archiving}
          onClose={() => setArchiving(null)}
          onDone={(msg) => { setArchiving(null); onChanged?.(msg); }}
        />
      )}
    </div>
  );
}
