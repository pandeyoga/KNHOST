/**
 * Barang retur sekarang di mana (G4-B). Isinya dari server (`posisi`: `backend/services/posisi_retur.py`), sama untuk retur
 * pelanggan dan retur ke pemasok, di komputer dan HP.
 *
 *   <PosisiRetur posisi={ret.posisi} onLinimasa={…} />   kartu di rincian: tempat, pemegang, perkiraan tiba, langkah berikutnya
 *   <PosisiSel posisi={r.posisi} />                      isi kolom "Posisi" di daftar (kalimatnya turun baris, tidak dipotong; perkiraan tiba di bawahnya)
 *   PILIHAN_POSISI.jual | .beli                          pilihan saringan daftar; kuncinya sama dengan parameter `posisi`
 */
import { MapPin } from "lucide-react";
import Button from "./Button";
import { formatDate, formatDateTime } from "../utils/formatters";

export const PILIHAN_POSISI = {
  jual: [["", "Semua posisi"], ["pelanggan", "Di pelanggan"], ["jalan", "Di perjalanan"], ["gudang", "Di gudang"], ["periksa", "Di tempat periksa"],
    ["kembalikan", "Harus dikembalikan"], ["tuntas", "Selesai"]].map(([key, label]) => ({ key, label })),
  beli: [["", "Semua posisi"], ["gudang", "Masih di gudang"], ["jalan", "Di perjalanan ke pemasok"], ["pemasok", "Di pemasok"], ["tuntas", "Selesai"]]
    .map(([key, label]) => ({ key, label })),
};

/** "kira-kira tiba 26 Des 2026" atau "terlambat 2 hari, seharusnya 24 Des 2026"; barang yang belum berangkat memakai tanggal rencana. */
export function kalimatTiba(posisi) {
  const t = posisi?.tiba;
  if (!t) return "";
  if (t.lewat_hari > 0) return `Terlambat ${t.lewat_hari} hari, seharusnya ${formatDate(t.tanggal)}`;
  const berangkat = posisi.kunci === "jalan";
  return `${berangkat ? "Kira-kira tiba" : "Rencana dibawa"} ${formatDate(t.tanggal)}`;
}
const terlambat = (posisi) => posisi?.tiba?.lewat_hari > 0;
const kalimatPecah = (posisi) => (posisi?.pecah || []).map((x) => `${x.roll} roll ${x.teks.charAt(0).toLowerCase()}${x.teks.slice(1)}`).join(", ");

export function PosisiSel({ posisi, testId }) {
  if (!posisi) return <span className="text-kn-text-2">—</span>;
  const tiba = kalimatTiba(posisi);
  return (
    <span className="block min-w-0" title={[posisi.teks, tiba, kalimatPecah(posisi)].filter(Boolean).join(". ")} data-testid={testId}>
      <span className="block whitespace-normal break-words">{posisi.teks}</span>
      {tiba && <span className={`block whitespace-normal text-fs-12 ${terlambat(posisi) ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}`}>{tiba}</span>}
    </span>
  );
}

export default function PosisiRetur({ posisi, onLinimasa, className = "", testId = "posisi-retur" }) {
  if (!posisi) return null;
  const tiba = kalimatTiba(posisi);
  const pecah = kalimatPecah(posisi);
  const pemegang = posisi.pemegang && !posisi.teks.toLowerCase().includes(posisi.pemegang.toLowerCase()) ? `Dipegang ${posisi.pemegang}` : "";
  const sejak = posisi.sejak ? `sejak ${formatDateTime(posisi.sejak)}` : "";
  const ket = [pemegang, sejak].filter(Boolean).join(", ");
  return (
    <section className={`flex items-start gap-3 rounded-lg border border-kn-divider bg-kn-action-soft p-3 ${className}`} aria-label="Posisi barang sekarang" data-testid={testId}>
      <MapPin size={20} className="mt-0.5 shrink-0 text-kn-action" aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-0.5 break-words">
        <p className="text-fs-14 font-semibold text-kn-text" data-testid={`${testId}-teks`}>{posisi.teks}</p>
        {ket && <p className="text-fs-13 text-kn-text-2">{ket.charAt(0).toUpperCase() + ket.slice(1)}</p>}
        {tiba && <p className={`text-fs-13 ${terlambat(posisi) ? "font-semibold text-kn-danger-text" : "text-kn-text-2"}`} data-testid={`${testId}-tiba`}>{tiba}</p>}
        {pecah && <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-pecah`}>{pecah}</p>}
        {(posisi.langkah || []).length > 0 && (
          <p className="text-fs-13 text-kn-text" data-testid={`${testId}-langkah`}>
            <span className="font-semibold">Berikutnya: </span>{posisi.langkah.map((x) => `${x.teks} (${x.oleh})`).join(", ")}
          </p>)}
      </div>
      {onLinimasa && <Button jenis="teks" onClick={onLinimasa} testId={`${testId}-buka`}>Lihat perjalanan</Button>}
    </section>
  );
}
