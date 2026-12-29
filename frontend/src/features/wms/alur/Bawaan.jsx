/**
 * Bawaan — barang pesanan yang sedang dibawa dari gudang penyimpanan ke Transit. Satu dokumen per gudang asal per kiriman, jadi gerbangnya mengenal
 * rollnya. `arah="keluar"` = dilihat gudang asal (Barang Keluar), `arah="masuk"` = dilihat Transit (Pengiriman). Sama di komputer dan HP.
 *
 *   const b = useBawaan("masuk", { cari });      b.baris, b.roll (roll di jalan)
 *   <DaftarBawaan bawaan={b} hp={false} />
 */
import { useState } from "react";
import { Check, RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { DocNumber } from "../../../components/DocNumber";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { canCurrent } from "../../../config/roles";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDateTime } from "../../../utils/formatters";
import { KartuKerja, Keadaan, useMuat } from "../../mobile/bersama/bagian";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";
import CocokkanBawaan from "./CocokkanBawaan";
import { TOPIK_BAWAAN, batalBawaan, bawaanKembali, kodeGalat, tibaBawaan, ukuran } from "./alurKirim";

const TERBUKA = ["dibawa", "kembali"];
const NADA = { dibawa: "info", kembali: "warning", selesai: "success" };

export function useBawaan(arah, { cari = "", gudang = "", aktif = true, status = "" } = {}) {
  const muat = useMuat(aktif ? "/bawaan" : "", { params: Object.fromEntries(Object.entries({ arah, status, cari, gudang }).filter(([, v]) => v)), topik: TOPIK_BAWAAN });
  const baris = status ? muat.baris : muat.baris.filter((b) => TERBUKA.includes(b.status));
  return { arah, muat, baris, roll: baris.reduce((n, b) => n + (b.status === "dibawa" ? b.roll.di_jalan : 0), 0) };
}

/** Isi bawaan per barang: "Katun Merah 10 roll, Linen Biru 6 roll". */
const barangnya = (b) => {
  const per = {};
  (b.rolls || []).forEach((r) => { per[r.product_name || "Barang"] = (per[r.product_name || "Barang"] || 0) + 1; });
  return Object.entries(per).map(([n, k]) => `${n} ${k} roll`).join(", ");
};

/** Tombol satu bawaan. Satu tekanan = jumlahnya cocok; beda = dicocokkan rollnya. */
function useAksi(onBerubah) {
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const [beda, setBeda] = useState(null);      // { b, pulang }
  const kabari = async (pesan) => { notifySuccess(pesan); await onBerubah?.(); };
  const jalan = async (b, pulang) => {
    setSibuk(b.id); setGalat("");
    try {
      await (pulang ? bawaanKembali : tibaBawaan)(b.id, { jumlah: b.roll.di_jalan });
      await kabari(pulang ? `${b.roll.di_jalan} roll ${b.order_number} kembali ke picking listnya.` : `${b.roll.di_jalan} roll dari ${gudangDekat(b.asal.nama, b.tujuan.nama)} sudah di ${b.tujuan.nama}.`);
    } catch (e) { if (kodeGalat(e) === "JUMLAH_BEDA") setBeda({ b, pulang }); else setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); }
    setSibuk("");
  };
  const batal = async (b) => {
    const alasan = await askReason({ title: `Batalkan bawaan ${b.kode}?`, message: `${b.roll.di_jalan} roll ini dibawa pulang ke ${b.asal.nama}. Sesudah sampai, tekan Sudah kembali di sini.`, reasonLabel: "Kenapa dibatalkan?", confirmLabel: "Bawa pulang" });
    if (!alasan) return;
    setSibuk(b.id); setGalat("");
    try { await batalBawaan(b.id, alasan); await kabari(`${b.kode} dibatalkan. Barangnya ditunggu di ${b.asal.nama}.`); } catch (e) { setGalat(apiErrorText(e, "Belum dibatalkan. Coba lagi.")); }
    setSibuk("");
  };
  return { sibuk, galat, setGalat, beda, setBeda, jalan, batal, kabari };
}

