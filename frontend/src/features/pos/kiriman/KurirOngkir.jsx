/**
 * KurirOngkir (G4-A) — kurir yang diminta dan siapa yang menanggung ongkirnya. Keduanya permintaan: yang final ditetapkan
 * logistik. Dipakai checkout, pecah kiriman, dan penetapan logistik.
 */
import { useEffect, useState } from "react";
import KNSelect from "../../../components/KNSelect";
import axios, { API } from "../../../services/apiClient";
import { KURIR, KURIR_KOSONG, LANGSUNG, ONGKIR_KOSONG, PENANGGUNG } from "../../../utils/rencanaKirim";

/** Ekspedisi yang masih dipakai. Gagal dimuat → daftar kosong ber-`gagal`, supaya tidak terbaca "belum ada ekspedisi". */
export function useEkspedisi(aktif = true) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    axios.get(`${API}/logistics/ekspedisi`, { params: { aktif: true, page_size: 200 } })
      .then((r) => { if (hidup) setRows(r.data?.items || []); }).catch(() => { if (hidup) setRows(Object.assign([], { gagal: true })); });
    return () => { hidup = false; };
  }, [aktif]);
  return rows;
}

export const GAGAL_EKSPEDISI = "Daftar ekspedisi belum bisa dimuat. Muat ulang halamannya.";

/** Layanan satu ekspedisi beserta perkiraan sampainya. */
export const pilihanLayanan = (e) => (e?.layanan || []).map((l) => ({ value: l.nama, label: [l.nama, l.perkiraan_hari].filter(Boolean).join(", ") }));

/** Siapa yang menanggung ongkir, dengan akibatnya. Yang tidak berlaku untuk kurir ini tidak ditawarkan. */
function PilihPenanggung({ nilai, onChange, lewatEkspedisi, disabled, testId }) {
  return (
    <fieldset className="min-w-0 sm:col-span-2" data-testid={testId} disabled={disabled}>
      <legend className="field-label">Siapa yang menanggung ongkir</legend>
      <div className="mt-1 grid grid-cols-1 gap-2 md:grid-cols-3">
        {PENANGGUNG.filter((x) => x.value !== LANGSUNG || lewatEkspedisi).map((x) => {
          const pilih = nilai === x.value;
          return (
            <label key={x.value} className={`flex min-h-11 cursor-pointer items-start gap-2 rounded-md border px-3 py-2.5 ${pilih ? "border-kn-action bg-kn-action-soft" : "border-kn-field-border bg-white"}`}>
              <input type="radio" name={testId} className="mt-0.5" value={x.value} checked={pilih} onChange={() => onChange(x.value)} data-testid={`${testId}-${x.value}`} />
              <span className="min-w-0 text-fs-13 text-kn-text"><b className="font-semibold">{x.label}</b><span className="block text-fs-12 text-kn-text-2">{x.ket}</span></span>
            </label>);
        })}
      </div>
    </fieldset>
  );
}

export default function KurirOngkir({ kurir, ongkir, onKurir, onOngkir, ekspedisi = [], disabled = false, testId = "kurir" }) {
  const k = { ...KURIR_KOSONG, ...kurir };
  const pilih = ekspedisi.find((e) => e.id === k.ekspedisi_id);
  const gantiJenis = (v) => {
    onKurir({ ...KURIR_KOSONG, jenis: v });
    if (v !== "ekspedisi" && ongkir?.ditanggung === LANGSUNG) onOngkir?.({ ...ONGKIR_KOSONG, ...ongkir, ditanggung: "kn" });      // tidak ada lagi kurir yang dibayar pelanggan
  };
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" data-testid={testId}>
      <label className={`block ${k.jenis === "ekspedisi" ? "sm:col-span-2" : ""}`}>
        <span className="field-label">Kurir</span>
        <KNSelect className="field" data-testid={`${testId}-jenis`} disabled={disabled} value={k.jenis} options={KURIR} onValueChange={gantiJenis} />
      </label>
      {k.jenis === "ekspedisi" && (
        <label className="block">
          <span className="field-label">Nama ekspedisi *</span>
          <KNSelect className="field" data-testid={`${testId}-ekspedisi`} disabled={disabled} value={k.ekspedisi_id} placeholder="Pilih ekspedisi"
            emptyText={ekspedisi.gagal ? GAGAL_EKSPEDISI : "Belum ada ekspedisi. Pilih Ditentukan logistik."} unknownLabel={() => k.ekspedisi_nama || "Ekspedisi lama"} options={ekspedisi.map((e) => ({ value: e.id, label: e.nama }))}
            onValueChange={(v) => onKurir({ ...KURIR_KOSONG, jenis: "ekspedisi", ekspedisi_id: v })} />
        </label>)}
      {k.jenis === "ekspedisi" && (pilih?.layanan || []).length > 0 && (
        <label className="block">
          <span className="field-label">Layanan *</span>
          <KNSelect className="field" data-testid={`${testId}-layanan`} disabled={disabled} value={k.layanan} placeholder="Pilih layanan" options={pilihanLayanan(pilih)}
            onValueChange={(v) => onKurir({ ...k, layanan: v })} />
        </label>)}
      {onOngkir && <PilihPenanggung nilai={ongkir?.ditanggung || "kn"} lewatEkspedisi={k.jenis === "ekspedisi"} disabled={disabled} testId={`${testId}-ongkir`}
        onChange={(v) => onOngkir({ ...ONGKIR_KOSONG, ...ongkir, ditanggung: v })} />}
    </div>
  );
}
