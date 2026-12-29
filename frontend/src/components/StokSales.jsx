/**
 * StokSales (gelombang besar G5-B, S11) — info stok untuk yang berjualan: TIGA angka satu barang di PT penjual.
 *   Tersedia            = yang benar-benar bisa dipesan sekarang (aturan yang sama dengan pencadangan pesanan)
 *   Dipesan             = sudah untuk pesanan pelanggan
 *   Akan datang (bebas) = barang datang yang belum terikat pesanan mana pun, dengan perkiraan tanggal
 * Yang ada di gudang = Tersedia + Dipesan + yang mutunya di bawah grade kodenya (dipesan dengan memilih rollnya, PP-17) + ditahan untuk makloon +
 * belum bisa dipesan; tiga yang terakhir ditulis di bawahnya.
 * Rinciannya per kota dan per kedatangan (nomor dokumen, tanggal). Angka dari `GET /api/stock/figures/{id}` bagian `sales`
 * (`backend/services/stok_sales.py`); layar tidak menghitung stok sendiri. Komputer dan HP memakai komponen ini.
 */
import { useEffect, useState } from "react";
import { CalendarClock } from "lucide-react";
import axios, { API } from "../services/apiClient";
import Button from "./Button";
import ErrorNotice from "./ErrorNotice";
import PilihRoll from "./PilihRoll";
import ResponsiveTable from "./ResponsiveTable";
import { formatDateShort, formatQty, todayWib } from "../utils/formatters";
import { bagiPasokan, kalimatPasokan, TEKS_TAHAP } from "../utils/pasokan";

const SUMBER = { po: "Pesanan pembelian", transfer: "Pindah gudang", interco: "Dari PT lain", makloon: "Hasil makloon" };

/** Perkiraan tanggal: dari tanggal janji pemasok, atau perkiraan kasar dari lama kirim biasanya. Janji yang sudah lewat
 *  tidak ditulis seolah masih akan ditepati. */
export function teksPerkiraan(tanggal, kasar = false) {
  if (!tanggal) return "tanggal belum ada";
  if (tanggal < todayWib()) return `terlambat dari ${formatDateShort(tanggal)}`;
  return kasar ? `kira-kira ${formatDateShort(tanggal)}` : formatDateShort(tanggal);
}

/** Kapan satu kedatangan tiba: tanggalnya, atau keadaannya bila barangnya sudah di gudang. */
export const teksKapan = ({ tahap, eta, perkiraan, perkiraan_kasar: kasar }) => TEKS_TAHAP[tahap] || teksPerkiraan(eta || perkiraan, kasar);

/** Muat tiga angka satu barang. Barang gabungan (`merged_members`: grade/asal disembunyikan dari sales) dijumlah server. */
export function useAngkaStok(barang, { city = "", customerId = "", entityId = "" } = {}) {
  const productId = barang?.id || "";
  const gabung = (barang?.merged_members || []).map((m) => m.id).filter((id) => id !== productId).join(",");
  const pt = entityId === "all" ? "" : entityId;
  const [keadaan, setKeadaan] = useState({ sales: null, unit: "", galat: "" });
  const [ulang, setUlang] = useState(0);
  useEffect(() => {
    if (!productId) return undefined;
    let hidup = true;
    setKeadaan({ sales: null, unit: "", galat: "" });
    axios.get(`${API}/stock/figures/${productId}`, { params: {
      city: city || undefined, customer_id: customerId || undefined, entity_id: pt || undefined, gabung: gabung || undefined } })
      .then((r) => { if (hidup) setKeadaan({ sales: r.data?.sales || null, unit: r.data?.unit || "", galat: "" }); })
      .catch((e) => { if (hidup) setKeadaan({ sales: null, unit: "", galat: e?.response?.data?.detail || "Info stok tidak bisa dimuat." }); });
    return () => { hidup = false; };
  }, [productId, gabung, city, customerId, pt, ulang]);
  return { ...keadaan, muatUlang: () => setUlang((n) => n + 1) };
}

