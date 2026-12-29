/**
 * Yang menahan satu surat jalan sebelum berangkat, beserta jalan keluarnya. Dipakai Siap dimuat, Buat pengiriman, dan rincian pengiriman, di komputer
 * maupun HP: kalimatnya dari server, jadi sama dengan alasan yang keluar bila Berangkat ditekan.
 *
 *   <TanpaTag isi={k.tanpa_tag} testId="…" />                       roll belum bertag → cetak labelnya
 *   <CekBerjalan cek={m.cek} onLanjut={…} onBerubah={…} />           cek roll belum selesai → lanjutkan atau batalkan ceknya
 *   <Ditahan x={…} m={muatan} l={useLangkah} onCek={…} />            satu kiriman yang ditolak server saat Berangkat ditekan
 */
import { useState } from "react";
import { ScanLine } from "lucide-react";
import { askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { batalkanCekMuat } from "./muatTruk";
import { mengunci } from "../../logistics/rencana/rencanaApi";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";

const kelas = (hp) => (hp ? "btn-touch w-full" : "");
const kelasLabel = (hp) => (hp ? "secondary-button btn-touch w-full" : "secondary-button text-fs-13");

function CetakLabel({ ids, hp, testId, onBerubah }) {
  return <PrintRfidButton rollIds={ids} lastJob={null} label={`Cetak label ${ids.length} roll`} title="Cetak label roll yang belum bertag" className={kelasLabel(hp)} testId={testId ? `${testId}-cetak` : undefined} onCreated={onBerubah} />;
}

/** `ikut` = id roll yang jadi dibawa (kosong = semua); roll belum bertag yang tidak ikut tidak disebut. */
export function TanpaTag({ isi, ikut = null, hp = false, testId, onBerubah }) {
  const ids = (isi?.roll_ids || []).filter((i) => !ikut || ikut.includes(i));
  if (!ids.length) return null;
  const teks = ids.length === isi.roll_ids.length ? isi.kalimat : `${ids.length} roll yang ikut belum bertag RFID aktif. Cetak dan pasang tagnya, atau minta izin kirim.`;
  return (
    <div className="grid justify-items-start gap-1.5 whitespace-normal" data-testid={testId} onClick={(e) => e.stopPropagation()}>
      <p className={`text-kn-warning-text ${hp ? "kn-hp-info" : "text-fs-13"}`}>{teks}</p>
      <CetakLabel ids={ids} hp={hp} testId={testId} onBerubah={onBerubah} />
    </div>
  );
}

export function CekBerjalan({ cek, onLanjut, onBerubah, hp = false, testId }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  if (!cek) return null;
  const batal = async () => {
    const reason = await askReason({ title: "Batalkan cek roll ini?", message: "Hitungannya dibuang. Surat jalan dan isinya tidak berubah.", reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Batalkan cek" });
    if (!reason) return;
    setSibuk(true); setGalat("");
    try { await batalkanCekMuat(cek.id, reason); await onBerubah?.(); } catch (e) { setGalat(apiErrorText(e, "Belum dibatalkan. Coba lagi.")); }
    setSibuk(false);
  };
  return (
    <div className={hp ? "grid gap-2" : "flex flex-wrap items-center gap-2"} data-testid={testId}>
      <Button kecil={!hp} jenis="utama" className={kelas(hp)} icon={ScanLine} onClick={onLanjut} testId={`${testId}-lanjut`}>Lanjutkan cek, {cek.dicek} dari {cek.dari} roll</Button>
      <Button kecil={!hp} className={kelas(hp)} sibuk={sibuk} onClick={batal} testId={`${testId}-batal`}>Batalkan cek</Button>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId={`${testId}-galat`} />
    </div>
  );
}

export function Ditahan({ x, m, l, bolehCek, bolehKeluar, onCek, onBerubah, hp = false, testId, keluarTestId }) {
  const berjalan = x.kode === "CEK_BERJALAN" && m?.cek;
  return (
    <div className={`notice-bar danger ${hp ? "space-y-2" : "flex-wrap"}`} data-testid={testId}>
      <span className="min-w-0 flex-1"><b>{x.order_number} ditahan.</b> {x.sebab}</span>
      {berjalan ? bolehCek && <CekBerjalan hp={hp} cek={m.cek} onLanjut={() => onCek(m)} onBerubah={onBerubah} testId={`${testId}-cek`} />
        : m && (<>
          {x.kode === "BELUM_BERTAG" && x.roll_ids?.length > 0 && <CetakLabel ids={x.roll_ids} hp={hp} testId={testId} onBerubah={onBerubah} />}
          {["CEK_WAJIB", "CEK_BELUM_COCOK"].includes(x.kode) && bolehCek && <Button kecil={!hp} jenis="utama" className={kelas(hp)} icon={ScanLine} onClick={() => onCek(m)} testId={`${testId}-cek`}>Cek roll</Button>}
          {bolehKeluar && !mengunci(m) && x.kode !== "CEK_BERJALAN" && <Button kecil={!hp} className={kelas(hp)} disabled={Boolean(l.sibuk)} onClick={() => l.keluarkan(m)} testId={keluarTestId || `${testId}-keluar`}>Keluarkan dari pengiriman</Button>}
        </>)}
    </div>
  );
}
