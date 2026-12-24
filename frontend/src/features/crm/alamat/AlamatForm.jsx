/**
 * AlamatForm — satu pop-up tambah/ubah alamat pelanggan (G2-A), dipakai pengelola alamat (komputer & HP) dan langkah kirim.
 *
 * Wajib: nama alamat, jalan, kota, penerima, telepon. Kecamatan dan kode pos boleh kosong. Alamat baru terisi awal dari PIC
 * dan kota pelanggan. `alamat` = `null` untuk alamat baru; alamat lama yang belum lengkap dibuka lewat jalan yang sama.
 * `onSaved(pelanggan, idAlamat)` menerima pelanggan terbaru dari server.
 *
 * Pop-up ini sering terbuka DI DALAM pop-up lain yang juga formulir (checkout, sample katalog): karena itu tanpa `<form>`
 * sendiri; Enter di isian menyimpan alamat, bukan formulir induknya.
 */
import { useState } from "react";
import { MapPin } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import LocationFields, { locationIncomplete } from "../../../components/LocationFields";
import { alamatAktif, kekuranganAlamat } from "../../../utils/alamatPelanggan";
import { apiErrorText } from "../../../utils/apiError";
import { namaOrang } from "../../../utils/text";

const WILAYAH = ["country", "country_code", "province", "province_code", "city", "city_code", "district", "district_code", "postal_code"];
const wilayahDari = (o, kunci = WILAYAH) => Object.fromEntries(kunci.map((k) => [k, o?.[k] || ""]));

function awal(customer, alamat) {
  if (alamat) {
    const lokasi = alamat.city ? alamat : customer;
    return { label: alamat.label || "", recipient_name: alamat.recipient_name || customer?.pic_name || "", phone: alamat.phone || customer?.phone || "",
      address: alamat.address || "", notes: alamat.notes || "", ...wilayahDari(lokasi), is_primary: !!alamat.is_primary, is_billing: !!alamat.is_billing };
  }
  const pertama = alamatAktif(customer).length === 0;
  return { label: pertama ? "Toko" : "", recipient_name: customer?.pic_name || "", phone: customer?.phone || "", address: "", notes: "",
    ...wilayahDari(customer), district: "", district_code: "", postal_code: "", is_primary: pertama, is_billing: false };
}

