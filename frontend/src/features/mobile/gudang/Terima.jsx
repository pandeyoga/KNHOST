/**
 * Terima — menerima satu barang dari PO, roll demi roll: pindai label pemasok, atau ketik panjangnya bila labelnya tidak bisa
 * dibaca. Tiap roll langsung tersimpan; "Selesai terima" memasukkannya ke stok dan menawarkan cetak label dan rak.
 */
import { useState } from "react";
import { CheckCircle2, MapPin, Plus, Printer } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askChoice, askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import useDomainEnums from "../../../hooks/useDomainEnums";
import useReceivingMode from "../../../hooks/useReceivingMode";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { batalkanTerima, selesaiDihitung } from "../../../services/hitungLantai";
import { offlinePost } from "../../../utils/offlineQueue";
import { printInboundRollLabels } from "../../../utils/rollLabels";
import JendelaKendala from "../../manager/JendelaKendala";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import InspectionRequestToggle from "../../wms/inbound/InspectionRequestToggle";
import { InboundActions, ReprintRollButton } from "../MobileTaskActions";
import KotakPindai from "../pindai/KotakPindai";
import usePindai from "../pindai/usePindai";
import { Judul, Keadaan, Kemajuan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const BISA = ["waiting_goods", "pending", "receiving", "in_progress", "qc_check"];
const jumlahRoll = (r) => Number(r.measure_confirmed ? (r.actual_task_qty ?? r.declared_task_qty) : r.declared_task_qty) || 0;
const KOSONG = { ukuran: "", lot: "", nomor: "", grade: "A" };

function Hasil({ task, hasil, buka, onTutup }) {
  const rolls = hasil.rolls;
  return (
    <Subhalaman judul="Barang diterima" onTutup={onTutup} testId="hp-terima-hasil">
      <div className="m-card space-y-2 p-4 text-center">
        <CheckCircle2 size={40} className="mx-auto text-kn-success-text" aria-hidden="true" />
        <p className="kn-hp-title">{rolls.length} roll {task.product_name} masuk {hasil.karantina ? "ke tempat tunggu periksa" : "stok"}</p>
        <p className="kn-hp-support">{rolls.slice(0, 6).map((r) => r.roll_no).join(", ")}{rolls.length > 6 ? `, dan ${rolls.length - 6} lagi` : ""}</p>
      </div>
      {hasil.peringatan.map((p) => <p key={p} className="notice-bar warning">{p}</p>)}
      {hasil.karantina && <p className="notice-bar" data-testid="hp-terima-tunggu">Sesudah lolos periksa, roll ini muncul di Lokasi Rak.</p>}
      <Button jenis={hasil.karantina ? "biasa" : "utama"} className={`btn-touch w-full ${hasil.karantina ? "" : "btn-primary-cta"}`} icon={MapPin} onClick={() => buka("rak", { rolls, dari: task.po_number || task.product_name })} testId="hp-terima-ke-rak">
        {hasil.karantina ? "Taruh di rak pemeriksaan" : "Taruh di rak"}</Button>
      <PrintRfidButton source={`grn:${task.id}`} rollIds={rolls.map((r) => r.id)} lastJob={null} className="secondary-button btn-touch w-full" testId="hp-terima-cetak" label="Cetak label roll"
        title="Cetak label roll hasil penerimaan" />
      <Button className="btn-touch w-full" icon={Printer} onClick={() => printInboundRollLabels(task, rolls)} testId="hp-terima-cetak-hp">Cetak lewat HP ini</Button>
      <Button jenis="teks" className="btn-touch w-full" onClick={onTutup} testId="hp-terima-selesai">Kembali ke daftar</Button>
    </Subhalaman>
  );
}

/** Roll tanpa label pemasok diberi penanda sendiri, bukan nomor urut: satu PO bisa berisi beberapa barang, roll bisa dibatalkan, dan
 *  dua HP bisa menerima bersamaan. Penanda kembar dibaca server sebagai roll yang sama. */
const penandaRoll = (po) => `${po}-T${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5).padEnd(3, "0")}`.toUpperCase();
const labelPemasok = (r) => (/-T[0-9A-Z]{8,}$/.test(r?.supplier_roll_no || "") ? "" : r?.supplier_roll_no || "");

export default function Terima({ task, user, buka, onTutup, onBerubah }) {
  const { isGrn } = useReceivingMode();
  const { options: pilihanEnum } = useDomainEnums();
  const [f, setF] = useState(KOSONG);
  const [rinci, setRinci] = useState(false);
  const [lain, setLain] = useState(false);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const [putus, setPutus] = useState(false);
  const bisa = BISA.includes(task.status);
  const lewatSuratJalan = isGrn(task.entity_id) && !task.legacy_in_flight;
  const tunggu = task.status === "escalated";   // menunggu keputusan: roll yang sudah datang tetap terlihat
  const daftar = useMuat((bisa || tunggu) && !lewatSuratJalan ? `/inbound/tasks/${task.id}/scanned-rolls` : "", { topik: ["inbound"] });
  const rolls = daftar.data?.rolls || [];
  const kg = String(task.unit || "").toLowerCase() === "kg";
  const satuan = kg ? "kg" : task.unit || "yard";
  const jalur = `/inbound/tasks/${task.id}/scan-label`;
  const segarkan = () => { daftar.muat({ quiet: true }); onBerubah?.(); };
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).includes(jalur) ? it.data?.manual?.supplier_roll_no || it.data?.raw : ""),
    kirim: (kode, manual) => ({ url: `${API}${jalur}`, data: manual ? { raw: "", manual } : { raw: kode }, label: `Terima roll ${task.product_name || ""} ${manual ? `${f.ukuran} ${satuan}` : kode}`.trim() }),
    nama: (_k, manual) => (manual?.reason === "no_barcode" ? `Roll ${formatQty(manual.declared_weight_kg ?? manual.declared_length)} ${satuan}` : ""),
    berhasil: (d) => { segarkan(); return { teks: `${d.roll.roll_no} tercatat`, rinci: `${formatQty(jumlahRoll(d.roll))} ${satuan}${labelPemasok(d.roll) ? ` · label ${labelPemasok(d.roll)}` : ""}` }; },
    gagal: (e, kode) => {
      const c = e.response?.data?.detail?.code;
      if (c === "DUPLICATE") return { jenis: "ganda", teks: `${kode} sudah diterima`, rinci: "Tidak dihitung dua kali." };
      if (["UNDECODABLE", "NO_ROLL_NO", "NO_QTY"].includes(c)) return { jenis: "gagal", teks: "Label ini tidak terbaca", rinci: "Ukur rollnya, lalu ketik panjangnya di bawah." };
      return null;
    },
  });

  if (hasil) return <Hasil task={task} hasil={hasil} buka={buka} onTutup={onTutup} />;
  const sudah = Number(task.received_qty) || 0;
  const target = Number(task.expected_qty) || 0;
  const ukuran = parseDecimal(f.ukuran);
  const menunggu = pindai.antre.length;
  const tambah = async () => {
    const nomor = f.nomor.trim() || penandaRoll(task.po_number || "ROLL");
    const r = await pindai.terima(nomor, { supplier_roll_no: nomor, ...(kg ? { declared_weight_kg: ukuran } : { declared_length: ukuran, length_unit: satuan }),
      lot: f.lot.trim(), reason: f.nomor.trim() ? "label_unreadable" : "no_barcode", tanpa_label: !f.nomor.trim() });
    if (!r) return;
    setF((x) => ({ ...KOSONG, lot: x.lot, grade: x.grade }));
    if (r.roll && f.grade !== (r.roll.grade || "A")) {
      await axios.post(`${API}/inbound/rolls/${r.roll.id}/confirm-measure`, { ...(kg ? { actual_weight_kg: ukuran } : { actual_length: r.roll.length_initial }), grade: f.grade }).then(segarkan)
        .catch((e) => setGalat(apiErrorText(e, "Grade belum tersimpan.")));
    }
  };
  const ubahRoll = async (r) => {
    const pilih = await askChoice({ title: r.roll_no, message: `${formatQty(jumlahRoll(r))} ${satuan}`, choices: [
      { key: "hapus", label: "Batalkan roll ini", description: "Salah pindai atau salah ketik panjang.", danger: true }] });
    if (pilih !== "hapus") return;
    setGalat("");
    try { await batalkanTerima(r.id); notifySuccess(`${r.roll_no} dibatalkan`); segarkan(); }
    catch (e) { setGalat(apiErrorText(e, "Belum bisa dibatalkan.")); }
  };
  const selesai = async () => {
    setSibuk(true); setGalat("");
    try {
      const r = await selesaiDihitung((isi) => offlinePost(`${API}/inbound/tasks/${task.id}/complete`, { rolls: [], ...isi }, { label: `Selesai terima ${task.product_name || ""}`.trim() }), batalkanTerima);
      if (r.queued) { notifySuccess("Tersimpan di HP", "Diselesaikan begitu sinyal kembali."); onTutup(); return; }
      const dibuat = (r.data.created_rolls || []).map((x) => ({ ...x, warehouse_id: task.warehouse_id, product_id: task.product_id, product_name: task.product_name, length_remaining: x.length }));
      setHasil({ rolls: dibuat, karantina: r.data.status === "qc_pending" || dibuat.some((x) => x.status === "quarantine"), peringatan: r.data.placement_warnings || [] });
      onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Penerimaan belum bisa diselesaikan.")); } finally { setSibuk(false); }
  };
  const kurang = async () => {
    const reason = await askReason({ title: "Barang yang datang tidak sesuai?", message: `Baru ${formatQty(sudah)} dari ${formatQty(target)} ${satuan}. Admin Gudang yang memutuskan lanjutannya.`,
      reasonLabel: "Apa yang terjadi?", confirmLabel: "Minta keputusan" });
    if (!reason) return;
    setGalat("");
    try { await axios.post(`${API}/inbound/tasks/${task.id}/escalate`, { reason }); notifySuccess("Diteruskan ke Admin Gudang"); onBerubah?.(); onTutup(); }
    catch (e) { setGalat(apiErrorText(e, "Belum terkirim.")); }
  };
  const penuh = target > 0 && sudah >= target;
  // "Siap diselesaikan" walau jumlahnya belum penuh = sudah diputus: boleh selesai, dan roll susulan tetap bisa ditambah.
  const bolehSelesai = penuh || (task.status === "qc_check" && sudah > 0);
  // Penerimaan yang sudah berjalan dengan jumlah saja (tanpa roll) diteruskan dengan cara yang sama sampai selesai.
  const jumlahSaja = bisa && !lewatSuratJalan && Boolean(daftar.data) && rolls.length === 0 && sudah > 0;
  const perRoll = bisa && !lewatSuratJalan && !jumlahSaja;

  return (
    <Subhalaman judul="Terima barang" onTutup={onTutup} testId="hp-terima">
      {perRoll && !penuh && (
        <KotakPindai testId="hp-terima-pindai" label="Pindai label pemasok" placeholder="Pindai label pemasok" terus onKode={pindai.terima} sibuk={pindai.sibuk} hasil={pindai.hasil} />
      )}
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title">{task.product_name || task.sku}</p>
        <Rinci isi={[["PO", task.po_number], ["Pemasok", task.supplier_name], ["Gudang", task.warehouse_name]]} />
        <Kemajuan sudah={sudah} total={target} satuan={satuan} testId="hp-terima-kemajuan"
          rinci={task.expected_rolls ? `${rolls.length} dari ${task.expected_rolls} roll` : `${rolls.length} roll`} />
        {menunggu > 0 && <p className="kn-hp-support text-kn-warning-text" data-testid="hp-terima-antre">{menunggu} roll belum terkirim dari HP ini</p>}
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-terima-galat" />
      {lewatSuratJalan && (
        <div className="m-card space-y-3 p-3"><p className="kn-hp-info">Barang PT ini diterima lewat surat jalan: foto suratnya, cek bacaannya, lalu hitung roll.</p>
          <Button jenis="utama" className="btn-touch btn-primary-cta w-full" onClick={() => buka("surat-jalan")} testId={`mw-inbound-grn-${task.id}`}>Buka kedatangan barang</Button></div>
      )}
      {!bisa && <p className="notice-bar" data-testid={`mw-inbound-locked-${task.id}`}>{tunggu ? "Menunggu keputusan Admin Gudang." : "Barang ini sudah diterima dan menunggu pemeriksa mutu."}</p>}
      {tunggu && (
        <div className="m-card space-y-3 p-3" data-testid="hp-terima-kendala">
          <Rinci isi={[["Yang terjadi", task.escalation?.reason], ["Dilaporkan", task.escalation?.escalated_by]]} />
          {can(user?.permissions, "wms", "approve") && <Button jenis="utama" className="btn-touch btn-primary-cta w-full" onClick={() => setPutus(true)} testId="hp-terima-putuskan">Putuskan</Button>}
        </div>
      )}
      {putus && <JendelaKendala task={{ ...task, task_type: "inbound" }} onClose={() => setPutus(false)} onSelesai={() => { setPutus(false); segarkan(); }} />}
      {perRoll && !penuh && (
        <form className="m-card space-y-3 p-3" onSubmit={(e) => { e.preventDefault(); if (ukuran > 0) tambah(); }} data-testid="hp-terima-ketik">
          <Judul>Tanpa label pemasok</Judul>
          <div className="flex items-end gap-2">
            <label className="min-w-0 flex-1"><span className="field-label">{kg ? "Berat roll (kg)" : `Panjang roll (${satuan})`}</span>
              <DecimalInput className="kn-input-touch" value={f.ukuran} onChange={(v) => setF((x) => ({ ...x, ukuran: v }))} suffix={satuan} data-testid="hp-terima-ukuran" /></label>
            <Button type="submit" className="btn-touch shrink-0" icon={Plus} disabled={!(ukuran > 0)} sibuk={pindai.sibuk} testId="hp-terima-tambah">Tambah</Button>
          </div>
          <Button jenis="teks" className="btn-touch !justify-start" aria-expanded={rinci} onClick={() => setRinci((x) => !x)} testId="hp-terima-rinci">{rinci ? "Tutup rincian" : "Isi lot, grade, nomor label"}</Button>
          {rinci && (
            <div className="grid grid-cols-2 gap-2">
              <label><span className="field-label">Lot</span><input className="kn-input-touch" value={f.lot} onChange={(e) => setF((x) => ({ ...x, lot: e.target.value }))} data-testid="hp-terima-lot" /></label>
              <label><span className="field-label">Grade</span><KNSelect className="kn-input-touch text-left" value={f.grade} onValueChange={(v) => setF((x) => ({ ...x, grade: v }))} options={pilihanEnum("grade")} data-testid="hp-terima-grade" /></label>
              <label className="col-span-2"><span className="field-label">Nomor roll di label pemasok</span><input className="kn-input-touch" value={f.nomor} onChange={(e) => setF((x) => ({ ...x, nomor: e.target.value }))} data-testid="hp-terima-nomor" /></label>
            </div>
          )}
        </form>
      )}
      {(perRoll || (tunggu && !lewatSuratJalan)) && (
        <Keadaan muat={daftar} apa="roll" testId="hp-terima-roll">
          {rolls.length > 0 && (
            <div className="m-card px-3" data-testid="hp-terima-rolls">
              {[...rolls].reverse().map((r) => (
                <button key={r.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" disabled={!perRoll} onClick={() => ubahRoll(r)} data-testid={`hp-terima-roll-${r.id}`}>
                  <CheckCircle2 size={20} className="shrink-0 text-kn-success-text" aria-hidden="true" />
                  <span className="min-w-0 flex-1"><span className="block kn-hp-info">{r.roll_no}</span><span className="block kn-hp-support">{[labelPemasok(r) && `label ${labelPemasok(r)}`, r.supplier_lot && `lot ${r.supplier_lot}`, `grade ${r.grade || "A"}`].filter(Boolean).join(" · ")}</span></span>
                  <b className="shrink-0 tabular-nums kn-hp-info">{formatQty(jumlahRoll(r))} {satuan}</b>
                </button>
              ))}
            </div>
          )}
        </Keadaan>
      )}
      {(jumlahSaja || (perRoll && !penuh && rolls.length === 0)) && (
        <>
          {!jumlahSaja && <Button jenis="teks" className="btn-touch w-full" aria-expanded={lain} onClick={() => setLain((x) => !x)} testId="hp-terima-cara-lain">{lain ? "Tutup" : "Surat jalan memakai satuan lain?"}</Button>}
          {(lain || jumlahSaja) && <div className="m-card p-3"><InboundActions task={task} onDone={segarkan} onCompleted={(r) => setHasil({ rolls: r.rolls || [], peringatan: r.warnings || [], karantina: false })} /></div>}
        </>
      )}
      {!lain && !jumlahSaja && <InspectionRequestToggle task={task} onTaskUpdated={() => onBerubah?.()} touch />}
      {!lain && !jumlahSaja && <ReprintRollButton task={task} />}
      {perRoll && !lain && (penuh || sudah > 0) && (
        <TombolBawah testId="hp-terima-bawah">
          {bolehSelesai ? <Button jenis="utama" className="btn-touch btn-primary-cta" sibuk={sibuk} disabled={menunggu > 0} onClick={selesai} testId="hp-terima-tutup">Selesai terima {rolls.length || ""} roll</Button>
            : <Button className="btn-touch" onClick={kurang} testId="hp-terima-kurang">Barang kurang, minta keputusan</Button>}
        </TombolBawah>
      )}
    </Subhalaman>
  );
}
