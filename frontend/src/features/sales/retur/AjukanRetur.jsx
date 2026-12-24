/**
 * AjukanRetur — SATU form mengajukan retur jual untuk komputer dan HP (G6-C, keputusan 8 gelombang besar).
 * Urutan: pesanan → barang dan jumlah → alasan (satu untuk semua, atau per barang) → foto sekali → permintaan toko → cara barang
 * kembali. Sisanya diisi sistem; kondisi, nilai, dan nasib barang diputuskan penyetuju dan QC.
 *
 * Satu kali simpan = satu retur yang langsung menunggu persetujuan (`POST /sales-returns-form`), jadi kiriman ulang tidak pernah
 * membuat retur ganda. `hp` → lewat antrean: sinyal putus, retur tersimpan di HP dan terkirim sendiri.
 *
 *   <AjukanRetur orderAwal={{id, number}} hp onClose={…} onSaved={({queued, doc, order}) => …} />
 */
import { useEffect, useRef, useState } from "react";
import { RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterChips from "../../../components/FilterChips";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import useIntentKey from "../../../hooks/useIntentKey";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatDate, todayWib } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";
import { offlinePost } from "../../../utils/offlineQueue";
import PilihAlamatKirim from "../../crm/alamat/PilihAlamatKirim";
import FotoRetur from "./FotoRetur";
import PilihPesananRetur from "./PilihPesananRetur";
import PilihRollRetur from "./PilihRollRetur";
import { ISIAN_KOSONG, barangForm, butuhCatatan, kekurangan, pilihanRoll, produkDipilih, susunIsi } from "./ajukanRetur";

const URL_AJUKAN = `${API}/sales-returns-form`;
const LABEL_TANGGAL = { dijemput: "Tanggal dijemput", dikirim_toko: "Perkiraan tanggal dikirim", diantar_sales: "Tanggal diantar" };
const PENANGGUNG = { kn: "KN", pelanggan: "toko" };

const Bagian = ({ judul, keterangan, children }) => (
  <section className="grid min-w-0 gap-2">
    <div><h4 className="text-fs-14 font-bold">{judul}</h4>{keterangan && <p className="text-fs-12 text-kn-text-2">{keterangan}</p>}</div>
    {children}
  </section>
);

