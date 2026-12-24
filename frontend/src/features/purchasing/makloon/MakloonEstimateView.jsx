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
import { Calculator, Loader2 } from "lucide-react";
import { PageHeader } from "../../../components/ListPageParts";
import { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import KNSelect from "../../../components/KNSelect";
import ProductSelect from "../../../components/ProductSelect";
import ErrorNotice from "../../../components/ErrorNotice";
import DocLink from "../../documents/preview/DocLink";
import { formatCurrency, formatDate, formatQty, isMasked } from "../../../utils/formatters";
import { fetchEstimate, fetchEstimateFromMaterial } from "./makloonApi";

const ARAH = [{ value: "jadi", label: "Dari artikel jadi" }, { value: "bahan", label: "Dari bahan (benang / greige)" }];
const rp = (v) => (v == null ? "—" : formatCurrency(v));
const pct = (v) => (v == null ? "—" : `${formatQty(v)}%`);
/** Faktor ke jadi (4 desimal; `formatQty` hanya 2). */
const faktor = (v) => (v == null ? "—" : new Intl.NumberFormat("id-ID", { maximumFractionDigits: 4 }).format(v));

function SumberTable({ kunci, label, rows, satuanJadi, perms }) {
  if (!rows.length) {
    return <p className="mb-3 text-fs-12 text-kn-text-2" data-testid={`estimate-${kunci}-empty`}>{label}: tidak ada.</p>;
  }
  return (
    <div className="table-container mb-3">
      <table className="data-table" data-testid={`estimate-${kunci}`}>
        <thead>
          <tr><th>{label}</th><th className="text-right">Qty</th><th className="text-right">Faktor ke jadi</th>
            <th className="text-right">Perkiraan jadi</th><th className="text-right">HPP / {satuanJadi || "satuan"} jadi</th></tr>
        </thead>
        <tbody>
          {rows.map((b, i) => (
            <tr key={`${b.product_id}-${b.doc_id || i}`} data-testid={`estimate-${kunci}-row-${i}`}>
              <td className="max-w-[360px]">
                <p className="truncate font-semibold">{b.name || b.sku}</p>
                <p className="text-fs-12 text-kn-text-2">
                  {b.tahap}
                  {b.number && <> · {b.doc_id && kunci === "di_mitra"
                    ? <DocLink docType="makloon_order" docId={b.doc_id} number={b.number} perms={perms} className="font-mono" />
                    : <span className="font-mono">{b.number}</span>}</>}
                  {b.eta ? ` · tiba ${formatDate(b.eta)}` : ""}
                </p>
                {b.posisi && <p className="truncate text-fs-12 text-kn-text-2" title={b.posisi}>{b.posisi}</p>}
                {b.catatan_faktor && <p className="text-fs-12 text-kn-warning-text">{b.catatan_faktor}</p>}
              </td>
              <td className="text-right tabular-nums">{formatQty(b.qty)} {b.satuan}{b.roll ? ` · ${b.roll} roll` : ""}</td>
              <td className="text-right tabular-nums">{b.faktor == null ? "—" : faktor(b.faktor)}</td>
              <td className="text-right tabular-nums font-semibold" data-testid={`estimate-${kunci}-jadi-${i}`}>
                {b.estimasi_jadi == null ? "—" : `${formatQty(b.estimasi_jadi)} ${satuanJadi}`}</td>
              <td className="text-right tabular-nums" data-testid={`estimate-${kunci}-hpp-${i}`}>{rp(b.hpp_per_unit)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
      const q = String(qty).trim() === "" ? null : Number(String(qty).replace(",", "."));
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
      <PageHeader icon={Calculator} title={<span data-testid="estimate-title">Perkiraan Hasil Jadi</span>}
        help={"Berapa barang jadi yang bisa dihasilkan dari benang, greige, atau PFD yang ada. Dihitung dari rute utama artikel "
          + "di PT ini dengan rumus yang sama dengan SPK (gramasi × lebar atau yard per kg, susut dari Aturan Hasil / kontrak "
          + "mitra). Stok tersedia, kain di mitra, dan PO bahan yang belum datang ditampilkan terpisah. HPP perkiraan = nilai "
          + "bahan + jasa langkah tersisa, dibagi perkiraan jadi."} />
      <div className="mb-3 flex flex-wrap items-end gap-2" data-testid="estimate-filters">
        <label className="text-fs-12 font-semibold">Arah
          <KNSelect data-testid="estimate-arah" aria-label="Arah" className="field mt-1" value={arah} options={ARAH}
            onValueChange={(v) => { setArah(v || "jadi"); setProduk(null); setData(null); }} />
        </label>
        <div className="min-w-[280px] flex-1 text-fs-12 font-semibold sm:max-w-[420px]">
          {arah === "jadi" ? "Artikel jadi" : "Bahan"}
          <div className="mt-1">
            <ProductSelect value={produk?.id || ""} valueName={produk?.name || produk?.sku || ""}
              stage={arah === "jadi" ? "finished" : ""} triggerTestId="estimate-product"
              label={arah === "jadi" ? "Pilih artikel jadi…" : "Pilih bahan…"} disabled={semuaPt} onSelect={pilih} />
          </div>
        </div>
        {arah === "bahan" && (
          <label className="text-fs-12 font-semibold">Qty bahan <span className="font-normal text-kn-text-2">(kosong = stok)</span>
            <input className="field mt-1 w-32" inputMode="decimal" data-testid="estimate-qty" value={qty}
              onChange={(e) => setQty(e.target.value)} onBlur={() => hitung()} />
          </label>
        )}
        {semuaPt && <p className="text-fs-12 text-kn-text-2">Pilih satu PT di bilah atas: perkiraan dihitung per PT.</p>}
      </div>

      {loading ? (
        <div className="loading-state"><Loader2 size={22} className="spin" /><p>Menghitung perkiraan…</p></div>
      ) : !data ? (
        <div className="empty-state" data-testid="estimate-empty">
          <Calculator size={30} style={{ opacity: 0.3 }} />
          <p className="font-semibold">{arah === "jadi" ? "Pilih artikel jadi untuk melihat perkiraannya."
            : "Pilih bahan untuk melihat artikel jadi yang bisa dihasilkan."}</p>
        </div>
      ) : arah === "bahan" ? (
        data.items?.length ? (
          <div className="table-container">
            <table className="data-table" data-testid="estimate-dari-bahan">
              <thead><tr><th>Artikel jadi</th><th>Rute</th><th className="text-right">Langkah</th>
                <th className="text-right">Faktor</th><th className="text-right">Perkiraan jadi dari {formatQty(data.qty_bahan)} {data.bahan?.base_unit}</th></tr></thead>
              <tbody>
                {data.items.map((x) => (
                  <tr key={x.product_id} data-testid={`estimate-bahan-row-${x.product_id}`}>
                    <td className="font-semibold">{x.name || x.sku}</td><td>{x.rute}</td>
                    <td className="text-right tabular-nums">{x.langkah}</td>
                    <td className="text-right tabular-nums">{x.faktor == null ? "—" : faktor(x.faktor)}</td>
                    <td className="text-right tabular-nums font-semibold">
                      {x.estimasi_jadi == null ? "—" : `${formatQty(x.estimasi_jadi)} ${x.satuan}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="empty-state" data-testid="estimate-dari-bahan-empty">{data.reason}</p>
      ) : !data.ready ? (
        <p className="empty-state" data-testid="estimate-not-ready">{data.reason}</p>
      ) : (
        <>
          <div className="table-container mb-3">
            <table className="data-table" data-testid="estimate-totals">
              <thead><tr><th>Ringkasan · rute utama “{data.rute?.name}”</th><th className="text-right">Perkiraan jadi</th></tr></thead>
              <tbody>
                {Object.entries(data.label_sumber || {}).map(([k, label]) => (
                  <tr key={k} data-testid={`estimate-total-${k}`}><td>{label}</td>
                    <td className="text-right tabular-nums">{formatQty(total[k])} {satuanJadi}</td></tr>
                ))}
                <tr data-testid="estimate-total-semua"><td className="font-semibold">Jumlah semua sumber</td>
                  <td className="text-right tabular-nums font-semibold">{formatQty(total.semua)} {satuanJadi}</td></tr>
                <tr data-testid="estimate-total-hpp"><td>HPP rata-rata per {satuanJadi || "satuan"} jadi (baris yang bisa dinilai)</td>
                  <td className="text-right tabular-nums">{isMasked(hppRata) ? formatCurrency(hppRata) : rp(hppRata)}</td></tr>
              </tbody>
            </table>
          </div>
          <div className="table-container mb-3">
            <table className="data-table" data-testid="estimate-steps">
              <thead><tr><th>Langkah</th><th>Bahan → hasil</th><th className="text-right">Susut</th><th>Asal angka</th>
                <th className="text-right">Hasil nyata</th><th className="text-right">Faktor</th></tr></thead>
              <tbody>
                {(data.langkah || []).map((lg) => (
                  <tr key={lg.seq} data-testid={`estimate-step-${lg.seq}`}>
                    <td className="font-semibold">{lg.seq}. {lg.tahap}{lg.mitra ? ` · ${lg.mitra}` : ""}</td>
                    <td className="text-fs-12">{lg.bahan} ({lg.satuan_bahan}) → {lg.hasil} ({lg.satuan_hasil})</td>
                    <td className="text-right tabular-nums">{pct(lg.susut_pct)}</td>
                    <td className="max-w-[280px] truncate text-fs-12 text-kn-text-2" title={lg.sumber_susut}>{lg.sumber_susut}</td>
                    <td className="text-right tabular-nums">{lg.pembanding ? (lg.pembanding.susut_nyata_pct == null ? "campur satuan"
                      : pct(lg.pembanding.susut_nyata_pct)) : "—"}</td>
                    <td className="text-right tabular-nums">{lg.faktor == null ? "tidak bisa" : faktor(lg.faktor)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {Object.entries(data.label_sumber || {}).map(([k, label]) => (
            <SumberTable key={k} kunci={k} label={label} rows={data.sumber?.[k] || []} satuanJadi={satuanJadi} perms={perms} />
          ))}
        </>
      )}
    </div>
  );
}
