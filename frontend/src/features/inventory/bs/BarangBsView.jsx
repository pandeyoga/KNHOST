/**
 * BarangBsView (BSK-T9, spec §13) — Gudang › Stok & ATP › **Barang BS**: stok BS (barang sortir) per roll dan per
 * karung kiloan, terima karung, turunkan roll ke BS, cetak label, turunkan nilai.
 *
 * Bagian layar = chip (`FilterChips`; layar ini sendiri tab hub Stok & ATP, tingkat berikutnya = chip, INV-UI-14).
 * Sekarang satu bagian: "Stok BS" (Task 11 menambah "Penghapusan"). Wewenang dari izin (`can`): `bs.view` melihat,
 * `bs.create` Terima karung / Turunkan ke BS, `bs.approve` Turunkan nilai, `costing.view` kolom Nilai. Mode "Semua PT":
 * daftar tetap tampil, tombol buat nonaktif dengan alasan tertulis (server menolak menulis tanpa satu PT).
 * `onJual` / `onAjukanHapus` (Task 11) diteruskan ke daftar; tombolnya tersembunyi bila kosong.
 * Tautan dokumen penurunan nilai (PK-44) membuka daftar yang disaring ke nomor rollnya.
 */
import { useState } from "react";
import { ArrowDownWideNarrow, PackagePlus, RefreshCw } from "lucide-react";
import FilterChips from "../../../components/FilterChips";
import FocusNotice from "../../../components/FocusNotice";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import EntityGatedButton, { EntityGateNote } from "../../../components/EntityGatedButton";
import useFocusDoc from "../../../hooks/useFocusDoc";
import { can } from "../../../config/roles";
import BsStokList from "./BsStokList";
import BsTerimaKarungModal from "./BsTerimaKarungModal";
import BsTurunkanModal from "./BsTurunkanModal";

export const TEKS_TANPA_AKSES = "Anda belum punya akses untuk melihat barang BS (barang sortir). Minta Admin menambahkan akses 'Barang BS'.";
export const BAGIAN = [{ key: "stok", label: "Stok BS" }];

export default function BarangBsView({ currentUser, selectedEntity = "all", focusDoc, onClearFocus, onJual, onAjukanHapus }) {
  const perms = currentUser?.permissions || {};
  const bolehLihat = can(perms, "bs", "view");
  const bolehBuat = can(perms, "bs", "create");
  const [bagian, setBagian] = useState("stok");
  const [modal, setModal] = useState("");          // "" | "karung" | "turun"
  const [segar, setSegar] = useState(0);
  const [awalQ, setAwalQ] = useState("");

  // `focusDoc.number` = nomor roll dokumen penurunan nilai (doc_refs `number_field` = roll_no); `focus_id` = id dokumennya.
  // Ada nomor → daftar disaring ke roll itu. Tanpa nomor → daftar utuh + catatan netral (bukan "tidak ditemukan").
  const [catatan, setCatatan] = useState("");
  const fokus = useFocusDoc(focusDoc, "bs_penurunan_nilai", (_id, fd) => {
    setBagian("stok");
    if (fd?.number) { setAwalQ(fd.number); setCatatan(""); } else { setAwalQ(""); setCatatan("Nomor roll untuk dokumen ini tidak diketahui; menampilkan seluruh Stok BS."); }
    return true;
  }, onClearFocus);

  if (!bolehLihat) return <div className="empty-state" data-testid="bs-no-access">{TEKS_TANPA_AKSES}</div>;
  const muatUlang = () => setSegar((n) => n + 1);

  return (
    <div className="grid gap-3" data-testid="barang-bs-view">
      <FilterChips testId="bs-bagian" ariaLabel="Bagian barang BS" value={bagian} onChange={setBagian} options={BAGIAN} />
      <FocusNotice {...fokus} testId="bs-focus-notice" />
      {catatan && <div className="notice-bar" role="status" data-testid="bs-focus-catatan"><span>{catatan}</span></div>}
      <EntityScopeBanner testId="bs-scope" />
      <div className="flex flex-wrap items-center gap-2" data-testid="bs-toolbar">
        <button type="button" className="icon-button" onClick={muatUlang} aria-label="Muat ulang" data-testid="bs-refresh">
          <RefreshCw size={14} aria-hidden="true" /></button>
        {bolehBuat && (
          <>
            <EntityGatedButton selectedEntity={selectedEntity} what="menerima karung BS" hint={false} aria-describedby="bs-buat-catatan"
              data-testid="bs-terima-karung" className="primary-button btn-sm whitespace-nowrap" onClick={() => setModal("karung")}>
              <PackagePlus size={14} aria-hidden="true" /> Terima karung</EntityGatedButton>
            <EntityGatedButton selectedEntity={selectedEntity} what="menurunkan roll ke BS" hint={false} aria-describedby="bs-buat-catatan"
              data-testid="bs-turunkan" className="secondary-button btn-sm whitespace-nowrap" onClick={() => setModal("turun")}>
              <ArrowDownWideNarrow size={14} aria-hidden="true" /> Turunkan ke BS</EntityGatedButton>
          </>)}
      </div>
      {bolehBuat && <EntityGateNote selectedEntity={selectedEntity} what="menerima karung atau menurunkan roll ke BS" testId="bs-buat-catatan" />}
      {bagian === "stok" && (
        <BsStokList entityId={selectedEntity} perms={perms} refreshKey={segar} awalQ={awalQ} onJual={onJual} onAjukanHapus={onAjukanHapus} />)}
      <BsTerimaKarungModal open={modal === "karung"} onClose={() => setModal("")} entityId={selectedEntity} onDone={muatUlang} />
      <BsTurunkanModal open={modal === "turun"} onClose={() => setModal("")} entityId={selectedEntity} perms={perms} onDone={muatUlang} />
    </div>
  );
}
