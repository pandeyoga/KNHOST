/**
 * MakloonEstimateView (G5-D, MK-5; N12-01, O12-2, O12-4) — tab Gudang › Stok & ATP › Perkiraan Hasil Jadi: "saya punya
 * benang A / greige A, berapa perkiraan jadi A?". Pilih artikel jadi → rantai rute utamanya (tahap, mitra, faktor, asal
 * susut, hasil nyata) dan tiga sumber TERPISAH: stok tersedia, kain di mitra / SPK berjalan, PO bahan yang belum datang.
 * Arah sebaliknya: pilih bahan → artikel jadi yang rute utamanya memakai bahan itu.
 *
 * Angka = server (satu mesin dengan SPK & rencana dari rute). HPP per satuan jadi tampil "Rp ••••" bila server
 * menyamarkannya (izin nominal harga pokok). Izin layar: `makloon_estimate.view`.
 */
import { useState } from "react";
import { PageHeader } from "../../../components/ListPageParts";
import { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import EmptyState from "../../../components/EmptyState";
import { AngkaPendukung } from "../../../components/Kotak";
import KNSelect from "../../../components/KNSelect";
import ProductSelect from "../../../components/ProductSelect";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import DocLink from "../../documents/preview/DocLink";
import { formatCurrency, formatDate, formatQty, isMasked } from "../../../utils/formatters";
import { fetchEstimate, fetchEstimateFromMaterial } from "./makloonApi";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

const ARAH = [{ value: "jadi", label: "Dari artikel jadi" }, { value: "bahan", label: "Dari bahan (benang atau greige)" }];
const rp = (v) => (v == null ? null : formatCurrency(v));
const pct = (v) => (v == null ? null : `${formatQty(v)}%`);
/** Faktor ke jadi (4 desimal; `formatQty` hanya 2). */
const faktor = (v) => (v == null ? null : new Intl.NumberFormat("id-ID", { maximumFractionDigits: 4 }).format(v));

function SumberTable({ kunci, label, rows, satuanJadi, perms }) {
  if (!rows.length) return <p className="text-fs-13 text-kn-text-2" data-testid={`estimate-${kunci}-empty`}>{label}: tidak ada.</p>;
  return (
    <section className="space-y-2">
      <h3 className="text-fs-14 font-bold">{label}</h3>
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
    </section>
  );
}

export default function MakloonEstimateView({ currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const [arah, setArah] = useState("jadi");
  const [produk, setProduk] = useState(null);
  const [qty, setQty] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const semuaPt = usePtBelumDipilih(selectedEntity || "all");   // akun gudang: PT utamanya
  const hitung = async (p = produk) => {
    if (!p?.id) return;
    setLoading(true);
    try {
      const q = String(qty).trim() === "" ? null : parseDecimal(qty);
      setData(arah === "jadi" ? await fetchEstimate(p.id) : await fetchEstimateFromMaterial(p.id, q));
      setError("");
    } catch (e) {
      setData(null);
      setError(e.response?.data?.detail || "Perkiraan gagal dihitung.");
    } finally { setLoading(false); }
  };
  const pilih = (p) => { setProduk(p); setData(null); if (p) hitung(p); };
  const total = data?.total || {};
  const satuanJadi = data?.produk?.satuan || "";
  const hppRata = data?.hpp?.semua?.hpp_rata;

  return (
    <div data-testid="makloon-estimate-view" className="view-container">
      <ErrorNotice message={error} onRetry={() => hitung()} onDismiss={() => setError("")} testId="estimate-error" />
      <PageHeader title={<span data-testid="estimate-title">Perkiraan Hasil Jadi</span>}
        help={"Berapa barang jadi yang bisa dihasilkan dari benang, greige, atau PFD yang ada. Dihitung dari rute utama artikel "
          + "di PT ini dengan rumus yang sama dengan SPK. Stok tersedia, kain di mitra, dan pesanan bahan yang belum datang "
          + "ditampilkan terpisah. Harga pokok perkiraan adalah nilai bahan ditambah jasa langkah tersisa, dibagi perkiraan jadi."} />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <div className="space-y-3" data-testid="estimate-filters">
          <label className="block"><span className="field-label">Hitung dari</span>
            <KNSelect data-testid="estimate-arah" aria-label="Hitung dari" className="field w-full" value={arah} options={ARAH}
              onValueChange={(v) => { setArah(v || "jadi"); setProduk(null); setData(null); }} />
          </label>
          <div><span className="field-label">{arah === "jadi" ? "Artikel jadi" : "Bahan"}</span>
            <ProductSelect value={produk?.id || ""} valueName={produk?.name || produk?.sku || ""}
              stage={arah === "jadi" ? "finished" : ""} triggerTestId="estimate-product"
              label={arah === "jadi" ? "Pilih artikel jadi" : "Pilih bahan"} disabled={semuaPt} onSelect={pilih} />
          </div>
          {arah === "bahan" && (
            <label className="block"><span className="field-label">Jumlah bahan (kosong = pakai stok)</span>
              <DecimalInput className="field w-full" data-testid="estimate-qty" value={qty} onChange={setQty} onBlur={() => hitung()} />
            </label>
          )}
          {semuaPt && <p className="text-fs-13 text-kn-text-2">Pilih satu PT di bilah atas. Perkiraan dihitung per PT.</p>}
        </div>

        <div className="min-w-0 space-y-5">
          {loading ? <EmptyState kind="loading" what="perkiraan" testId="estimate-loading" />
            : !data ? <EmptyState kind="empty" testId="estimate-empty" title={arah === "jadi" ? "Pilih artikel jadi untuk melihat perkiraannya." : "Pilih bahan untuk melihat artikel jadi yang bisa dihasilkan."} />
            : arah === "bahan" ? (data.items?.length ? (
              <section className="space-y-2">
                <h3 className="text-fs-14 font-bold">Bisa dihasilkan dari {formatQty(data.qty_bahan)} {data.bahan?.base_unit}</h3>
                <ResponsiveTable testId="estimate-dari-bahan" rows={data.items} rowKey="product_id" rowTestId={(x) => `estimate-bahan-row-${x.product_id}`} columns={[
                  { key: "name", header: "Artikel jadi", mobile: "title", render: (x) => <b>{x.name || x.sku}</b> },
                  { key: "rute", header: "Rute", mobile: "subtitle" },
                  { key: "langkah", header: "Langkah", align: "right" },
                  { key: "faktor", header: "Faktor", align: "right", render: (x) => faktor(x.faktor) },
                  { key: "estimasi_jadi", header: "Perkiraan jadi", align: "right", mobile: "amount", render: (x) => (x.estimasi_jadi == null ? null : <b>{formatQty(x.estimasi_jadi)} {x.satuan}</b>) },
                ]} />
              </section>
            ) : <EmptyState kind="empty" testId="estimate-dari-bahan-empty" title={data.reason} />)
            : !data.ready ? <EmptyState kind="empty" testId="estimate-not-ready" title={data.reason} />
            : (
              <>
                <section className="space-y-2" data-testid="estimate-totals">
                  <p className="text-fs-13 text-kn-text-2">Perkiraan jadi dari semua sumber{data.rute?.name ? `, rute ${data.rute.name}` : ""}</p>
                  <p className="text-fs-24 font-bold tabular-nums" data-testid="estimate-total-semua">{formatQty(total.semua)} {satuanJadi}</p>
                  <AngkaPendukung items={[
                    ...Object.entries(data.label_sumber || {}).map(([k, label]) => ({ nama: label, nilai: `${formatQty(total[k])} ${satuanJadi}`, testId: `estimate-total-${k}` })),
                    { nama: `Harga pokok rata-rata per ${satuanJadi || "satuan"}`, nilai: isMasked(hppRata) ? formatCurrency(hppRata) : rp(hppRata) ?? "Belum bisa dihitung", testId: "estimate-total-hpp" },
                  ]} />
                </section>
                {Object.entries(data.label_sumber || {}).map(([k, label]) => (
                  <SumberTable key={k} kunci={k} label={label} rows={data.sumber?.[k] || []} satuanJadi={satuanJadi} perms={perms} />
                ))}
                <section className="space-y-2">
                  <h3 className="text-fs-14 font-bold">Langkah pengerjaannya</h3>
                  <ResponsiveTable testId="estimate-steps" rows={data.langkah || []} rowKey="seq" rowTestId={(lg) => `estimate-step-${lg.seq}`} columns={[
                    { key: "tahap", header: "Langkah", mobile: "title", wrap: true, mobileWrap: true, lebar: 170, render: (lg) => <><b>{lg.seq}. {lg.tahap}</b>{lg.mitra && <span className="block text-fs-12 font-normal text-kn-text-2">{lg.mitra}</span>}</> },
                    { key: "bahan", header: "Bahan dan hasil", wrap: true, mobileWrap: true, lebar: 250, render: (lg) => <>{lg.bahan} ({lg.satuan_bahan}) menjadi {lg.hasil} ({lg.satuan_hasil})</> },
                    { key: "susut_pct", header: "Susut", align: "right", render: (lg) => pct(lg.susut_pct) },
                    { key: "sumber_susut", header: "Asal angka", wrap: true, mobileWrap: true, lebar: 170 },
                    { key: "nyata", header: "Susut nyata", align: "right", render: (lg) => (lg.pembanding ? (lg.pembanding.susut_nyata_pct == null ? "campur satuan" : pct(lg.pembanding.susut_nyata_pct)) : null) },
                    { key: "faktor", header: "Faktor", align: "right", render: (lg) => (lg.faktor == null ? "tidak bisa" : faktor(lg.faktor)) },
                  ]} />
                </section>
              </>
            )}
        </div>
      </div>
    </div>
  );
}
