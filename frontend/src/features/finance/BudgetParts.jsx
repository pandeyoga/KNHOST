/**
 * BudgetParts (R6.3) — komponen pendukung BudgetView (dipisah agar file < 500 baris).
 * Berisi: DIM_TABS, BudgetFormModal, BudgetTable, BudgetRulesPanel, AlertsStrip, UnbudgetedPanel.
 *
 * PK-39 (FY-10/11/12, K-12) — tabel baku (`data-table head-wrap`, kolom aksi lekat kanan): kolom **PT** pada mode
 * gabungan, petunjuk "Komitmen", dokumen penyumbang komitmen & realisasi di bawah kunci, status ikon + teks + warna,
 * tombol **Riwayat**. Panel Kebijakan: mode hanya-baca dari Pusat Pengaturan (`budget.mode`) + tautan "Ubah di
 * Pusat Pengaturan" bagi pemegang `budget.configure`; sakelar lain (ambang, belum ada pagu, titik PO) tetap di sini.
 */
import MoneyInput from "../../components/MoneyInput";
import { useState } from "react";
import { AlertTriangle, ClipboardList, History, Pencil, Save, Trash2 } from "lucide-react";
import Button from "../../components/Button";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import DecimalInput from "../../components/DecimalInput";
import { openConfig } from "../settings/config/configDeepLink";
import { angkaRp } from "./ReportTable";
import { TraceValue } from "./traceLedger";
import { Panel, fmtPct } from "./financeShared";
import { teksBaku } from "../../utils/decimalInput";
import { formatDecimal } from "../../utils/formatters";

export const DIM_TABS = [
  { value: "account", label: "Per akun" },
  { value: "category", label: "Per kategori beban" },
];

export const MONTH_OPTS = [
  { value: "0", label: "Tahunan" }, { value: "1", label: "Januari" }, { value: "2", label: "Februari" },
  { value: "3", label: "Maret" }, { value: "4", label: "April" }, { value: "5", label: "Mei" },
  { value: "6", label: "Juni" }, { value: "7", label: "Juli" }, { value: "8", label: "Agustus" },
  { value: "9", label: "September" }, { value: "10", label: "Oktober" }, { value: "11", label: "November" },
  { value: "12", label: "Desember" },
];

// Status baris: ikon + teks + warna (bukan warna saja).
export const STATUS_META = {
  ok: { tone: "success", icon: "check", label: "Aman" },
  warning: { tone: "warning", icon: "alert", label: "Mendekati batas" },
  over: { tone: "danger", icon: "x", label: "Melampaui" },
};

// PK-39 — label mode dari server (`rules.mode_label`, pilihan registry `budget.mode`); ini hanya cadangan tampilan.
export const MODE_LABEL = { off: "Mati", warn: "Peringatkan", block: "Tolak bila melampaui" };
const UNBUDGETED_LABEL = { allow: "izinkan", warn: "peringatkan", block: "tolak" };
const MODE_META = {
  off: { icon: "circle", tone: "neutral", hint: "Anggaran hanya dipantau; transaksi tidak diperiksa." },
  warn: { icon: "alert", tone: "warning", hint: "Transaksi yang melampaui tetap jalan dengan peringatan dan jejak." },
  block: { icon: "lock", tone: "danger", hint: "Transaksi yang melampaui ditolak sampai pagu dinaikkan." },
};
export const COMMITMENT_HINT = "Sisa PO yang belum diterima + LPJ yang belum disetujui";

