/**
 * TreeCell + useTreeRows — daftar BERTINGKAT yang bisa dilipat di dalam `ResponsiveTable` (docs/gelombang-besar/KOMPONEN.md §2):
 * bagan akun, struktur organisasi, dan sejenisnya. Tabelnya tetap satu baris teks per baris.
 *
 *   const pohon = useTreeRows(akun, { idOf: (a) => a.code, parentOf: (a) => a.parent_code });
 *   <Button jenis="teks" onClick={pohon.gantiSemua}>{pohon.adaTerlipat ? "Buka semua" : "Lipat semua"}</Button>
 *   <ResponsiveTable rows={pohon.rows} columns={[{ key: "code", header: "Kode",
 *     render: (a) => <TreeCell pohon={pohon} row={a} testId={`coa-lipat-${a.code}`}>{a.code}</TreeCell> }]} />
 *
 * Induk yang tidak ada di daftar (tersaring) → barisnya naik ke induk terdekat yang tampil, atau jadi baris paling atas.
 * Bawaan: semua terbuka; yang dilipat pengguna diingat selama layar terbuka.
 */
import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";

export function useTreeRows(rows, { idOf, parentOf, all = rows } = {}) {
  const [lipat, setLipat] = useState(() => new Set());
  const susun = useMemo(() => {
    const semua = new Map((all || []).map((r) => [idOf(r), r]));
    const tampil = new Set((rows || []).map(idOf));
    const anak = new Map();
    const indukTampil = (r) => {
      const lewat = new Set();
      let p = parentOf(r);
      while (p && !lewat.has(p)) {
        if (tampil.has(p)) return p;
        lewat.add(p);
        p = semua.has(p) ? parentOf(semua.get(p)) : "";
      }
      return "";
    };
    (rows || []).forEach((r) => {
      const p = indukTampil(r);
      const kunci = p === idOf(r) ? "" : p;
      if (!anak.has(kunci)) anak.set(kunci, []);
      anak.get(kunci).push(r);
    });
    return anak;
  }, [rows, all]); // eslint-disable-line react-hooks/exhaustive-deps
  const hasil = [];
  const info = new Map();
  const jalan = (induk, tingkat) => (susun.get(induk) || []).forEach((r) => {
    const id = idOf(r);
    const jumlah = (susun.get(id) || []).length;
    info.set(id, { tingkat, jumlah, terlipat: lipat.has(id) });
    hasil.push(r);
    if (jumlah && !lipat.has(id)) jalan(id, tingkat + 1);
  });
  jalan("", 0);
  const adaTerlipat = lipat.size > 0;
  return {
    rows: hasil,
    infoOf: (r) => info.get(idOf(r)) || { tingkat: 0, jumlah: 0, terlipat: false },
    ganti: (r) => setLipat((s) => { const n = new Set(s); const id = idOf(r); if (n.has(id)) n.delete(id); else n.add(id); return n; }),
    adaTerlipat,
    adaInduk: [...susun.keys()].some(Boolean),
    gantiSemua: () => setLipat(adaTerlipat ? new Set() : new Set([...susun.keys()].filter(Boolean))),
  };
}

export default function TreeCell({ pohon, row, children, testId, label = "baris ini" }) {
  const { tingkat, jumlah, terlipat } = pohon.infoOf(row);
  const Ikon = terlipat ? ChevronRight : ChevronDown;
  return (
    <span className="inline-flex max-w-full items-center align-middle" style={{ paddingLeft: tingkat * 18 }}>
      {jumlah > 0 ? (
        <button type="button" className="kn-tree-toggle" data-testid={testId} aria-expanded={!terlipat}
          aria-label={`${terlipat ? "Buka" : "Lipat"} ${label}`} title={`${terlipat ? "Buka" : "Lipat"} (${jumlah})`}
          onClick={(e) => { e.stopPropagation(); pohon.ganti(row); }}><Ikon size={14} aria-hidden="true" /></button>
      ) : <span className="kn-tree-toggle" aria-hidden="true" />}
      <span className="min-w-0 truncate">{children}</span>
    </span>
  );
}
