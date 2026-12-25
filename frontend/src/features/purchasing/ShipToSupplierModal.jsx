/**
 * G1-G — pop-up "Kirim retur ke pemasok": cara kirim, siapa yang membawa, nomor resi, tanggal, catatan.
 * Dulu tombol Kirim langsung mencatat kiriman tanpa satu pun keterangan, sehingga barang yang sudah keluar gudang tidak
 * bisa dilacak. Aturan server: ekspedisi wajib bernama; nomor resi hanya untuk ekspedisi dan boleh dikosongkan; tanggal
 * tidak boleh sesudah hari ini. `onSend(isian)` melempar galat bila gagal → pesannya tampil di dalam pop-up.
 */
import { useEffect, useState } from "react";
import { Truck } from "lucide-react";
import FormModal from "../../components/FormModal";
import JanjiTerdampak from "../../components/JanjiTerdampak";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { todayWib } from "../../utils/formatters";
import { SHIP_METHODS } from "./shipToSupplier";

const KOSONG = { ship_method: "expedition", carrier: "", tracking_no: "", ship_date: "", notes: "" };
const PEMBAWA = {
  expedition: { label: "Nama ekspedisi", hint: "mis. Indah Cargo", wajib: true },
  own_fleet: { label: "Sopir / kendaraan (opsional)", hint: "mis. Pak Ujang · D 1234 AB" },
  supplier_pickup: { label: "Diambil oleh (opsional)", hint: "mis. Pak Dadan dari pemasok" },
};

// HP: sasaran tekan ≥ 44 px dan huruf isian 16 px (supaya layar tidak membesar sendiri saat mengetik).
const HP = "max-sm:[&_:is(button,input)]:!min-h-[44px] max-sm:[&_:is(button,input,textarea)]:!text-[16px]";

export default function ShipToSupplierModal({ ret, onClose, onSend }) {
  const [isi, setIsi] = useState(KOSONG);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setIsi({ ...KOSONG, ship_date: todayWib() }); setError(""); }, [ret?.id]);
  if (!ret) return null;
  const set = (k) => (v) => setIsi((s) => ({ ...s, [k]: v }));
  const pembawa = PEMBAWA[isi.ship_method];
  const ekspedisi = isi.ship_method === "expedition";
  const kurang = (pembawa.wajib && !isi.carrier.trim()) || !isi.ship_date;

  async function kirim() {
    if (busy || kurang) return;
    setBusy(true); setError("");
    try {
      await onSend({ ...isi, carrier: isi.carrier.trim(), notes: isi.notes.trim(),
        tracking_no: ekspedisi ? isi.tracking_no.trim() : "" });
      onClose();
    } catch (e) {
      setError(apiErrorText(e, "Kiriman belum tercatat. Coba lagi."));
    } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="sm" icon={Truck} testId="ship-supplier-modal"
      title="Kirim retur ke pemasok" subtitle={`${ret.number} · ${ret.supplier_name || ""}`}
      onSubmit={kirim} submitLabel="Catat kiriman" submitTestId="ship-supplier-submit"
      submitDisabled={kurang} busy={busy} error={error}>
      <div className={`grid gap-3 ${HP}`}>
        <JanjiTerdampak alamat={`/purchase-returns/${ret.id}/janji-terdampak`} testId="ship-supplier-janji" />
        <div>
          <span className="form-label">Cara kirim</span>
          <KNSelect data-testid="ship-supplier-method" className="field w-full" aria-label="Cara kirim"
            value={isi.ship_method} onValueChange={set("ship_method")} options={SHIP_METHODS} />
        </div>
        <div>
          <label className="form-label" htmlFor="ship-supplier-carrier">{pembawa.label}</label>
          <input id="ship-supplier-carrier" data-testid="ship-supplier-carrier" className="field w-full" maxLength={80}
            value={isi.carrier} onChange={(e) => set("carrier")(e.target.value)} placeholder={pembawa.hint} />
        </div>
        {ekspedisi && (
          <div>
            <label className="form-label" htmlFor="ship-supplier-tracking">Nomor resi (bila sudah ada)</label>
            <input id="ship-supplier-tracking" data-testid="ship-supplier-tracking" className="field w-full" maxLength={60}
              value={isi.tracking_no} onChange={(e) => set("tracking_no")(e.target.value)} />
          </div>
        )}
        <div>
          <label className="form-label" htmlFor="ship-supplier-date">Tanggal kirim</label>
          <KNDatePicker id="ship-supplier-date" data-testid="ship-supplier-date" className="w-full" clearable={false}
            max={todayWib()} value={isi.ship_date} onChange={set("ship_date")} />
        </div>
        <div>
          <label className="form-label" htmlFor="ship-supplier-notes">Catatan (opsional)</label>
          <textarea id="ship-supplier-notes" data-testid="ship-supplier-notes" className="textarea w-full" rows={2} maxLength={300}
            value={isi.notes} onChange={(e) => set("notes")(e.target.value)} />
        </div>
      </div>
    </FormModal>
  );
}
