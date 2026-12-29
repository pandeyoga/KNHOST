/**
 * Pengiriman di HP — pekerjaan Transit dan gudang yang mengirim langsung: barang tiba dari gudang penyimpanan, yang siap dimuat, lalu memuat dan
 * memberangkatkan. Pengirimannya sendiri dibuat logistik di layar Pengiriman komputer, tab Siap dimuat.
 */
import { useEffect, useState } from "react";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { formatDate, formatQty } from "../../../utils/formatters";
import DeliveryDetailModal from "../../logistics/DeliveryDetailModal";
import { KirimanDitahan, kurirnya, lamaDiam } from "../../logistics/SiapDimuat";
import { TanpaTag } from "../../wms/muat/PenahanMuat";
import { carrierText, statusLabelOf } from "../../logistics/logisticsApi";
import { kunciMuatan } from "../../logistics/rencana/isianPengiriman";
import EkspedisiMenunggu from "../../logistics/rencana/KirimanEkspedisi";
import { barangTeks, suratDaftar, tanggal } from "../../logistics/rencana/rencanaApi";
import DaftarBawaan, { useBawaan } from "../../wms/alur/Bawaan";
import KelengkapanAsal from "../../wms/alur/KelengkapanAsal";
import { TOPIK_JALAN, TOPIK_SIAP, ukuran } from "../../wms/alur/alurKirim";
import { ChipSaring, Judul, KartuKerja, Keadaan, MuatLagi, cocokCari, useMuat, useTunda } from "./bagian";
import Muat from "./Muat";

const HALAMAN = 30;
const sebutSurat = (p) => { const { baru, ulang } = suratDaftar(p); return `${baru + ulang} surat jalan${ulang ? ` (${ulang} dikirim ulang)` : ""}`; };

