import { useEffect, useRef, useState } from "react";
import { Camera, Search } from "lucide-react";

const bisaKamera = () => typeof window !== "undefined" && "BarcodeDetector" in window && !!navigator.mediaDevices?.getUserMedia;

/** Pindai QR roll: kamera (BarcodeDetector `qr_code`) bila didukung; selalu ada isian "Ketik nomor roll" + "Cari".
 *  `onCode(kode, cara)` — cara "qr" | "ketik". Kode kamera dikirim mentah (server mem-parsing "Roll …"); ketikan
 *  dibersihkan dari awalan "Roll" (aturan `parse_kode` server) karena layar pindai lain tidak mem-parsing. Dipakai ulang Task 13. */
export default function QrCameraScan({ onCode, testId = "m-rqc-scan", disabled = false, ketik = true }) {
  const [text, setText] = useState("");
  const [cam, setCam] = useState(false);
  const [camErr, setCamErr] = useState("");
  const video = useRef(null);
  const cb = useRef(onCode);
  cb.current = onCode;
  const last = useRef({ code: "", at: 0 });

  useEffect(() => {
    if (!cam) return undefined;
    let stop = false; let stream = null; let timer = null;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (stop) { stream.getTracks().forEach((t) => t.stop()); return; }
        video.current.srcObject = stream;
        await video.current.play();
        const det = new window.BarcodeDetector({ formats: ["qr_code"] });
        const tick = async () => {
          if (stop) return;
          try {
            const hit = (await det.detect(video.current))[0];
            const code = hit?.rawValue;
            if (code && !(last.current.code === code && Date.now() - last.current.at < 3000)) {
              last.current = { code, at: Date.now() };
              cb.current(code, "qr");
            }
          } catch { /* bingkai gagal dibaca — coba lagi */ }
          timer = setTimeout(tick, 400);
        };
        tick();
      } catch {
        setCamErr("Kamera tidak bisa dibuka. Ketik nomor roll saja.");
        setCam(false);
      }
    })();
    return () => { stop = true; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()); };
  }, [cam]);

  const cari = () => { const c = text.trim().replace(/^roll(?=[\s:])[\s:]*/i, "").trim(); if (!c || disabled) return; setText(""); cb.current(c, "ketik"); };
  if (!ketik && !bisaKamera()) return null;   // kamera saja (layarnya sudah punya kotak cari)
  return (
    <div className="space-y-2" data-testid={testId}>
      {bisaKamera() && !disabled && (
        <button type="button" className="secondary-button flex w-full items-center justify-center gap-1.5 py-2.5" onClick={() => { setCamErr(""); setCam((v) => !v); }} data-testid={`${testId}-cam`}>
          <Camera size={15} /> {cam ? "Tutup kamera" : "Pindai QR roll"}
        </button>
      )}
      {cam && <video ref={video} muted playsInline className="w-full rounded-lg bg-black" data-testid={`${testId}-video`} />}
      {camErr && <p className="text-fs-12 text-kn-danger-text" data-testid={`${testId}-cam-error`}>{camErr}</p>}
      {ketik && <div className="flex gap-2">
        <input className="form-input min-w-0 flex-1" placeholder="Ketik nomor roll" value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); cari(); } }} data-testid={`${testId}-input`} />
        <button type="button" className="primary-button flex items-center gap-1 px-4" disabled={disabled || !text.trim()} onClick={cari} data-testid={`${testId}-go`}><Search size={14} /> Cari</button>
      </div>}
    </div>
  );
}
