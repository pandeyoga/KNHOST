import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import { JELAS_KEEP_PENDING, KEADAAN, kalimatBatas } from "../../utils/keepPending";
import { kalimatPemeriksa } from "../../utils/periksaPesanan";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { canCurrent } from "../../config/roles";
import { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import FilterSelect from "../../components/FilterSelect";
import { Kotak } from "../../components/Kotak";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { soTrackerLink } from "./workDeskApi";
import { useAksiKeep } from "./keepPendingAksi";
import {
  UNDUH_PESANAN, barisUnduhBarang, barisUnduhPesanan, kolomBelum, kolomKeepBarang, kolomPemegang, kolomPendingBarang,
  kolomPesanan, ringkasAsal, unduhBarang,
} from "./keepPendingKolom";

const KOSONG = {
  keep: "Tidak ada barang yang sedang ditahan.", pending: "Tidak ada pesanan yang menunggu barang.", belum: "Semua pesanan sudah diverifikasi.",
};
const cariTeks = (r) => [r.product_name, r.sku, r.color, r.number, r.customer_name, r.sales_name,
  ...(r.orders || []).flatMap((o) => [o.number, o.customer_name, o.sales_name]), ...(r.barang || []).flatMap((b) => [b.product_name, b.sku])];

/**
 * Keep & Pending (S14) — satu isi untuk layar penuh, beranda, meja Admin Sales, dan HP. Keep = barangnya ada dan ditahan;
 * Pending = barangnya belum ada; keduanya dilihat per barang (siapa saja di baliknya) atau per pesanan.
 * `halaman` = layar sendiri (daftar panjang); tanpa itu = kotak di beranda/meja (lima baris).
 */
export default function KeepPendingPanel(props) {
  // PR-T7 (tabel 2) — tanpa salah satu izin `GET /sales/keep-pending` panel tidak memanggil dan tidak menggambar apa pun.
  if (!(canCurrent("order", "verify") || canCurrent("order", "view"))) return null;
  return <KeepPendingIsi {...props} />;
}

function KeepPendingIsi({ selectedEntity = "all", onOpenDocument, testPrefix: tp = "kp", refreshKey = 0, showRefresh = true, halaman = false }) {
  const [data, setData] = useState(null);
  const [keadaan, setKeadaan] = useState("keep");
  const [lihat, setLihat] = useState("barang");
  const [barang, setBarang] = useState("");
  const [galat, setGalat] = useState(null);
  const [gagal, setGagal] = useState("");
  const [memuat, setMemuat] = useState(true);

  const muat = useCallback(async () => {
    setMemuat(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      setData((await axios.get(`${API}/sales/keep-pending`, { params })).data);
      setGalat(null);
    } catch (e) { setGalat(e); }
    finally { setMemuat(false); }
  }, [selectedEntity]);
  // Uji alur A1 — `refreshKey` naik = meja induk baru saja melepas pesanan ke gudang.
  useEffect(() => { muat(); }, [muat, refreshKey]);

  const perBarang = keadaan !== "belum" && lihat === "barang";
  const isi = { keep: perBarang ? data?.keep_products : data?.keep, pending: perBarang ? data?.pending : data?.pending_orders, belum: data?.belum_verifikasi }[keadaan] || [];
  const d = useDaftarLokal(isi, cariTeks, { pageSize: halaman ? 20 : 5, reset: `${keadaan}${lihat}${selectedEntity}` });
  const aksi = useAksiKeep({ onSelesai: muat, setGagal, wewenang: data?.wewenang });
  const c = data?.counts || {};
  // Pilihan berganti = pesan gagal dari aksi sebelumnya tidak ikut terbawa.
  const pilih = (fn) => { setGagal(""); fn(); };
  const buka = (id, number) => onOpenDocument?.(soTrackerLink({ id, number }));
  const dibuka = perBarang && barang ? isi.find((b) => b.product_id === barang) : null;
  const kolom = keadaan === "belum" ? kolomBelum(tp, isi) : perBarang ? (keadaan === "keep" ? kolomKeepBarang(isi) : kolomPendingBarang()) : kolomPesanan(keadaan, tp, isi);
  const unduh = perBarang
    ? { columns: unduhBarang(keadaan), rows: barisUnduhBarang(d.pageRows, keadaan), fetchAll: async () => barisUnduhBarang(d.shown, keadaan) }
    : { columns: UNDUH_PESANAN, rows: barisUnduhPesanan(d.pageRows, keadaan), fetchAll: async () => barisUnduhPesanan(d.shown, keadaan) };

  const pesanGagal = <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId={`${tp}-error`} />;

  return (
    <Kotak judul="Keep & Pending" bantuan={JELAS_KEEP_PENDING} testId={`${tp}-panel`}
      kanan={showRefresh && <IconButton kecil icon={RefreshCw} label="Muat ulang" testId={`${tp}-refresh`} onClick={muat} disabled={memuat} />}>
      <FilterChips className="max-sm:[&>button]:min-h-touch" testId={`${tp}-tab`} ariaLabel="Keadaan barang" value={keadaan} onChange={(k) => pilih(() => { setKeadaan(k); setBarang(""); })} options={[
        { key: "keep", label: KEADAAN.keep, count: c.keep, testId: `${tp}-count-keep` },
        { key: "pending", label: KEADAAN.pending, count: c.pending_orders, testId: `${tp}-count-pending` },
        { key: "belum", label: KEADAAN.belum_verifikasi, count: c.belum_verifikasi, testId: `${tp}-count-belum` },
      ]} />
      <p className="my-2 text-fs-12 text-kn-text-2" data-testid={`${tp}-batas`}>{[kalimatBatas(data?.batas), !aksi.jalan && kalimatPemeriksa(data?.wewenang)].filter(Boolean).join(" ")}</p>
      {!dibuka && pesanGagal}
      <ListToolbar testId={`${tp}-bilah`}>
        <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari barang, pesanan, atau pelanggan" testId={`${tp}-search`} />
        {keadaan !== "belum" && (
          <FilterSelect ariaLabel="Lihat per" value={lihat} onChange={(v) => pilih(() => { setLihat(v); setBarang(""); })} testId={`${tp}-lihat`}
            options={[{ key: "barang", label: "Per barang" }, { key: "pesanan", label: "Per pesanan" }]} />
        )}
      </ListToolbar>
      <ResponsiveTable testId={`${tp}-${keadaan}`} columns={kolom} rows={d.pageRows} rowKey={perBarang ? "product_id" : "order_id"}
        loading={memuat && !data} error={galat} onRetry={muat} filtered={!!d.q} onReset={() => d.setQ("")} what={perBarang ? "barang" : "pesanan"}
        empty={KOSONG[keadaan]} activeKey={barang} stickyActions
        onRowClick={perBarang ? (b) => pilih(() => setBarang(b.product_id)) : (r) => buka(r.order_id, r.number)}
        actions={perBarang ? undefined : (r) => aksi.tombol(r, { tp, onBuka: buka })}
        footer={<PaginationBar {...d.pager} label={perBarang ? "barang" : "pesanan"} testId={`${tp}-halaman`} pageSizeOptions={halaman ? [20, 50, 100] : [5, 20, 50]}
          exportConfig={{ ...unduh, filename: `${keadaan === "belum" ? "belum-diverifikasi" : keadaan}-${perBarang ? "per-barang" : "per-pesanan"}` }}
          exportSpec={{ dataset: "sales_orders", label: `pesanan-${keadaan === "belum" ? "belum-diverifikasi" : keadaan}`, search: d.q,
            screenFilter: `keep_pending:${keadaan === "keep" && perBarang ? "keep_barang" : keadaan}` }} />} />
      <DetailPopup open={!!dibuka} onClose={() => setBarang("")} testId={`${tp}-barang`} maxWidth="max-w-5xl" title={dibuka?.product_name}
        subtitle={dibuka && `${keadaan === "keep" ? `${formatQty(dibuka.qty)} ${dibuka.unit} ditahan` : `${formatQty(dibuka.short_qty)} ${dibuka.unit} ditunggu`} untuk ${dibuka.so_count} pesanan${keadaan === "pending" ? `: ${ringkasAsal(dibuka)}` : ""}`}>
        {dibuka && pesanGagal}
        {dibuka && (
          <ResponsiveTable testId={`${tp}-pemegang`} columns={kolomPemegang(keadaan, dibuka.unit, tp, dibuka.orders)} rows={dibuka.orders} rowKey="order_id"
            what="pesanan" onRowClick={(r) => buka(r.order_id, r.number)} actions={(r) => aksi.tombol(r, { tp, onBuka: buka })} />
        )}
      </DetailPopup>
      {aksi.dialog}
    </Kotak>
  );
}
