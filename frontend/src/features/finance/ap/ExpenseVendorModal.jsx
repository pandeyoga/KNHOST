/**
 * ExpenseVendorModal (G4-C VB-1) — pop-up baku tambah/ubah VENDOR NON-PRODUK (pemasok biaya: ATK, sewa, listrik, jasa).
 * Vendor selalu dipakai semua PT (server memaksa `entity_id="all"`); tagihannya per PT. Isian: identitas, jenis jasa,
 * akun beban bawaan baris tagihan (`GET /expense-vendors/meta`), termin, rekening, catatan.
 * Simpan: `POST /expense-vendors` atau `PATCH /expense-vendors/{id}` (izin `vendor_biaya.create|update`); ubah mengirim hanya
 * isian yang berubah beserta nilai yang dilihat (`useSimpanUsang`).
 */
import { useState } from "react";
import { Receipt } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { PILIHAN_PKP } from "../../purchasing/statusPkp";
import useSimpanUsang from "../../../hooks/useSimpanUsang";
import apiErrorText from "../../../utils/apiError";
import { BELUM_BERUBAH } from "../../../utils/simpanUsang";
import { useSaatBuka } from "../../../hooks/useSaatBuka";
import { SupplierBankFields } from "../../purchasing/SupplierBankFields";

const KOSONG = { name: "", npwp: "", status_pkp: "", pic_name: "", phone: "", email: "", address: "", city: "", goods_type: "",
  payment_term_code: "", default_expense_account_code: "", bank: {}, notes: "" };

const isiDari = (v) => ({ ...KOSONG, ...Object.fromEntries(Object.keys(KOSONG).map((k) => [k, v[k] ?? KOSONG[k]])) });

function Field({ label, children }) {
  return (
    <label className="block text-fs-12">
      <span className="mb-1 block font-semibold text-kn-text-2">{label}</span>
      {children}
    </label>
  );
}

export default function ExpenseVendorModal({ open, vendor = null, onClose, onSaved }) {
  const [form, setForm] = useState(KOSONG);
  const [akun, setAkun] = useState([]);
  const [termin, setTermin] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [pilihanErr, setPilihanErr] = useState("");

  useSaatBuka(open && (vendor?.id || "baru"), () => {
    setErr("");
    setForm(vendor ? isiDari(vendor) : KOSONG);
    setPilihanErr("");
    // Pilihan akun & termin gagal dimuat → disebut di pop-up (bukan daftar kosong palsu); vendor tetap bisa disimpan.
    Promise.allSettled([axios.get(`${API}/expense-vendors/meta`), axios.get(`${API}/payment-terms`)]).then(([m, t]) => {
      if (m.status === "fulfilled") setAkun(Array.isArray(m.value.data?.akun_beban) ? m.value.data.akun_beban : []);
      if (t.status === "fulfilled") setTermin(Array.isArray(t.value.data) ? t.value.data.filter((x) => x.active !== false) : []);
      const gagal = [m, t].filter((x) => x.status === "rejected");
      if (gagal.length) setPilihanErr(apiErrorText(gagal[0].reason, "Pilihan akun/termin belum bisa dimuat."));
    });
  });

  const usang = useSimpanUsang(vendor, { isiDari, kunci: open && (vendor?.id || "baru"), terapkan: (p) => setForm((f) => ({ ...f, ...p })) });
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));

  async function simpan() {
    if (!form.name.trim()) { setErr("Nama pemasok wajib diisi."); return; }
    const { isi, dilihat, ada } = usang.susun(form);
    if (vendor && !ada) { setErr(BELUM_BERUBAH); return; }
    setBusy(true); setErr(""); usang.lupakan();
    try {
      const r = vendor
        ? await axios.patch(`${API}/expense-vendors/${vendor.id}`, { ...isi, dilihat })
        : await axios.post(`${API}/expense-vendors`, form);
      onSaved?.(r.data, vendor ? "Pemasok diperbarui." : `Pemasok ${r.data?.code || ""} ditambahkan.`);
    } catch (e) {
      if (!usang.tangkap(e)) setErr(apiErrorText(e, "Pemasok belum bisa disimpan."));
    } finally { setBusy(false); }
  }

  return (
    <FormModal open={open} onClose={onClose} title={vendor ? `Ubah pemasok ${vendor.code || ""}` : "Tambah pemasok non-produk"}
      subtitle="Dipakai semua PT; tagihannya per PT." icon={Receipt} testId="expense-vendor-form"
      onSubmit={simpan} submitLabel={vendor ? "Simpan perubahan" : "Simpan pemasok"} busy={busy} error={err}
      usang={usang} submitTestId="expense-vendor-save">
      {pilihanErr && <p className="mb-2 text-fs-12 text-kn-warning-text" data-testid="expense-vendor-pilihan-error">{pilihanErr}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nama pemasok *">
          <input className="field" data-testid="expense-vendor-name" value={form.name} onChange={set("name")}
            placeholder="mis. Toko ATK Sentosa" />
        </Field>
        <Field label="Jenis jasa">
          <input className="field" data-testid="expense-vendor-jenis" value={form.goods_type} onChange={set("goods_type")}
            placeholder="ATK / sewa / listrik / kurir" />
        </Field>
        <Field label="NPWP">
          <input className="field" data-testid="expense-vendor-npwp" value={form.npwp} onChange={set("npwp")} />
        </Field>
        <Field label="Status PKP">
          <KNSelect data-testid="expense-vendor-pkp" value={form.status_pkp || ""} className="field" options={PILIHAN_PKP}
            onValueChange={(v) => setForm((f) => ({ ...f, status_pkp: v || "" }))} />
        </Field>
        <Field label="Akun beban bawaan">
          <KNSelect data-testid="expense-vendor-akun" value={form.default_expense_account_code} className="field"
            onValueChange={(v) => setForm((f) => ({ ...f, default_expense_account_code: v || "" }))} placeholder="Pilih akun beban"
            options={[{ value: "", label: "— Pilih saat membuat tagihan —" },
              ...akun.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} />
        </Field>
        <Field label="Termin pembayaran">
          <KNSelect data-testid="expense-vendor-termin" value={form.payment_term_code} className="field"
            onValueChange={(v) => setForm((f) => ({ ...f, payment_term_code: v || "" }))} placeholder="Pilih termin"
            options={[{ value: "", label: "— Tidak ditentukan —" }, ...termin.map((t) => ({ value: t.code, label: t.name }))]} />
        </Field>
        <Field label="Nama kontak (PIC)">
          <input className="field" data-testid="expense-vendor-pic" value={form.pic_name} onChange={set("pic_name")} />
        </Field>
        <Field label="Telepon">
          <input className="field" data-testid="expense-vendor-phone" value={form.phone} onChange={set("phone")} />
        </Field>
        <Field label="Email">
          <input className="field" data-testid="expense-vendor-email" value={form.email} onChange={set("email")} />
        </Field>
        <Field label="Kota">
          <input className="field" data-testid="expense-vendor-city" value={form.city} onChange={set("city")} />
        </Field>
        <Field label="Alamat">
          <input className="field" data-testid="expense-vendor-address" value={form.address} onChange={set("address")} />
        </Field>
      </div>
      <div className="mt-3">
        <SupplierBankFields value={form.bank} isImport={false} onChange={(bank) => setForm((f) => ({ ...f, bank }))} />
      </div>
      <div className="mt-3">
        <Field label="Catatan">
          <textarea className="field" data-testid="expense-vendor-notes" value={form.notes} onChange={set("notes")} />
        </Field>
      </div>
    </FormModal>
  );
}
