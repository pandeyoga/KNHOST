/**
 * DaftarPesananKhusus — daftar pelacak pesanan khusus, satu komponen untuk komputer dan HP (G6-A): angka yang perlu ditindak,
 * cari, tahap, dan tabel (di HP: kartu) berisi perkiraan selesai yang merah bila terlambat. Jumlah per tahap dari server.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Clock, Loader2, PackageCheck, Plus } from "lucide-react";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { PerkiraanTeks } from "./LacakPesanan";
import { barisPesanan, labelTahapPesanan, nilaiPesanan, odPhaseOf, sisaDitutup, StatusPill, tahapOptions } from "./SpecialOrderShared";

const aktif = (o) => (o.items || []).filter((i) => i.status !== "cancelled");
const namaBarang = (o) => {
  const it = aktif(o);
  return `${it[0]?.description || o.title || o.custom_item?.description || "—"}${it.length > 1 ? ` +${it.length - 1} barang` : ""}`;
};
/** Satuan berbeda tidak dijumlah: "120 meter, 40 kg". Jumlah yang berlaku (sesudah batal atau sisa ditutup). */
const jumlahBarang = (o) => {
  const it = (o.items || []).length || o.nilai ? barisPesanan(o) : [o.custom_item || {}];
  const per = it.reduce((m, i) => ({ ...m, [i.unit || "meter"]: (m[i.unit || "meter"] || 0) + Number(i.quantity || 0) }), {});
  return Object.entries(per).map(([u, n]) => `${formatQty(n)} ${u}`).join(", ");
};
/** Nilai yang berlaku; nilai awalnya disebut bila berbeda. */
const nilaiTeks = (o) => (nilaiPesanan(o) > 0 || o.nilai?.grand_total_before ? (
  <>
    <span data-testid={`special-order-total-${o.id}`}>{formatCurrency(nilaiPesanan(o))}</span>
    {o.nilai?.grand_total_before > 0 && <span className="block whitespace-nowrap text-fs-12 font-normal text-kn-text-2">Semula {formatCurrency(o.nilai.grand_total_before)}</span>}
  </>) : "—");

const kolom = (idDitutup) => [
  { key: "number", header: "Nomor", mobile: "subtitle", render: (o) => <><b className="text-kn-action">{o.number || "Tanpa nomor"}</b>{o.origin === "redesign" && <span className="ml-1.5 text-fs-12 text-kn-text-2" data-testid={`special-order-redesign-badge-${o.id}`}>ubah motif</span>}</> },
  { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 170 },
  { key: "barang", header: "Barang", lebar: 220, mobileWrap: true, priority: 3, render: namaBarang },
  // Di layar 1366 kolom Tahap harus tetap terbaca utuh; jumlah tampil di layar lebar, kartu HP, dan unduhan.
  { key: "jumlah", header: "Jumlah", align: "right", priority: 2, className: "hidden 2xl:table-cell", headerClassName: "hidden 2xl:table-cell", render: jumlahBarang },
  { key: "perkiraan", header: "Perkiraan selesai", align: "right", priority: 0, render: (o) => <PerkiraanTeks order={o} /> },
  { key: "expected_delivery", header: "Dibutuhkan", align: "right", priority: 1, render: (o) => (o.expected_delivery ? formatDate(o.expected_delivery) : "—") },
  { key: "total_amount", header: "Nilai", align: "right", mobile: "amount", render: nilaiTeks },
  { key: "status", header: "Tahap", mobile: "badge", lebar: 280, render: (o) => (
    <span className="inline-flex flex-wrap items-center gap-x-1.5">
      <StatusPill status={o.status} phase={odPhaseOf(o)} />
      {sisaDitutup(o) && <span className="text-fs-12 text-kn-warning-text" data-testid={idDitutup(o.id)}>{sisaDitutup(o)}</span>}
    </span>) },
];
const UNDUH = [
  { key: "number", header: "Nomor" }, { key: "customer_name", header: "Pelanggan" }, { key: "barang", header: "Barang", get: namaBarang },
  { key: "jumlah", header: "Jumlah", get: jumlahBarang }, { key: "perkiraan", header: "Perkiraan selesai", get: (o) => o.perkiraan?.tanggal || "" },
  { key: "expected_delivery", header: "Dibutuhkan" }, { key: "total_amount", header: "Nilai", type: "number", get: nilaiPesanan },
  { key: "status", header: "Tahap", get: (o) => labelTahapPesanan(o) },
];
/** Nama uji komputer dan HP (dipertahankan dari layar lamanya). */
const ID = {
  komputer: { bilah: "special-order-toolbar", tahap: "special-order-status-filter", cari: "special-order-search", asal: "special-order-origin-filter",
    buat: "create-special-order-btn", angka: "special-order-stats", tabel: "special-order", galat: "special-order-error", baris: (id) => `special-order-row-${id}`, tutup: (id) => `special-order-closed-${id}` },
  hp: { bilah: "m-special-bilah", tahap: "m-special-tahap", cari: "m-special-cari", asal: "m-special-asal",
    buat: "m-special-new", angka: "m-special-angka", tabel: "m-special", galat: "m-special-load-error", baris: (id) => `m-special-${id}`, tutup: (id) => `m-special-closed-${id}` },
};

