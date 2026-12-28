/**
 * SupplierFormModal — formulir pemasok (buat & ubah).
 *
 * KODE (spec kode produk baru §5.1) — isian **Kode singkat** (3 huruf/angka, mis. ABC) = segmen pemasok di kode produk
 * `KF-WV26000001-L-ABC`; usulan otomatis dari nama, admin yang menetapkan. Sesudah dipakai satu kode artikel kodenya
 * terkunci: isian non-aktif beserta alasan (`kode_singkat_kunci` dari daftar berhalaman; server menolak 409).
 *
 * KODE P-10 — baris pemasok GRUP (cermin badan usaha grup, satu salinan per PT tuan rumah) hanya bisa diubah KODE
 * SINGKAT-nya (izin `supplier.update`): satu kode bersama untuk semua salinan PT mitra itu — server mengisi semua
 * salinannya. Identitas lain (nama, NPWP, alamat, status) tetap dari Pengaturan › Perusahaan (PT) › Profil PT.
 */
import { useCallback, useState } from "react";
import { Lock } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import apiErrorText from "../../utils/apiError";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import useIntentKey from "../../hooks/useIntentKey";
import FormModal from "../../components/FormModal";
import { isGroupEntityPartner } from "../../components/GroupEntityBadge";
import KNSelect from "../../components/KNSelect";
import LocationFields, { locationIncomplete } from "../../components/LocationFields";
import { ReturnPolicyEditor } from "../../components/ReturnPolicyEditor";
import { alasanKunci, usulKodeSingkat } from "../catalog/kodeProduk";
import PemasokSama from "./PemasokSama";
import { SupplierBankFields } from "./SupplierBankFields";
import SupplierLabelPatternEditor, { DEFAULT_LABEL_PATTERN } from "./SupplierLabelPatternEditor";
import { Isian } from "./daftarBagian";

const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
const DEFAULT_RETURN_POLICY = {
  window_days: 30, refund_modes: ["ap_credit"], returnable_to_supplier: true,
  rma_required: false, restocking_fee_pct: 0, condition_requirements: "",
  custom_fields: {}, notes: "",
};
const EMPTY_FORM = {
  name: "", npwp: "", status_pkp: "", pic_name: "", phone: "", email: "",
  address: "", city: "", country_code: "", province: "", province_code: "", city_code: "", district: "", district_code: "", postal_code: "",
  goods_type: "", payment_term_code: "", lead_time_days: "",
  entity_id: "", notes: "", kode_singkat: "",
  origin_type: "local", country: "", return_policy: { ...DEFAULT_RETURN_POLICY },
  bank: {},
  label_pattern: { ...DEFAULT_LABEL_PATTERN },
};
const isiDari = (s) => ({
  name: s.name || "", npwp: s.npwp || "", status_pkp: s.status_pkp || "", pic_name: s.pic_name || "", phone: s.phone || "",
  email: s.email || "", address: s.address || "", ...pickLoc(s),
  goods_type: s.goods_type || "", payment_term_code: s.payment_term_code || "",
  lead_time_days: s.lead_time_days != null ? String(s.lead_time_days) : "",
  entity_id: s.entity_id || "", notes: s.notes || "", kode_singkat: s.kode_singkat || "",
  origin_type: s.origin_type || "local", country: s.country || "",
  return_policy: { ...DEFAULT_RETURN_POLICY, ...(s.return_policy || {}) },
  bank: { ...(s.bank || {}) },
  label_pattern: { ...DEFAULT_LABEL_PATTERN, ...(s.label_pattern || {}) },
});

const rapiKode = (v) => String(v || "").trim().toUpperCase();
const badan = (f) => ({ ...f, kode_singkat: rapiKode(f.kode_singkat), lead_time_days: parseInt(f.lead_time_days, 10) || 0 });

/** Bagian yang jarang diisi: terlipat sampai dibuka. */
const Lipat = ({ judul, testId, children }) => (
  <details className="border-t border-kn-row pt-2" data-testid={testId}>
    <summary className="cursor-pointer py-1 text-fs-14 font-semibold">{judul}</summary>
    <div className="pt-2">{children}</div>
  </details>
);

