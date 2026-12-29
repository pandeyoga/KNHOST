/**
 * Masuk — barang yang datang ke gudang (tab Masuk). Yang harus diterima di atas; yang menunggu pemeriksa mutu di saringan sendiri.
 * Rincian satu barang = `Terima`.
 */
import { useEffect, useMemo, useState } from "react";
import { ListFilter } from "lucide-react";
import Button from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import { locationOptions, useLocationScopeSummary } from "../../../components/LocationScopeBar";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { useEntityScope } from "../../../context/EntityScopeContext";
import SaringanKerja, { KeteranganKerja, useSaringanKerja } from "../../wms/SaringanKerja";
import { LIVE_TOPICS_MOBILE_TASKS } from "../../wms/liveWmsTopics";
import { ChipSaring, KartuKerja, Keadaan, Kemajuan, TombolBawah, cocokCari, useMuat } from "./bagian";
import Terima from "./Terima";
import TombolFoto from "./TombolFoto";

const TERIMA = ["waiting_goods", "pending"];
const SEDANG = ["receiving", "in_progress", "qc_check", "put_away"];
const kelompok = (t) => (TERIMA.includes(t.status) ? "terima" : SEDANG.includes(t.status) ? "sedang" : "tunggu");
const urutDatang = (a, b) => (b.terlambat ? 1 : 0) - (a.terlambat ? 1 : 0) || String(a.tanggal_datang || "9").localeCompare(String(b.tanggal_datang || "9"));

const KERJA = "kerja";      // lokasi kerja akun: di kepala layar nilainya kosong
/** Gudang yang dilihat, pilihan yang sama dengan di kepala layar. */
function useLihatGudang() {
  const { lokasiHp, selectedEntity } = useEntityScope() || {};
  const ringkasan = useLocationScopeSummary(lokasiHp?.nilai || "", selectedEntity, Boolean(lokasiHp));
  const opsi = lokasiHp && ringkasan?.view ? locationOptions(ringkasan) : [];
  return opsi.length > 1 ? { opsi: opsi.map((o) => ({ value: o.value || KERJA, label: o.label })), nilai: lokasiHp.nilai || KERJA, disaring: Boolean(lokasiHp.nilai), pilih: (v) => lokasiHp.pilih(v === KERJA ? "" : v) } : null;
}

/** Saringan gudang dan pekerjaan (kapan, kota, pengantar, pemasok) yang terlipat; sama dengan layar komputer. */
export function LipatSaringan({ kerja, testId }) {
  const [buka, setBuka] = useState(false);
  const gudang = useLihatGudang();
  const jumlah = kerja.jumlahSaringan + (gudang?.disaring ? 1 : 0);
  const hapus = () => { kerja.kosongkan(); if (gudang?.disaring) gudang.pilih(KERJA); };
  if (!kerja.pilihan?.kapan && !gudang) return null;
  return (
    <>
      <Button className="btn-touch w-full" icon={ListFilter} aria-expanded={buka} onClick={() => setBuka((v) => !v)} testId={`${testId}-saring`}>
        Saring{jumlah ? ` (${jumlah})` : ""}</Button>
      {buka && (
        <div className="m-card space-y-2 p-3" data-testid={`${testId}-saring-isi`}>
          {gudang && <KNSelect className="kn-input-touch text-left" aria-label="Gudang" value={gudang.nilai} onValueChange={gudang.pilih} options={gudang.opsi} data-testid={`${testId}-saring-gudang`} />}
          <SaringanKerja kerja={kerja} hp testId={`${testId}-kerja`} />
          {jumlah > 0 && <Button className="btn-touch w-full" onClick={hapus} testId={`${testId}-saring-kosong`}>Hapus saringan</Button>}
        </div>
      )}
    </>
  );
}

