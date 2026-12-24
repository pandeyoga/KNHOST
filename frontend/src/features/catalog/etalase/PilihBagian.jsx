/**
 * PilihBagian (G5-B, S5) — di form barang: barang ini ikut di bagian sorotan mana saja (PT yang sedang dipilih). Isi, urutan,
 * dan masa tayangnya diatur di Penjualan › Sorotan Etalase.
 *
 *   const sorotan = usePilihBagian(product?.id, boleh);   <PilihBagian sorotan={sorotan} />   await sorotan.simpan(id);
 */
import { useEffect, useRef, useState } from "react";
import KNMultiSelect from "../../../components/KNMultiSelect";
import { apiErrorText } from "../../../utils/apiError";
import { ambilBagian, aturBarang } from "./etalaseApi";

const kunci = (daftar) => daftar.map((x) => x.value).sort().join(",");

export function usePilihBagian(productId, boleh) {
  const [k, setK] = useState({ opsi: null, nilai: [], galat: "" });
  const awal = useRef("");
  useEffect(() => {
    if (!boleh) return undefined;
    let hidup = true;
    ambilBagian().then((d) => {
      if (!hidup) return;
      const susun = d.bagian.filter((b) => b.jenis !== "terlaris");
      const opsi = susun.map((b) => ({ value: b.id, label: b.nama }));
      const nilai = susun.filter((b) => b.barang.some((x) => x.product_id === productId)).map((b) => ({ value: b.id, label: b.nama }));
      awal.current = kunci(nilai);
      setK({ opsi, nilai, galat: "" });
    }).catch((e) => { if (hidup) setK({ opsi: null, nilai: [], galat: apiErrorText(e, "Bagian sorotan tidak bisa dimuat.") }); });
    return () => { hidup = false; };
  }, [productId, boleh]);
  return { ...k, boleh, pilih: (nilai) => setK((c) => ({ ...c, nilai })),
    simpan: async (id) => { if (k.opsi && kunci(k.nilai) !== awal.current) await aturBarang(id, k.nilai.map((x) => x.value)); } };
}

export default function PilihBagian({ sorotan }) {
  if (!sorotan.boleh) return null;
  return (
    <div data-testid="variant-sorotan">
      <span className="field-label">Sorotan etalase</span>
      {sorotan.galat ? <p className="text-fs-12 text-kn-text-2">{sorotan.galat}</p> : (
        <KNMultiSelect label="Bagian sorotan" semua={sorotan.opsi ? "Tidak disorot" : "Memuat…"} value={sorotan.nilai} onChange={sorotan.pilih}
          options={sorotan.opsi || []} emptyText="Belum ada bagian sorotan" testId="variant-sorotan-pilih" />
      )}
    </div>
  );
}
