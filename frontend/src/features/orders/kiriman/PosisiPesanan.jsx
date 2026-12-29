/**
 * PosisiPesanan (C6) — barang satu pesanan sampai mana: dipesan, terkirim, dan sisanya. Satu tampilan untuk rincian pesanan (komputer dan HP),
 * perjalanan pesanan, daftar pesanan, dan rincian pengiriman. Angkanya dari server (`services/posisi_kirim.py`); di sini tidak ada hitungan.
 *
 *   <PosisiPesanan posisi />   tiga angka, bilah, keadaannya, dan tiap barang
 *   <Kirimannya posisi />      satu baris per surat jalan, untuk yang tidak membuka surat jalan gudang
 *   <TandaKirim posisi />      satu baris ringkas: "2 dari 5 roll terkirim"
 */
import StatusBadge from "../../../components/StatusBadge";
import { AngkaSebaris } from "../../../components/Kotak";
import { formatDateShort, formatQty } from "../../../utils/formatters";

const KECIL = "text-fs-12 text-kn-text-2 max-sm:text-fs-14";      // di HP keterangan paling kecil 14
const NADA = { diterima: "success", jalan: "info", gagal: "danger" };
const satuan = (x) => (x?.jumlah || []).map((j) => `${formatQty(j.qty)} ${j.unit}`.trim()).join(" + ");
/** Roll di depan, yard atau kg di bawahnya. Rollnya belum diketahui: jumlahnya yang di depan. */
export const sebutPosisi = (x) => (x?.roll ? [`${formatQty(x.roll)} roll`, satuan(x)] : [satuan(x) || "0 roll", ""]);
const besar = (x) => (x?.jumlah || []).reduce((s, j) => s + Number(j.qty || 0), 0);
const ada = (x) => Boolean(x?.roll) || besar(x) > 0;
/** Panjang tiap ruas: jumlah roll, atau jumlah satuannya bila ada ruas yang rollnya belum diketahui. */
const porsi = (bagian) => (bagian.every((b) => b.roll) ? (b) => b.roll : besar);

function Bilah({ bagian, tinggi = "h-3", testId }) {
  const n = porsi(bagian);
  return (
    <span className={`flex w-full gap-0.5 ${tinggi}`} aria-hidden="true" data-testid={testId}>
      {bagian.map((b) => <span key={b.kunci} title={`${b.label}: ${sebutPosisi(b)[0]}`} className={`kn-posisi kn-posisi-${b.kunci}`} style={{ flex: `${n(b)} 1 0` }} />)}
    </span>
  );
}

const kalimat = (bagian) => bagian.map((b) => `${b.label} ${sebutPosisi(b)[0]}`).join(", ");
const dari = (x) => { const [a, b] = [x.terkirim, x.dipesan]; return a.roll && b.roll ? `${formatQty(a.roll)} dari ${formatQty(b.roll)} roll` : !ada(a) && b.roll ? `0 dari ${formatQty(b.roll)} roll` : `${satuan(a) || "0"} dari ${satuan(b)}`; };

/** Sebagian sudah berangkat dan masih ada sisanya. */
export const bertandaKirim = (posisi) => Boolean(posisi && ada(posisi.terkirim) && ada(posisi.belum_terkirim));

/** Tanda di daftar: hanya untuk pesanan yang baru sebagian berangkat. `selalu` = juga saat semuanya sudah atau belum berangkat (rincian pengiriman).
 *  `singkat` = di sel tabel, sesudah lencana "Dikirim": "5 dari 12 roll" sebaris. */
export function TandaKirim({ posisi, selalu = false, singkat = false, sebut = "", testId }) {
  if (!posisi?.bagian?.length || !(selalu || bertandaKirim(posisi))) return null;
  const dua = [{ kunci: "jalan", label: "Terkirim", ...posisi.terkirim }, { kunci: "gudang", label: "Sisa", ...posisi.belum_terkirim }].filter(ada);      // bilahnya kecil: dua ruas saja
  const sisa = ada(posisi.belum_terkirim) ? `, sisa ${sebutPosisi(posisi.belum_terkirim)[0]}` : "";
  if (singkat) return (
    <span className="ml-1.5 text-fs-12 tabular-nums text-kn-text" data-testid={testId} title={kalimat(posisi.bagian)}><span className="mr-1.5 inline-flex w-10 align-middle"><Bilah bagian={dua} tinggi="h-2" /></span>{dari(posisi)}</span>);
  return (
    <span className="inline-flex max-w-full items-center gap-2 text-fs-12 text-kn-text max-sm:text-fs-14" data-testid={testId} title={kalimat(posisi.bagian)}>
      <span className="w-14 shrink-0"><Bilah bagian={dua} tinggi="h-2" /></span>
      <span className="min-w-0 truncate tabular-nums">{sebut}{dari(posisi)} terkirim{selalu ? sisa : ""}</span>
    </span>
  );
}

