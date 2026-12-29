/**
 * MakloonFormModal (M1) — buat/edit master makloon.
 * POST /makloons | PATCH /makloons/{id} (via {data}).
 *
 * KODE P-11 (22 Des, R-17 opsi B) — isian **Pemasok untuk kode produk** (`supplier_id`): pemasok yang mewakili mitra ini
 * di kode produk barang hasil makloon (segmen pemasok = kode singkat pemasok tertaut mitra langkah terakhir). Pilihan =
 * pemasok semua PT yang boleh dibaca, satu baris per identitas; kode singkatnya tampil. Kosong = belum tertaut (order
 * makloon memberi peringatan, tidak memblokir). Hanya untuk pemegang "Lihat pemasok barang" (`bolehPemasok`): tanpa hak
 * itu isiannya tidak tampil, daftar pemasok tidak dimuat, dan `supplier_id` tidak dikirim (server juga menolak/menyembunyikan).
 */
import { useEffect, useState } from "react";
import LocationFields, { locationIncomplete } from "../../components/LocationFields";
const LOC_KEYS = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const pickLoc = (o = {}) => Object.fromEntries(LOC_KEYS.map((k) => [k, o[k] || ""]));
import MoneyInput from "@/components/MoneyInput";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import DecimalInput from "../../components/DecimalInput";
import useProcessTypes from "../../hooks/useProcessTypes";
import useUomConversions from "../../hooks/useUomConversions";
import { uomSelectOptions } from "../../utils/uomCatalog";
import apiErrorText from "../../utils/apiError";
import { PilihBanyak } from "../rnd/RndField";
import { Isian } from "./daftarBagian";
import { PILIHAN_PKP } from "./statusPkp";
import { angkaKirim } from "../../utils/isianTertutup";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { TARIFF_UNITS } from "./RecipeFormModal";
import { kodeApi, labelPemasokKode } from "../catalog/kodeProduk";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

