/**
 * MobileWarehouseApp — aplikasi HP gudang. Semua pekerjaan gudang selesai di sini tanpa membuka layar komputer.
 *
 *  · Tab bawah dari izin (`mobileTabs`): Masuk · Keluar · Pindai · Stok; Admin Gudang mendapat Meja di depan.
 *  · Layar lain (`layarHp.js`: Tugas, Absen, Rak, Transfer, Opname, Retur, …) dibuka dari Lainnya, dari kartu roll, dari meja,
 *    atau dari notifikasi, dan digambar di kerangka yang sama (`tersembunyi` = tidak ada di bilah).
 *  · Pindah layar sambil membawa barangnya: `buka(idLayar, muatan)`; layarnya mengambil `muatan` lalu memanggil
 *    `selesaiMuatan()`. Isi `muatan`: `{ roll, rolls, ref: { id }, tindakan, kode, cari, bagian, foto, shipment_id, dari }`.
 *  · Menambah layar = satu berkas di `gudang/` + satu baris di `LAYAR` + satu baris di `layarHp.js`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { can } from "../../config/roles";
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import { formatQty } from "../../utils/formatters";
import MoreSection from "../sales/mobile/MoreSection";
import MobileAccountMenu from "./MobileAccountMenu";
import MobileShell from "./MobileShell";
import Absen from "./gudang/Absen";
import Bs from "./gudang/Bs";
import Keluar from "./gudang/Keluar";
import Kendaraan from "./gudang/Kendaraan";
import KirimanRetur from "./gudang/KirimanRetur";
import Masuk from "./gudang/Masuk";
import MejaGudang from "./gudang/MejaGudang";
import Opname from "./gudang/Opname";
import Pengiriman from "./gudang/Pengiriman";
import Perbaikan from "./gudang/Perbaikan";
import Pindai from "./gudang/Pindai";
import Rak from "./gudang/Rak";
import Stok from "./gudang/Stok";
import SuratJalan from "./gudang/SuratJalan";
import TerimaRetur from "./gudang/TerimaRetur";
import Transfer from "./gudang/Transfer";
import Tugas from "./gudang/Tugas";
import { Judul, useMuat } from "./gudang/bagian";
import { LAYAR_HP, layarHpMilik, layarHpUntuk } from "./layarHp";
import { susunTab } from "./mobileTabs";
import { bukaDokumenNotif, linkView } from "./notifText";

const LAYAR = {
  "meja-gudang": MejaGudang, inbound: Masuk, outbound: Keluar, scan: Pindai, stok: Stok, tugas: Tugas, absen: Absen, "surat-jalan": SuratJalan, rak: Rak,
  transfer: Transfer, opname: Opname, pengiriman: Pengiriman, kendaraan: Kendaraan, "terima-retur": TerimaRetur, "kiriman-retur": KirimanRetur,
  perbaikan: Perbaikan, bs: Bs,
};
/** Layar yang selalu ada bagi orang gudang walau tidak punya baris menu sendiri. */
const POKOK = ["inbound", "outbound", "scan"];
/** Pintu lama → layar yang menampungnya sekarang. */
const PINDAH = { potong: ["outbound", { bagian: "potong" }], sample: ["outbound", { bagian: "potong" }] };
/** Notifikasi → layar HP dokumennya (jenis dari server, `notification_doc_ref`). `nomor` = daftar disaring nomor dokumennya:
 *  pesanan dan PO adalah dokumen kantor, di gudang keduanya berupa barang yang harus diambil atau diterima. */
const KABAR = {
  sales_order: { layar: "outbound", nomor: true }, purchase_order: { layar: "inbound", nomor: true }, wms_outbound: { layar: "outbound" }, wms_inbound: { layar: "inbound" },
  goods_receipt: { layar: "surat-jalan" }, warehouse_transfer: { layar: "transfer" }, cycle_count: { layar: "opname" }, sales_return: { layar: "terima-retur" },
  repair_order: { layar: "perbaikan" }, logistics_delivery: { layar: "pengiriman" }, todo_task: { layar: "tugas" },
};
const KELOMPOK = [["gudang", "Pekerjaan gudang"], ["mutu", "Retur dan mutu"], ["stok", "Stok"]];
const TOPIK_JUMLAH = ["wms", "inbound", "transfers", "cycle-count", "putaway-orders", "repair-orders", "logistics", "goods-receipts", "todo"];

const Baris = ({ label, jumlah = 0, onClick, testId }) => (
  <button type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={onClick} data-testid={testId}>
    <span className="min-w-0 flex-1 kn-hp-info">{label}</span>
    {jumlah > 0 && <b className="tabular-nums kn-hp-info" data-testid={`${testId}-jumlah`}>{formatQty(jumlah)}</b>}
    <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
  </button>
);