/** Stok PT penjual kurang dari `qty`, dan masih ada kedatangan yang belum terikat pesanan. */
export function bisaPesanDatang(stok, qty) {
  const s = stok?.sales;
  return !!s && s.akan_datang.qty > 0 && s.tersedia.qty + 0.004 < Number(qty || 0);
}

function Angka({ label, nilai, ket, warna = "text-kn-text", testId }) {
  return (
    <div className="min-w-0 px-2 first:pl-0 last:pr-0">
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <p data-testid={testId} className={`break-words text-fs-16 font-semibold leading-tight tabular-nums ${warna}`}>{nilai}</p>
      {ket && <p className="text-fs-12 text-kn-text-2">{ket}</p>}
    </div>
  );
}

const DuaBaris = ({ atas, bawah }) => (
  <span className="inline-block">{atas}{bawah && <span className="block text-fs-12 font-normal text-kn-text-2">{bawah}</span>}</span>
);

/** `stok` = hasil `useAngkaStok`. `rincian` = tabel kota & kedatangan langsung terbuka. `qty` = jumlah yang sedang diketik
 *  (satuan dasar): bila melebihi yang tersedia, pembagiannya ditulis. `onPesanDatang(jumlah)` = tombol pesan, paling banyak
 *  sejumlah yang masih bebas. */
