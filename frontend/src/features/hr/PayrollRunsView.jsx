/**
 * PayrollRunsView — SDM › Penggajian › Proses Gaji.
 *
 * PY-T1 — jenis proses (Reguler · THR · Susulan); tabel slip per karyawan "Pendapatan · Potongan · PPh 21 · Gaji bersih"
 * yang bisa dibuka menjadi daftar komponen (Pendapatan · Potongan · Tanggungan perusahaan); panel "Cari slip" (nama atau
 * periode, `PayslipsView` mode tertanam) menggantikan tab Slip Gaji (id lama `hr-payslips` = alias ke layar ini).
 *
 * Daur proses (PK-22): Draf → Diajukan → Disahkan → Diposting → Dibayar; Batalkan dari tiga status pertama; Anulir dari
 * Diposting (jurnal gaji dibalik; izin `payroll.void`). Tiap tombol mengikuti izin `payroll.*` (`canCurrent`), bukan nama peran:
 *   create = Hitung gaji · Hitung Ulang · Ajukan · Batalkan draf   approve = Sahkan · Kembalikan · Batalkan yang diajukan
 *   post = Posting Jurnal   void = Anulir   pay = Bayar
 * Aksi uang meminta konfirmasi yang menyebut periode, jumlah karyawan, gaji bersih, dan PT; batal & void meminta alasan.
 * PY-T4 — Bayar membuka pop-up yang sama dengan tab Setoran & Pajak (`PayrollPayPanel.PayDialog`: rekening berperuntukan
 * Gaji, tanggal bayar, ringkasan daftar transfer); sesudah dibayar tampil "Dibayar {tanggal} dari {rekening}" dengan
 * tautan Daftar transfer (`TransferListPanel`) dan Lihat jurnal (L8). "Semua PT" → Bayar mati + "Pilih satu PT dulu."
 * Jurnal gagal (posting) tampil di bilah sendiri; prosesnya tetap Disahkan dan bisa diulang dari Posting Gagal.
 */
import { useEffect, useMemo, useState } from "react";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { Ban, Banknote, BookCheck, Calculator, FileText, Plus, RefreshCw, RotateCcw, Search, Undo2, XCircle } from "lucide-react";
import BatalkanUang from "../../components/BatalkanUang";   // PP-41
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import { ListToolbar } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { usePagedList } from "../../hooks/usePagedList";
import { DaftarFakta, pilihanStatus, StatusGaji } from "./hrShared";
import { askConfirm, askReason } from "../../services/confirmService";
import KNSelect from "../../components/KNSelect";
import EntityBadge from "../../components/EntityBadge";
import ErrorNotice from "../../components/ErrorNotice";
import FocusNotice from "../../components/FocusNotice";
import { JournalStatusBar } from "../../components/JournalStatusBadge";
import useFocusDoc from "../../hooks/useFocusDoc";
import useIntentKey from "../../hooks/useIntentKey";
import useViewPreset from "../../hooks/useViewPreset";
import { useAppNav } from "../../context/AppNavContext";
import PayslipsView, { SlipPopup } from "./PayslipsView";
import { PayDialog, TEKS_PILIH_PT } from "./PayrollPayPanel";
import TransferListPanel, { teksRekeningGaji } from "./TransferListPanel";
import { moneyPost } from "../../utils/moneyRequest";
import { canCurrent } from "../../config/roles";
import { rp, pct, RUN_STATUS, CAN_CANCEL, CAN_RECALC, CAN_VOID, RUN_TYPE_OPTIONS, recentMonths, curMonth, runTypeLabel,
  slipDeductions } from "./payrollUtils";
import { entityFullById, entityOptions } from "../../utils/entityLabel";
import { formatDate, formatPeriod } from "../../utils/formatters";
import { CSV_PROSES_GAJI, unduhExcel } from "./hrCsv";

/** Status proses gaji: ikon + teks + warna (bukan warna saja). */
export const PayrollRunStatus = StatusGaji;

/** Izin tiap langkah (`payroll.<aksi>`) — dibaca sekali per render. */
export function payrollPerms() {
  return { create: canCurrent("payroll", "create"), approve: canCurrent("payroll", "approve"),
    post: canCurrent("payroll", "post"), void: canCurrent("payroll", "void"), pay: canCurrent("payroll", "pay") };
}

