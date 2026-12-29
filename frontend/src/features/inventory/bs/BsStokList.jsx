/**
 * BsStokList (BSK-T9, spec §13) — daftar Stok BS (barang sortir): roll BS dan karung kiloan yang masih ada fisiknya.
 *
 * Sumber `GET /api/bs/stok` (amplop halaman). Saringan di bilah daftar: bentuk (Semua bentuk · Roll · Karung) dan keadaan
 * (Tersedia · Dipesan · Menunggu hapus · Diklaim ke pemasok · Masih bernilai). Kolom `Nilai` hanya untuk pemegang
 * `costing.view` (server juga tidak mengirimnya). Aksi atas baris terpilih: `Cetak label` (antrean printer gudang),
 * `Turunkan nilai` (`bs.approve`, konfirmasi menyebut total nilai dan PT), serta `Jual`/`Ajukan hapus` yang hanya
 * muncul bila layar pemanggil mengisi `onJual` (izin `order.create`) / `onAjukanHapus` (izin `bs.create`), diisi BarangBsView (BSK-T11).
 */
import { useEffect, useMemo, useState } from "react";
import { Printer, TrendingDown, ShoppingCart, Trash2 } from "lucide-react";
import usePagedList from "../../../hooks/usePagedList";
import useIntentKey from "../../../hooks/useIntentKey";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import SaringanPt from "../../../components/SaringanPt";
import { useEntityScope } from "../../../context/EntityScopeContext";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { queuedLabelText } from "../../../utils/labelQueue";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import { KirimLabelQrModal } from "../../rfid/KirimLabelQr";
import { BENTUK_OPSI, KEADAAN_LABEL, KEADAAN_OPSI, STOK_ENDPOINT, turunkanNilai } from "./bsApi";
import Button from "../../../components/Button";

export const TEKS_KOSONG = "Belum ada barang BS di gudang ini. Barang sortir dari makloon, karung kiloan, dan roll yang diturunkan ke BS tampil di sini.";
/** Lencana keadaan: warnanya sama dengan lencana lain (hijau = bisa dipakai, kuning = menunggu keputusan). */
const NADA = { tersedia: "success", dipesan: "info", menunggu_hapus: "warning", klaim: "warning" };
const adaSaringan = (bentuk, keadaan, q) => Boolean(bentuk || keadaan || q);