export default function Pengiriman({ user, muatan, selesaiMuatan }) {
  const [bagian, setBagian] = useState("");
  const [q, setQ] = useState("");
  const [pilih, setPilih] = useState("");          // pengiriman (truk atau ekspedisi) yang dibuka
  const [kiriman, setKiriman] = useState("");      // satu kiriman yang sudah di jalan atau sampai
  const cari = useTunda(q.trim());
  const saring = cari ? { cari } : {};
  const bawaan = useBawaan("masuk", { cari });
  const siap = useMuat("/logistics/siap-dimuat", { params: saring, topik: TOPIK_SIAP });
  const susun = useMuat("/logistics/perjalanan", { params: { status: "disusun", ...(cari ? { q: cari } : {}) }, bertahap: HALAMAN, cara: "halaman", topik: TOPIK_JALAN });
  const antar = useMuat("/logistics/deliveries", { topik: ["logistics"] });
  const izin = (a) => can(user?.permissions, "logistics", a);
  useEffect(() => {
    if (!muatan) return;
    if (muatan.bagian) setBagian(muatan.bagian);
    if (muatan.cari) setQ(muatan.cari);
    if (muatan.perjalanan) setPilih(muatan.perjalanan);
    if (muatan.ref?.id) setKiriman(muatan.ref.id);
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const segarkan = () => { bawaan.muat.muat({ quiet: true }); siap.muat({ quiet: true }); susun.muat({ quiet: true }); antar.muat({ quiet: true }); };
  if (pilih) return <Muat id={pilih} user={user} onTutup={() => { setPilih(""); segarkan(); }} onBerubah={segarkan} />;

  const tempat = siap.data?.tempat || [];
  const nSiap = tempat.reduce((n, t) => n + t.kiriman.length, 0);
  const per = (k) => antar.baris.filter((d) => ({ in_transit: "jalan", failed: "jalan" }[d.status] || (["prepared", "loaded"].includes(d.status) ? "lama" : "selesai")) === k);
  const lama = per("lama").filter((d) => !d.perjalanan_id);      // dibuat sebelum satu truk bisa membawa beberapa surat jalan
  const aktif = bagian || (bawaan.baris.length ? "tiba" : susun.total ? "muat" : "siap");
  const isi = ["jalan", "selesai"].includes(aktif) ? per(aktif).filter((s) => cocokCari(q, ...(s.shipment_nos || []), s.order_number, s.customer_name, s.number, s.courier_name, s.driver_name)) : [];
  const kartuKiriman = (s) => (
    <KartuKerja key={s.id} testId={`hp-antar-${s.id}`} className={antar.segar(s.id)} judul={s.customer_name || s.number} pt={s.entity_id} onBuka={() => setKiriman(s.id)}
      lencana={<StatusBadge status={s.status} domain="delivery" label={statusLabelOf(s)} />} keterangan={[carrierText(s), [...new Set(s.shipment_nos || [])].join(", "), s.eta && `Perkiraan sampai ${formatDate(s.eta)}`, s.number]} />);
  return (
    <div className="space-y-3" data-testid="hp-pengiriman">
      <SearchInput value={q} onChange={setQ} placeholder="Cari pesanan atau toko" ariaLabel="Cari pengiriman" testId="hp-pengiriman-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-pengiriman-bagian" nilai={aktif} onPilih={setBagian} pilihan={[
        { key: "tiba", label: "Barang tiba", n: bawaan.baris.length }, { key: "siap", label: "Siap dimuat", n: nSiap }, { key: "muat", label: "Muat", n: susun.total + lama.length },
        { key: "jalan", label: "Sedang diantar", n: per("jalan").length }, { key: "selesai", label: "Sudah sampai" }]} />
      {aktif === "tiba" && <DaftarBawaan hp bawaan={bawaan} onBerubah={() => siap.muat({ quiet: true })} saring={Boolean(cari)} onReset={() => setQ("")} testId="hp-tiba" />}
      {aktif === "siap" && (
        <Keadaan muat={siap} apa="kiriman siap dimuat" jumlah={nSiap} saring={Boolean(cari)} onReset={() => setQ("")} kosong="Belum ada barang yang siap dimuat." testId="hp-siap">
          <p className="kn-hp-support">Menunggu logistik membuat pengirimannya.</p>
          {tempat.filter((t) => t.kiriman.length).map((t) => (
            <section key={t.warehouse_id} className="space-y-2" aria-label={t.gudang}>
              {tempat.length > 1 && <Judul>{t.gudang}</Judul>}
              {t.kiriman.map((k) => (
                <KartuKerja key={kunciMuatan(k)} testId={`hp-siap-${kunciMuatan(k)}`} judul={k.customer_name} pt={k.entity_id} lencana={k.lengkap && k.boleh ? <StatusBadge tone="success" icon="check" label="Lengkap" /> : null}
                  keterangan={[[k.order_number, k.kiriman_ke ? `kiriman ${k.kiriman_ke}` : ""].filter(Boolean).join(", "), [kurirnya(k), k.tanggal && tanggal(k.tanggal)].filter(Boolean).join(", "), k.surat_lama && `Surat jalan ${k.surat_lama.shipment_no}`, lamaDiam(k) > 0 && `Sudah ${lamaDiam(k)} hari di sini`]}>
                  <span className="kn-hp-title mb-2 block tabular-nums">{k.siap.roll} roll <span className="kn-hp-support font-normal">{ukuran(k.siap.jumlah)}</span></span>
                  <KelengkapanAsal hp di={t.gudang} asal={k.asal} ditunggu={k.lengkap ? "" : k.ditunggu} testId={`hp-asal-${k.order_id}`} />
                  <KirimanDitahan hp k={k} gudangId={t.warehouse_id} onBerubah={() => siap.muat({ quiet: true })} testId={`hp-tahan-${k.order_id}`} />
                  {k.boleh && <TanpaTag hp isi={k.tanpa_tag} onBerubah={() => siap.muat({ quiet: true })} testId={`hp-tanpa-tag-${k.order_id}`} />}
                </KartuKerja>))}
            </section>))}
        </Keadaan>)}
      {aktif === "muat" && (
        <Keadaan muat={susun} apa="pengiriman" jumlah={susun.baris.length + lama.length} saring={Boolean(cari)} onReset={() => setQ("")} kosong="Tidak ada pengiriman yang menunggu dimuat." testId="hp-muat-daftar">
          <div className="space-y-2">
            {susun.baris.map((p) => (
              <KartuKerja key={p.id} testId={`hp-jalan-${p.id}`} className={susun.segar(p.id)} judul={p.armada || p.mode_label || p.number} onBuka={() => setPilih(p.id)}
                lencana={p.terhenti ? <StatusBadge tone="warning" icon="alert" label="Belum selesai diproses" /> : <StatusBadge domain="perjalanan" status={p.status} label={p.status_label} />}
                keterangan={[[p.number, tanggal(p.tanggal), p.gudang_asal].filter(Boolean).join(", "), [sebutSurat(p), p.jumlah_roll && `${formatQty(p.jumlah_roll)} roll${suratDaftar(p).ulang ? " baru" : ""}`, p.jumlah_jemput && `${p.jumlah_jemput} jemput retur`].filter(Boolean).join(", "),
                  (p.muatan || []).map((m) => m.customer_name).filter(Boolean).slice(0, 3).join(", ") || barangTeks(p.barang)]} />))}
            {lama.map(kartuKiriman)}
          </div>
          <MuatLagi muat={susun} apa="pengiriman" testId="hp-jalan-lagi" />
        </Keadaan>)}
      {aktif === "jalan" && izin("manage") && <EkspedisiMenunggu hp onBerubah={() => antar.muat({ quiet: true })} />}
      {["jalan", "selesai"].includes(aktif) && (
        <Keadaan muat={antar} apa="pengiriman" jumlah={isi.length} saring={Boolean(q.trim())} onReset={() => setQ("")} kosong={aktif === "jalan" ? "Tidak ada yang sedang diantar." : "Belum ada yang sampai."} testId="hp-pengiriman-daftar">
          <div className="space-y-2">{isi.map(kartuKiriman)}</div>
        </Keadaan>)}
      {kiriman && <DeliveryDetailModal id={kiriman} canManage={izin("manage")} canUpdate={izin("update")} canOpenOrder={false} currentUser={user} onClose={() => setKiriman("")} onChanged={segarkan} />}
    </div>
  );
}
