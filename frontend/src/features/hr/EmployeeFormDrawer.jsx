import KNDatePicker from "@/components/KNDatePicker";
import apiErrorText from "../../utils/apiError";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import useSimpanUsang from "@/hooks/useSimpanUsang";
import { useState } from "react";
import LocationFields from "@/components/LocationFields";
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { Plus, Trash2, Save, UserRound } from "lucide-react";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import FormSection from "../../components/FormSection";
import { Switch } from "@/components/ui/switch";
import { formatCurrency } from "../../utils/formatters";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { parseDecimal } from "../../utils/decimalInput";

// Fase 3 · P6 (L-03/L-10) — dulu `Sheet` samping (kaki terbalik, satu dinding isian). Kini FormModal baku
// (layar penuh 1 kolom di HP, Esc/latar aman) dengan 4 bagian bernomor. Isian & testid TIDAK berubah.

const PTKP_OPTIONS = ["TK0", "TK1", "TK2", "TK3", "K0", "K1", "K2", "K3"].map((v) => ({ value: v, label: v }));
const JKK_OPTIONS = ["", "I", "II", "III", "IV", "V"].map((v) => ({ value: v, label: v ? `Kelas ${v}` : "— pilih kelas —" }));
const GENDER_OPTIONS = [{ value: "", label: "— pilih —" }, { value: "L", label: "Laki-laki" }, { value: "P", label: "Perempuan" }];
// UAT 24 Okt (audit UI tahap 2) — G5-28: satu nama status "Keluar" di semua tempat (dulu "Resigned"/"Keluar (resign)").
const STATUS_OPTIONS = [{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }, { value: "resigned", label: "Keluar" }];

const EMPTY = {
  name: "", nik: "", user_id: "", dob: "", gender: "", phone: "", email: "", address: "", ...pickLoc(),
  department_id: "", position_id: "", shift_id: "", device_user_id: "",
  employment_type: "tetap", join_date: "", status: "active",
  npwp: "", ptkp_status: "TK0", bpjs_kes_enabled: false, bpjs_kes_no: "",
  bpjs_tk_enabled: false, bpjs_tk_no: "", jkk_risk_class: "",
  bank_name: "", bank_acc_no: "", bank_acc_name: "", base_salary: "", allowances: [], entity_id: "",
};

function Field({ label, req, children }) {
  return (
    <div>
      <label className="block text-fs-12 font-semibold text-kn-text-2 mb-1">
        {label} {req && <span className="req">*</span>}
      </label>
      {children}
    </div>
  );
}

// PY-T2 (PY-09) — gaji pokok, tunjangan, dan PT bernilai turunan Riwayat Kompensasi / Penugasan PT (bertanggal berlaku,
// disahkan). Saat MENGUBAH karyawan ketiganya hanya-baca dan tidak dikirim (server menolaknya); saat membuat tetap diisi
// (menjadi baris riwayat pertama, berlaku sejak tanggal masuk).
export const PETUNJUK_RIWAYAT = "Ubah lewat Riwayat Kompensasi.";
export const FIELD_RIWAYAT = ["base_salary", "allowances", "entity_id"];
/** Badan permintaan simpan karyawan: mode ubah tanpa field riwayat. */
export function badanKaryawan(form, isEdit) {
  const payload = {
    ...form,
    base_salary: parseDecimal(form.base_salary) || 0,
    allowances: (form.allowances || []).filter((a) => a.name).map((a) => ({ name: a.name, amount: parseDecimal(a.amount) || 0 })),
  };
  if (isEdit) FIELD_RIWAYAT.forEach((k) => { delete payload[k]; });
  return payload;
}

const isiDari = (e) => ({
  ...EMPTY, ...Object.fromEntries(Object.entries(e).filter(([, v]) => v !== null)),
  base_salary: e.base_salary != null ? String(e.base_salary) : "",
  allowances: Array.isArray(e.allowances) ? e.allowances : [],
});
const badanUbah = (form) => badanKaryawan(form, true);

