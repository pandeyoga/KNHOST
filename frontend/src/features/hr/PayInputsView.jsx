/**
 * PayInputsView — PY-T1 (K-37) · SDM › Penggajian › Masukan Bulanan: antrean masukan komponen (bonus, THR, potongan, …) yang
 * ikut proses gaji periode bayarnya. G7-L5 — dulu bagian bawah layar "Komponen & Masukan".
 *
 * Isian manual berstatus "Menunggu disahkan" sampai disahkan (`payroll.approve`). Sumber: GET/POST /api/hr/payroll/inputs,
 * POST …/{id}/approve, …/{id}/cancel (alasan wajib); pilihan komponen dari GET /api/hr/payroll/components.
 * Satu PT saja untuk menulis: mode "Semua PT" → tombol tambah mati dengan alasan tertulis.
 */
import { useCallback, useEffect, useState } from "react";
import { ListPlus, Plus, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EntityScopeBanner from "../../components/EntityScopeBanner";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import KNPager from "../../components/KNPager";
import KNSelect from "../../components/KNSelect";
import { ListToolbar } from "../../components/ListPageParts";
import MoneyInput from "../../components/MoneyInput";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { askConfirm, askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatPeriod } from "../../utils/formatters";
import { entityFullById } from "../../utils/entityLabel";
import { moneyPost } from "../../utils/moneyRequest";
import useIntentKey from "../../hooks/useIntentKey";
import { canCurrent } from "../../config/roles";
import { useEntityScope } from "../../context/EntityScopeContext";
import { DaftarFakta } from "./hrShared";
import { alasanTambahMasukan, galatMasukan, INPUT_STATUS, KIND_LABEL, SOURCE_LABEL } from "./payComponentUtils";
import { curMonth, recentMonths } from "./payrollUtils";

const PAGE_SIZE = 20;

export function InputStatus({ status, testId }) {
  return <StatusBadge {...(INPUT_STATUS[status] || INPUT_STATUS.pending)} testId={testId} />;
}

export default function PayInputsView() {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canCreate = canCurrent("payroll", "create");
  const canApprove = canCurrent("payroll", "approve");
  const pt = entityFullById(entities, selectedEntity, "PT ini");
  const intent = useIntentKey("masukan-gaji");

  const [comps, setComps] = useState([]);
  const [compState, setCompState] = useState("loading");
  const [period, setPeriod] = useState(curMonth());
  const [status, setStatus] = useState("semua");
  const [page, setPage] = useState(1);
  const [list, setList] = useState({ items: [], total: 0 });
  const [listState, setListState] = useState("loading");
  const [listErr, setListErr] = useState("");
  const [aksiErr, setAksiErr] = useState("");
  const [detail, setDetail] = useState(null);
  const [emps, setEmps] = useState([]);
  const [msg, setMsg] = useState("");
  const [inpForm, setInpForm] = useState(null);
  const [busy, setBusy] = useState("");
  const [formErr, setFormErr] = useState("");

  const loadComps = useCallback(async () => {
    if (!canWrite) { setComps([]); setCompState("ready"); return; }
    setCompState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/components`);
      setComps(Array.isArray(r.data?.items) ? r.data.items : []); setCompState("ready");
    } catch (e) { setCompState("error"); setAksiErr(`Pilihan komponen tidak bisa dimuat. ${apiErrorText(e) || ""}`.trim()); }
  }, [canWrite]);
  const loadList = useCallback(async () => {
    setListState("loading");
    try {
      const r = await axios.get(`${API}/hr/payroll/inputs`, { params: {
        pay_period: period || undefined, status: status === "semua" ? undefined : status, page, page_size: PAGE_SIZE } });
      setList(r.data || { items: [], total: 0 }); setListErr(""); setListState("ready");
    } catch (e) { setListErr(apiErrorText(e) || ""); setListState("error"); }
  }, [period, status, page]);
  useEffect(() => { loadComps(); }, [loadComps, selectedEntity]);
  useEffect(() => { loadList(); }, [loadList, selectedEntity]);

  const masukanOpts = comps.filter((c) => c.calc === "masukan" && c.is_active !== false).map((c) => ({ value: c.code, label: `${c.name} (${KIND_LABEL[c.kind] || ""})` }));
  async function bukaMasukan() {
    setFormErr("");
    setInpForm({ employee_id: "", component_code: masukanOpts[0]?.value || "", pay_period: period || curMonth(), amount: "", label: "", basis_period: "", reason: "" });
    try {
      const r = await axios.get(`${API}/hr/employees`, { params: { status: "active" } });
      setEmps((Array.isArray(r.data) ? r.data : []).map((e) => ({ value: e.id, label: e.name || e.code || "—" })));
    } catch (e) { setFormErr(`Daftar karyawan tidak bisa dimuat. ${apiErrorText(e) || ""}`.trim()); }
  }
  const ubahInp = (patch) => setInpForm((f) => ({ ...f, ...patch }));
  async function simpanMasukan() {
    const g = galatMasukan(inpForm);
    if (g) { setFormErr(g); return; }
    setBusy("masukan");
    try {
      const body = { ...inpForm, amount: Number(inpForm.amount) };
      const r = await intent.send(body, (k) => moneyPost(`${API}/hr/payroll/inputs`, body, k));
      setInpForm(null);
      setMsg(`Masukan ${r.data?.label || ""} ${formatCurrency(r.data?.amount)} dicatat, menunggu disahkan.`);
      await loadList();
    } catch (e) { setFormErr(apiErrorText(e) || "Masukan gagal dicatat."); }
    finally { setBusy(""); }
  }
  async function sahkan(row) {
    const ok = await askConfirm({
      title: `Sahkan masukan ${formatCurrency(row.amount)}?`,
      message: `${row.label} untuk ${row.employee_name} · periode bayar ${formatPeriod(row.pay_period)} · ${pt}. Sesudah disahkan, masukan ini ikut dihitung di proses gaji periode itu.`,
      confirmLabel: "Sahkan",
    });
    if (!ok) return;
    setBusy(`ok-${row.id}`); setAksiErr("");
    try {
      await intent.send({ id: row.id, aksi: "sahkan" }, (k) => moneyPost(`${API}/hr/payroll/inputs/${row.id}/approve`, {}, k));
      setMsg(`Masukan ${row.label} disahkan.`); setDetail(null); await loadList();
    }
    catch (e) { setAksiErr(apiErrorText(e) || "Masukan gagal disahkan."); setMsg(""); }
    finally { setBusy(""); }
  }
  async function batalkan(row) {
    const reason = await askReason({
      title: `Batalkan masukan ${formatCurrency(row.amount)}?`,
      description: `${row.label} untuk ${row.employee_name} · periode bayar ${formatPeriod(row.pay_period)} · ${pt}. Masukan yang dibatalkan tidak ikut proses gaji.`,
      confirmLabel: "Batalkan masukan",
      reasonPlaceholder: "Contoh: nominal bonus salah ketik",
      danger: true,
    });
    if (!reason) return;
    setBusy(`x-${row.id}`); setAksiErr("");
    try {
      const body = { reason };
      await intent.send({ id: row.id, aksi: "batal", ...body }, (k) => moneyPost(`${API}/hr/payroll/inputs/${row.id}/cancel`, body, k));
      setMsg(row.status === "used" ? `Masukan ${row.label} dibatalkan. Hitung ulang penggajian ${row.used_run_number || ""} sebelum diajukan.` : `Masukan ${row.label} dibatalkan.`);
      setDetail(null); await loadList();
    } catch (e) { setAksiErr(apiErrorText(e) || "Masukan gagal dibatalkan."); setMsg(""); }
    finally { setBusy(""); }
  }

  const tanpaKomponen = canWrite && compState === "ready" && masukanOpts.length === 0;
  const alasan = alasanTambahMasukan({ canWrite, canCreate }) || (tanpaKomponen ? "Belum ada komponen masukan yang aktif." : "");
  const monthOpts = recentMonths().map((m) => ({ value: m, label: formatPeriod(m) }));
  const rows = list.items || [];
  const bisaBatal = (d) => ["pending", "approved", "used"].includes(d.status);
  const menuBatal = (d, awalan) => [{ key: "batal", label: "Batalkan", bahaya: true, testId: `${awalan}-${d.id}`, disabled: !!busy, onClick: () => batalkan(d) }];

  return (
    <div data-testid="payinput-view">
      <EntityScopeBanner testId="payinput-scope" />
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="payinput-msg" />
      <ErrorNotice message={aksiErr} onDismiss={() => setAksiErr("")} testId="payinput-action-error" />
      <ListToolbar testId="payinput-bilah" count={listState === "ready" ? <span data-testid="payinput-count">{list.total || 0} masukan</span> : null} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="payinput-refresh" onClick={() => { loadComps(); loadList(); }} />
          <Button jenis="utama" icon={Plus} testId="payinput-add" disabled={!!alasan || masukanOpts.length === 0} title={alasan || undefined} onClick={bukaMasukan}>Tambah masukan</Button>
        </>
      )}>
        <FilterSelect testId="payinput-period" ariaLabel="Periode bayar" value={period} onChange={(v) => { setPeriod(v || ""); setPage(1); }}
          options={[{ key: "", label: "Semua periode" }, ...monthOpts.map((m) => ({ key: m.value, label: m.label }))]} />
        <FilterSelect testId="payinput-status" ariaLabel="Status masukan" value={status} onChange={(k) => { setStatus(k || "semua"); setPage(1); }}
          options={[{ key: "semua", label: "Semua status" }, ...Object.entries(INPUT_STATUS).map(([key, v]) => ({ key, label: v.label }))]} />
        <HelpTip label="Tentang masukan bulanan" text="Bonus, THR, potongan, dan penyesuaian yang ikut proses gaji periode bayarnya. Isian manual ikut dihitung sesudah disahkan." />
      </ListToolbar>
      {alasan && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="payinput-add-why">{alasan}</p>}

      <ResponsiveTable testId="payinput-table" rows={rows} loading={listState === "loading"} what="masukan" rowTestId={(d) => `payinput-row-${d.id}`} onRowClick={setDetail}
        error={listState === "error" ? `Masukan tidak bisa dimuat. ${listErr}`.trim() : ""} onRetry={loadList}
        empty={<span data-testid="payinput-empty">{period ? "Belum ada masukan untuk periode ini." : "Belum ada masukan."}</span>}
        columns={[
          { key: "employee_name", header: "Karyawan", mobile: "title", lebar: 170, render: (d) => <b className="text-kn-action">{d.employee_name || "—"}</b> },
          { key: "component", header: "Komponen", mobile: "subtitle", lebar: 170, render: (d) => d.component_name || d.component_code },
          { key: "label", header: "Keterangan", mobile: "field", mobileWrap: true, lebar: 180, priority: 1 },
          { key: "pay_period", header: "Periode bayar", mobile: "subtitle", priority: 2, render: (d) => (d.pay_period ? formatPeriod(d.pay_period, { short: true }) : "—") },
          { key: "amount", header: "Nominal", align: "right", mobile: "amount", render: (d) => <b>{formatCurrency(d.amount)}</b> },
          { key: "source_type", header: "Sumber", mobile: "field", render: (d) => SOURCE_LABEL[d.source_type] || "—" },
          { key: "status", header: "Status", mobile: "badge", render: (d) => <InputStatus status={d.status} testId={`payinput-status-${d.id}`} /> },
        ]}
        actions={canApprove ? (d) => (bisaBatal(d) && (
          <span className="inline-flex items-center gap-1.5">
            {d.status === "pending" && <Button kecil testId={`payinput-approve-${d.id}`} disabled={!!busy} onClick={() => sahkan(d)}>Sahkan</Button>}
            <RowMenu label={`Aksi lain masukan ${d.employee_name || ""}`} testId={`payinput-menu-${d.id}`} items={menuBatal(d, "payinput-cancel")} />
          </span>)) : null}
        footer={<KNPager page={page} pageSize={PAGE_SIZE} total={list.total || 0} onChange={setPage} testId="payinput-pager" />} />
      {!canApprove && rows.length > 0 && <p className="mt-2 text-fs-13 text-kn-text-2" data-testid="payinput-no-approve">Mengesahkan atau membatalkan masukan butuh izin mengesahkan gaji.</p>}

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="payinput-detail" maxWidth="max-w-xl" title={detail?.employee_name || "Masukan gaji"} subtitle={detail ? detail.component_name || detail.component_code : ""}
        badges={detail && <InputStatus status={detail.status} />}
        actions={detail && canApprove && (
          <>
            {detail.status === "pending" && <Button kecil jenis="utama" testId="payinput-detail-approve" disabled={!!busy} onClick={() => sahkan(detail)}>Sahkan</Button>}
            {bisaBatal(detail) && <RowMenu label="Aksi lain masukan" testId="payinput-detail-menu" items={menuBatal(detail, "payinput-detail-cancel")} />}
          </>)}>
        <ErrorNotice message={aksiErr} onDismiss={() => setAksiErr("")} testId="payinput-detail-error" />
        {detail && (
          <DaftarFakta rows={[
            { label: "Nominal", value: <b>{formatCurrency(detail.amount)}</b> },
            { label: "Keterangan di slip", value: detail.label },
            { label: "Alasan", value: detail.reason },
            { label: "Periode bayar", value: detail.pay_period ? formatPeriod(detail.pay_period) : "" },
            { label: "Periode dasar", value: detail.basis_period ? formatPeriod(detail.basis_period) : "" },
            { label: "Sumber", value: [SOURCE_LABEL[detail.source_type], detail.source_ref?.number].filter(Boolean).join(", ") },
            { label: "Dipakai di", value: detail.used_run_number },
            detail.cancel_reason && { label: "Alasan dibatalkan", value: detail.cancel_reason },
          ]} />
        )}
      </DetailPopup>

      <FormModal open={!!inpForm} onClose={() => setInpForm(null)} title="Tambah masukan gaji" subtitle={pt} icon={ListPlus}
        testId="payinput-form" onSubmit={simpanMasukan} submitLabel="Simpan masukan" busy={busy === "masukan"} error={formErr}>
        {inpForm && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div><label className="field-label">Karyawan <span className="req">*</span></label>
              <KNSelect data-testid="payinput-form-emp" value={inpForm.employee_id} className="field" onValueChange={(v) => ubahInp({ employee_id: v })} options={emps} placeholder="Pilih karyawan" /></div>
            <div><label className="field-label">Komponen <span className="req">*</span></label>
              <KNSelect data-testid="payinput-form-comp" value={inpForm.component_code} className="field" onValueChange={(v) => ubahInp({ component_code: v })} options={masukanOpts} /></div>
            <div><label className="field-label">Periode bayar <span className="req">*</span></label>
              <KNSelect data-testid="payinput-form-period" value={inpForm.pay_period} className="field" onValueChange={(v) => ubahInp({ pay_period: v })} options={monthOpts} /></div>
            <div><label className="field-label">Nominal (Rp) <span className="req">*</span></label>
              {/* K-SDM-01 (audit pelatihan 18 Nov) — dulu kotak teks yang membuang semua selain angka: "8.000.000,00" tersimpan
                  Rp 800.000.000 (100×) tanpa peringatan. Kini isian rupiah baku (koma desimal + pratinjau); sen ditolak
                  `galatMasukan` (rupiah bulat), minus tetap boleh untuk penyesuaian. */}
              <MoneyInput testId="payinput-form-amount" className="field" allowNegative value={inpForm.amount}
                onChange={(v) => ubahInp({ amount: v })} hint="Rupiah bulat; negatif untuk penyesuaian." /></div>
            <div className="sm:col-span-2"><label className="field-label">Keterangan di slip</label>
              <input data-testid="payinput-form-label" className="field" value={inpForm.label} onChange={(e) => ubahInp({ label: e.target.value })} placeholder="Contoh: Bonus proyek Oktober" /></div>
            <div className="sm:col-span-2"><label className="field-label">Alasan <span className="req">*</span></label>
              <input data-testid="payinput-form-reason" className="field" value={inpForm.reason} onChange={(e) => ubahInp({ reason: e.target.value })} placeholder="Contoh: persetujuan direksi 3 Nov" /></div>
          </div>
        )}
      </FormModal>
    </div>
  );
}
