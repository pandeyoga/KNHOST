/**
 * KotakPindai — SATU kotak pindai untuk semua layar HP: kamera, pembaca sinar, dan ketik manual.
 *
 *   <KotakPindai onKode={(kode) => ambil(kode)} sibuk={sibuk} hasil={hasil} testId="ambil" />
 *
 *  · `onKode(kode)` dipanggil sekali per pindai. Kamera yang diarahkan ke label yang sama tidak memanggilnya berulang
 *    (jeda `JEDA_SAMA_MS`).
 *  · Pembaca sinar yang mengetik lalu Enter jalan walau kotaknya tidak sedang dipilih, jadi papan tombol HP tidak perlu muncul.
 *    Kotak yang dipasang terakhir yang menerima; isian lain yang sedang diketik dan pop-up tidak diganggu.
 *  · `terus` = kamera tetap terbuka sesudah satu kode (memindai banyak roll). Tanpa itu kamera menutup sendiri.
 *  · `hasil` = `{ jenis: "cocok"|"ganda"|"antre"|"gagal", teks, rinci? }` → pita hasil di bawah kotak (`HasilPindai`).
 *  · `lengket` (bawaan) = menempel di atas saat daftar digulir.
 *  · `sebutCara` = `onKode(kode, "ketik"|"qr")`, untuk pekerjaan yang mencatat rollnya diketik atau dipindai.
 *  · `komputer` = ukuran isian dan tombol layar komputer (Barang Keluar).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, CornerDownLeft, X } from "lucide-react";
import Button from "../../../components/Button";
import HasilPindai from "./HasilPindai";
import { bisaKamera, bukaKamera } from "./kamera";

export const JEDA_SAMA_MS = 2500;
const JEDA_KETIK_MS = 1000;     // longgar: HP yang sibuk atau pembaca nirkabel bisa tersendat di tengah kode; kode terpotong lebih berbahaya
const PANJANG_MIN = 3;
const tumpukan = [];            // kotak yang sedang terpasang; yang terakhir menerima pembaca sinar

const sedangMengetik = (el) => el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);

/** Ketikan cepat pembaca sinar di luar isian → satu kode saat Enter. */
function usePembacaSinar(terima, sebagian) {
  const ref = useRef(terima); ref.current = terima;
  const refSebagian = useRef(sebagian); refSebagian.current = sebagian;
  useEffect(() => {
    const aku = {}; tumpukan.push(aku);
    let isi = ""; let akhir = 0;
    const tekan = (e) => {
      if (tumpukan[tumpukan.length - 1] !== aku || e.ctrlKey || e.metaKey || e.altKey) return;
      if (sedangMengetik(e.target) || document.querySelector('[aria-modal="true"]')) { isi = ""; return; }
      const kini = e.timeStamp || Date.now();
      if (kini - akhir > JEDA_KETIK_MS) isi = "";
      akhir = kini;
      if (e.key === "Enter") {
        if (isi.length >= PANJANG_MIN) { e.preventDefault(); ref.current(isi); } else if (isi) refSebagian.current();
        isi = "";
      } else if (e.key.length === 1) isi += e.key;
    };
    document.addEventListener("keydown", tekan, true);
    return () => { document.removeEventListener("keydown", tekan, true); tumpukan.splice(tumpukan.indexOf(aku), 1); };
  }, []);
}

export default function KotakPindai({
  onKode, label = "Pindai atau ketik nomor roll", placeholder = "Nomor roll", sibuk = false, terus = false, hasil = null, lengket = true, komputer = false, sebutCara = false,
  testId = "kotak-pindai", children = null,
}) {
  const [ketik, setKetik] = useState("");
  const [kamera, setKamera] = useState(false);
  const [galat, setGalat] = useState("");
  const video = useRef(null);
  const lalu = useRef({ kode: "", at: 0 });

  const kirim = useCallback((mentah, cara = "qr") => {
    const kode = String(mentah || "").trim();
    if (!kode) return;
    setKetik(""); setGalat("");
    if (sebutCara) onKode(kode, cara); else onKode(kode);
  }, [onKode, sebutCara]);
  const kirimRef = useRef(kirim); kirimRef.current = kirim;
  usePembacaSinar((k) => kirimRef.current(k), () => setGalat("Kode hanya terbaca sebagian. Pindai sekali lagi."));

  useEffect(() => {
    if (!kamera) return undefined;
    let tutup = null; let batal = false;
    const terbaca = (kode) => {
      const kini = Date.now();
      if (kode === lalu.current.kode && kini - lalu.current.at < JEDA_SAMA_MS) { lalu.current.at = kini; return; }
      lalu.current = { kode, at: kini };
      if (!terus) setKamera(false);
      kirimRef.current(kode);
    };
    bukaKamera(video.current, terbaca).then((t) => { if (batal) t(); else tutup = t; })
      .catch(() => { if (!batal) { setKamera(false); setGalat("Kamera tidak bisa dibuka. Izinkan kamera di pengaturan HP, atau ketik nomornya."); } });
    return () => { batal = true; tutup?.(); };
  }, [kamera, terus]);

  return (
    <div className={`space-y-2 bg-white ${lengket ? "sticky top-0 z-20 -mx-[14px] px-[14px] py-2" : ""}`} data-testid={testId}>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); kirim(ketik, "ketik"); }}>
        <div className="relative min-w-0 flex-1">
          <input className={komputer ? "field w-full !pr-10" : "kn-input-touch !pr-12"} aria-label={label} placeholder={placeholder} value={ketik} autoComplete="off" autoCapitalize="characters"
            enterKeyHint="go" onChange={(e) => { setGalat(""); setKetik(e.target.value); }} data-testid={`${testId}-isian`} />
          {ketik.trim() && (
            <button type="submit" className={komputer ? "icon-button absolute right-0 top-0" : "icon-button btn-touch absolute right-0 top-0"} disabled={sibuk} aria-label="Cari nomor ini"
              data-testid={`${testId}-kirim`}><CornerDownLeft size={20} aria-hidden="true" /></button>
          )}
        </div>
        {bisaKamera() && (
          <Button jenis={komputer ? "biasa" : "utama"} className={komputer ? "shrink-0" : "btn-touch shrink-0"} icon={kamera ? X : Camera} onClick={() => { setGalat(""); setKamera((k) => !k); }}
            testId={`${testId}-kamera`}>{kamera ? "Tutup" : "Kamera"}</Button>
        )}
        {children}
      </form>
      {kamera && (
        <div className="relative overflow-hidden rounded-xl bg-black">
          <video ref={video} className="h-56 w-full object-cover" muted playsInline autoPlay aria-label="Gambar kamera" data-testid={`${testId}-video`} />
          <div className="pointer-events-none absolute inset-x-10 inset-y-6 rounded-xl border-2 border-white/80" aria-hidden="true" />
        </div>
      )}
      {galat ? <HasilPindai hasil={{ jenis: "gagal", teks: galat }} testId={`${testId}-galat`} />
        : <HasilPindai hasil={hasil} sibuk={sibuk} testId={`${testId}-hasil`} />}
    </div>
  );
}