function Section({ number, title, children }) {
  return (
    <FormSection number={number} title={title} testId={`employee-sec-${number}`}>
      <div className="space-y-3">{children}</div>
    </FormSection>
  );
}

export function EmployeeFormDrawer({ open, onClose, onSaved, editEmployee, departments = [], positions = [], entities = [], users = [], settings = {}, shifts = [], defaultEntity }) {
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const editId = editEmployee?.id || null;
  const toggles = settings?.feature_toggles || {};
  // Tanpa izin melihat data pribadi, isian ini kosong di layar tetapi nilainya tetap tersimpan (server mengabaikan isian kosong).
  const tersembunyi = !!(editId && editEmployee?.pii_redacted);
  const petunjuk = (teks) => (tersembunyi ? "Tersembunyi. Isi hanya untuk mengganti" : teks);
  const empTypes = settings?.employment_types || ["tetap", "kontrak", "harian", "borongan"];

  const usang = useSimpanUsang(editEmployee, { isiDari, badan: badanUbah, kunci: open && (editId || "baru"), terapkan: (p) => setForm((f) => ({ ...f, ...p })) });   // P1-C

  useSaatBuka(open && (editId || "baru"), () => {
    if (editEmployee) {
      setForm(isiDari(editEmployee));
    } else {
      setForm({ ...EMPTY, entity_id: defaultEntity && defaultEntity !== "all" ? defaultEntity : "" });
    }
    setError("");
  });

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const deptPositions = positions.filter((p) => p.parent_id === form.department_id);

  const addAllowance = () => set("allowances", [...(form.allowances || []), { name: "", amount: 0 }]);
  const updAllowance = (i, k, v) => {
    const a = [...form.allowances];
    a[i] = { ...a[i], [k]: k === "amount" ? (parseDecimal(v) || 0) : v };
    set("allowances", a);
  };
  const delAllowance = (i) => set("allowances", form.allowances.filter((_, idx) => idx !== i));

  async function submit() {
    if (!form.name.trim()) { setError("Nama karyawan wajib diisi."); return; }
    if (toggles.npwp_required && !tersembunyi && !String(form.npwp || "").trim()) { setError("NPWP wajib diisi (sesuai pengaturan HR)."); return; }
    const { isi, dilihat, ada } = usang.susun(form);
    if (editId && !ada) { setError(BELUM_BERUBAH); return; }
    setSaving(true); setError(""); usang.lupakan();
    try {
      if (editId) await axios.patch(`${API}/hr/employees/${editId}`, { data: isi, dilihat });
      else await axios.post(`${API}/hr/employees`, badanKaryawan(form, false));
      setSaving(false);
      onSaved?.(editId ? "Data karyawan diperbarui." : "Karyawan baru dibuat.");
      onClose?.();
    } catch (e) {
      setSaving(false);
      if (!usang.tangkap(e)) setError(apiErrorText(e, "Gagal menyimpan karyawan."));
    }
  }

  const userOptions = [{ value: "", label: "— Tanpa akun pengguna —" }, ...users.map((u) => ({ value: u.id, label: `${u.name} (${u.role})` }))];
  const entityOptions = [{ value: "", label: "— Entitas default —" }, ...entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id }))];

  return (
    <FormModal open={open} onClose={() => onClose?.()} busy={saving} size="lg" icon={UserRound} testId="employee-form-drawer" usang={usang}
      title={editId ? `Ubah Karyawan · ${editEmployee?.code || ""}` : "Tambah Karyawan"}
      subtitle="Data pribadi, kepegawaian, pajak & BPJS, serta rekening dan komponen gaji."
      footer={(
        // G5-28: kaki standar — Batal kiri, tombol utama kanan berukuran normal (dulu terbalik & lebar penuh).
        <div className="flex justify-end gap-2">
          <button type="button" data-testid="employee-cancel-button" onClick={() => onClose?.()} className="secondary-button" disabled={saving}>Batal</button>
          <button type="button" data-testid="employee-save-button" disabled={saving || !form.name?.trim()} title={!form.name?.trim() ? "Nama lengkap wajib diisi" : undefined} onClick={submit} className="primary-button">
            <Save size={14} /> {saving ? "Menyimpan..." : editId ? "Simpan Perubahan" : "Buat Karyawan"}
          </button>
        </div>
      )}>
        <div className="space-y-4">
          {error && <div className="notice-bar danger" data-testid="employee-form-error"><span>{error}</span></div>}

          <Section number={1} title="Data Pribadi">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Nama Lengkap" req>
                <input data-testid="employee-name-input" value={form.name} onChange={(e) => set("name", e.target.value)} className="field" placeholder="mis. Siti Rahmawati" />
              </Field>
              <Field label="NIK / No. Identitas">
                <input data-testid="employee-nik-input" value={form.nik} onChange={(e) => set("nik", e.target.value)} className="field" placeholder={petunjuk("16 digit NIK KTP")} />
              </Field>
              <Field label="Jenis Kelamin">
                <KNSelect data-testid="employee-gender-select" value={form.gender} onValueChange={(v) => set("gender", v)} className="field" placeholder="Pilih" options={GENDER_OPTIONS} />
              </Field>
              <Field label="Tanggal Lahir">
                <KNDatePicker data-testid="employee-dob-input" value={form.dob} onChange={(v) => set("dob", v)} placeholder="Tanggal lahir" />
              </Field>
              <Field label="Telepon">
                <input data-testid="employee-phone-input" value={form.phone} onChange={(e) => set("phone", e.target.value)} className="field" placeholder="mis. 0812…" />
              </Field>
              <Field label="Email">
                <input data-testid="employee-email-input" value={form.email} onChange={(e) => set("email", e.target.value)} className="field" placeholder="mis. nama@perusahaan.id" />
              </Field>
              <div className="sm:col-span-2">
                <Field label="Alamat">
                  <textarea data-testid="employee-address-input" value={form.address} onChange={(e) => set("address", e.target.value)} className="field" rows="2" placeholder="Alamat domisili" />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <LocationFields testId="employee-loc" compact required={false} value={pickLoc(form)} onChange={(p) => setForm((f) => ({ ...f, ...p }))} />
              </div>
            </div>
          </Section>

          <Section number={2} title="Kepegawaian">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Departemen">
                <KNSelect data-testid="employee-department-select" value={form.department_id} onValueChange={(v) => setForm((f) => ({ ...f, department_id: v, position_id: "" }))} className="field" placeholder="Pilih departemen"
                  options={[{ value: "", label: "— Tidak ditentukan —" }, ...departments.map((d) => ({ value: d.id, label: d.name }))]} />
              </Field>
              <Field label="Jabatan / Posisi">
                <KNSelect data-testid="employee-position-select" value={form.position_id} onValueChange={(v) => set("position_id", v)} className="field" placeholder="Pilih jabatan"
                  options={[{ value: "", label: "— Tidak ditentukan —" }, ...deptPositions.map((p) => ({ value: p.id, label: p.name }))]} />
              </Field>
              <Field label="Status Kepegawaian">
                <KNSelect data-testid="employee-emptype-select" value={form.employment_type} onValueChange={(v) => set("employment_type", v)} className="field" placeholder="Pilih"
                  options={empTypes.map((t) => ({ value: t, label: t.charAt(0).toUpperCase() + t.slice(1) }))} />
              </Field>
              <Field label="Tanggal Masuk">
                <KNDatePicker data-testid="employee-joindate-input" value={form.join_date} onChange={(v) => set("join_date", v)} placeholder="Tanggal bergabung" />
              </Field>
              <Field label="Status">
                <KNSelect data-testid="employee-status-select" value={form.status} onValueChange={(v) => set("status", v)} className="field" placeholder="Pilih" options={STATUS_OPTIONS} />
              </Field>
              {form.status !== "active" && (
                <Field label="Tanggal Keluar (resmi)">
                  <KNDatePicker data-testid="employee-separation-date-input" value={form.separation_date || ""} onChange={(v) => set("separation_date", v)} placeholder="Tanggal efektif keluar" />
                </Field>
              )}
              <Field label="PT">
                <KNSelect data-testid="employee-entity-select" value={form.entity_id} onValueChange={(v) => set("entity_id", v)} className="field" placeholder="Pilih PT" options={entityOptions} disabled={!!editId} />
                {editId && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="employee-entity-hint">{PETUNJUK_RIWAYAT}</p>}
              </Field>
              <Field label="Shift Default (Absensi)">
                <KNSelect data-testid="employee-shift-select" value={form.shift_id} onValueChange={(v) => set("shift_id", v)} className="field" placeholder="Shift default entitas"
                  options={[{ value: "", label: "— Shift default entitas —" }, ...shifts.map((s) => ({ value: s.id, label: `${s.name} (${s.jam_in}–${s.jam_out})` }))]} />
              </Field>
              <Field label="ID di mesin sidik jari">
                <input data-testid="employee-deviceid-input" value={form.device_user_id} onChange={(e) => set("device_user_id", e.target.value)} className="field tabular-nums" placeholder="mis. 1001 (ID terdaftar di mesin)" />
              </Field>
              <div className="sm:col-span-2">
                <Field label="Tautkan ke Akun Pengguna (opsional)">
                  <KNSelect data-testid="employee-user-select" value={form.user_id} onValueChange={(v) => set("user_id", v)} className="field" placeholder="Pilih akun" searchable options={userOptions} />
                </Field>
              </div>
            </div>
          </Section>

          <Section number={3} title="Pajak & Statutory">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="NPWP" req={!!toggles.npwp_required}>
                <input data-testid="employee-npwp-input" value={form.npwp} onChange={(e) => set("npwp", e.target.value)} className="field" placeholder={petunjuk("00.000.000.0-000.000")} />
              </Field>
              <Field label="Status PTKP">
                <KNSelect data-testid="employee-ptkp-select" value={form.ptkp_status} onValueChange={(v) => set("ptkp_status", v)} className="field" placeholder="PTKP" options={PTKP_OPTIONS} />
              </Field>
            </div>
            {toggles.bpjs_kesehatan !== false && (
              <div className="rounded-lg border border-kn-divider p-3 space-y-2">
                <label className="flex items-center justify-between gap-2">
                  <span className="text-fs-12 font-semibold">BPJS Kesehatan</span>
                  <Switch data-testid="employee-bpjs-kes-switch" checked={!!form.bpjs_kes_enabled} onCheckedChange={(v) => set("bpjs_kes_enabled", v)} />
                </label>
                {form.bpjs_kes_enabled && (
                  <Field label="No. BPJS Kesehatan">
                    <input data-testid="employee-bpjs-kes-input" value={form.bpjs_kes_no} onChange={(e) => set("bpjs_kes_no", e.target.value)} className="field" placeholder={petunjuk("13 digit nomor kartu")} />
                  </Field>
                )}
              </div>
            )}
            {toggles.bpjs_ketenagakerjaan !== false && (
              <div className="rounded-lg border border-kn-divider p-3 space-y-2">
                <label className="flex items-center justify-between gap-2">
                  <span className="text-fs-12 font-semibold">BPJS Ketenagakerjaan (JHT/JP/JKK/JKM)</span>
                  <Switch data-testid="employee-bpjs-tk-switch" checked={!!form.bpjs_tk_enabled} onCheckedChange={(v) => set("bpjs_tk_enabled", v)} />
                </label>
                {form.bpjs_tk_enabled && (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <Field label="No. BPJS Ketenagakerjaan">
                      <input data-testid="employee-bpjs-tk-input" value={form.bpjs_tk_no} onChange={(e) => set("bpjs_tk_no", e.target.value)} className="field" placeholder={petunjuk("11 digit nomor KPJ")} />
                    </Field>
                    <Field label="Kelas Risiko JKK">
                      <KNSelect data-testid="employee-jkk-select" value={form.jkk_risk_class} onValueChange={(v) => set("jkk_risk_class", v)} className="field" placeholder="Kelas" options={JKK_OPTIONS} />
                    </Field>
                  </div>
                )}
              </div>
            )}
          </Section>

          <Section number={4} title="Bank & Komponen Gaji">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Nama Bank">
                <input data-testid="employee-bank-name-input" value={form.bank_name} onChange={(e) => set("bank_name", e.target.value)} className="field" placeholder={petunjuk("mis. BCA")} />
              </Field>
              <Field label="No. Rekening">
                <input data-testid="employee-bank-acc-input" value={form.bank_acc_no} onChange={(e) => set("bank_acc_no", e.target.value)} className="field" placeholder={petunjuk("nomor rekening tanpa spasi")} />
              </Field>
              <Field label="Atas Nama">
                <input data-testid="employee-bank-name-acc-input" value={form.bank_acc_name} onChange={(e) => set("bank_acc_name", e.target.value)} className="field" placeholder={petunjuk("Nama pemilik rekening")} />
              </Field>
              <Field label="Gaji Pokok (Rp)">
                <MoneyInput testId="employee-salary-input" value={form.base_salary} onChange={(v) => set("base_salary", v)} className="field tabular-nums" placeholder="mis. 5.000.000" disabled={!!editId} />
                {editId && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="employee-salary-hint">{PETUNJUK_RIWAYAT}</p>}
              </Field>
            </div>
            {editId ? (
              <div className="space-y-1" data-testid="employee-allowances-readonly">
                <span className="field-label">Tunjangan</span>
                {(form.allowances || []).map((a, i) => (
                  <p key={i} className="flex justify-between gap-2 text-fs-13" data-testid={`allowance-row-${i}`}><span>{a.name || "Tunjangan"}</span><span className="tabular-nums">{a.amount == null ? "—" : formatCurrency(a.amount)}</span></p>
                ))}
                {(form.allowances || []).length === 0 && <p className="text-fs-12 text-kn-text-2">Belum ada tunjangan tambahan.</p>}
                <p className="text-fs-12 text-kn-text-2" data-testid="employee-allowance-hint">{PETUNJUK_RIWAYAT}</p>
              </div>
            ) : (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-fs-12 font-semibold text-kn-text-2">Tunjangan</span>
                <button type="button" data-testid="employee-add-allowance" onClick={addAllowance} className="icon-button text-kn-action" title="Tambah tunjangan"><Plus size={14} /></button>
              </div>
              {(form.allowances || []).map((a, i) => (
                <div key={i} className="grid grid-cols-[1.4fr_1fr_36px] gap-2 items-center" data-testid={`allowance-row-${i}`}>
                  <input data-testid={`allowance-name-${i}`} value={a.name} onChange={(e) => updAllowance(i, "name", e.target.value)} className="field" placeholder="mis. Tunjangan transport" />
                  <MoneyInput testId={`allowance-amount-${i}`} value={a.amount} onChange={(v) => updAllowance(i, "amount", v)} className="field tabular-nums" placeholder="0" />
                  <button type="button" data-testid={`allowance-del-${i}`} onClick={() => delAllowance(i)} className="icon-button text-kn-danger-text hover:text-kn-danger-text"><Trash2 size={13} /></button>
                </div>
              ))}
              {(form.allowances || []).length === 0 && <p className="text-fs-12 text-kn-text-2">Belum ada tunjangan tambahan.</p>}
            </div>
            )}
          </Section>
        </div>
    </FormModal>
  );
}
