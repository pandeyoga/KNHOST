/**
 * StokSales (gelombang besar G5-B, S11) — info stok untuk yang berjualan: TIGA angka satu barang di PT penjual.
 *   Tersedia            = yang benar-benar bisa dipesan sekarang (aturan yang sama dengan pencadangan pesanan)
 *   Dipesan             = sudah untuk pesanan pelanggan
 *   Akan datang (bebas) = barang datang yang belum terikat pesanan mana pun, dengan perkiraan tanggal
 * Rinciannya per kota dan per kedatangan (nomor dokumen, tanggal). Angka dari `GET /api/stock/figures/{id}` bagian `sales`
 * (`backend/services/stok_sales.py`); layar tidak menghitung stok sendiri. Komputer dan HP memakai komponen ini.
 */
import { useEffect, useState } from "react";
import { CalendarClock } from "lucide-react";
import axios, { API } from "../services/apiClient";
import Button from "./Button";
import ErrorNotice from "./ErrorNotice";
import ResponsiveTable from "./ResponsiveTable";
import { formatDateShort, formatQty, todayWib } from "../utils/formatters";

const SUMBER = { po: "Pesanan pembelian", transfer: "Pindah gudang", interco: "Dari PT lain", makloon: "Hasil makloon" };

/** Perkiraan tanggal: dari tanggal janji pemasok, atau perkiraan kasar dari lama kirim biasanya. Janji yang sudah lewat
 *  tidak ditulis seolah masih akan ditepati. */
export function teksPerkiraan(tanggal, kasar = false) {
  if (!tanggal) return "tanggal belum ada";
  if (tanggal < todayWib()) return `terlambat dari ${formatDateShort(tanggal)}`;
  return kasar ? `kira-kira ${formatDateShort(tanggal)}` : formatDateShort(tanggal);
}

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

/** `stok` = hasil `useAngkaStok`. `rincian` = tabel kota & kedatangan langsung terbuka. `onPesanDatang` = tombol pesan. */
export default function StokSales({ stok, rincian = false, onPesanDatang, testId = "stok-sales", className = "" }) {
  const [buka, setBuka] = useState(rincian);
  const { sales, unit = "", galat = "", muatUlang } = stok || {};
  if (galat) return <ErrorNotice message={galat} onRetry={muatUlang} testId={`${testId}-galat`} />;
  if (!sales) return <div data-testid={`${testId}-memuat`} className={`h-[74px] animate-pulse rounded-lg bg-kn-neutral-soft ${className}`.trim()} />;
  const q = (n) => `${formatQty(n || 0)} ${unit}`.trim();
  const { tersedia, dipesan, akan_datang: datang } = sales;
  const kota = sales.per_kota || [];
  const kedatangan = (sales.kedatangan || []).filter((k) => k.qty_bebas > 0 || k.qty_terikat > 0);
  const lain = sales.pt_lain || {};
  return (
    <section data-testid={testId} className={`rounded-lg border border-kn-divider p-3 ${className}`.trim()}>
      <div className="grid grid-cols-3 divide-x divide-kn-divider">
        <Angka label="Tersedia" nilai={q(tersedia.qty)} ket={`${formatQty(tersedia.rolls || 0)} roll`} testId={`${testId}-tersedia`}
          warna={tersedia.qty > 0 ? "text-kn-success-text" : "text-kn-danger-text"} />
        <Angka label="Dipesan" nilai={q(dipesan.qty)} testId={`${testId}-dipesan`} />
        <Angka label="Akan datang" nilai={q(datang.qty)} testId={`${testId}-datang`}
          ket={datang.qty > 0 ? `bebas, ${teksPerkiraan(datang.perkiraan)}` : "yang masih bebas"}
          warna={datang.qty > 0 ? "text-kn-action" : "text-kn-text"} />
      </div>
      {sales.tidak_bisa_dipesan > 0 && (
        <p data-testid={`${testId}-tertahan`} className="mt-2 text-fs-12 text-kn-text-2">
          {q(sales.tidak_bisa_dipesan)} lagi ada di gudang tetapi belum bisa dipesan (barang BS, sedang diperiksa, dipindah, atau disisihkan).
        </p>
      )}
      {(lain.tersedia > 0 || lain.akan_datang > 0) && (
        <p data-testid={`${testId}-pt-lain`} className="mt-1 text-fs-12 text-kn-text-2">
          PT lain di grup: {[lain.tersedia > 0 ? `tersedia ${q(lain.tersedia)}` : "", lain.akan_datang > 0 ? `akan datang ${q(lain.akan_datang)}` : ""].filter(Boolean).join(", ")}. Pemenuhannya lewat Admin Sales.
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {onPesanDatang && datang.qty > 0 && (
          <Button kecil icon={CalendarClock} onClick={onPesanDatang} testId={`${testId}-pesan-datang`}>Pesan dari yang akan datang</Button>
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
            { key: "akan_datang", header: "Akan datang", align: "right", render: (r) => q(r.akan_datang) },
            { key: "perkiraan", header: "Perkiraan", wrap: true, render: (r) => (r.akan_datang > 0 ? teksPerkiraan(r.perkiraan) : "–") },
          ]} />
      )}
      {buka && kedatangan.length > 0 && (
        <ResponsiveTable testId={`${testId}-kedatangan`} rows={kedatangan.map((k, i) => ({ ...k, kunci: `${k.nomor}-${i}` }))} rowKey="kunci" what="kedatangan"
          columns={[
            { key: "nomor", header: "Kedatangan", mobile: "title", render: (r) => (
              <span className="block">{r.nomor || r.keterangan}
                <span className="block text-fs-12 font-normal text-kn-text-2">{[SUMBER[r.sumber] || r.keterangan, r.nama_kota].join(", ")}</span></span>) },
            { key: "perkiraan", header: "Perkiraan", wrap: true, lebar: 130, render: (r) => teksPerkiraan(r.perkiraan, r.perkiraan_kasar) },
            { key: "qty_bebas", header: "Masih bebas", align: "right", mobile: "amount", render: (r) => <b>{q(r.qty_bebas)}</b> },
            { key: "qty_terikat", header: "Untuk pesanan", align: "right", render: (r) => q(r.qty_terikat) },
          ]} />
      )}
    </section>
  );
}
