/**
 * RowMenu — menu "aksi lain" satu baris daftar (docs/gelombang-besar/KOMPONEN.md §2): satu tombol titik tiga, isinya
 * nama aksi yang lengkap. Dipakai bila satu baris punya lebih dari dua aksi; aksi terpenting tetap tombol biasa di sampingnya.
 *
 *   <RowMenu label={`Aksi lain ${f.number}`} testId={`fkt-menu-${f.id}`} items={[
 *     { key: "cetak", label: "Cetak", icon: Printer, onClick: () => cetak(f) },
 *     { key: "batal", label: "Batalkan faktur", icon: Ban, bahaya: true, onClick: () => batalkan(f) },
 *   ]} />
 *
 * `teks` (opsional) = pemicu bertulisan untuk bilah atas (mis. "Aturan pajak"), bukan titik tiga; `icon` = ikonnya, `sempit` = tulisannya hilang
 * bila tempatnya sempit (kelas `kn-teks-lebar`), namanya tetap di keterangan.
 * Butir: key · label · onClick · icon? · ket? (satu baris penjelasan di bawah namanya) · bahaya? (merah) · disabled? · title? (alasan bila mati; tertulis di bawah namanya) · testId?; butir kosong/false
 * dilewati; tanpa butir → tidak tampil. Papan ketik: ↑/↓ pindah butir, Esc menutup.
 */
import { useRef, useState } from "react";
import { ChevronDown, MoreHorizontal } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export default function RowMenu({ items = [], label = "Aksi lain", teks = "", icon: Pemicu = null, sempit = false, testId, className = "" }) {
  const [buka, setBuka] = useState(false);
  const isi = useRef(null);
  const daftar = (items || []).filter(Boolean);
  if (!daftar.length) return null;
  const pindah = (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const tombol = [...(isi.current?.querySelectorAll('[role="menuitem"]:not(:disabled)') || [])];
    const kini = tombol.indexOf(document.activeElement);
    tombol[(kini + (e.key === "ArrowDown" ? 1 : -1) + tombol.length) % tombol.length]?.focus();
  };
  return (
    <Popover open={buka} onOpenChange={setBuka}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={label} title={label} aria-haspopup="menu" data-testid={testId}
          className={`${teks ? "secondary-button" : "icon-button btn-sm"} ${className}`.trim()} onClick={(e) => e.stopPropagation()}>
          {teks ? <>{Pemicu && <Pemicu size={16} aria-hidden="true" />}<span className={sempit ? "kn-teks-lebar" : undefined}>{teks}</span><ChevronDown size={14} aria-hidden="true" /></> : <MoreHorizontal size={14} aria-hidden="true" />}
        </button>
      </PopoverTrigger>
      <PopoverContent ref={isi} align="end" role="menu" aria-label={label} onKeyDown={pindah}
        className="w-auto min-w-[200px] max-w-[300px] p-1">
        {daftar.map((it) => {
          const Ikon = it.icon;
          return (
            <button key={it.key} type="button" role="menuitem" data-testid={it.testId} disabled={it.disabled} title={it.title}
              className={`kn-menu-item${it.bahaya ? " kn-menu-bahaya" : ""}`}
              onClick={() => { setBuka(false); it.onClick?.(); }}>
              {Ikon ? <Ikon size={16} aria-hidden="true" /> : null}
              <span className="min-w-0">{it.label}
                {it.ket && !(it.disabled && it.title) ? <small className="block text-fs-12 text-kn-text-2">{it.ket}</small> : null}
                {it.disabled && it.title ? <small className="block text-fs-12" data-testid={it.testId ? `${it.testId}-alasan` : undefined}>{it.title}</small> : null}
              </span>
            </button>
          );
        })}
      </PopoverContent>
    </Popover>
  );
}
