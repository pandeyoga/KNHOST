/**
 * ApprovalTypeList — daftar jenis persetujuan di kiri Pusat Persetujuan: satu baris per jenis + jumlahnya.
 *
 * `groups` = [{ title, items: [{ key, label, count, testId, title? }] }] · `value` · `onChange(key)`.
 * Di layar sempit daftar ini diganti dropdown dengan isi yang sama (dirender pemanggil).
 */
export default function ApprovalTypeList({ groups = [], value, onChange, testId }) {
  return (
    <nav role="tablist" aria-orientation="vertical" aria-label="Jenis persetujuan" data-testid={testId}
      className="hidden min-w-0 content-start gap-3 lg:grid">
      {groups.filter((g) => g.items.length > 0).map((g) => (
        <div key={g.title} role="presentation" className="min-w-0">
          <p className="px-2 pb-1 text-fs-12 text-kn-text-2">{g.title}</p>
          {g.items.map((t) => {
            const aktif = t.key === value;
            return (
              <button key={t.key} type="button" role="tab" aria-selected={aktif} data-testid={t.testId} title={t.title || t.label}
                onClick={() => onChange(t.key)}
                className={`flex w-full min-w-0 items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-fs-13 ${
                  aktif ? "bg-kn-action-soft font-semibold text-kn-action" : `${t.count === 0 ? "text-kn-text-2" : "text-kn-text"} hover:bg-kn-neutral-soft`}`}>
                <span className="min-w-0 truncate">{t.label}</span>
                {t.count !== undefined && t.count !== null && (
                  <span className={`shrink-0 tabular-nums ${aktif || !t.count ? "" : "font-semibold"}`}>{t.count}</span>
                )}
              </button>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
