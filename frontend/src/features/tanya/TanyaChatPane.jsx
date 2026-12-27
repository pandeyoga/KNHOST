import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";
import { TanyaChatBox } from "./TanyaChatBox";

/** Tinggi panel = sisa layar dari posisinya (kotak tanya tetap di bawah, pesan bergulir di atasnya). */
export function useFillHeight(ref, gap = 16, ready = true) {
  useLayoutEffect(() => {
    const fit = () => {
      const el = ref.current;
      if (!el) return;
      const g = window.matchMedia("(max-width: 900px)").matches ? gap + 56 : gap;
      el.style.height = `${Math.max(380, window.innerHeight - el.getBoundingClientRect().top - window.scrollY - g)}px`;
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [ref, gap, ready]);
}

/** Contoh pertanyaan, tepat di atas kotak tanya; klik = langsung ditanyakan. */
export function TanyaWelcome({ prompts, onPick }) {
  return (
    <div className="tanya-welcome" data-testid="tanya-empty-state">
      <h2 className="tanya-welcome-title">Contoh pertanyaan</h2>
      <div className="tanya-welcome-prompts">
        {prompts.map((p, i) => (
          <button key={i} type="button" className="tanya-welcome-prompt" onClick={() => onPick(p)} title={p.label}
            data-testid={`tanya-welcome-prompt-${i}`}>{p.label}</button>
        ))}
      </div>
      <p className="tanya-welcome-sub">Angka dihitung dari data aplikasi sesuai hak akses Anda, dilengkapi grafik, tabel, dan unduhan Excel.</p>
    </div>
  );
}

/** Panel tanya jawab: percakapan bergulir, kotak tanya tetap di bawah seperti aplikasi obrolan (pemilik 26 Des, U-11). */
export function TanyaChatPane({ children, scrollKey, composer }) {
  const paneRef = useRef(null);
  const scrollRef = useRef(null);
  const [atBottom, setAtBottom] = useState(true);
  useFillHeight(paneRef);
  const toBottom = (smooth = true) => scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  // Audit UI 24 Okt (119, HP) — JANGAN gulir ke bawah saat pertama dipasang: sapaan pembuka (judul) dulu
  // terpotong tinggal "ini?" karena area pesan langsung digulir ke dasar sebelum ada percakapan.
  const initialKey = useRef(scrollKey);
  useEffect(() => {
    if (scrollKey === initialKey.current) return;
    if (atBottom) toBottom();
  }, [scrollKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const onScroll = (e) => {
    const el = e.currentTarget;
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 80);
  };
  return (
    <div className="tanya-chat" ref={paneRef} data-testid="tanya-chat-pane">
      <div className="tanya-pesan">
        <div className="tanya-scroll" ref={scrollRef} onScroll={onScroll} data-testid="tanya-chat-scroll">
          <div className="tanya-col">{children}</div>
        </div>
        {!atBottom && (
          <button type="button" className="tanya-to-bottom" onClick={() => toBottom()} aria-label="Ke pesan terbaru" data-testid="tanya-scroll-bottom">
            <ArrowDown className="h-4 w-4" />
          </button>
        )}
      </div>
      <div className="tanya-composer-wrap"><div className="tanya-col"><TanyaChatBox {...composer} /></div></div>
    </div>
  );
}