export function Kirimannya({ posisi, testId = "posisi-kiriman" }) {
  if (!posisi?.kiriman?.length) return null;
  return (
    <ol className="divide-y divide-kn-divider" data-testid={testId} aria-label="Yang sudah dibuatkan surat jalan">
      {posisi.kiriman.map((k) => (
        <li key={k.id} className="flex items-start justify-between gap-3 py-2 text-fs-14" data-testid={`${testId}-${k.ke}`}>
          <span className="min-w-0">
            <span className="block font-semibold text-kn-text">Pengiriman ke-{k.ke}: {k.roll ? `${formatQty(k.roll)} roll` : k.qty_text}</span>
            <span className={`block ${KECIL}`}>{[k.shipment_no, formatDateShort(k.pada), k.pengangkut || k.gudang].filter(Boolean).join(", ")}</span>
            <span className={`block ${KECIL}`}>{k.barang.map((b) => `${b.product_name} ${b.roll ? `${formatQty(b.roll)} roll` : `${formatQty(b.qty)} ${b.unit}`}`).join(", ")}</span>
          </span>
          <StatusBadge className="shrink-0" tone={NADA[k.kunci] || "neutral"} label={k.label} />
        </li>))}
    </ol>
  );
}

export default function PosisiPesanan({ posisi, testId = "posisi-pesanan" }) {
  if (!posisi?.bagian?.length) return null;
  const angka = (nama, x, kunci, awas) => { const [nilai, ket] = sebutPosisi(x); return { nama, nilai, ket, awas, testId: `${testId}-${kunci}` }; };
  const { bagian, barang = [] } = posisi;
  return (
    <div className="grid grid-cols-1 gap-3" data-testid={testId}>
      <AngkaSebaris className="!grid-cols-3" items={[angka("Dipesan", posisi.dipesan, "dipesan"), angka("Terkirim", posisi.terkirim, "terkirim"), angka("Sisa", posisi.belum_terkirim, "sisa")]} />
      <div className="grid gap-2">
        <Bilah bagian={bagian} testId={`${testId}-bilah`} />
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-fs-14" data-testid={`${testId}-bagian`}>
          {bagian.map((b) => { const [utama, kecil] = sebutPosisi(b); return (
            <li key={b.kunci} className="flex items-start gap-1.5" data-testid={`${testId}-${b.kunci}`}>
              <span aria-hidden="true" className={`mt-1.5 h-3 w-3 shrink-0 kn-posisi kn-posisi-${b.kunci}`} />
              <span><span className="text-kn-text">{b.label} <b className="tabular-nums">{utama}</b></span>{kecil && <span className={`block tabular-nums ${KECIL}`}>{kecil}</span>}</span>
            </li>); })}
        </ul>
      </div>
      {barang.length > 1 && (
        <ul className="divide-y divide-kn-divider border-t border-kn-divider" data-testid={`${testId}-barang`}>
          {barang.map((b) => (
            <li key={b.product_id} className="grid gap-1 py-2 text-fs-14" data-testid={`${testId}-barang-${b.product_id}`}>
              <span className="flex items-baseline justify-between gap-3"><span className="min-w-0 truncate font-medium text-kn-text" title={b.product_name}>{b.product_name || "Barang tanpa nama"}</span>
                <span className="shrink-0 tabular-nums text-kn-text">{dari(b)}</span></span>
              <Bilah bagian={b.bagian} tinggi="h-1.5" />
              <span className={KECIL}>{kalimat(b.bagian)}</span>
            </li>))}
        </ul>)}
    </div>
  );
}
