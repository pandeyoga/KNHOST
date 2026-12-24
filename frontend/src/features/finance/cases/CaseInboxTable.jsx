/**
 * FASE G-9 — CaseInboxTable: antrean kasus keuangan.
 *
 * Urutan datang dari backend (terlambat → prioritas tinggi → tertua) supaya layar
 * MENUNTUN, bukan sekadar menampilkan daftar acak. G7-L4: tabel baku satu baris per kasus, semua kolom terlihat.
 */
import { Flame } from "lucide-react";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { Angka, useHalaman } from "../tabelUang";
import { STATUS_LABEL, STATUS_TAMPIL, humanAge, namaPetugas, slaText } from "./caseApi";

export default function CaseInboxTable({ cases, activeId, onOpen, ...rest }) {
  const h = useHalaman(cases);
  return (
    <ResponsiveTable testId="case-table" rows={h.pageRows} rowTestId={(c) => `case-row-${c.id}`} onRowClick={onOpen} activeKey={activeId}
      what="kasus keuangan" cardFields={2} {...rest}
      empty={rest.filtered ? "Tidak ada kasus pada saringan ini."
        : "Belum ada kasus. Kasus muncul sendiri saat ada dana titipan yang menganggur atau pembayaran yang terlihat dobel."}
      columns={[
        { key: "number", header: "Nomor", mobile: "subtitle", render: (c) => <b className="font-semibold">{c.number}</b> },
        { key: "case_type_label", header: "Jenis kasus", mobile: "title", lebar: 230, render: (c) => (
          <span title={c.title || undefined}>
            {c.priority === "tinggi" && <Flame size={14} role="img" aria-label="Prioritas tinggi" className="mr-1 inline text-kn-danger-text" />}
            {c.case_type_label}</span>) },
        { key: "umur", header: "Umur", priority: 4, render: (c) => humanAge(c.age_hours) },
        { key: "batas", header: "Batas waktu", priority: 1, render: (c) => {
          const t = slaText(c);
          if (t === "—") return "–";
          return c.overdue ? <span className="font-semibold text-kn-danger-text">Terlambat</span> : t;
        } },
        { key: "status", header: "Status", mobile: "badge", render: (c) => (<>
          <StatusBadge status={c.status} {...STATUS_TAMPIL[c.status]} label={STATUS_LABEL[c.status] || c.status} testId={`case-status-${c.id}`} />
          {c.escalation_level > 0 && <StatusBadge status="overdue" className="ml-1" label={`Naik ke atasan ${c.escalation_level}`} />}
        </>) },
        { key: "assignee", header: "Penanggung jawab", priority: 2, lebar: 170, render: (c) => namaPetugas(c.assignee) || "–" },
        { key: "amount", header: "Nominal (Rp)", align: "right", mobile: "amount", render: (c) => <Angka v={c.amount} tebal /> },
      ]}
      footer={cases.length > 0 ? (
        <PaginationBar {...h.bar} testId="case-inbox-pager" label="kasus" exportConfig={{ columns: [
          { key: "number", header: "Nomor" }, { key: "case_type_label", header: "Jenis kasus" }, { key: "title", header: "Judul" },
          { key: "status", header: "Status", get: (c) => STATUS_LABEL[c.status] || c.status },
          { key: "sla", header: "Batas waktu", get: slaText }, { header: "Penanggung jawab", get: (c) => namaPetugas(c.assignee) },
          { key: "amount", header: "Nominal", type: "num" }], ...h.unduh, filename: "kasus-keuangan" }} />
      ) : null} />
  );
}
