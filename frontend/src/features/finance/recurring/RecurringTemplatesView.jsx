/**
 * RecurringTemplatesView (G6-A, VB-3) — Keuangan › Hutang › **Tagihan Berulang** (`kind="tagihan"`, view
 * `recurring-bills`) dan Akuntansi › Buku Besar › **Jurnal Berulang** (`kind="jurnal"`, view `recurring-journals`).
 *
 * Daftar templat PT aktif berhalaman (`GET /recurring-bills|journals`, izin lihat `expense_bill.view` /
 * `accounting.view`): nama, pemasok, nominal tiap bulan (tetap/perkiraan), terbit tiap tanggal, berlaku s.d., draf
 * terakhir, bulan berikutnya, status. Aksi menurut izin (`can`): buat & ubah (pop-up baku), jeda, lanjutkan, akhiri
 * (alasan wajib). Klik baris → riwayat draf & perubahan templat. Draf sendiri dibuka/diajukan dari Hutang › Tagihan atau
 * Jurnal › Menunggu persetujuan. "Semua PT" → tombol buat mati.
 * G7-L5 — satu baris teks per templat, status = lencana, saringan status = dropdown, aksi baris dalam satu menu.
 */
import { useCallback, useMemo, useState } from "react";
import { CircleStop, Pause, Pencil, Play, Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailPopup from "../../../components/DetailPopup";
import EmptyState from "../../../components/EmptyState";
import EntityGatedButton from "../../../components/EntityGatedButton";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import FilterSelect from "../../../components/FilterSelect";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, PageHeader } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { usePagedList } from "../../../hooks/usePagedList";
import apiErrorText from "../../../utils/apiError";
import { askReason } from "../../../services/confirmService";
import { formatCurrency, formatDate, formatDateTime } from "../../../utils/formatters";
import RecurringTemplateModal from "./RecurringTemplateModal";
import { JENIS_TEMPLAT, STATUS_TEMPLAT, labelPeriode, teksDrafTerakhir } from "./recurringShared";

/** Kolom CSV layar (INV-UI-07); Excel lewat Pusat Export dataset `recurring_bills` / `recurring_journals`. */
const CSV = [
  { header: "Nama templat", get: (t) => t.name }, { header: "Pemasok / uraian", get: (t) => t.vendor_name || t.description },
  { key: "total", header: "Nominal tiap bulan", type: "num" }, { header: "Jenis nominal", get: (t) => t.nominal_mode },
  { header: "Terbit tiap tanggal", get: (t) => t.hari_terbit }, { header: "Berakhir", get: (t) => t.berakhir },
  { header: "Bulan berikutnya", get: (t) => labelPeriode(t.next_period) }, { header: "Status", get: (t) => t.status_label || t.status },
];