export default function DaftarBawaan({ bawaan, hp = false, onBerubah, saring = false, onReset, testId = "bawaan" }) {
  const { arah, muat, baris } = bawaan;
  const a = useAksi(async () => { await muat.muat({ quiet: true }); await onBerubah?.(); });
  const boleh = canCurrent("wms", "update");
  const kelas = hp ? "btn-touch" : "";
  const tombol = (b) => {
    const pulang = arah === "keluar";
    // Masih dibawa tetapi ada roll yang tidak ditemukan Transit: rollnya bisa ternyata masih di gudang ini.
    if (boleh && pulang && b.status === "dibawa" && b.aksi?.kembali) return <Button kecil={!hp} className={kelas} disabled={Boolean(a.sibuk)} onClick={() => a.setBeda({ b, pulang })} testId={`${testId}-beda-${b.id}`}>Rollnya ada di sini</Button>;
    if (!boleh || !(pulang ? b.aksi?.kembali : b.aksi?.tiba)) return !hp && boleh && b.aksi?.batal ? <RowMenu label={`Aksi lain ${b.kode}`} testId={`${testId}-menu-${b.id}`} items={[{ key: "batal", label: "Batalkan, bawa pulang", icon: RotateCcw, onClick: () => a.batal(b) }]} /> : null;
    const dua = (<>
        <Button kecil={!hp} jenis="utama" className={kelas} icon={Check} sibuk={a.sibuk === b.id} disabled={Boolean(a.sibuk)} onClick={() => a.jalan(b, pulang)} testId={`${testId}-tiba-${b.id}`}>{b.roll.di_jalan} roll {pulang ? "sudah kembali" : "sudah tiba"}</Button>
        <Button kecil={!hp} className={kelas} disabled={Boolean(a.sibuk)} onClick={() => a.setBeda({ b, pulang })} testId={`${testId}-beda-${b.id}`}>Jumlahnya beda</Button>
      </>);
    return hp ? dua : <span className="inline-flex items-center gap-2">{dua}</span>;      // di HP kartunya yang mengatur barisnya
  };
  const lencana = (b) => <StatusBadge tone={NADA[b.status]} icon={b.status === "selesai" ? "check" : "truck"} label={b.status_label} testId={`${testId}-status-${b.id}`} />;
  const kosong = arah === "masuk" ? "Tidak ada barang yang sedang dibawa ke sini." : "Tidak ada barang yang sedang dibawa.";
  return (
    <div className="grid grid-cols-1 gap-2" data-testid={testId}>
      <ErrorNotice message={a.galat} onDismiss={() => a.setGalat("")} testId={`${testId}-galat`} />
      {hp ? (
        <Keadaan muat={muat} apa="barang yang dibawa" jumlah={baris.length} saring={saring} onReset={onReset} kosong={kosong} testId={`${testId}-daftar`}>
          {baris.map((b) => (
            <KartuKerja key={b.id} testId={`${testId}-${b.id}`} className={muat.segar(b.id)} judul={arah === "masuk" ? `Dari ${gudangDekat(b.asal.nama, b.tujuan.nama)}` : `Ke ${gudangDekat(b.tujuan.nama, b.asal.nama)}`} lencana={lencana(b)}
              keterangan={[[b.order_number, b.customer_name].filter(Boolean).join(", "), barangnya(b), `${b.kode}, ${b.oleh || "petugas"}, ${formatDateTime(b.pada)}`]}
              aksi={<>{tombol(b)}{boleh && b.aksi?.batal && !b.aksi?.tiba && <Button className={kelas} disabled={Boolean(a.sibuk)} onClick={() => a.batal(b)} testId={`${testId}-batal-${b.id}`}>Batalkan, bawa pulang</Button>}</>}>
              <span className="kn-hp-title block tabular-nums">{b.roll.di_jalan} roll <span className="kn-hp-support font-normal">{ukuran(b.jumlah)}</span></span>
              {b.roll.kendala > 0 && <span className="block kn-hp-support text-kn-danger-text">{b.roll.kendala} roll tidak ditemukan di Transit</span>}
            </KartuKerja>))}
        </Keadaan>
      ) : (
        <ResponsiveTable testId={`${testId}-tabel`} rows={baris} rowKey="id" rowTestId={(b) => `${testId}-${b.id}`} loading={muat.memuat} error={muat.data ? null : muat.galat} onRetry={() => muat.muat()} what="barang yang dibawa" empty={kosong} filtered={saring} onReset={onReset}
          actionsHeader={arah === "masuk" ? "Penerimaan" : "Aksi"} actions={baris.some(tombol) ? tombol : null}
          columns={[
            { key: "gudang", header: arah === "masuk" ? "Dari" : "Ke", mobile: "title", wrap: true, lebar: 170, render: (b) => <b>{arah === "masuk" ? gudangDekat(b.asal.nama, b.tujuan.nama) : gudangDekat(b.tujuan.nama, b.asal.nama)}</b> },
            { key: "order_number", header: "Pesanan", mobile: "subtitle", wrap: true, lebar: 200, render: (b) => <span><DocNumber number={b.order_number} entityId={b.entity_id} /><span className="block text-fs-12 text-kn-text-2">{b.customer_name}</span></span> },
            ...(arah === "keluar" ? [{ key: "asal", header: "Gudang", priority: 4, value: (b) => b.asal.nama }] : []),
            { key: "roll", header: "Isi", align: "right", mobile: "amount", render: (b) => <span><b>{b.status === "selesai" ? b.roll.total : b.roll.di_jalan} roll</b><span className="block text-fs-12 text-kn-text-2">{ukuran(b.jumlah)}</span></span> },
            { key: "barang", header: "Barang", priority: 3, lebar: 200, value: barangnya },
            { key: "pada", header: "Dibawa", priority: 2, lebar: 170, render: (b) => <span title={b.kode}>{formatDateTime(b.pada)}<span className="block text-fs-12 text-kn-text-2">{[b.oleh, b.kode].filter(Boolean).join(", ")}</span></span> },
            { key: "status", header: "Keadaan", mobile: "badge", render: (b) => <span className="grid justify-items-start gap-0.5">{lencana(b)}{b.roll.kendala > 0 && <span className="text-fs-12 text-kn-danger-text">{b.roll.kendala} roll tidak ditemukan</span>}</span> },
          ]} />
      )}
      {a.beda && <CocokkanBawaan b={a.beda.b} pulang={a.beda.pulang} hp={hp} onClose={() => a.setBeda(null)} onSelesai={a.kabari} />}
    </div>
  );
}