/** Langkah berikutnya yang tertahan izin → kalimat alasan (ditulis di layar, bukan tooltip). */
export function nextStepHint(status, perms) {
  if (status === "draft" && !perms.create) return "Menyiapkan penggajian butuh izin menyiapkan gaji.";
  if (status === "pending_approval" && !perms.approve) return "Mengesahkan penggajian butuh izin mengesahkan gaji.";
  if (status === "approved" && !perms.post) return "Memposting jurnal gaji butuh izin memposting gaji.";
  if (status === "posted" && !perms.pay) return "Membayar gaji butuh izin membayar gaji.";
  return "";
}

/** PY-T1 — teks konfirmasi sahkan & kembalikan (spesifikasi PY-14). */
export const TEKS_SAHKAN = "Setelah disahkan, penggajian ini tidak bisa diubah. Bila ada koreksi, batalkan lalu hitung lagi.";
export const TEKS_KEMBALIKAN = "Penggajian kembali menjadi draf dan bisa dihitung ulang. Alasannya tersimpan di dokumen.";
export const TEKS_PERLU_HITUNG_ULANG = "Ada masukan yang dibatalkan sesudah penggajian ini dihitung — hitung ulang sebelum diajukan.";
/** G1-A (PY-07a) — galat mesin komisi (`run.commission_errors`, dari server): proses tertahan sampai dihitung ulang. */
export const galatKomisi = (run) => (Array.isArray(run?.commission_errors) ? run.commission_errors : []);
export const teksGalatKomisi = (run) => {
  const nama = [...new Set(galatKomisi(run).map((e) => e.employee_name || "karyawan tanpa nama"))].join(", ");
  return nama ? `Komisi ${nama} gagal dihitung — perbaiki penyebabnya lalu hitung ulang sebelum diajukan.` : "";
};

/** Slip satu proses: satu baris per karyawan; klik baris = rincian komponennya. PPh 21 nol ditulis "—" (M39). */
export function SlipTable({ slips, onOpen }) {
  return (
    <ResponsiveTable testId="payroll-payslips-table" rows={slips} rowTestId={(s) => `payslip-${s.id}`} onRowClick={onOpen} empty="Proses ini belum memuat slip."
      columns={[
        { key: "employee_name", header: "Karyawan", mobile: "title", render: (s) => <b className="text-kn-action">{s.employee_name}</b> },
        { key: "gross", header: "Pendapatan", align: "right", mobile: "field", render: (s) => rp(s.gross) },
        { key: "potongan", header: "Potongan", align: "right", mobile: "field", render: (s) => rp(slipDeductions(s)) },
        { key: "pph21", header: "PPh 21", align: "right", mobile: "field", render: (s) => <span data-testid={`payslip-pph-${s.id}`}>{Number(s.pph21 || 0) > 0 ? rp(s.pph21) : "—"}</span> },
        { key: "ter", header: "Tarif PPh 21", priority: 1, render: (s) => (
          <span data-testid={`payslip-ter-${s.id}`}>{Number(s.pph21 || 0) > 0 && s.pph21_method !== "annual_pasal17" && Number(s.pph21_rate || 0) > 0
            ? `TER${s.ter_category ? ` ${s.ter_category}` : ""} ${pct(s.pph21_rate)}` : "—"}</span>) },
        { key: "net", header: "Gaji bersih", align: "right", mobile: "amount", render: (s) => <b>{rp(s.net)}</b> },
      ]} />
  );
}

