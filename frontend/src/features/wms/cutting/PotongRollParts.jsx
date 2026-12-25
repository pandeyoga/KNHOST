/** Bagian potong roll pesanan (WM-02): isian potong satu reservasi, dan cek label satu roll anak. Data: `usePotongRoll`. */
import { useState } from "react";
import { Printer } from "lucide-react";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty } from "../../../utils/formatters";
import { printCutChildLabels } from "../../../utils/rollLabels";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";   // Paket B — label RFID roll anak hasil potong
import { sumberPotong } from "./usePotongRoll";

const Label = ({ teks, children }) => <label className="block"><span className="mb-1 block text-fs-13 font-semibold">{teks}</span>{children}</label>;

export function FormPotong({ it, potong, onSelesai }) {
  const [f, setF] = useState({});
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const id = it.reservation_id;
  return (
    <div className="grid gap-4" data-testid={`pending-cut-${id}`}>
      <p className="text-fs-14">Potong <b>{formatQty(it.qty)} {it.unit}</b> dari roll <b>{it.roll_no}</b> ({formatQty(it.parent_length)} {it.unit})
        {it.order_number && <span data-testid={`pending-cut-so-${id}`}> untuk {it.order_number}</span>}.</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Label teks="Panjang sebenarnya, kosong bila sama">
          <DecimalInput data-testid={`pending-cut-actual-${id}`} className="field w-full" suffix={it.unit || ""} placeholder={formatQty(it.qty)} value={f.actual ?? ""} onChange={set("actual")} />
        </Label>
        <Label teks="Susut terbuang">
          <DecimalInput data-testid={`pending-cut-waste-${id}`} className="field w-full" suffix={it.unit || ""} placeholder="0" value={f.waste ?? ""} onChange={set("waste")} />
        </Label>
      </div>
      {Number(parseDecimal(String(f.waste ?? "")) || 0) > 0 && (
        <Label teks="Alasan susut, wajib bila di atas batas">
          <input data-testid={`pending-cut-waste-reason-${id}`} className="field" placeholder="Contoh: ujung kain sobek" value={f.waste_reason ?? ""} onChange={(e) => set("waste_reason")(e.target.value)} />
        </Label>
      )}
      <div className="flex justify-end">
        <Button jenis="utama" sibuk={potong.busy} testId={`pending-cut-confirm-${id}`} onClick={async () => { if (await potong.cut(it, f)) onSelesai?.(); }}>Konfirmasi potong</Button>
      </div>
    </div>
  );
}

/** Tombol cetak label satu roll anak: label biasa dan label RFID (dengan cetakan terakhirnya). */
export function CetakRollAnak({ k, potong }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button kecil icon={Printer} testId={`label-print-btn-${k.id}`} onClick={() => printCutChildLabels([k])}>Cetak label</Button>
      <PrintRfidButton source={sumberPotong(k)} rollIds={[k.id]} testId={`cut-print-rfid-${k.id}`} label="Label RFID" className="secondary-button btn-sm"
        lastJob={potong.lastJobs.byRoll[k.id] || null} onCreated={potong.loadLastJobs} title={`Cetak label RFID ${k.roll_no}`} />
    </span>
  );
}

/** Gudang tanpa RFID mencocokkan roll anak lewat pindai label; gudang ber-RFID lewat sesi cek tag. */
export function CekLabelRoll({ k, potong, onSelesai }) {
  const [kode, setKode] = useState("");
  const cek = async () => { if (await potong.verify(k, kode)) onSelesai?.(); };
  return (
    <div className="flex items-center gap-2">
      <input data-testid={`label-scan-input-${k.id}`} className="field !w-44" aria-label={`Kode label ${k.roll_no}`} placeholder="Pindai atau ketik no. roll"
        value={kode} onChange={(e) => setKode(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && kode) cek(); }} />
      <Button kecil testId={`label-verify-btn-${k.id}`} disabled={potong.busy || !kode} onClick={cek}>Cek label</Button>
    </div>
  );
}

/** Tawaran cetak label untuk roll yang baru saja dipotong. */
export function LabelRollTerakhir({ potong }) {
  const anak = potong.lastChild;
  if (!anak) return null;
  return (
    <div className="mb-2 flex flex-wrap items-center gap-2 text-fs-13" data-testid="pending-cuts-msg">
      <span>Roll baru <b>{anak.roll_no}</b> belum berlabel.</span>
      <Button kecil icon={Printer} testId="cut-print-label-btn" onClick={() => printCutChildLabels([anak])}>Cetak label</Button>
      <Button kecil jenis="teks" onClick={() => potong.setLastChild(null)}>Tutup</Button>
    </div>
  );
}

/** Cetak label banyak roll anak sekaligus. */
export function CetakSemuaAnak({ potong }) {
  const { kids, srcKey, lastJobs, loadLastJobs } = potong;
  if (kids.length < 2) return null;
  const satuInduk = srcKey && !srcKey.includes(",") ? srcKey : "";
  return (
    <>
      <PrintRfidButton source={satuInduk} rollIds={kids.map((k) => k.id)} testId="cut-print-rfid-all" className="secondary-button btn-sm"
        lastJob={satuInduk ? lastJobs.bySource[satuInduk] || null : null} onCreated={loadLastJobs} label={`Label RFID semua (${kids.length})`}
        title="Cetak label RFID semua roll hasil potong" />
      <Button kecil icon={Printer} testId="label-print-all-btn" onClick={() => printCutChildLabels(kids)}>Cetak semua label</Button>
    </>
  );
}
