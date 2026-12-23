import { useEffect, useRef, useState } from "react";
import { Camera, MapPin } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { kirimBukti } from "./verificationApi";

export const TEKS_LOKASI_DITOLAK = "Lokasi tidak bisa dibaca. Izinkan lokasi untuk browser di pengaturan HP, lalu coba lagi.";
export const TEKS_LOKASI_TIDAK_ADA = "Lokasi HP belum tersedia. Nyalakan GPS lalu coba lagi.";
export const TEKS_LOKASI_LAMA = "Lokasi terlalu lama didapat. Coba lagi di tempat terbuka.";
/** Pesan menurut kode galat geolokasi: 1 izin ditolak · 2 posisi tak tersedia · 3 waktu habis. */
export const teksGalatLokasi = (e) => (e?.code === 2 ? TEKS_LOKASI_TIDAK_ADA : e?.code === 3 ? TEKS_LOKASI_LAMA : TEKS_LOKASI_DITOLAK);
export const TEKS_WAJIB_FOTO = "Wajib: foto depan toko dan lokasi.";

/** Bukti sudah lengkap (foto + lokasi) — syarat tombol simpan bila `pelanggan.wajib_foto_lokasi` menyala. */
export const buktiLengkap = (b) => !!(b?.file && b.lat != null && b.lng != null);

/**
 * `pelanggan.wajib_foto_lokasi` PT `entityId` (kosong = PT aktif pengguna). Kunci ini terbaca semua pengguna (bukan
 * `sensitif_baca`); galat/tak terbaca = tidak wajib (server tetap menolak kirim tanpa lokasi bila PT mewajibkan).
 */
export function useWajibFotoLokasi(entityId = "", aktif = true) {
  const [wajib, setWajib] = useState(false);
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    Promise.resolve(axios.get(`${API}/settings/effective`, { params: entityId ? { entity_id: entityId } : {} }))
      .then((r) => { if (hidup) setWajib(!!r?.data?.pelanggan?.wajib_foto_lokasi); })
      .catch(() => { if (hidup) setWajib(false); });
    return () => { hidup = false; };
  }, [entityId, aktif]);
  return wajib;
}

/**
 * VerificationCapture — foto depan toko (kamera belakang HP) + lokasi (spec §6.7). Terkendali: `value` =
 * `{ file, lat, lng, accuracy, capturedAt }` atau null; `onChange(nilai)`. Sesudah foto dipilih, lokasi dibaca otomatis
 * (`enableHighAccuracy`, batas 10 detik) dan bisa diulang; izin ditolak → pesan petunjuk.
 */
export default function VerificationCapture({ value = null, onChange, wajib = false, disabled = false, testId = "verification-capture" }) {
  const [preview, setPreview] = useState("");
  const [lokasiErr, setLokasiErr] = useState("");
  const [baca, setBaca] = useState(false);
  const nilaiRef = useRef(value);
  nilaiRef.current = value;

  useEffect(() => () => { if (preview && URL.revokeObjectURL) URL.revokeObjectURL(preview); }, [preview]);

  function ambilLokasi(file) {
    setLokasiErr("");
    if (!navigator.geolocation) { setLokasiErr(TEKS_LOKASI_DITOLAK); return; }
    setBaca(true);
    navigator.geolocation.getCurrentPosition(
      (g) => {
        setBaca(false);
        onChange?.({ file: file || nilaiRef.current?.file, capturedAt: new Date().toISOString(),
          lat: +g.coords.latitude.toFixed(6), lng: +g.coords.longitude.toFixed(6),
          accuracy: g.coords.accuracy == null ? null : +Number(g.coords.accuracy).toFixed(1) });
      },
      (e) => { setBaca(false); setLokasiErr(teksGalatLokasi(e)); },
      { enableHighAccuracy: true, timeout: 10000 });
  }

  function pilihFoto(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setPreview(URL.createObjectURL ? URL.createObjectURL(file) : "");
    onChange?.({ file, lat: null, lng: null, accuracy: null, capturedAt: new Date().toISOString() });
    ambilLokasi(file);
  }

  const adaLokasi = value?.lat != null && value?.lng != null;
  return (
    <div data-testid={testId} className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <label className={`secondary-button btn-sm cursor-pointer whitespace-nowrap ${disabled ? "opacity-60" : ""}`}>
          <Camera size={13} /> {value?.file ? "Ganti foto" : "Ambil foto depan toko"}
          <input data-testid={`${testId}-file`} type="file" accept="image/*" capture="environment" className="hidden"
            disabled={disabled} onChange={pilihFoto} />
        </label>
        {value?.file && (
          <button type="button" className="secondary-button btn-sm whitespace-nowrap" disabled={disabled || baca}
            data-testid={`${testId}-lokasi`} onClick={() => ambilLokasi(value.file)}>
            <MapPin size={13} /> {baca ? "Membaca lokasi…" : "Ambil ulang lokasi"}
          </button>
        )}
      </div>
      {preview && value?.file && (
        <img src={preview} alt="Foto depan toko" className="max-h-48 w-auto max-w-full rounded-md border border-kn-divider object-contain" />
      )}
      {adaLokasi && (
        <p className="text-fs-12 text-kn-text-2" data-testid={`${testId}-akurasi`}>
          Lokasi: akurasi ±{value.accuracy == null ? "?" : Math.round(value.accuracy)} m
        </p>
      )}
      {lokasiErr && <p role="alert" className="text-fs-12 font-semibold text-kn-danger-text" data-testid={`${testId}-error`}>{lokasiErr}</p>}
      {wajib && !buktiLengkap(value) && <p className="text-fs-12 text-kn-text-2" data-testid={`${testId}-wajib`}>{TEKS_WAJIB_FOTO}</p>}
    </div>
  );
}

/**
 * VerificationSendDialog — pop-up kecil kartu 360 "Kirim foto toko": foto + lokasi untuk toko yang sudah ada. Sukses →
 * `onDone(pesan)`; galat (mis. 400 `FOTO_LOKASI_WAJIB`, 409 `SUDAH_TERVERIFIKASI`) tampil di dalam pop-up.
 */
export function VerificationSendDialog({ customerId, customerName = "", entityId = "", onClose, onDone }) {
  const [bukti, setBukti] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const wajib = useWajibFotoLokasi(entityId);
  const siap = !!bukti?.file && (!wajib || buktiLengkap(bukti));
  const kirim = async () => {
    if (busy || !siap) return;
    setBusy(true); setErr("");
    try { await kirimBukti(customerId, bukti); onDone?.(`Foto ${customerName || "toko"} terkirim, menunggu persetujuan Admin Sales.`); }
    catch (e) { setErr(apiErrorText(e, "Foto toko belum terkirim.")); }
    finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="sm" icon={Camera} title="Kirim foto toko" subtitle={customerName}
      testId="verification-send" busy={busy} error={err} submitLabel={busy ? "Mengirim…" : "Kirim"}
      submitDisabled={!siap} submitTestId="verification-send-submit" onSubmit={kirim}>
      <VerificationCapture value={bukti} onChange={setBukti} wajib={wajib} disabled={busy} testId="verification-send-capture" />
    </FormModal>
  );
}
