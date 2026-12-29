/**
 * Muat — satu pengiriman di HP petugas Transit (atau gudang yang mengirim langsung): surat jalan yang dibawa, cek rollnya saat naik truk, foto muat,
 * lalu satu tombol dari server: Berangkat, Terbitkan surat jalan, atau Serahkan dengan kode. Di situlah barangnya keluar dari stok.
 */
import { useState } from "react";
import { CheckCircle2, ScanLine, Truck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can, categoryOf } from "../../../config/roles";
import { notifySuccess } from "../../../utils/feedback";
import useLangkah, { isiPengiriman, suratMuatan } from "../../logistics/rencana/berangkat";
import { SerahDenganKode } from "../../logistics/rencana/PerjalananRinci";
import { barangTeks, tanggal } from "../../logistics/rencana/rencanaApi";
import { TOPIK_JALAN, ukuran } from "../../wms/alur/alurKirim";
import SuratMuatan from "../bersama/SuratMuatan";
import { CekBerjalan, Ditahan, TanpaTag } from "../../wms/muat/PenahanMuat";
import CekMuat from "./CekMuat";
import TombolFoto from "./TombolFoto";
import { KartuKerja, Keadaan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

export default function Muat({ id, user, onTutup, onBerubah }) {
  const muat = useMuat(`/logistics/perjalanan/${id}`, { topik: TOPIK_JALAN });
  const [cek, setCek] = useState("");
  const p = muat.data?.id ? muat.data : null;
  const segar = () => muat.muat({ quiet: true });
  const l = useLangkah(p, { segar, onChanged: onBerubah });
  const m = p && cek && p.muatan.find((x) => x.id === cek);
  if (m) return <CekMuat m={m} p={p} user={user} onTutup={() => { setCek(""); segar(); }} onBerubah={segar} />;
  const izin = (a) => can(user?.permissions, "logistics", a);
  const petugas = izin("update") && categoryOf(user?.role) !== "sopir";
  const disusun = p?.status === "disusun";
  const bolehCek = can(user?.permissions, "wms", "update");
  const ambil = p?.mode === "diambil";
  const ulang = (x) => suratMuatan(x).ulang;      // surat jalannya disebut satu per satu
  const dicek = (x) => (x.rolls || []).filter((r) => r.dipindai).length;
  return (
    <Subhalaman judul={p?.number || "Muat"} onTutup={onTutup} testId="hp-muat">
      <Keadaan muat={muat} apa="pengiriman" testId="hp-muat-isi">
        {p && (<>
          <div className="m-card space-y-3 p-3">
            <div className="flex items-start justify-between gap-2"><p className="kn-hp-title min-w-0 break-words">{p.armada || p.mode_label}</p><StatusBadge domain="perjalanan" status={p.status} label={p.status_label} testId="hp-muat-status" /></div>
            <Rinci isi={[["Berangkat", tanggal(p.tanggal)], ["Dimuat di", p.gudang_asal], ["Isi", isiPengiriman(p)], ["Catatan", p.catatan]]} />
          </div>
          {disusun && p.peringatan_gerbang && <p className="notice-bar warning" data-testid="hp-muat-peringatan-gerbang">{p.peringatan_gerbang}</p>}
          <ErrorNotice message={l.galat} onDismiss={() => l.setGalat("")} testId="hp-muat-galat" />
          {l.ditahan.map((x) => <Ditahan key={x.muatan_id} hp x={x} m={p.muatan.find((z) => z.id === x.muatan_id)} l={l} bolehCek={bolehCek} bolehKeluar={izin("manage")} onCek={(y) => setCek(y.id)} onBerubah={segar} testId={`hp-muat-ditahan-${x.muatan_id}`} />)}
          {ambil && disusun && <SerahDenganKode p={p} l={l} canUpdate={petugas} canManage={izin("manage")} onSelesai={async (pesan) => { notifySuccess(pesan); await segar(); onBerubah?.(); }} />}
          <div className="space-y-2">
            {p.muatan.map((x) => (
              <KartuKerja key={x.id} testId={`hp-muat-kiriman-${x.urut}`} judul={`${x.urut}. ${x.customer_name}`} pt={x.entity_id} namaPt={x.entity_name}
                lencana={x.surat?.berlaku ? <StatusBadge tone="success" label="Surat berlaku" /> : x.rolls?.length > 0 && dicek(x) === x.rolls.length ? <StatusBadge tone="success" icon="check" label="Sudah dicek" /> : null}
                keterangan={[[x.order_number, !ulang(x) && x.surat?.nomor].filter(Boolean).join(", "), x.alamat_ringkas || x.tujuan, ulang(x) ? "" : x.surat ? `${x.surat.roll} roll${x.surat.jumlah?.length ? `, ${ukuran(x.surat.jumlah)}` : ""}${dicek(x) > 0 && (dicek(x) < x.rolls.length || x.surat.berlaku) ? `, ${dicek(x) < x.rolls.length ? dicek(x) : "semua"} sudah dicek` : ""}` : `${barangTeks(x.barang)}. Rollnya belum dipilih logistik.`,
                  x.tahan && <span key="t" className="text-kn-danger-text">Ditahan. {x.tahan.kalimat}</span>]}
                aksi={disusun && x.surat && !x.surat.lama && bolehCek && !x.cek ? <Button className="btn-touch" icon={ScanLine} onClick={() => setCek(x.id)} testId={`hp-muat-cek-${x.urut}`}>Cek roll saat naik truk</Button> : null}>
                {ulang(x) && <SuratMuatan m={x} dicek={dicek(x)} testId={`hp-muat-surat-${x.urut}`} />}
                {disusun && bolehCek && <CekBerjalan hp cek={x.cek} onLanjut={() => setCek(x.id)} onBerubah={segar} testId={`hp-muat-cek-berjalan-${x.urut}`} />}
                {disusun && <TanpaTag hp isi={x.tanpa_tag} onBerubah={segar} testId={`hp-muat-tanpa-tag-${x.urut}`} />}
              </KartuKerja>))}
            {(p.jemput || []).map((j) => <KartuKerja key={j.return_id} judul={`Jemput retur: ${j.customer_name}`} keterangan={[j.alamat, barangTeks(j.barang), j.return_number]} />)}
          </div>
          {p.photos?.length > 0 && <p className="flex items-center gap-2 kn-hp-info" data-testid="hp-muat-foto-ada"><CheckCircle2 size={18} className="text-kn-success-text" aria-hidden="true" />{p.photos.length} foto muat tersimpan</p>}
          {l.sebab && !l.perluFoto && !p.muatan.some((x) => x.tanpa_tag && l.sebab.includes(x.tanpa_tag.kalimat)) && <p className="notice-bar warning" data-testid="hp-muat-sebab">{l.sebab}</p>}
          {petugas && l.aksi && !ambil && (disusun || l.lanjut) && (
            <TombolBawah testId="hp-muat-bawah">
              {l.perluFoto ? <TombolFoto testId="hp-muat-foto" onFoto={([f]) => l.foto(f)}>{l.sibuk === "foto" ? "Menyimpan foto…" : "Foto muatan"}</TombolFoto>
                : <Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} sibuk={l.sibuk === "utama"} disabled={!l.boleh || Boolean(l.sibuk)} onClick={l.utama} testId="hp-muat-berangkat">{l.label}</Button>}
            </TombolBawah>)}
        </>)}
      </Keadaan>
    </Subhalaman>
  );
}
