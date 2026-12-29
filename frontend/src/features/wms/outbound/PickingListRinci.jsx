/**
 * PickingListRinci — satu picking list di layar komputer: roll mana di rak mana, pindai, lalu "Bawa N roll ke Transit". Di gudang yang mengirim
 * langsung (Soreang, Jakarta) barang yang sudah diambil tampil sendiri di Pengiriman, Siap dimuat. Tidak ada surat jalan di sini.
 */
import { useState } from "react";
import { ArrowRight, Printer, Truck, UserCheck } from "lucide-react";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatDateId } from "../../../components/KNDatePicker";
import { Pasangan } from "../../../components/Kotak";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { TandaQcRoll } from "../../../components/QcStatusBadge";
import { canCurrent } from "../../../config/roles";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { openLogistics } from "../../logistics/logisticsDeepLink";
import { cetakDaftarAmbil } from "../../logistics/rencana/rencanaApi";
import JendelaKendala, { terhenti, teruskanTerhenti } from "../../manager/JendelaKendala";
import KotakPindai from "../../mobile/pindai/KotakPindai";
import { ambilAlih, nadaPl, siapkanSekarang, sudahRoll, ukuranRoll } from "../alur/alurKirim";
import usePickingList, { tugasBarang } from "../alur/usePickingList";
import AksiRollAmbil from "../muat/AksiRollAmbil";
import RollDitolak, { TandaDitolak, dariDaftar } from "../RollDitolak";
import KabarQc, { KabarVersi } from "./KabarQc";

const KEADAAN = { belum_diambil: ["neutral", "Belum diambil", "circle"], diambil: ["success", "Sudah diambil", "check"], dibawa: ["info", "Dibawa ke Transit", "truck"], tiba: ["success", "Sudah di Transit", "check"] };
const urutRak = (a, b) => String(a.bin || "~").localeCompare(String(b.bin || "~"), "id", { numeric: true }) || String(a.roll_no).localeCompare(String(b.roll_no), "id", { numeric: true });

/** Yang harus diketahui sebelum mengambil: ditahan, terjadwal, kendala, QC, versi warna, dan gudang lain. Dipakai komputer dan HP. */
export function KabarPickingList({ d, onSegar, onGalat, hp = false }) {
  const [putus, setPutus] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const boleh = canCurrent("wms", "approve");
  const kendala = d.barang.filter((b) => b.terhenti);
  const jalan = async (fn, gagal) => { setSibuk(true); try { await fn(); await onSegar(); } catch (e) { onGalat(apiErrorText(e, gagal)); } setSibuk(false); };
  const putuskan = (b) => { const t = tugasBarang(d, b); if (terhenti(t)) jalan(() => teruskanTerhenti(t), "Belum bisa diteruskan. Coba lagi."); else setPutus(t); };
  const tombol = hp ? "btn-touch" : "";
  return (
    <>
      {d.tahan && <p className="notice-bar danger" data-testid="pl-tahan"><span><b>Ditahan.</b> {d.tahan.kalimat}{d.tahan.kode === "perubahan" && d.tahan.barang?.length ? ` Barangnya: ${d.tahan.barang.join(", ")}.` : ""}{d.tahan.bayar || d.tahan.kode === "bayar" ? " Barangnya boleh disiapkan, berangkatnya menunggu." : ""}</span></p>}
      {d.terjadwal && (
        <div className="notice-bar warning flex-wrap" data-testid="pl-terjadwal"><span className="min-w-0 flex-1">Barangnya disiapkan mulai {d.terjadwal.mulai ? formatDateId(d.terjadwal.mulai) : "tanggal kirimnya"}.</span>
          {canCurrent("wms", "update") && <Button kecil={!hp} className={tombol} sibuk={sibuk} testId="pl-siapkan" onClick={() => jalan(async () => { for (const b of d.barang) if (b.status === "scheduled") await siapkanSekarang(b.task_id); notifySuccess("Boleh diambil sekarang"); }, "Belum bisa disiapkan. Coba lagi.")}>Siapkan sekarang</Button>}</div>)}
      {kendala.map((b) => (
        <div key={b.task_id} className="notice-bar warning flex-wrap" data-testid={`pl-kendala-${b.task_id}`}>
          <span className="min-w-0 flex-1"><b>{b.product_name} menunggu keputusan Admin Gudang.</b> {b.escalation?.reason || ""}{b.escalation?.escalated_by ? ` Dilaporkan ${b.escalation.escalated_by}.` : ""}</span>
          {boleh && <Button kecil={!hp} className={tombol} sibuk={sibuk} testId={`pl-putuskan-${b.task_id}`} onClick={() => putuskan(b)}>Putuskan</Button>}</div>))}
      {d.menunggu_potong && <p className="notice-bar warning" data-testid="pl-potong"><span>Contohnya belum dipotong atau belum diterima Admin Cutting. Kerjakan di tab Cutting.
        {d.barang.filter((b) => b.sample_potong && !Number(b.picked_qty)).map((b) => <span key={b.task_id} className="block" data-testid={`pl-potong-${b.task_id}`}><b>{b.product_name}</b>: {b.sample_potong.teks}</span>)}</span></p>}
      <KabarQc qc={d.qc?.status ? d.qc : null} testId="pl-qc" />
      {d.barang.filter((b) => b.versi_warna?.text).map((b) => <KabarVersi key={b.task_id} versi={b.versi_warna} testId={`pl-versi-${b.task_id}`} />)}
      {putus && <JendelaKendala task={putus} onClose={() => setPutus(null)} onSelesai={() => { setPutus(null); onSegar(); }} />}
    </>
  );
}

