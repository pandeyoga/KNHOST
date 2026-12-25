/**
 * EntityWizard (FASE E-3) — tambah badan usaha dalam 4 langkah yang bisa dimundurkan.
 *
 * Kenapa wizard, bukan satu formulir panjang: membuka badan usaha baru menyangkut
 * empat keputusan yang berbeda sifatnya (identitas legal · pajak & keuangan ·
 * penomoran dokumen · akses). Dicampur jadi satu layar, orang mengisi NPWP di
 * badan usaha non-PKP atau salah kode dokumen — dan kode dokumen TIDAK BISA
 * diubah setelah dokumen pertama terbit. Karena itu langkah 3 menampilkan
 * pratinjau nomor langsung dan peringatan bahwa kode akan terkunci.
 *
 * KP-T1 (KP-01, KP-23) — isian yang tidak dibaca mesin dibuang ("Skema penomoran", "Penanggung insentif sales", nama
 * templat bagan akun). Mata uang dan tahun buku dipilih dari kunci Pusat Pengaturan (`finance.base_currency`,
 * `finance.fiscal_year_end_month`) berbawaan nilai grup; server menulisnya ke lapisan PT hanya bila berbeda. NPWP
 * diperiksa di tempat dengan pola yang sama dengan server; sakelar PT induk + persen kepemilikan (K-10).
 * KP-T2 (KP-10, KP-24) — sesudah simpan wizard TIDAK menutup: langkah ke-5 **Lengkapi PT** (`WizardCompletionStep`). `onCreated`
 * = PT tersimpan (daftar dimuat ulang), `onDone` = **Selesai** (tutup + buka detail); langkah 1–4 terkunci (cegah simpan ganda).
 */
import { useEffect, useMemo, useState } from "react";
import { WizardCompletionStep } from "./EntityCompletionSteps";
import LocationFields from "../../../components/LocationFields";
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
import { Building2, ArrowLeft, ArrowRight, Save, AlertTriangle, Check } from "lucide-react";

import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import DecimalInput from "../../../components/DecimalInput";
import { BULAN_ID, createEntity, entityTypes, errText, fiscalYearText, NPWP_MESSAGE, npwpValid,
  profileSettingItems } from "./entityApi";
import { PREVIEW_KINDS, useDocNumberPreview } from "./docNumberPreview";
import { formatDecimal } from "../../../utils/formatters";   // KP-T5 — contoh nomor dari server

const STEPS = [
  { key: 1, label: "Identitas" },
  { key: 2, label: "Pajak & Keuangan" },
  { key: 3, label: "Penomoran & Dokumen" },
  { key: 4, label: "Ringkasan & Kesiapan" },
  { key: 5, label: "Lengkapi PT" },   // KP-T2 — sesudah PT tersimpan
];
const LAST_STEP = STEPS.length;

const PERSONAL_TYPES = ["Perorangan", "UD"];

const EMPTY = {
  type: "PT",
  legal_name: "",
  short_name: "",
  owner_name: "",
  business_label: "",
  address: "",
  city: "",
  phone: "",
  email: "",
  logo_url: "",
  npwp: "",
  default_tax_mode: "ppn",
  base_currency: "",          // KP-T1 — diisi nilai grup dari Pusat Pengaturan saat wizard dibuka
  fiscal_year_end_month: "",
  is_group: false,
  ownership_pct: "100",
  doc_prefix: "",
};
const OWNERSHIP_MESSAGE = "Persen kepemilikan harus lebih dari 0 dan paling banyak 100.";

function slugPrefix(shortName) {
  return (shortName || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 6);
}

function Field({ label, hint, children, testId }) {
  return (
    <div className="grid gap-1" data-testid={testId}>
      <label className="form-label">{label}</label>
      {children}
      {hint && <p className="text-fs-13 text-kn-neutral">{hint}</p>}
    </div>
  );
}

