import { useEffect, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import { apiErrorText } from "../../utils/apiError";
import { cuttingLocations, setCuttingCaps } from "./sampleApi";

const CAPS = [["standard", "Standar"], ["hanger", "Hanger"], ["catalogue", "Katalog"]];

/** L06 LN-061 — kemampuan cutting per lokasi (aturan yang SAMA dipakai API pembuatan sample). */
export default function CuttingLocations({ canEdit }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const load = () => cuttingLocations().then(setRows).catch((e) => setError(apiErrorText(e, "Gagal memuat lokasi.")));
  useEffect(() => { load(); }, []);
  const toggle = async (w, cap) => {
    const caps = w.cutting_caps.includes(cap) ? w.cutting_caps.filter((c) => c !== cap) : [...w.cutting_caps, cap];
    try { await setCuttingCaps(w.id, caps); await load(); } catch (e) { setError(apiErrorText(e, "Gagal menyimpan.")); }
  };
  return (
    <Kotak testId="cutting-locations" kelasIsi="space-y-2">
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="cutting-locations-error" />
      <p className="text-fs-12 text-kn-text-2">Centang jenis sample yang boleh dipotong di tiap lokasi. Lokasi yang hanya boleh standar tidak otomatis boleh katalog.</p>
      <ResponsiveTable testId="cutting-locations-tabel" what="lokasi" rows={rows} rowTestId={(w) => `cutting-loc-${w.id}`} cardFields={CAPS.length}
        columns={[
          // UAT 24 Okt — G2-32: keterangan mengikuti centang (dulu "belum diatur" di samping kotak yang semuanya tercentang;
          // lokasi tanpa aturan memang bawaannya boleh semua jenis).
          { key: "name", header: "Lokasi", mobile: "title", render: (w) => (
            <>
              <span className="font-semibold">{w.name}</span>
              <span className="block text-fs-12 font-normal text-kn-text-2" data-testid={`cutting-loc-note-${w.id}`}>
                {!w.configured ? "Bawaan: semua jenis boleh (belum pernah diubah)"
                  : w.cutting_caps.length === 0 ? "Tidak menerima potong sample"
                    : `${w.cutting_caps.length} dari ${CAPS.length} jenis diizinkan`}
              </span>
            </>) },
          ...CAPS.map(([k, label]) => ({ key: k, header: label, align: "center", render: (w) => (
            <input type="checkbox" data-testid={`cutting-cap-${w.id}-${k}`} aria-label={`${label} di ${w.name}`} checked={w.cutting_caps.includes(k)} disabled={!canEdit}
              onChange={() => toggle(w, k)} className="h-4 w-4 accent-kn-action max-sm:h-6 max-sm:w-6" />) })),
        ]} />
    </Kotak>
  );
}
