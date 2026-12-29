/**
 * SerahAmbil (G4-A) — pesanan yang diambil sendiri diserahkan langsung dari papan: surat jalan terbit, pengambilannya
 * disiapkan, lalu serah terima dengan kode. Terhenti di tengah → dibuka lagi dan meneruskan langkah yang belum.
 */
import { useCallback, useEffect, useState } from "react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import LoadingLine from "../../../components/LoadingLine";
import StatusBadge from "../../../components/StatusBadge";
import { RingkasKiriman } from "../../orders/kiriman/KirimanPesanan";
import { canCurrent } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import PickupHandoverPanel from "../PickupHandoverPanel";
import { createDelivery, getDelivery } from "../logisticsApi";
import { lihatMuat, idRollNaik } from "../../wms/muat/muatTruk";
import { cekSiap, satuRencana, terbitkanKiriman } from "./rencanaApi";
import { KesiapanKiriman } from "./DaftarAmbil";

export default function SerahAmbil({ baris, canManage = false, canUpdate = false, onClose, onChanged }) {
  const [r, setR] = useState(null);
  const [kirim, setKirim] = useState([]);
  const [cek, setCek] = useState([]);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const muat = useCallback(async () => {
    try {
      const d = await satuRencana(baris);
      setKirim(await Promise.all([...new Set((d.surat_jalan || []).map((s) => s.logistics_id).filter(Boolean))].map(getDelivery)));
      setCek(d.keadaan === "selesai" ? [] : (await cekSiap([d]).catch(() => ({ rows: [] }))).rows);
      setR(d); setGalat("");
      return d;
    } catch (e) { setGalat(apiErrorText(e, "Kiriman ini belum bisa dimuat.")); return null; }
  }, [baris]);
  useEffect(() => { muat(); }, [muat]);
  const tanpaPengiriman = (r?.surat_jalan || []).filter((s) => !s.logistics_id);
  const siap = canCurrent("wms", "update") ? cek.filter((x) => x.ready) : [];      // menerbitkan surat jalan = kerja gudang
  const siapkan = async () => {
    setSibuk(true); setGalat("");
    try {
      for (const g of siap) await terbitkanKiriman(r, g.warehouse_id, idRollNaik(await lihatMuat(r.order_id, { warehouse_id: g.warehouse_id, rencana_id: r.rencana_id })));
      const d = siap.length ? await satuRencana(baris) : r;
      const sj = (d.surat_jalan || []).filter((s) => !s.logistics_id).flatMap((s) => s.shipment_ids);
      if (sj.length) await createDelivery({ mode: "self_pickup", shipment_ids: sj });
      notifySuccess("Barang siap diserahkan.");
    } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); setSibuk(false); await muat(); return; }
    await muat(); onChanged?.(); setSibuk(false);
  };
  const perluSiapkan = siap.length > 0 || tanpaPengiriman.length > 0;
  return (
    <DetailPopup open onClose={onClose} title={`Serahkan ${baris.order_number}`} subtitle={baris.customer_name} testId="serah-ambil"
      badges={r && <StatusBadge domain="kiriman" status={r.keadaan} />}
      footer={r && canManage && perluSiapkan ? <Button jenis="utama" sibuk={sibuk} onClick={siapkan} testId="serah-ambil-siapkan">Buat surat jalan dan siapkan</Button> : null}>
      {galat && <ErrorNotice message={galat} onRetry={r ? undefined : muat} testId="serah-ambil-galat" />}
      {!r && !galat && <LoadingLine />}
      {r && (
        <div className="grid grid-cols-1 gap-4">
          <RingkasKiriman r={r} testId="serah-ambil-ringkas" />
          {cek.length > 0 && <KesiapanKiriman rows={cek} testId="serah-ambil-siap" />}
          {kirim.map((d) => <PickupHandoverPanel key={d.id} d={d} canUpdate={canUpdate} canManage={canManage}
            onDone={async (pesan) => { notifySuccess(pesan); await muat(); onChanged?.(); }} />)}
        </div>)}
    </DetailPopup>
  );
}
