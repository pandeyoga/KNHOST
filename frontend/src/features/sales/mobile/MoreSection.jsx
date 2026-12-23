import { useState } from "react";
import { ChevronDown } from "lucide-react";

const KEY = "kn_m_more_open";
const read = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { return {}; } };

/** Kelompok menu Lainnya yang bisa dibuka/tutup; status diingat per perangkat. */
export default function MoreSection({ id, title, count, defaultOpen = false, children }) {
  const [open, setOpen] = useState(() => read()[id] ?? defaultOpen);
  const toggle = () => { const next = !open; setOpen(next); localStorage.setItem(KEY, JSON.stringify({ ...read(), [id]: next })); };
  return (
    <div className="m-card overflow-hidden" data-testid={`mobile-more-section-${id}`}>
      <button type="button" className="m-press flex min-h-touch w-full items-center gap-2 px-4 text-left" onClick={toggle} aria-expanded={open}
        data-testid={`mobile-more-section-toggle-${id}`}>
        <span className="flex-1 kn-hp-title">{title}</span>
        {count != null && <span className="kn-hp-support tabular-nums">{count}</span>}
        <ChevronDown size={18} aria-hidden="true" className={`text-kn-text-2 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="border-t border-kn-divider px-4" data-testid={`mobile-more-section-body-${id}`}>{children}</div>}
    </div>
  );
}
