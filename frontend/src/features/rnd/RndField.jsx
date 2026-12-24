import Button from "../../components/Button";

/** RndField — label & kotak petunjuk seragam untuk semua pop-up R&D (satu ukuran font, satu jarak). */
export function Field({ label, children, testId, wide = false }) {
  return (
    <label className={`block ${wide ? "sm:col-span-full" : ""}`} data-testid={testId}>
      <span className="field-label">{label}</span>
      {children}
    </label>
  );
}

const NADA = { info: "info", warn: "warning", ok: "success", danger: "danger" };

export function Hint({ tone = "info", children, testId }) {
  return <div className={`notice-bar ${NADA[tone] || "info"}`} data-testid={testId}><span>{children}</span></div>;
}

/** Kaki pop-up seragam: Batal + tombol aksi utama. */
export function Footer({ onClose, onConfirm, confirmLabel, busy, disabled, testId, title }) {
  return (
    <div className="kn-modal-actions">
      <Button disabled={busy} onClick={onClose}>Batal</Button>
      <Button jenis="utama" sibuk={busy} disabled={disabled} title={title} testId={testId} onClick={onConfirm}>{confirmLabel}</Button>
    </div>
  );
}
