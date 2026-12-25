/** Pilihan di formulir gudang: beberapa sekaligus (Centang) atau salah satu (Pilihan). Kotak isian biasa, tanpa warna sendiri. */
export function Centang({ label, checked, onChange, testId, disabled = false }) {
  return (
    <label className="inline-flex min-h-[28px] items-center gap-1.5 text-fs-13">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={onChange} data-testid={testId} /> {label}
    </label>
  );
}

/** `items` [{key, label}] — centang banyak nilai sekaligus. */
export function KelompokCentang({ judul, items, nilai = [], onToggle, testIdOf, testId, catatan = "", disabled = false }) {
  return (
    <fieldset data-testid={testId}>
      <legend className="field-label">{judul}</legend>
      <div className="flex flex-wrap gap-x-5 gap-y-1">
        {items.map((it) => <Centang key={it.key} label={it.label} checked={nilai.includes(it.key)} disabled={disabled} onChange={() => onToggle(it.key)} testId={testIdOf(it.key)} />)}
      </div>
      {catatan && <p className="mt-1 text-fs-12 text-kn-text-2">{catatan}</p>}
    </fieldset>
  );
}

export function Pilihan({ name, label, ket = "", checked, onChange, testId }) {
  return (
    <label className="flex items-start gap-2 text-fs-13">
      <input type="radio" name={name} className="mt-1" checked={checked} onChange={onChange} data-testid={testId} />
      <span><b className="block">{label}</b>{ket && <span className="block text-kn-text-2">{ket}</span>}</span>
    </label>
  );
}
