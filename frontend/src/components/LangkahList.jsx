/**
 * LangkahList — kerangka layar LANGKAH (docs/gelombang-besar/KOMPONEN.md): urutan kerja bernomor, semua langkah terbaca sekaligus.
 *
 *   <LangkahList testId="closing-langkah" langkah={[
 *     { key: "periksa", judul: "Periksa", keadaan: "warning", ringkas: "12 beres, 2 perlu dilihat", aksi: <Button…/>, isi: <…/> },
 *   ]} />
 *
 * `keadaan`: "" (nomor) | "success" (centang) | "warning" | "danger" (tanda seru). Langkah kosong/false dilewati.
 */
import { AlertTriangle, Check } from "lucide-react";

export default function LangkahList({ langkah = [], testId }) {
  return (
    <ol className="kn-langkah" data-testid={testId}>
      {langkah.filter(Boolean).map((l, i) => {
        const Ikon = l.keadaan === "success" ? Check : l.keadaan ? AlertTriangle : null;
        return (
          <li key={l.key} data-testid={testId ? `${testId}-${l.key}` : undefined}>
            <span className="kn-langkah-no" data-tone={l.keadaan || undefined} aria-hidden="true">{Ikon ? <Ikon size={14} /> : i + 1}</span>
            <div className="min-w-0">
              <div className="kn-langkah-judul">
                <h3 className="font-bold"><span className="sr-only">Langkah {i + 1}: </span>{l.judul}</h3>
                {l.ringkas ? <span className="text-fs-13 text-kn-text-2">{l.ringkas}</span> : null}
                {l.aksi ? <div className="ml-auto flex flex-wrap items-center gap-2">{l.aksi}</div> : null}
              </div>
              {l.isi}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
