/**
 * Rincian satu barang: bahan yang sudah ada (stok), yang sedang di mitra, dan yang sudah dipesan, masing-masing setara berapa barang jadi; lalu langkah
 * pengerjaannya. Harga pokoknya tampil "Rp ••••" bagi yang tidak berizin (penyamar di server).
 */
import { useEffect, useState } from "react";
import EmptyState from "../../../../components/EmptyState";
import { AngkaPendukung, Bagian, Kotak } from "../../../../components/Kotak";
import ResponsiveTable from "../../../../components/ResponsiveTable";
import { apiErrorText } from "../../../../utils/apiError";
import { formatCurrency, formatDate, formatQty, isMasked } from "../../../../utils/formatters";
import DocLink from "../../../documents/preview/DocLink";
import { fetchEstimate } from "../makloonApi";

const rp = (v) => (v == null ? null : formatCurrency(v));
const pct = (v) => (v == null ? null : `${formatQty(v)}%`);
/** Faktor ke jadi (4 desimal; `formatQty` hanya 2). */
const faktor = (v) => (v == null ? null : new Intl.NumberFormat("id-ID", { maximumFractionDigits: 4 }).format(v));

function SumberTable({ kunci, label, rows, satuanJadi, perms }) {
  if (!rows.length) return <p className="text-fs-13 text-kn-text-2" data-testid={`estimate-${kunci}-empty`}>{label}: tidak ada.</p>;
  return (
    <Bagian judul={label}>
      <ResponsiveTable testId={`estimate-${kunci}`} rows={rows} rowKey={(b, i) => `${b.product_id}-${b.doc_id || i}`} rowTestId={(b, i) => `estimate-${kunci}-row-${i}`} columns={[
        { key: "name", header: "Bahan", mobile: "title", wrap: true, mobileWrap: true, lebar: 250, render: (b) => (
          <>
            <b>{b.name || b.sku}</b>
            <span className="block text-fs-12 font-normal text-kn-text-2">{b.tahap}{b.number && <>, {b.doc_id && kunci === "di_mitra"
              ? <DocLink docType="makloon_order" docId={b.doc_id} number={b.number} perms={perms} /> : b.number}</>}{b.eta ? `, tiba ${formatDate(b.eta)}` : ""}</span>
            {b.posisi && <span className="block text-fs-12 font-normal text-kn-text-2">{b.posisi}</span>}
            {b.catatan_faktor && <span className="block text-fs-12 font-normal text-kn-warning-text">{b.catatan_faktor}</span>}
          </>) },
        { key: "qty", header: "Jumlah", align: "right", render: (b) => `${formatQty(b.qty)} ${b.satuan}${b.roll ? `, ${b.roll} roll` : ""}` },
        { key: "faktor", header: "Faktor ke jadi", align: "right", render: (b) => faktor(b.faktor) },
        { key: "estimasi_jadi", header: "Perkiraan jadi", align: "right", mobile: "amount", render: (b, i) => <b data-testid={`estimate-${kunci}-jadi-${i}`}>{b.estimasi_jadi == null ? "" : `${formatQty(b.estimasi_jadi)} ${satuanJadi}`}</b> },
        { key: "hpp", header: `Harga pokok per ${satuanJadi || "satuan"}`, align: "right", render: (b, i) => (b.hpp_per_unit == null ? null : <span data-testid={`estimate-${kunci}-hpp-${i}`}>{rp(b.hpp_per_unit)}</span>) },
      ]} />
    </Bagian>
  );
}

export default function RincianSumber({ productId, perms }) {
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [ulang, setUlang] = useState(0);
  useEffect(() => {
    let hidup = true;
    setData(null); setGalat("");
    fetchEstimate(productId).then((d) => hidup && setData(d)).catch((e) => hidup && setGalat(apiErrorText(e, "Rinciannya belum bisa dibaca.")));
    return () => { hidup = false; };
  }, [productId, ulang]);
  if (galat) return <EmptyState kind="error" error={galat} what="rincian bahan" onRetry={() => setUlang((n) => n + 1)} testId="estimate-error" />;
  if (!data) return <EmptyState kind="loading" what="rincian bahan" testId="estimate-loading" />;
  if (!data.ready) return <EmptyState title={data.reason} testId="estimate-not-ready" />;
  const total = data.total || {}, satuanJadi = data.produk?.satuan || "", hppRata = data.hpp?.semua?.hpp_rata;
  return (
    <div className="space-y-3" data-testid="estimate-rinci">
      <Kotak judul={`Bahan yang sudah ada untuk ${data.produk?.name || "barang ini"}`} kelasIsi="grid gap-2" testId="estimate-totals">
        <p className="text-fs-13 text-kn-text-2">Bila semuanya dipakai untuk barang ini, setara:</p>
        <p className="text-fs-24 font-bold tabular-nums" data-testid="estimate-total-semua">{formatQty(total.semua)} {satuanJadi}</p>
        <AngkaPendukung items={[
          ...Object.entries(data.label_sumber || {}).map(([k, label]) => ({ nama: label, nilai: `${formatQty(total[k])} ${satuanJadi}`, testId: `estimate-total-${k}` })),
          { nama: `Harga pokok rata-rata per ${satuanJadi || "satuan"}`, nilai: isMasked(hppRata) ? formatCurrency(hppRata) : rp(hppRata) ?? "Belum bisa dihitung", testId: "estimate-total-hpp" },
        ]} />
      </Kotak>
      {Object.entries(data.label_sumber || {}).map(([k, label]) => <SumberTable key={k} kunci={k} label={label} rows={data.sumber?.[k] || []} satuanJadi={satuanJadi} perms={perms} />)}
      <Bagian judul="Langkah pengerjaannya" ket={data.rute?.name}>
        <ResponsiveTable testId="estimate-steps" rows={data.langkah || []} rowKey="seq" rowTestId={(lg) => `estimate-step-${lg.seq}`} columns={[
          { key: "tahap", header: "Langkah", mobile: "title", wrap: true, mobileWrap: true, lebar: 170, render: (lg) => <><b>{lg.seq}. {lg.tahap}</b>{lg.mitra && <span className="block text-fs-12 font-normal text-kn-text-2">{lg.mitra}</span>}</> },
          { key: "bahan", header: "Bahan dan hasil", wrap: true, mobileWrap: true, lebar: 250, render: (lg) => <>{lg.bahan} ({lg.satuan_bahan}) menjadi {lg.hasil} ({lg.satuan_hasil})</> },
          { key: "susut_pct", header: "Susut", align: "right", render: (lg) => pct(lg.susut_pct) },
          { key: "sumber_susut", header: "Asal angka", wrap: true, mobileWrap: true, lebar: 170 },
          { key: "nyata", header: "Susut nyata", align: "right", render: (lg) => (lg.pembanding ? (lg.pembanding.susut_nyata_pct == null ? "campur satuan" : pct(lg.pembanding.susut_nyata_pct)) : null) },
          { key: "faktor", header: "Faktor", align: "right", render: (lg) => (lg.faktor == null ? "tidak bisa" : faktor(lg.faktor)) },
        ]} />
      </Bagian>
    </div>
  );
}
