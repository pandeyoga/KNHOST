/**
 * PintuUangMasukHp (G7-L4) — dua pekerjaan di atas tab "Uang masuk" di HP: cocokkan pembayaran masuk (laporan bayar sales
 * dengan foto buktinya, mutasi bank) dan terima setoran sales. Di komputer keduanya punya tempat sendiri, jadi tidak
 * digambar. Baris tanpa isi atau tanpa izin tidak tampil; gagal memuat = tidak tampil (daftar tagihan tetap jalan).
 */
import { useEffect, useState } from "react";
import { HandCoins, Wallet } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useIsMobile from "../../hooks/useIsMobile";
import { formatCurrency, sumMoney } from "../../utils/formatters";
import { financeDesk } from "../sales_admin/workDeskApi";
import { BarisHp, ketSetoran } from "./KeuanganHariIni";

const ANTREAN = ["lapor_bayar", "mutasi_berkode"];
const DARI = { preset: { from: { view: "collection-worklist" } } };

export default function PintuUangMasukHp({ perms = {}, selectedEntity }) {
  const hp = useIsMobile(640);
  const { go, canOpen } = useAppNav();
  const [masuk, setMasuk] = useState([]);
  const [setoran, setSetoran] = useState(null);
  const lihatMeja = hp && canOpen("finance-desk");
  const lihatSetoran = hp && can(perms, "cash_holding", "view") && canOpen("cash-holdings");
  useEffect(() => {
    let batal = false;
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    if (lihatMeja) {
      financeDesk(params).then((d) => !batal && setMasuk((d?.queues || []).filter((x) => ANTREAN.includes(x.id) && x.count > 0))).catch(() => {});
    }
    if (lihatSetoran) {
      axios.get(`${API}/cash-deposits`, { params: { ...params, status: "diajukan", page: 1, page_size: 50 } })
        .then((r) => !batal && setSetoran(r.data)).catch(() => {});
    }
    return () => { batal = true; };
  }, [lihatMeja, lihatSetoran, selectedEntity]);
  const jumlah = masuk.reduce((n, x) => n + (Number(x.count) || 0), 0);
  if (!hp || (!jumlah && !(setoran?.total > 0))) return null;
  return (
    <div className="section-card mb-3 px-4" data-testid="uang-masuk-hp">
      {jumlah > 0 && (
        <BarisHp icon={Wallet} judul="Cocokkan pembayaran masuk" ket={`${jumlah} laporan bayar dan mutasi bank`}
          nilai={formatCurrency(sumMoney(masuk.map((x) => x.total_value)))} testId="uang-masuk-hp-cocokkan" onClick={() => go("finance-desk", DARI)} />
      )}
      {setoran?.total > 0 && (
        <BarisHp icon={HandCoins} judul="Terima setoran sales" ket={ketSetoran(setoran)} nilai={formatCurrency(setoran.amount_total)}
          testId="uang-masuk-hp-setoran" onClick={() => go("cash-holdings", DARI)} />
      )}
    </div>
  );
}
