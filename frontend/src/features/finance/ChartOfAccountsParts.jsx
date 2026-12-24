/**
 * ChartOfAccountsParts — konstanta & pop-up Bagan Akun (dipisah dari ChartOfAccounts.jsx agar < 500 baris).
 *
 * Fase 3 · P4 (L-03) — tiga pop-up buatan sendiri diganti cangkang baku:
 *  · form "Tambah Akun" yang dulu DISELIPKAN di atas tabel (inline) → `AddAccountModal` (FormModal);
 *  · "Ubah Akun" (`div fixed inset-0`) → `EditAccountModal` (FormModal; galat server tampil di dalam pop-up);
 *  · "Detail & riwayat" (`div fixed inset-0`) → `AccountDetailModal` (DetailModal framed + PageTabs).
 * Isian, aturan simpan & testid isian tidak berubah.
 */
import { apiErrorText } from "../../utils/apiError";
import { useState } from "react";
import { BookOpen, Pencil, Plus } from "lucide-react";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import DetailModal from "../../components/DetailModal";
import PageTabs from "../../components/PageTabs";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";

export const TYPE_META = {
  asset: { label: "Aset", tone: "bg-kn-action-soft text-kn-action" },
  liability: { label: "Kewajiban", tone: "bg-kn-danger-soft text-kn-danger-text" },
  equity: { label: "Ekuitas", tone: "bg-kn-action-soft text-kn-action" },
  income: { label: "Pendapatan", tone: "bg-kn-success-soft text-kn-success-text" },
  expense: { label: "Beban", tone: "bg-kn-warning-soft text-kn-warning-text" },
};
export const TYPE_ORDER = ["asset", "liability", "equity", "income", "expense"];
export const TYPE_OPTIONS = TYPE_ORDER.map((t) => ({ value: t, label: TYPE_META[t].label }));
export const EMPTY_FORM = { code: "", name: "", type: "asset", parent_code: "", is_postable: true };

