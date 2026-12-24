/** Bs — barang BS: dua pekerjaan gudangnya (terima karung, turunkan roll ke BS) menempel di bawah, stoknya di atas. */
import { useEffect, useState } from "react";
import { ArrowDownWideNarrow, PackagePlus } from "lucide-react";
import Button from "../../../components/Button";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { formatQty } from "../../../utils/formatters";
import BsTerimaKarungModal from "../../inventory/bs/BsTerimaKarungModal";
import BsTurunkanModal from "../../inventory/bs/BsTurunkanModal";
import { ChipSaring, KartuKerja, Keadaan, TombolBawah, cocokCari, useMuat } from "./bagian";

export default function Bs({ user, buka, muatan, selesaiMuatan }) {
  const daftar = useMuat("/bs/stok", { params: { page: 1, page_size: 200 }, topik: ["bs", "inventory"] });
  const [q, setQ] = useState("");
  const [bentuk, setBentuk] = useState("karung");
  const [terima, setTerima] = useState(false);
  const [turun, setTurun] = useState(null);   // roll awal yang dibawa dari kartu roll
  const boleh = can(user?.permissions, "bs", "create");
  useEffect(() => { if (muatan) { setTurun(muatan.roll ? [muatan.roll] : []); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const n = (b) => daftar.baris.filter((x) => x.bentuk === b).length;
  const tampil = daftar.baris.filter((x) => (q.trim() ? true : x.bentuk === bentuk) && cocokCari(q, x.nomor, x.produk, x.gudang, x.pt));
  const selesai = () => daftar.muat({ quiet: true });
  return (
    <div className="space-y-3" data-testid="hp-bs">
      <SearchInput value={q} onChange={setQ} placeholder="Cari nomor karung, roll, atau jenis" ariaLabel="Cari barang BS" testId="hp-bs-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-bs-bentuk" nilai={q.trim() ? "" : bentuk} onPilih={(k) => { setQ(""); setBentuk(k); }} pilihan={[{ key: "karung", label: "Karung", n: n("karung") }, { key: "roll", label: "Roll", n: n("roll") }]} />
      <Keadaan muat={daftar} apa="barang BS" jumlah={tampil.length} saring={Boolean(q.trim())} onReset={() => setQ("")} kosong={`Belum ada ${bentuk} BS.`} testId="hp-bs-daftar">
        <div className="space-y-2">
          {tampil.map((x) => <KartuKerja key={x.id} testId={`hp-bs-${x.id}`} className={daftar.segar(x.id)} judul={x.nomor} pt={x.owner_entity_id}
            onBuka={x.bentuk === "roll" ? () => buka("scan", { kode: x.nomor }) : undefined}
            lencana={x.keadaan === "menunggu_hapus" ? <StatusBadge tone="warning" label="Menunggu dihapus" /> : null}
            keterangan={[`${x.produk}, ${formatQty(x.qty)} ${x.unit}`, x.gudang, x.umur_hari > 0 && `${x.umur_hari} hari di gudang`]} />)}
        </div>
      </Keadaan>
      {boleh && (
        <TombolBawah testId="hp-bs-bawah">
          <Button jenis="utama" className="btn-touch btn-primary-cta" icon={PackagePlus} onClick={() => setTerima(true)} testId="hp-bs-terima">Terima karung</Button>
          <Button jenis="utama" className="btn-touch btn-primary-cta" icon={ArrowDownWideNarrow} onClick={() => setTurun([])} testId="hp-bs-turun">Turunkan ke BS</Button>
        </TombolBawah>)}
      <BsTerimaKarungModal open={terima} onClose={() => setTerima(false)} onDone={selesai} />
      <BsTurunkanModal open={Boolean(turun)} rollAwal={turun || []} onClose={() => setTurun(null)} perms={user?.permissions} onDone={selesai} />
    </div>
  );
}