/** `target` = baris yang diubah; null = pemasok baru. `onSaved(pesan)` sesudah tersimpan. */
export default function SupplierFormModal({ open, target = null, selectedEntity, entities = [], terms = [], onClose, onSaved }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const niat = useIntentKey("pemasok");   // tekan lagi sesudah jaringan putus = pemasok yang sama
  const [tried, setTried] = useState(false);   // G0-08 — galat blok alamat tampil setelah Simpan ditekan
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const editId = target?.id || null;
  const grupEdit = target && isGroupEntityPartner(target) ? target : null;   // KODE P-10
  const [sama, setSama] = useState(null);   // VP-2 — pemasok PT lain yang perusahaannya sama (pemasok baru saja)
  const pilihSama = useCallback((k) => { setSama(k); setForm((f) => ({ ...f, kode_singkat: k ? k.kode_singkat : "" })); }, []);
  const kunciKode = target ? alasanKunci(target.kode_singkat_kunci) : sama ? `Mengikuti ${sama.name} di ${sama.pt}.` : "";    // "" = boleh diubah

  // P1-C — hanya isian yang diubah yang dikirim; isian yang sudah diganti orang lain sejak form dibuka ditolak server.
  const usang = useSimpanUsang(target, { isiDari, badan, kunci: open && (editId || "baru"), terapkan: (p) => setForm((f) => ({ ...f, ...p })) });

  useSaatBuka(open && (editId || "baru"), () => {
    setTried(false); setError(""); setSama(null);
    setForm(target ? isiDari(target) : { ...EMPTY_FORM, entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : "" });
  });

  async function simpanKodeGrup() {
    // KODE P-10 — baris pemasok grup: hanya kode singkat yang dikirim; server mengisi semua salinan PT mitra itu.
    if (kunciKode) { setError(kunciKode); return; }
    const kodeSingkat = rapiKode(form.kode_singkat);
    if (kodeSingkat && !/^[A-Z0-9]{3}$/.test(kodeSingkat)) {
      setError("Kode singkat pemasok harus tepat 3 huruf/angka (contoh: ABC).");
      return;
    }
    try {
      // Selalu dikirim walau sama dengan yang tampil: salinan di PT lain bisa belum berkode.
      await axios.patch(`${API}/suppliers/${editId}`, { data: { kode_singkat: kodeSingkat }, dilihat: usang.susun(form).dilihat });
      onSaved?.(`Kode singkat ${grupEdit.name} disimpan dan berlaku untuk semua salinannya.`);
    } catch (e) {
      if (!usang.tangkap(e)) setError(apiErrorText(e, "Kode singkat tidak bisa disimpan."));
    }
  }

  async function handleSubmit() {
    setTried(true); setError(""); usang.lupakan(); setBusy(true);
    try { await (grupEdit ? simpanKodeGrup() : simpanPemasok()); } finally { setBusy(false); }
  }

  async function simpanPemasok() {
    if (!form.name.trim()) { setError("Isi dulu nama pemasoknya."); return; }
    const locErr = locationIncomplete(pickLoc(form));
    if (locErr) { setError(`Alamat: ${locErr}`); return; }
    const kodeSingkat = rapiKode(form.kode_singkat);
    if (!kunciKode && kodeSingkat && !/^[A-Z0-9]{3}$/.test(kodeSingkat)) {
      setError("Kode singkat pemasok harus tepat 3 huruf/angka (contoh: ABC).");
      return;
    }
    try {
      if (editId) {
        const { isi, dilihat, ada } = usang.susun(form);
        if (!ada) { setError(BELUM_BERUBAH); return; }
        if (kunciKode) delete isi.kode_singkat;   // KODE — kode terkunci tidak dikirim
        await axios.patch(`${API}/suppliers/${editId}`, { data: isi, dilihat });
        onSaved?.(`Data ${form.name} disimpan.`);
      } else {
        const isi = { ...badan(form), ...(sama ? { sama_dengan: sama.id, kode_singkat: "" } : {}) };
        const res = await niat.send(isi, (kunci) => axios.post(`${API}/suppliers`, isi, { headers: { "Idempotency-Key": kunci } }));
        onSaved?.(`${res.data.name} (${res.data.code}) ditambahkan.`);
      }
    } catch (e) {
      if (!usang.tangkap(e)) setError(apiErrorText(e, "Data pemasok tidak bisa disimpan."));
    }
  }

  const kodeSingkatField = (
    <Isian label="Kode singkat">
      <input data-testid="supplier-kode-singkat-input" value={form.kode_singkat} maxLength={3}
        disabled={!!kunciKode} title={kunciKode || undefined}
        onChange={(e) => setForm({ ...form, kode_singkat: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") })}
        className="field font-mono" placeholder={usulKodeSingkat(form.name) ? `Contoh: ${usulKodeSingkat(form.name)}` : "Contoh: ABC"} />
      {kunciKode ? (
        <p data-testid="supplier-kode-singkat-locked" className="mt-1 flex items-start gap-1 text-fs-12 text-kn-warning-text">
          <Lock size={12} className="mt-0.5 shrink-0" aria-hidden="true" />{kunciKode}
        </p>
      ) : (
        <p className="mt-1 text-fs-12 text-kn-text-2">
          3 huruf/angka di ujung kode produk, misalnya KF-WV26000001-L-<b>ABC</b>. Tidak bisa diubah sesudah dipakai.
          {!form.kode_singkat && usulKodeSingkat(form.name) && (
            <button type="button" className="link-button ml-1" data-testid="supplier-kode-singkat-usul"
              onClick={() => setForm({ ...form, kode_singkat: usulKodeSingkat(form.name) })}>Pakai usulan {usulKodeSingkat(form.name)}</button>
          )}
        </p>
      )}
    </Isian>
  );

  return (
    <FormModal open={open} onClose={onClose} size="lg" testId="supplier-form"
      title={grupEdit ? "Ubah kode singkat" : editId ? `Ubah ${target.name}` : "Pemasok baru"}
      onSubmit={handleSubmit} submitLabel={editId ? "Simpan" : "Tambah pemasok"} submitDisabled={busy || (!!grupEdit && !!kunciKode)}
      submitTestId="submit-supplier-button" cancelTestId="cancel-supplier-button" error={error} usang={usang}>
      {grupEdit ? (
        <div className="space-y-3" data-testid="supplier-grup-form">
          <p className="text-fs-14"><b>{grupEdit.name}</b> adalah PT dalam grup sendiri. Nama, NPWP, alamat, dan statusnya diubah di Pengaturan, Perusahaan (PT), Profil PT.</p>
          {kodeSingkatField}
          <p data-testid="supplier-kode-singkat-salinan" className="notice-bar"><span>Berlaku untuk semua salinan {grupEdit.name}: pemasok grup ini tercatat di
            buku setiap PT, dan kode singkatnya satu untuk semua salinan.</span></p>
        </div>
      ) : (
        <div className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Nama pemasok *">
            <input data-testid="supplier-name-input" value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })} className="field" placeholder="Contoh: PT Benang Jaya" />
          </Isian>
          {kodeSingkatField}
          {!editId && open && <PemasokSama nama={form.name} npwp={form.npwp} pt={form.entity_id} nilai={sama?.id || ""} onPilih={pilihSama} />}
          <Isian label="NPWP">
            <input data-testid="supplier-npwp-input" value={form.npwp}
              onChange={(e) => setForm({ ...form, npwp: e.target.value })} className="field" placeholder="00.000.000.0-000.000" />
          </Isian>
          <Isian label="Status pajak">
            <KNSelect data-testid="supplier-pkp-select" value={form.status_pkp} onValueChange={(v) => setForm({ ...form, status_pkp: v })} className="field"
              options={[{ value: "", label: "Belum diisi" }, { value: "pkp", label: "PKP, pembeliannya kena PPN" }, { value: "non_pkp", label: "Bukan PKP, pembeliannya tanpa PPN" }]} />
          </Isian>
          <Isian label="Nama kontak">
            <input data-testid="supplier-pic-input" value={form.pic_name}
              onChange={(e) => setForm({ ...form, pic_name: e.target.value })} className="field" />
          </Isian>
          <Isian label="Telepon">
            <input data-testid="supplier-phone-input" value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })} className="field" placeholder="Contoh: 081234567890" />
          </Isian>
          <Isian label="Email">
            <input data-testid="supplier-email-input" value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })} className="field" placeholder="Contoh: nama@pemasok.co.id" />
          </Isian>
          <LocationFields testId="supplier-loc" value={pickLoc(form)} showErrors={tried} onChange={(patch) => setForm((p) => ({ ...p, ...patch }))} />
          <Isian label="Jenis barang">
            <input data-testid="supplier-goods-input" value={form.goods_type}
              onChange={(e) => setForm({ ...form, goods_type: e.target.value })} className="field" placeholder="Benang / Kain / Bahan Printing" />
          </Isian>
          <Isian label="Termin pembayaran">
            <KNSelect data-testid="supplier-term-select" value={form.payment_term_code}
              onValueChange={(v) => setForm({ ...form, payment_term_code: v })} className="field" placeholder="Pilih termin"
              options={[{ value: "", label: "Tidak ditentukan" }, ...terms.map((t) => ({ value: t.code, label: t.name }))]} />
          </Isian>
          <Isian label="Lama kirim biasanya (hari)">
            <input data-testid="supplier-leadtime-input" type="number" value={form.lead_time_days}
              onChange={(e) => setForm({ ...form, lead_time_days: e.target.value })} className="field" placeholder="Contoh: 7" />
          </Isian>
          <Isian label="Dipakai oleh">
            <KNSelect data-testid="supplier-entity-select" value={form.entity_id}
              onValueChange={(v) => setForm({ ...form, entity_id: v })} className="field" placeholder="Pilih badan usaha"
              options={[{ value: "", label: "PT yang sedang dipilih" }, ...(form.entity_id === "all" ? [{ value: "all", label: "Semua PT" }] : []), ...entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name }))]} />
          </Isian>
          <Isian label="Alamat">
            <input data-testid="supplier-address-input" value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })} className="field" placeholder="Alamat lengkap" />
          </Isian>
          <Isian label="Asal barang">
            <KNSelect data-testid="supplier-origin-select" value={form.origin_type}
              onValueChange={(v) => setForm({ ...form, origin_type: v })} className="field" placeholder="Pilih Asal"
              options={[{ value: "local", label: "Dalam negeri" }, { value: "import", label: "Impor" }]} />
          </Isian>
          {form.origin_type === "import" && (
            <Isian label="Negara asal">
              <input data-testid="supplier-country-input" value={form.country}
                  onChange={(e) => setForm({ ...form, country: e.target.value })} className="field" placeholder="Contoh: China / India" />
            </Isian>
          )}
        </div>
          <Lipat judul="Rekening bank" testId="supplier-lipat-bank">
            <SupplierBankFields value={form.bank} isImport={form.origin_type === "import"} onChange={(bank) => setForm({ ...form, bank })} />
          </Lipat>
          <Lipat judul="Aturan retur ke pemasok" testId="supplier-lipat-retur">
            <ReturnPolicyEditor value={form.return_policy} isImport={form.origin_type === "import"} onChange={(rp) => setForm({ ...form, return_policy: rp })} />
          </Lipat>
          <Lipat judul="Cara membaca label roll" testId="supplier-lipat-label">
            <SupplierLabelPatternEditor value={form.label_pattern} onChange={(label_pattern) => setForm({ ...form, label_pattern })} />
          </Lipat>
          <Isian label="Catatan">
            <textarea data-testid="supplier-notes-input" value={form.notes} rows="2" className="field w-full" onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </Isian>
        </div>
      )}
    </FormModal>
  );
}
