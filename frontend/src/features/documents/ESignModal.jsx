// ESignModal — tanda tangan elektronik: gambar TTD (canvas) → kirim OTP (simulasi)
// → verifikasi → tersimpan + kode verifikasi publik + QR link.
// Memakai `FormModal` baku; tombol tiap langkah (Batal/Kirim OTP, Kembali/Verifikasi, Selesai) ada di kakinya.
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime } from "../../utils/formatters";
import { useSaatBuka } from "../../hooks/useSaatBuka";
import { PenLine, CheckCircle2, ExternalLink } from "lucide-react";

function SignaturePad({ onChange }) {
  const canvasRef = useRef(null);
  const drawing = useRef(false);
  const last = useRef({ x: 0, y: 0 });

  const ctxOf = () => {
    const c = canvasRef.current;
    const ctx = c.getContext("2d");
    ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.lineWidth = 2.4; ctx.strokeStyle = "#0B1B3B";
    return ctx;
  };
  const pos = (e) => {
    const c = canvasRef.current;
    const rect = c.getBoundingClientRect();
    const t = e.touches ? e.touches[0] : e;
    return { x: (t.clientX - rect.left) * (c.width / rect.width), y: (t.clientY - rect.top) * (c.height / rect.height) };
  };
  const start = (e) => { e.preventDefault(); drawing.current = true; last.current = pos(e); };
  const move = (e) => {
    if (!drawing.current) return;
    e.preventDefault();
    const ctx = ctxOf(); const p = pos(e);
    ctx.beginPath(); ctx.moveTo(last.current.x, last.current.y); ctx.lineTo(p.x, p.y); ctx.stroke();
    last.current = p;
  };
  const end = () => {
    if (!drawing.current) return;
    drawing.current = false;
    onChange(canvasRef.current.toDataURL("image/png"));
  };
  const clear = () => {
    const c = canvasRef.current; c.getContext("2d").clearRect(0, 0, c.width, c.height); onChange("");
  };

  useEffect(() => {
    const c = canvasRef.current;
    c.addEventListener("touchstart", start, { passive: false });
    c.addEventListener("touchmove", move, { passive: false });
    c.addEventListener("touchend", end);
    return () => {
      c.removeEventListener("touchstart", start);
      c.removeEventListener("touchmove", move);
      c.removeEventListener("touchend", end);
    };
  }); // eslint-disable-line

  return (
    <div className="grid gap-1">
      <div className="flex items-center justify-between">
        <span className="field-label !mb-0">Tanda tangan</span>
        <Button jenis="teks" kecil onClick={clear} testId="esign-clear">Bersihkan</Button>
      </div>
      <canvas
        ref={canvasRef} width={460} height={170}
        onMouseDown={start} onMouseMove={move} onMouseUp={end} onMouseLeave={end}
        className="w-full touch-none rounded-lg border border-dashed border-kn-field-border bg-kn-neutral-soft cursor-crosshair"
        data-testid="esign-canvas"
      />
      <p className="text-fs-12 text-kn-text-2">Gambar tanda tangan di kotak ini dengan tetikus atau jari.</p>
    </div>
  );
}

