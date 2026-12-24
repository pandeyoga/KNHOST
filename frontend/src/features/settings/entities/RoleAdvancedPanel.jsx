/** RoleAdvancedPanel — konfigurasi lanjutan satu modul: tiap halaman/bagian (sumber daya izin)
 *  dengan aksi rinci (Lihat · Buat · Ubah · Hapus · Setujui …). */
import { AlertTriangle, Check } from "lucide-react";

import { fullActions, sameActions } from "./roleAccessUtil";

export default function RoleAdvancedPanel({ module, perms, original, labels, disabled, onToggle, onSetResource }) {
  const rl = labels?.resource_labels || {};
  const al = labels?.action_labels || {};
  return (
    <div className="mt-2 space-y-1.5 rounded-md border border-dashed border-kn-action bg-kn-action-soft p-2.5"
         data-testid={`role-advanced-panel-${module.id}`}>
      <p className="text-fs-12 text-kn-text-2">
        <b>Aktivitas</b> per halaman. Memilih aksi apa pun otomatis menyalakan <b>Lihat</b>; mencabut Lihat mematikan semua aksi halaman itu.
      </p>
      {module.resources.map((res) => {
        const full = fullActions(module, res);
        const have = new Set(perms[res] || []);
        const allOn = full.length > 0 && full.every((a) => have.has(a));
        const changed = original && !sameActions(perms[res], original[res]);
        return (
          <div key={res} className={`rounded-md border bg-white px-2.5 py-2 ${changed ? "border-kn-warning-text" : "border-kn-divider"}`}
               data-testid={`role-resource-row-${res}`}>
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <p className="text-fs-13 font-bold text-kn-text" data-testid={`role-resource-label-${res}`}>{rl[res] || res}</p>
              <span className="text-fs-12 text-kn-neutral">{have.size}/{full.length} aksi</span>
              {changed && <span className="text-fs-12 font-semibold text-kn-warning-text" data-testid={`role-resource-changed-${res}`}>diubah</span>}
              <span className="ml-auto flex gap-1">
                <button type="button" disabled={disabled} data-testid={`role-resource-all-${res}`}
                        onClick={() => onSetResource(res, true)}
                        className={`rounded-full border px-2 py-0.5 text-fs-12 font-semibold ${allOn ? "border-kn-success-text text-kn-success-text" : "border-kn-field-border text-kn-text-2 hover:border-kn-action"}`}>
                  Semua
                </button>
                <button type="button" disabled={disabled} data-testid={`role-resource-none-${res}`}
                        onClick={() => onSetResource(res, false)}
                        className={`rounded-full border px-2 py-0.5 text-fs-12 font-semibold ${!have.size ? "border-kn-text text-kn-text" : "border-kn-field-border text-kn-text-2 hover:border-kn-action"}`}>
                  Tidak ada
                </button>
              </span>
            </div>
            <div className="flex flex-wrap gap-1">
              {full.map((a) => {
                const on = have.has(a);
                // PR-T5 — aksi berisiko: ikon peringatan + petunjuk berisi kalimat akibatnya.
                const risk = module.sensitive_actions?.[res]?.[a];
                return (
                  <button key={a} type="button" disabled={disabled} aria-pressed={on}
                          data-testid={`role-action-${res}-${a}`} title={risk ? `Peran ini bisa ${risk}.` : undefined}
                          onClick={() => onToggle(res, a)}
                          className={`inline-flex items-center gap-0.5 rounded-md border px-1.5 py-0.5 text-fs-12 font-semibold transition-colors disabled:opacity-50 ${
                            on ? "border-kn-action bg-kn-action-soft text-kn-action" : "border-kn-field-border bg-white text-kn-neutral hover:border-kn-action"}`}>
                    {on && <Check size={9} />} {al[`${res}.${a}`] || al[a] || a}
                    {risk && <AlertTriangle size={9} className="text-kn-warning-text" aria-label={`Berisiko: peran ini bisa ${risk}`}
                                            data-testid={`role-action-sensitive-${res}-${a}`} />}
                  </button>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}
