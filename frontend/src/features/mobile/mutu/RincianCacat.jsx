/**
 * RincianCacat — jenis dan letak tiap cacat yang sudah dihitung. Semuanya boleh kosong: poin dan gradenya tidak menunggu ini.
 * Letak ditulis dalam yard seperti lembar inspeksi; bagian lembarnya (mis. yard 30 sampai 45) ditentukan server.
 */
import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty } from "../../../utils/formatters";
import { ChipSaring, Subhalaman } from "../bersama/bagian";
import { gabung, urai } from "./isiRoll";

const ada = (v) => v !== undefined && v !== null && v !== "";
/** Kode berikut artinya; arti yang belum diisi di Pengaturan tidak dikarang. */
const namaKode = (k) => [k.code, k.label].filter(Boolean).join(" · ");
const sebutan = (d, kode, jarak) => [d.code && namaKode(kode.find((k) => k.code === d.code) || d),
  ada(d.at_yard) ? `yard ${formatQty(d.at_yard)}` : ada(d.interval) && jarak ? `yard ${d.interval * jarak} sampai ${(d.interval + 1) * jarak}` : "", d.note].filter(Boolean).join(", ");

export default function RincianCacat({ cacat, meta, onUbah, onTutup }) {
  const [daftar, setDaftar] = useState(() => urai(cacat));     // urutannya tetap selama layar ini terbuka
  const [buka, setBuka] = useState(-1);
  const [letak, setLetak] = useState("");
  const kode = meta?.defect_codes || [];
  const jarak = Number(meta?.policy?.inspection_points?.interval_yard) || 0;
  const pilih = (i) => { setBuka(i === buka ? -1 : i); setLetak(ada(daftar[i].at_yard) ? String(daftar[i].at_yard).replace(".", ",") : ""); };
  const ubah = (i, p) => { const baru = daftar.map((d, k) => (k === i ? { ...d, ...p } : d)); setDaftar(baru); onUbah(gabung(baru)); };
  const tulisLetak = (i, v) => { setLetak(v); const n = parseDecimal(v); ubah(i, { at_yard: v === "" || Number.isNaN(n) ? undefined : n, interval: undefined }); };
  return (
    <Subhalaman judul="Jenis dan letak cacat" onTutup={onTutup} testId="hp-cacat">
      <p className="kn-hp-support">Boleh kosong. Cacat yang tidak dirinci tetap terhitung poinnya.</p>
      <div className="m-card px-3">
        {daftar.map((d, i) => {
          const Panah = buka === i ? ChevronDown : ChevronRight;
          return (
            <div key={i} className="border-b border-kn-divider last:border-b-0">
              <button type="button" className="m-press flex min-h-touch w-full items-center gap-3 py-2.5 text-left" aria-expanded={buka === i} onClick={() => pilih(i)} data-testid={`hp-cacat-baris-${i + 1}`}>
                <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">Cacat {i + 1}, {d.point_value} poin</span>
                  <span className="block kn-hp-support">{sebutan(d, kode, jarak) || "Belum dirinci"}</span></span>
                <Panah size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>
              {buka === i && (
                <div className="space-y-3 pb-3">
                  {kode.length > 0 && <div><p className="field-label">Jenis cacat</p>
                    <ChipSaring label="Jenis cacat" testId="hp-cacat-kode" nilai={d.code || ""} onPilih={(k) => ubah(i, { code: d.code === k ? undefined : k })} pilihan={kode.map((k) => ({ key: k.code, label: namaKode(k) }))} /></div>}
                  <label className="block"><span className="field-label">Letaknya di yard ke berapa</span>
                    <DecimalInput className="kn-input-touch" value={letak} onChange={(v) => tulisLetak(i, v)} suffix="yard" placeholder="Contoh: 32,5" data-testid="hp-cacat-letak" /></label>
                </div>)}
            </div>);
        })}
      </div>
    </Subhalaman>
  );
}
