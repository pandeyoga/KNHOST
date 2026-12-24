/**
 * AlamatPelanggan — pengelola alamat pelanggan (G2-A): satu komponen untuk kartu pelanggan komputer dan HP.
 *
 * Tambah, ubah (termasuk menjadikannya utama kirim / dipakai untuk faktur), arsipkan, dan pulihkan. Alamat yang diarsipkan tidak
 * ditawarkan lagi saat membuat pesanan; pesanan lama tidak berubah. Alamat utama kirim dan alamat faktur diganti dulu sebelum
 * bisa diarsipkan (aturan server). Tombol ubah hanya untuk pemegang izin ubah pelanggan.
 * `onUbah(pelangganTerbaru, pesan)` dipanggil sesudah tersimpan.
 */
import { useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { canCurrent } from "../../../config/roles";
import { askConfirm } from "../../../services/confirmService";
import { alamatAktif, alamatArsip, alamatTagih, alamatUtama, kekuranganAlamat, teksAlamat } from "../../../utils/alamatPelanggan";
import { apiErrorText } from "../../../utils/apiError";
import AlamatForm from "./AlamatForm";

export default function AlamatPelanggan({ customer, onUbah, testId = "alamat" }) {
  const [form, setForm] = useState(null);          // null | {alamat} — alamat null = baru
  const [arsipTerbuka, setArsipTerbuka] = useState(false);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const boleh = canCurrent("customer", "update");
  const aktif = alamatAktif(customer);
  const arsip = alamatArsip(customer);
  const utama = alamatUtama(customer)?.id;
  const tagih = alamatTagih(customer)?.id;

  async function jalankan(alamat, aksi, pesan) {
    setSibuk(alamat.id); setGalat("");
    try {
      const r = await axios.post(`${API}/customers/${customer.id}/addresses/${alamat.id}/${aksi}`);
      await onUbah?.(r.data, pesan);
    } catch (e) { setGalat(apiErrorText(e, "Alamat gagal diubah.")); } finally { setSibuk(""); }
  }
  async function arsipkan(alamat) {
    const ya = await askConfirm({ title: `Arsipkan alamat "${alamat.label || "Alamat"}"?`, confirmLabel: "Arsipkan", testId: `${testId}-tanya-arsip`,
      message: "Alamat ini tidak ditawarkan lagi saat membuat pesanan. Pesanan lama tidak berubah, dan alamat bisa dipulihkan." });
    if (ya) await jalankan(alamat, "archive", "Alamat diarsipkan.");
  }

  return (
    <div className="grid gap-2" data-testid={testId}>
      {galat && <ErrorNotice message={galat} />}
      {aktif.length === 0 && (
        <EmptyState compact title="Belum ada alamat." text="Alamat diminta saat pertama kali mengirim barang." testId={`${testId}-kosong`} />)}
      <ul className="grid gap-2">
        {aktif.map((a) => {
          const kurang = kekuranganAlamat(a, customer);
          return (
            <li key={a.id} className="rounded-md border border-kn-divider bg-white p-2.5" data-testid={`${testId}-${a.id}`}>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-fs-13 font-semibold">{a.label || "Alamat"}</span>
                {a.id === utama && <StatusBadge tone="success" icon="truck" label="Utama kirim" />}
                {a.id === tagih && <StatusBadge tone="neutral" icon="tag" label="Untuk faktur" />}
                {kurang.length > 0 && <StatusBadge tone="warning" icon="alert" label="Belum lengkap" />}
              </div>
              <Rincian alamat={a} customer={customer} kurang={kurang} />
              {boleh && (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <Button kecil onClick={() => setForm({ alamat: a })} disabled={!!sibuk} testId={`${testId}-ubah-${a.id}`}>{kurang.length ? "Lengkapi" : "Ubah"}</Button>
                  {a.id !== utama && !a.is_billing && (
                    <Button kecil jenis="teks" onClick={() => arsipkan(a)} sibuk={sibuk === a.id} testId={`${testId}-arsip-${a.id}`}>Arsipkan</Button>)}
                </div>)}
            </li>);
        })}
      </ul>
      {boleh && <Button icon={Plus} className="sm:justify-self-start" onClick={() => setForm({ alamat: null })} testId={`${testId}-tambah`}>Tambah alamat</Button>}
      {arsip.length > 0 && (
        <div className="grid gap-2">
          <Button jenis="teks" kecil className="justify-self-start" aria-expanded={arsipTerbuka} onClick={() => setArsipTerbuka((v) => !v)} testId={`${testId}-lihat-arsip`}>
            {arsipTerbuka ? "Sembunyikan" : "Lihat"} yang diarsipkan ({arsip.length})
          </Button>
          {arsipTerbuka && (
            <ul className="grid gap-2">
              {arsip.map((a) => (
                <li key={a.id} className="flex flex-wrap items-start justify-between gap-2 border-t border-kn-divider pt-2" data-testid={`${testId}-${a.id}`}>
                  <div className="min-w-0 flex-1"><span className="text-fs-13">{a.label || "Alamat"}</span><Rincian alamat={a} customer={customer} kurang={[]} /></div>
                  {boleh && <Button kecil onClick={() => jalankan(a, "restore", "Alamat dipulihkan.")} sibuk={sibuk === a.id} testId={`${testId}-pulihkan-${a.id}`}>Pulihkan</Button>}
                </li>))}
            </ul>)}
        </div>)}
      {form && (
        <AlamatForm customer={customer} alamat={form.alamat} testId={`${testId}-form`} onClose={() => setForm(null)}
          onSaved={async (plg) => { const pesan = form.alamat ? "Alamat disimpan." : "Alamat ditambahkan."; setForm(null); await onUbah?.(plg, pesan); }} />)}
    </div>
  );
}

/** Penerima, alamat, dan catatan satu alamat; dipakai juga di langkah kirim. */
export function Rincian({ alamat, customer, kurang = [], testId }) {
  const orang = [alamat.recipient_name || customer?.pic_name, alamat.phone || customer?.phone].filter(Boolean).join(" · ");
  return (
    <div className="text-fs-12 text-kn-text-2" data-testid={testId}>
      {orang && <p className="text-kn-text">{orang}</p>}
      <p>{teksAlamat(alamat) || "Alamat belum diisi"}</p>
      {alamat.notes && <p>Catatan: {alamat.notes}</p>}
      {kurang.length > 0 && <p className="text-kn-warning-text">Belum ada {kurang.join(", ")}.</p>}
    </div>
  );
}
