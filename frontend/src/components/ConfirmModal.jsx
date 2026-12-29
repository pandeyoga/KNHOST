import { useState, useEffect, useRef } from "react";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";
import { useZLapis } from "@/utils/lapisan";
import JendelaPortal from "@/components/JendelaPortal";
import { hasilAksi } from "@/utils/tutupBilaBerhasil";

/**
 * ConfirmModal — dialog konfirmasi generik (pengganti `window.confirm` / `window.prompt`).
 * Mendukung input alasan opsional (untuk aksi seperti tolak / tutup-kurang / batalkan).
 *
 * Biasanya TIDAK dipakai langsung: panggil `askConfirm()` / `askReason()` / `askText()`
 * dari `services/confirmService.js` — satu instansi dialog sudah dirender di root oleh
 * `components/ConfirmHost.jsx`. Pemakaian langsung tetap didukung untuk layar yang
 * memang perlu mengelola sendiri (mis. dialog dengan isi khusus).
 *
 * Props:
 *  - open, title, message
 *  - confirmLabel, cancelLabel, danger (warna tombol konfirmasi)
 *  - withReason, reasonLabel, reasonRequired, reasonPlaceholder
 *  - reasonMinLength: panjang MINIMUM alasan (0/1 = cukup tidak kosong). Ambangnya
 *    datang dari SERVER (mis. `/api/inspections/meta` → `policy.min_reason_length`),
 *    bukan ditebak layar. Alasannya terukur 2026-08-23: dialog ini dulu hanya menolak
 *    isian KOSONG, sehingga alasan "pendek" lolos di layar lalu dijawab **400** oleh
 *    server yang menuntut minimal 15 huruf — pengguna melihat galat merah untuk aturan
 *    yang seharusnya sudah kelihatan sebelum tombolnya bisa ditekan.
 *  - choices: [{key,label,description,danger}] → mode PILIHAN (FASE P6): setiap jawaban
 *    dapat tombolnya sendiri, dipakai `askChoice()`. Saat mode ini aktif tombol
 *    "Konfirmasi" tidak dirender — yang ada hanya pilihan-pilihan + Batal.
 *  - onChoose(key) -> dipanggil saat salah satu pilihan ditekan
 *  - inputType: "textarea" (baku) | "text" | "number" (papan angka di HP) | "password"  ← FASE P5, menggantikan
 *    `window.prompt`. "password" menyamarkan karakter; `prompt()` tidak bisa.
 *  - onConfirm(reason) -> boleh async; busy state dikelola di sini. P1-D — bila melempar galat atau mengembalikan
 *    `false` / `{ok: false, error}`, dialog TETAP terbuka dan galatnya tampil di dalamnya. Pemanggil menutup dialog hanya
 *    bila berhasil: `onConfirm={(r) => tutupBilaBerhasil(() => act(r), () => setBuka(false))}`.
 *  - error: pesan galat dari aksi terakhir — tampil DI DALAM dialog (dialog & alasan tetap) (23 Okt)
 *  - onCancel()
 *  - testId (prefix data-testid)
 *
 * Yang sudah dibereskan di satu tempat (FASE P5) supaya tiap pemanggil tidak
 * menyelesaikannya sendiri dengan cara berbeda:
 *  · **Esc menutup** (setara menekan Batal) — kecuali sedang memproses.
 *  · **Fokus otomatis** ke isian alasan bila ada, kalau tidak ke tombol konfirmasi,
 *    sehingga Enter langsung bekerja bagi pengguna keyboard.
 *  · **Backdrop pakai `overlayDismiss()`** (INV-UI-01: memilih opsi dropdown ber-portal
 *    Radix tidak boleh menutup dialog).
 *  · **Selalu di lapisan paling atas** (dibuka terakhir, `utils/lapisan`), karena
 *    dialog ini hampir selalu muncul DI ATAS modal lain — mis. "Batalkan transfer?" yang
 *    ditekan dari dalam modal detail transfer. Tanpa ini, pertanyaannya bersembunyi di
 *    belakang modal induk dan tombol tampak mati.
 *  · **Scroll halaman di belakang dikunci** selama dialog terbuka.
 */
