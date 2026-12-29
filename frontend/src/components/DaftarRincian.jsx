/**
 * DaftarRincian — daftar di kiri, rincian yang dipilih di kanan (T-11, U12: "susunannya juga dipakai untuk layar lain yang sejenis").
 *
 * Komputer: dua kartu setinggi sama; isi rinciannya menempel di bawah bilah atas selama daftarnya digulir, jadi memilih baris ke berapa pun
 * hasilnya langsung terlihat. Layar sempit (tablet, HP): daftarnya dulu, lalu rinciannya menggantikannya dengan jalan kembali; di aplikasi HP
 * panah di kepala layar dan tombol Kembali memakai jalan yang sama.
 *
 *   <DaftarRincian testId="varian" buka={lihat} onTutup={() => setLihat(false)} judul="Warna 43" labelKembali="Semua varian"
 *     daftar={<><ListToolbar …/><ResponsiveTable …/></>} rincian={<RincianVarian …/>} />
 *
 * `ramping` = daftarnya kartu pendek dan rinciannya yang butuh tempat (picking list): kolom kiri sempit, kanan lebar.
 * Keadaan daftarnya (cari, halaman, yang dipilih) milik pemanggil, jadi tidak hilang saat rinciannya dibuka di HP.
 */
import { useEffect, useRef } from "react";
import { ArrowLeft } from "lucide-react";
import useIsMobile from "../hooks/useIsMobile";
import { useSubpageBack } from "../features/sales/mobile/subpageBack";
import { useEscapeClose } from "../utils/escapeLayers";

export const LEBAR_DUA_KARTU = 1023;

export default function DaftarRincian({ daftar, rincian, buka = false, onTutup, judul = "", labelKembali = "Kembali ke daftar", ramping = false, testId }) {
  const sempit = useIsMobile(LEBAR_DUA_KARTU);
  const lapis = sempit && buka;
  const diKepala = useSubpageBack(onTutup, lapis, judul);
  useEscapeClose(lapis && !diKepala, onTutup);
  // Dibaca dari atas: letak gulir daftarnya tidak ikut terbawa.
  const kotak = useRef(null);
  useEffect(() => { if (lapis) kotak.current?.scrollIntoView?.({ block: "start" }); }, [lapis]);

  if (sempit) {
    if (!buka) return <div data-testid={testId}>{daftar}</div>;
    return (
      <section ref={kotak} data-testid={testId} data-langkah="rincian" className="section-card scroll-mt-28">
        {!diKepala && (
          <div className="px-2 pt-1.5">
            <button type="button" className="link-button min-h-11" data-testid={testId ? `${testId}-kembali` : undefined} onClick={onTutup}><ArrowLeft size={14} aria-hidden="true" />{labelKembali}</button>
          </div>
        )}
        {rincian}
      </section>
    );
  }
  return (
    <div data-testid={testId} className={`grid ${ramping ? "grid-cols-[minmax(270px,340px)_minmax(0,1fr)]" : "grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]"} items-stretch gap-3`}>
      <div className="kn-kolom-daftar flex min-w-0 flex-col [&>.rt]:flex-1">{daftar}</div>
      <section className="section-card !overflow-clip"><div className="kn-rincian-lekat">{rincian}</div></section>
    </div>
  );
}
