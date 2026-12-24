/** Foto barang untuk SELURUH retur, sekali saja (G6-C). HP: kamera langsung atau galeri. Foto dikecilkan sebelum disimpan. */
import { useState } from "react";
import { Camera, ImagePlus, X } from "lucide-react";
import { IconButton } from "../../../components/Button";
import { siapkanFoto } from "./ajukanRetur";

export default function FotoRetur({ foto, onChange, maks = 10, hp = false }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const tambah = async (e) => {
    const berkas = Array.from(e.target.files || []); e.target.value = "";
    if (!berkas.length) return;
    setSibuk(true); setGalat(foto.length + berkas.length > maks ? `Paling banyak ${maks} foto.` : "");
    const baru = [];
    for (const b of berkas.slice(0, maks - foto.length)) {
      try { baru.push(await siapkanFoto(b, hp)); } catch (err) { setGalat(err.message || "Foto tidak terbaca. Ambil ulang fotonya."); }
    }
    if (baru.length) onChange([...foto, ...baru]);
    setSibuk(false);
  };
  const tombol = (Ikon, teks, id, p = {}) => (
    <label className={`secondary-button cursor-pointer${sibuk ? " opacity-60" : ""}`}>
      <Ikon size={16} aria-hidden="true" /> {teks}
      <input type="file" accept="image/*" className="sr-only" disabled={sibuk} onChange={tambah} data-testid={id} {...p} />
    </label>);
  return (
    <div className="grid gap-2">
      {foto.length > 0 && (
        <div className="flex flex-wrap gap-2" data-testid="retur-foto-daftar">
          {foto.map((x) => (
            <div key={x.id} className="relative">
              <img src={`data:${x.type};base64,${x.data}`} alt={x.name} className="h-24 w-24 sm:h-20 sm:w-20 rounded-md border border-kn-divider object-cover" />
              <IconButton icon={X} kecil label={`Hapus ${x.name}`} className="!absolute right-0 top-0 bg-white" onClick={() => onChange(foto.filter((y) => y.id !== x.id))} testId={`retur-foto-hapus-${x.id}`} />
            </div>))}
        </div>)}
      {foto.length < maks && (
        <div className="flex flex-wrap gap-2">
          {hp && tombol(Camera, sibuk ? "Menyiapkan foto…" : "Ambil foto", "retur-foto-kamera", { capture: "environment" })}
          {tombol(ImagePlus, hp ? "Dari galeri" : sibuk ? "Menyiapkan foto…" : "Pilih foto", "retur-foto-pilih", { multiple: true })}
        </div>)}
      {galat && <p className="text-fs-12 text-kn-danger-text" role="alert" data-testid="retur-foto-galat">{galat}</p>}
    </div>
  );
}
