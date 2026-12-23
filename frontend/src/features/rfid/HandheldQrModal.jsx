/**
 * HandheldQrModal (RFID-C) — QR pemasangan C5, TAMPIL SEKALI sesudah "Daftarkan C5" / "Ganti kunci & QR".
 *
 * `grant` = jawaban satu kali server (`provisioning.qr_text` berisi kunci perangkat). Induk memegangnya HANYA selama
 * pop-up terbuka dan membuangnya (`null`) saat ditutup — tidak disimpan di state lain, localStorage, log, atau daftar.
 * Gambar QR dibuat di peramban (`qrcode`, pustaka yang sama dengan label roll) dan ikut dibuang saat pop-up tertutup.
 * Kunci untuk ketik manual hanya tampil bila diminta (tombol "Tampilkan kunci").
 */
import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { QrCode, ShieldAlert } from "lucide-react";
import FormModal from "../../components/FormModal";
import { qrSummary } from "./handheldDevices";

export default function HandheldQrModal({ grant, onClose }) {
  const qrText = grant?.provisioning?.qr_text || "";
  const [img, setImg] = useState("");
  const [imgErr, setImgErr] = useState("");
  const [showKey, setShowKey] = useState(false);

  useEffect(() => {
    let batal = false;
    setImg(""); setImgErr(""); setShowKey(false);
    if (!qrText) return undefined;
    QRCode.toDataURL(qrText, { margin: 1, width: 260, errorCorrectionLevel: "M" })
      .then((u) => { if (!batal) setImg(u); })
      .catch(() => { if (!batal) setImgErr("QR gagal dibuat di peramban ini — pakai kunci untuk ketik manual."); });
    return () => { batal = true; setImg(""); };
  }, [qrText]);

  if (!grant) return null;
  const info = qrSummary(qrText);
  const code = grant.device?.code || info.code;
  return (
    <FormModal open onClose={onClose} testId="handheld-qr" icon={QrCode} size="md"
      title={`QR pemasangan · ${code}`} subtitle={grant.title || "Pindai dengan C5 di layar Sambungkan alat ke ERP."}
      footer={(
        <div className="flex items-center justify-end">
          <button type="button" className="primary-button" data-testid="handheld-qr-done" onClick={onClose}>
            Sudah dipindai — tutup
          </button>
        </div>
      )}>
      <div className="space-y-3">
        <div data-testid="handheld-qr-warning" className="flex items-start gap-2 rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text">
          <ShieldAlert size={14} className="mt-0.5 flex-shrink-0" aria-hidden="true" />
          <span>
            <b>Tampil sekali.</b> QR ini berisi kunci perangkat — jangan difoto, disimpan, atau dikirim. Setelah ditutup
            QR tidak bisa dibuka lagi; bila perlu, pakai &quot;Ganti kunci &amp; QR&quot; (kunci lama langsung mati).
          </span>
        </div>
        <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
          <div className="flex h-[260px] w-[260px] flex-shrink-0 items-center justify-center rounded-lg border border-kn-divider bg-white">
            {img ? <img data-testid="handheld-qr-img" src={img} alt={`QR pemasangan ${code}`} width={260} height={260} />
              : <span className="text-fs-12 text-kn-text-2">{imgErr || "Membuat QR…"}</span>}
          </div>
          <div className="min-w-0 space-y-2 text-fs-12">
            <div>
              <p className="text-kn-text-2">Alamat server di QR</p>
              <p data-testid="handheld-qr-url" className="break-all font-mono font-semibold">{info.url || "— (kosong: ketik di alat)"}</p>
              <p className="text-kn-text-2">Pastikan alamat ini bisa dibuka dari WiFi gudang tempat C5 dipakai.</p>
            </div>
            <div>
              <p className="text-kn-text-2">Kode alat</p>
              <p data-testid="handheld-qr-code" className="font-mono font-semibold">{code}</p>
            </div>
            <ol className="list-decimal space-y-0.5 pl-4 text-kn-text">
              <li>Di C5: buka <b>Sambungkan alat ke ERP</b>.</li>
              <li>Tekan <b>Pindai QR dari ERP</b> lalu arahkan ke QR ini.</li>
              <li>Tekan <b>Uji &amp; simpan</b>. Alat siap dipakai operator.</li>
            </ol>
            {showKey ? (
              <p data-testid="handheld-qr-key" className="break-all rounded bg-kn-neutral-soft px-2 py-1 font-mono">{grant.api_key}</p>
            ) : (
              <button type="button" className="link-button" data-testid="handheld-qr-show-key" onClick={() => setShowKey(true)}>
                Tampilkan kunci (untuk ketik manual di alat)
              </button>
            )}
          </div>
        </div>
      </div>
    </FormModal>
  );
}
