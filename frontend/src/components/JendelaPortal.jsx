/**
 * JendelaPortal — tempat menggambar SEMUA jendela (INV-UI-20): di luar isi halaman, langsung di bawah badan halaman (di aplikasi HP: di bawah
 * `.m-shell`, supaya ukuran sentuh dan huruf HP-nya ikut).
 *
 * Dulu `FormModal`, `ConfirmModal`, dan `DetailModal` digambar di tempat tombolnya. Dibuka dari kolom Aksi yang menempel (`td.rt-sticky`), angka
 * lapisannya hanya berlaku di dalam sel itu: kepala tabel dan kolom Aksi baris lain tampil di atas jendela, tombol simpannya tertutup, dan kalimatnya
 * tidak membungkus karena mewarisi `white-space: nowrap` dari sel (jendela Tahan roll, 28 Des 2026).
 *
 *   return <JendelaPortal><div className="modal-overlay …" style={{ zIndex: z }}>…</div></JendelaPortal>;
 *
 * `badan` = selalu di badan halaman, tanpa gaya `.m-shell` (`DetailPopup` dan `MediaLightbox`, yang rupanya di HP memang begitu sejak awal).
 *
 * Peristiwa React tetap naik lewat pohon komponennya walau letaknya sudah dipindah. Klik dan kirim-formulir dihentikan di sini, supaya menekan sesuatu
 * di dalam jendela tidak ikut membuka rincian baris atau mengirim formulir di belakangnya. Yang lain dibiarkan: Esc, Kembali, dan daftar pilihan
 * mendengarkan di dokumen. Dijaga `scripts/guardrails/verify_satu_lapisan.py` dan `scripts/ui/uji_lapisan.js`.
 */
import { useState } from "react";
import { createPortal } from "react-dom";

const henti = (e) => e.stopPropagation();

export default function JendelaPortal({ children, badan = false }) {
  const [tempat] = useState(() => (!badan && document.querySelector(".m-shell")) || document.body);
  return createPortal(<div className="contents" data-jendela="" onClick={henti} onDoubleClick={henti} onSubmit={henti}>{children}</div>, tempat);
}
