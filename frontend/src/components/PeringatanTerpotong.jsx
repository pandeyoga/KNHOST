/**
 * PeringatanTerpotong (G5-D) — pita "daftar belum lengkap". Server menandai jawaban yang berhenti sebelum semua baris
 * terbaca (kepala `X-Data-Terpotong`, `backend/batas_baca.py`); `apiClient` meneruskannya sebagai peristiwa
 * `kn:data-terpotong`, beserta berapa dari berapa barisnya bila diketahui (PP-05). Pita muncul sekali per layar dan hilang saat berpindah layar (`kunci` berubah) atau ditutup.
 */
import { useEffect, useState } from "react";
import { AlertTriangle, X } from "lucide-react";

export const PERISTIWA_TERPOTONG = "kn:data-terpotong";

export default function PeringatanTerpotong({ kunci = "" }) {
  const [tampil, setTampil] = useState("");   // "" | "ada" | "ditutup"
  const [angka, setAngka] = useState(null);   // {tampil, semua}
  useEffect(() => {
    setTampil("");
    const muncul = (e) => { setAngka(e.detail || null); setTampil((s) => s || "ada"); };
    window.addEventListener(PERISTIWA_TERPOTONG, muncul);
    return () => window.removeEventListener(PERISTIWA_TERPOTONG, muncul);
  }, [kunci]);
  if (tampil !== "ada") return null;
  return (
    <div role="status" data-testid="peringatan-terpotong"
      className="mx-3 mb-3 mt-2 flex items-start gap-2 rounded-xl border border-kn-field-border bg-kn-warning-soft p-3 text-fs-14 md:mx-0">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-kn-warning-text" aria-hidden="true" />
      <p className="min-w-0 flex-1">{angka
        ? <b>Menampilkan {angka.tampil.toLocaleString("id-ID")} dari {angka.semua.toLocaleString("id-ID")} baris.</b>
        : <><b>Isi layar ini belum lengkap.</b> Datanya lebih banyak daripada yang bisa ditampilkan sekaligus.</>}
        {" "}Persempit dengan pencarian, tanggal, atau pilihan PT untuk melihat sisanya.</p>
      <button type="button" className="icon-button btn-touch shrink-0" aria-label="Tutup peringatan" data-testid="peringatan-terpotong-tutup"
        onClick={() => setTampil("ditutup")}><X size={16} aria-hidden="true" /></button>
    </div>
  );
}
