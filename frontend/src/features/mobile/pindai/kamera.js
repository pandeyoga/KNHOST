/**
 * kamera — membaca QR / kode batang dari kamera HP. Semua pembacaan terjadi di HP, tanpa layanan luar.
 *
 *  · HP yang punya pembaca bawaan (`BarcodeDetector`, kebanyakan Android) memakainya;
 *  · selain itu, termasuk semua iPhone, pustaka pembaca yang sudah ikut aplikasi (`@zxing/browser`, dimuat saat dipakai).
 *
 * `bukaKamera(video, onKode)` → fungsi untuk menutup kamera. Kode dikirim tiap terbaca; yang memakai yang memutuskan berhenti.
 */
const FORMAT = ["qr_code", "code_128", "code_39", "ean_13", "data_matrix"];
const JEDA_MS = 250;

export const bisaKamera = () => typeof navigator !== "undefined" && typeof navigator.mediaDevices?.getUserMedia === "function";

async function pembacaBawaan() {
  const Alat = typeof window !== "undefined" ? window.BarcodeDetector : null;
  if (!Alat) return null;
  try {
    const didukung = await Alat.getSupportedFormats();
    if (!didukung.includes("qr_code")) return null;   // ada di sebagian peramban tetapi tidak bisa membaca apa pun
    return new Alat({ formats: FORMAT.filter((f) => didukung.includes(f)) });
  } catch (_) { return null; }
}

export async function bukaKamera(video, onKode) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } } });
  let selesai = false; let tunggu = null; let kendali = null;
  const tutup = () => {
    selesai = true; clearTimeout(tunggu);
    try { kendali?.stop(); } catch (_) { /* sudah berhenti */ }
    stream.getTracks().forEach((t) => t.stop());
    if (video) video.srcObject = null;
  };
  try {
    const bawaan = await pembacaBawaan();
    if (!bawaan) {
      const { BrowserMultiFormatReader } = await import("@zxing/browser");
      if (selesai) return tutup;
      kendali = await new BrowserMultiFormatReader(undefined, { delayBetweenScanAttempts: JEDA_MS, delayBetweenScanSuccess: JEDA_MS })
        .decodeFromStream(stream, video, (hasil) => { if (hasil && !selesai) onKode(hasil.getText()); });
      if (selesai) tutup();
      return tutup;
    }
    video.srcObject = stream;
    await video.play();
    const baca = async () => {
      if (selesai) return;
      try { const [k] = await bawaan.detect(video); if (k?.rawValue && !selesai) onKode(k.rawValue); } catch (_) { /* gambar belum siap */ }
      tunggu = setTimeout(baca, JEDA_MS);
    };
    baca();
    return tutup;
  } catch (e) { tutup(); throw e; }
}