export default function AjukanRetur({ orderAwal = null, hp = false, onClose, onSaved }) {
  const [order, setOrder] = useState(orderAwal);
  const [form, setForm] = useState(null);
  const [toko, setToko] = useState(null);
  const [f, setF] = useState(ISIAN_KOSONG);
  const [galatMuat, setGalatMuat] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const minta = useRef(0);
  const niat = useIntentKey("retur");
  const set = (p) => setF((s) => ({ ...s, ...p }));

  const muat = async (o, roll = null) => {
    const ke = ++minta.current;
    setOrder(o); setForm(null); setToko(null); setF(ISIAN_KOSONG); setGalat(""); setGalatMuat("");
    try {
      const { data: isi } = await axios.get(`${API}/sales-returns-form/pesanan/${o.id}`);
      if (ke !== minta.current) return;   // jawaban pesanan yang sudah diganti
      const data = { ...isi, rolls: barangForm(isi) };
      const dipindai = roll && data.rolls.find((r) => r.roll_id === roll.roll_id);
      setForm(data); setToko(data.customer);
      setF({ ...ISIAN_KOSONG, address_id: data.address_id || "", wish: data.wishes.length === 1 ? data.wishes[0].value : "",
        pilih: dipindai ? { [dipindai.roll_id]: pilihanRoll(dipindai, roll.cara) } : {} });
    } catch (e) { if (ke === minta.current) setGalatMuat(apiErrorText(e, "Barang di pesanan ini gagal dimuat.")); }
  };
  useEffect(() => {
    if (orderAwal) muat(orderAwal);
    return () => { minta.current += 1; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const gantiPesanan = () => { minta.current += 1; setOrder(null); setForm(null); setF(ISIAN_KOSONG); setGalat(""); setGalatMuat(""); };

  const kurang = kekurangan(f, form, toko);
  const produk = produkDipilih(f, form);
  const perBarang = produk.length > 1 && !f.alasanSama;
  const alasanOpsi = (form?.reasons || []).map((a) => ({ value: a.value, label: a.label }));
  const ongkir = (nilai) => {
    const a = form?.reasons.find((x) => x.value === nilai);
    return a ? <p className="text-fs-12 text-kn-text-2">Ongkir retur ditanggung {PENANGGUNG[a.ongkir_ditanggung] || a.ongkir_ditanggung}.</p> : null;
  };
  const pilihAlasan = (nilai, ubah, id, label, kosong = "Pilih alasan") => (
    <KNSelect className="field" value={nilai} onValueChange={(v) => ubah(v || "")} options={alasanOpsi} placeholder={kosong} aria-label={label} data-testid={id} />);

  const simpan = async () => {
    if (sibuk || kurang.length) return;
    const { isi, baris } = susunIsi(f, form);
    setSibuk(true); setGalat("");
    try {
      const r = hp ? await offlinePost(URL_AJUKAN, isi, { label: `Retur ${form.order.number}`, baris })
        : await niat.send(isi, (k) => moneyPost(URL_AJUKAN, isi, k));
      onSaved?.({ queued: !!r.queued, doc: r.queued ? null : r.data, order: form.order });
    } catch (e) {
      setGalat(/quota/i.test(e?.name || "") ? "Sinyal terputus dan memori HP untuk menyimpan foto sudah penuh. Kurangi fotonya, atau coba lagi saat ada sinyal."
        : apiErrorText(e, "Retur belum terkirim."));
    } finally { setSibuk(false); }
  };

  const kaki = ({ tutup }) => (
    <div className="grid gap-2">
      {form && kurang.length > 0 && <p className="text-fs-12 text-kn-text-2" data-testid="retur-kurang">Belum diisi: {kurang.join(", ")}</p>}
      <div className="kn-modal-actions">
        <Button onClick={tutup} disabled={sibuk} testId="retur-batal">Batal</Button>
        <Button jenis="utama" onClick={simpan} sibuk={sibuk} disabled={kurang.length > 0} testId="retur-simpan">Ajukan retur</Button>
      </div>
    </div>);

  return (
    <FormModal open icon={RotateCcw} title="Ajukan retur" subtitle={form ? "" : "Pilih pesanan yang barangnya dikembalikan"} testId="retur-form" onClose={onClose}
      busy={sibuk} error={galat} footer={kaki} dirty={Object.keys(f.pilih).length > 0 || f.foto.length > 0 || !!f.alasan || !!f.notes.trim()}>
      {!order ? <PilihPesananRetur hp={hp} onPilih={muat} /> : (
        <div className="grid min-w-0 gap-5">
          <div className="flex items-center justify-between gap-3" data-testid="retur-pesanan-terpilih">
            <div className="min-w-0">
              <p className="truncate text-fs-14 font-semibold">{form?.order.customer_name || order.customer_name || "Pesanan"}</p>
              <p className="text-fs-12 text-kn-text-2">{form?.order.number || order.number}</p>
            </div>
            <Button jenis="teks" kecil onClick={gantiPesanan} disabled={sibuk} testId="retur-ganti-pesanan">Ganti pesanan</Button>
          </div>
          <ErrorNotice message={galatMuat} onRetry={() => muat(order)} testId="retur-muat-galat" />
          {!form && !galatMuat && <LoadingLine text="Memuat barang yang sudah dikirim…" />}
          {form && (
            <>
              {(form.window.blocked || !form.window.within) && (
                <p className="notice-bar warning" data-testid="retur-batas">
                  Batas retur pesanan ini sudah lewat{form.window.deadline ? ` (${formatDate(form.window.deadline)})` : ""}. Tetap bisa diajukan: penyetuju menulis alasannya saat menyetujui.
                </p>)}
              <Bagian judul="Barang yang dikembalikan">
                <PilihRollRetur form={form} f={f} hp={hp} onPilih={(pilih) => set({ pilih })} pilihAlasan={pilihAlasan}
                  alasan={perBarang ? (p) => (
                    <div className="grid gap-1 border-t border-kn-divider px-3 py-2">
                      <span className="field-label">Alasan</span>
                      {pilihAlasan(f.alasanProduk[p.product_id] || "", (v) => set({ alasanProduk: { ...f.alasanProduk, [p.product_id]: v } }), `retur-alasan-${p.product_id}`, `Alasan ${p.product_name}`)}
                      {ongkir(f.alasanProduk[p.product_id])}
                    </div>) : null} />
              </Bagian>
              <Bagian judul="Alasan">
                {!perBarang && pilihAlasan(f.alasan, (v) => set({ alasan: v }), "retur-alasan", "Alasan retur")}
                {!perBarang && ongkir(f.alasan)}
                {produk.length > 1 && (
                  <label className="flex min-h-[44px] cursor-pointer items-center gap-2 text-fs-13 sm:min-h-[28px]">
                    <input type="checkbox" className="h-5 w-5 shrink-0 sm:h-4 sm:w-4" checked={f.alasanSama} data-testid="retur-alasan-sama"
                      onChange={(e) => set({ alasanSama: e.target.checked, ...(e.target.checked ? {} : { alasanProduk: Object.fromEntries(produk.map((p) => [p.product_id, f.alasan])) }) })} />
                    Alasan sama untuk semua barang
                  </label>)}
              </Bagian>
              <Bagian judul={form.photo_min > 0 ? "Foto barang" : "Foto barang (boleh kosong)"} keterangan="Satu kali untuk semua barang di retur ini.">
                <FotoRetur foto={f.foto} onChange={(foto) => set({ foto })} maks={form.photo_max} hp={hp} />
              </Bagian>
              <Bagian judul="Permintaan toko">
                {form.wishes.length ? <FilterChips className="chips-isian" testId="retur-minta" ariaLabel="Permintaan toko" value={f.wish} onChange={(wish) => set({ wish })}
                  options={form.wishes.map((w) => ({ key: w.value, label: w.label }))} />
                  : <p className="notice-bar warning" data-testid="retur-minta-kosong">Kebijakan retur toko ini tidak menerima ganti barang maupun nota kredit, jadi retur belum bisa diajukan. Ubah dulu di Kebijakan Retur.</p>}
              </Bagian>
              <Bagian judul="Cara barang kembali">
                <FilterChips className="chips-isian" testId="retur-cara" ariaLabel="Cara barang kembali" value={f.cara}
                  onChange={(cara) => set({ cara, date: form.methods.find((m) => m.value === cara)?.date || "" })}
                  options={form.methods.map((m) => ({ key: m.value, label: m.label }))} />
                {f.cara === "dijemput" && <PilihAlamatKirim customer={toko} value={f.address_id} onChange={(address_id) => set({ address_id })} onCustomer={setToko} testId="retur-alamat" />}
                {f.cara && (
                  <label className="grid gap-1 sm:max-w-xs">
                    <span className="field-label">{LABEL_TANGGAL[f.cara] || "Tanggal"}</span>
                    <KNDatePicker value={f.date} onChange={(v) => set({ date: v || "" })} min={todayWib()} clearable={false} data-testid="retur-tanggal" />
                  </label>)}
              </Bagian>
              <label className="grid gap-1">
                <span className="field-label">{butuhCatatan(f, form) ? "Catatan (tulis alasannya)" : "Catatan (boleh kosong)"}</span>
                <textarea className="textarea" rows={2} maxLength={500} value={f.notes} onChange={(e) => set({ notes: e.target.value })} data-testid="retur-catatan" />
              </label>
            </>)}
        </div>)}
    </FormModal>
  );
}
