/**
 * Lokasi Rak selama bilah atas menampilkan beberapa gudang: daftar gudangnya beserta isi raknya. Menekan satu gudang sama dengan memilihnya di bilah atas,
 * jadi pilihan gudang tetap satu tempat.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "../../../hooks/usePagedRows";
import axios, { API } from "../../../services/apiClient";
import { formatQty } from "../../../utils/formatters";

const roll = (n) => `${formatQty(n)} roll`;

export default function DaftarGudangRak({ gudangIds, onPilih, segar }) {
  const [semua, setSemua] = useState(null);
  const [galat, setGalat] = useState(null);
  const [cari, setCari] = useState("");
  const muat = useCallback(() => {
    setGalat(null);
    return axios.get(`${API}/warehouses/isi-rak`).then((r) => setSemua(r.data.items || [])).catch(setGalat);
  }, []);
  useEffect(() => { muat(); }, [muat, segar]);
  const rows = useMemo(() => (semua || []).filter((g) => (!gudangIds || gudangIds.includes(g.id)) && (!cari.trim() || `${g.nama} ${g.kota}`.toLowerCase().includes(cari.trim().toLowerCase()))), [semua, gudangIds, cari]);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "lp-gudang-pager", label: "gudang" });
  const banyak = (semua || []).length > 9;
  return (
    <div className="space-y-2" data-testid="lp-pilih-gudang">
      <ListToolbar testId="lp-gudang-bilah" judul="Pilih gudang" count={semua ? `${formatQty(rows.length)} gudang` : ""}>
        {banyak && <SearchInput value={cari} onChange={setCari} placeholder="Cari gudang atau kota" testId="lp-gudang-cari" />}
      </ListToolbar>
      <ResponsiveTable testId="lp-gudang" rows={pageRows} rowTestId={(g) => `lp-gudang-${g.id}`} what="gudang" loading={!semua && !galat} error={galat} onRetry={muat} kolomPemilik={false} aksiKosong={false}
        filtered={Boolean(cari)} onReset={() => setCari("")} empty="Belum ada gudang yang bisa dibuka. Minta admin mengatur lokasi tugas Anda." onRowClick={(g) => onPilih(g.id)} footer={pager}
        actionsHeader="" actions={() => <ChevronRight size={16} className="text-kn-text-2" aria-hidden="true" />}
        columns={[
          { key: "nama", header: "Gudang", mobile: "title", render: (g) => <b>{g.nama}</b> },
          { key: "kota", header: "Kota", mobile: "subtitle", priority: 2 },
          { key: "belum", header: "Belum punya rak", align: "right", render: (g) => { const n = g.roll_belum_dirak - (g.roll_tak_terdaftar || 0); return <span className={n ? "font-semibold text-kn-warning-text" : ""}>{roll(n)}</span>; } },
          { key: "terisi", header: "Rak terisi", align: "right", render: (g) => (g.rak_total ? `${formatQty(g.rak_terisi)} dari ${formatQty(g.rak_total)}` : <StatusBadge tone="neutral">Rak belum dibuat</StatusBadge>) },
          { key: "isi", header: "Isi gudang", align: "right", mobile: "amount", render: (g) => roll(g.roll_total) },
        ]} />
    </div>
  );
}
