/**
 * G1-H — harga pokok satu barang di formulirnya, dan jalan ke sana dari layar yang tertahan karena harga pokoknya kosong.
 *
 * HPP nyata terbentuk dari pembelian dan tidak bisa diketik. Selama belum ada, orang yang boleh mengubah produk dan melihat harga
 * pokok bisa mengisi "HPP perkiraan": hanya untuk menilai order dan memperkirakan laba, tidak dijurnal, dan berhenti dipakai begitu
 * ada harga PO, kontrak, atau penerimaan.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import MoneyInput from "../../components/MoneyInput";
import StatusBadge from "../../components/StatusBadge";
import { canCurrent } from "../../config/roles";
import { formatCurrency } from "../../utils/formatters";

const bolehLihat = () => canCurrent("nominal", "harga_pokok");
export const bolehIsiHpp = () => canCurrent("product", "update") && bolehLihat();
/** Label kecil untuk angka yang dihitung dari HPP perkiraan. */
export const TandaPerkiraan = ({ testId }) => <StatusBadge tone="warning" label="perkiraan" testId={testId} />;

/** `nilai` undefined = belum diubah; formulir hanya mengirimnya bila `onChange` pernah dipanggil. */
export default function HargaPokok({ productId, nilai, onChange, onTerbaca }) {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    let hidup = true;
    setInfo(null);
    if (productId && bolehLihat()) {
      axios.get(`${API}/products/${productId}/hpp-perkiraan`).then((r) => { if (hidup) { setInfo(r.data); onTerbaca?.(r.data.hpp_perkiraan ?? null); } }).catch(() => {});
    }
    return () => { hidup = false; };
  }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!info) return null;
  const satuan = info.satuan ? ` / ${info.satuan}` : "";
  return (
    <section className="grid grid-cols-1 gap-3 rounded-lg border border-kn-divider p-3 sm:grid-cols-2" data-testid="hpp-kotak">
      <div>
        <p className="field-label">Harga pokok (HPP)</p>
        <p className="text-fs-14 font-semibold tabular-nums text-kn-text" data-testid="hpp-nyata">{info.hpp > 0 ? `${formatCurrency(info.hpp)}${satuan}` : "Belum ada"}</p>
        <p className="mt-0.5 text-fs-12 text-kn-text-2">Terbentuk dari harga PO saat barang diterima, tidak bisa diketik.</p>
      </div>
      {(info.boleh_isi || info.hpp_perkiraan > 0) && (
        <div>
          <p className="field-label flex flex-wrap items-center gap-1.5">HPP perkiraan{satuan} <TandaPerkiraan /></p>
          {info.boleh_isi
            ? <MoneyInput testId="hpp-perkiraan" aria-label="HPP perkiraan" placeholder="0" value={nilai ?? (info.hpp_perkiraan || "")} onChange={onChange} />
            : <p className="text-fs-14 tabular-nums text-kn-text-2" data-testid="hpp-perkiraan-lama">{formatCurrency(info.hpp_perkiraan)}</p>}
          {info.oleh && <p className="mt-0.5 text-fs-12 text-kn-text-2">Diisi {info.oleh}.</p>}
        </div>
      )}
      <p className="text-fs-12 text-kn-text-2 sm:col-span-2" data-testid="hpp-keterangan">{info.keterangan}</p>
    </section>
  );
}

/** Buka formulir barang itu di Produk & varian. */
export async function bukaHppPerkiraan({ product_id: productId, template_id: templateId }) {
  const induk = templateId || (await axios.get(`${API}/products/${productId}`)).data?.template_id;
  window.dispatchEvent(new CustomEvent("kn-open-catalog", { detail: { templateId: induk, productId, ubah: true } }));
}

/** Tombol ke isiannya, atau siapa yang bisa mengisinya. `bahan` = {product_id, template_id, pengisi} dari server. */
export function IsiHppPerkiraan({ bahan, onBuka, testId = "isi-hpp" }) {
  if (!bahan?.product_id) return null;
  if (!bolehIsiHpp()) {
    return <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`${testId}-pengisi`}>{bahan.pengisi ? `Yang bisa mengisinya: ${bahan.pengisi}.` : "Minta pemegang izin harga pokok mengisinya di Master Produk."}</p>;
  }
  return <Button kecil className="mt-2" testId={testId} onClick={() => { onBuka?.(); bukaHppPerkiraan(bahan); }}>Isi HPP perkiraan</Button>;
}
