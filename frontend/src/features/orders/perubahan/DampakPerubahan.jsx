/**
 * Sebelum → sesudah + dampak satu permintaan perubahan. Dipakai saat mengisi (jawaban pratinjau) dan saat memutus (dokumen
 * permintaan), jadi pengusul dan penyetuju membaca hal yang sama.
 */
import { ArrowRight } from "lucide-react";
import KNSelect from "../../../components/KNSelect";
import { formatCurrency, formatDate, formatQty, isMasked } from "../../../utils/formatters";
import { daftarNama, LABEL_AKSI } from "./perubahanApi";

const EPS = 0.005;
const nol = (v) => isMasked(v) ? false : Math.abs(Number(v) || 0) < EPS;
const berarah = (v) => (isMasked(v) ? formatCurrency(v) : `${Number(v) > 0 ? "+" : Number(v) < 0 ? "−" : ""}${formatCurrency(Math.abs(Number(v) || 0))}`);
const warna = (v) => (isMasked(v) || nol(v) ? "text-kn-text" : Number(v) > 0 ? "text-kn-success-text" : "text-kn-danger-text");
const sisi = (s) => `${formatQty(s.quantity)} ${s.unit} × ${formatCurrency(s.price)}${Number(s.discount_percent) > 0 ? `, diskon ${formatQty(s.discount_percent)}%` : ""}`;
const isiKepala = (c, v) => (!v || v === "—" ? "kosong" : /_date$/.test(c.field) ? formatDate(v) : c.field.endsWith("percent") ? `${formatQty(v)}%` : String(v));
const NOTA = { debit_note: "Nota Debit", credit_note: "Nota Kredit" };

const isiBaris = (c, v) => (c.field === "price" ? formatCurrency(v) : typeof v === "number" ? `${formatQty(v)}${c.field.endsWith("percent") ? "%" : ""}` : String(v ?? ""));

/** Pratinjau dan dokumen tersimpan → satu bentuk. */
export const dampakOf = (d) => ({
  baris: d.lines || [], kepala: (d.changes || []).filter((c) => !c.product_id),
  hargaSaja: d.lines?.length ? [] : (d.changes || []).filter((c) => c.product_id && c.field !== "city_release"),
  before: d.before || {}, after: d.after || {}, delta: d.impact?.delta ?? 0,
  stok: d.stock || d.stock_impact || {}, hasilKota: d.city_result || [], bayar: d.payment || d.payment_impact || null, nota: d.invoice || d.invoice_impact || null,
  retur: d.returned_notes || [],
  penyetuju: d.approvers || [], menunggu: Boolean(d.requires_approval), nilai: d.changes_value !== false, sebab: d.explain || [],
});

function BarisUbah({ judul, ke, sebelum, sesudah, kanan, testId }) {
  return (
    <li className="flex items-start justify-between gap-3 border-b border-kn-divider py-2 last:border-0" data-testid={testId}>
      <div className="min-w-0">
        <p className="text-fs-13 font-semibold text-kn-text">{judul}{ke && <><ArrowRight size={12} className="mx-1 inline text-kn-action" aria-label="menjadi" />{ke}</>}</p>
        <p className="text-fs-12 tabular-nums text-kn-text-2">
          {sebelum}{sebelum && sesudah && <ArrowRight size={11} className="mx-1 inline" aria-label="menjadi" />}<span className="text-kn-text">{sesudah}</span>
        </p>
      </div>
      {kanan}
    </li>
  );
}

const Fakta = ({ judul, testId, children }) => (
  <div className="grid gap-0.5 border-b border-kn-divider py-2 last:border-0 sm:grid-cols-[120px_1fr] sm:gap-3" data-testid={testId}>
    <dt className="text-fs-12 text-kn-text-2">{judul}</dt><dd className="min-w-0 space-y-0.5 text-fs-13 text-kn-text">{children}</dd>
  </div>
);

function kalimatStok(b) {
  const s = b.unit || "";
  const bagian = [
    Number(b.released) > EPS && `${formatQty(b.released)} ${s} dilepas`,
    Number(b.reserved_more) > EPS && `${formatQty(b.reserved_more)} ${s} dicadangkan`,
    Number(b.waiting) > EPS && `${formatQty(b.waiting)} ${s} menunggu ${b.waiting_lot ? "persetujuan lot dari toko" : "barang tersedia"}`,
  ].filter(Boolean);
  return bagian.length ? bagian.join(", ") : `tetap ${formatQty(b.held_after)} ${s}`;
}

const barisPesan = (baris, saran = {}) => baris.map((b) => <p key={b.product_id}>{b.message}{saran[b.product_id] ? ` ${saran[b.product_id]}` : ""}</p>);

/** Roll yang dipegang di kota lain sesudah alamat/cara kirim berubah. Diambil sendiri: pasti dilepas, jadi diperingatkan
 *  sebelum disimpan (kalimatnya dari server). Dikirim: pengguna yang memilih. Sesudah berlaku: yang benar-benar terjadi. */