/* ── Form tambah anggaran ────────────────────────────────────────────────── */
// Fase 3 · P4 (L-03) — dulu form INLINE (`BudgetFormRow`) yang diselipkan di atas tabel; kini pop-up FormModal.
// Isian sama (akun/kategori, periode, nominal, catatan); galat simpan tampil di dalam pop-up.
export function BudgetFormModal({ open, dimension, keys, busy = false, error = "", onSubmit, onCancel }) {
  const [form, setForm] = useState({ key: "", month: "0", amount: "", note: "" });
  const opts = dimension === "account"
    ? (keys.accounts || []).map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))
    : (keys.categories || []).map((c) => ({ value: c.code, label: `${c.label} (${c.account_code || "—"})` }));
  const close = () => { setForm({ key: "", month: "0", amount: "", note: "" }); onCancel(); };
  const submit = async () => {
    const ok = await onSubmit(form);
    if (ok) setForm({ key: "", month: "0", amount: "", note: "" });
  };
  return (
    <FormModal open={open} onClose={close} size="md" icon={Save} testId="budget-form"
      title={`Anggaran baru · ${DIM_TABS.find((t) => t.value === dimension)?.label || ""}`}
      onSubmit={submit} busy={busy} error={error} submitLabel="Simpan"
      submitDisabled={!form.key || !form.amount}
      submitTestId="budget-form-submit" cancelTestId="budget-form-cancel">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="field-label">{dimension === "account" ? "Akun" : "Kategori beban"}</label>
          <KNSelect data-testid="budget-form-key" className="field" value={form.key}
            onValueChange={(v) => setForm((f) => ({ ...f, key: v }))} options={opts}
            placeholder={dimension === "account" ? "Pilih akun…" : "Pilih kategori…"} />
        </div>
        <div>
          <label className="field-label">Periode</label>
          <KNSelect data-testid="budget-form-month" className="field" value={form.month}
            onValueChange={(v) => setForm((f) => ({ ...f, month: v }))} options={MONTH_OPTS} />
        </div>
        <div>
          <label className="field-label">Nominal (Rp)</label>
          <MoneyInput testId="budget-form-amount" className="field" value={form.amount} placeholder="0"
            onChange={(v) => setForm((f) => ({ ...f, amount: v }))} />
        </div>
        <div className="sm:col-span-2">
          <label className="field-label">Catatan</label>
          <input data-testid="budget-form-note" className="field" value={form.note}
            placeholder="Catatan (opsional)" onChange={(e) => setForm((f) => ({ ...f, note: e.target.value }))} />
        </div>
      </div>
    </FormModal>
  );
}

/* ── Tabel rincian ─────────────────────────────────────────────────────── */
/** MN-T3 (bagian E) — `onTrace(row)` (opsional, dimensi akun): angka Realisasi = tautan ke buku besar akun itu.
 *  G7-L5 — satu baris teks per pagu; dokumen penyumbangnya di rincian (klik baris), aksi di satu menu supaya Status utuh. */
export function BudgetTable({ rows, showEntity = false, onOpen, onEdit, onDelete, onHistory, onTrace = null, activeKey, ...rest }) {
  const rid = (r) => (showEntity ? `${r.entity_id}-${r.key}` : r.key);
  return (
    <ResponsiveTable testId="budget-table" rows={rows} rowTestId={(r) => `budget-row-${rid(r)}`} onRowClick={onOpen} activeKey={activeKey} {...rest}
      columns={[
        showEntity && { key: "entity", header: <span data-testid="budget-col-entity">PT</span>, mobileLabel: "PT", priority: 1,
          render: (r) => <span data-testid={`budget-entity-${rid(r)}`}>{r.entity_name || "—"}</span> },
        { key: "label", header: "Pos anggaran", mobile: "title", lebar: 300, render: (r) => <span title={`${r.key} ${r.label}`}><span className="mr-2 text-kn-text-2">{r.key}</span><b>{r.label}</b></span> },
        { key: "month", header: "Periode", mobile: "subtitle", render: (r) => MONTH_OPTS[r.month || 0]?.label },
        { key: "budget", header: "Anggaran (Rp)", align: "right", mobile: "amount", render: (r) => <b>{angkaRp(r.budget)}</b> },
        { key: "committed", header: <span title={COMMITMENT_HINT} data-testid="budget-col-committed">Komitmen (Rp)</span>, mobileLabel: "Komitmen (Rp)", align: "right", priority: 4,
          render: (r) => <span data-testid={`budget-committed-${rid(r)}`}>{r.committed > 0 ? angkaRp(r.committed) : "—"}</span> },
        { key: "actual", header: "Realisasi (Rp)", align: "right", priority: 2, render: (r) => (
          <span data-testid={`budget-actual-${rid(r)}`}><TraceValue enabled={Boolean(onTrace)} onClick={() => onTrace(r)} testId={`budget-trace-${rid(r)}`}>{angkaRp(r.actual)}</TraceValue></span>) },
        { key: "remaining", header: "Sisa (Rp)", align: "right", priority: 1, render: (r) => (
          <b data-testid={`budget-remaining-${rid(r)}`} className={r.remaining < 0 ? "text-kn-danger-text" : ""}>{angkaRp(r.remaining)}</b>) },
        { key: "pct", header: "Terpakai", align: "right", priority: 3, render: (r) => <span title={`Realisasi saja ${fmtPct(r.used_pct)}`}>{fmtPct(r.spent_pct)}</span> },
        { key: "status", header: "Status", mobile: "badge", render: (r) => {
          const st = STATUS_META[r.status] || STATUS_META.ok;
          return <StatusBadge testId={`budget-status-${rid(r)}`} tone={st.tone} icon={st.icon} label={st.label} />;
        } },
      ]}
      actions={(r) => (
        <RowMenu label={`Aksi ${r.label || r.key}`} testId={`budget-menu-${rid(r)}`} items={[
          { key: "riwayat", label: "Riwayat pagu", icon: History, onClick: () => onHistory(r), testId: `budget-history-${rid(r)}` },
          { key: "ubah", label: "Ubah pagu", icon: Pencil, onClick: () => onEdit(r), testId: `budget-edit-${rid(r)}` },
          { key: "hapus", label: "Hapus pagu", icon: Trash2, bahaya: true, onClick: () => onDelete(r), testId: `budget-delete-${rid(r)}` },
        ]} />
      )} />
  );
}