export default function BsStokList({ entityId = "", perms = {}, onJual, onAjukanHapus, refreshKey = 0, awalQ = "" }) {
  const lihatNilai = can(perms, "costing", "view");
  const bolehSetuju = can(perms, "bs", "approve");
  const bolehCetak = can(perms, "wms", "scan");
  const [bentuk, setBentuk] = useState("");
  const [keadaan, setKeadaan] = useState("");
  const [q, setQ] = useState(awalQ);
  const [pilih, setPilih] = useState({});          // id → baris
  const [galat, setGalat] = useState("");
  const [info, setInfo] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const kunciNilai = useIntentKey("bsnilai");

  const params = useMemo(() => {
    const p = {};
    if (bentuk) p.bentuk = bentuk;
    if (keadaan) p.keadaan = keadaan;
    if (entityId && entityId !== "all") p.entity_id = entityId;
    return p;
  }, [bentuk, keadaan, entityId]);
  const paged = usePagedList(STOK_ENDPOINT, { pageSize: 50, params, search: q });
  const { refresh } = paged;
  useEffect(() => { if (refreshKey) { setPilih({}); refresh(); } }, [refreshKey]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setPilih({}); }, [bentuk, keadaan, q, entityId, paged.page]);
  useEffect(() => { if (awalQ) setQ(awalQ); }, [awalQ]);

  const terpilih = Object.values(pilih);
  const bernilai = terpilih.filter((r) => r.bernilai);
  const { menuGudang } = useEntityScope() || {};
  const semuaPt = entityId === "all" && !menuGudang;   // di menu gudang PT-nya punya kolom sendiri (T-41)
  const ganti = (set) => (k) => { set(k || ""); setInfo(""); };

  const kolom = [
    { key: "pilih", header: "", mobile: "hidden", render: (r) => (
      <input type="checkbox" aria-label={`Pilih ${r.nomor}`} data-testid={`bs-pilih-${r.id}`} checked={Boolean(pilih[r.id])}
        onChange={(e) => setPilih((s) => { const n = { ...s }; if (e.target.checked) n[r.id] = r; else delete n[r.id]; return n; })} />) },
    { key: "nomor", header: "Nomor", mobile: "title", render: (r) => <span className="font-bold text-kn-action">{r.nomor}</span> },
    { key: "bentuk", header: "Bentuk", priority: 5, render: (r) => (r.bentuk === "karung" ? "Karung" : "Roll") },
    { key: "produk", header: "Barang", mobile: "subtitle", lebar: 280, tetap: true, render: (r) => r.produk || "—" },
    { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${r.unit || ""}`.trim() },
    { key: "gudang", header: "Gudang", priority: 1, render: (r) => (
      <span>{r.gudang || "—"}{semuaPt && r.pt ? <span className="block text-fs-12 text-kn-text-2">{r.pt}</span> : null}</span>) },
    { key: "asal", header: "Asal", priority: 4, render: (r) => (
      <span>{r.asal?.label || "Belum tercatat"}{r.asal?.ref_number ? <span className="block text-fs-12 text-kn-text-2">{r.asal.ref_number}</span> : null}</span>) },
    { key: "keadaan", header: "Keadaan", mobile: "badge", render: (r) => <StatusBadge tone={NADA[r.keadaan] || "neutral"} label={KEADAAN_LABEL[r.keadaan] || r.keadaan || "Belum diketahui"} /> },
    { key: "umur_hari", header: "Umur", align: "right", priority: 3, render: (r) => `${formatQty(r.umur_hari)} hari` },
    ...(lihatNilai ? [{ key: "nilai", header: "Nilai", align: "right", priority: 2, render: (r) => formatCurrency(r.nilai) }] : []),
  ];

  const csvKolom = [
    { header: "Nomor", key: "nomor" },
    { header: "Bentuk", get: (r) => (r.bentuk === "karung" ? "Karung" : "Roll") },
    { header: "Barang", key: "produk" },
    { header: "Jumlah", key: "qty", type: "num" },
    { header: "Satuan", key: "unit" },
    { header: "Gudang", key: "gudang" },
    { header: "Asal", get: (r) => [r.asal?.label, r.asal?.ref_number].filter(Boolean).join(" ") },
    { header: "Keadaan", get: (r) => KEADAAN_LABEL[r.keadaan] || r.keadaan },
    { header: "Umur (hari)", key: "umur_hari", type: "int" },
    ...(lihatNilai ? [{ header: "Nilai", key: "nilai", type: "num" }] : []),
  ];

  const [cetak, setCetak] = useState(false);   // G3-B — pilih printer tujuannya dulu

  async function turunNilai() {
    setGalat(""); setInfo("");
    const pt = [...new Set(bernilai.map((r) => r.pt).filter(Boolean))].join(", ") || "PT aktif";
    const total = bernilai.reduce((s, r) => s + Number(r.nilai || 0), 0);
    const nilaiTeks = lihatNilai ? `Total nilai buku saat ini ${formatCurrency(total)}` : "Nilai buku tidak ditampilkan untuk akun ini";
    const alasan = await askReason({
      title: `Turunkan nilai ${bernilai.length} barang BS?`, danger: true, confirmLabel: "Turunkan nilai",
      message: `${nilaiTeks} di ${pt}. Nilai diturunkan sesuai pengaturan dan dicatat di pembukuan ${pt}.`,
      reasonLabel: "Alasan turun nilai", testId: "bs-nilai-confirm",
    });
    if (alasan === null || alasan === undefined) return;
    setSibuk(true);
    try {
      const body = { roll_ids: bernilai.map((r) => r.id), alasan };
      const h = await kunciNilai.send(body, (kunci) => turunkanNilai({ ...body, kunci }));
      setInfo(`${h.jumlah ?? bernilai.length} barang BS sudah diturunkan nilainya.`);
      setPilih({}); refresh();
    } catch (e) { setGalat(apiErrorText(e, "Nilai belum bisa diturunkan.")); } finally { setSibuk(false); }
  }

  const kosong = adaSaringan(bentuk, keadaan, q) ? "Tidak ada barang BS yang cocok dengan saringan ini." : TEKS_KOSONG;
  const memilih = terpilih.length > 0;
  return (
    <section className="grid gap-3" data-testid="bs-stok-list">
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="bs-aksi-error" />}
      {info && <div className="notice-bar success" data-testid="bs-info"><span>{info}</span></div>}
      <ListToolbar testId="bs-toolbar" count={paged.loading && !paged.items.length ? "" : `${formatQty(paged.total ?? paged.items.length)} barang`}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari nomor atau nama barang" testId="bs-search" />
        <SaringanPt />
        <FilterSelect testId="bs-bentuk" ariaLabel="Bentuk barang BS" value={bentuk} onChange={ganti(setBentuk)} options={BENTUK_OPSI} />
        <FilterSelect testId="bs-keadaan" ariaLabel="Keadaan barang BS" value={keadaan} onChange={ganti(setKeadaan)}
          options={[{ key: "", label: "Semua keadaan" }, ...KEADAAN_OPSI.filter((o) => o.key)]} />
        {memilih && (
          <div className="flex basis-full flex-wrap items-center gap-2" data-testid="bs-aksi">
            <span className="text-fs-12 text-kn-text-2" data-testid="bs-terpilih">{terpilih.length} dipilih</span>
            {bolehCetak && (
              <Button kecil icon={Printer} disabled={sibuk} onClick={() => { setGalat(""); setInfo(""); setCetak(true); }} testId="bs-cetak">Cetak label</Button>)}
            {bolehSetuju && bernilai.length > 0 && (
              <Button kecil icon={TrendingDown} disabled={sibuk} onClick={turunNilai} testId="bs-turun-nilai">Turunkan nilai</Button>)}
            {onJual && <Button kecil icon={ShoppingCart} onClick={() => onJual(terpilih)} testId="bs-jual">Jual</Button>}
            {onAjukanHapus && <Button kecil icon={Trash2} onClick={() => onAjukanHapus(terpilih)} testId="bs-ajukan-hapus">Ajukan hapus</Button>}
          </div>
        )}
      </ListToolbar>
      {paged.error ? (
        <ErrorNotice message={paged.error} onRetry={refresh} testId="bs-error" />
      ) : (
        <ResponsiveTable testId="bs-table" rows={paged.items} rowKey="id" rowTestId={(r) => `bs-row-${r.id}`} columns={kolom}
          loading={paged.loading && paged.items.length === 0} empty={<span data-testid="bs-empty">{kosong}</span>}
          footer={(
            <PaginationBar testId="bs-pager" label="barang BS" page={paged.page} pageSize={paged.pageSize} total={paged.total}
              hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
              pageSizeOptions={[20, 50, 100]}
              exportConfig={{ columns: csvKolom, rows: paged.items, fetchAll: paged.fetchAll, filename: "barang-bs" }} />)} />
      )}
      {cetak && <KirimLabelQrModal rolls={terpilih.map((r) => ({ id: r.id, warehouse_id: r.warehouse_id }))} source="stok_bs" onClose={() => setCetak(false)}
        onSent={(j) => { setCetak(false); setInfo(queuedLabelText(j)); }} />}
    </section>
  );
}