/** Tambah akun — dulu form inline di atas tabel (`coa-add-form`), kini pop-up. */
export function AddAccountModal({ open, scopeEntityId, scopeLabel, parentOptions, onClose, onSaved }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — tulis ke /api/gl/ ber-Idempotency-Key (kirim ulang isi sama memakai kunci sama).
  const intent = useIntentKey("coa");
  const close = () => { setForm(EMPTY_FORM); setErr(""); onClose(); };

  const submit = async () => {
    if (!form.code.trim() || !form.name.trim()) return;
    setSaving(true); setErr("");
    try {
      const params = scopeEntityId ? { entity_id: scopeEntityId } : {};
      await intent.send({ ...form, ...params }, (k) => moneyPost(`${API}/gl/accounts`, form, k, { params }));
      setForm(EMPTY_FORM);
      await onSaved();
    } catch (e) {
      setErr(apiErrorText(e, "Gagal membuat akun."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <FormModal open={open} onClose={close} title="Tambah Akun" icon={Plus} size="md"
      subtitle={scopeEntityId
        ? `Akun akan dibuat khusus untuk PT ${scopeLabel}.`
        : "Akun akan dibuat sebagai template global (semua PT)."}
      testId="coa-add-form" onSubmit={submit} busy={saving} error={err}
      submitDisabled={!form.code.trim() || !form.name.trim()}
      submitLabel={saving ? "Menyimpan..." : "Simpan Akun"} submitTestId="coa-form-submit">
      <div className="grid gap-3 sm:grid-cols-2">
        <Labeled label="Kode Akun">
          <input data-testid="coa-form-code" className="field py-1 text-fs-12 tabular-nums" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} placeholder="6-5000" required />
        </Labeled>
        <Labeled label="Nama Akun">
          <input data-testid="coa-form-name" className="field py-1 text-fs-12" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Beban Pemasaran" required />
        </Labeled>
        <Labeled label="Tipe">
          <KNSelect data-testid="coa-form-type" className="field py-1 text-fs-12" value={form.type} onValueChange={(v) => setForm({ ...form, type: v })} options={TYPE_OPTIONS} />
        </Labeled>
        <Labeled label="Akun Induk (opsional)">
          <KNSelect data-testid="coa-form-parent" className="field py-1 text-fs-12" value={form.parent_code} onValueChange={(v) => setForm({ ...form, parent_code: v })} options={parentOptions} placeholder="— Tanpa induk —" />
        </Labeled>
        <Labeled label="Jenis Akun">
          <div className="flex gap-1 mt-0.5">
            {[{ k: true, t: "Detail" }, { k: false, t: "Kelompok" }].map((o) => (
              <button type="button" key={String(o.k)} data-testid={`coa-form-postable-${o.k}`}
                aria-pressed={form.is_postable === o.k}
                className={`flex-1 text-fs-12 font-semibold rounded-md py-1 border ${form.is_postable === o.k ? "bg-kn-action text-white border-kn-action" : "bg-white border-kn-divider text-kn-text-2"}`}
                onClick={() => setForm({ ...form, is_postable: o.k })}>{o.t}</button>
            ))}
          </div>
        </Labeled>
      </div>
    </FormModal>
  );
}

export function EditAccountModal({ acc, scopeEntityId, scopeLabel, onClose, onSaved }) {
  const [name, setName] = useState(acc.name);
  const [isActive, setIsActive] = useState(acc.is_active !== false);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("coae");

  const save = async () => {
    setSaving(true); setErr("");
    try {
      const params = scopeEntityId ? { entity_id: scopeEntityId } : {};
      const body = { name: name.trim(), is_active: isActive };
      await intent.send({ id: acc.code, ...body, ...params },
        (k) => moneyPatch(`${API}/gl/accounts/${acc.code}`, body, k, { params }));
      await onSaved();
    } catch (e) {
      // Dulu pop-up ditutup lalu galat tampil di halaman; kini galat tampil di pop-up (isian tidak hilang).
      setErr(apiErrorText(e, "Gagal menyimpan akun."));
    } finally {
      setSaving(false);
    }
  };

  const willOverride = scopeEntityId && acc.entity_id !== scopeEntityId;

  return (
    <FormModal open onClose={onClose} title={`Ubah Akun ${acc.code}`} icon={Pencil} size="sm"
      testId="coa-edit-modal" onSubmit={save} busy={saving} error={err}
      submitLabel={saving ? "Menyimpan..." : "Simpan"} submitTestId="coa-edit-save">
      <div className="space-y-3">
        <Labeled label="Nama Akun">
          <input data-testid="coa-edit-name" className="field py-1.5 text-fs-13" value={name} onChange={(e) => setName(e.target.value)} />
        </Labeled>
        <label className="flex items-center gap-2 text-fs-12 text-kn-text">
          <input data-testid="coa-edit-active" type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
          {/* G1-22 — akun kelompok (is_postable=false) memang tidak bisa dijurnal; label mengikuti jenisnya. */}
          {acc.is_postable === false ? "Akun aktif (kelompok — tidak dijurnal)" : "Akun aktif (dapat dijurnal)"}
        </label>
        {willOverride && (
          <p data-testid="coa-edit-override-note" className="text-fs-12 text-kn-action bg-kn-action-soft rounded-md px-2 py-1.5">
            Perubahan ini akan membuat <b>override</b> khusus untuk PT <b>{scopeLabel}</b>. Template global & PT lain tidak terpengaruh.
          </p>
        )}
        {acc.system && !scopeEntityId && <p className="text-fs-12 text-kn-text-2">Akun baku sistem — hanya nama & status aktif yang dapat diubah.</p>}
      </div>
    </FormModal>
  );
}

export function AccountDetailModal({ acc, canAudit, scopeLabel, entities, onClose }) {
  const [tab, setTab] = useState("info");
  const layer = acc.entity_id ? (entities.find((e) => e.id === acc.entity_id)?.short_name || "Badan usaha tidak dikenal") : "Template global";
  const info = [
    ["Kode", acc.code], ["Nama", acc.name], ["Jenis", TYPE_META[acc.type]?.label || acc.type],
    ["Induk", acc.parent_code || "—"], ["Saldo normal", acc.normal_balance === "debit" ? "Debit" : "Kredit"],
    ["Detail/Kelompok", acc.is_postable ? "Detail (dapat dijurnal)" : "Kelompok (tidak dijurnal)"], ["Status", acc.is_active === false ? "Nonaktif" : "Aktif"],
    ["Lapisan", layer], ["Dilihat sebagai", scopeLabel], ["Akun sistem", acc.system ? "Ya" : "Tidak"],
  ];
  return (
    // INV-UI-01 — DetailModal memakai overlayDismiss (opsi dropdown ber-portal tidak menutup pop-up); × melayang.
    <DetailModal onClose={onClose} framed size="md" label={`Akun ${acc.code}`} testId="coa-detail-modal">
      <div className="flex items-center gap-2 pb-2 pr-6">
        <BookOpen size={15} className="text-kn-action shrink-0" />
        <h3 className="font-bold text-fs-14 truncate" data-testid="coa-detail-title">
          <span className="font-mono tabular-nums text-kn-text-2">{acc.code}</span> · {acc.name}
        </h3>
      </div>
      <PageTabs testId="coa-detail-tabs" value={tab} onChange={setTab} ariaLabel="Rincian akun" tabs={[
        { key: "info", label: "Rincian", testId: "coa-detail-tab-info" },
        { key: "history", label: "Riwayat Perubahan", testId: "coa-detail-tab-history", hidden: !canAudit },
      ]} />
      <div className="pt-3">
        {tab === "info" && (
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-fs-12" data-testid="coa-detail-info">
            {info.map(([k, v]) => (
              <div key={k}><dt className="text-fs-12 font-bold uppercase text-kn-text-2">{k}</dt><dd className="text-kn-text">{v}</dd></div>
            ))}
          </dl>
        )}
        {tab === "history" && canAudit && (
          <AuditHistoryPanel entityType="gl_account" entityId={acc.code} testIdPrefix="coa-history" showLayer />
        )}
      </div>
    </DetailModal>
  );
}

export function Labeled({ label, children }) {
  return (
    <div>
      <label className="text-fs-12 font-bold uppercase text-kn-text-2">{label}</label>
      {children}
    </div>
  );
}
