/**
 * MkoPoBahan (T-26) — tanda "PO bahan belum dibuat" pada order "Beli bahan lalu proses" dan formulir untuk membuatnya lagi.
 * Keadaan dan sebabnya dihitung server (`po_bahan_belum`); menekan dua kali tidak pernah membuat dua PO.
 */
import { useEffect, useState } from "react";
import { ShoppingCart } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { formatQty, isMasked } from "../../../utils/formatters";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import { Isian } from "../daftarBagian";

/** Kabar sesudah order dibuat dari halaman lain: "" bila bahannya sudah dipesan atau memang tidak dibeli. */
export const kabarPoBahan = (order) => (order?.po_bahan_belum
  ? `${order.mko_number} sudah dibuat, tetapi PO bahannya belum. ${order.po_bahan_belum.sebab} Buka ordernya di Order Makloon, lalu tekan Buat PO bahan.` : "");

export default function MkoPoBahan({ order, boleh, onDone }) {
  const [buka, setBuka] = useState(false);
  const p = order.po_bahan_belum;
  if (!p) return null;
  return (
    <section data-testid="mko-po-bahan">
      <div className="notice-bar warning">
        <div className="min-w-0 flex-1">
          <p><b>PO bahan belum dibuat.</b> {formatQty(order.material_qty)} {order.material_unit} {order.material_name} belum dipesan ke pemasok.</p>
          <p data-testid="mko-po-bahan-sebab">{p.sebab}</p>
        </div>
      </div>
      {boleh && !p.sedang && (
        <div className="mt-2"><Button kecil jenis="utama" icon={ShoppingCart} testId="mko-po-bahan-buat" onClick={() => setBuka(true)}>Buat PO bahan</Button></div>
      )}
      {buka && <PoBahanModal order={order} isian={p.isian} onClose={() => setBuka(false)} onDone={(o) => { setBuka(false); onDone(o); }} />}
    </section>
  );
}

function PoBahanModal({ order, isian, onClose, onDone }) {
  const [f, setF] = useState({ supplier_id: isian.supplier_id || "", supplier_name: isian.supplier_name || "",
    material_price: isMasked(isian.material_price) ? isian.material_price : Number(isian.material_price) ? teksBaku(isian.material_price) : "",
    expected_delivery_date: isian.expected_delivery_date || "" });
  const [pemasok, setPemasok] = useState([]);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  useEffect(() => {
    axios.get(`${API}/suppliers`).then((r) => setPemasok((Array.isArray(r.data) ? r.data : []).filter((s) => (s.status || "active") === "active")))
      .catch((e) => setGalat(apiErrorText(e, "Daftar pemasok gagal dimuat.")));
  }, []);
  // Pemasok semula tetap terbaca walau tidak ada lagi di daftar pemasok aktif: server yang menjelaskan kenapa ia tidak bisa dipakai.
  const pilihan = [...pemasok.map((s) => ({ value: s.id, label: s.name })),
    ...(f.supplier_id && !pemasok.some((s) => s.id === f.supplier_id) ? [{ value: f.supplier_id, label: f.supplier_name || "Pemasok semula" }] : [])];

  const kirim = async () => {
    if (sibuk) return;
    if (!f.supplier_id) { setGalat("Pilih pemasok bahannya dulu."); return; }
    setGalat(""); setSibuk(true);
    try {
      const { data } = await axios.post(`${API}/makloon-orders/${order.id}/material-po`, { ...f,
        material_price: isMasked(f.material_price) ? null : parseDecimal(f.material_price) || 0 });   // tersamar = pakai harga semula
      if (data.po_bahan_belum) setGalat(data.po_bahan_belum.sebab); else onDone(data);
    } catch (e) { setGalat(apiErrorText(e, "PO bahan gagal dibuat.")); } finally { setSibuk(false); }
  };

  return (
    <FormModal open onClose={onClose} size="md" icon={ShoppingCart} testId="mko-po-bahan-modal" busy={sibuk} error={galat}
      title="Buat PO bahan" subtitle={`${formatQty(order.material_qty)} ${order.material_unit} ${order.material_name}, untuk ${order.mko_number}`}
      onSubmit={kirim} submitLabel="Buat PO" submitTestId="mko-po-bahan-simpan">
      <div className="grid gap-3 sm:grid-cols-2">
        <Isian label="Pemasok" className="sm:col-span-2">
          <KNSelect data-testid="mko-po-bahan-pemasok" className="field" value={f.supplier_id} placeholder="Pilih pemasok" searchable options={pilihan}
            onValueChange={(v) => setF((x) => ({ ...x, supplier_id: v, supplier_name: pilihan.find((s) => s.value === v)?.label || "" }))} />
        </Isian>
        <Isian label={`Harga beli per ${order.material_unit}`}>
          <MoneyInput testId="mko-po-bahan-harga" value={f.material_price} onChange={(v) => setF((x) => ({ ...x, material_price: v }))}
            hint="Kosong = memakai kontrak atau harga terakhir pemasoknya" />
        </Isian>
        <Isian label="Perkiraan datang"><KNDatePicker data-testid="mko-po-bahan-datang" value={f.expected_delivery_date} onChange={(v) => setF((x) => ({ ...x, expected_delivery_date: v }))} /></Isian>
      </div>
    </FormModal>
  );
}
