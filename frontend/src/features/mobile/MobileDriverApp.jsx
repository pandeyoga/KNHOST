import { useState } from "react";
import MobileShell from "./MobileShell";
import { susunTab } from "./mobileTabs";
import DriverTodayPanel from "../logistics/DriverTodayPanel";
import DeliveryDetailModal from "../logistics/DeliveryDetailModal";
import { bukaDokumenNotif, linkView } from "./notifText";
import PerjalananSopir, { DaftarPerjalanan, usePerjalananSaya } from "./sopir/PerjalananSopir";

/**
 * MobileDriverApp — aplikasi HP SOPIR (FIX-1, audit B1 UI-23 · keputusan K-B1-08: "Pengiriman saja").
 *
 * Dulu sopir mendapat aplikasi HP GUDANG (Masuk/Keluar/Sample/Pindai) yang seluruh tabnya memanggil endpoint ber-izin
 * `wms.view` → tiga tab menampilkan "Permission ditolak: wms.view" mentah. Izin sopir hanya `logistics` (lihat &
 * perbarui), jadi aplikasinya kini hanya berisi pekerjaannya: daftar pengiriman hari ini milik sopir (urutan rute bisa
 * disusun) → buka satu pengiriman untuk foto muat, posisi, tahapan, dan bukti terima (POD). Komponen sama dengan layar
 * desktop Pengiriman (`DriverTodayPanel` + `DeliveryDetailModal`), jadi isian HP = desktop.
 *
 * G4-A — perjalanan (satu truk, beberapa tujuan) tampil paling atas dengan layar HP-nya sendiri (`sopir/`): muatan per surat
 * jalan, foto muat, berangkat, tiba, serah terima, gagal kirim, dan jemput retur. Pengiriman satuan tetap di bawahnya.
 */
export default function MobileDriverApp(props) {
  const [openId, setOpenId] = useState(null);
  const [tick, setTick] = useState(0);
  const [jalan, setJalan] = useState("");          // perjalanan yang sedang dibuka
  const perjalanan = usePerjalananSaya(props.user);
  const openFull = (navId, view, opts) => { if (props.onOpenFull) props.onOpenFull(navId, view, opts); else props.onNavigate?.(navId, view); };
  const openNotif = (n) => {
    if (bukaDokumenNotif(n, { role: props.user?.role, onOpenDocument: props.onOpenDocument })) return true;
    const view = linkView(n);
    if (!view) return false;
    openFull(view, view);
    return true;
  };
  const tabs = susunTab(props.user, {
    delivery: { render: () => (jalan ? <div className="p-3"><PerjalananSopir id={jalan} user={props.user} onTutup={() => setJalan("")} onBerubah={() => perjalanan.muat.muat({ quiet: true })} /></div> : (
      <div className="p-3 space-y-3" data-testid="mobile-driver-deliveries">
        <DaftarPerjalanan muat={perjalanan.muat} jalan={perjalanan.jalan} onBuka={setJalan} />
        <DriverTodayPanel params={{}} onOpen={setOpenId} refreshKey={tick} tanpaPerjalanan sembunyiKosong={perjalanan.jalan.length > 0} />
      </div>
    )) },
  });
  return (
    <>
      <MobileShell {...props} tabs={tabs} onOpenFull={openFull} testId="mobile-driver-app" onOpenNotif={openNotif} />
      {openId && (
        // G1-fix (Z-I3) — `currentUser` diteruskan: bilah manifest menyaring Pratinjau/Unduh/Kirim WA/Tanda tangan menurut
        // izin (preset sopir tidak memegang `document.print`/`document_delivery.send` → tombol tidak tampil; dulu tampil
        // lalu 403). Isi manifest tetap bisa dilihat ("Lihat manifest armada", izin `logistics.view`).
        <DeliveryDetailModal id={openId} canManage={false} canUpdate canOpenOrder={false} currentUser={props.user}
          onClose={() => setOpenId(null)} onChanged={() => setTick((n) => n + 1)} />
      )}
    </>
  );
}