export default function MakloonFormModal({ open, editTarget, entities = [], terms = [], selectedEntity, onClose, onSaved, onError,
  bolehPemasok = false }) {
  const isEdit = !!editTarget;
  // FASE T (4a) — daftar kemampuan mitra dari registry hidup. Dulu daftarnya hardcode 5
  // nilai, sehingga mitra ber-kemampuan `screen`/`rajut`/`pre_treatment` tidak bisa
  // dicentang sama sekali: kemampuan yang sudah ada pun tak terlihat saat disunting.
  const { options: processOptions } = useProcessTypes();
  const procList = processOptions();
  // FASE U — satuan kapasitas mitra dari MASTER satuan (panjang · berat · hitungan).
  // Dulu daftarnya diketik 4 nilai, jadi mitra yang mengukur kapasitasnya dalam
  // `panel` (satuan yang baru ditambah pemilik) tidak bisa dicatat sama sekali.
  useUomConversions();          // memuat & membagikan katalog satuan ke penyimpan modul
  const capacityUnitOptions = uomSelectOptions({
    dimensions: ["length", "weight", "count"],
    extra: [editTarget?.capacity_unit || "yard"],
  });
  const isiDari = (t) => ({
    name: t?.name || "", npwp: t?.npwp || "", status_pkp: t?.status_pkp || "", pic_name: t?.pic_name || "",
    phone: t?.phone || "", email: t?.email || "", city: t?.city || "", ...pickLoc(t || {}),
    address: t?.address || "", process_types: t?.process_types || [],
    capacity_per_month: t?.capacity_per_month ? teksBaku(t.capacity_per_month) : "",
    capacity_unit: t?.capacity_unit || "yard",
    default_tariff: t?.default_tariff ? teksBaku(t.default_tariff) : "",
    tariff_unit: t?.tariff_unit || "output",
    payment_term_code: t?.payment_term_code || "",
    lead_time_days: t?.lead_time_days != null ? String(t.lead_time_days) : "",
    entity_id: t?.entity_id || (selectedEntity && selectedEntity !== "all" ? selectedEntity : ""),
    notes: t?.notes || "",
    supplier_id: t?.supplier_id || "",
  });
  const badan = (f) => ({
    ...f, capacity_per_month: parseDecimal(f.capacity_per_month) || 0, default_tariff: angkaKirim(f.default_tariff),
    lead_time_days: parseInt(f.lead_time_days, 10) || 0,
    supplier_id: bolehPemasok ? f.supplier_id : undefined,   // KODE P-11 — tanpa hak lihat pemasok: tautan tidak disentuh
  });
  const [form, setForm] = useState(() => isiDari(editTarget));
  const usang = useSimpanUsang(editTarget, { isiDari, badan, terapkan: (p) => setForm((f) => ({ ...f, ...p })) });   // P1-C
  const [pemasok, setPemasok] = useState({ rows: [], galat: "" });   // KODE P-11 — pilihan pemasok tertaut
  useEffect(() => {
    if (!open || !bolehPemasok) return undefined;
    let live = true;
    kodeApi.pemasokPerIdentitas(form.entity_id || (selectedEntity !== "all" ? selectedEntity : ""))
      .then((rows) => { if (live) setPemasok({ rows, galat: "" }); })
      .catch((e) => { if (live) setPemasok({ rows: [], galat: apiErrorText(e, "Daftar pemasok tidak bisa dimuat.") }); });
    return () => { live = false; };
  }, [open, bolehPemasok, form.entity_id, selectedEntity]);
  const [saving, setSaving] = useState(false);
  const [modalErr, setModalErr] = useState("");   // galat tampil di modal ini
  const [tried, setTried] = useState(false);       // G0-08 — galat blok alamat tampil setelah Simpan ditekan
  if (!open) return null;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const tertaut = editTarget?.pemasok_tertaut;
  const opsiPemasok = [{ value: "", label: "Belum tertaut ke pemasok" },
    ...(tertaut && !pemasok.rows.some((r) => r.id === tertaut.id) ? [{ value: tertaut.id, label: labelPemasokKode(tertaut) }] : []),
    ...pemasok.rows.filter((r) => (r.status || "active") === "active" || r.id === form.supplier_id).map((r) => ({ value: r.id, label: labelPemasokKode(r) }))];
  const kodeTertaut = form.supplier_id
    ? ((pemasok.rows.find((r) => r.id === form.supplier_id) || (tertaut?.id === form.supplier_id ? tertaut : null))?.kode_singkat ?? "")
    : null;
  const toggleProc = (p) => setForm((f) => ({ ...f, process_types: f.process_types.includes(p) ? f.process_types.filter((x) => x !== p) : [...f.process_types, p] }));

  const save = async () => {
    setTried(true);
    if (!form.name.trim()) { setModalErr("Isi dulu nama mitranya."); return; }
    const locErr = locationIncomplete(pickLoc(form));
    if (locErr) { setModalErr(`Alamat: ${locErr}`); return; }
    const { isi, dilihat, ada } = usang.susun(form);
    if (isEdit && !ada) { setModalErr(BELUM_BERUBAH); return; }
    setSaving(true); setModalErr(""); usang.lupakan();
    try {
      if (isEdit) await axios.patch(`${API}/makloons/${editTarget.id}`, { data: isi, dilihat });
      else await axios.post(`${API}/makloons`, badan(form));
      onSaved?.();
    } catch (e) {
      if (!usang.tangkap(e)) setModalErr(apiErrorText(e, "Data mitra tidak bisa disimpan."));
      setSaving(false);
    }
  };

  // Fase 3 · P5 (L-03) — dulu `div fixed inset-0` buatan sendiri; kini FormModal baku (layar penuh 1 kolom di HP,
  // Esc berlapis, tombol simpan & galat di kaki yang selalu terlihat). Isian sama.
  return (
    <FormModal open={open} onClose={onClose} size="lg" testId="makloon-form-modal"
      title={isEdit ? `Ubah ${editTarget.name}` : "Tambah mitra makloon"} busy={saving} error={modalErr} usang={usang}
      footer={<div className="kn-modal-actions">
        <Button onClick={onClose} disabled={saving} testId="makloon-form-cancel">Batal</Button>
        <Button jenis="utama" testId="makloon-form-save" sibuk={saving} onClick={save}>{isEdit ? "Simpan" : "Tambah mitra"}</Button>
      </div>}>
        <div className="grid gap-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Nama mitra *"><input data-testid="makloon-name-input" className="field" value={form.name} onChange={set("name")} placeholder="Contoh: PT Tenun Nusantara" /></Isian>
            <Isian label="NPWP"><input data-testid="makloon-npwp-input" className="field" value={form.npwp} onChange={set("npwp")} placeholder="00.000.000.0-000.000" /></Isian>
            <Isian label="Status PKP"><KNSelect data-testid="makloon-pkp-select" className="field" value={form.status_pkp} options={PILIHAN_PKP} onValueChange={(v) => setForm({ ...form, status_pkp: v || "" })} /></Isian>
            <Isian label="Nama kontak"><input data-testid="makloon-pic-input" className="field" value={form.pic_name} onChange={set("pic_name")} /></Isian>
            <Isian label="Telepon"><input data-testid="makloon-phone-input" className="field" value={form.phone} onChange={set("phone")} placeholder="Contoh: 081234567890" /></Isian>
            <Isian label="Email"><input data-testid="makloon-email-input" className="field" value={form.email} onChange={set("email")} placeholder="Contoh: nama@mitra.co.id" /></Isian>
            <LocationFields testId="makloon-loc" value={pickLoc(form)} showErrors={tried} onChange={(patch) => setForm((p) => ({ ...p, ...patch }))} />
          </div>
          <PilihBanyak label="Mengerjakan" testId="makloon-process-types" awalan="makloon-proc" value={form.process_types} onToggle={toggleProc}
            options={procList.map(({ value, label }) => ({ key: value, label }))} />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Kapasitas per bulan"><DecimalInput data-testid="makloon-capacity-input" className="field" value={form.capacity_per_month} onChange={(v) => setForm({ ...form, capacity_per_month: v })} placeholder="Contoh: 50000" /></Isian>
            <Isian label="Satuan kapasitas">
              <KNSelect data-testid="makloon-capacity-unit" className="field" value={form.capacity_unit} onValueChange={(v) => setForm({ ...form, capacity_unit: v })}
                options={capacityUnitOptions} />
            </Isian>
            <Isian label="Ongkos biasanya, Rp"><MoneyInput testId="makloon-tariff-input" className="field" value={form.default_tariff} onChange={(v) => set("default_tariff")({ target: { value: v } })} placeholder="Contoh: 3500" /></Isian>
            <Isian label="Ongkos dihitung">
              <KNSelect data-testid="makloon-tariff-unit" className="field" value={form.tariff_unit} onValueChange={(v) => setForm({ ...form, tariff_unit: v })} options={TARIFF_UNITS} />
            </Isian>
            <Isian label="Lama kerja, hari"><input data-testid="makloon-leadtime-input" type="number" className="field" value={form.lead_time_days} onChange={set("lead_time_days")} placeholder="Contoh: 10" /></Isian>
            <Isian label="Termin pembayaran">
              <KNSelect data-testid="makloon-term-select" className="field" value={form.payment_term_code} onValueChange={(v) => setForm({ ...form, payment_term_code: v })}
                options={[{ value: "", label: "Tidak ditentukan" }, ...terms.map((t) => ({ value: t.code, label: t.name }))]} />
            </Isian>
            <Isian label="Dipakai oleh">
              <KNSelect data-testid="makloon-entity-select" className="field" value={form.entity_id} onValueChange={(v) => setForm({ ...form, entity_id: v })}
                options={[{ value: "", label: "PT yang sedang dipilih" }, ...entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name }))]} />
            </Isian>
            <Isian label="Alamat"><input data-testid="makloon-address-input" className="field" value={form.address} onChange={set("address")} placeholder="Jalan dan nomor" /></Isian>
          </div>
          {bolehPemasok && <Isian label="Pemasok untuk kode barang hasil makloon">
            <KNSelect data-testid="makloon-supplier-select" className="field" searchable value={form.supplier_id}
              onValueChange={(v) => setForm({ ...form, supplier_id: v })} options={opsiPemasok} />
            <span data-testid="makloon-supplier-kode" className="mt-1 block text-fs-12 font-normal text-kn-text-2">
              {kodeTertaut === null
                ? "Belum tertaut, jadi order makloonnya akan memberi peringatan."
                : kodeTertaut
                  ? <>Kode singkat <b>{kodeTertaut}</b>, dipakai di kode barang bila mitra ini mengerjakan langkah terakhir.</>
                  : "Pemasok ini belum punya kode singkat. Isi dulu di menu Pemasok."}
            </span>
            {pemasok.galat && <span data-testid="makloon-supplier-galat" className="mt-1 block text-fs-12 font-normal text-kn-warning-text">{pemasok.galat}</span>}
          </Isian>}
          <Isian label="Catatan"><textarea data-testid="makloon-notes-input" className="field" rows="2" value={form.notes} onChange={set("notes")} placeholder="Boleh kosong" /></Isian>
        </div>
    </FormModal>
  );
}
