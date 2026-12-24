/**
 * Pindai — tab tengah: pindai roll, lihat kartunya, lakukan pekerjaannya. Roll yang belum bertag dan pendaftaran awal ada di
 * bagian sebelahnya; printer label dan antrean cetaknya paling bawah.
 */
import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import Button from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import PageTabs from "../../../components/PageTabs";
import PrinterStatusWidget from "../../../components/PrinterStatusWidget";
import SearchInput from "../../../components/SearchInput";
import { formatQty } from "../../../utils/formatters";
import AntreanCetakModal from "../../rfid/AntreanCetakModal";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import { LIVE_TOPICS_UNTAGGED } from "../../wms/liveWmsTopics";
import MobileRegistration from "../MobileRegistration";
import KartuRoll, { useKartuRoll } from "../pindai/KartuRoll";
import KotakPindai from "../pindai/KotakPindai";
import useTindakanRoll from "../pindai/useTindakanRoll";
import { Keadaan, cocokCari, useGudang, useMuat } from "./bagian";

const HALAMAN = 30;

function BagianPindai({ buka, muatan, selesaiMuatan }) {
  const k = useKartuRoll();
  // Dibuka dari Stok, Rak, atau Retur: kartunya langsung tampil, tanpa dicatat sebagai pindaian.
  useEffect(() => { if (muatan?.kode) { k.cari(muatan.kode, { catat: false }); selesaiMuatan?.(); } }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const t = useTindakanRoll({ selesai: k.segarkan, buka });
  const [antrean, setAntrean] = useState(false);
  return (
    <div className="space-y-3" data-testid="mw-scan">
      <KotakPindai testId="mw-scan-kotak" onKode={k.cari} hasil={k.hasil} sibuk={k.sibuk} />
      <ErrorNotice message={t.galat} onDismiss={() => t.setGalat("")} testId="mw-scan-galat" />
      {k.kartu ? <KartuRoll kartu={k.kartu} onTindakan={t.jalankan} />
        : <p className="kn-hp-support" data-testid="mw-scan-petunjuk">Arahkan kamera ke kode di label roll, tembak dengan pembaca label, atau ketik nomornya.</p>}
      {t.dialog}
      <div className="m-card space-y-2 p-3" data-testid="mw-printer-status"><p className="kn-hp-info font-semibold">Printer label gudang</p><PrinterStatusWidget compact />
        <Button className="btn-touch w-full" icon={Printer} onClick={() => setAntrean(true)} testId="mw-antrean-cetak">Lihat antrean cetak</Button></div>
      {antrean && <AntreanCetakModal onClose={() => setAntrean(false)} />}
    </div>
  );
}

function BelumTag() {
  const daftar = useMuat("/rfid/untagged-rolls", { topik: LIVE_TOPICS_UNTAGGED });
  const { nama } = useGudang();
  const [q, setQ] = useState("");
  const [tampil, setTampil] = useState(HALAMAN);
  const baris = daftar.baris.filter((r) => cocokCari(q, r.roll_no, r.product_name, r.sku, r.lot, nama(r.warehouse_id)));
  return (
    <div className="space-y-3" data-testid="mw-untagged-list">
      <SearchInput value={q} onChange={(v) => { setQ(v); setTampil(HALAMAN); }} placeholder="Cari nomor roll atau barang" ariaLabel="Cari roll belum bertag" testId="mw-untagged-search" className="kn-search-touch" />
      <Keadaan muat={daftar} apa="roll belum bertag" jumlah={baris.length} saring={Boolean(q.trim())} onReset={() => setQ("")} kosong="Semua roll sudah bertag." testId="mw-untagged">
        <p className="kn-hp-support" data-testid="mw-untagged-count">{daftar.baris.length >= 500 ? "Lebih dari 500 roll" : `${daftar.baris.length} roll`} belum bertag</p>
        <div className="space-y-2">
          {baris.slice(0, tampil).map((r) => (
            <div key={r.id} className={`m-card space-y-2 p-3 ${daftar.segar(r.id)}`} data-testid={`mw-untagged-${r.id}`}>
              <div className="flex items-start justify-between gap-2"><div className="min-w-0"><p className="kn-hp-title">{r.roll_no}</p><p className="kn-hp-support">{r.product_name || r.sku || "Barang tanpa nama"}</p>
                <p className="kn-hp-support">{nama(r.warehouse_id, r.warehouse_name)}{r.length_remaining != null ? ` · ${formatQty(r.length_remaining)} ${r.unit || ""}` : ""}</p></div>
                {r.owner_entity_id && <EntityBadge entityId={r.owner_entity_id} />}</div>
              <PrintRfidButton rollIds={[r.id]} testId={`mw-untagged-print-${r.id}`} label="Cetak label" className="secondary-button btn-touch w-full" title={`Cetak label ${r.roll_no}`} onCreated={() => daftar.muat({ quiet: true })} />
            </div>))}
        </div>
        {baris.length > tampil && <Button className="btn-touch w-full" onClick={() => setTampil((n) => n + HALAMAN)} testId="mw-untagged-more">Tampilkan {Math.min(HALAMAN, baris.length - tampil)} lagi</Button>}
      </Keadaan>
    </div>
  );
}

export default function Pindai({ buka, muatan, selesaiMuatan }) {
  const [bagian, setBagian] = useState("scan");
  return (
    <div className="space-y-3" data-testid="hp-pindai">
      <PageTabs testId="mw-pindai-tabs" value={bagian} onChange={setBagian} ariaLabel="Pindai, roll belum bertag, atau pendaftaran awal"
        tabs={[{ key: "scan", label: "Pindai" }, { key: "untagged", label: "Belum bertag" }, { key: "register", label: "Daftar awal" }]} />
      {bagian === "scan" ? <BagianPindai buka={buka} muatan={muatan} selesaiMuatan={selesaiMuatan} /> : bagian === "register" ? <MobileRegistration /> : <BelumTag />}
    </div>
  );
}