/** `tahap`/`onTahap` dipegang layar pemakai (papan beranda bisa membuka daftar yang sudah tersaring). */
export default function DaftarPesananKhusus({ hp = false, tahap, onTahap, onBuka, onBuat, muat = 0 }) {
  const id = hp ? ID.hp : ID.komputer;
  const [data, setData] = useState({ items: [], by_status: {}, terlambat: 0 });
  const [loading, setLoading] = useState(true);
  const [galat, setGalat] = useState(null);
  const [asal, setAsal] = useState("");
  const ambil = useCallback(() => {
    setLoading(true);
    const params = { ...(tahap === "terlambat" ? { terlambat: true } : tahap ? { status: tahap } : {}), ...(asal ? { origin: asal } : {}) };
    axios.get(`${API}/special-orders`, { params })
      .then((r) => { setData(Array.isArray(r.data) ? { items: r.data, by_status: {} } : r.data || {}); setGalat(null); })
      .catch(setGalat).finally(() => setLoading(false));
  }, [tahap, asal]);
  useEffect(() => { ambil(); }, [ambil, muat]);

  const d = useDaftarLokal(data.items || [], (o) => [o.number, o.customer_name, o.title, o.custom_item?.description, ...(o.items || []).map((i) => i.description)], { reset: `${tahap}|${asal}` });
  const stats = data.by_status || {};
  const kartu = (kunci, label, value, icon, tone) => ({ label, value, icon, tone, testId: `${id.angka}-${kunci}`, active: tahap === kunci, onClick: () => onTahap(tahap === kunci ? "" : kunci) });
  const n = (k) => stats[k]?.count || 0;
  return (
    <div className="grid gap-3">
      <MetricRow testId={id.angka} items={[
        kartu("terlambat", "Terlambat", data.terlambat || 0, AlertTriangle, "danger"), kartu("pending_approval", "Menunggu persetujuan", n("pending_approval"), Clock),
        kartu("in_production", "Produksi", n("in_production"), Loader2), kartu("ready", "Siap dikirim", n("ready"), PackageCheck)]} />
      <ListToolbar testId={id.bilah} count={`${d.shown.length} pesanan`}
        actions={onBuat && <Button jenis="utama" icon={Plus} onClick={onBuat} testId={id.buat}>Buat pesanan khusus</Button>}>
        <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari nomor, pelanggan, atau barang" testId={id.cari} />
        <KNSelect data-testid={id.tahap} aria-label="Tahap" className="field !w-auto" value={tahap} onValueChange={onTahap}
          options={[...tahapOptions(stats), { value: "terlambat", label: `Terlambat (${data.terlambat || 0})` }]} />
        <KNSelect data-testid={id.asal} aria-label="Asal pesanan" className="field !w-auto min-w-[150px]" value={asal} onValueChange={setAsal}
          options={[{ value: "", label: "Semua asal" }, { value: "special_order", label: "Pesanan baru" }, { value: "redesign", label: "Ubah motif" }]} />
      </ListToolbar>
      <ResponsiveTable testId={id.tabel} rowTestId={(o) => id.baris(o.id)} mode={hp ? "cards" : "auto"} columns={kolom(id.tutup)} rows={d.pageRows}
        loading={loading} error={galat} onRetry={ambil} what="pesanan khusus" empty="Belum ada pesanan khusus."
        filtered={Boolean(tahap || asal || d.q)} onReset={() => { onTahap(""); setAsal(""); d.setQ(""); }} onRowClick={onBuka}
        footer={<PaginationBar {...d.pager} label="pesanan" testId={`${id.tabel}-halaman`}
          exportConfig={{ columns: UNDUH, rows: d.pageRows, fetchAll: async () => d.shown, filename: "pesanan-khusus" }}
          exportSpec={{ dataset: "special_orders", label: "pesanan-khusus", search: d.q, sort: [{ key: "created_at", dir: "desc" }],
            filters: [...(tahap === "terlambat" ? [["terlambat", "eq", true], ["status", "ne", "shipped"], ["status", "ne", "done"], ["status", "ne", "cancelled"]] : [["status", "eq", tahap]]), ["origin", asal === "special_order" ? "ne" : "eq", asal && "redesign"]] }} />} />
    </div>
  );
}
