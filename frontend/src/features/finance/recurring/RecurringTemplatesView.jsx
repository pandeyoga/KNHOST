/**
 * RecurringTemplatesView (G6-A, VB-3) — Keuangan › Hutang › **Tagihan Berulang** (`kind="tagihan"`, view
 * `recurring-bills`) dan Akuntansi › Buku Besar › **Jurnal Berulang** (`kind="jurnal"`, view `recurring-journals`).
 *
 * Daftar templat PT aktif berhalaman (`GET /recurring-bills|journals`, izin lihat `expense_bill.view` /
 * `accounting.view`): nama, pemasok, nominal tiap bulan (tetap/perkiraan), terbit tiap tanggal, berlaku s.d., draf
 * terakhir, bulan berikutnya, status. Aksi menurut izin (`can`): buat & ubah (pop-up baku), jeda, lanjutkan, akhiri
 * (alasan wajib). Klik baris → riwayat draf & perubahan templat. Draf sendiri dibuka/diajukan dari Hutang › Tagihan atau
 * Jurnal › Menunggu persetujuan. "Semua PT" → tombol buat mati.
 */
import { useCallback, useMemo, useState } from "react";
import { Plus, Repeat } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailModal from "../../../components/DetailModal";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import EntityGatedButton from "../../../components/EntityGatedButton";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import PaginationBar from "../../../components/PaginationBar";
import { ListToolbar, PageHeader, StatusTabs } from "../../../components/ListPageParts";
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
  const keadaan = listStateKind({ loading: paged.loading && !paged.items.length, error: paged.error || null,
    count: paged.items.length, filtered: status !== "aktif" });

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

  return (
    <div className="view-container" data-testid={`recurring-view-${kind}`}>
      <PageHeader icon={Repeat} title={jenis.title} testId={`recurring-header-${kind}`} help={jenis.help}
        subtitle="Draf lahir sendiri tiap bulan; tidak ada yang tercatat sebelum diajukan dan disetujui."
        actions={bolehBuat ? (
          <EntityGatedButton selectedEntity={selectedEntity} what={`membuat ${jenis.what}`} className="primary-button btn-sm"
            data-testid={`recurring-add-${kind}`} onClick={() => setForm({})}>
            <Plus size={14} aria-hidden="true" /> Buat templat</EntityGatedButton>) : null} />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId={`recurring-ok-${kind}`} />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId={`recurring-error-${kind}`} />
      <ListToolbar testId={`recurring-toolbar-${kind}`} count={`${paged.total} templat`}>
        <StatusTabs tabs={STATUS_TEMPLAT} value={status} onChange={setStatus} testIdPrefix={`recurring-status-${kind}`} />
      </ListToolbar>
      {keadaan ? (
        <EmptyState kind={keadaan} what={jenis.what} error={paged.error || null} onRetry={paged.refresh}
          onReset={() => setStatus("aktif")} icon={Repeat}
          title={keadaan === "empty" ? `Belum ada ${jenis.what}.` : undefined}
          testId={keadaan === "loading" ? `recurring-loading-${kind}` : `recurring-empty-${kind}`} />
      ) : (
        <div className="table-wrap">
          <table className="data-table min-w-[900px]" data-testid={`recurring-table-${kind}`}>
            <thead><tr><th>Templat</th><th className="text-right">Nominal tiap bulan</th><th>Terbit</th><th>Berlaku s.d.</th>
              <th>Draf terakhir</th><th>Berikutnya</th><th>Status</th><th className="col-sticky-end text-right">Aksi</th></tr></thead>
            <tbody>
              {paged.items.map((t) => (
                <tr key={t.id} className="cursor-pointer" data-testid={`recurring-row-${t.id}`} onClick={() => buka(t)}>
                  <td><p className="font-semibold">{t.name}</p>
                    <p className="text-fs-12 text-kn-text-2">{kind === "tagihan" ? (t.vendor_name || "—") : (t.description || "—")}</p></td>
                  <td className="text-right tabular-nums">{formatCurrency(t.total)}
                    {t.nominal_mode === "perkiraan" && <p className="text-fs-11 text-kn-text-2">perkiraan</p>}</td>
                  <td>tgl {t.hari_terbit}</td>
                  <td>{t.berakhir ? formatDate(t.berakhir) : "tanpa batas"}</td>
                  <td data-testid={`recurring-last-${t.id}`}>{teksDrafTerakhir(t.draf_terakhir)}</td>
                  <td>{t.status === "selesai" ? "—" : labelPeriode(t.next_period)}</td>
                  <td>{t.status_label || t.status}</td>
                  <td className="col-sticky-end text-right" onClick={(e) => e.stopPropagation()}>
                    {bolehUbah && t.status !== "selesai" && (
                      <span className="inline-flex gap-1">
                        <button type="button" className="secondary-button btn-sm" data-testid={`recurring-edit-${t.id}`}
                          onClick={() => setForm(t)}>Ubah</button>
                        {t.status === "aktif" ? (
                          <button type="button" className="secondary-button btn-sm" data-testid={`recurring-pause-${t.id}`}
                            onClick={() => aksi(t, "pause", "dijeda")}>Jeda</button>
                        ) : (
                          <button type="button" className="secondary-button btn-sm" data-testid={`recurring-resume-${t.id}`}
                            onClick={() => aksi(t, "resume", "dilanjutkan mulai bulan ini")}>Lanjutkan</button>
                        )}
                        <button type="button" className="secondary-button btn-sm" data-testid={`recurring-end-${t.id}`}
                          onClick={() => aksi(t, "end", "diakhiri")}>Akhiri</button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="mt-2">
        <PaginationBar testId={`recurring-pager-${kind}`} label="templat" page={paged.page} pageSize={paged.pageSize}
          total={paged.total} hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next}
          onPageSize={paged.setPageSize}
          exportConfig={{ columns: CSV, rows: paged.items, fetchAll: paged.fetchAll, filename: jenis.view }}
          exportSpec={{ ...(kind === "jurnal" ? { dataset: "recurring_journals" } : { dataset: "recurring_bills" }),
            label: jenis.view, filters: status ? [["status", "eq", status]] : [],
            sort: [{ key: "name", dir: "asc" }] }} />
      </div>
      {rincian && (
        <DetailModal onClose={() => setRincian(null)} label={`Rincian ${jenis.what}`} testId={`recurring-detail-${kind}`} framed>
          <div className="p-4 text-fs-13">
            <h3 className="font-bold">{rincian.name}</h3>
            <p className="mb-2 text-fs-12 text-kn-text-2">{formatCurrency(rincian.total)} tiap bulan · terbit tgl {rincian.hari_terbit}
              {rincian.terakhir_gagal ? ` · terakhir gagal lahir (${labelPeriode(rincian.terakhir_gagal.period)}): ${rincian.terakhir_gagal.alasan}` : ""}</p>
            <table className="data-table" data-testid={`recurring-drafts-${kind}`}>
              <thead><tr><th>Bulan</th><th>Dokumen</th><th>Tanggal</th><th>Status</th></tr></thead>
              <tbody>
                {(rincian.draf || []).map((d) => (
                  <tr key={d.id}><td>{labelPeriode(d.period)}</td><td>{d.bill_number || (kind === "jurnal" ? "Usulan jurnal" : "Draf")}</td>
                    <td>{formatDate(d.bill_date || d.payload?.date)}{d.dipindah_dari ? ` (dipindah dari ${formatDate(d.dipindah_dari)})` : ""}</td>
                    <td>{teksDrafTerakhir({ status: d.status })}</td></tr>
                ))}
                {!(rincian.draf || []).length && <tr><td colSpan={4} className="text-kn-text-2">Belum ada draf yang lahir.</td></tr>}
              </tbody>
            </table>
            <h4 className="mt-3 font-semibold">Riwayat templat</h4>
            <ul className="text-fs-12 text-kn-text-2" data-testid={`recurring-history-${kind}`}>
              {(rincian.riwayat || []).slice().reverse().map((r, i) => (
                <li key={i}>{formatDateTime(r.at)} · {r.oleh} · {r.aksi}{r.period ? ` ${labelPeriode(r.period)}` : ""}
                  {r.alasan ? ` — ${r.alasan}` : ""}{(r.dilewati || []).length ? ` (dilewati: ${r.dilewati.map(labelPeriode).join(", ")})` : ""}</li>
              ))}
            </ul>
          </div>
        </DetailModal>
      )}
      <RecurringTemplateModal open={form !== null} kind={kind} template={form && form.id ? form : null}
        selectedEntity={selectedEntity} onClose={() => setForm(null)}
        onSaved={(_t, msg) => { setForm(null); setNotice(msg); paged.refresh(); }} />
    </div>
  );
}
