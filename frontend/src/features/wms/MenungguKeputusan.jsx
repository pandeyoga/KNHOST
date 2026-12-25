/**
 * MenungguKeputusan — satu baris di atas Operasi Gudang: berapa pindah gudang, opname, dan barang ditahan yang menunggu
 * keputusan. Dulu tiga kotak penuh yang mendorong stok ke bawah layar; daftarnya dan tombol setuju ada di Persetujuan dan
 * di rincian dokumennya. Angkanya dari `/api/home/warehouse` (sama dengan meja gudang), jadi tidak dihitung ulang di sini.
 * Gagal dibaca = dikatakan, bukan dianggap nol. Tidak berhak (403) atau kosong = tidak tampil.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";

const NAMA = { wms_escalation: "barang tidak sesuai", transfer: "pindah gudang", cycle_count: "opname", inspection_hold: "barang ditahan" };

export default function MenungguKeputusan({ entityId = "all", onBuka, versi = 0 }) {
  const [papan, setPapan] = useState([]);
  const [gagal, setGagal] = useState(false);
  const muat = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API}/home/warehouse`, { params: entityId && entityId !== "all" ? { entity_id: entityId } : {} });
      setPapan((data?.waiting_boards || []).filter((b) => NAMA[b.key] && Number(b.count) > 0));
      setGagal(false);
    } catch (e) { setPapan([]); setGagal(e?.response?.status !== 403); }
  }, [entityId]);
  useEffect(() => { muat(); }, [muat, versi]);

  if (gagal) return <ErrorNotice message="Daftar yang menunggu keputusan gagal dimuat." onRetry={muat} testId="wms-home-boards-galat" />;
  if (!papan.length) return null;
  return (
    <div className="mb-2 flex flex-wrap items-center gap-x-1 text-fs-13" data-testid="wms-home-boards">
      <span className="text-kn-text-2">Menunggu keputusan:</span>
      {papan.map((b) => (
        <Button key={b.key} jenis="teks" kecil testId={`wms-home-board-${b.key}`} onClick={() => onBuka(b.key)}>{b.count} {NAMA[b.key]}</Button>
      ))}
    </div>
  );
}
