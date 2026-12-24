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

/** Pilih satu dari beberapa jawaban pendek. `options` = [{ key, label, hint, disabled }]; `sebaris` = berdampingan. */
export function PilihSatu({ label, options, value, onChange, testId, awalan, sebaris = false }) {
  return (
    <div role="radiogroup" aria-label={label} data-testid={testId}>
      {label && <span className="field-label">{label}</span>}
      <div className={sebaris ? "flex flex-wrap gap-x-6" : "grid gap-0.5"}>
        {options.map((o) => (
          <label key={o.key} className={`flex min-h-touch items-start gap-2 py-3 text-fs-14 sm:min-h-0 sm:py-1.5 ${o.disabled ? "text-kn-text-2" : "cursor-pointer"}`}>
            <input type="radio" name={testId} className="mt-0.5 h-4 w-4 shrink-0 accent-kn-action" disabled={o.disabled} checked={value === o.key}
              onChange={() => onChange(o.key)} data-testid={`${awalan || testId}-${o.key}`} />
            <span>{o.label}{o.hint && <span className="block text-fs-12 text-kn-text-2">{o.hint}</span>}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

/** Pilih beberapa sekaligus (kotak centang berdampingan). `options` = [{ key, label, hint, disabled }]; `value` = daftar kunci. */
export function PilihBanyak({ label, options, value, onToggle, testId, awalan }) {
  return (
    <div data-testid={testId}>
      {label && <span className="field-label">{label}</span>}
      <div className="flex flex-wrap gap-x-6">
        {options.map((o) => (
          <label key={o.key} title={o.hint || undefined} className={`flex min-h-touch items-center gap-2 text-fs-14 sm:min-h-0 sm:py-1.5 ${o.disabled ? "" : "cursor-pointer"}`}>
            <input type="checkbox" className="h-4 w-4 shrink-0 accent-kn-action" disabled={o.disabled} checked={value.includes(o.key)}
              onChange={() => onToggle(o.key)} data-testid={`${awalan}-${o.key}`} />
            {o.label}
          </label>
        ))}
      </div>
    </div>
  );
}
