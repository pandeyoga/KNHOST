/**
 * Ambil — mengambil roll untuk satu barang pesanan. Pindai labelnya, atau ketuk barisnya: satu ketukan = satu roll tercatat dan
 * barisnya langsung bertanda. Kotak pindai menempel di atas, jadi hasilnya terlihat tanpa menggulir.
 */
import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Circle, CloudUpload, Scissors, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import JendelaKendala, { terhenti } from "../../manager/JendelaKendala";
import { rincianKirim } from "../../wms/SaringanKerja";
import { TandaQcRoll } from "../../../components/QcStatusBadge";
import KabarQc, { KabarVersi } from "../../wms/outbound/KabarQc";   // GQ-1
import AksiRollAmbil from "../../wms/muat/AksiRollAmbil";
import { TahanUbahNote } from "../../wms/OutboundScanBadges";
import RollDitolak, { TandaDitolak, dariDaftar } from "../../wms/RollDitolak";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import { ChipSaring, Keadaan, Kemajuan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const urutRak = (a, b) => String(a.bin_code || a.location_code || "~").localeCompare(String(b.bin_code || b.location_code || "~")) || String(a.roll_no).localeCompare(String(b.roll_no));

export default function Ambil({ task, user, kodeAwal, onTutup, onBerubah, onMuat, onPotong }) {
  const daftar = useMuat(`/outbound/tasks/${task.id}/pick-list`, { topik: LIVE_TOPICS_WMS.pickList });
  const [bagian, setBagian] = useState("belum");
  const [barusan, setBarusan] = useState([]);   // roll yang diambil di layar ini tetap tampil di tempatnya
  const [galat, setGalat] = useState("");
  const [putus, setPutus] = useState(false);
  const [darurat, setDarurat] = useState(null);   // { qty, alasan }
  const rolls = daftar.data?.rolls || [];
  const potong = daftar.data?.pending_cuts || [];
  const satuan = task.unit || daftar.data?.unit || "";
  const jalur = `/outbound/tasks/${task.id}/scan-pick`;
  const bisa = task.status !== "escalated";
  const pindai = usePindai({
    sudah: (kode) => { const r = rolls.find((x) => samaKode(x.roll_no, kode) || x.id === kode); return r && (r.picked || barusan.includes(r.id)) ? `${r.roll_no} sudah diambil` : ""; },
    cocokAntre: (it) => (String(it.url).includes(jalur) ? it.params?.roll_id : ""),
    kirim: (kode) => ({ url: `${API}${jalur}`, params: { roll_id: kode }, label: `Ambil roll ${kode}` }),
    berhasil: (d, kode) => {
      const id = d?.scan_log?.length ? d.scan_log[d.scan_log.length - 1].roll_id : "";
      const r = rolls.find((x) => x.id === id || samaKode(x.roll_no, kode));
      setBarusan((x) => [...x, id || r?.id].filter(Boolean));
      daftar.muat({ quiet: true }); onBerubah?.();
      const sisa = rolls.filter((x) => !x.picked && !barusan.includes(x.id) && x.id !== (id || r?.id)).length;
      return { teks: `${r?.roll_no || kode} diambil`, rinci: sisa ? `Sisa ${sisa} roll` : "Semua roll sudah diambil" };
    },
  });
  const sudahAwal = useRef(false);
  useEffect(() => { if (kodeAwal && daftar.data && !sudahAwal.current) { sudahAwal.current = true; pindai.terima(kodeAwal); } }, [kodeAwal, daftar.data]);   // eslint-disable-line react-hooks/exhaustive-deps

  const tanda = (r) => (r.picked || barusan.includes(r.id) ? "sudah" : pindai.belumTerkirim(r.roll_no) ? "antre" : "belum");
  const nSudah = rolls.filter((r) => tanda(r) !== "belum").length;
  const tampil = [...rolls].sort(urutRak).filter((r) => (bagian === "belum" ? !r.picked || barusan.includes(r.id) : r.picked || barusan.includes(r.id)));
  const lapor = async () => {
    const reason = await askReason({ title: "Ada roll yang tidak ketemu?", message: "Pengambilan barang ini berhenti dulu sampai Admin Gudang memutuskan gantinya.",
      reasonLabel: "Roll mana dan kenapa?", confirmLabel: "Laporkan" });
    if (!reason) return;
    setGalat("");
    try { await axios.post(`${API}/outbound/tasks/${task.id}/escalate`, null, { params: { reason } }); notifySuccess("Diteruskan ke Admin Gudang"); onBerubah?.(); onTutup(); }
    catch (e) { setGalat(apiErrorText(e, "Laporan belum terkirim.")); }
  };
  const ambilDarurat = async () => {
    setGalat("");
    try {
      await axios.post(`${API}${jalur}`, null, { params: { actual_qty: parseDecimal(darurat.qty) || 0, reason: darurat.alasan } });
      notifySuccess(`${formatQty(darurat.qty)} ${satuan} dicatat tanpa pindai`); setDarurat(null); daftar.muat({ quiet: true }); onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum tercatat.")); }
  };

  return (
    <Subhalaman judul="Ambil barang" onTutup={onTutup} testId="hp-ambil">
      {bisa && !task.tahan_ubah && <KotakPindai testId="hp-ambil-pindai" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />}
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title">{task.product_name || task.sku}</p>
        <Rinci isi={[["Pesanan", task.order_number], ["Pelanggan", task.customer_name], ["Gudang", task.warehouse_name], ...rincianKirim(task)]} />
        <Kemajuan sudah={task.picked_qty} total={task.quantity} satuan={satuan} rinci={rolls.length ? `${nSudah} dari ${rolls.length} roll` : ""} testId="hp-ambil-kemajuan" />
      </div>
      <TahanUbahNote task={task} testId="hp-ambil-tahan-ubah" />
      {!bisa && <p className="notice-bar" data-testid={`mw-outbound-escalated-${task.id}`}>Menunggu keputusan Admin Gudang. Barang ini belum bisa diambil.</p>}
      {!bisa && (
        <div className="m-card space-y-3 p-3" data-testid="hp-ambil-kendala">
          <Rinci isi={[["Yang terjadi", task.escalation?.reason], ["Dilaporkan", task.escalation?.escalated_by]]} />
          {can(user?.permissions, "wms", "approve") && !terhenti(task) && <Button jenis="utama" className="btn-touch btn-primary-cta w-full" onClick={() => setPutus(true)} testId="hp-ambil-putuskan">Putuskan</Button>}
        </div>
      )}
      {putus && <JendelaKendala task={{ ...task, task_type: "outbound" }} onClose={() => setPutus(false)} onSelesai={() => { setPutus(false); daftar.muat({ quiet: true }); onBerubah?.(); }} />}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-ambil-galat" />
      <KabarVersi versi={daftar.data?.tugas?.versi_warna} testId="hp-ambil-versi" />
      <KabarQc qc={daftar.data?.qc} testId="hp-ambil-qc" />
      <RollDitolak hp rolls={dariDaftar(rolls)} orderId={task.order_id} onBerubah={() => { daftar.muat({ quiet: true }); onBerubah?.(); }} testId="hp-ambil-ditolak" />
      {potong.length > 0 && (
        <div className="notice-bar warning space-y-2" data-testid="hp-ambil-potong">
          <p className="flex items-start gap-2"><Scissors size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>Potong dulu: {potong.map((c) => `${formatQty(c.qty)} ${satuan} dari ${c.roll_no}`).join(", ")}.</span></p>
          <Button className="btn-touch w-full" icon={Scissors} onClick={onPotong} testId="hp-ambil-ke-potong">Buka daftar potong</Button></div>
      )}
      <Keadaan muat={daftar} apa="roll yang diambil" jumlah={rolls.length} kosong="Belum ada roll yang disiapkan untuk barang ini." testId="hp-ambil-roll">
        <ChipSaring testId="hp-ambil-bagian" nilai={bagian} onPilih={setBagian} pilihan={[
          { key: "belum", label: "Belum diambil", n: rolls.length - nSudah }, { key: "sudah", label: "Sudah", n: nSudah }]} />
        <div className="m-card px-3" data-testid="hp-ambil-rolls">
          {tampil.length === 0 && <EmptyState compact title={bagian === "belum" ? "Semua roll sudah diambil." : "Belum ada yang diambil."} testId="hp-ambil-kosong" />}
          {tampil.map((r) => { const s = tanda(r); const tahan = r.ditolak && !r.ditolak.izin; return (
            <div key={r.id} className="m-list-row min-h-touch">
            <button type="button" className="m-press flex min-h-touch min-w-0 flex-1 items-center gap-3 text-left" disabled={!bisa || s !== "belum" || Boolean(tahan)} onClick={() => pindai.terima(r.roll_no)}
              data-testid={`hp-ambil-roll-${r.roll_no}`} data-tanda={s}>
              {s === "sudah" ? <CheckCircle2 size={24} className="shrink-0 text-kn-success-text" aria-hidden="true" /> : s === "antre" ? <CloudUpload size={24} className="shrink-0 text-kn-warning-text" aria-hidden="true" />
                : <Circle size={24} className="shrink-0 text-kn-text-2" aria-hidden="true" />}
              <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span>
                <span className="block kn-hp-support">{[(r.bin_code || r.location_code) ? `rak ${r.bin_code || r.location_code}` : "belum punya rak", r.lot && `lot ${r.lot}`, s === "antre" && "belum terkirim"].filter(Boolean).join(" · ")}</span>
                <TandaDitolak ditolak={r.ditolak} testId={`hp-ambil-tanda-${r.roll_no}`} />{!r.ditolak && <TandaQcRoll qc={r.qc} testId={`hp-ambil-qc-${r.roll_no}`} />}</span>
              <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_remaining)} {r.unit || satuan}</span>
            </button>
              <AksiRollAmbil hp r={r} task={task} satuan={satuan} onGalat={setGalat} onBerubah={() => { daftar.muat({ quiet: true }); onBerubah?.(); }} testId="hp-ambil-aksi" />
            </div>); })}
        </div>
      </Keadaan>
      {bisa && nSudah < rolls.length && <Button className="btn-touch w-full" onClick={lapor} testId="hp-ambil-lapor">Roll tidak ketemu</Button>}
      {bisa && can(user?.permissions, "wms", "approve") && (darurat ? (
        <div className="m-card space-y-2 p-3" data-testid={`mw-pick-emergency-${task.id}`}>
          <p className="kn-hp-info">Catat jumlah tanpa memindai roll. Alasannya tersimpan di riwayat.</p>
          <label className="block"><span className="field-label">Jumlah diambil</span><DecimalInput className="kn-input-touch" value={darurat.qty} onChange={(v) => setDarurat((x) => ({ ...x, qty: v }))} suffix={satuan} data-testid="hp-ambil-darurat-qty" /></label>
          <label className="block"><span className="field-label">Alasan</span><input className="kn-input-touch" value={darurat.alasan} onChange={(e) => setDarurat((x) => ({ ...x, alasan: e.target.value }))} data-testid="hp-ambil-darurat-alasan" /></label>
          <div className="flex gap-2"><Button className="btn-touch flex-1" onClick={() => setDarurat(null)}>Batal</Button>
            <Button className="btn-touch flex-1" disabled={!(parseDecimal(darurat.qty) > 0) || darurat.alasan.trim().length < 5} onClick={ambilDarurat} testId="hp-ambil-darurat-simpan">Catat</Button></div>
        </div>
      ) : <Button jenis="teks" className="btn-touch w-full" onClick={() => setDarurat({ qty: "", alasan: "" })} testId={`mw-pick-emergency-toggle-${task.id}`}>Label tidak bisa dipindai</Button>)}
      {task.order_id && (
        <div className="m-card flex items-center gap-2 p-3" data-testid="hp-ambil-surat"><span className="min-w-0 flex-1 kn-hp-info">Surat pengambilan barang</span>
          <DocumentActionsBar docType="picking_list" sourceId={task.order_id} number={task.order_number} label="Surat Pengambilan Barang" currentUser={user} compact autoCheckSignature={false} hideWhatsapp hideEsign /></div>)}
      {bisa && (Number(task.picked_qty) || 0) - (Number(task.shipped_qty) || 0) > 0 && (
        <TombolBawah testId="hp-ambil-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Truck} onClick={onMuat} testId="hp-ambil-muat">
          {nSudah >= rolls.length ? "Lanjut muat" : `Muat ${nSudah} roll dulu`}</Button></TombolBawah>
      )}
    </Subhalaman>
  );
}