export default function PickingListRinci({ baris, user, onBerubah, onLihatBawaan }) {
  const pl = usePickingList(baris, { onBerubah });
  const { d, rolls, siap, belum } = pl;
  const [mencetak, setMencetak] = useState(false);
  if (pl.muat.galat && !d) return <div className="p-3.5"><EmptyState kind="error" what="picking list" error={pl.muat.galat} onRetry={() => pl.muat.muat()} testId="pl-rinci-galat" /></div>;
  if (!d) return <div className="p-3.5"><EmptyState kind="loading" what="picking list" testId="pl-rinci-memuat" /></div>;
  const boleh = canCurrent("wms", "update");
  const transit = d.jalur?.cara === "transit";
  const cetak = async () => { setMencetak(true); try { await cetakDaftarAmbil([d]); } catch (e) { pl.setGalat(apiErrorText(e, "Belum bisa dicetak. Coba lagi.")); } setMencetak(false); };
  const alih = async () => {
    const alasan = await askReason({ title: "Ambil alih picking list ini?", message: `Anda tercatat sebagai yang mengerjakan ${d.barang.length} barang di ${d.gudang}. Alasannya masuk riwayat tugasnya.`, reasonLabel: "Kenapa diambil alih?", confirmLabel: "Ambil alih" });
    if (!alasan) return;
    pl.setGalat("");
    try { await ambilAlih(d.barang.filter((b) => b.status !== "dispatched").map((b) => b.task_id), alasan); notifySuccess("Picking list ini Anda yang mengerjakan"); await pl.segar(); } catch (e) { pl.setGalat(apiErrorText(e, "Belum diambil alih. Coba lagi.")); }
  };
  const n = d.aksi?.bawa ? siap.length : 0;
  return (
    <div data-testid="pl-rinci">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-kn-divider px-3.5 py-2.5">
        <div className="min-w-0 flex-1"><h2 className="flex flex-wrap items-center gap-2 text-fs-16 font-bold text-kn-text">{d.customer_name || d.order_number}<StatusBadge tone={nadaPl(d)} label={d.status_label} testId="pl-rinci-status" /></h2>
          <p className="text-fs-13 text-kn-text-2">{[d.order_number, d.kiriman_ke ? `kiriman ${d.kiriman_ke}` : "", d.entity_name].filter(Boolean).join(", ")}</p></div>
        <div className="flex flex-wrap items-center gap-2">
          {boleh && canCurrent("wms", "approve") && !["dibawa", "selesai"].includes(d.status) && <RowMenu label="Aksi lain picking list" testId="pl-menu" items={[{ key: "alih", label: "Ambil alih", icon: UserCheck, onClick: alih, testId: "pl-ambil-alih" }]} />}
          {canCurrent("document", "print") && rolls.length > 0 && <Button icon={Printer} sibuk={mencetak} onClick={cetak} testId="pl-cetak">Cetak</Button>}
          {boleh && transit && !["dibawa", "selesai"].includes(d.status) && <Button jenis="utama" icon={ArrowRight} sibuk={pl.sibuk === "bawa"} disabled={!n || pl.pindai.sibuk || d.aksi?.bawa?.boleh === false} title={d.aksi?.bawa?.sebab || (n ? undefined : "Ambil dan pindai rollnya dulu")} onClick={pl.bawa} testId="pl-bawa">{n ? `Bawa ${n} roll ke Transit` : "Bawa ke Transit"}</Button>}
        </div>
      </header>
      <div className="grid gap-3 px-3.5 py-3">
        <Pasangan testId="pl-untuk" kelas="min-[1280px]:grid-cols-2 min-[1280px]:gap-y-1" isi={[{ nama: "Gudang", nilai: d.gudang }, { nama: transit ? "Dibawa ke" : "Dimuat di", nilai: transit ? pl.tujuan : d.gudang },
          { nama: d.cara === "ambil" ? "Diambil" : "Kirim", nilai: d.tanggal ? formatDateId(d.tanggal) : "Belum ditentukan" }, { nama: "Kirim lewat", nilai: d.cara === "ambil" ? "Diambil sendiri" : d.kurir },
          ...(d.dikerjakan_oleh ? [{ nama: "Dikerjakan oleh", nilai: d.dikerjakan_oleh }] : [])]} />
        {d.menunggu_lain?.length > 0 && <p className="text-fs-13 text-kn-text-2" data-testid="pl-gudang-lain">Barang lain pesanan ini disiapkan {d.menunggu_lain.map((g) => gudangDekat(g, d.gudang)).join(" dan ")}. Semuanya berkumpul di {transit ? pl.tujuan : "Pengiriman"}.</p>}
        <ErrorNotice message={pl.galat} onDismiss={() => pl.setGalat("")} testId="pl-galat" />
        {d.aksi?.bawa?.boleh === false && d.aksi.bawa.sebab && d.roll.diambil > 0 && <p className="text-fs-13 text-kn-warning-text" data-testid="pl-bawa-sebab">{d.aksi.bawa.sebab}</p>}
        <KabarPickingList d={d} onSegar={pl.segar} onGalat={pl.setGalat} />
        <RollDitolak rolls={dariDaftar(rolls)} orderId={d.order_id} onBerubah={pl.segar} testId="pl-ditolak" />
        {boleh && belum.some((r) => !pl.terkunci.has(r.task_id)) && <KotakPindai testId="pl-pindai" komputer terus lengket={false} placeholder="Pindai label atau ketik nomor roll, lalu Enter" onKode={pl.pindai.terima} sibuk={pl.pindai.sibuk} hasil={pl.pindai.hasil} />}
        {!transit && !belum.length && siap.length > 0 && (
          <div className="notice-bar success flex-wrap" data-testid="pl-siap-muat"><span className="min-w-0 flex-1">Semua roll sudah diambil. Barangnya tampil di Pengiriman, Siap dimuat.</span>
            {canCurrent("logistics", "view") && <Button kecil icon={Truck} onClick={() => openLogistics({ siap: d.order_number })} testId="pl-ke-siap">Buka Siap dimuat</Button>}</div>)}
        {(d.bawaan || []).map((b) => (
          <p key={b.id} className="flex flex-wrap items-center gap-x-2 text-fs-13" data-testid={`pl-bawaan-${b.id}`}><b>{b.kode}</b><span>{b.roll} roll dibawa {b.oleh || "petugas"}, {formatDateTime(b.pada)}</span>
            {b.status !== "selesai" && onLihatBawaan && <Button jenis="teks" kecil onClick={onLihatBawaan}>Lihat</Button>}</p>))}
      </div>
      <ResponsiveTable testId="pl-roll" rows={[...rolls].sort(urutRak)} rowKey="roll_id" rowTestId={(r) => `pl-roll-${r.roll_no}`} empty="Belum ada roll yang disisihkan di gudang ini." kolomPemilik={false}
        actionsHeader="Ambil" actions={boleh && d.status !== "selesai" ? (r) => (
          <span className="inline-flex items-center gap-1.5">
            {pl.bisaAmbil(r) && <Button kecil disabled={pl.dicatat.includes(r.roll_id)} testId={`pl-ambil-${r.roll_no}`} onClick={() => pl.ambil(r)}>Ambil</Button>}
            <AksiRollAmbil r={r} orderId={d.order_id} mati={pl.terkunci.has(r.task_id)} onGalat={pl.setGalat} onBerubah={pl.segar} testId="pl-aksi" />
          </span>) : null}
        footer={<p className="px-3.5 py-2 text-right text-fs-13" data-testid="pl-jumlah">Diambil <b>{sudahRoll(d.roll)} dari {d.roll.total} roll</b>{siap.length ? `, ${ukuranRoll(siap)} siap ${transit ? "dibawa" : "dimuat"}` : ""}</p>}
        columns={[
          { key: "bin", header: "Rak", mobile: "subtitle", render: (r) => (["dibawa", "tiba"].includes(r.keadaan) ? <span className="text-kn-text-2">Sudah keluar</span> : <b>{r.bin || "Belum di rak"}</b>) },
          { key: "roll_no", header: "Roll", mobile: "title", tetap: true, render: (r) => r.roll_no },
          { key: "product_name", header: "Barang", lebar: 150, priority: 3, value: (r) => [r.product_name, r.contoh].filter(Boolean).join(", ") },
          { key: "lot", header: "Lot", priority: 4, render: (r) => r.lot || "Belum diisi" },
          { key: "panjang", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.panjang)} ${r.satuan || ""}` },
          { key: "keadaan", header: "Keadaan", mobile: "badge", wrap: true, render: (r) => { const [tone, label, icon] = KEADAAN[r.keadaan] || KEADAAN.belum_diambil; return (
            <span className="inline-flex flex-wrap gap-1">{r.potong && r.keadaan === "belum_diambil" ? <StatusBadge tone="warning" label="Potong dulu" /> : <StatusBadge tone={tone} label={label} icon={icon} />}
              <TandaDitolak ditolak={r.ditolak} testId={`pl-tanda-${r.roll_no}`} />{!r.ditolak && <TandaQcRoll qc={r.qc} testId={`pl-qc-${r.roll_no}`} />}
              {r.bertag === false && <StatusBadge tone="warning" icon="tag" label="Belum bertag" />}</span>); } },
        ]} />
    </div>
  );
}
