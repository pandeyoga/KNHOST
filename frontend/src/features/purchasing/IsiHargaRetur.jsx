/** PP-07 — harga beli retur yang belum diketahui, diisi di rinciannya. Isiannya hanya bagi yang boleh mengisi harga (`purchase_return.update`, dan
 *  harganya tampil untuk akunnya); selain itu tertulis siapa yang ditunggu. Server memeriksa lagi (`POST /purchase-returns/{id}/price`). */
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import MoneyInput from "../../components/MoneyInput";
import { apiErrorText } from "../../utils/apiError";
import { teksBaku } from "../../utils/decimalInput";
import { Bagian, Isian } from "./daftarBagian";
import { barisIsiHarga, teksHargaBelum } from "./hargaRetur";

export default function IsiHargaRetur({ ret, bolehIsi, onSaved }) {
  const baris = barisIsiHarga(ret);
  const [isi, setIsi] = useState({});
  const [petunjuk, setPetunjuk] = useState({});
  const [ubah, setUbah] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const kunci = `${ret.id}|${baris.map((it) => `${it.line}:${it.harga_belum_diisi ? "" : it.price}`).join(",")}`;
  useEffect(() => {
    setIsi(Object.fromEntries(baris.filter((it) => !it.harga_belum_diisi).map((it) => [it.line, teksBaku(it.price)])));
    setPetunjuk({}); setUbah(false); setGalat("");
    if (!bolehIsi) return undefined;
    let hidup = true;
    // Sesudah returnya dibuat bisa saja barangnya dibeli lagi: harga itu ditawarkan, tetap boleh diganti.
    baris.filter((it) => it.harga_belum_diisi).forEach((it) => axios.get(`${API}/purchase-returns/price`, { params: { product_id: it.product_id, supplier_id: ret.supplier_id, po_id: ret.po_id || "", entity_id: ret.entity_id } })
      .then(({ data }) => {
        if (!hidup || !(Number(data?.price) > 0) || data.unit !== it.unit) return;
        setIsi((x) => ({ [it.line]: teksBaku(data.price), ...x })); setPetunjuk((x) => ({ ...x, [it.line]: data.note }));
      }).catch(() => {}));   // tanpa petunjuk harganya tetap bisa diketik
    return () => { hidup = false; };
  }, [kunci, bolehIsi]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!baris.length && !ret.harga_belum_diisi) return null;
  if (!bolehIsi) return ret.harga_belum_diisi ? <p className="text-fs-13 text-kn-warning-text" data-testid="return-price-waiting">{teksHargaBelum(ret, true)}. Returnya sudah tercatat; Anda tidak perlu mengisi apa pun.</p> : null;
  if (!baris.length) return null;
  if (!ret.harga_belum_diisi && !ubah) return <Button jenis="teks" testId="return-price-edit" onClick={() => setUbah(true)}>Ubah harga yang diisi</Button>;

  async function simpan() {
    if (baris.some((it) => !(Number(isi[it.line]) > 0))) { setGalat("Isi harga semua barang di bawah ini dulu."); return; }
    setSibuk(true); setGalat("");
    try {
      const { data } = await axios.post(`${API}/purchase-returns/${ret.id}/price`, { prices: baris.map((it) => ({ line: it.line, price: Number(isi[it.line]) })) });
      await onSaved?.(data);
    } catch (e) { setGalat(apiErrorText(e, "Harganya belum tersimpan. Coba lagi.")); } finally { setSibuk(false); }
  }
  return (
    <Bagian garis judul={ret.harga_belum_diisi ? "Harga beli belum diisi" : "Ubah harga beli"} testId="return-price-form"
      ket="Harga belinya tidak ada di PO mana pun. Isi harga per satuan, tanpa PPN; sesudah itu returnya bisa disetujui.">
      <div className="space-y-2">
        {baris.map((it) => (
          <Isian key={it.line} label={`${it.sku || it.product_name}, per ${it.unit}`}>
            <MoneyInput testId={`return-price-${it.line}`} aria-label={`Harga beli ${it.sku || it.product_name}`} value={isi[it.line] ?? ""} onChange={(v) => setIsi((x) => ({ ...x, [it.line]: v }))}
              className="field w-full sm:!w-56" placeholder="harga beli" />
            {petunjuk[it.line] && <span className="mt-1 block text-fs-12 text-kn-text-2">{petunjuk[it.line]}</span>}
          </Isian>
        ))}
        {galat && <p className="text-fs-13 text-kn-danger-text" data-testid="return-price-error" role="alert">{galat}</p>}
        <Button jenis="utama" testId="return-price-save" sibuk={sibuk} onClick={simpan}>Simpan harga</Button>
      </div>
    </Bagian>
  );
}
