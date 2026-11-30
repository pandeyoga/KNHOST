/**
 * BerlakuSejakModal — G3-B (perbaikan putaran 1, I3; keputusan lead): dialog simpan untuk SETIAP pengaturan
 * BERTANGGAL (PPN, BPJS, lembur, denda, PPh 21, komisi…). Nilai bertanggal dibaca menurut tanggal dokumennya, jadi nilai
 * yang disimpan tidak berlaku untuk dokumen bertanggal sebelum tanggal berlakunya — perubahan perilaku ini harus terlihat
 * saat menyimpan, bukan hanya di tooltip.
 *
 * Isi: ringkasan perubahan (dari → ke, untuk siapa), dampak (kunci berisiko tinggi), isian "Berlaku sejak" (bawaan hari
 * ini, WIB) + tombol cepat "Hari ini" / "Awal bulan ini", dan kalimat "Dokumen bertanggal sebelum tanggal ini tetap
 * memakai nilai lama". `onConfirm(tanggal)` menerima `TTTT-BB-HH` (server: awal hari itu WIB).
 */
import { useEffect, useState } from "react";
import { CalendarClock } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "@/components/KNDatePicker";
import { formatDate, todayWib } from "../../../utils/formatters";

export const KALIMAT_TANGGAL = "Dokumen bertanggal sebelum tanggal ini tetap memakai nilai lama.";
/** `TTTT-BB-01` bulan berjalan (WIB). */
export const awalBulanIni = () => `${todayWib().slice(0, 7)}-01`;

export default function BerlakuSejakModal({
  open, label = "", dari = "", ke = "", untuk = "", dampak = "", awal = "", busy = false, onCancel, onConfirm,
  testId = "cfg-berlaku",
}) {
  const hariIni = todayWib();
  const [tanggal, setTanggal] = useState(awal || hariIni);
  useEffect(() => { if (open) setTanggal(awal || todayWib()); }, [open, awal]);
  const mundur = tanggal && tanggal < hariIni;
  const nanti = tanggal && tanggal > hariIni;
  return (
    <FormModal open={open} onClose={onCancel} title={`Simpan “${label}”`} icon={CalendarClock} size="sm"
      subtitle="Pengaturan ini mengikuti tanggal dokumen" testId={testId}
      onSubmit={() => onConfirm(tanggal)} submitLabel="Simpan" busy={busy} submitDisabled={!tanggal}
      submitTestId={`${testId}-save`} cancelTestId={`${testId}-cancel`}>
      <div className="space-y-3">
        <p className="text-fs-13" data-testid={`${testId}-change`}>
          Akan berubah: <b>{dari}</b> → <b>{ke}</b>{untuk ? <> untuk <b>{untuk}</b></> : null}.
        </p>
        {dampak ? <p className="cfg-hint-sm" data-testid={`${testId}-impact`}>{dampak}</p> : null}
        <label className="block">
          <span className="field-label">Berlaku sejak *</span>
          <KNDatePicker value={tanggal} onChange={(v) => setTanggal(v || "")} clearable={false}
            data-testid={`${testId}-date`} />
        </label>
        <div className="cfg-edit-actions">
          <button type="button" className="btn-secondary btn-sm" onClick={() => setTanggal(hariIni)}
            data-testid={`${testId}-today`}>Hari ini</button>
          <button type="button" className="btn-secondary btn-sm" onClick={() => setTanggal(awalBulanIni())}
            data-testid={`${testId}-month`}>Awal bulan ini</button>
        </div>
        <p className="cfg-dirty-line" data-testid={`${testId}-note`}><b>{KALIMAT_TANGGAL}</b></p>
        {mundur ? (
          <p className="cfg-hint-sm" data-testid={`${testId}-mundur`}>
            Tanggal mundur: dokumen bertanggal sejak {formatDate(tanggal)} yang dihitung ulang (slip gaji, nota denda,
            tagihan) memakai nilai baru.
          </p>
        ) : null}
        {nanti ? (
          <p className="cfg-hint-sm" data-testid={`${testId}-nanti`}>
            Terjadwal: nilai baru mulai dipakai untuk dokumen bertanggal {formatDate(tanggal)} dan sesudahnya.
          </p>
        ) : null}
      </div>
    </FormModal>
  );
}