export default function ESignModal({ open, onClose, doc, currentUser, onSigned }) {
  const [step, setStep] = useState("form"); // form | otp | done
  const [signerName, setSignerName] = useState("");
  const [signerRole, setSignerRole] = useState("");
  const [signerContact, setSignerContact] = useState("");
  const [signature, setSignature] = useState("");
  const [otp, setOtp] = useState("");
  const [reqInfo, setReqInfo] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);

  // P1-D (X2-A W-1) — diisi sekali saat dibuka, bukan setiap induknya digambar ulang.
  useSaatBuka(open && `${doc?.doc_type || ""}:${doc?.source_id || ""}`, () => {
    setStep("form"); setSignerName(currentUser?.name || ""); setSignerRole("");
    setSignerContact(""); setSignature(""); setOtp(""); setReqInfo(null); setResult(null);
    setErr(""); setCopied(false);
  });

  const sendOtp = useCallback(async () => {
    setErr("");
    if (!signerName.trim()) { setErr("Nama penandatangan wajib diisi."); return; }
    if (!signature) { setErr("Bubuhkan tanda tangan terlebih dahulu."); return; }
    setBusy(true);
    try {
      const r = await axios.post(`${API}/esign/request`, {
        doc_type: doc.doc_type, source_id: doc.source_id, entity_id: doc.entity_id,
        signer_name: signerName.trim(), signer_role: signerRole.trim(), signer_contact: signerContact.trim(),
      });
      setReqInfo(r.data);
      if (r.data.reveal_code) setOtp(r.data.reveal_code); // auto-isi di mode simulasi
      setStep("otp");
    } catch (e) { setErr(apiErrorText(e, "Gagal mengirim OTP.")); }
    finally { setBusy(false); }
  }, [signerName, signerRole, signerContact, signature, doc]);

  const doVerify = useCallback(async () => {
    setErr("");
    if (!otp.trim()) { setErr("Masukkan kode OTP."); return; }
    setBusy(true);
    try {
      const r = await axios.post(`${API}/esign/verify`, {
        request_id: reqInfo.request_id, otp: otp.trim(), signature_b64: signature,
      });
      setResult(r.data); setStep("done");
      onSigned && onSigned();
    } catch (e) { setErr(apiErrorText(e, "Verifikasi gagal.")); }
    finally { setBusy(false); }
  }, [otp, reqInfo, signature, onSigned]);

  const copyLink = () => {
    if (result?.verify_url) {
      navigator.clipboard?.writeText(result.verify_url);
      setCopied(true); setTimeout(() => setCopied(false), 2000);
    }
  };

  if (!open) return null;

  const footer = (
    <div className="kn-modal-actions">
      {step === "form" && (
        <>
          <Button onClick={onClose} disabled={busy} testId="esign-cancel">Batal</Button>
          <Button jenis="utama" onClick={sendOtp} sibuk={busy} disabled={busy} testId="esign-send-otp">Kirim OTP</Button>
        </>
      )}
      {step === "otp" && (
        <>
          <Button onClick={() => setStep("form")} disabled={busy}>Kembali</Button>
          <Button jenis="utama" onClick={doVerify} sibuk={busy} disabled={busy} testId="esign-verify">Verifikasi dan tandatangani</Button>
        </>
      )}
      {step === "done" && result && <Button jenis="utama" onClick={onClose} testId="esign-done">Selesai</Button>}
    </div>
  );

  return (
    <FormModal open onClose={onClose} icon={PenLine} testId="esign-modal" busy={busy} error={err}
      title="Tanda tangan elektronik" subtitle={[doc?.label, doc?.number].filter(Boolean).join(" ")}
      footer={footer}>
      <div>
        {step === "form" && (
          <div className="grid gap-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <label className="field-label">Nama penandatangan</label>
                <input className="field w-full" value={signerName} onChange={(e) => setSignerName(e.target.value)} data-testid="esign-signer-name" />
              </div>
              <div>
                <label className="field-label">Jabatan</label>
                <input className="field w-full" value={signerRole} onChange={(e) => setSignerRole(e.target.value)} placeholder="Contoh: Manajer" data-testid="esign-signer-role" />
              </div>
            </div>
            <div>
              <label className="field-label">Kontak (opsional)</label>
              <input className="field w-full" value={signerContact} onChange={(e) => setSignerContact(e.target.value)} placeholder="Nomor HP atau email" data-testid="esign-signer-contact" />
            </div>
            <SignaturePad onChange={setSignature} />
          </div>
        )}

        {step === "otp" && (
          <div className="grid gap-3">
            <div className="rounded-lg bg-kn-action-soft px-3 py-2 text-fs-12 text-kn-action">
              {reqInfo?.message || "Kode OTP telah dikirim."}
              {reqInfo?.reveal_code && (
                <span className="ml-1 font-semibold"> Kode simulasi: <b data-testid="esign-otp-hint">{reqInfo.reveal_code}</b></span>
              )}
            </div>
            <div>
              <label className="field-label">Kode OTP</label>
              <input className="field w-full text-center text-fs-20 tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))} data-testid="esign-otp-input" />
            </div>
          </div>
        )}

        {step === "done" && result && (
          <div className="grid gap-3 text-center">
            <div className="flex flex-col items-center gap-1 pt-1">
              <CheckCircle2 size={44} className="text-kn-success-text" />
              <h4 className="text-fs-16 font-bold">Dokumen sudah ditandatangani</h4>
              <p className="text-fs-12 text-kn-text-2">Oleh {result.signer_name}, {formatDateTime(result.signed_at)}</p>
            </div>
            <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-3 py-2 text-left">
              <p className="text-fs-12 text-kn-text-2">Kode verifikasi</p>
              <p className="text-fs-20 font-bold tracking-wide" data-testid="esign-result-code">{result.verification_code}</p>
              <div className="mt-1 flex items-center gap-2">
                <a href={result.verify_url} target="_blank" rel="noreferrer" className="link-button inline-flex items-center gap-1" data-testid="esign-verify-link"><ExternalLink size={12} /> Buka halaman verifikasi</a>
                <Button jenis="teks" kecil onClick={copyLink}>{copied ? "Tersalin" : "Salin tautan"}</Button>
              </div>
            </div>
          </div>
        )}
      </div>
    </FormModal>
  );
}