export default function EntityWizard({ entities = [], onClose, onCreated, onDone, canManage = false }) {
  const [step, setStep] = useState(1);
  const [form, setForm] = useState(EMPTY);
  const [types, setTypes] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // KP-T1 — entri registry dua kunci profil PT; null = tidak bisa dibaca (pemilih disembunyikan, PT mengikuti grup).
  const [profile, setProfile] = useState(undefined);
  const [created, setCreated] = useState(null);   // KP-T2 — PT yang sudah tersimpan (langkah 5)

  useEffect(() => {
    entityTypes().then(setTypes).catch(() => setTypes([]));
    profileSettingItems().then((p) => {
      setProfile(p);
      setForm((f) => ({
        ...f,
        base_currency: f.base_currency || String(p.currency?.value ?? ""),
        fiscal_year_end_month: f.fiscal_year_end_month || String(p.fiscalYear?.value ?? ""),
      }));
    }).catch(() => setProfile(null));   // tanpa akses baca pengaturan: tampil keterangan "mengikuti grup"
  }, []);

  // Mata uang & tahun buku diisi otomatis dari pengaturan grup, jadi tidak dihitung sebagai isian pengguna.
  const berubah = Object.keys(form).some((k) => !["base_currency", "fiscal_year_end_month"].includes(k)
    && String(form[k] ?? "") !== String(EMPTY[k] ?? ""));
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const isPersonal = PERSONAL_TYPES.includes(form.type);
  const isPkp = form.default_tax_mode === "ppn";
  const typeMeta = useMemo(
    () => types.find((t) => t.value === form.type),
    [types, form.type]
  );

  const effectiveLegalName = isPersonal
    ? [form.owner_name.trim(), form.business_label.trim() ? `(${form.business_label.trim()})` : ""]
      .filter(Boolean).join(" ")
    : form.legal_name.trim();
  const effectivePrefix = (form.doc_prefix || slugPrefix(form.short_name)).toUpperCase();
  const contohNomor = useDocNumberPreview(step, effectivePrefix);   // KP-T5 — langkah 3–4

  const prefixTaken = entities.some(
    (e) => (e.doc_prefix || "").toUpperCase() === effectivePrefix && effectivePrefix
  );
  const shortTaken = entities.some(
    (e) => (e.short_name || "").toLowerCase() === form.short_name.trim().toLowerCase()
      && form.short_name.trim()
  );

  const stepErrors = useMemo(() => {
    const errs = [];
    if (step === 1) {
      if (isPersonal && !form.owner_name.trim()) {
        errs.push("Nama pemilik wajib — usaha perorangan tidak punya badan hukum "
          + "terpisah, jadi nama legalnya adalah nama orangnya.");
      }
      if (!isPersonal && !form.legal_name.trim()) errs.push("Nama legal wajib diisi.");
      if (!form.short_name.trim()) errs.push("Nama singkat wajib diisi.");
      if (shortTaken) errs.push(`Nama singkat “${form.short_name}” sudah dipakai PT lain.`);
    }
    if (step === 2 && isPkp && !form.npwp.trim()) {
      errs.push("PT yang PKP wajib mengisi NPWP karena akan menerbitkan faktur pajak. "
        + "Kalau belum PKP, pilih “Non-PKP”.");
    }
    if (step === 2 && form.npwp.trim() && !npwpValid(form.npwp)) errs.push(NPWP_MESSAGE);
    if (step === 2 && !form.is_group) {
      const pct = Number(form.ownership_pct);
      if (String(form.ownership_pct).trim() === "" || !Number.isFinite(pct) || pct <= 0 || pct > 100) {
        errs.push(OWNERSHIP_MESSAGE);
      }
    }
    if (step === 3) {
      if (!effectivePrefix) errs.push("Kode dokumen wajib diisi.");
      if (effectivePrefix && !/^[A-Z0-9]{2,10}$/.test(effectivePrefix)) {
        errs.push("Kode dokumen hanya boleh huruf/angka, 2–10 karakter.");
      }
      if (prefixTaken) errs.push(`Kode dokumen “${effectivePrefix}” sudah dipakai PT lain.`);
    }
    return errs;
  }, [step, form, isPersonal, isPkp, effectivePrefix, prefixTaken, shortTaken]);

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const { base_currency: cur, fiscal_year_end_month: fy, ownership_pct: pct, ...rest } = form;
      const body = { ...rest, doc_prefix: effectivePrefix, ownership_pct: form.is_group ? 100 : Number(pct) };
      if (profile && cur) body.base_currency = cur;
      if (profile && fy) body.fiscal_year_end_month = Number(fy);
      if (isPersonal) body.legal_name = "";   // server yang menyusun dari nama pemilik
      const saved = await createEntity(body);
      setCreated(saved);            // KP-T2 — wizard tidak menutup: pindah ke langkah 5 "Lengkapi PT"
      setStep(LAST_STEP);
      onCreated?.(saved);
    } catch (e) {
      setError(errText(e, "Gagal membuat PT."));
    } finally {
      setBusy(false);
    }
  };

  const finish = () => (onDone ? onDone(created) : onClose?.());   // KP-T2 — sesudah tersimpan: tutup = Selesai
  const close = () => (created ? finish() : onClose?.());

  return (
    // G7-L6 — jendela form baku: layar penuh di HP, Esc menutup, isian yang belum disimpan ditanya dulu.
    <FormModal open onClose={close} testId="entity-wizard" size="lg" icon={Building2} busy={busy} dirty={!created && berubah}
      title="Tambah PT" subtitle={`Langkah ${step} dari ${LAST_STEP} · ${STEPS[step - 1].label}`}
      footer={({ tutup }) => (created ? (
        <div className="kn-modal-actions">
          <Button jenis="utama" icon={Check} testId="entity-wizard-done" onClick={finish}>Selesai</Button>
        </div>
      ) : (
        <div className="kn-modal-actions">
          <Button testId="entity-wizard-cancel" onClick={tutup} disabled={busy}>Batal</Button>
          <Button icon={ArrowLeft} testId="entity-wizard-back" disabled={step === 1} onClick={() => setStep((s) => Math.max(1, s - 1))}>Kembali</Button>
          {step < 4 ? (
            <Button jenis="utama" icon={ArrowRight} testId="entity-wizard-next" disabled={stepErrors.length > 0}
              onClick={() => setStep((s) => Math.min(4, s + 1))}>Lanjut</Button>
          ) : (
            <Button jenis="utama" icon={Save} sibuk={busy} testId="entity-wizard-submit" disabled={stepErrors.length > 0}
              onClick={submit}>Simpan PT</Button>
          )}
        </div>
      ))}>
        {/* Progres: jelas di mana kita, dan bisa mundur ke langkah yang sudah dilewati */}
        <div className="mb-3 flex flex-wrap gap-1.5" data-testid="entity-wizard-steps">
          {STEPS.map((s) => (
            <button key={s.key} type="button" data-testid={`entity-wizard-step-${s.key}`} aria-current={s.key === step ? "step" : undefined}
              disabled={created ? s.key !== LAST_STEP : s.key > step} onClick={() => setStep(s.key)}
              className={`min-h-[36px] rounded-md border px-3 text-fs-13 font-semibold disabled:opacity-45 ${s.key === step
                ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-field-border bg-white text-kn-text-2"}`}>
              {s.key}. {s.label}
            </button>
          ))}
        </div>

        <div className="grid gap-3">
          {step === 1 && (
            <div className="grid gap-2.5" data-testid="entity-wizard-panel-1">
              <Field label="Jenis badan hukum" testId="entity-wizard-type"
                     hint={typeMeta?.description || "Status PKP diatur di langkah berikutnya."}>
                <KNSelect
                  className="field"
                  data-testid="entity-wizard-type-select"
                  value={form.type}
                  onValueChange={(v) => set({ type: v })}
                  options={(types.length ? types : [{ value: "PT", label: "PT" }])
                    .map((t) => ({ value: t.value, label: t.label }))}
                  placeholder="Pilih jenis…"
                />
              </Field>

              {isPersonal ? (
                <>
                  <Field label="Nama pemilik (wajib)" testId="entity-wizard-owner"
                         hint="Nama legal usaha perorangan adalah nama pemiliknya.">
                    <input className="field" data-testid="entity-wizard-owner-input"
                           placeholder="mis. Sutrisno"
                           value={form.owner_name}
                           onChange={(e) => set({ owner_name: e.target.value })} />
                  </Field>
                  <Field label="Label usaha / nama dagang" testId="entity-wizard-business-label">
                    <input className="field" data-testid="entity-wizard-business-label-input"
                           placeholder="mis. Toko Kain Berkah"
                           value={form.business_label}
                           onChange={(e) => set({ business_label: e.target.value })} />
                  </Field>
                  <p className="rounded-md bg-kn-action-soft px-2.5 py-1.5 text-fs-13 text-kn-action"
                     data-testid="entity-wizard-legal-preview">
                    Nama legal yang akan tersimpan: <b>{effectiveLegalName || "—"}</b>
                  </p>
                </>
              ) : (
                <Field label="Nama legal (sesuai dokumen resmi)" testId="entity-wizard-legal">
                  <input className="field" data-testid="entity-wizard-legal-input"
                         placeholder="mis. PT Kain Suka Cita"
                         value={form.legal_name}
                         onChange={(e) => set({ legal_name: e.target.value })} />
                </Field>
              )}

              <Field label="Nama singkat (dipakai di layar)" testId="entity-wizard-short">
                <input className="field" data-testid="entity-wizard-short-input"
                       placeholder="mis. KSC"
                       value={form.short_name}
                       onChange={(e) => set({ short_name: e.target.value })} />
              </Field>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <LocationFields testId="entity-wizard-loc" compact required={false} value={pickLoc(form)} onChange={(patch) => set(patch)} />
                <Field label="Telepon" testId="entity-wizard-phone">
                  <input className="field" data-testid="entity-wizard-phone-input"
                         value={form.phone} onChange={(e) => set({ phone: e.target.value })} />
                </Field>
              </div>
              <Field label="Alamat" testId="entity-wizard-address">
                <input className="field" data-testid="entity-wizard-address-input"
                       value={form.address} onChange={(e) => set({ address: e.target.value })} />
              </Field>
              <Field label="URL logo (opsional)" testId="entity-wizard-logo"
                     hint="Dipakai di kop dokumen cetak. Bisa diatur belakangan.">
                <input className="field" data-testid="entity-wizard-logo-input"
                       value={form.logo_url} onChange={(e) => set({ logo_url: e.target.value })} />
              </Field>
            </div>
          )}

          {step === 2 && (
            <div className="grid gap-2.5" data-testid="entity-wizard-panel-2">
              <Field label="Status pajak" testId="entity-wizard-tax-mode">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {[
                    { v: "ppn", t: "PKP (memungut PPN)",
                      d: "Menerbitkan faktur pajak. NPWP wajib. PPN mengikuti tarif di Pusat Pengaturan." },
                    { v: "non_ppn", t: "Non-PKP (tanpa PPN)",
                      d: "Tidak memungut PPN. Harga jual biasanya lebih bersaing untuk pelanggan kecil." },
                  ].map((o) => (
                    <button
                      key={o.v}
                      type="button"
                      data-testid={`entity-wizard-tax-${o.v}`}
                      onClick={() => set({ default_tax_mode: o.v })}
                      className={`rounded-md border p-2.5 text-left transition-colors ${
                        form.default_tax_mode === o.v
                          ? "border-kn-action bg-kn-action-soft"
                          : "border-kn-field-border bg-white hover:border-kn-action"
                      }`}
                    >
                      <p className="text-fs-13 font-bold text-kn-text">{o.t}</p>
                      <p className="text-fs-13 text-kn-text-2">{o.d}</p>
                    </button>
                  ))}
                </div>
              </Field>
              <Field label={`NPWP ${isPkp ? "(wajib untuk PKP)" : "(opsional)"}`}
                     testId="entity-wizard-npwp">
                <input className="field" data-testid="entity-wizard-npwp-input"
                       placeholder="00.000.000.0-000.000"
                       value={form.npwp} onChange={(e) => set({ npwp: e.target.value })} />
              </Field>
              {profile ? (
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <Field label="Mata uang pembukuan" testId="entity-wizard-currency">
                    <KNSelect
                      className="field"
                      data-testid="entity-wizard-currency-select"
                      value={form.base_currency}
                      onValueChange={(v) => set({ base_currency: v })}
                      options={(profile.currency?.options || []).map((o) => ({ value: String(o.value), label: o.label }))}
                    />
                  </Field>
                  <Field label="Tahun buku berakhir pada bulan" testId="entity-wizard-fiscal"
                         hint="Menentukan batas tahun buku pada laporan dan tutup buku tahunan.">
                    <KNSelect
                      className="field"
                      data-testid="entity-wizard-fiscal-select"
                      value={form.fiscal_year_end_month}
                      onValueChange={(v) => set({ fiscal_year_end_month: v })}
                      options={BULAN_ID.map((b, i) => ({ value: String(i + 1), label: b }))}
                    />
                  </Field>
                </div>
              ) : profile === null ? (
                <p className="text-fs-13 text-kn-text-2" data-testid="entity-wizard-profile-readonly">
                  Mata uang pembukuan dan tahun buku mengikuti pengaturan grup. Pemegang akses pengaturan keuangan
                  bisa mengubahnya khusus untuk PT ini dari detail PT.
                </p>
              ) : null}
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <Field label="PT induk (konsolidasi)" testId="entity-wizard-group"
                       hint="PT induk tidak ikut dijumlahkan sebagai baris di laporan konsolidasi dan tidak muncul di pilihan PT pada tutup buku.">
                  <label className="flex items-center gap-2 text-fs-13 text-kn-text">
                    <input type="checkbox" data-testid="entity-wizard-group-input" checked={form.is_group}
                           onChange={(e) => set({ is_group: e.target.checked })} />
                    Ini PT induk grup
                  </label>
                </Field>
                <Field label="Persen kepemilikan (%)" testId="entity-wizard-ownership"
                       hint="Dipakai Konsolidasi Grup: bagian non-pengendali = laba dan ekuitas PT ini × (100 % − persen ini).">
                  <DecimalInput className="field" min="0.01" max="100"
                         data-testid="entity-wizard-ownership-input" disabled={form.is_group}
                         value={form.ownership_pct} onChange={(v) => set({ ownership_pct: v })} />
                </Field>
              </div>
              <p className="text-fs-13 text-kn-text-2" data-testid="entity-wizard-coa-note">
                Bagan akun dipakai bersama semua PT — kode akun sama, bukunya terpisah.
              </p>
            </div>
          )}

          {step === 3 && (
            <div className="grid gap-2.5" data-testid="entity-wizard-panel-3">
              <Field label="Kode dokumen" testId="entity-wizard-prefix"
                     hint="Dipakai sebagai awalan nomor dokumen yang bernomor per PT, mis. pesanan, faktur pajak, kwitansi.">
                <input className="field font-mono" data-testid="entity-wizard-prefix-input"
                       placeholder={slugPrefix(form.short_name) || "KSC"}
                       value={form.doc_prefix}
                       onChange={(e) => set({ doc_prefix: e.target.value.toUpperCase() })} />
              </Field>
              <div className="rounded-md border border-kn-action bg-kn-action-soft p-2.5"
                   data-testid="entity-wizard-number-preview">
                <p className="form-label mb-1">Pratinjau nomor dokumen</p>
                <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                  {PREVIEW_KINDS.map(([kind, l, n]) => (
                    <p key={kind} className="text-fs-13 text-kn-text">
                      {l}: <b className="font-mono" data-testid={`entity-wizard-number-${kind}`}>{contohNomor(kind, n)}</b>
                    </p>
                  ))}
                </div>
              </div>
              <div className="flex items-start gap-1.5 rounded-md border border-kn-warning-text bg-kn-warning-soft p-2.5">
                <AlertTriangle size={13} className="mt-0.5 shrink-0 text-kn-warning-text" />
                <p className="text-fs-13 text-kn-text">
                  <b>Kode ini terkunci</b> begitu PT menerbitkan dokumen pertamanya, supaya nomor dokumen lama dan
                  baru tetap satu deret. Pastikan sekarang.
                </p>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="grid gap-2.5" data-testid="entity-wizard-panel-4">
              <div className="rounded-md border border-kn-divider bg-kn-neutral-soft p-3"
                   data-testid="entity-wizard-summary">
                <p className="form-label mb-1.5">Ringkasan sebelum disimpan</p>
                {[
                  ["Jenis", form.type],
                  ["Nama legal", effectiveLegalName || "—"],
                  ["Nama singkat", form.short_name || "—"],
                  ["Kota", form.city || "—"],
                  ["Status pajak", isPkp ? "PKP (memungut PPN)" : "Non-PKP"],
                  ["NPWP", form.npwp || "—"],
                  ["Mata uang pembukuan", profile ? (profile.currency?.options || []).find(
                    (o) => String(o.value) === form.base_currency)?.label || form.base_currency : "Mengikuti pengaturan grup"],
                  ["Tahun buku", profile && form.fiscal_year_end_month
                    ? fiscalYearText(form.fiscal_year_end_month) : "Mengikuti pengaturan grup"],
                  ["PT induk (konsolidasi)", form.is_group ? "Ya" : "Tidak"],
                  ["Persen kepemilikan", form.is_group ? "—" : `${formatDecimal(form.ownership_pct)} %`],
                  ["Kode dokumen", effectivePrefix],
                  ["Contoh nomor", contohNomor("so", "SO-00001")],
                ].map(([k, v]) => (
                  <p key={k} className="flex justify-between gap-2 border-b border-kn-divider py-1 text-fs-13 last:border-0">
                    <span className="text-kn-text-2">{k}</span>
                    <b className="text-right text-kn-text">{v}</b>
                  </p>
                ))}
              </div>
              <div className="rounded-md border border-kn-action bg-kn-action-soft p-2.5">
                <p className="text-fs-13 font-bold text-kn-text">Setelah disimpan</p>
                <p className="text-fs-13 text-kn-text-2">
                  PT langsung siap dipakai: bagan akun tersedia dan penomoran aktif. Langkah berikutnya, <b>Lengkapi PT</b>,
                  menampilkan yang masih perlu diisi beserta tombol ke layarnya.
                </p>
              </div>
            </div>
          )}

          {step === LAST_STEP && created && <WizardCompletionStep created={created} canManage={canManage} />}

          {stepErrors.length > 0 && (
            <ul className="space-y-1 rounded-md border border-kn-danger-text bg-kn-danger-soft p-2.5"
                data-testid="entity-wizard-step-errors">
              {stepErrors.map((e, i) => (
                <li key={i} className="text-fs-13 text-kn-danger-text">• {e}</li>
              ))}
            </ul>
          )}
          <ErrorNotice message={error} testId="entity-wizard-error" />
        </div>
    </FormModal>
  );
}