export default function AlamatForm({ customer, alamat = null, onClose, onSaved, testId = "alamat-form" }) {
  const [f, setF] = useState(() => awal(customer, alamat));
  const [dicoba, setDicoba] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const setel = (patch) => setF((x) => ({ ...x, ...patch }));
  const pertama = !alamat && alamatAktif(customer).length === 0;

  const kurang = [
    !f.label.trim() && "nama alamat",
    ...kekuranganAlamat(f).filter((k) => k !== "kota"),
    locationIncomplete(f, { kodePosOpsional: true }) && "kota",
  ].filter(Boolean);

  async function simpan() {
    setDicoba(true); setGalat("");
    if (sibuk || kurang.length) return;
    setSibuk(true);
    const isi = { label: f.label.trim(), recipient_name: f.recipient_name.trim(), phone: f.phone.trim(), address: f.address.trim(),
      notes: f.notes.trim(), ...wilayahDari(f) };
    const dasar = `${API}/customers/${customer.id}/addresses`;
    try {
      let plg; let id = alamat?.id || "";
      if (alamat) {
        plg = (await axios.patch(`${dasar}/${id}`, isi)).data;
        if (f.is_primary && !alamat.is_primary) plg = (await axios.post(`${dasar}/${id}/primary`)).data;
        if (f.is_billing && !alamat.is_billing) plg = (await axios.post(`${dasar}/${id}/billing`)).data;
      } else {
        const lama = new Set((customer.addresses || []).map((a) => a.id));
        plg = (await axios.post(dasar, { ...isi, is_primary: f.is_primary || pertama, is_billing: f.is_billing })).data;
        id = (plg?.addresses || []).filter((a) => !lama.has(a.id)).pop()?.id || "";
      }
      await onSaved?.(plg, id);
    } catch (e) { setGalat(apiErrorText(e, "Alamat gagal disimpan.")); } finally { setSibuk(false); }
  }
  const enter = (e) => {
    if (e.key !== "Enter" || e.target?.tagName !== "INPUT" || e.target.type === "checkbox") return;
    e.preventDefault(); e.stopPropagation(); simpan();
  };

  return (
    <FormModal open onClose={onClose} icon={MapPin} testId={testId} busy={sibuk} error={galat}
      title={alamat ? "Ubah alamat" : "Tambah alamat"} subtitle={customer?.name || ""}
      footer={({ tutup }) => (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {dicoba && kurang.length > 0 && (
            <p className="w-full text-fs-12 text-kn-danger-text" role="alert" data-testid={`${testId}-kurang`}>Lengkapi: {kurang.join(", ")}.</p>)}
          <Button onClick={tutup} disabled={sibuk} testId={`${testId}-batal`}>Batal</Button>
          <Button jenis="utama" onClick={simpan} sibuk={sibuk} testId={`${testId}-simpan`}>Simpan alamat</Button>
        </div>)}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" onKeyDown={enter}>
        <Isian label="Nama alamat" wajib>
          <input className="field" value={f.label} onChange={(e) => setel({ label: e.target.value })} placeholder="Gudang, Toko, Rumah" data-testid={`${testId}-nama`} />
        </Isian>
        <Isian label="Nama penerima" wajib>
          <input className="field" value={f.recipient_name} onChange={(e) => setel({ recipient_name: e.target.value })}
            onBlur={(e) => setel({ recipient_name: namaOrang(e.target.value) })} data-testid={`${testId}-penerima`} />
        </Isian>
        <Isian label="No. HP penerima" wajib>
          <input className="field" inputMode="tel" value={f.phone} onChange={(e) => setel({ phone: e.target.value })} placeholder="08..." data-testid={`${testId}-hp`} />
        </Isian>
        <Isian label="Jalan dan nomor" wajib penuh>
          <input className="field" value={f.address} onChange={(e) => setel({ address: e.target.value })} placeholder="Jalan, nomor, RT/RW, patokan" data-testid={`${testId}-jalan`} />
        </Isian>
        <LocationFields testId={`${testId}-lokasi`} kodePosOpsional showErrors={dicoba} value={f} onChange={setel} />
        <Isian label="Catatan untuk pengirim" penuh>
          <input className="field" value={f.notes} onChange={(e) => setel({ notes: e.target.value })} placeholder="Jam buka, jalan masuk truk, dan lain-lain" data-testid={`${testId}-catatan`} />
        </Isian>
        <div className="col-span-full grid gap-1">
          <Centang teks="Alamat kirim utama" ket="Terpilih sendiri saat membuat pesanan." nilai={f.is_primary} kunci={pertama || !!alamat?.is_primary}
            onChange={(v) => setel({ is_primary: v })} testId={`${testId}-utama`} />
          <Centang teks="Dipakai untuk faktur" ket="Tanpa pilihan, faktur memakai alamat kirim utama." nilai={f.is_billing} kunci={!!alamat?.is_billing}
            onChange={(v) => setel({ is_billing: v })} testId={`${testId}-tagih`} />
        </div>
      </div>
    </FormModal>
  );
}

const Isian = ({ label, wajib = false, penuh = false, children }) => (
  <label className={`block ${penuh ? "col-span-full" : ""}`}>
    <span className="field-label">{label}{wajib && <span className="text-kn-danger-text"> *</span>}</span>{children}
  </label>
);

const Centang = ({ teks, ket, nilai, kunci, onChange, testId }) => (
  <label className="flex items-center gap-2 text-fs-13 max-sm:min-h-[44px]">
    <input type="checkbox" checked={nilai} disabled={kunci} onChange={(e) => onChange(e.target.checked)} data-testid={testId} />
    <span>{teks}<span className="block text-fs-12 text-kn-text-2">{ket}</span></span>
  </label>
);
