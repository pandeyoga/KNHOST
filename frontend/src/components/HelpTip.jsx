import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";
import { useEscapeClose } from "@/utils/escapeLayers";

/** Ikon "?" — penjelasan dibuka saat diklik, bukan paragraf yang dipajang (pola UI §1.4). */
export default function HelpTip({ text, testId, label = "Penjelasan" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const catatan = useRef(null);
  const [geser, setGeser] = useState(0);
  // Esc lewat tumpukan lapisan bersama (`useEscapeClose`, penjaga verify_escape_layers): bila ? dibuka di dalam pop-up,
  // Esc menutup catatan ? dulu, bukan pop-up di bawahnya.
  useEscapeClose(open, () => setOpen(false));
  useEffect(() => {
    if (!open) return undefined;
    const off = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, [open]);
  // Catatannya digeser secukupnya supaya tidak keluar tepi layar (HP, atau "?" di ujung kanan bilah).
  useLayoutEffect(() => {
    if (!open || !ref.current || !catatan.current) return;
    const kiri = ref.current.getBoundingClientRect().left;
    const lebar = catatan.current.offsetWidth;
    const layar = document.documentElement.clientWidth;
    setGeser(Math.max(8 - kiri, Math.min(0, layar - 8 - lebar - kiri)));
  }, [open]);
  if (!text) return null;
  return (
    <span className="relative inline-flex" ref={ref}>
      <button type="button" aria-label={label} aria-expanded={open} data-testid={testId}
        className="icon-button btn-sm !border-0 !bg-transparent text-kn-neutral hover:text-kn-action"
        onClick={() => setOpen((v) => !v)}>
        <HelpCircle size={15} />
      </button>
      {open && (
        <span ref={catatan} role="note" style={{ left: geser }} data-testid={testId ? `${testId}-text` : undefined}
          className="absolute top-full z-30 w-[300px] max-w-[calc(100vw-16px)] rounded-lg border border-kn-divider bg-white p-2.5 text-left text-fs-12 font-normal normal-case leading-relaxed tracking-normal text-kn-text shadow-lg">
          {text}
        </span>
      )}
    </span>
  );
}