/* ── Panel kebijakan (rules) ───────────────────────────────────────────── */
export function BudgetRulesPanel({ rules, isAdmin, onSave, defaultAccount }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const cur = rules || {};
  const meta = MODE_META[cur.mode] || MODE_META.warn;
  const d = draft || {
    warn_threshold_pct: teksBaku(cur.warn_threshold_pct ?? 85),
    unbudgeted_action: cur.unbudgeted_action || "allow",
    enforce_po_create: cur.enforce_po_create !== false,
    enforce_po_approve: cur.enforce_po_approve !== false,
  };
  const set = (k, v) => setDraft({ ...d, [k]: v });
  const tutup = () => { setOpen(false); setDraft(null); };
  const simpan = async () => {
    setBusy(true);
    const ok = await onSave({ warn_threshold_pct: Number(d.warn_threshold_pct), unbudgeted_action: d.unbudgeted_action,
      enforce_po_create: d.enforce_po_create, enforce_po_approve: d.enforce_po_approve });
    setBusy(false);
    if (ok) tutup();
  };
  const saatPo = [cur.enforce_po_create !== false && "dibuat", cur.enforce_po_approve !== false && "disetujui"].filter(Boolean).join(" dan ");

  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-fs-13 text-kn-text-2" data-testid="budget-rules-panel">
      <StatusBadge testId="budget-rules-mode" tone={meta.tone} icon={meta.icon} title={meta.hint}
        label={`Bila melampaui: ${cur.mode_label || MODE_LABEL[cur.mode] || MODE_LABEL.warn}`} />
      <span className="text-fs-12" data-testid="budget-rules-other">
        Mendekati batas mulai {formatDecimal(cur.warn_threshold_pct ?? 85)}%. Tanpa pagu: {UNBUDGETED_LABEL[cur.unbudgeted_action || "allow"] || cur.unbudgeted_action}.
        {" "}{saatPo ? `Pesanan beli diperiksa saat ${saatPo}.` : "Pesanan beli tidak diperiksa."}
      </span>
      <HelpTip label="Aturan anggaran" text={<span data-testid="budget-rules-mode-source">{`${meta.hint} Aturan ini dari ${cur.mode_source || "Pusat Pengaturan"}.`}</span>} />
      {isAdmin && (
        <span className="ml-auto inline-flex flex-wrap items-center gap-2">
          <Button jenis="teks" kecil testId="budget-rules-open-config" onClick={() => openConfig({ key: "budget.mode" })}>Ubah di Pusat Pengaturan</Button>
          <Button jenis="teks" kecil testId="budget-rules-toggle" onClick={() => { setDraft(null); setOpen(true); }}>Atur pemeriksaan</Button>
        </span>
      )}
      <FormModal open={open && isAdmin} onClose={tutup} size="md" title="Atur pemeriksaan anggaran" testId="budget-rules-form" onSubmit={simpan} busy={busy}
        submitLabel="Simpan" submitTestId="budget-rules-save">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="field-label">Mendekati batas mulai (%)</label>
            <DecimalInput min="0" max="100" data-testid="budget-rules-threshold" className="field" value={d.warn_threshold_pct}
              onChange={(v) => set("warn_threshold_pct", v)} />
          </div>
          <div>
            <label className="field-label">Bila belum ada pagu</label>
            <KNSelect data-testid="budget-rules-unbudgeted" className="field" value={d.unbudgeted_action} onValueChange={(v) => set("unbudgeted_action", v)}
              options={[{ value: "allow", label: "Izinkan" }, { value: "warn", label: "Peringatkan" }, { value: "block", label: "Tolak" }]} />
          </div>
          <label className="flex items-center gap-2 text-fs-13">
            <input type="checkbox" data-testid="budget-rules-po-create" checked={d.enforce_po_create} onChange={(e) => set("enforce_po_create", e.target.checked)} />
            Periksa saat pesanan beli dibuat
          </label>
          <label className="flex items-center gap-2 text-fs-13">
            <input type="checkbox" data-testid="budget-rules-po-approve" checked={d.enforce_po_approve} onChange={(e) => set("enforce_po_approve", e.target.checked)} />
            Periksa saat pesanan beli disetujui
          </label>
        </div>
        <p className="mt-3 text-fs-12 text-kn-text-2">Pesanan beli tanpa tanda anggaran masuk akun {defaultAccount || "persediaan"} (Persediaan).</p>
      </FormModal>
    </div>
  );
}

