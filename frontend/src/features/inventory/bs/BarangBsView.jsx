/**
 * BarangBsView (BSK-T9, spec §13) — Gudang › Stok Barang › **Barang BS**: stok BS (barang sortir) per roll dan per
 * karung kiloan, terima karung, turunkan roll ke BS, cetak label, turunkan nilai.
 *
 * Bagian layar = tab kedua (`PageTabs`), kepala kartu isinya (INV-UI-14).
 * Dua bagian: "Stok BS" dan "Penghapusan" (BSK-T11). Wewenang dari izin (`can`): `bs.view` melihat,
 * `bs.create` Terima karung / Turunkan ke BS / Ajukan hapus, `bs.approve` Turunkan nilai (dan Setujui/Tolak hapus),
 * `order.create` Jual (Pesanan BS), `costing.view` kolom Nilai. Mode "Semua PT": daftar tetap tampil, tombol buat nonaktif
 * dengan alasan tertulis (server menolak menulis tanpa satu PT).
 * Jual / Ajukan hapus membuka pop-up dari barang terpilih di Stok BS; Pesanan BS yang jadi dibuka lewat `onBukaPesanan`
 * (bawaan: navigasi ke layar Pesanan dengan fokus nomornya).
 * Tautan dokumen penurunan nilai (PK-44) membuka daftar yang disaring ke nomor rollnya; tautan dokumen penghapusan
 * (`focusDoc.focus_type "bs_penghapusan"` / tab `penghapusan`) membuka tab Penghapusan dengan rincian dokumennya; antrean
 * persetujuan `bs_hapus` membawa preset `{bagian: "penghapusan", status: "menunggu"}` (`useViewPreset("stock-bs")`).
 */
import { useState } from "react";
import { ArrowDownWideNarrow, PackagePlus, RefreshCw } from "lucide-react";
import PageTabs from "../../../components/PageTabs";
import FocusNotice from "../../../components/FocusNotice";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import EntityGatedButton, { EntityGateNote } from "../../../components/EntityGatedButton";
import EmptyState from "../../../components/EmptyState";
import { IconButton } from "../../../components/Button";
import useFocusDoc from "../../../hooks/useFocusDoc";
import useViewPreset from "../../../hooks/useViewPreset";
import { useAppNav } from "../../../context/AppNavContext";
import { can } from "../../../config/roles";
import BsStokList from "./BsStokList";
import BsTerimaKarungModal from "./BsTerimaKarungModal";
import BsTurunkanModal from "./BsTurunkanModal";
import BsJualModal from "./BsJualModal";
import BsAjukanHapusModal from "./BsAjukanHapusModal";
import BsPenghapusanView from "./BsPenghapusanView";

export const TEKS_TANPA_AKSES = "Anda belum punya akses untuk melihat barang BS (barang sortir). Minta Admin menambahkan akses 'Barang BS'.";
export const BAGIAN = [{ key: "stok", label: "Stok BS" }, { key: "penghapusan", label: "Penghapusan" }];
const JENIS_FOKUS = ["bs_penurunan_nilai", "bs_penghapusan"];

