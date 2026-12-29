/**
 * BsJualModal (BSK-T11, spec §8) — Jual BS: membuat **Pesanan BS** dari barang BS terpilih di Stok BS.
 *
 * Pop-up baku (`FormModal`), tiga bagian: (1) pelanggan (pemilih toko `GET /customer-picker`), (2) barang terpilih
 * dikelompokkan per produk — karung selalu utuh (qty tetap), roll BS utuh atau jumlah yard, (3) harga per kg/yard dari
 * `GET /bs/harga`, total, cara bayar (daftar yang dipakai checkout), kirim/ambil + tanggal.
 * Simpan → konfirmasi "Buat Pesanan BS Rp {total} untuk {pelanggan} di {PT}?" (N5) → `POST /sales-orders`
 * (`quality_class: "bs"`, baris `purchase_mode: "roll"`, `rounding_choice: "exact_whole"`, `Idempotency-Key` per niat).
 * Yard sebagian = potong roll: hanya pemegang `order.exact_cut` (input yard tersembunyi tanpanya; roll dijual utuh); baris itu memakai
 * `rounding_choice: "exact_cut"` (karung/roll utuh tetap `exact_whole`). Batas yard = `qty` baris Stok BS (tanpa jumlah dipesan; server
 * tetap memeriksa sisa bebas). Tombol Simpan bukan `submit` form: Enter di kotak cari toko tidak boleh membuat pesanan. Aturan lain (pelanggan menerima BS, harga > 0, jumlah = Σ berat karung) dijaga server; galatnya `{code, message}` tampil
 * apa adanya lewat `apiErrorText`. Harga kosong memblokir Simpan di layar (server juga 409 `HARGA_BS_KOSONG`).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import useSyaratPesanan from "../../../hooks/useSyaratPesanan";
import { PajakPesanan, TerminPesanan } from "../../pos/SyaratPesanan";
import { ShoppingCart } from "lucide-react";
import FormModal from "../../../components/FormModal";
import FilterChips from "../../../components/FilterChips";
import TokoPicker from "../../crm/picker/TokoPicker";
import CheckoutPaymentDestination from "../../pos/CheckoutPaymentDestination";
import useIntentKey from "../../../hooks/useIntentKey";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty, todayWib } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import PilihAlamatKirim from "../../crm/alamat/PilihAlamatKirim";
import { alamatSiapKirim } from "../../../utils/alamatPelanggan";
import { TEKS_BEDA_PT, buatPesananBs, hargaBs, ptTunggal } from "./bsApi";
import KNDatePicker from "../../../components/KNDatePicker";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

const CARA = [{ key: "kirim", label: "Kirim" }, { key: "ambil", label: "Ambil sendiri" }];
const angka = (v) => (String(v ?? "").trim() === "" ? NaN : parseDecimal(v));
const bulat2 = (n) => Math.round(Number(n) * 100) / 100;

/** Barang → baris per produk: `{product_id, nama, unit, rows: [{r, ambil, take}], jumlah}`. Roll BS tanpa yard = utuh (take 0). */
export function kelompokkan(items, yard) {
  const per = new Map();
  for (const r of items) {
    if (!per.has(r.product_id)) per.set(r.product_id, { product_id: r.product_id, nama: r.produk || "", unit: r.unit, rows: [], jumlah: 0 });
    const g = per.get(r.product_id);
    const isi = r.bentuk !== "karung" ? String(yard[r.id] ?? "").trim() : "";
    const sebagian = isi !== "";
    const take = sebagian ? angka(isi) : 0;
    const ambil = sebagian ? take : Number(r.qty || 0);
    g.rows.push({ r, ambil, take, sebagian, salah: sebagian && (!Number.isFinite(take) || !(take > 0) || take > Number(r.qty || 0)) });
    g.jumlah = bulat2(g.jumlah + (Number.isFinite(ambil) ? ambil : 0));
  }
  return [...per.values()];
}

