/**
 * MkoPoBahan (T-26) — tanda "PO bahan belum dibuat" pada order "Beli bahan lalu proses": PO-nya gagal, ditolak, atau dibatalkan. Bisa
 * dibuat lagi, atau menautkan PO yang sudah dibuat sendiri (hanya ditawarkan bila ada yang cocok).
 * Keadaan dan sebabnya dihitung server (`po_bahan_belum`); menekan dua kali tidak pernah membuat dua PO. `isian` null = tidak tampil untuk
 * akun ini: yang dikosongkan memakai isian semula.
 */
import { useEffect, useState } from "react";
import { Link2, ShoppingCart } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { formatDate, formatDecimal, formatQty, isMasked } from "../../../utils/formatters";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import StatusBadge from "../../../components/StatusBadge";
import { Isian } from "../daftarBagian";

/** Kabar sesudah order dibuat dari halaman lain: "" bila bahannya sudah dipesan atau memang tidak dibeli. */
export const kabarPoBahan = (order) => (order?.po_bahan_belum
  ? `${order.mko_number} sudah dibuat, tetapi PO bahannya belum. ${order.po_bahan_belum.sebab} Buka ordernya di Order Makloon, lalu tekan Buat PO bahan.` : "");

export default function MkoPoBahan({ order, boleh, onDone }) {
  const [buka, setBuka] = useState("");
  const [calon, setCalon] = useState([]);   // PO yang sudah dibuat sendiri dan cocok
  const p = order.po_bahan_belum;
  const bisa = Boolean(p && boleh && !p.sedang);
  useEffect(() => {
    if (!bisa) { setCalon([]); return undefined; }
    let live = true;
    axios.get(`${API}/makloon-orders/${order.id}/material-po/candidates`).then((r) => { if (live) setCalon(r.data?.items || []); })
      .catch(() => { if (live) setCalon([]); });   // tanpa izin melihat PO: tombol Tautkan tidak ditawarkan
    return () => { live = false; };
  }, [bisa, order.id, order.updated_at]);
  if (!p) return null;
  return (
    <section data-testid="mko-po-bahan">
      <div className="notice-bar warning">
        <div className="min-w-0 flex-1">
          <p><b>PO bahan belum dibuat.</b> {formatQty(order.material_qty)} {order.material_unit} {order.material_name} belum dipesan ke pemasok.</p>
          <p data-testid="mko-po-bahan-sebab">{p.sebab}</p>
        </div>
      </div>
      {bisa && (
        <div className="mt-2 flex flex-wrap gap-2">
          <Button kecil jenis="utama" icon={ShoppingCart} testId="mko-po-bahan-buat" onClick={() => setBuka("buat")}>Buat PO bahan</Button>
          {calon.length > 0 && <Button kecil icon={Link2} testId="mko-po-bahan-taut" onClick={() => setBuka("taut")}>Tautkan PO yang sudah ada</Button>}
        </div>
      )}
      {buka === "buat" && <PoBahanModal order={order} isian={p.isian} onClose={() => setBuka("")} onDone={(o) => { setBuka(""); onDone(o); }} />}
      {buka === "taut" && <TautkanModal order={order} calon={calon} onClose={() => setBuka("")} onDone={(o) => { setBuka(""); onDone({ ...o, ditautkan: true }); }} />}
    </section>
  );
}

/** Daftar PO bahan yang bisa dipakai, satu dipilih (jendela Tautkan dan langkah Bahan di Wizard). */
export function PilihanPo({ calon, pilih, onPilih, testId, lain = "" }) {
  return (
    <div className="divide-y divide-kn-row border-y border-kn-row" role="radiogroup" aria-label="PO bahan">
      {calon.map((c) => (
        <label key={c.id} className="flex min-h-touch cursor-pointer items-start gap-3 py-2 text-fs-14" data-testid={`${testId}-${c.id}`}>
          <input type="radio" name={testId} className="mt-1 h-4 w-4 accent-kn-action" checked={pilih === c.id} onChange={() => onPilih(c.id)} />
          <span className="min-w-0 flex-1"><b>{c.po_number}</b>{c.supplier_name ? `, ${c.supplier_name}` : ""}{c.dari ? `, dari ${c.dari} yang dibatalkan` : ""}
            <span className="block text-fs-12 text-kn-text-2">{[`${formatQty(c.quantity)} ${c.unit} akan datang`, c.warehouse_name, `dibuat ${formatDate(c.created_at)}`].filter(Boolean).join(", ")}</span></span>
          <StatusBadge domain="purchase_order" status={c.status} />
        </label>
      ))}
      {lain && (
        <label className="flex min-h-touch cursor-pointer items-center gap-3 py-2 text-fs-14" data-testid={`${testId}-baru`}>
          <input type="radio" name={testId} className="h-4 w-4 accent-kn-action" checked={!pilih} onChange={() => onPilih("")} />{lain}
        </label>
      )}
    </div>
  );
}

