/**
 * PilihAlamatKirim — alamat kirim di langkah kirim pesanan (G2-A). Pelanggan cukup didaftarkan sampai kota; alamat lengkap
 * diminta di sini, saat pertama kali mengirim, tanpa keluar dari layar pesanan.
 *
 * Pilihan kosong atau yang sudah diarsipkan otomatis diganti alamat utama. Kurang lengkap → tombol "Lengkapi alamat".
 * `otomatis={false}` (Ubah Pesanan): pilihan tidak diganti diam-diam; alamat pesanan yang sudah diarsipkan harus dipilih ulang.
 * `bolehNanti` (pesanan khusus): alamat yang belum ada atau belum lengkap hanya disebut, tidak diperingatkan (G6-A).
 * Tanpa izin ubah pelanggan → kalimat siapa yang bisa melengkapi. `onCustomer(pelanggan)` menerima daftar alamat terbaru.
 * Syarat tombol simpan di layar pemakai: `alamatSiapKirim(customer, value)`; server memeriksa ulang.
 */
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import { canCurrent } from "../../../config/roles";
import { alamatAktif, alamatKirim, kekuranganAlamat, teksAlamat } from "../../../utils/alamatPelanggan";
import AlamatForm from "./AlamatForm";
import { Rincian } from "./AlamatPelanggan";

export default function PilihAlamatKirim({ customer, value = "", onChange, onCustomer, otomatis = true, bolehNanti = false, testId = "alamat-kirim", selectTestId }) {
  const [form, setForm] = useState(null);     // null | {alamat} — alamat null = baru
  const boleh = canCurrent("customer", "update");
  const aktif = alamatAktif(customer);
  const terpilih = otomatis ? alamatKirim(customer, value) : aktif.find((a) => a.id === value) || null;
  const kurang = terpilih ? kekuranganAlamat(terpilih, customer) : [];

  useEffect(() => {
    if (otomatis && customer && (terpilih?.id || "") !== (value || "")) onChange?.(terpilih?.id || "");
  }, [otomatis, customer, terpilih?.id, value]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!customer) return null;
  return (
    <div className="grid grid-cols-1 gap-1.5" data-testid={testId}>
      {aktif.length === 0 && <p className="text-fs-13 text-kn-text" data-testid={`${testId}-kosong`}>{customer.name || "Pelanggan ini"} belum punya alamat kirim.{bolehNanti ? " Bisa ditambah nanti, sebelum dikirim." : ""}</p>}
      {(aktif.length > 1 || (aktif.length === 1 && !terpilih)) && (
        <KNSelect data-testid={selectTestId || `${testId}-pilih`} aria-label="Alamat kirim" className="field"
          placeholder="Pilih alamat kirim" value={terpilih?.id || ""} onValueChange={(v) => v && onChange?.(v)}
          options={aktif.map((a) => ({ value: a.id, label: [a.label || "Alamat", teksAlamat(a)].filter(Boolean).join(", ") }))} />)}
      {terpilih && (
        <div>
          {aktif.length === 1 && <p className="text-fs-13 font-semibold">{terpilih.label || "Alamat"}</p>}
          <Rincian alamat={terpilih} customer={customer} testId={`${testId}-rincian`} />
          {kurang.length > 0 && !bolehNanti && <p className="text-fs-12 text-kn-warning-text" role="alert" data-testid={`${testId}-kurang`}>Belum ada {kurang.join(", ")}. Lengkapi dulu supaya bisa dikirim.</p>}
        </div>)}
      {boleh ? (
        <div className="flex flex-wrap gap-1.5">
          {kurang.length > 0 && <Button kecil onClick={() => setForm({ alamat: terpilih })} testId={`${testId}-lengkapi`}>Lengkapi alamat</Button>}
          <Button kecil jenis={aktif.length ? "teks" : "biasa"} icon={Plus} onClick={() => setForm({ alamat: null })} testId={`${testId}-tambah`}>
            {aktif.length ? "Tambah alamat lain" : "Tambah alamat"}
          </Button>
        </div>
      ) : !bolehNanti && (aktif.length === 0 || kurang.length > 0) && (
        <p className="text-fs-12 text-kn-text-2" data-testid={`${testId}-minta`}>Minta Admin Sales atau sales pemegang toko melengkapi alamatnya, lalu buka lagi pesanan ini.</p>)}
      {form && (
        <AlamatForm customer={customer} alamat={form.alamat} testId={`${testId}-form`} onClose={() => setForm(null)}
          onSaved={(plg, id) => { setForm(null); onCustomer?.({ ...customer, addresses: plg?.addresses || customer.addresses }); if (id) onChange?.(id); }} />)}
    </div>
  );
}
