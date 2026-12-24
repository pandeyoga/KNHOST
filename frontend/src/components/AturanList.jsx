/**
 * AturanList + AturanBaris — kerangka layar PENGATURAN (docs/gelombang-besar/KOMPONEN.md): satu baris per aturan, diubah di tempat.
 *
 *   <AturanList testId="scheme-aturan">
 *     <AturanBaris judul="Sumber insentif" help="…" nilai="Komisi otomatis" asal="Nilai PT ini" testId="scheme-source-card">
 *       isian + tombol Simpan
 *     </AturanBaris>
 *   </AturanList>
 *
 * Baris = nama (?) · nilai sekarang (tebal) · asal · "Ubah"/"Tutup". `children` = isian yang terbuka di bawah barisnya; tetap
 * terpasang selama tertutup (isian yang belum disimpan tidak hilang), kecuali `malas` (baru dipasang saat pertama dibuka).
 * `aksi` = tombol sendiri sebagai pengganti "Ubah". `buka` + `onBuka(bool)` = dikendalikan layar (mis. tautan dalam).
 */
import { useEffect, useState } from "react";
import HelpTip from "./HelpTip";

export function AturanBaris({ judul, help, nilai, asal, ubah = "Ubah", aksi, buka, onBuka, malas = false, testId, children }) {
  const [sendiri, setSendiri] = useState(false);
  const terbuka = buka ?? sendiri;
  const [pernah, setPernah] = useState(terbuka);
  useEffect(() => { if (terbuka) setPernah(true); }, [terbuka]);
  const ganti = () => (onBuka ? onBuka(!terbuka) : setSendiri(!terbuka));
  return (
    <section className={`kn-aturan-butir${terbuka ? " is-buka" : ""}`} data-testid={testId}>
      <div className="kn-aturan-baris">
        <span className="kn-aturan-nama">{judul}{help ? <HelpTip text={help} label={typeof judul === "string" ? judul : "Penjelasan"} testId={testId ? `${testId}-help` : undefined} /> : null}</span>
        <span className="kn-aturan-nilai" data-testid={testId ? `${testId}-nilai` : undefined}>{nilai}</span>
        {asal ? <span className="kn-aturan-asal">{asal}</span> : null}
        {aksi || (children ? (
          <button type="button" className="link-button kn-aturan-ubah" aria-expanded={terbuka} data-testid={testId ? `${testId}-toggle` : undefined}
            aria-label={`${terbuka ? "Tutup" : ubah} ${typeof judul === "string" ? judul : ""}`.trim()} onClick={ganti}>{terbuka ? "Tutup" : ubah}</button>
        ) : null)}
      </div>
      {children && (!malas || pernah) ? <div className="kn-aturan-isi" hidden={!terbuka}>{children}</div> : null}
    </section>
  );
}

export default function AturanList({ judul, keterangan, testId, children }) {
  return (
    <div className="mb-4" data-testid={testId}>
      {judul ? <h2 className="kn-aturan-judul">{judul}</h2> : null}
      {keterangan ? <p className="mb-2 text-fs-13 text-kn-text-2">{keterangan}</p> : null}
      <div className="kn-aturan">{children}</div>
    </div>
  );
}
