/**
 * Ambil — satu picking list di HP: rak berikutnya di atas, pindai labelnya (atau ketuk barisnya), lalu "Bawa N roll ke Transit" sebelum lewat
 * gerbang. Satu ketukan = satu roll tercatat dan barisnya langsung bertanda. Kotak pindai menempel di atas, jadi hasilnya terlihat tanpa menggulir.
 */
import { useEffect, useRef, useState } from "react";
import { ArrowRight, CheckCircle2, Circle, CloudUpload, Scissors, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import { TandaQcRoll } from "../../../components/QcStatusBadge";
import StatusBadge from "../../../components/StatusBadge";
import { formatDateId } from "../../../components/KNDatePicker";
import { gudangDekat } from "../../../hooks/useKolomMenuGudang";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { cetakDaftarAmbil } from "../../logistics/rencana/rencanaApi";
import { ditolakRoll, nadaPl, sudahRoll } from "../../wms/alur/alurKirim";
import usePickingList, { rollDitolak } from "../../wms/alur/usePickingList";
import AksiRollAmbil, { laporTidakKetemu } from "../../wms/muat/AksiRollAmbil";
import { KabarPickingList } from "../../wms/outbound/PickingListRinci";
import RollDitolak, { TandaDitolak } from "../../wms/RollDitolak";
import KotakPindai from "../pindai/KotakPindai";
import { ChipSaring, Keadaan, Kemajuan, Rinci, Subhalaman, TombolBawah } from "./bagian";

const urutRak = (a, b) => String(a.bin || "~").localeCompare(String(b.bin || "~"), "id", { numeric: true }) || String(a.roll_no).localeCompare(String(b.roll_no), "id", { numeric: true });

export default function Ambil({ baris, user, kodeAwal, onTutup, onBerubah, onPotong, onSiapMuat }) {
  const pl = usePickingList(baris, { hp: true, onBerubah });
  const { d, rolls, siap, pindai } = pl;
  const [bagian, setBagian] = useState("belum");
  const [baru, setBaru] = useState([]);   // roll yang diambil di layar ini tetap tampil di tempatnya
  const [darurat, setDarurat] = useState(null);   // { task_id, qty, alasan }
  const [mencetak, setMencetak] = useState(false);
  const sudahAwal = useRef(false);
  useEffect(() => { if (kodeAwal && d && !sudahAwal.current) { sudahAwal.current = true; pindai.terima(kodeAwal); } }, [kodeAwal, d]);   // eslint-disable-line react-hooks/exhaustive-deps
  const h = d || baris;
  const transit = h.jalur?.cara === "transit";
  const terhentiDi = new Set((d?.barang || []).filter((b) => b.terhenti).map((b) => b.task_id));
  const boleh = can(user?.permissions, "wms", "update");
  const supervisor = can(user?.permissions, "wms", "approve");
  const tanda = (r) => (r.keadaan !== "belum_diambil" ? "sudah" : pindai.belumTerkirim(r.roll_no) ? "antre" : "belum");
  const bisaAmbil = (r) => boleh && tanda(r) === "belum" && !r.potong && !terhentiDi.has(r.task_id) && !ditolakRoll(r);
  const urut = [...rolls].sort(urutRak);
  const berikut = urut.find(bisaAmbil);
  const perluPotong = urut.filter((r) => r.potong && r.keadaan === "belum_diambil");
  const nSudah = rolls.filter((r) => tanda(r) !== "belum").length;
  const tampil = urut.filter((r) => (bagian === "belum" ? r.keadaan === "belum_diambil" || baru.includes(r.roll_id) : r.keadaan !== "belum_diambil"));
  const ambil = (r) => { setBaru((x) => [...x, r.roll_id]); pindai.terima(r.roll_no); };
  const hilang = async (r) => { pl.setGalat(""); try { if (await laporTidakKetemu(r)) await pl.segar(); } catch (e) { pl.setGalat(apiErrorText(e, "Laporan belum terkirim.")); } };
  const cetak = async () => { setMencetak(true); try { await cetakDaftarAmbil([d]); } catch (e) { pl.setGalat(apiErrorText(e, "Belum bisa dicetak.")); } setMencetak(false); };
  const ambilDarurat = async () => {
    pl.setGalat("");
    try {
      await axios.post(`${API}/outbound/tasks/${darurat.task_id}/scan-pick`, null, { params: { actual_qty: parseDecimal(darurat.qty) || 0, reason: darurat.alasan } });
      notifySuccess(`${formatQty(darurat.qty)} dicatat tanpa pindai`); setDarurat(null); await pl.segar();
    } catch (e) { pl.setGalat(apiErrorText(e, "Belum tercatat.")); }
  };
  const bawa = async () => { if (await pl.bawa()) { if (!pl.belum.length) onTutup(); } };
  const barangDarurat = (d?.barang || []).filter((b) => !b.terhenti);

  return (
    <Subhalaman judul="Picking list" onTutup={onTutup} testId="hp-ambil">
      {boleh && berikut && <KotakPindai testId="hp-ambil-pindai" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />}
      <div className="m-card space-y-3 p-3">
        <div className="flex items-start justify-between gap-2"><p className="kn-hp-title min-w-0 break-words">{h.customer_name || h.order_number}</p><StatusBadge tone={nadaPl(h)} label={h.status_label} testId="hp-ambil-status" /></div>
        <Rinci isi={[["Pesanan", [h.order_number, h.kiriman_ke ? `kiriman ${h.kiriman_ke}` : ""].filter(Boolean).join(", ")], ["Gudang", h.gudang || baris.gudang], [transit ? "Dibawa ke" : "Dimuat di", transit ? pl.tujuan : h.gudang || baris.gudang],
          [h.cara === "ambil" ? "Diambil" : "Kirim", h.tanggal ? formatDateId(h.tanggal) : "Belum ditentukan"], ["Kirim lewat", h.cara === "ambil" ? "Diambil sendiri" : h.kurir]]} />
        <Kemajuan sudah={d ? nSudah : sudahRoll(h.roll)} total={h.roll.total} satuan="roll" testId="hp-ambil-kemajuan" />
        {h.menunggu_lain?.length > 0 && <p className="kn-hp-support" data-testid="hp-ambil-gudang-lain">Barang lain pesanan ini disiapkan {h.menunggu_lain.map((g) => gudangDekat(g, h.gudang || baris.gudang)).join(" dan ")}.</p>}
      </div>
      {berikut && (
        <section className="m-card space-y-1 border-2 border-kn-action p-3" data-testid="hp-ambil-berikut">
          <p className="kn-hp-support">Ambil berikutnya di rak</p>
          <p className="flex items-center justify-between gap-2"><b className="text-fs-24">{berikut.bin || "Belum di rak"}</b><span className="kn-hp-tag min-w-0 break-words">{berikut.product_name}</span></p>
          <p className="flex justify-between gap-2 kn-hp-info"><span>{[berikut.roll_no, berikut.lot && `lot ${berikut.lot}`].filter(Boolean).join(", ")}</span><b className="shrink-0 tabular-nums">{formatQty(berikut.panjang)} {berikut.satuan}</b></p>
          <Button className="btn-touch mt-2 w-full" onClick={() => hilang(berikut)} testId="hp-ambil-lapor">Roll tidak ketemu</Button>
        </section>)}
      <ErrorNotice message={pl.galat} onDismiss={() => pl.setGalat("")} testId="hp-ambil-galat" />
      {d && <KabarPickingList hp d={d} onSegar={pl.segar} onGalat={pl.setGalat} />}
      <RollDitolak hp rolls={rollDitolak(rolls)} orderId={h.order_id} onBerubah={pl.segar} testId="hp-ambil-ditolak" />
      {perluPotong.length > 0 && (
        <div className="notice-bar warning space-y-2" data-testid="hp-ambil-potong">
          <p className="flex items-start gap-2"><Scissors size={18} className="mt-0.5 shrink-0" aria-hidden="true" /><span>Potong dulu: {perluPotong.map((r) => r.roll_no).join(", ")}.</span></p>
          <Button className="btn-touch w-full" icon={Scissors} onClick={onPotong} testId="hp-ambil-ke-potong">Buka daftar potong</Button></div>)}
      <Keadaan muat={pl.muat} apa="roll yang diambil" jumlah={d ? rolls.length : undefined} kosong="Belum ada roll yang disiapkan untuk picking list ini." testId="hp-ambil-roll">
        <ChipSaring testId="hp-ambil-bagian" nilai={bagian} onPilih={(k) => { setBagian(k); setBaru([]); }} pilihan={[{ key: "belum", label: "Belum diambil", n: rolls.length - nSudah }, { key: "sudah", label: "Sudah", n: nSudah }]} />
        <div className="m-card px-3" data-testid="hp-ambil-rolls">
          {tampil.length === 0 && <EmptyState compact title={bagian === "belum" ? "Semua roll sudah diambil." : "Belum ada yang diambil."} testId="hp-ambil-kosong" />}
          {tampil.map((r) => { const s = tanda(r); return (
            <div key={r.roll_id} className="m-list-row min-h-touch">
              <button type="button" className="m-press flex min-h-touch min-w-0 flex-1 items-center gap-3 text-left" disabled={!bisaAmbil(r)} onClick={() => ambil(r)} data-testid={`hp-ambil-roll-${r.roll_no}`} data-tanda={s}>
                {s === "sudah" ? <CheckCircle2 size={24} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : s === "antre" ? <CloudUpload size={24} className="shrink-0 text-kn-warning-text" aria-hidden="true" /> : <Circle size={24} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
                <span className="min-w-0 flex-1"><span className="block kn-hp-info"><b>{["dibawa", "tiba"].includes(r.keadaan) ? "" : `${r.bin || "Belum di rak"}, `}</b><span className="whitespace-nowrap">{r.roll_no}</span></span>
                  <span className="block kn-hp-support">{[r.product_name, r.lot && `lot ${r.lot}`, s === "antre" && "belum terkirim", r.potong && s === "belum" && "potong dulu", r.keadaan === "dibawa" && "dibawa ke Transit", r.keadaan === "tiba" && "sudah di Transit"].filter(Boolean).join(", ")}</span>
                  <TandaDitolak ditolak={r.ditolak} testId={`hp-ambil-tanda-${r.roll_no}`} />{!r.ditolak && <TandaQcRoll qc={r.qc} testId={`hp-ambil-qc-${r.roll_no}`} />}</span>
                <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.panjang)} {r.satuan}</span>
              </button>
              <AksiRollAmbil hp r={r} orderId={h.order_id} mati={terhentiDi.has(r.task_id)} onGalat={pl.setGalat} onBerubah={pl.segar} testId="hp-ambil-aksi" />
            </div>); })}
        </div>
      </Keadaan>
      {supervisor && barangDarurat.length > 0 && pl.belum.length > 0 && (darurat ? (
        <div className="m-card space-y-2 p-3" data-testid="hp-ambil-darurat">
          <p className="kn-hp-info">Catat jumlah tanpa memindai roll. Alasannya tersimpan di riwayat.</p>
          {barangDarurat.length > 1 && <label className="block"><span className="field-label">Barang</span><KNSelect className="kn-input-touch text-left" value={darurat.task_id} onValueChange={(v) => setDarurat((x) => ({ ...x, task_id: v }))} options={barangDarurat.map((b) => ({ value: b.task_id, label: b.product_name }))} data-testid="hp-ambil-darurat-barang" /></label>}
          <label className="block"><span className="field-label">Jumlah diambil</span><DecimalInput className="kn-input-touch" value={darurat.qty} onChange={(v) => setDarurat((x) => ({ ...x, qty: v }))} suffix={barangDarurat.find((b) => b.task_id === darurat.task_id)?.unit || ""} data-testid="hp-ambil-darurat-qty" /></label>
          <label className="block"><span className="field-label">Alasan</span><input className="kn-input-touch" value={darurat.alasan} onChange={(e) => setDarurat((x) => ({ ...x, alasan: e.target.value }))} data-testid="hp-ambil-darurat-alasan" /></label>
          <div className="flex gap-2"><Button className="btn-touch flex-1" onClick={() => setDarurat(null)}>Batal</Button>
            <Button className="btn-touch flex-1" disabled={!(parseDecimal(darurat.qty) > 0) || darurat.alasan.trim().length < 5} onClick={ambilDarurat} testId="hp-ambil-darurat-simpan">Catat</Button></div>
        </div>
      ) : <Button jenis="teks" className="btn-touch w-full" onClick={() => setDarurat({ task_id: barangDarurat[0].task_id, qty: "", alasan: "" })} testId="hp-ambil-darurat-buka">Label tidak bisa dipindai</Button>)}
      {rolls.length > 0 && can(user?.permissions, "document", "print") && <Button className="btn-touch w-full" sibuk={mencetak} onClick={cetak} testId="hp-ambil-cetak">Cetak daftar roll</Button>}
      {siap.length > 0 && boleh && (
        <TombolBawah testId="hp-ambil-bawah">
          {transit ? <Button jenis="utama" className="btn-touch btn-primary-cta" icon={ArrowRight} sibuk={pl.sibuk === "bawa"} disabled={d.aksi?.bawa?.boleh === false} onClick={bawa} testId="hp-ambil-bawa">{d.aksi?.bawa?.boleh === false ? d.aksi.bawa.sebab || "Belum bisa dibawa" : `Bawa ${siap.length} roll ke Transit`}</Button>
            : <Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} onClick={onSiapMuat} testId="hp-ambil-siap">{siap.length} roll siap dimuat</Button>}
        </TombolBawah>)}
    </Subhalaman>
  );
}