export default function RecurringTemplatesView({ kind = "tagihan", currentUser, selectedEntity = "all" }) {
  const jenis = JENIS_TEMPLAT[kind];
  const perms = currentUser?.permissions;
  const bolehBuat = can(perms, jenis.res, jenis.buat);
  const bolehUbah = can(perms, jenis.res, jenis.ubah);
  const [status, setStatus] = useState("aktif");
  const [form, setForm] = useState(null);         // {} = buat, templat = ubah
  const [rincian, setRincian] = useState(null);
  const [notice, setNotice] = useState("");
  const [err, setErr] = useState("");
  const params = useMemo(() => (status ? { status } : {}), [status]);
  const paged = usePagedList(jenis.endpoint, { pageSize: 20, params });
  const buka = useCallback(async (t) => {
    setErr("");
    try { setRincian((await axios.get(`${API}${jenis.endpoint}/${t.id}`)).data); } catch (e) {
      setErr(apiErrorText(e, "Rincian templat belum bisa dimuat."));
    }
  }, [jenis.endpoint]);

  async function aksi(t, langkah, label) {
    setErr("");
    let body;
    if (langkah === "end") {
      const alasan = await askReason({ title: `Akhiri templat ${t.name}?`, confirmLabel: "Akhiri templat", danger: true,
        message: "Templat yang diakhiri tidak melahirkan draf lagi. Draf yang sudah lahir tidak berubah.",
        testId: `recurring-end-confirm-${kind}` });
      if (!alasan) return;
      body = { reason: alasan.trim() };
    }
    try {
      await axios.post(`${API}${jenis.endpoint}/${t.id}/${langkah}`, body);
      setNotice(`Templat ${t.name} ${label}.`);
      paged.refresh();
      if (rincian?.id === t.id) buka(t);
    } catch (e) { setErr(apiErrorText(e, "Templat belum bisa diubah.")); }
  }

  const uraian = (t) => (kind === "tagihan" ? t.vendor_name : t.description) || "—";
  const tombolBuat = bolehBuat && (
    <EntityGatedButton selectedEntity={selectedEntity} what={`membuat ${jenis.what}`} className="primary-button"
      data-testid={`recurring-add-${kind}`} onClick={() => setForm({})}>
      <Plus size={16} aria-hidden="true" /> Buat templat</EntityGatedButton>
  );

  return (
    <div data-testid={`recurring-view-${kind}`}>
      <PageHeader title={jenis.title} testId={`recurring-header-${kind}`} help={jenis.help} />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId={`recurring-ok-${kind}`} />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId={`recurring-error-${kind}`} />
      <ListToolbar testId={`recurring-toolbar-${kind}`} count={`${paged.total} templat`} actions={tombolBuat}>
        <FilterSelect testId={`recurring-status-${kind}`} ariaLabel="Status templat" value={status} onChange={setStatus}
          options={STATUS_TEMPLAT.map((s) => ({ ...s, label: s.key ? s.label : "Semua status" }))} />
      </ListToolbar>
      <ResponsiveTable testId={`recurring-table-${kind}`} rows={paged.items} loading={paged.loading && !paged.items.length}
        error={paged.error} onRetry={paged.refresh} what={jenis.what} filtered={status !== "aktif"} onReset={() => setStatus("aktif")}
        rowTestId={(t) => `recurring-row-${t.id}`} onRowClick={buka} activeKey={rincian?.id}
        empty={status !== "aktif" ? undefined : (
          <EmptyState testId={`recurring-empty-${kind}`} title={`Belum ada ${jenis.what}.`}
            text="Dari templat, draf lahir sendiri tiap bulan; tidak ada yang tercatat sebelum diajukan dan disetujui." />
        )}
        columns={[
          { key: "name", header: "Templat", mobile: "title", render: (t) => <b className="text-kn-action">{t.name}</b> },
          { key: "uraian", header: kind === "tagihan" ? "Pemasok" : "Uraian", mobile: "subtitle", lebar: 300, render: uraian },
          { key: "total", header: "Nominal tiap bulan", align: "right", mobile: "amount",
            render: (t) => <><b>{formatCurrency(t.total)}</b>{t.nominal_mode === "perkiraan" ? " perkiraan" : ""}</> },
          { key: "hari_terbit", header: "Terbit tiap tanggal", render: (t) => `Tanggal ${t.hari_terbit}` },
          { key: "berakhir", header: "Berlaku sampai", priority: 4, render: (t) => (t.berakhir ? formatDate(t.berakhir) : "Tanpa batas") },
          { key: "draf_terakhir", header: "Draf terakhir", priority: 3, render: (t) => <span data-testid={`recurring-last-${t.id}`}>{teksDrafTerakhir(t.draf_terakhir)}</span> },
          { key: "next_period", header: "Berikutnya", priority: 2, render: (t) => (t.status === "selesai" ? "—" : labelPeriode(t.next_period)) },
          { key: "status", header: "Status", mobile: "badge", render: (t) => <StatusBadge domain="recurring" status={t.status} testId={`recurring-status-${t.id}`} /> },
        ]}
        actions={bolehUbah ? (t) => (t.status === "selesai" ? null : (
          <RowMenu label={`Aksi ${t.name}`} testId={`recurring-menu-${t.id}`} items={[
            { key: "ubah", label: "Ubah templat", icon: Pencil, onClick: () => setForm(t), testId: `recurring-edit-${t.id}` },
            t.status === "aktif"
              ? { key: "jeda", label: "Jeda", icon: Pause, onClick: () => aksi(t, "pause", "dijeda"), testId: `recurring-pause-${t.id}` }
              : { key: "lanjut", label: "Lanjutkan", icon: Play, onClick: () => aksi(t, "resume", "dilanjutkan mulai bulan ini"), testId: `recurring-resume-${t.id}` },
            { key: "akhiri", label: "Akhiri templat", icon: CircleStop, bahaya: true, onClick: () => aksi(t, "end", "diakhiri"), testId: `recurring-end-${t.id}` },
          ]} />
        )) : undefined}
        footer={<PaginationBar {...propHalaman(paged)} testId={`recurring-pager-${kind}`} label="templat"
          exportConfig={{ columns: CSV, rows: paged.items, fetchAll: paged.fetchAll, filename: jenis.view }}
          exportSpec={{ ...(kind === "jurnal" ? { dataset: "recurring_journals" } : { dataset: "recurring_bills" }),
            label: jenis.view, filters: status ? [["status", "eq", status]] : [],
            sort: [{ key: "name", dir: "asc" }] }} />} />
      <DetailPopup open={Boolean(rincian)} onClose={() => setRincian(null)} testId={`recurring-detail-${kind}`} title={rincian?.name || ""}
        subtitle={rincian ? `${formatCurrency(rincian.total)} tiap bulan, terbit tanggal ${rincian.hari_terbit}` : ""}
        badges={rincian && <StatusBadge domain="recurring" status={rincian.status} />}
        footer={rincian && bolehUbah && rincian.status !== "selesai" && (
          <div className="flex justify-end"><button type="button" className="secondary-button" onClick={() => { setForm(rincian); setRincian(null); }}>Ubah templat</button></div>
        )}>
        {rincian && (
          <div className="space-y-4 text-fs-13">
            {rincian.terakhir_gagal && (
              <p className="text-kn-danger-text">Terakhir gagal lahir ({labelPeriode(rincian.terakhir_gagal.period)}): {rincian.terakhir_gagal.alasan}</p>
            )}
            <section>
              <h4 className="mb-1 font-bold">Draf yang sudah lahir</h4>
              <ResponsiveTable testId={`recurring-drafts-${kind}`} rows={rincian.draf || []} empty="Belum ada draf yang lahir."
                columns={[
                  { key: "period", header: "Bulan", mobile: "title", render: (d) => labelPeriode(d.period) },
                  { key: "dok", header: "Dokumen", mobile: "subtitle", render: (d) => d.bill_number || (kind === "jurnal" ? "Usulan jurnal" : "Draf") },
                  { key: "tgl", header: "Tanggal", render: (d) => `${formatDate(d.bill_date || d.payload?.date)}${d.dipindah_dari ? ` (dipindah dari ${formatDate(d.dipindah_dari)})` : ""}` },
                  { key: "status", header: "Status", mobile: "amount", render: (d) => teksDrafTerakhir({ status: d.status }) },
                ]} />
            </section>
            <section>
              <h4 className="mb-1 font-bold">Riwayat templat</h4>
              <ul className="space-y-0.5 text-kn-text-2" data-testid={`recurring-history-${kind}`}>
                {(rincian.riwayat || []).slice().reverse().map((r, i) => (
                  <li key={i}>{formatDateTime(r.at)} · {r.oleh} · {r.aksi}{r.period ? ` ${labelPeriode(r.period)}` : ""}
                    {r.alasan ? ` — ${r.alasan}` : ""}{(r.dilewati || []).length ? ` (dilewati: ${r.dilewati.map(labelPeriode).join(", ")})` : ""}</li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </DetailPopup>
      <RecurringTemplateModal open={form !== null} kind={kind} template={form && form.id ? form : null}
        selectedEntity={selectedEntity} onClose={() => setForm(null)}
        onSaved={(_t, msg) => { setForm(null); setNotice(msg); paged.refresh(); }} />
    </div>
  );
}
