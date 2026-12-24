/**
 * PecahKiriman (G4-A) — membagi barang satu pesanan ke beberapa kiriman, masing-masing dengan alamat, tanggal, dan kurirnya
 * sendiri. Satu komponen untuk checkout (komputer & HP) dan rincian pesanan.
 *
 * `terkunci` = id kiriman yang barangnya sudah mulai disiapkan gudang: tampil, tidak bisa diubah.
 */
import { Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import PilihAlamatKirim from "../../crm/alamat/PilihAlamatKirim";
import { formatQty, todayWib } from "../../../utils/formatters";
import { angka, isiSisanya, MAKS_KIRIMAN, sisaBarang, tambahKiriman } from "../../../utils/rencanaKirim";
import TempatAmbil from "../TempatAmbil";
import KurirOngkir from "./KurirOngkir";

const CARA = [{ value: "kirim", label: "Dikirim" }, { value: "ambil", label: "Ambil sendiri" }];

function Kartu({ k, i, barang, sisa, kiriman, setKiriman, customer, onCustomer, lokasi, ekspedisi, dikunci, testId }) {
  const ubah = (isi) => setKiriman(kiriman.map((x) => (x.kunci === k.kunci ? { ...x, ...isi } : x)));
  const adaSisa = barang.some((b) => sisa[b.line_id] > 0.005);
  const satuLokasi = lokasi.length === 1 ? lokasi[0].id : "";
  return (
    <section className="grid grid-cols-1 gap-2.5 rounded-lg border border-kn-divider bg-white p-3" data-testid={testId} aria-label={`Kiriman ${i + 1}`}>
      <header className="flex items-center justify-between gap-2">
        <h4 className="text-fs-14 font-semibold text-kn-text">Kiriman {i + 1}</h4>
        {dikunci ? <span className="text-fs-12 text-kn-text-2">Sudah disiapkan gudang</span>
          : kiriman.length > 1 && <IconButton icon={Trash2} label={`Hapus kiriman ${i + 1}`} testId={`${testId}-hapus`}
            onClick={() => setKiriman(kiriman.filter((x) => x.kunci !== k.kunci))} />}
      </header>
      <ul className="grid grid-cols-1 gap-1.5">
        {barang.map((b) => (
          <li key={b.line_id} className="grid grid-cols-[minmax(0,1fr)_132px] items-center gap-2">
            <span className="min-w-0 text-fs-13 text-kn-text">{b.nama}
              <span className="block text-fs-12 text-kn-text-2">dari {formatQty(b.jumlah)} {b.unit}</span></span>
            <DecimalInput value={k.jumlah[b.line_id] ?? ""} suffix={b.unit} disabled={dikunci} placeholder="0" aria-label={`Jumlah ${b.nama} di kiriman ${i + 1}`}
              invalid={angka(k.jumlah[b.line_id]) > 0 && sisa[b.line_id] < -0.005} data-testid={`${testId}-qty-${b.line_id}`}
              onChange={(v) => ubah({ jumlah: { ...k.jumlah, [b.line_id]: v } })} />
          </li>))}
      </ul>
      {!dikunci && adaSisa && (
        <Button kecil className="justify-self-start" testId={`${testId}-sisa`} onClick={() => setKiriman(isiSisanya(barang, kiriman, k.kunci))}>
          Masukkan yang belum dibagi ke sini</Button>)}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="block"><span className="field-label">Cara</span>
          <KNSelect className="field" value={k.cara} options={CARA} disabled={dikunci} data-testid={`${testId}-cara`}
            onValueChange={(v) => ubah({ cara: v, ...(v === "ambil" ? { lokasi_ambil: k.lokasi_ambil || satuLokasi } : {}) })} /></label>
        <label className="block"><span className="field-label">{k.cara === "ambil" ? "Tanggal ambil *" : "Tanggal kirim"}</span>
          <KNDatePicker min={todayWib()} value={k.tanggal} disabled={dikunci} data-testid={`${testId}-tanggal`} onChange={(v) => ubah({ tanggal: v || "" })}
            placeholder={k.cara === "ambil" ? "Pilih tanggal" : "Ikut jadwal gudang"} /></label>
      </div>
      {k.cara === "ambil"
        ? <TempatAmbil lokasi={lokasi} siteId={k.lokasi_ambil} onChange={(v) => ubah({ lokasi_ambil: v })} testId={`${testId}-tempat`} />
        : dikunci ? null : (<>
          <PilihAlamatKirim customer={customer} value={k.address_id} onChange={(v) => ubah({ address_id: v })} onCustomer={onCustomer} testId={`${testId}-alamat`} />
          <KurirOngkir kurir={k.kurir} ongkir={k.ongkir} ekspedisi={ekspedisi} testId={`${testId}-kurir`}
            onKurir={(v) => ubah({ kurir: v })} onOngkir={(v) => ubah({ ongkir: v })} />
        </>)}
    </section>
  );
}

export default function PecahKiriman({ barang, kiriman, setKiriman, customer, onCustomer, lokasi = [], ekspedisi = [], terkunci = [], kurang = [],
  dasar = {}, testId = "pecah" }) {
  const sisa = sisaBarang(barang, kiriman);
  return (
    <div className="grid grid-cols-1 gap-2.5" data-testid={testId}>
      {kiriman.map((k, i) => (
        <Kartu key={k.kunci} k={k} i={i} barang={barang} sisa={sisa} kiriman={kiriman} setKiriman={setKiriman} customer={customer}
          onCustomer={onCustomer} lokasi={lokasi} ekspedisi={ekspedisi} dikunci={Boolean(k.id) && terkunci.includes(k.id)} testId={`${testId}-${i + 1}`} />))}
      {kiriman.length < MAKS_KIRIMAN && (
        <Button icon={Plus} testId={`${testId}-tambah`} onClick={() => setKiriman(tambahKiriman(barang, kiriman, dasar))}>Tambah kiriman</Button>)}
      {kurang.length > 0 && (
        <ul role="alert" className="grid gap-0.5 rounded-md bg-kn-warning-soft px-3 py-2 text-fs-13 text-kn-warning-text" data-testid={`${testId}-kurang`}>
          {kurang.slice(0, 4).map((x) => <li key={x}>{x}</li>)}
          {kurang.length > 4 && <li>dan {kurang.length - 4} lagi.</li>}
        </ul>)}
    </div>
  );
}
