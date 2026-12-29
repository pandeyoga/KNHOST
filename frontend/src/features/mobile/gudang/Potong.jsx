/**
 * Potong — dua pekerjaan memotong: potongan sample (pilih roll yang disarankan atau pindai roll lain) dan potongan pesanan
 * (roll induknya sudah ditentukan). Hasilnya roll baru yang langsung bisa dicetak labelnya.
 */
import { useState } from "react";
import { CheckCircle2, Printer, Scissors } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty } from "../../../utils/formatters";
import { offlinePost } from "../../../utils/offlineQueue";
import { printCutChildLabels, printSampleLabel } from "../../../utils/rollLabels";
import { rapatPotong } from "../../../utils/sampleOrder";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import { useAntrean } from "../antrean/DaftarAntrean";
import KotakPindai from "../pindai/KotakPindai";
import { samaKode } from "../pindai/usePindai";
import { Rinci, Subhalaman, TombolBawah } from "./bagian";

const teksAngka = (v) => String(v ?? "").replace(".", ",");

function Hasil({ judul, teks, rollId, cetak, onTutup }) {
  return (
    <Subhalaman judul={judul} onTutup={onTutup} testId="hp-potong-hasil">
      <div className="m-card space-y-2 p-4 text-center"><CheckCircle2 size={40} className="mx-auto text-kn-success-text" aria-hidden="true" /><p className="kn-hp-title">{teks}</p></div>
      {rollId && <PrintRfidButton rollIds={[rollId]} lastJob={null} label="Cetak label potongan" title="Cetak label potongan" className="primary-button btn-touch btn-primary-cta w-full" testId="hp-potong-cetak" />}
      <Button className="btn-touch w-full" icon={Printer} onClick={cetak} testId="hp-potong-cetak-hp">Cetak lewat HP ini</Button>
      <Button jenis="teks" className="btn-touch w-full" onClick={onTutup} testId="hp-potong-kembali">Kembali ke daftar</Button>
    </Subhalaman>
  );
}

