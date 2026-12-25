import { useEffect, useRef } from "react";
import Button from "./Button";
import { formatDecimal, isMasked } from "../utils/formatters";

/** Nilai terbaru dalam satu baris; bentuk yang tidak bisa diringkas tidak ditulis (terlihat sesudah "Pakai nilai terbaru"). */
function ringkas(v) {
  if (isMasked(v)) return "tidak tampil untuk akun Anda";
  if (v === null || v === undefined || v === "") return "kosong";
  if (typeof v === "number") return formatDecimal(v);
  if (typeof v === "string") return v;
  if (typeof v === "object" && !Array.isArray(v)) return Object.values(v).filter((x) => typeof x === "string" && x && !isMasked(x)).join(" · ");
  return "";
}

/**
 * BentrokIsian (P1-C) — "isian ini sudah diubah orang lain sejak layar dibuka": apa nilainya sekarang, dan dua pilihannya.
 * Tampil di kaki `FormModal` lewat prop `usang` (hasil `useSimpanUsang`); formulir lain menaruhnya sendiri di atas tombol simpannya.
 */
export default function BentrokIsian({ usang, testId = "bentrok" }) {
  const b = usang?.bentrok;
  const ref = useRef(null);
  useEffect(() => { if (b) ref.current?.scrollIntoView?.({ block: "nearest" }); }, [b]);
  if (!b) return null;
  const nilai = (b.isian || []).map((x) => [x.field, x.label, ringkas(b.terkini?.[x.field])]).filter(([, , v]) => v);
  return (
    <div ref={ref} className="mb-3 flex flex-wrap items-start gap-3 rounded-md bg-kn-warning-soft p-3 text-fs-13 text-kn-warning-text" role="alert" data-testid={`${testId}-isian`}>
      <div className="min-w-0 flex-1 basis-60">
        <p>{b.message}</p>
        {b.digabung && <p className="mt-1 font-normal">Isian yang tidak Anda ubah sudah memakai nilai terbaru.</p>}
        {nilai.length > 0 && (
          <ul className="mt-1 font-normal">
            {nilai.map(([f, l, v]) => <li key={f} className="break-words" data-testid={`${testId}-terkini-${f}`}>{l} sekarang: <b>{v}</b></li>)}
          </ul>
        )}
      </div>
      {/* Tanpa isian yang sama-sama diubah (formulir berversi yang sudah digabung) tidak ada yang perlu dipilih. */}
      {(b.isian || []).length > 0 && <div className="flex flex-wrap gap-2">
        <Button testId={`${testId}-terbaru`} onClick={usang.pakaiTerbaru}>Pakai nilai terbaru</Button>
        <Button testId={`${testId}-tetap`} onClick={usang.tetapSaya}>Tetap isian saya</Button>
      </div>}
    </div>
  );
}
