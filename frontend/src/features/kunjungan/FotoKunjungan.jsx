/** Foto satu kunjungan: deret foto (klik = besar) dan, untuk pemiliknya di hari yang sama, tombol tambah. */
import { useState } from "react";
import { Camera, Loader2 } from "lucide-react";
import AttachmentGallery from "../../components/AttachmentThumb";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";
import { fotoKunjungan, kirimFoto } from "./kunjunganApi";

export default function FotoKunjungan({ visit, bolehTambah = false, onUbah, testId }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const pilih = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setSibuk(true); setGalat("");
    try { onUbah?.(await kirimFoto(visit.id, file)); }
    catch (err) { setGalat(err?.response ? apiErrorText(err, "Foto belum terkirim.") : "Foto belum terkirim karena sinyal terputus. Coba lagi saat sinyal kembali."); }
    finally { setSibuk(false); }
  };
  const foto = fotoKunjungan(visit);
  if (!foto.length && !bolehTambah) return null;
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <AttachmentGallery items={foto} size={64} testId={testId} />
        {bolehTambah && (
          <label className={`secondary-button cursor-pointer${sibuk ? " opacity-60" : ""}`}>
            {sibuk ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Camera size={16} aria-hidden="true" />}
            {sibuk ? "Mengirim foto…" : foto.length ? "Tambah foto" : "Ambil foto"}
            <input type="file" accept="image/*" capture="environment" className="sr-only" disabled={sibuk} onChange={pilih} data-testid={`${testId}-pilih`} />
          </label>
        )}
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
    </div>
  );
}
