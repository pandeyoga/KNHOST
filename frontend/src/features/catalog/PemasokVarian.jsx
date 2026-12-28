import { useEffect, useState } from "react";
import KNSelect from "../../components/KNSelect";
import { ASAL_PILIHAN, kodeApi, labelPemasokKode, pemasokDiVarian } from "./kodeProduk";

const ASAL_MASTER = { local: "lokal", import: "impor" };

/**
 * VP-1 (U01) — pemasok varian yang akan dibuat, dipakai "Buat kombinasi" dan "SKU baru". Hanya untuk artikel yang pemasoknya di
 * varian; artikel lama tidak menampilkan apa pun. Satu pemasok dan pemasok lain belum dibuka → hanya disebutkan.
 *
 * `pilihan` = `{ supplier_id, identitas, asal, kode }` ({} = belum dipilih); server tetap memutuskan boleh tidaknya.
 */
export function usePemasokVarian(template) {
  const daftar = template?.pemasok || [];
  const perlu = pemasokDiVarian(template);
  const [pilihan, setPilihan] = useState(() => (daftar.length === 1 ? { ...daftar[0] } : {}));
  // Tanpa izin melihat pemasok, daftarnya tidak dikirim: server memakai satu-satunya pemasok, atau menolak dengan alasannya.
  const terlihat = Array.isArray(template?.pemasok);
  return {
    perlu, terlihat, pilihan, setPilihan, kurang: perlu && terlihat && !pilihan.supplier_id ? "Pilih pemasok varian ini." : "",
    isi: perlu && pilihan.supplier_id ? { supplier_id: pilihan.supplier_id, ...(pilihan.asal ? { asal: pilihan.asal } : {}) } : {},
  };
}

export default function PemasokVarian({ template, pemasok, testId = "varian-pemasok" }) {
  const { perlu, terlihat, pilihan, setPilihan } = pemasok;
  const daftar = template.pemasok || [];
  const bolehLain = !!template.pemasok_lain_boleh || !daftar.length;
  const [lain, setLain] = useState([]);
  useEffect(() => {
    if (!perlu || !terlihat || !bolehLain) return undefined;
    let hidup = true;
    kodeApi.pemasokPerIdentitas(template.pt_pendaftar, true)
      .then((rows) => { if (hidup) setLain(rows.filter((s) => (s.status || "active") === "active")); }).catch(() => { if (hidup) setLain([]); });
    return () => { hidup = false; };
  }, [perlu, terlihat, bolehLain, template.pt_pendaftar]);
  if (!perlu) return null;
  if (!terlihat) return <p data-testid={`${testId}-tersembunyi`} className="text-fs-12 text-kn-text-2">Varian dibuat untuk pemasok artikel ini. Memilih pemasok lain memerlukan izin “Lihat pemasok barang”.</p>;
  if (!bolehLain && daftar.length === 1) return <p data-testid={`${testId}-satu`} className="text-fs-12 text-kn-text-2">Pemasok: <b className="text-kn-text">{daftar[0].nama}</b></p>;
  const milik = new Set(daftar.map((p) => p.identitas));
  const semua = [...daftar, ...lain.filter((s) => !milik.has(s.identitas)).map((s) => ({
    supplier_id: s.id, identitas: s.identitas, nama: labelPemasokKode(s), kode: s.kode_singkat || "", asal: ASAL_MASTER[s.origin_type] || "", baru: true }))];
  return <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
    <label className="space-y-1 text-fs-12 font-semibold">Pemasok *<KNSelect data-testid={testId} className="field" searchable value={pilihan.supplier_id || ""} placeholder="— pilih pemasok —"
      options={semua.map((p) => ({ value: p.supplier_id, label: p.nama }))} onValueChange={(v) => setPilihan({ ...(semua.find((p) => p.supplier_id === v) || {}) })} /></label>
    {pilihan.baru && <label className="space-y-1 text-fs-12 font-semibold">Asal barang *<KNSelect data-testid={`${testId}-asal`} className="field" value={pilihan.asal || ""} placeholder="— Lokal / Impor —"
      options={ASAL_PILIHAN} onValueChange={(v) => setPilihan((p) => ({ ...p, asal: v }))} /></label>}
  </div>;
}