function TautkanModal({ order, calon, onClose, onDone }) {
  const [pilih, setPilih] = useState(calon.length === 1 ? calon[0].id : "");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const kirim = async () => {
    if (sibuk) return;
    if (!pilih) { setGalat("Pilih PO-nya dulu."); return; }
    setGalat(""); setSibuk(true);
    try {
      const { data } = await axios.post(`${API}/makloon-orders/${order.id}/material-po`, { po_id: pilih });
      if (data.po_bahan_belum) setGalat(data.po_bahan_belum.sebab); else onDone(data);
    } catch (e) { setGalat(apiErrorText(e, "PO gagal ditautkan.")); } finally { setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" icon={Link2} testId="mko-po-taut-modal" busy={sibuk} error={galat}
      title="Tautkan PO yang sudah ada" subtitle={`Untuk ${order.mko_number}: ${formatQty(order.material_qty)} ${order.material_unit} ${order.material_name}`}
      onSubmit={kirim} submitLabel="Tautkan" submitTestId="mko-po-taut-simpan">
      <p className="mb-2 text-fs-14 text-kn-text-2">Yang tampil hanya PO barang ini yang masih akan datang, cukup jumlahnya, dan tidak dipakai order lain.</p>
      <PilihanPo calon={calon} pilih={pilih} onPilih={setPilih} testId="mko-po-taut" />
    </FormModal>
  );
}

function PoBahanModal({ order, isian: semula, onClose, onDone }) {
  const tertutup = !semula;   // tidak tampil untuk akun ini
  const isian = semula || {};
  const hargaAwal = isMasked(isian.material_price) ? isian.material_price : Number(isian.material_price) ? teksBaku(isian.material_price) : "";
  const [f, setF] = useState({ supplier_id: isian.supplier_id || "", supplier_name: isian.supplier_name || "", material_price: hargaAwal,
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
    if (!f.supplier_id && !tertutup) { setGalat("Pilih pemasok bahannya dulu."); return; }
    setGalat(""); setSibuk(true);
    try {
      const harga = isMasked(f.material_price) || (tertutup && f.material_price === "") ? null : parseDecimal(f.material_price) || 0;   // tidak tampil = pakai harga semula
      const { data } = await axios.post(`${API}/makloon-orders/${order.id}/material-po`, { ...f, material_price: harga });
      if (data.po_bahan_belum) setGalat(data.po_bahan_belum.sebab); else onDone(data);
    } catch (e) { setGalat(apiErrorText(e, "PO bahan gagal dibuat.")); } finally { setSibuk(false); }
  };

  return (
    <FormModal open onClose={onClose} size="md" icon={ShoppingCart} testId="mko-po-bahan-modal" busy={sibuk} error={galat}
      title="Buat PO bahan" subtitle={`${formatQty(order.material_qty)} ${order.material_unit} ${order.material_name}, untuk ${order.mko_number}`}
      onSubmit={kirim} submitLabel="Buat PO" submitTestId="mko-po-bahan-simpan">
      <div className="grid gap-3 sm:grid-cols-2">
        <Isian label="Pemasok" className="sm:col-span-2">
          <KNSelect data-testid="mko-po-bahan-pemasok" className="field" value={f.supplier_id} placeholder={tertutup ? "Pemasok semula" : "Pilih pemasok"} searchable options={pilihan}
            onValueChange={(v) => setF((x) => ({ ...x, supplier_id: v, supplier_name: pilihan.find((s) => s.value === v)?.label || "",
              // Harga dari catatan pemasok semula tidak ikut ke pemasok lain; dikosongkan = dicari server dari pemasok barunya.
              ...(isian.sumber_harga && x.material_price === hargaAwal ? { material_price: v === isian.supplier_id ? hargaAwal : "" } : isian.sumber_harga && !x.material_price && v === isian.supplier_id ? { material_price: hargaAwal } : {}) }))} />
        </Isian>
        <Isian label={`Harga beli per ${order.material_unit}`}>
          <MoneyInput testId="mko-po-bahan-harga" value={f.material_price} onChange={(v) => setF((x) => ({ ...x, material_price: v }))}
            hint={tertutup ? "Kosong = memakai harga semula" : Number(isian.diskon) > 0 && f.material_price === hargaAwal ? `Diskon ${formatDecimal(isian.diskon)}% dari sumber harganya ikut, selama harganya tidak diubah` : "Kosong = memakai kontrak atau harga terakhir pemasoknya"} />
        </Isian>
        <Isian label="Perkiraan datang"><KNDatePicker data-testid="mko-po-bahan-datang" value={f.expected_delivery_date} onChange={(v) => setF((x) => ({ ...x, expected_delivery_date: v }))} /></Isian>
      </div>
    </FormModal>
  );
}