export default function StokSales({ stok, rincian = false, qty = 0, onPesanDatang, testId = "stok-sales", className = "" }) {
  const [buka, setBuka] = useState(rincian);
  const { sales, unit = "", galat = "", muatUlang } = stok || {};
  if (galat) return <ErrorNotice message={galat} onRetry={muatUlang} testId={`${testId}-galat`} />;
  if (!sales) return <div data-testid={`${testId}-memuat`} className={`h-[74px] animate-pulse rounded-lg bg-kn-neutral-soft ${className}`.trim()} />;
  const q = (n) => `${formatQty(n || 0)} ${unit}`.trim();
  const { tersedia, dipesan, akan_datang: datang } = sales;
  const kota = sales.per_kota || [];
  const kedatangan = (sales.kedatangan || []).filter((k) => k.qty_bebas > 0 || k.qty_terikat > 0);
  const lain = sales.pt_lain || {};
  const bagi = bagiPasokan(sales, qty);
  const bisa = Math.round((bagi.stok + bagi.datang) * 100) / 100;
  const lebih = bagi.ptLain + bagi.kurang > 0;
  const { untuk_makloon: makloon = 0, tidak_bisa_dipesan: tertahan = 0, di_gudang: diGudang = 0, pilih_roll: pilih } = sales;
  return (
    <section data-testid={testId} className={`rounded-lg border border-kn-divider p-3 ${className}`.trim()}>
      <div className="grid grid-cols-3 divide-x divide-kn-divider">
        <Angka label="Tersedia" nilai={q(tersedia.qty)} ket={`${formatQty(tersedia.rolls || 0)} roll`} testId={`${testId}-tersedia`}
          warna={tersedia.qty > 0 ? "text-kn-success-text" : "text-kn-text-2"} />
        <Angka label="Dipesan" nilai={q(dipesan.qty)} testId={`${testId}-dipesan`} />
        <Angka label="Akan datang" nilai={q(datang.qty)} testId={`${testId}-datang`}
          ket={datang.qty > 0 ? `bebas, ${teksKapan(datang)}` : "yang masih bebas"}
          warna={datang.qty > 0 ? "text-kn-action" : "text-kn-text"} />
      </div>
      <PilihRoll data={pilih} satuan={unit} className="mt-2 text-fs-13" testId={`${testId}-pilih-roll`} />
      {makloon + tertahan > 0 && (
        <p data-testid={`${testId}-tertahan`} className="mt-2 text-fs-12 text-kn-text-2">
          Di gudang {q(diGudang)}: {[tersedia.qty > 0 && `${q(tersedia.qty)} tersedia`, dipesan.qty > 0 && `${q(dipesan.qty)} dipesan`,
            pilih?.qty > 0 && `${q(pilih.qty)} dengan memilih rollnya`,
            makloon > 0 && `${q(makloon)} ditahan untuk makloon`,
            tertahan > 0 && `${q(tertahan)} belum bisa dipesan (barang BS, sedang diperiksa, dipindah, atau disisihkan)`].filter(Boolean).join(", ")}.
        </p>
      )}
      {(lain.tersedia > 0 || lain.akan_datang > 0) && (
        <p data-testid={`${testId}-pt-lain`} className="mt-1 text-fs-12 text-kn-text-2">
          PT lain di grup: {[lain.tersedia > 0 ? `tersedia ${q(lain.tersedia)}` : "", lain.akan_datang > 0 ? `akan datang ${q(lain.akan_datang)}` : ""].filter(Boolean).join(", ")}. Pemenuhannya lewat Admin Sales.
        </p>
      )}
      {Number(qty) > bagi.stok && tersedia.qty + datang.qty + (lain.tersedia || 0) > 0 && (
        <p data-testid={`${testId}-pembagian`} className={`mt-2 text-fs-13 font-semibold ${lebih ? "text-kn-warning-text" : "text-kn-text"}`}>
          {q(qty)}: {kalimatPasokan(bagi, unit)}.
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {onPesanDatang && datang.qty > 0 && (
          <Button kecil icon={CalendarClock} onClick={() => onPesanDatang(bisa)} testId={`${testId}-pesan-datang`}>
            {lebih ? `Pesan ${q(bisa)} saja` : "Pesan dari yang akan datang"}
          </Button>
        )}
        {!rincian && (kota.length > 0 || kedatangan.length > 0) && (
          <Button jenis="teks" kecil onClick={() => setBuka((b) => !b)} aria-expanded={buka} testId={`${testId}-rincian`}>
            {buka ? "Tutup rincian" : "Per kota & kedatangan"}
          </Button>
        )}
      </div>
      {buka && kota.length > 0 && (
        <ResponsiveTable testId={`${testId}-kota`} rows={kota} rowKey="kota" what="kota" empty="Belum ada stok di kota mana pun."
          columns={[
            { key: "nama", header: "Kota", mobile: "title", render: (r) => (r.dipilih ? <b>{r.nama}</b> : r.nama) },
            { key: "tersedia", header: "Tersedia", align: "right", mobile: "amount", render: (r) => q(r.tersedia) },
            { key: "dipesan", header: "Dipesan", align: "right", render: (r) => q(r.dipesan) },
            ...(pilih?.qty > 0 ? [{ key: "pilih_roll", header: "Pilih rollnya", align: "right", render: (r) => q(r.pilih_roll) }] : []),
            ...(makloon + tertahan > 0 ? [{ key: "tertahan", header: "Tertahan", align: "right", render: (r) => (
              <DuaBaris atas={q((r.untuk_makloon || 0) + (r.tidak_bisa_dipesan || 0))} bawah={r.untuk_makloon > 0 ? `${q(r.untuk_makloon)} untuk makloon` : ""} />) }] : []),
            { key: "akan_datang", header: "Akan datang", align: "right", mobileWrap: true, render: (r) => (
              <DuaBaris atas={q(r.akan_datang)} bawah={r.akan_datang > 0 ? teksKapan(r) : ""} />) },
          ]} />
      )}
      {buka && kedatangan.length > 0 && (
        <ResponsiveTable testId={`${testId}-kedatangan`} rows={kedatangan.map((k, i) => ({ ...k, kunci: `${k.nomor}-${i}` }))} rowKey="kunci" what="kedatangan"
          columns={[
            { key: "nomor", header: "Kedatangan", mobile: "title", render: (r) => (
              <span className="block">{r.nomor || r.keterangan}
                <span className="block text-fs-12 font-normal text-kn-text-2">{[SUMBER[r.sumber] || r.keterangan, r.nama_kota].join(", ")}</span></span>) },
            { key: "perkiraan", header: "Perkiraan", wrap: true, lebar: 130, mobileWrap: kedatangan.some((k) => k.tahap), render: teksKapan },
            { key: "qty_bebas", header: "Masih bebas", align: "right", mobile: "amount", render: (r) => <b>{q(r.qty_bebas)}</b> },
            { key: "qty_terikat", header: "Untuk pesanan", align: "right", render: (r) => q(r.qty_terikat) },
          ]} />
      )}
    </section>
  );
}
