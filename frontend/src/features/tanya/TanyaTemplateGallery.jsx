import { Bookmark, ChevronRight, Trash2 } from "lucide-react";
import FilterSelect from "../../components/FilterSelect";
import { PERIOD_LABELS } from "./tanyaFormat";

/** Rentang waktu laporan; mengganti nilainya menjalankan ulang laporan yang sedang dibuka. */
export function TanyaPeriodChips({ presets, value, onChange }) {
  return (
    <div className="tanya-periods">
      <FilterSelect testId="tanya-period" ariaLabel="Periode laporan" value={value} onChange={onChange} className="!w-full"
        options={presets.map((p) => ({ key: p, label: PERIOD_LABELS[p] || p }))} />
    </div>
  );
}

function MyTemplates({ items, onAsk, onDelete }) {
  if (!items?.length) return null;
  return (
    <section className="tanya-group" data-testid="tanya-my-templates">
      <div className="tanya-group-title">Template saya</div>
      {items.map((t) => (
        <div key={t.id} className="tanya-sess">
          <button type="button" className="tanya-sess-main" onClick={() => onAsk(t.question)} data-testid={`tanya-my-template-${t.id}`}>
            <span className="tanya-tpl-title"><Bookmark className="h-3.5 w-3.5 inline" /> {t.title}</span>
            {t.title !== t.question && <span className="tanya-tpl-prompt">{t.question}</span>}
          </button>
          <button type="button" className="tanya-icon-btn" onClick={() => onDelete(t.id)} aria-label="Hapus template" data-testid={`tanya-my-template-delete-${t.id}`}><Trash2 className="h-4 w-4" /></button>
        </div>
      ))}
    </section>
  );
}

/** `financeCard` (AG-T4) = kartu Paket tutup buku di awal grup "Keuangan" (tampil walau grup tanpa templat). */
export function TanyaTemplateGallery({ groups, templates, activeId, onRun, myTemplates, onAskMine, onDeleteMine, financeCard = null }) {
  return (
    <nav className="tanya-gallery" data-testid="tanya-template-gallery">
      <MyTemplates items={myTemplates} onAsk={onAskMine} onDelete={onDeleteMine} />
      {groups.map((g) => {
        const list = templates.filter((t) => t.group === g);
        const extra = g === "Keuangan" ? financeCard : null;
        if (!list.length && !extra) return null;
        return (
          <section key={g} className="tanya-group">
            <div className="tanya-group-title">{g}</div>
            {extra}
            {list.map((t) => (
              <button key={t.id} type="button" className={`tanya-tpl ${activeId === t.id ? "active" : ""}`}
                onClick={() => onRun(t)} data-testid={`tanya-template-${t.id}`}>
                <span>
                  <span className="tanya-tpl-title">{t.title}</span>
                  <span className="tanya-tpl-prompt">{t.prompt}</span>
                </span>
                <ChevronRight className="h-4 w-4" />
              </button>
            ))}
          </section>
        );
      })}
    </nav>
  );
}