function KotaLain({ k, hasil, saran, onPilih }) {
  if (hasil.length > 0) return <div data-testid="dampak-kota-hasil">{barisPesan(hasil)}</div>;
  if (k.pickup) return <div className="notice-bar warning" role="status" data-testid="dampak-kota-lain"><div className="space-y-1">{barisPesan(k.lines, saran)}</div></div>;
  const isi = k.lines.map((b) => `${b.product_name} ${formatQty(b.quantity)} ${b.unit} di ${b.cities.join(", ")}`).join("; ");
  return (
    <div data-testid="dampak-kota-lain">
      <p>{isi}.</p>
      {onPilih && k.can_choose ? (
        <div className="mt-1 sm:max-w-sm">
          <KNSelect className="field" data-testid="dampak-kota-pilih" aria-label="Barang yang dipegang di kota lain" value={k.choice} onValueChange={onPilih}
            options={[{ value: "lepas", label: `Lepas, cari stok di ${k.city}` }, { value: "pegang", label: "Tetap dipegang" }]} />
        </div>
      ) : <p className="text-kn-text-2" data-testid="dampak-kota-putusan">{k.choice === "lepas" ? `Dilepas, lalu dicari stok di ${k.city}.` : "Tetap dipegang untuk pesanan ini."}</p>}
    </div>
  );
}

export default function DampakPerubahan({ data, onPilihKota, testId = "dampak" }) {
  if (!data) return null;
  const d = dampakOf(data);
  const kota = d.stok.other_city;
  // jadi ambil sendiri: angka barang itu sudah disebut lengkap di peringatan kota lain, ditambah stok yang ada di luar kota ambil
  const diKota = (b) => Boolean(kota?.pickup) && kota.lines.some((x) => x.product_id === b.product_id);
  const stok = (d.stok.lines || []).filter((b) => !diKota(b));
  const saran = Object.fromEntries((d.stok.lines || []).filter((b) => diKota(b) && Number(b.waiting) > EPS && b.stock_elsewhere?.length)
    .map((b) => [b.product_id, `Stok di kota lain: ${b.stock_elsewhere.map((x) => `${x.city} ${formatQty(x.qty)} ${b.unit}`).join(", ")}.`]));
  return (
    <div data-testid={testId}>
      <ul data-testid={`${testId}-perubahan`}>
        {d.kepala.map((c) => <BarisUbah key={c.field} testId={`${testId}-${c.field}`} judul={c.label} sebelum={isiKepala(c, c.from)} sesudah={isiKepala(c, c.to)} />)}
        {d.baris.map((b) => (
          <BarisUbah key={b.product_id} testId={`${testId}-baris-${b.product_id}`} judul={b.to_product_name || b.action === "ubah" ? b.product_name : `${LABEL_AKSI[b.action] || ""} ${b.product_name}`}
            ke={b.to_product_name} sebelum={b.before ? sisi(b.before) : ""} sesudah={b.after ? sisi(b.after) : ""}
            kanan={nol(b.delta) ? null : <span className={`shrink-0 text-fs-13 font-semibold tabular-nums ${warna(b.delta)}`}>{berarah(b.delta)}</span>} />))}
        {d.hargaSaja.map((c, i) => <BarisUbah key={`${c.product_id}-${c.field}-${i}`} judul={`${c.product_name}: ${c.label}`}
          sebelum={isiBaris(c, c.from)} sesudah={isiBaris(c, c.to)} />)}
      </ul>
      {d.nilai && (
        <div className="my-2 grid grid-cols-3 gap-2 rounded-md bg-kn-neutral-soft p-2.5" data-testid={`${testId}-nilai`}>
          {[["Sekarang", formatCurrency(d.before.grand_total)], ["Sesudah", formatCurrency(d.after.grand_total)], ["Selisih", berarah(d.delta), warna(d.delta)]].map(([l, v, w]) => (
            <div key={l} className="min-w-0"><p className="text-fs-12 text-kn-text-2">{l}</p><p className={`text-fs-14 font-semibold tabular-nums ${w || "text-kn-text"}`}>{v}</p></div>))}
          {Number(d.after.ppn_amount) > 0 && <p className="col-span-3 text-fs-12 text-kn-text-2">Nilai pesanan sesudah diskon dan PPN.</p>}
        </div>)}
      <dl>
        {stok.length > 0 && <Fakta judul="Stok" testId={`${testId}-stok`}>
          {stok.map((b) => <p key={b.product_id}>{b.product_name}: {kalimatStok(b)}{b.city_note ? <span className="text-kn-text-2">. {b.city_note}</span> : null}</p>)}</Fakta>}
        {kota && <Fakta judul="Barang di kota lain" testId={`${testId}-kota`}><KotaLain k={kota} hasil={d.hasilKota} saran={saran} onPilih={onPilihKota} /></Fakta>}
        {d.retur.length > 0 && <Fakta judul="Barang diretur" testId={`${testId}-retur`}>{d.retur.map((b) => <p key={b}>{b}</p>)}</Fakta>}
        {d.nota && <Fakta judul="Faktur" testId={`${testId}-faktur`}>
          <p>{NOTA[d.nota.note_kind] || "Nota"} {formatCurrency(d.nota.note_amount)} terbit otomatis{d.nota.number ? ` untuk faktur ${d.nota.number}` : ""}.</p></Fakta>}
        {d.nilai && d.bayar && (Number(d.bayar.paid) > 0 || isMasked(d.bayar.paid)) && <Fakta judul="Pembayaran" testId={`${testId}-bayar`}>
          <p>Sudah dibayar {formatCurrency(d.bayar.paid)}. {Number(d.bayar.overpaid_after) > 0
            ? `Lebih bayar ${formatCurrency(d.bayar.overpaid_after)}, Finance diberi tahu.` : `Sisa tagihan menjadi ${formatCurrency(d.bayar.due_after)}.`}</p></Fakta>}
        <Fakta judul="Persetujuan" testId={`${testId}-persetujuan`}>
          <p>{d.menunggu ? `Disetujui oleh ${daftarNama(d.penyetuju) || "Manajer"}.` : "Tidak perlu, langsung berlaku."}</p></Fakta>
      </dl>
    </div>
  );
}