export function PotongSample({ task, onTutup, onBerubah }) {
  const jalur = `/outbound/tasks/${task.id}/cut-sample`;
  const antre = useAntrean().some((it) => String(it.url).includes(jalur));
  const [panjang, setPanjang] = useState(teksAngka(task.quantity));
  const [roll, setRoll] = useState("");          // "" = roll yang disarankan
  const [alasan, setAlasan] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const lain = roll && !samaKode(roll, task.suggested_roll_no);
  const butuhAlasan = Boolean(lain && task.suggested_roll_id);
  const siap = (roll || task.suggested_roll_id) && parseDecimal(panjang) > 0 && (!butuhAlasan || alasan.trim().length >= 5) && !antre;
  if (hasil) {
    return <Hasil judul="Sample dipotong" rollId={hasil.child_roll_id} cetak={() => printSampleLabel(hasil)} onTutup={onTutup}
      teks={`${hasil.child_roll_no}: ${hasil.sample_potong?.teks || `${formatQty(hasil.length)} ${hasil.unit}`} dari ${hasil.cut_roll_no}`} />;
  }
  const potong = async () => {
    setSibuk(true); setGalat("");
    try {
      const actual_length = parseDecimal(panjang);
      const r = await offlinePost(`${API}${jalur}`, lain ? { epc: roll, actual_length, reason: alasan } : { roll_id: task.suggested_roll_id, actual_length },
        { label: `Potong sample ${task.order_number || ""}`.trim() });
      if (!r.queued) { setHasil(r.data.cut); onBerubah?.(); }
    } catch (e) { setGalat(apiErrorText(e, "Belum bisa dipotong.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Potong sample" onTutup={onTutup} testId={`mw-sample-actions-${task.id}`}>
      <KotakPindai testId="hp-potong-pindai" onKode={setRoll} placeholder="Pindai roll yang dipotong" label="Pindai roll yang dipotong"
        hasil={roll ? { jenis: lain && task.suggested_roll_id ? "ganda" : "cocok", teks: `Memotong ${roll}`, rinci: lain && task.suggested_roll_no ? `Bukan roll yang disarankan (${task.suggested_roll_no}); tulis alasannya.` : "" } : null} />
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title">{task.product_name || task.sku}</p>
        <Rinci isi={[["Pesanan", task.order_number], ["Pelanggan", task.customer_name], ["Jenis dan ukuran", rapatPotong(task.sample_potong?.teks) || `${formatQty(task.quantity)} ${task.unit || ""}`], ["Roll disarankan", task.suggested_roll_no || "Belum ada, pindai rollnya"], ["Gudang", task.warehouse_name]]} />
        <label className="block"><span className="field-label">Panjang yang dipotong</span><DecimalInput className="kn-input-touch" value={panjang} onChange={setPanjang} suffix={task.unit || ""} data-testid={`mw-sample-length-${task.id}`} /></label>
        {butuhAlasan && <label className="block"><span className="field-label">Kenapa memakai roll lain?</span><input className="kn-input-touch" value={alasan} onChange={(e) => setAlasan(e.target.value)} data-testid={`mw-sample-reason-${task.id}`} /></label>}
      </div>
      {antre && <p className="notice-bar warning" data-testid="hp-potong-antre">Potongan ini tersimpan di HP dan dikirim begitu sinyal kembali.</p>}
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-potong-galat" />
      <TombolBawah testId="hp-potong-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Scissors} disabled={!siap} sibuk={sibuk} onClick={potong} testId={`mw-sample-cut-suggested-${task.id}`}>
        Potong {panjang ? `${panjang} ${task.unit || ""}` : ""}</Button></TombolBawah>
    </Subhalaman>
  );
}

export function PotongRoll({ baris, onTutup, onBerubah }) {
  const satuan = baris.unit || "";
  const [f, setF] = useState({ panjang: teksAngka(baris.qty), susut: "", alasan: "" });
  const [cocok, setCocok] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const isi = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  if (hasil) {
    return <Hasil judul="Roll dipotong" rollId={hasil.id} cetak={() => printCutChildLabels([hasil])} onTutup={onTutup} teks={`${hasil.roll_no}: ${formatQty(hasil.length_remaining)} ${hasil.unit || satuan} dari ${baris.roll_no}`} />;
  }
  const pindai = (kode) => setCocok(samaKode(kode, baris.roll_no) ? { jenis: "cocok", teks: `${baris.roll_no} benar` } : { jenis: "gagal", teks: `${kode} bukan roll ini`, rinci: `Yang dipotong ${baris.roll_no}.` });
  const potong = async () => {
    const panjang = parseDecimal(f.panjang); const susut = parseDecimal(f.susut) || 0;
    if (!(await askConfirm({ title: `Potong ${baris.roll_no}?`, message: `Dibuat roll baru ${formatQty(panjang)} ${satuan}${baris.order_number ? ` untuk ${baris.order_number}` : ""}. Potongan tidak bisa dibatalkan.`, confirmLabel: "Potong" }))) return;
    setSibuk(true); setGalat("");
    try {
      const r = await axios.post(`${API}/inventory/rolls/${baris.roll_id}/reservations/${baris.reservation_id}/cut`, { actual_length: panjang, waste: susut, waste_reason: f.alasan.trim() });
      setHasil(r.data.child); onBerubah?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum bisa dipotong.")); } finally { setSibuk(false); }
  };
  return (
    <Subhalaman judul="Potong roll" onTutup={onTutup} testId="hp-potong-roll">
      <KotakPindai testId="hp-potong-pindai" onKode={pindai} hasil={cocok} />
      <div className="m-card space-y-3 p-3">
        <p className="kn-hp-title">{baris.product_name || baris.roll_no}</p>
        <Rinci isi={[["Roll", baris.roll_no], ["Panjang roll", `${formatQty(baris.parent_length)} ${satuan}`], ["Pesanan", baris.order_number], ["Lot", baris.lot]]} />
        <label className="block"><span className="field-label">Panjang yang dipotong</span><DecimalInput className="kn-input-touch" value={f.panjang} onChange={isi("panjang")} suffix={satuan} data-testid="hp-potong-panjang" /></label>
        <label className="block"><span className="field-label">Sisa terbuang (kosongkan bila tidak ada)</span><DecimalInput className="kn-input-touch" value={f.susut} onChange={isi("susut")} suffix={satuan} data-testid="hp-potong-susut" /></label>
        {parseDecimal(f.susut) > 0 && <label className="block"><span className="field-label">Kenapa terbuang?</span><input className="kn-input-touch" value={f.alasan} onChange={(e) => isi("alasan")(e.target.value)} data-testid="hp-potong-alasan" /></label>}
      </div>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-potong-galat" />
      <TombolBawah testId="hp-potong-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={Scissors} disabled={!(parseDecimal(f.panjang) > 0)} sibuk={sibuk} onClick={potong} testId="hp-potong-simpan">Potong {f.panjang} {satuan}</Button></TombolBawah>
    </Subhalaman>
  );
}