/* ── Strip alert & komitmen tanpa anggaran ─────────────────────────────────── */
/** Pos yang melampaui / mendekati batas pada dimensi yang dilihat; tombolnya menyaring daftar. Dimensi lain disebut dengan jalannya. */
export function AlertsStrip({ alerts, dimension, onStatus, onDimension }) {
  const hitung = (dim, status) => (alerts || []).filter((a) => a.dimension === dim && a.status === status).length;
  const over = hitung(dimension, "over");
  const warn = hitung(dimension, "warning");
  const lain = DIM_TABS.filter((t) => t.value !== dimension).map((t) => ({ ...t, n: hitung(t.value, "over") + hitung(t.value, "warning") })).filter((t) => t.n > 0);
  if (!over && !warn && !lain.length) return null;
  return (
    <div className="notice-bar warning mb-3 flex-wrap" data-testid="budget-alerts">
      <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
      <span>{over || warn ? `${over} pos melampaui anggaran, ${warn} pos mendekati batas.` : "Tidak ada pos yang mendekati batas di sini."}</span>
      {over > 0 && <Button jenis="teks" testId="budget-alert-over" onClick={() => onStatus("over")}>Lihat yang melampaui</Button>}
      {warn > 0 && <Button jenis="teks" testId="budget-alert-warning" onClick={() => onStatus("warning")}>Lihat yang mendekati batas</Button>}
      {lain.map((t) => <Button key={t.value} jenis="teks" testId={`budget-alert-dim-${t.value}`} onClick={() => onDimension(t.value)}>{t.label}: {t.n} perlu dilihat</Button>)}
    </div>
  );
}

// UAT 24 Okt (audit UI tahap 2) — G1-19: kartu dulu "1-1300 · akun" tanpa nama akun.
export function UnbudgetedPanel({ items, dimension, keys = null, showEntity = false }) {
  const nameOf = (k) => (dimension === "account"
    ? (keys?.accounts || []).find((a) => a.code === k)?.name
    : (keys?.categories || []).find((c) => c.code === k)?.label) || "";
  if (!items || items.length === 0) return null;
  return (
    <Panel title="Belanja terikat yang belum punya anggaran" icon={ClipboardList} testId="budget-unbudgeted" className="mt-3">
      <ResponsiveTable rows={items} rowKey={(u) => `${u.entity_id}-${u.dimension}-${u.key}`} rowTestId={(u) => `budget-unbudgeted-${u.key}`}
        columns={[
          showEntity && { key: "pt", header: "PT", mobileLabel: "PT", render: (u) => u.entity_name || "—" },
          { key: "label", header: "Pos anggaran", mobile: "title", lebar: 300,
            render: (u) => <><span className="mr-2 text-kn-text-2">{u.key}</span><b>{u.label || nameOf(u.key) || (dimension === "account" ? "akun" : "kategori")}</b></> },
          { key: "docs", header: "Dokumen", mobile: "subtitle", lebar: 420, render: (u) => (u.docs || []).map((x) => x.ref).join(", ") },
          { key: "committed", header: "Komitmen (Rp)", align: "right", mobile: "amount", render: (u) => <b>{angkaRp(u.committed)}</b> },
        ]} />
    </Panel>
  );
}
