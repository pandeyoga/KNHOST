/** RndField — label & kotak petunjuk seragam untuk semua pop-up R&D (satu ukuran font, satu jarak). */
export function Field({ label, children, testId, wide = false }) {
  return (
    <label className={`block ${wide ? "sm:col-span-full" : ""}`} data-testid={testId}>
      <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">{label}</span>
      {children}
    </label>
  );
}

const TONES = {
  info: "bg-kn-action-soft text-kn-action",
  warn: "bg-kn-warning-soft text-kn-warning-text",
  ok: "bg-kn-success-soft text-kn-success-text",
  danger: "bg-kn-danger-soft text-kn-danger-text",
};

export function Hint({ tone = "info", children, testId }) {
  return <div className={`rounded-lg px-3 py-2 text-fs-12 leading-relaxed ${TONES[tone] || TONES.info}`} data-testid={testId}>{children}</div>;
}

/** Kaki pop-up seragam: Batal + tombol aksi utama. */
export function Footer({ onClose, onConfirm, confirmLabel, busy, disabled, icon: Icon, testId, title }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <button type="button" className="secondary-button" onClick={onClose} disabled={busy}>Batal</button>
      <button type="button" className="primary-button" onClick={onConfirm} disabled={busy || disabled} data-testid={testId} title={title || ""}>
        {Icon && <Icon size={13} />} {busy ? "Memproses…" : confirmLabel}
      </button>
    </div>
  );
}
