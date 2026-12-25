/**
 * WarnaDiminta — warna yang diminta pelanggan, satu baris per warna (G6-A): pemilih warna, nama atau kode Pantone dalam satu
 * kotak, atau ambil dari Pustaka. Warna yang belum ada di Pustaka boleh; Pustakanya lahir saat labdip di-ACC.
 */
import { Pipette, Plus, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import PantoneFinder from "../../components/PantoneFinder";
import TitikWarna from "../../components/TitikWarna";
import { PANTONE_RE } from "../rnd/ColorTargetsEditor";

export const warnaKosong = () => ({ k: Math.random().toString(36).slice(2), color_id: "", teks: "", hex: "" });
const KODE = /\b(\d{2}-\d{4}\s?(?:TCX|TPX|TPG|TN)|\d{3,5}\s(?:CP|UP|C|U))\b/i;

/** "Navy 19-4052 tcx" → nama Navy + Pantone 19-4052 TCX; "Cool Gray 11 C" → Pantone; "Biru tua" → nama. */
export function pisahWarna(teks) {
  const t = (teks || "").trim();
  const kode = t.match(KODE);
  if (kode) return { name: t.replace(kode[0], " ").replace(/\s+/g, " ").replace(/^[\s,·-]+|[\s,·-]+$/g, ""), pantone_code: kode[0].toUpperCase() };
  return /\d/.test(t) && PANTONE_RE.test(t) ? { name: "", pantone_code: t.toUpperCase() } : { name: t, pantone_code: "" };
}

/** Kode Pantone yang akhirannya belum ditulis → akhiran yang mungkin (kain: TCX; kertas: TPG/TPX; nilon: TN; tinta: C/U). */
export function akhiranPantone(r) {
  const t = r?.color_id ? "" : (r?.teks || "").trim();
  if (!t || KODE.test(t)) return null;
  if (/(^|\s)\d{2}-\d{4}$/.test(t)) return ["TCX", "TPG", "TPX", "TN"];
  return /^(pantone\s+)?\d{3,5}$/i.test(t) ? ["C", "U"] : null;
}

/** Baris yang terisi → `color_targets` untuk server. */
export const susunWarna = (rows) => (rows || []).filter((r) => r.color_id || r.teks?.trim() || r.hex)
  .map((r) => (r.color_id ? { color_id: r.color_id } : { ...pisahWarna(r.teks), hex: r.hex || "" }));

/** Warna yang bisa dipakai pemasok sebagai acuan labdip (nama saja belum cukup). */
export const adaAcuanWarna = (rows) => susunWarna(rows).some((w) => w.color_id || w.hex || w.pantone_code);

/** Pelanggan diganti: warna milik pelanggan lain dilepas, sisanya tetap (selalu paling sedikit satu baris). */
export const lepasWarnaMilikLain = (rows, customerId) => {
  const sisa = (rows || []).filter((r) => !r.milik || r.milik === customerId);
  return sisa.length ? sisa : [warnaKosong()];
};

/** `value` selalu berisi paling sedikit satu baris (`[warnaKosong()]`); `satu` = barang labdip, satu warna saja; `customerId` = pemesannya. */
export default function WarnaDiminta({ value: rows, onChange, satu = false, customerId, testId = "od-item-color-1" }) {
  const ubah = (i, isi) => onChange(rows.map((r, j) => (j === i ? { ...r, ...isi } : r)));
  return (
    <div className="grid gap-2" data-testid={testId}>
      {rows.map((r, i) => {
        const id = i ? `${testId}-${i + 1}` : testId;
        const isi = Boolean(r.color_id || r.teks || r.hex);
        const akhiran = akhiranPantone(r);
        return (
          <div key={r.k || i} className="flex flex-wrap items-center gap-2">
            <label className="relative inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-kn-field-border max-sm:h-11 max-sm:w-11" title="Pilih warna">
              {r.hex ? <TitikWarna hex={r.hex} nama={r.teks} ukuran={24} /> : <Pipette size={16} className="text-kn-text-2" aria-hidden="true" />}
              {!r.color_id && (
                <input type="color" aria-label={`Pilih warna ${i + 1}`} data-testid={`${id}-hex`} defaultValue={r.hex || undefined}
                  className="absolute inset-0 h-full w-full cursor-pointer opacity-0" onChange={(e) => ubah(i, { hex: e.target.value.toUpperCase() })} />
              )}
            </label>
            {r.color_id
              ? <span className="min-w-0 flex-1 truncate text-fs-13 font-semibold text-kn-text" data-testid={`${id}-pustaka`}>{r.teks}</span>
              : <input className="field min-w-0 flex-1" aria-label={`Nama atau kode Pantone warna ${i + 1}`} data-testid={`${id}-teks`} value={r.teks}
                placeholder="Nama / Pantone" onChange={(e) => ubah(i, { teks: e.target.value })} />}
            {!isi && (
              <PantoneFinder compact allowCreate={false} customerId={customerId} label="Pustaka" triggerTestId={`${id}-dari-pustaka`}
                onSelect={(c) => ubah(i, { color_id: c.id, teks: `${c.code} · ${c.name}`, hex: c.hex || "", milik: c.exclusive_customer_id || "" })} />
            )}
            {isi && (
              <IconButton icon={X} label={`Hapus warna ${i + 1}`} testId={`${id}-hapus`}
                onClick={() => onChange(rows.length > 1 ? rows.filter((_, j) => j !== i) : [warnaKosong()])} />
            )}
            {akhiran && (
              <span className="flex w-full flex-wrap items-center gap-1.5 text-fs-12 text-kn-text-2" data-testid={`${id}-akhiran`}>
                Akhiran kode Pantone:
                {akhiran.map((a) => <Button key={a} kecil testId={`${id}-akhiran-${a}`} onClick={() => ubah(i, { teks: `${r.teks.trim()} ${a}` })}>{a}</Button>)}
              </span>
            )}
          </div>
        );
      })}
      {!satu && rows.length < 10 && susunWarna(rows).length === rows.length && (
        <Button jenis="teks" kecil icon={Plus} className="w-fit" testId={`${testId}-tambah`} onClick={() => onChange([...rows, warnaKosong()])}>Tambah warna</Button>
      )}
    </div>
  );
}
