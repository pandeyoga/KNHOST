/**
 * KNMultiSelect — pilih BANYAK dengan cari (docs/gelombang-besar/KOMPONEN.md §4). Untuk memilih satu tetap `KNSelect`.
 *
 *   <KNMultiSelect label="Pelanggan" semua="Semua pelanggan" value={[{ value, label }]} onChange={setPilihan}
 *     options={[{ value, label, ket }]} onSearch={cariDiServer} loading={memuat} testId="saring-pelanggan" />
 *
 * `value` menyimpan label juga, jadi pilihan tetap terbaca walau tidak ada di `options` hasil cari saat ini. Tanpa
 * `onSearch`, pencarian menyaring `options` di layar. Tidak ada pilihan = semua (`semua` = teks pemicunya).
 */
import { useState } from "react";
import { Check, ChevronDown, Loader2 } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";

export default function KNMultiSelect({ label, semua = "Semua", value = [], onChange, options = [], onSearch, onOpen,
  loading = false, emptyText = "Tidak ada yang cocok", testId, className = "" }) {
  const [buka, setBuka] = useState(false);
  const [cari, setCari] = useState("");
  const terpilih = new Set(value.map((v) => v.value));
  const teks = value.length === 0 ? semua : value.length === 1 ? value[0].label : `${value.length} dipilih`;
  const cocok = onSearch ? options : options.filter((o) => `${o.label} ${o.ket || ""}`.toLowerCase().includes(cari.trim().toLowerCase()));
  // Yang sudah dipilih selalu tampil di atas, juga bila tidak ada di hasil cari.
  const daftar = [...value, ...cocok.filter((o) => !terpilih.has(o.value))];
  const alih = (o) => onChange(terpilih.has(o.value) ? value.filter((v) => v.value !== o.value) : [...value, { value: o.value, label: o.label, ket: o.ket }]);
  const ketik = (t) => { setCari(t); onSearch?.(t); };
  const ubahBuka = (b) => { setBuka(b); if (b) onOpen?.(); else ketik(""); };
  return (
    <Popover open={buka} onOpenChange={ubahBuka}>
      <PopoverTrigger asChild>
        <button type="button" data-testid={testId} aria-label={`${label}: ${teks}`} aria-expanded={buka}
          className={`field flex w-full items-center gap-2 text-left ${value.length ? "" : "text-kn-text-2"} ${className}`.trim()}>
          <span className="min-w-0 flex-1 truncate">{teks}</span>
          <ChevronDown size={14} className="shrink-0 text-kn-text-2" aria-hidden="true" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" collisionPadding={12} className="w-[max(var(--radix-popover-trigger-width),min(22rem,calc(100vw-24px)))] p-0"
        data-testid={testId ? `${testId}-daftar` : undefined}>
        <Command shouldFilter={false}>
          <CommandInput value={cari} onValueChange={ketik} placeholder={`Cari ${label.toLowerCase()}`} aria-label={`Cari ${label.toLowerCase()}`} />
          <CommandList className="max-h-[min(18rem,50dvh)]">
            {daftar.length === 0 && (
              <p className="px-3 py-4 text-center text-fs-13 text-kn-text-2">
                {loading ? <Loader2 size={16} className="mx-auto animate-spin" aria-label="Memuat" /> : emptyText}
              </p>
            )}
            <CommandGroup>
              {daftar.map((o) => (
                <CommandItem key={o.value} value={o.value} onSelect={() => alih(o)} aria-checked={terpilih.has(o.value)}
                  className="min-h-9 gap-2 max-sm:min-h-11" data-testid={testId ? `${testId}-opsi-${o.value}` : undefined}>
                  <Check size={15} className={`shrink-0 text-kn-action ${terpilih.has(o.value) ? "" : "opacity-0"}`} aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{o.label}</span>
                  {o.ket && <span className="max-w-[40%] shrink-0 truncate text-fs-12 text-kn-text-2">{o.ket}</span>}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
        {value.length > 0 && (
          <div className="border-t border-kn-divider p-1.5">
            <button type="button" className="ghost-button w-full" data-testid={testId ? `${testId}-kosongkan` : undefined}
              onClick={() => onChange([])}>Hapus pilihan</button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}