export default function PayrollRunsView({ selectedEntity, focusDoc, onClearFocus, cariAwal = false }) {
  const [status, setStatus] = useState("");
  const [buat, setBuat] = useState(false);
  const [slip, setSlip] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [entities, setEntities] = useState([]);
  const [form, setForm] = useState({ entity_id: "", period: curMonth(), run_type: "regular" });
  const [cari, setCari] = useState(!!cariAwal);
  const { canOpen } = useAppNav();
  const semuaPt = !selectedEntity || selectedEntity === "all";
  // Id lama `hr-payslips` (alias) — gerbang panel Cari slip memakai id lama supaya `hidden_views` peran kustom dipatuhi.
  const bisaCariSlip = canOpen("hr-payslips");
  useViewPreset("hr-payroll-runs", (p) => { if (p?.cari) setCari(true); });
  const [buatErr, setBuatErr] = useState("");
  const [busy, setBusy] = useState("");
  const [sel, setSel] = useState(null);
  const [payOpen, setPayOpen] = useState(false);
  const [transferOpen, setTransferOpen] = useState(false);
  const { openDocument } = useAppNav();
  const intent = useIntentKey("gaji");
  const perms = payrollPerms();

  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}), [selectedEntity]);

  const saring = useMemo(() => ({ ...params, ...(status ? { status } : {}) }), [params, status]);
  const daftar = usePagedList("/hr/payroll/runs", { params: saring, pageSize: 20 });
  const loadRuns = daftar.refresh;
  useEffect(() => {
    axios.get(`${API}/entities`).then((r) => {
      const list = Array.isArray(r.data) ? r.data : [];
      setEntities(list);
      setForm((f) => ({ ...f, entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : (list[0]?.id || "") }));
    }).catch(() => {});
  }, [selectedEntity]); // eslint-disable-line

  async function openRun(id) {
    try { const r = await axios.get(`${API}/hr/payroll/runs/${id}`); setSel(r.data || null); }
    catch (e) { setError(apiErrorText(e, "Gagal memuat rincian penggajian.")); }
  }
  async function createRun() {
    if (!form.entity_id || !form.period) { setBuatErr("Pilih PT dan periode."); return; }
    setBusy("create"); setBuatErr("");
    try {
      const r = await axios.post(`${API}/hr/payroll/runs`, { entity_id: form.entity_id, period: form.period, run_type: form.run_type });
      setNotice(`Penggajian ${r.data.number} (${runTypeLabel(r.data.run_type)}) siap (${r.data.totals.employees} karyawan).`); setError("");
      setBuat(false); await loadRuns(); setSel(r.data);
    } catch (e) { setBuatErr(apiErrorText(e, "Gagal menghitung penggajian.")); }
    finally { setBusy(""); }
  }

  const ptName = (run) => entityFullById(entities, run?.entity_id, "PT ini");
  const ringkas = (run) => `${formatPeriod(run.period)}${run.run_type && run.run_type !== "regular" ? ` · proses ${runTypeLabel(run.run_type)}` : ""} · ${run.totals?.employees ?? 0} karyawan · gaji bersih `
    + `${rp(run.totals?.net)} · ${ptName(run)}.`;

  // UAT 24 Okt (audit UI tahap 2) — G5-33: Sahkan / Posting menulis jurnal & mengunci gaji → konfirmasi dulu dengan
  // periode, total, PT, dan akibatnya (PK-22: `02` N5). PY-T4 — Bayar lewat pop-up `PayDialog` (konfirmasinya sendiri).
  const ACT_CONFIRM = {
    approve: { title: "Sahkan penggajian", effect: TEKS_SAHKAN, label: "Sahkan" },
    "post-gl": { title: "Posting jurnal gaji", effect: "Jurnal beban gaji & utang gaji dibuat di buku besar, bertanggal akhir periode gajinya.", label: "Posting" },
    recalculate: { title: "Hitung ulang penggajian", effect: "Slip dihitung lagi dari data karyawan, lembur, dan komisi terbaru.", label: "Hitung ulang" },
  };
  async function act(id, action, label) {
    const c = ACT_CONFIRM[action];
    if (c && sel) {
      const ok = await askConfirm({
        title: `${c.title} ${sel.number}?`,
        message: `${ringkas(sel)} ${c.effect}`,
        confirmLabel: c.label,
      });
      if (!ok) return;
    }
    setBusy(action);
    try {
      // Path eksplisit (literal) — agar kontrak FE↔BE terverifikasi statis.
      let r;
      if (action === "submit") r = await axios.post(`${API}/hr/payroll/runs/${id}/submit`);
      else if (action === "approve") r = await axios.post(`${API}/hr/payroll/runs/${id}/approve`);
      else if (action === "recalculate") r = await axios.post(`${API}/hr/payroll/runs/${id}/recalculate`);
      else r = await intent.send({ id, action }, (k) => moneyPost(`${API}/hr/payroll/runs/${id}/post-gl`, {}, k));
      const failed = action === "post-gl" && r.data?.gl_status === "failed";
      setNotice(failed ? `Jurnal gaji ${r.data.number} gagal — penggajian tetap Disahkan. Perbaiki penyebabnya lalu posting lagi.`
        : `${label} berhasil.`);
      setError("");
      setSel(r.data); await loadRuns();
      if (failed) window.dispatchEvent(new CustomEvent("kn-posting-failures-changed"));
    } catch (e) { setError(apiErrorText(e, `Gagal: ${label}.`)); }
    finally { setBusy(""); }
  }

  // UTANG ALUR F-6.7 — kembalikan payroll yang diajukan ke draf. Alasan WAJIB dan ditanyakan lewat `askReason()`.
  async function rejectRun(id) {
    const reason = await askReason({
      title: "Kembalikan penggajian ini ke draf?",
      description: TEKS_KEMBALIKAN,
      confirmLabel: "Kembalikan ke draf",
      reasonPlaceholder: "Contoh: tunjangan transport 3 karyawan belum masuk",
      danger: true,
    });
    if (!reason) return;
    setBusy("reject");
    try {
      const r = await axios.post(`${API}/hr/payroll/runs/${id}/reject`, { reason });
      setNotice("Penggajian dikembalikan ke draf."); setError("");
      setSel(r.data); await loadRuns();
    } catch (e) { setError(apiErrorText(e, "Gagal mengembalikan penggajian.")); }
    finally { setBusy(""); }
  }

  // PK-22 — batal (tanpa jurnal) dan anulir (jurnal dibalik): alasan wajib, pesan menyebut periode, nominal, PT.
  async function cancelRun(run) {
    const reason = await askReason({
      title: `Batalkan penggajian ${run.number}?`,
      description: `${ringkas(run)} Slip ikut dibatalkan; belum ada jurnal yang dibuat. Proses baru untuk periode ini bisa dibuat sesudahnya.`,
      confirmLabel: "Batalkan penggajian",
      reasonPlaceholder: "Contoh: periode lembur salah, akan dihitung ulang",
      danger: true,
    });
    if (!reason) return;
    setBusy("cancel");
    try {
      const r = await axios.post(`${API}/hr/payroll/runs/${run.id}/cancel`, { reason });
      setNotice(`Penggajian ${run.number} dibatalkan.`); setError("");
      setSel(r.data); await loadRuns();
    } catch (e) { setError(apiErrorText(e, "Gagal membatalkan penggajian.")); }
    finally { setBusy(""); }
  }
  async function voidRun(run) {
    const reason = await askReason({
      title: `Anulir penggajian ${run.number}?`,
      description: `${ringkas(run)} Jurnal gaji akan dibalik.`,
      confirmLabel: "Anulir",
      reasonPlaceholder: "Contoh: tunjangan transport salah hitung",
      danger: true,
    });
    if (!reason) return;
    setBusy("void");
    try {
      const body = { reason };
      const r = await intent.send({ id: run.id, ...body }, (k) => moneyPost(`${API}/hr/payroll/runs/${run.id}/void`, body, k));
      setNotice(`Penggajian ${run.number} dianulir; jurnal gaji dibalik.`); setError("");
      setSel(r.data); await loadRuns();
    } catch (e) { setError(apiErrorText(e, "Gagal menganulir penggajian.")); }
    finally { setBusy(""); }
  }

  // `/api/entities` tak punya field `name` — dulu label pilihan entitas KOSONG.
  const entOpts = entityOptions(entities);
  const monthOpts = recentMonths().map((m) => ({ value: m, label: formatPeriod(m) }));
  // Audit UI 24 Okt (082): daftar run dulu tidak kronologis (PR-00002 2026-08 di atas PR-00001 2026-09).
  const fokus = useFocusDoc(focusDoc, "payroll_run", async (id) => {
    setSel((await axios.get(`${API}/hr/payroll/runs/${id}`)).data || null);
  }, onClearFocus);

  const st = sel?.status;
  const hint = sel ? nextStepHint(st, perms) : "";
  const bisaBatal = sel && CAN_CANCEL.includes(st) && (st === "draft" ? perms.create : perms.approve);

  const tombolBuat = form.period ? `Hitung ${form.run_type === "regular" ? "gaji" : runTypeLabel(form.run_type)} ${formatPeriod(form.period)}` : "Hitung gaji";
  // Satu tombol utama sesuai tahapnya; langkah lain di menu.
  const utama = !sel ? null
    : st === "draft" && perms.create ? <Button jenis="utama" kecil testId="payroll-submit" sibuk={busy === "submit"} disabled={!!busy || !!sel.inputs_stale_at || galatKomisi(sel).length > 0} onClick={() => act(sel.id, "submit", "Ajukan")}>Ajukan</Button>
      : st === "pending_approval" && perms.approve ? <Button jenis="utama" kecil testId="payroll-approve" sibuk={busy === "approve"} disabled={!!busy} onClick={() => act(sel.id, "approve", "Sahkan")}>Sahkan</Button>
        : st === "approved" && perms.post ? <Button jenis="utama" kecil icon={BookCheck} testId="payroll-post-gl" sibuk={busy === "post-gl"} disabled={!!busy} onClick={() => act(sel.id, "post-gl", "Posting jurnal")}>{sel.gl_status === "failed" ? "Posting ulang" : "Posting jurnal"}</Button>
          : st === "posted" && perms.pay ? <Button jenis="utama" kecil icon={Banknote} testId="payroll-pay" disabled={!!busy || semuaPt} onClick={() => setPayOpen(true)}>Bayar</Button>
            : st === "paid" ? <BatalkanUang jenis="bayar_gaji" docId={sel.id} label="Batalkan pembayaran" tombol="biasa"
              onDone={async () => { setNotice(`Pembayaran ${sel.number} dibatalkan. Hutang gajinya terbuka lagi.`); setError(""); await openRun(sel.id); await loadRuns(); }} /> : null;
  const aksiLain = !sel ? [] : [
    st === "draft" && perms.create && CAN_RECALC.includes(st) && { key: "hitung", label: "Hitung ulang", icon: RotateCcw, testId: "payroll-recalc", disabled: !!busy, onClick: () => act(sel.id, "recalculate", "Hitung ulang") },
    st === "pending_approval" && perms.approve && { key: "kembali", label: "Kembalikan ke draf", icon: Undo2, testId: "payroll-reject", disabled: !!busy, onClick: () => rejectRun(sel.id) },
    ["posted", "paid"].includes(st) && perms.pay && { key: "transfer", label: "Daftar transfer", icon: FileText, testId: "payroll-transfer", onClick: () => setTransferOpen(true) },
    bisaBatal && { key: "batal", label: "Batalkan", icon: Ban, bahaya: true, testId: "payroll-cancel", disabled: !!busy, onClick: () => cancelRun(sel) },
    CAN_VOID.includes(st) && perms.void && { key: "anulir", label: "Anulir", icon: XCircle, bahaya: true, testId: "payroll-void", disabled: !!busy, onClick: () => voidRun(sel) },
  ].filter(Boolean);

  return (
    <div data-testid="payroll-runs-view">
      {/* Pesan sesudah aksi tampil di tempat aksinya: di jendela rincian bila sedang terbuka. */}
      {!sel && <OkNotice message={notice} onDismiss={() => setNotice("")} testId="payroll-notice" />}
      {!sel && <ErrorNotice message={error} onRetry={loadRuns} onDismiss={() => setError("")} testId="payroll-runs-error" />}
      <FocusNotice {...fokus} testId="payroll-focus-notice" />

      <ListToolbar testId="payroll-bilah" count={daftar.raw ? `${daftar.total} proses gaji` : null} actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="payroll-runs-refresh" onClick={loadRuns} />
          {bisaCariSlip && <Button icon={Search} testId="payroll-slip-search-toggle" onClick={() => setCari(true)}>Cari slip</Button>}
          <Button jenis="utama" icon={Plus} testId="payroll-create-button" disabled={!perms.create} title={perms.create ? undefined : "Menghitung gaji baru butuh izin menyiapkan gaji."}
            onClick={() => { setBuatErr(""); setBuat(true); }}>Hitung gaji</Button>
        </>
      )}>
        <FilterSelect testId="payroll-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
          options={pilihanStatus(Object.fromEntries(["draft", "pending_approval", "approved", "posted", "paid", "cancelled", "void"].map((k) => [k, RUN_STATUS[k].label])), daftar.raw)} />
      </ListToolbar>
      {!perms.create && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="payroll-create-no-perm">Menghitung gaji baru butuh izin menyiapkan gaji.</p>}

      <ResponsiveTable testId="payroll-runs-table" rows={daftar.items} loading={daftar.loading} error={daftar.error} onRetry={loadRuns} what="proses gaji"
        rowTestId={(r) => `payroll-run-${r.id}`} onRowClick={(r) => { setNotice(""); setError(""); openRun(r.id); }} filtered={Boolean(status)} onReset={() => setStatus("")}
        empty={status ? "Tidak ada proses gaji berstatus ini." : <EmptyState compact testId="payroll-runs-empty" title="Belum ada proses gaji." text="Mulai dari tombol Hitung gaji." />}
        columns={[
          { key: "period", header: "Periode", mobile: "title", render: (r) => <b>{formatPeriod(r.period)}</b> },
          { key: "number", header: "Nomor", mobile: "subtitle", render: (r) => <b className="text-kn-action">{r.number}</b> },
          { key: "run_type", header: "Jenis", mobile: "subtitle", render: (r) => <span data-testid={`payroll-run-type-${r.id}`}>{runTypeLabel(r.run_type)}{r.seq > 1 ? ` ke-${r.seq}` : ""}</span> },
          semuaPt && { key: "entity_id", header: "PT", mobile: "field", render: (r) => <EntityBadge entityId={r.entity_id} /> },
          { key: "employees", header: "Karyawan", align: "right", mobile: "field", render: (r) => <span data-testid={`payroll-run-karyawan-${r.id}`}>{r.totals?.employees ?? 0}</span> },
          { key: "gross", header: "Pendapatan", align: "right", priority: 2, render: (r) => rp(r.totals?.gross) },
          { key: "net", header: "Gaji bersih", align: "right", mobile: "amount", render: (r) => <b>{rp(r.totals?.net)}</b> },
          { key: "paid_date", header: "Dibayar", priority: 1, render: (r) => (r.paid_date ? formatDate(r.paid_date) : "—") },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <PayrollRunStatus status={r.status} /> },
        ]}
        footer={<PaginationBar {...propHalaman(daftar)}
          exportConfig={{ columns: CSV_PROSES_GAJI, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "proses-gaji" }}
          exportSpec={unduhExcel("hr_payroll_runs", "proses-gaji", [status && ["status", "eq", status]])} testId="payroll-runs-pager" label="proses gaji" />} />

      <FormModal open={buat && perms.create} onClose={() => { if (busy !== "create") setBuat(false); }} title="Hitung gaji" subtitle="Slip dihitung dari data karyawan, lembur, dan masukan bulan itu." icon={Calculator} size="sm"
        testId="payroll-create-form" onSubmit={createRun} submitLabel={tombolBuat} submitTestId="payroll-create-submit" busy={busy === "create"} submitDisabled={!form.entity_id || !form.period} error={buatErr}>
        <div className="grid gap-3">
          <div><label className="field-label">PT <span className="req">*</span></label>
            <KNSelect data-testid="payroll-create-entity" value={form.entity_id} onValueChange={(v) => setForm((f) => ({ ...f, entity_id: v }))} className="field" options={entOpts} placeholder="Pilih PT" /></div>
          <div><label className="field-label">Periode <span className="req">*</span></label>
            <KNSelect data-testid="payroll-create-period" value={form.period} onValueChange={(v) => setForm((f) => ({ ...f, period: v }))} className="field" options={monthOpts} placeholder="Pilih periode" /></div>
          <div><label className="field-label">Jenis proses <span className="req">*</span></label>
            <KNSelect data-testid="payroll-create-type" value={form.run_type} onValueChange={(v) => setForm((f) => ({ ...f, run_type: v }))} className="field" options={RUN_TYPE_OPTIONS} />
            {form.run_type !== "regular" && <p className="mt-1 text-fs-13 text-kn-text-2" data-testid="payroll-create-type-hint">{form.run_type === "thr" ? "Proses THR memuat karyawan yang punya masukan THR yang sudah disahkan (tab Masukan Bulanan)." : "Proses susulan memuat masukan yang sudah disahkan tetapi belum terpakai di proses lain periode ini."}</p>}</div>
        </div>
      </FormModal>

      {/* PY-T1 — Cari slip (menggantikan tab Slip Gaji; alamat lama `hr-payslips` membuka jendela ini) */}
      <DetailPopup open={cari && bisaCariSlip} onClose={() => setCari(false)} title="Cari slip" subtitle="Semua slip gaji, per karyawan dan periode" testId="payroll-slip-search" maxWidth="max-w-5xl">
        <PayslipsView selectedEntity={selectedEntity} />
      </DetailPopup>

      <DetailPopup open={Boolean(sel)} onClose={() => setSel(null)} testId="payroll-run-detail" maxWidth="max-w-5xl"
        title={sel ? `Gaji ${formatPeriod(sel.period)}` : "Proses gaji"} subtitle={sel ? [sel.number, runTypeLabel(sel.run_type), ptName(sel)].join(", ") : ""}
        badges={sel && <PayrollRunStatus status={st} testId="payroll-detail-status" />}
        actions={sel && (
          <span className="flex flex-wrap items-center justify-end gap-2" data-testid="payroll-actions">
            {utama}
            {aksiLain.length > 0 && <RowMenu label="Aksi lain proses gaji" testId="payroll-menu" items={aksiLain} />}
          </span>
        )}>
        {sel && (
          <>
            <OkNotice message={notice} onDismiss={() => setNotice("")} testId="payroll-notice" />
            <ErrorNotice message={error} onDismiss={() => setError("")} testId="payroll-runs-error" />
            {hint && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="payroll-next-hint">{hint}</p>}
            {st === "posted" && perms.pay && semuaPt && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="payroll-pay-why">{TEKS_PILIH_PT}</p>}
            {st === "draft" && sel.inputs_stale_at && <p className="mb-2 text-fs-13 text-kn-warning-text" data-testid="payroll-stale-hint">{TEKS_PERLU_HITUNG_ULANG}</p>}
            {galatKomisi(sel).length > 0 && <p className="mb-2 text-fs-13 text-kn-warning-text" data-testid="payroll-commission-error" title={galatKomisi(sel).map((e) => e.message).join(" ")}>{teksGalatKomisi(sel)}</p>}
            {st === "paid" && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="payroll-paid-hint">Gaji yang sudah dibayar tidak bisa dianulir. Salah rekening atau ditolak bank: batalkan pembayarannya, lalu bayar lagi. Salah hitung: lewat proses susulan.</p>}
            {(sel.rekening_diganti || []).length > 0 && !["cancelled", "void"].includes(st) && (   /* PP-14 (C42) — dilihat sebelum disahkan dan ditransfer */
              <div className="notice-bar warning !mb-3" data-testid="payroll-rekening-diganti">
                <span><b>Rekening gaji baru diganti.</b>
                  {sel.rekening_diganti.map((x) => <span key={x.employee_id} className="block">{x.name}: {teksRekeningGaji(x, st)}</span>)}
                </span>
              </div>
            )}
            {sel.status === "approved" && <JournalStatusBar doc={sel} testId="payroll-gl-status" />}
            {sel.reject_reason && st === "draft" && (
              <div className="notice-bar warning !mb-3" data-testid="payroll-reject-reason">
                <span><b>Dikembalikan ke draf</b>{sel.rejected_by ? ` oleh ${sel.rejected_by}` : ""}: {sel.reject_reason}</span>
              </div>
            )}
            {st === "cancelled" && (
              <div className="notice-bar warning !mb-3" data-testid="payroll-cancel-reason">
                <span><b>Dibatalkan</b>{sel.cancelled_by ? ` oleh ${sel.cancelled_by}` : ""}{sel.cancelled_at ? ` pada ${formatDate(sel.cancelled_at)}` : ""}: {sel.cancel_reason}</span>
              </div>
            )}
            {st === "void" && (
              <div className="notice-bar warning !mb-3" data-testid="payroll-void-reason">
                <span><b>Dianulir</b>{sel.voided_by ? ` oleh ${sel.voided_by}` : ""}{sel.void_journal_number ? `, jurnal pembalik ${sel.void_journal_number}` : ""}: {sel.void_reason}</span>
              </div>
            )}
            <div className="grid grid-cols-1 gap-x-8 md:grid-cols-2">
              <DaftarFakta rows={[
                { label: "Karyawan", value: `${sel.totals?.employees ?? 0} orang` },
                { label: "Pendapatan", value: rp(sel.totals?.gross) },
                { label: "Potongan dan pajak", value: rp((sel.totals?.bpjs_emp || 0) + (sel.totals?.other_deductions || 0) + (sel.totals?.pph21 || 0)) },
                { label: "Gaji bersih", value: <b>{rp(sel.totals?.net)}</b> },
              ]} />
              <DaftarFakta rows={[
                sel.journal_number && { label: "Jurnal gaji", testId: "payroll-journal-ref", value: `${sel.journal_number}${sel.journal_date ? `, tanggal buku ${formatDate(sel.journal_date)}` : ""}` },
                sel.paid_journal_number && { label: "Jurnal bayar", testId: "payroll-paid-ref", value: sel.paid_journal_number },
                st === "paid" && (sel.paid_date || sel.pay_account_name) && { label: "Dibayar", testId: "payroll-paid-info", value: (
                  <>
                    {[sel.paid_date ? formatDate(sel.paid_date) : "", sel.pay_account_name ? `dari ${sel.pay_account_name}` : "", sel.transfer_count ? `(${sel.transfer_count} penerima)` : ""].filter(Boolean).join(" ")}
                    <span className="flex flex-wrap gap-3">
                      {perms.pay && <button type="button" className="link-button" data-testid="payroll-paid-transfer" onClick={() => setTransferOpen(true)}>Daftar transfer</button>}
                      {sel.paid_journal_id && canCurrent("accounting", "view") && <button type="button" className="link-button" data-testid="payroll-paid-journal"
                        onClick={() => openDocument({ view: "general-ledger", focus_type: "journal_entry", focus_id: sel.paid_journal_id })}>Lihat jurnal</button>}
                    </span>
                  </>) },
                sel.recalc_count > 0 && st === "draft" && { label: "Hitung ulang", testId: "payroll-recalc-info", value: `Dihitung ulang ${sel.recalc_count}×, terakhir oleh ${sel.recalculated_by || "—"}${sel.recalculated_at ? `, ${formatDate(sel.recalculated_at)}` : ""}` },
              ]} />
            </div>
            <div className="mt-3"><SlipTable slips={sel.payslips || []} onOpen={setSlip} /></div>
            <p className="mt-1 text-fs-13 text-kn-text-2">Klik karyawan untuk melihat komponen slipnya. Potongan = BPJS karyawan dan potongan lain, tanpa PPh 21.</p>
          </>
        )}
      </DetailPopup>
      <SlipPopup slip={slip} onClose={() => setSlip(null)} />
      {sel && <PayDialog open={payOpen} pt={ptName(sel)} onClose={() => setPayOpen(false)}
        run={{ id: sel.id, number: sel.number, period: sel.period, entity_id: sel.entity_id, net: sel.totals?.net,
          employees: sel.totals?.employees, journal_date: sel.journal_date }}
        onPaid={async (run) => {
          setPayOpen(false); setNotice(`Gaji ${run.number} dibayar dari ${run.pay_account_name || "rekening gaji"}.`); setError("");
          await openRun(run.id); await loadRuns(); setTransferOpen(true);
        }} />}
      {sel && transferOpen && <TransferListPanel runId={sel.id} onClose={() => setTransferOpen(false)} />}
    </div>
  );
}