export default function MobileWarehouseApp(props) {
  const { user, onOpenFull, onNavigate, onOpenDocument, onForceDesktop, onLogout } = props;
  const awal = PINDAH[props.initialTab];
  const [tab, setTab] = useState(awal ? awal[0] : props.initialTab);
  const [muatan, setMuatan] = useState(awal ? { layar: awal[0], isi: awal[1] } : null);
  const buka = useCallback((id, isi = null) => {
    const [layar, bawaan] = PINDAH[id] || [id, null];
    setMuatan(isi || bawaan ? { layar, isi: { ...bawaan, ...isi } } : null);
    setTab(layar);
  }, []);
  const kini = useRef(tab); kini.current = tab;
  useEffect(() => { if (props.initialTab && props.initialTab !== kini.current) buka(props.initialTab); }, [props.initialTab, buka]);

  const ringkas = useMuat(can(user?.permissions, "wms", "view") ? "/wms/hp/ringkas" : "", { topik: TOPIK_JUMLAH });
  const jumlah = ringkas.data?.jumlah || {};
  const milik = useMemo(() => layarHpMilik(user), [user]);

  const penuh = (nav, view, opts) => (onOpenFull ? onOpenFull(nav, view, opts) : onNavigate?.(nav, view));
  /** Layar komputer yang sama, apa adanya (unduhan, saringan lanjut, laporan). */
  const bukaLengkap = (view, tabLengkap) => penuh(resolveDeepLinkTarget(view, user?.role)?.navId || view, view, { ...(tabLengkap && { tab: tabLengkap }), lengkap: true });
  const openFull = (nav, view, opts) => {
    const l = opts?.lengkap ? null : layarHpUntuk(user, view, opts?.tab);
    if (l) buka(l.id); else penuh(nav, view, opts);
  };
  const tersedia = [...new Set([...POKOK, ...milik.map((l) => l.id)])].filter((id) => LAYAR[id]);
  // Notifikasi: dokumennya dibuka di layar HP-nya bila ada, selain itu di layar bersama.
  const openNotif = (n) => {
    const k = KABAR[n?.doc?.ref_type];
    if (k && tersedia.includes(k.layar)) { buka(k.layar, k.nomor ? { cari: n.doc.number || "" } : { ref: { id: n.doc.ref_id } }); return true; }
    if (bukaDokumenNotif(n, { role: user?.role, onOpenDocument })) return true;
    const view = linkView(n);
    if (!view) return false;
    penuh(view, view);
    return true;
  };

  const isi = Object.fromEntries(tersedia.map((id) => {
    const Layar = LAYAR[id];
    return [id, {
      judul: LAYAR_HP.find((l) => l.id === id)?.judul,
      ...(["inbound", "outbound"].includes(id) ? { badge: jumlah[id] || 0 } : {}),
      // Ganti lokasi kerja di kepala layar = daftar dimuat ulang.
      render: () => <Layar key={props.locationChoice || ""} user={user} buka={buka} bukaLengkap={bukaLengkap} muatan={muatan?.layar === id ? muatan.isi : null} selesaiMuatan={() => setMuatan(null)} />,
    }];
  }));
  const tabs = susunTab(user, isi);
  const diBilah = tabs.filter((t) => !t.tersembunyi).map((t) => t.id);
  const menu = milik.filter((l) => !l.lewat && !diBilah.includes(l.id));
  const pintu = (l) => <Baris key={l.id} label={l.judul} jumlah={jumlah[l.hitung]} onClick={() => buka(l.id)} testId={`hp-menu-${l.id}`} />;
  const lengkap = milik.filter((l) => !["tugas", "absen"].includes(l.id));
  const lainnya = () => (
    <MobileAccountMenu user={user} onOpenFull={penuh} onForceDesktop={onForceDesktop} onLogout={onLogout} kecuali={(view, t) => Boolean(layarHpUntuk(user, view, t))}
      menuHp={milik.filter((l) => !l.lewat).map((l) => ({ id: l.id, label: l.judul, onOpen: () => buka(l.id) }))}
      akhir={lengkap.length > 0 && (
        <MoreSection id="lengkap" title="Tampilan lengkap" count={lengkap.length}>
          <p className="kn-hp-support py-2">Layar yang sama dengan komputer, untuk mengunduh, mencetak laporan, dan menyaring lebih rinci.</p>
          {lengkap.map((l) => <Baris key={l.id} label={l.judul} onClick={() => bukaLengkap(l.view, l.tab)} testId={`hp-lengkap-${l.id}`} />)}
        </MoreSection>)}>
      <div className="m-card px-4" data-testid="hp-menu-atas">{menu.filter((l) => l.kelompok === "kerja").map(pintu)}</div>
      {KELOMPOK.map(([id, nama]) => {
        const l = menu.filter((x) => x.kelompok === id);
        return l.length > 0 && <section key={id} data-testid={`hp-menu-${id}-kelompok`}><Judul>{nama}</Judul><div className="m-card px-4">{l.map(pintu)}</div></section>;
      })}
    </MobileAccountMenu>
  );
  return <MobileShell {...props} tabs={tabs} tab={tab} onTabChange={(id) => { setMuatan(null); setTab(id); }} moreTab={{ render: lainnya }} testId="mobile-warehouse-app" onOpenFull={openFull} onOpenNotif={openNotif} />;
}