export default function Masuk({ user, buka, muatan, selesaiMuatan }) {
  const kerja = useSaringanKerja("masuk");
  const daftar = useMuat("/wms/tasks", { params: { jenis: "inbound", ...kerja.param }, topik: LIVE_TOPICS_MOBILE_TASKS.inbound,
    saring: (d) => (Array.isArray(d) ? d : []).filter((t) => (t.flow_type || t.type) === "inbound") });
  const [bagian, setBagian] = useState("");
  const [q, setQ] = useState("");
  const [pilih, setPilih] = useState("");
  const baris = useMemo(() => [...daftar.baris].sort(urutDatang), [daftar.baris]);
  const n = { terima: 0, sedang: 0, tunggu: 0 };
  baris.forEach((t) => { n[kelompok(t)] += 1; });
  const aktif = bagian || (n.terima ? "terima" : n.sedang ? "sedang" : n.tunggu ? "tunggu" : "terima");
  // Dari kartu roll / meja: langsung ke barangnya. Dari notifikasi PO: daftar disaring nomornya.
  useEffect(() => { if (muatan?.cari) { setQ(muatan.cari); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (muatan?.ref?.id && daftar.data) { setPilih(muatan.ref.id); selesaiMuatan?.(); } }, [muatan, daftar.data]);   // eslint-disable-line react-hooks/exhaustive-deps
  const terbuka = baris.find((t) => t.id === pilih);
  const [terakhir, setTerakhir] = useState(null);   // tugas yang baru selesai hilang dari daftar; hasilnya tetap tampil
  useEffect(() => { if (terbuka) setTerakhir(terbuka); }, [terbuka]);
  if (pilih && (terbuka || terakhir?.id === pilih)) {
    return <Terima task={terbuka || terakhir} user={user} buka={buka} onTutup={() => { setPilih(""); daftar.muat({ quiet: true }); }} onBerubah={() => daftar.muat({ quiet: true })} />;
  }
  const tampil = baris.filter((t) => (q.trim() ? true : kelompok(t) === aktif)
    && cocokCari(q, t.product_name, t.sku, t.po_number, t.supplier_name, t.warehouse_name, t.work_entity_name));
  return (
    <div className="space-y-3" data-testid="hp-masuk">
      <SearchInput value={q} onChange={setQ} placeholder="Cari barang, nomor PO, atau pemasok" ariaLabel="Cari barang masuk" testId="hp-masuk-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-masuk-bagian" nilai={q.trim() ? "" : aktif} onPilih={(k) => { setQ(""); setBagian(k); }} pilihan={[
        { key: "terima", label: "Harus diterima", n: n.terima }, { key: "sedang", label: "Sedang diterima", n: n.sedang },
        n.tunggu > 0 && { key: "tunggu", label: "Menunggu keputusan", n: n.tunggu }]} />
      <LipatSaringan kerja={kerja} testId="hp-masuk" />
      <Keadaan muat={daftar} apa="barang masuk" jumlah={tampil.length} saring={Boolean(q.trim() || kerja.aktif)} onReset={() => { setQ(""); kerja.kosongkan(); }}
        kosong="Tidak ada barang yang harus diterima di sini." testId="mw-task">
        <div className="space-y-2" data-testid="mw-task-list-inbound">
          {tampil.map((t) => (
            <KartuKerja key={t.id} testId={`mw-task-${t.id}`} className={daftar.segar(t.id)} onBuka={() => setPilih(t.id)}
              judul={t.product_name || t.sku || "Barang tanpa nama"} pt={t.work_entity_id}
              lencana={<StatusBadge status={t.status} domain="task_hp" testId={`mw-task-status-${t.id}`} />}
              keterangan={[[t.po_number, t.supplier_name].filter(Boolean).join(" · "), t.warehouse_name, <KeteranganKerja key="k" task={t} arah="masuk" />]}>
              <Kemajuan sudah={t.received_qty} total={t.expected_qty} satuan={t.unit} rinci={Number(t.expected_rolls) > 0 ? `${t.expected_rolls} roll` : ""}
                testId={`mw-task-kemajuan-${t.id}`} />
            </KartuKerja>
          ))}
        </div>
      </Keadaan>
      {can(user?.permissions, "goods_receipt", "create") && (
        <TombolBawah testId="hp-masuk-bawah"><TombolFoto onFoto={(foto) => buka("surat-jalan", { foto })} testId="mobile-open-grn" /></TombolBawah>)}
    </div>
  );
}