export default function BsJualModal({ open, onClose, entityId = "", items = [], perms = {}, onDone }) {
  const bolehPotong = can(perms, "order", "exact_cut");   // yard sebagian = potong roll (server: `order.exact_cut` + `exact_cut`)
  const pt = ptTunggal(items, entityId);
  const namaPt = items[0]?.pt || "PT aktif";
  const [toko, setToko] = useState(null);
  const [alamat, setAlamat] = useState("");
  const [yard, setYard] = useState({});
  const [harga, setHarga] = useState({ key: "", peta: {}, galat: "" });
  const [bayar, setBayar] = useState({ method: "", account: "" });
  const [cara, setCara] = useState("kirim");
  const [tgl, setTgl] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [muatHarga, setMuatHarga] = useState(0);
  const kunci = useIntentKey("bsjual");
  const jalan = useRef(false);
  const syarat = useSyaratPesanan({ customerId: toko?.id || "", entityId: pt, aktif: open && Boolean(pt) });   // PP-10 — termin & PPN menurut tokonya

  const idsKey = items.map((r) => r.id).join(",");
  const grup = useMemo(() => kelompokkan(items, bolehPotong ? yard : {}), [items, yard, bolehPotong]);
  const jumlahKey = grup.map((g) => `${g.product_id}:${g.jumlah}`).join(",");
  useEffect(() => {
    if (open) { setToko(null); setAlamat(""); setYard({}); setBayar({ method: "", account: "" }); setCara("kirim"); setTgl(""); setGalat(""); }
  }, [open, idsKey]);

  // Harga muat ulang tiap pelanggan, barang, atau JUMLAHNYA berganti: harga khusus bisa punya jumlah minimum, dan server menghitungnya dari jumlah ini.
  const kunciHarga = toko && pt ? `${toko.id}|${pt}|${jumlahKey}|${muatHarga}` : "";
  useEffect(() => {
    if (!open || !kunciHarga) return undefined;
    let batal = false;
    const jeda = setTimeout(() => {
      hargaBs(toko.id, grup, pt).then((d) => { if (!batal) setHarga({ key: kunciHarga, peta: d?.harga || {}, galat: "" }); })
        .catch((e) => { if (!batal) setHarga({ key: kunciHarga, peta: {}, galat: apiErrorText(e, "Harga BS belum bisa dimuat.") }); });
    }, harga.key ? 300 : 0);   // yard yang sedang diketik tidak memanggil server tiap huruf
    return () => { batal = true; clearTimeout(jeda); };
  }, [open, kunciHarga]);   // eslint-disable-line react-hooks/exhaustive-deps

  const alamatKurang = cara === "kirim" && Boolean(toko) && !alamatSiapKirim(toko, alamat);   // G2-A — ambil sendiri tidak butuh alamat
  const hargaSiap = Boolean(kunciHarga) && harga.key === kunciHarga && !harga.galat;
  const hargaDari = (pid) => (hargaSiap ? harga.peta[pid] : null);
  const kosong = (pid) => hargaSiap && (!hargaDari(pid) || hargaDari(pid).kosong || !(Number(hargaDari(pid).harga) > 0));
  const total = grup.reduce((s, g) => s + g.jumlah * Number(hargaDari(g.product_id)?.harga || 0), 0);
  const salahYard = grup.some((g) => g.rows.some((x) => x.salah));
  const adaKosong = grup.some((g) => kosong(g.product_id));
  const tglLalu = cara === "kirim" && tgl && tgl < todayWib();
  const bisa = Boolean(pt) && items.length > 0 && Boolean(toko) && !alamatKurang && hargaSiap && !adaKosong && !salahYard && (cara === "kirim" || Boolean(tgl)) && !tglLalu && !syarat.kurang;

  async function simpan() {
    if (jalan.current) return;
    setGalat("");
    if (!pt) { setGalat(TEKS_BEDA_PT); return; }
    if (!toko) { setGalat("Pilih pelanggan dulu."); return; }
    if (grup.some((g) => g.rows.some((x) => x.salah))) { setGalat("Jumlah yard roll tidak sah atau melebihi sisa roll."); return; }
    if (cara === "ambil" && !tgl) { setGalat("Isi tanggal ambil."); return; }
    if (!bisa) return;
    const ya = await askConfirm({
      title: "Buat Pesanan BS?", confirmLabel: "Buat Pesanan BS", testId: "bs-jual-confirm",
      message: `Buat Pesanan BS Rp ${formatQty(total)} untuk ${toko.name} di ${namaPt}?`,
    });
    if (!ya) return;
    const payload = {
      customer_id: toko.id, shipping_address_id: cara === "kirim" ? alamat : "", shipment_policy: "allow_partial_shipment", entity_id: pt,
      order_discount_percent: 0, quality_class: "bs", order_type: "regular",
      fulfillment_method: cara, pickup_date: cara === "ambil" ? tgl : "", delivery_date: cara === "kirim" ? tgl : "",
      ...syarat.kirim(),
      payment_method_code: bayar.method, receiving_account_id: bayar.method ? bayar.account : "",
      items: grup.map((g) => ({
        product_id: g.product_id, quantity: g.jumlah, unit: g.unit, discount_percent: 0,
        purchase_mode: "roll", roll_lines: g.rows.map((x) => ({ roll_id: x.r.id, take_qty: x.take })),
        rounding_choice: g.rows.some((x) => x.sebagian) ? "exact_cut" : "exact_whole", target_quantity: g.jumlah,
        harga_dilihat: Number(hargaDari(g.product_id)?.harga || 0),   // PG-770 — berubah sesudah jendela dibuka → server menolak dan menyebutnya
      })),
    };
    jalan.current = true; setSibuk(true);
    try {
      const o = await kunci.send(payload, (k) => buatPesananBs(payload, k));
      onDone?.(o);
    } catch (e) {
      if (["HARGA_BERUBAH", "SYARAT_BERUBAH"].includes(e?.response?.data?.detail?.code)) { setMuatHarga((n) => n + 1); syarat.muatUlang(); }   // yang baru tampil; pemesannya menekan lagi
      setGalat(apiErrorText(e, "Pesanan BS belum bisa dibuat."));
    } finally { jalan.current = false; setSibuk(false); }
  }

  const ubahYard = (id, v) => setYard((y) => ({ ...y, [id]: v }));
  return (
    <FormModal open={open} onClose={onClose} title="Jual BS (Pesanan BS)" icon={ShoppingCart} testId="bs-jual-modal" size="md"
      subtitle="Barang BS dijual lewat Pesanan BS, terpisah dari pesanan reguler."
      busy={sibuk} error={galat || harga.galat}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={onClose} disabled={sibuk} data-testid="bs-jual-batal">Batal</button>
          <button type="button" className="primary-button" onClick={simpan} disabled={sibuk || !bisa} data-testid="bs-jual-simpan">Buat Pesanan BS</button>
        </div>)}>
      <div className="grid gap-3">
        {!pt && <p className="notice-bar" role="alert" data-testid="bs-jual-beda-pt"><span>{TEKS_BEDA_PT}</span></p>}
        <section className="grid gap-1" data-testid="bs-jual-langkah-1">
          <h3 className="text-fs-13 font-bold">1. Pelanggan</h3>
          {pt ? <TokoPicker entityId={pt} value={toko} onPick={setToko} onClear={() => setToko(null)} testId="bs-jual-toko" />
            : <p className="text-fs-12 text-kn-text-2">Pelanggan dipilih setelah barang berasal dari satu PT.</p>}
        </section>

        <section className="grid gap-1.5" data-testid="bs-jual-langkah-2">
          <h3 className="text-fs-13 font-bold">2. Barang</h3>
          {grup.map((g) => {
            const h = hargaDari(g.product_id);
            return (
              <div key={g.product_id} className="rounded-md border border-kn-divider p-2" data-testid={`bs-jual-grup-${g.product_id}`}>
                <p className="flex flex-wrap items-center justify-between gap-2 text-fs-13">
                  <b>{g.nama || "—"}</b>
                  <span data-testid={`bs-jual-jumlah-${g.product_id}`}>{formatQty(g.jumlah)} {g.unit}</span>
                </p>
                <ul className="mt-1 grid gap-1">
                  {g.rows.map(({ r, salah }) => (
                    <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 text-fs-12" data-testid={`bs-jual-barang-${r.id}`}>
                      <span><b>{r.nomor}</b> · {formatQty(r.qty)} {r.unit}{r.bentuk === "karung" ? " · karung utuh" : ""}</span>
                      {r.bentuk !== "karung" && bolehPotong && (
                        <label className="flex items-center gap-1">Yard
                          <DecimalInput className="field !w-24" placeholder="utuh" value={yard[r.id] ?? ""} invalid={salah}
                            data-testid={`bs-jual-yard-${r.id}`} onChange={(v) => ubahYard(r.id, v)} />
                        </label>)}
                    </li>))}
                </ul>
                {g.rows.some((x) => x.salah) && <p className="mt-1 text-fs-12 text-kn-danger-text" role="alert">Jumlah yard harus lebih dari 0 dan tidak melebihi sisa roll (melebihi sisa roll ditolak).</p>}
                {toko && hargaSiap && (kosong(g.product_id)
                  ? <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid={`bs-jual-harga-kosong-${g.product_id}`}>Harga belum ada untuk pelanggan ini — isi dulu di Daftar Harga PT.</p>
                  : <p className="mt-1 text-fs-12 text-kn-text-2" data-testid={`bs-jual-harga-${g.product_id}`}>Rp {formatQty(h.harga)} per {h.satuan || g.unit} · subtotal Rp {formatQty(g.jumlah * h.harga)}</p>)}
              </div>);
          })}
        </section>

        <section className="grid gap-2" data-testid="bs-jual-langkah-3">
          <h3 className="text-fs-13 font-bold">3. Harga dan pembayaran</h3>
          <p className="rounded-md bg-kn-neutral-soft px-2.5 py-1.5 text-fs-13" data-testid="bs-jual-total">
            Total <b>{kunciHarga && !hargaSiap && !harga.galat ? "dihitung…" : `Rp ${formatQty(total)}`}</b> <span className="text-fs-12 text-kn-text-2">({syarat.tanpaPpn ? "tanpa PPN" : "sebelum pajak; angka akhir ada di pesanan"})</span>
          </p>
          {toko && <TerminPesanan s={syarat} testId="bs-jual-termin" />}
          {toko && <PajakPesanan s={syarat} testId="bs-jual-ppn" />}
          {pt && <CheckoutPaymentDestination entityId={pt} value={bayar} onChange={setBayar} />}
          <FilterChips testId="bs-jual-cara" ariaLabel="Cara serah" value={cara} onChange={(k) => { setCara(k || "kirim"); setTgl(""); }} options={CARA} />
          <label className="grid gap-1 text-fs-12">{cara === "ambil" ? "Tanggal ambil (wajib)" : "Tanggal kirim (boleh kosong)"}
            <KNDatePicker value={tgl} min={cara === "kirim" ? todayWib() : undefined} data-testid="bs-jual-tgl" onChange={(v) => setTgl(v || "")} />
          </label>
          {cara === "kirim" && toko && (
            <div className="grid gap-1"><span className="text-fs-12">Alamat kirim</span>
              <PilihAlamatKirim customer={toko} value={alamat} onChange={setAlamat} onCustomer={setToko} testId="bs-jual-kirim" selectTestId="bs-jual-alamat" />
            </div>)}
          {tglLalu && <p className="text-fs-12 text-kn-danger-text" role="alert">Tanggal kirim tidak boleh di masa lalu.</p>}
        </section>
      </div>
    </FormModal>
  );
}
