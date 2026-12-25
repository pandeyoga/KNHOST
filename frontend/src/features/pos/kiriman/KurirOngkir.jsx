/**
 * KurirOngkir (G4-A) — kurir yang diminta dan siapa yang menanggung ongkirnya. Keduanya permintaan: yang final ditetapkan
 * logistik. Dipakai checkout, pecah kiriman, dan penetapan logistik.
 */
import { useEffect, useState } from "react";
import KNSelect from "../../../components/KNSelect";
import axios, { API } from "../../../services/apiClient";
import { KURIR, KURIR_KOSONG, ONGKIR_KOSONG, PENANGGUNG } from "../../../utils/rencanaKirim";

/** Ekspedisi yang masih dipakai. Gagal dimuat → daftar kosong; "Ekspedisi" tetap bisa dipilih tanpa nama. */
export function useEkspedisi(aktif = true) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    axios.get(`${API}/logistics/ekspedisi`, { params: { aktif: true, page_size: 200 } })
      .then((r) => { if (hidup) setRows(r.data?.items || []); }).catch(() => { if (hidup) setRows([]); });
    return () => { hidup = false; };
  }, [aktif]);
  return rows;
}

export default function KurirOngkir({ kurir, ongkir, onKurir, onOngkir, ekspedisi = [], disabled = false, testId = "kurir" }) {
  const k = { ...KURIR_KOSONG, ...kurir };
  const pilih = ekspedisi.find((e) => e.id === k.ekspedisi_id);
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" data-testid={testId}>
      <label className="block">
        <span className="field-label">Kurir</span>
        <KNSelect className="field" data-testid={`${testId}-jenis`} disabled={disabled} value={k.jenis} options={KURIR}
          onValueChange={(v) => onKurir({ ...KURIR_KOSONG, jenis: v })} />
      </label>
      {onOngkir && (
        <label className="block">
          <span className="field-label">Ongkos kirim</span>
          <KNSelect className="field" data-testid={`${testId}-ongkir`} disabled={disabled} options={PENANGGUNG}
            value={ongkir?.ditanggung || "kn"} onValueChange={(v) => onOngkir({ ...ONGKIR_KOSONG, ...ongkir, ditanggung: v })} />
        </label>)}
      {k.jenis === "ekspedisi" && (
        <label className="block">
          <span className="field-label">Nama ekspedisi</span>
          <KNSelect className="field" data-testid={`${testId}-ekspedisi`} disabled={disabled} value={k.ekspedisi_id}
            options={[{ value: "", label: "Ditentukan logistik" }, ...ekspedisi.map((e) => ({ value: e.id, label: e.nama }))]}
            onValueChange={(v) => onKurir({ ...KURIR_KOSONG, jenis: "ekspedisi", ekspedisi_id: v })} />
        </label>)}
      {k.jenis === "ekspedisi" && (pilih?.layanan || []).length > 0 && (
        <label className="block">
          <span className="field-label">Layanan</span>
          <KNSelect className="field" data-testid={`${testId}-layanan`} disabled={disabled} value={k.layanan}
            options={[{ value: "", label: "Bebas" }, ...pilih.layanan.map((l) => ({ value: l.nama, label: [l.nama, l.perkiraan_hari].filter(Boolean).join(", ") }))]}
            onValueChange={(v) => onKurir({ ...k, layanan: v })} />
        </label>)}
    </div>
  );
}