export default function BarangBsView({ currentUser, selectedEntity = "all", focusDoc, onClearFocus, onBukaPesanan }) {
  const perms = currentUser?.permissions || {};
  const bolehLihat = can(perms, "bs", "view");
  const bolehBuat = can(perms, "bs", "create");
  const bolehJual = can(perms, "order", "create");
  const nav = useAppNav();
  const [bagian, setBagian] = useState("stok");
  const [modal, setModal] = useState("");          // "" | "karung" | "turun" | "jual" | "hapus"
  const [barang, setBarang] = useState([]);        // barang terpilih untuk Jual / Ajukan hapus
  const [awalHapus, setAwalHapus] = useState(null);  // {status, nonce} dari antrean persetujuan
  const [fokusHapus, setFokusHapus] = useState(null); // {id, number, nonce} dari tautan dokumen penghapusan
  const [segar, setSegar] = useState(0);
  const [awalQ, setAwalQ] = useState("");

  // `focusDoc.number` = nomor roll dokumen penurunan nilai (doc_refs `number_field` = roll_no); `focus_id` = id dokumennya.
  // Ada nomor → daftar disaring ke roll itu. Tanpa nomor → daftar utuh + catatan netral (bukan "tidak ditemukan").
  const [catatan, setCatatan] = useState("");
  const fokus = useFocusDoc(focusDoc, JENIS_FOKUS, (id, fd) => {
    if (fd?.focus_type === "bs_penghapusan") {
      setBagian("penghapusan"); setFokusHapus({ id, number: fd.number || "", nonce: fd.nonce || String(Date.now()) });
      return true;
    }
    setBagian("stok");
    if (fd?.number) { setAwalQ(fd.number); setCatatan(""); } else { setAwalQ(""); setCatatan("Nomor roll untuk dokumen ini tidak diketahui; menampilkan seluruh Stok BS."); }
    return true;
  }, onClearFocus);

  useViewPreset("stock-bs", (p) => {
    if (p.bagian === "penghapusan") { setBagian("penghapusan"); setAwalHapus({ status: p.status || "", nonce: p.nonce }); }
    else if (p.bagian === "stok") setBagian("stok");
  });

  if (!bolehLihat) return <EmptyState kind="forbidden" testId="bs-no-access" title={TEKS_TANPA_AKSES} text="" />;
  const muatUlang = () => setSegar((n) => n + 1);
  const bukaModal = (nama) => (terpilih) => { setBarang(terpilih); setModal(nama); };
  const pesananJadi = (o) => {
    setModal(""); muatUlang();
    if (onBukaPesanan) onBukaPesanan(o);
    else nav.go("orders", { focus: { type: "sales_order", id: o?.id, number: o?.number } });
  };
  // T-38 — tombolnya berlaku untuk kedua tab, jadi letaknya di ujung kanan bilah tabnya; bilah di bawahnya hanya mencari dan menyaring.
  const aksi = (
    <>
      <IconButton icon={RefreshCw} label="Muat ulang" testId="bs-refresh" onClick={muatUlang} />
      {bolehBuat && (
        <>
          <EntityGatedButton selectedEntity={selectedEntity} what="menurunkan roll ke BS" hint={false} aria-describedby="bs-buat-catatan"
            data-testid="bs-turunkan" className="secondary-button whitespace-nowrap max-sm:[&>svg]:hidden" onClick={() => setModal("turun")}>
            <ArrowDownWideNarrow size={14} aria-hidden="true" /> Turunkan ke BS</EntityGatedButton>
          <EntityGatedButton selectedEntity={selectedEntity} what="menerima karung BS" hint={false} aria-describedby="bs-buat-catatan"
            data-testid="bs-terima-karung" className="primary-button whitespace-nowrap max-sm:[&>svg]:hidden" onClick={() => setModal("karung")}>
            <PackagePlus size={14} aria-hidden="true" /> Terima karung</EntityGatedButton>
        </>)}
    </>
  );

  return (
    <div className="grid gap-3" data-testid="barang-bs-view">
      <FocusNotice {...fokus} testId="bs-focus-notice" />
      {catatan && <div className="notice-bar" role="status" data-testid="bs-focus-catatan"><span>{catatan}</span></div>}
      <EntityScopeBanner testId="bs-scope" className="" />
      {bolehBuat && <EntityGateNote selectedEntity={selectedEntity} what="menerima karung atau menurunkan roll ke BS" testId="bs-buat-catatan" />}
      <PageTabs testId="bs-bagian" ariaLabel="Bagian barang BS" value={bagian} onChange={setBagian} tabs={BAGIAN} aksi={aksi} />
      {bagian === "stok" && (
        <BsStokList entityId={selectedEntity} perms={perms} refreshKey={segar} awalQ={awalQ}
          onJual={bolehJual ? bukaModal("jual") : undefined} onAjukanHapus={bolehBuat ? bukaModal("hapus") : undefined} />)}
      {bagian === "penghapusan" && (
        <BsPenghapusanView entityId={selectedEntity} perms={perms} refreshKey={segar} awal={awalHapus} fokus={fokusHapus} />)}
      <BsTerimaKarungModal open={modal === "karung"} onClose={() => setModal("")} entityId={selectedEntity} onDone={muatUlang} />
      <BsTurunkanModal open={modal === "turun"} onClose={() => setModal("")} entityId={selectedEntity} perms={perms} onDone={muatUlang} />
      <BsJualModal open={modal === "jual"} onClose={() => setModal("")} entityId={selectedEntity} items={barang} perms={perms} onDone={pesananJadi} />
      <BsAjukanHapusModal open={modal === "hapus"} onClose={() => setModal("")} entityId={selectedEntity} items={barang} onDone={muatUlang} />
    </div>
  );
}
