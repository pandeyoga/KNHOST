import { useState } from "react";
import { ClipboardList, Trash2 } from "lucide-react";
import FormModal from "../../../components/FormModal";
import { bentrok, perbaikiIsi, removePending, tetapKirim } from "../../../utils/offlineQueue";
import DuaHasil from "../../inspections/DuaHasil";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal, tampilAngka } from "../../../utils/decimalInput";
import PilihanLot, { pilihanLotLengkap } from "../../pos/PilihanLot";
import { barisIsian, jawab, kolomIsian, pertanyaan, sebabGalat, terapkan } from "./isianAntrean";

/** "Buka" pada antrean kirim: isian aksi apa adanya. Bisa diperbaiki hanya bila server menolaknya; yang masih menunggu
 *  giliran tampil saja karena bisa terkirim sewaktu-waktu. */
export default function AntreanIsianModal({ item, onClose }) {
  const [nilai, setNilai] = useState({});
  const [buang, setBuang] = useState(new Set());
  const [err, setErr] = useState("");
  const [pilih, setPilih] = useState({});
  const tanya = pertanyaan(item);
  const terjawab = Boolean(tanya) && pilihanLotLengkap(pilih);
  const bisa = Boolean(item.galat);
  const kolom = kolomIsian(item);
  const { baris } = barisIsian(item);
  const sisa = baris.filter((b) => !buang.has(b.i));
  const isi = (c) => (nilai[c.id] ?? c.nilai);
  const set = (id) => (v) => { setErr(""); setNilai((p) => ({ ...p, [id]: v })); };
  const berubah = buang.size > 0 || [...kolom, ...baris.flatMap((b) => b.kolom)].some((c) => c.ubah && nilai[c.id] !== undefined && nilai[c.id] !== c.nilai);
  const simpan = () => {
    const kosong = sisa.flatMap((b) => b.kolom.filter((c) => c.ubah && !(parseDecimal(isi(c)) > 0)).map((c) => `${b.nama} (${c.label.toLowerCase()})`));
    if (kosong.length) { setErr(`Isi angka lebih dari 0: ${kosong.join(", ")}.`); return; }
    onClose();   // hasilnya tampil di daftar antrean: terkirim (hilang) atau berlabel lagi
    const isiBaru = terapkan(item, nilai, buang);
    perbaikiIsi(item.key, terjawab ? jawab(isiBaru, tanya, pilih, item.galat.opsi) : isiBaru);
  };
  if (item.galat?.tercatat) {   // dua petugas mengerjakan barang yang sama: yang dipilih hasilnya, bukan isiannya
    const { ya, tidak } = bentrok(item);
    const lalu = (fn) => () => { onClose(); fn(item.key); };
    return (
      <FormModal open onClose={onClose} size="sm" icon={ClipboardList} testId="antrean-isian" title={item.label || "Aksi belum terkirim"} subtitle="Perlu diperiksa ulang. Pilih hasil yang dipakai." cancelLabel="Tutup" cancelTestId="antrean-isian-tutup">
        <DuaHasil saya={item.data || {}} tercatat={item.galat.tercatat} jalur={String(item.url).replace(/\/inspect$/, "")} labelSaya={ya} labelTercatat={tidak}
          tahanan={item.galat.tercatat.ditahan ? "Roll ini sedang ditahan. Mengganti hasil tidak melepas tahanannya." : ""} onPakaiSaya={lalu(tetapKirim)} onPakaiTercatat={lalu(removePending)} testId="antrean">
          <span data-testid="antrean-isian-sebab">{item.galat.detail}</span></DuaHasil>
      </FormModal>
    );
  }
  const kotak = (c, id = c.id) => (
    <label key={id} className="grid gap-1">
      <span className="field-label">{c.label}</span>
      {c.jumlah && c.ubah && bisa
        ? <DecimalInput className="field kn-input-touch" value={isi(c)} onChange={set(c.id)} data-testid={`antrean-isian-${c.id}`} />
        : <input className="field kn-input-touch" value={c.jumlah ? tampilAngka(isi(c)) : isi(c)} readOnly={!bisa || !c.ubah} onChange={(e) => set(c.id)(e.target.value)} data-testid={`antrean-isian-${c.id}`} />}
    </label>
  );
  return (
    <FormModal open onClose={onClose} size="sm" icon={ClipboardList} testId="antrean-isian" title={item.label || "Aksi belum terkirim"}
      subtitle={bisa ? "Perbaiki isiannya, lalu kirim lagi." : "Menunggu dikirim otomatis. Isian ini belum bisa diubah."}
      onSubmit={bisa ? simpan : null} submitLabel="Simpan & kirim lagi" submitDisabled={!(berubah || terjawab) || (baris.length > 0 && !sisa.length)}
      error={err} cancelLabel="Tutup" submitTestId="antrean-isian-kirim" cancelTestId="antrean-isian-tutup">
      <div className="space-y-3">
        {item.galat && <div className="notice-bar danger" data-testid="antrean-isian-sebab">{sebabGalat(item)}</div>}
        {tanya && <PilihanLot testId="antrean-pilihan" sebutan="Cara memenuhi" judul={tanya === "roll" ? "Pilih cara melanjutkannya." : "Pilih cara memenuhinya, atau ubah jumlahnya di bawah."} options={item.galat.opsi} value={pilih} onChange={setPilih} />}
        {kolom.map((c) => kotak(c))}
        {sisa.map((b) => (
          <div key={b.i} className="rounded-lg border border-kn-divider p-3 space-y-2" data-testid={`antrean-baris-${b.i}`}>
            <div className="flex items-start gap-2">
              <b className="min-w-0 flex-1 break-words text-fs-14">{b.nama}{b.satuan ? ` (${b.satuan})` : ""}</b>
              {bisa && sisa.length > 1 && (
                <button type="button" className="ghost-button btn-touch" onClick={() => setBuang((p) => new Set(p).add(b.i))}
                  data-testid={`antrean-baris-hapus-${b.i}`}><Trash2 size={16} className="text-kn-danger-text" /> <span className="text-kn-danger-text">Hapus baris</span></button>
              )}
            </div>
            {b.kolom.map((c) => kotak(c))}
          </div>
        ))}
        {!kolom.length && !baris.length && <p className="kn-hp-support">Aksi ini tidak punya isian yang bisa diubah.</p>}
      </div>
    </FormModal>
  );
}