export default function ConfirmModal({
  open,
  title,
  message,
  confirmLabel = "Konfirmasi",
  cancelLabel = "Batal",
  danger = false,
  withReason = false,
  reasonLabel = "Alasan",
  reasonRequired = true,
  reasonMinLength = 0,
  reasonPlaceholder = "",
  inputType = "textarea",
  choices = null,
  onChoose,
  onConfirm,
  onCancel,
  error = "",
  testId = "confirm-modal",
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [galat, setGalat] = useState("");
  const inputRef = useRef(null);
  const confirmRef = useRef(null);
  const firstChoiceRef = useRef(null);
  const hasChoices = Array.isArray(choices) && choices.length > 0;

  useEffect(() => {
    if (open) { setReason(""); setBusy(false); setGalat(""); }
  }, [open]);

  // Esc = Batal (lewat tumpukan lapisan `useEscapeClose` — INV-UI-10, supaya Esc di
  // dalam dropdown/pemilih tidak ikut membatalkan dialog ini) + kunci scroll latar.
  useEscapeClose(open, onCancel, busy);
  const z = useZLapis(open);

  useEffect(() => {
    if (!open) return undefined;
    const sebelumnya = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = sebelumnya;
    };
  }, [open, busy, onCancel]);

  // Fokus otomatis: isian alasan bila ada, lalu pilihan pertama (mode PILIHAN — tombol
  // "Konfirmasi" tidak dirender di mode itu, jadi tanpa ini tak ada yang menerima fokus
  // dan Enter/Tab pengguna keyboard jatuh ke luar dialog), kalau tidak tombol konfirmasi.
  useEffect(() => {
    if (!open) return undefined;
    const t = setTimeout(() => {
      (inputRef.current || firstChoiceRef.current || confirmRef.current)?.focus();
    }, 50);
    return () => clearTimeout(t);
  }, [open]);

  if (!open) return null;

  const blocked = busy || (withReason && reasonRequired
    && reason.trim().length < Math.max(1, Number(reasonMinLength) || 0));

  async function handleConfirm() {
    if (blocked) return;
    jalankan(() => onConfirm?.(reason.trim()));
  }

  async function jalankan(aksi) {
    setBusy(true); setGalat("");
    const r = await hasilAksi(aksi, "Belum berhasil. Coba lagi.");
    setBusy(false);
    if (!r.ok) setGalat(r.error);
  }

  async function handleChoose(key) {
    if (busy) return;
    jalankan(() => onChoose?.(key));
  }

  // Enter pada isian satu baris = konfirmasi (kebiasaan `prompt()` yang memang enak).
  function onInputKeyDown(e) {
    if (inputType !== "textarea" && e.key === "Enter") {
      e.preventDefault();
      handleConfirm();
    }
  }

  return (
    <JendelaPortal>
    <div className="modal-overlay kn-sheet-overlay" style={{ zIndex: z }} data-testid={testId} data-konfirmasi="" {...overlayDismiss(busy ? undefined : onCancel)}>
      <div className="kn-modal-card kn-sheet flex max-h-[calc(100dvh-2rem)] w-full max-w-[440px] flex-col" role="dialog" aria-modal="true" aria-label={title}>
        <div className="kn-modal-head shrink-0"><p className="kn-modal-title">{title}</p></div>
        <div className="kn-sheet-body min-h-0 flex-1 overflow-y-auto px-[18px] py-4">
        {message && <p className="m-0 text-fs-14 text-kn-text" data-testid={`${testId}-message`}>{message}</p>}
        {withReason && (
          <div className="mt-3 grid gap-1.5 first:mt-0">
            <label className="text-fs-13 font-semibold text-kn-text" htmlFor={`${testId}-reason`}>
              {reasonLabel}{reasonRequired ? " *" : ""}
            </label>
            {inputType === "textarea" ? (
              <textarea
                id={`${testId}-reason`}
                ref={inputRef}
                data-testid={`${testId}-reason`}
                className="form-input"
                rows="3"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={reasonPlaceholder}
              />
            ) : (
              <input
                id={`${testId}-reason`}
                ref={inputRef}
                data-testid={`${testId}-reason`}
                type={inputType === "password" ? "password" : "text"}
                inputMode={inputType === "number" ? "numeric" : undefined}
                className="form-input"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                onKeyDown={onInputKeyDown}
                placeholder={reasonPlaceholder}
                autoComplete={inputType === "password" ? "current-password" : "off"}
              />
            )}
            {/* Petunjuk HIDUP: menyebut ambangnya dan berapa huruf lagi yang kurang.
                Tombol yang mati tanpa penjelasan terbaca sebagai aplikasi rusak. */}
            {/* UAT 24 Okt (audit UI tahap 2) — G0-20: sebelum mengetik petunjuk abu netral (dulu langsung oranye dan
                menggurui); setelah mengetik baru hitung mundur oranye → hijau. */}
            {withReason && reasonRequired && Number(reasonMinLength) > 1 && (
              <span data-testid={`${testId}-reason-hint`}
                className={`text-fs-12 ${
                  !reason.trim() ? "text-kn-text-2"
                    : reason.trim().length >= Number(reasonMinLength) ? "text-kn-success-text" : "text-kn-warning-text"}`}>
                {!reason.trim()
                  ? `Minimal ${Number(reasonMinLength)} huruf.`
                  : reason.trim().length >= Number(reasonMinLength)
                    ? "Alasan sudah memadai."
                    : `Kurang ${Number(reasonMinLength) - reason.trim().length} huruf lagi (minimal ${Number(reasonMinLength)}).`}
              </span>
            )}
          </div>
        )}
        {hasChoices && (
          <div className="grid gap-2 mt-3" data-testid={`${testId}-choices`}>
            {choices.map((c, i) => (
              <button
                key={c.key}
                ref={i === 0 ? firstChoiceRef : undefined}
                type="button"
                data-testid={`${testId}-choice-${c.key}`}
                disabled={busy}
                onClick={() => handleChoose(c.key)}
                className={`w-full rounded-lg border px-3 py-2 text-left transition-colors
                  disabled:opacity-50 disabled:cursor-not-allowed ${
                  c.danger
                    ? "border-transparent bg-kn-danger-soft hover:border-kn-danger"
                    : "border-kn-divider bg-white hover:border-kn-action"
                }`}
              >
                <span className="block text-fs-14 font-bold text-kn-text">{c.label}</span>
                {c.description && (
                  <span className="mt-0.5 block text-fs-12 text-kn-text-2">
                    {c.description}
                  </span>
                )}
              </button>
            ))}
          </div>
        )}
        {(error || galat) && (
          <p className="kn-modal-error mt-2" role="alert"
            data-testid={`${testId}-error`}>{error || galat}</p>
        )}
        </div>
        <div className="kn-modal-foot shrink-0"><div className="kn-modal-actions">
          <button type="button" className={hasChoices ? "secondary-button btn-touch" : "secondary-button"} onClick={onCancel} disabled={busy}
            data-testid={`${testId}-cancel`}>{cancelLabel}</button>
          {!hasChoices && (
            <button
              ref={confirmRef}
              type="button"
              data-testid={`${testId}-confirm`}
              className={danger ? "danger-button" : "primary-button"}
              onClick={handleConfirm}
              disabled={blocked}
            >
              {busy ? "Memproses…" : confirmLabel}
            </button>
          )}
        </div></div>
      </div>
    </div>
    </JendelaPortal>
  );
}
