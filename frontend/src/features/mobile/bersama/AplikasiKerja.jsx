/**
 * AplikasiKerja — badan aplikasi HP orang lapangan (gudang, mutu): tab bawah dari izin, menu Lainnya, lencana jumlah, notifikasi ke
 * layar HP-nya, dan pindah layar sambil membawa barangnya. Tiap aplikasi cukup memberi `rancangan`:
 *
 *   { layar: { id: Komponen }, pokok: [id], pindah?: { idLama: [id, muatan] }, kabar: { ref_type: { layar, nomor? } },
 *     kelompok: [[id, nama]], ringkasan: { url, izin: [[modul, aksi]], topik }, lencana: { idTab: kunciJumlah },
 *     tukarTab?: (ringkasan) => { dari, ke } | null, testId }
 *
 *  · `pokok` = layar yang selalu ada walau tidak punya baris menu; `lencana` = angka di tab dari jawaban `ringkasan`.
 *  · Komponen layar menerima `{ user, buka, bukaLengkap, pilihLokasi, muatan, selesaiMuatan, jumlah }`. `buka(idLayar, muatan)` pindah layar; layarnya
 *    mengambil `muatan` lalu memanggil `selesaiMuatan()`.
 *  · `kabar[..].nomor` = daftarnya disaring nomor dokumen notifikasi; tanpa itu rincian dokumennya langsung dibuka (`kunci` = nama muatannya, bawaan `ref`).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { can } from "../../../config/roles";
import { HUB_TABS, resolveDeepLinkTarget } from "../../../config/navigationConfig";
import MoreSection from "../../sales/mobile/MoreSection";
import MobileAccountMenu from "../MobileAccountMenu";
import MobileShell from "../MobileShell";
import { LAYAR_HP, layarHpMilik, layarHpUntuk } from "../layarHp";
import { mobileAppKind } from "../mobileLayout";
import { susunTab } from "../mobileTabs";
import { bukaDokumenNotif, linkView } from "../notifText";
import Baris from "./BarisMenu";
import { Judul, useMuat } from "./bagian";

const TANPA_PINDAH = {};

export default function AplikasiKerja({ rancangan, ...props }) {
  const { layar: LAYAR, pokok, pindah = TANPA_PINDAH, kabar, kelompok, ringkasan, lencana, tukarTab, testId } = rancangan;
  const { user, onOpenFull, onNavigate, onOpenDocument, onForceDesktop, onLogout } = props;
  const awal = pindah[props.initialTab];
  const [tab, setTab] = useState(awal ? awal[0] : props.initialTab);
  const [muatan, setMuatan] = useState(awal ? { layar: awal[0], isi: awal[1] } : null);
  const buka = useCallback((id, isi = null) => {
    const [layar, bawaan] = pindah[id] || [id, null];
    setMuatan(isi || bawaan ? { layar, isi: { ...bawaan, ...isi } } : null);
    setTab(layar);
  }, [pindah]);
  const kini = useRef(tab); kini.current = tab;
  useEffect(() => { if (props.initialTab && props.initialTab !== kini.current) buka(props.initialTab); }, [props.initialTab, buka]);

  const ringkas = useMuat(ringkasan.izin.some(([m, a]) => can(user?.permissions, m, a)) ? ringkasan.url : "", { topik: ringkasan.topik });
  const jumlah = ringkas.data?.jumlah || {};
  const milik = useMemo(() => layarHpMilik(user), [user]);

  const penuh = (nav, view, opts) => (onOpenFull ? onOpenFull(nav, view, opts) : onNavigate?.(nav, view));
  /** Layar komputer yang sama, apa adanya (unduhan, saringan lanjut, laporan). */
  const bukaLengkap = (view, tabLengkap) => penuh(resolveDeepLinkTarget(view, user?.role)?.navId || view, view, { ...(tabLengkap && { tab: tabLengkap }), lengkap: true });
  const openFull = (nav, view, opts) => {
    const l = opts?.lengkap ? null : layarHpUntuk(user, view, opts?.tab);
    if (l) buka(l.id); else penuh(nav, view, opts);
  };
  const tersedia = [...new Set([...pokok, ...milik.map((l) => l.id)])].filter((id) => LAYAR[id]);
  // Notifikasi: dokumennya dibuka di layar HP-nya bila ada, selain itu di layar bersama.
  const openNotif = (n) => {
    const k = kabar[n?.doc?.ref_type];
    if (k && tersedia.includes(k.layar)) { buka(k.layar, k.nomor ? { cari: n.doc.number || "" } : { [k.kunci || "ref"]: k.kunci ? n.doc.ref_id : { id: n.doc.ref_id } }); return true; }
    if (bukaDokumenNotif(n, { role: user?.role, onOpenDocument })) return true;
    const view = linkView(n);
    if (!view) return false;
    penuh(view, view);
    return true;
  };

  const isi = Object.fromEntries(tersedia.map((id) => {
    const Layar = LAYAR[id];
    return [id, {
      judul: LAYAR_HP.find((l) => l.id === id && l.app === mobileAppKind(user?.role))?.judul,
      ...(lencana[id] ? { badge: jumlah[lencana[id]] || 0 } : {}),
      // Ganti lokasi kerja di kepala layar = daftar dimuat ulang.
      render: () => <Layar key={props.locationChoice || ""} user={user} buka={buka} bukaLengkap={bukaLengkap} pilihLokasi={props.onLocationChange} muatan={muatan?.layar === id ? muatan.isi : null} selesaiMuatan={() => setMuatan(null)} jumlah={jumlah} />,
    }];
  }));
  const tabs = susunTab(user, isi, tukarTab?.(ringkas.data));
  const diBilah = tabs.filter((t) => !t.tersembunyi).map((t) => t.id);
  const menu = milik.filter((l) => !l.lewat && !diBilah.includes(l.id));
  const pintu = (l) => <Baris key={l.id} label={l.judul} jumlah={jumlah[l.hitung]} onClick={() => buka(l.id)} testId={`hp-menu-${l.id}`} />;
  const lengkap = milik.filter((l) => !["tugas", "absen"].includes(l.id) && !HUB_TABS[l.view]);   // kelompok menu bukan layar
  const lainnya = () => (
    <MobileAccountMenu user={user} onOpenFull={penuh} onForceDesktop={onForceDesktop} onLogout={onLogout} kecuali={(view, t) => Boolean(layarHpUntuk(user, view, t))}
      menuHp={milik.filter((l) => !l.lewat).map((l) => ({ id: l.id, label: l.judul, onOpen: () => buka(l.id) }))}
      akhir={lengkap.length > 0 && (
        <MoreSection id="lengkap" title="Tampilan lengkap" count={lengkap.length}>
          <p className="kn-hp-support py-2">Layar yang sama dengan komputer, untuk mengunduh, mencetak laporan, dan menyaring lebih rinci.</p>
          {lengkap.map((l) => <Baris key={l.id} label={l.judul} onClick={() => bukaLengkap(l.view, l.tab)} testId={`hp-lengkap-${l.id}`} />)}
        </MoreSection>)}>
      <div className="m-card px-4" data-testid="hp-menu-atas">{menu.filter((l) => l.kelompok === "kerja").map(pintu)}</div>
      {kelompok.map(([id, nama]) => {
        const l = menu.filter((x) => x.kelompok === id);
        return l.length > 0 && <section key={id} data-testid={`hp-menu-${id}-kelompok`}><Judul>{nama}</Judul><div className="m-card px-4">{l.map(pintu)}</div></section>;
      })}
    </MobileAccountMenu>
  );
  return <MobileShell {...props} tabs={tabs} tab={tab} onTabChange={(id) => { setMuatan(null); setTab(id); }} moreTab={{ render: lainnya }} testId={testId} onOpenFull={openFull} onOpenNotif={openNotif} />;
}
