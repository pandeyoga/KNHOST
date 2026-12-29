/**
 * RollCorrectionDialog — ADAPTASI P4 (spec 2026-12-20 §6.5): **Ubah data roll** dari ERP — qty, lot, grade, rak,
 * catatan + alasan wajib; konfirmasi "sebelum → sesudah"; roll keburu diubah orang lain (409) → data terbaru tampil dan
 * staf diminta mengulang; sukses → tawarkan **Cetak ulang label** (roll ber-tag: ganti tag, EPC baru).
 *
 * Server: `POST /inventory/rolls/{id}/correct` (`roll_correction_service.correct_roll`, sama dengan C5) dan
 * `POST /rfid/rolls/{id}/reprint-label` (alasan `data_changed`). Dipasang DI DALAM popup Jejak Barang (tanpa pop-up
 * kedua di atas pop-up).
 *
 * Props: roll (kartu info roll) · expected (blok `expected` info roll — PERSIS yang dibandingkan server: qty, lot persis,
 * grade, rak) · aturan (`aturan_koreksi` dari server: `alasan_min`, `status_boleh`) · canReprint · onCancel() ·
 * onSaved(result) — sesaat sesudah tersimpan (uji pakai T6: kartu roll di atas langsung memuat qty baru, tanpa menunggu
 * "Selesai") · onDone(result) — popup memuat ulang. Aturan tidak disalin di layar ini.
 */
import { useMemo, useRef, useState } from "react";
import { ArrowRight, Pencil, Printer } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import BinSelect from "../../../components/BinSelect";
import StatusBadge from "../../../components/StatusBadge";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "./inventoryConstants";
import PilihPrinter, { usePrinterTujuan } from "../../rfid/PilihPrinter";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";

/** Cetak ulang label roll (roll ber-tag hidup: ganti tag, EPC baru) sesudah data dikoreksi → data job. Galat dilempar ke pemanggil. */
export async function cetakUlangLabel(rollId, note, printerId = "") {
  const { data } = await axios.post(`${API}/rfid/rolls/${rollId}/reprint-label`,
    { reason_code: "data_changed", note: note || "Data roll dikoreksi — label lama tidak sesuai", ...(printerId ? { printer_id: printerId } : {}) });
  return data;
}

/** Data dasar yang dilihat staf. `exp` = blok `expected` server (info roll) / data roll terbaru dari 409 (bentuk sama:
 * `lot` = teks lot persis); `r` = kartu roll untuk satuan, kode rak, catatan. Isi `expected` permintaan = 4 kunci ini. */
const dasarDari = (exp, r = {}) => ({
  length_remaining: exp.length_remaining, lot: exp.lot || "", grade: exp.grade || "", bin_id: exp.bin_id || null,
  bin_code: exp.bin_code ?? r.bin_code ?? "", note: exp.note ?? r.note ?? "", unit: exp.unit || r.unit || "",
});
const formDari = (d) => ({ qty: teksBaku(d.length_remaining ?? ""), lot: d.lot, grade: d.grade, bin_id: d.bin_id || "", note: d.note });
/** Qty ketikan → angka; kosong/bukan angka → NaN. */
const angka = (s) => (String(s ?? "").trim() === "" ? NaN : parseDecimal(s));

/** G3-B — printer tujuan dipilih dulu (gudang roll ini tidak selalu punya printer), lalu label barunya dicetak. */
function CetakSesudahKoreksi({ roll, sibuk, onCetak }) {
  const tujuan = usePrinterTujuan({ warehouseId: roll.warehouse_id || "" });
  return (
    <div className="grid gap-2">
      <PilihPrinter tujuan={tujuan} testId="roll-correction-printer" disabled={sibuk} />
      <button type="button" className="secondary-button justify-self-end" onClick={() => onCetak(tujuan.printerId)} disabled={sibuk || !tujuan.siap}
        data-testid="roll-correction-reprint"><Printer size={13} /> {sibuk ? "Mengirim label…" : "Cetak ulang label"}</button>
    </div>
  );
}

export default function RollCorrectionDialog({ roll, expected, aturan, canReprint = false, onCancel, onSaved, onDone }) {
  const { options } = useDomainEnums();
  const alasanMin = Number(aturan?.alasan_min) || 0;
  const [dasar, setDasar] = useState(() => dasarDari(expected || {}, roll));
  const [form, setForm] = useState(() => formDari(dasarDari(expected || {}, roll)));
  const [reason, setReason] = useState("");
  const [step, setStep] = useState("isi");          // isi → konfirmasi → selesai
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [berubah, setBerubah] = useState("");       // pesan 409: data roll sudah berubah
  const [result, setResult] = useState(null);
  const [cetak, setCetak] = useState({ busy: false, job: null, error: "" });
  const [rakBaru, setRakBaru] = useState("");

  const q = angka(form.qty);
  const qtyError = form.qty !== "" && (Number.isNaN(q) || q < 0) ? "Qty harus angka ≥ 0 (koma desimal boleh)." : "";
  const changes = useMemo(() => {
    const c = {};
    if (!Number.isNaN(q) && q >= 0 && Math.abs(q - Number(dasar.length_remaining || 0)) > 0.0001) c.qty = q;
    if (form.lot.trim() && form.lot.trim() !== dasar.lot) c.lot = form.lot.trim();
    if (form.grade && form.grade !== dasar.grade) c.grade = form.grade;
    if (form.bin_id && form.bin_id !== (dasar.bin_id || "")) c.bin_id = form.bin_id;
    if (form.note.trim() !== (dasar.note || "")) c.note = form.note.trim();
    return c;
  }, [form, q, dasar]);
  const adaUbah = Object.keys(changes).length > 0;
  const alasanOk = reason.trim().length >= alasanMin && reason.trim().length > 0;
  const bisaLanjut = adaUbah && alasanOk && !qtyError && !busy;
  const alasanTombol = !adaUbah ? "Belum ada data yang diubah" : !alasanOk ? `Alasan minimal ${alasanMin} huruf` : qtyError;

  const baris = [
    ["qty", "Qty", `${formatQty(dasar.length_remaining)} ${dasar.unit}`, `${formatQty(changes.qty)} ${dasar.unit}`],
    ["lot", "Lot", dasar.lot || "—", changes.lot],
    ["grade", "Grade", dasar.grade || "—", changes.grade],
    ["bin_id", "Rak", dasar.bin_code || "—", rakBaru || "rak dipilih"],
    ["note", "Catatan", dasar.note || "—", changes.note || "(dikosongkan)"],
  ].filter(([k]) => k in changes);


  const simpan = async () => {
    setBusy(true); setError(""); setBerubah("");
    try {
      const { data } = await axios.post(`${API}/inventory/rolls/${roll.id}/correct`, {
        changes, reason: reason.trim(),
        expected: { length_remaining: dasar.length_remaining, lot: dasar.lot, grade: dasar.grade, bin_id: dasar.bin_id },
      });
      setResult(data);
      setStep("selesai");
      onSaved?.(data);
    } catch (e) {
      const d = e?.response?.data?.detail;
      if (d && typeof d === "object" && d.status === "partial") {
        // sebagian sudah tersimpan: tampilkan apa adanya (nomor koreksi + yang berlaku), data roll sekarang jadi dasar
        if (d.roll) { const baru = dasarDari(d.roll, roll); setDasar(baru); setForm(formDari(baru)); }
        setError(`${d.message || "Perubahan terhenti."} Sebagian sudah tersimpan (${d.number}: `
          + `${(d.applied || []).join(", ")}). Periksa data roll lalu ulangi sisanya.`);
        setStep("isi");
      } else if (e?.response?.status === 409 && d && typeof d === "object" && d.roll) {
        const baru = dasarDari(d.roll, roll);
        setDasar(baru);
        setForm(formDari(baru));
        setBerubah(`${d.message || "Data roll sudah berubah."} Data terbaru: qty ${formatQty(baru.length_remaining)} `
          + `${baru.unit} · lot ${baru.lot || "—"} · grade ${baru.grade || "—"} · rak ${baru.bin_code || "—"}. Isi ulang perubahan Anda.`);
        setStep("isi");
      } else {
        setError(apiErrorText(e, "Gagal menyimpan perubahan data roll."));
      }
    } finally { setBusy(false); }
  };

  const jalanCetak = useRef(false);   // tinjauan akhir m7 — klik ganda tidak membuat job kedua
  const cetakUlang = async (printerId) => {
    if (jalanCetak.current) return;
    jalanCetak.current = true;
    setCetak({ busy: true, job: null, error: "" });
    try {
      setCetak({ busy: false, job: await cetakUlangLabel(roll.id, result?.number ? `Koreksi ${result.number}` : "", printerId), error: "" });
    } catch (e) {
      setCetak({ busy: false, job: null, error: apiErrorText(e, "Gagal membuat job cetak ulang label.") });
    } finally { jalanCetak.current = false; }
  };

  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <section className="rounded-lg border border-kn-divider p-3" data-testid="roll-correction">
      <p className="mb-2 flex items-center gap-1.5 text-fs-14 font-bold"><Pencil size={14} className="text-kn-action" /> Ubah data roll</p>
      {roll.opname && step !== "selesai" && <p className="notice-bar warning mb-2" data-testid="roll-correction-opname"><span>Roll ini sedang dihitung di {roll.opname}. Bila diubah sekarang, rollnya harus dihitung lagi di opname itu.</span></p>}
      {berubah && <p className="mb-2 rounded bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text" role="alert"
        data-testid="roll-correction-changed">{berubah}</p>}
      {error && <p className="mb-2 rounded bg-kn-danger-soft px-2 py-1.5 text-fs-12 text-kn-danger-text" role="alert"
        data-testid="roll-correction-error">{error}</p>}

      {step === "isi" && (
        <div className="grid gap-2">
          <div className="grid grid-cols-2 gap-2">
            <label className="text-fs-12 font-semibold">Qty ({dasar.unit})
              <DecimalInput className="field mt-0.5 w-full" value={form.qty} data-testid="roll-correction-qty"
                onChange={set("qty")} />
            </label>
            <label className="text-fs-12 font-semibold">Lot
              <input className="field mt-0.5 w-full" value={form.lot} data-testid="roll-correction-lot"
                onChange={(e) => set("lot")(e.target.value)} />
            </label>
            <div className="text-fs-12 font-semibold">Grade
              <KNSelect className="field mt-0.5" value={form.grade} onValueChange={set("grade")} options={options("grade")}
                testId="roll-correction-grade" placeholder="Pilih grade" />
            </div>
            <div className="text-fs-12 font-semibold">Rak
              <BinSelect warehouseId={roll.warehouse_id} value={form.bin_id} allowEmpty={false}
                onChange={(v, bin) => { set("bin_id")(v); setRakBaru(bin?.code || ""); }}
                className="field mt-0.5" data-testid="roll-correction-bin" />
            </div>
          </div>
          <label className="text-fs-12 font-semibold">Catatan roll
            <input className="field mt-0.5 w-full" value={form.note} data-testid="roll-correction-note"
              onChange={(e) => set("note")(e.target.value)} />
          </label>
          <label className="text-fs-12 font-semibold">Alasan perubahan (wajib)
            <textarea className="field mt-0.5 w-full" rows={2} value={reason} data-testid="roll-correction-reason"
              placeholder="mis. salah ukur saat terima" onChange={(e) => setReason(e.target.value)} />
          </label>
          {qtyError && <p className="text-fs-12 text-kn-danger-text">{qtyError}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" className="secondary-button" onClick={onCancel} data-testid="roll-correction-cancel">Batal</button>
            <button type="button" className="primary-button" disabled={!bisaLanjut} title={bisaLanjut ? undefined : alasanTombol}
              onClick={() => setStep("konfirmasi")} data-testid="roll-correction-next">Periksa perubahan</button>
          </div>
        </div>
      )}

      {step === "konfirmasi" && (
        <div className="grid gap-2">
          <ul className="grid gap-1" data-testid="roll-correction-diff">
            {baris.map(([k, label, lama, baru]) => (
              <li key={k} className="flex flex-wrap items-center gap-1.5 text-fs-13" data-testid={`roll-correction-diff-${k}`}>
                <span className="w-16 text-kn-text-2">{label}</span>
                <span>{lama}</span><ArrowRight size={13} className="text-kn-text-2" /><b>{baru}</b>
              </li>
            ))}
          </ul>
          <p className="text-fs-12 text-kn-text-2">Alasan: {reason.trim()}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="secondary-button" onClick={() => setStep("isi")} disabled={busy}
              data-testid="roll-correction-back">Ubah lagi</button>
            <button type="button" className="primary-button" onClick={simpan} disabled={busy}
              data-testid="roll-correction-save">{busy ? "Menyimpan…" : "Simpan perubahan"}</button>
          </div>
        </div>
      )}

      {step === "selesai" && result && (
        <div className="grid gap-2" data-testid="roll-correction-done">
          <p className="text-fs-13">Data roll tersimpan <b>{result.number}</b>.</p>
          {/* KODE Task 7 (P-13) — grade memindah varian: pesan server (kode varian baru + label cetak ulang) */}
          {result.varian && result.message && (
            <p className="rounded bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text"
              data-testid="roll-correction-varian">{result.message}</p>
          )}
          {result.label_outdated && (
            <StatusBadge tone="warning" icon="alert" label="Label perlu dicetak ulang" testId="roll-correction-label-outdated" />
          )}
          {cetak.job && <p className="text-fs-12 text-kn-success-text" data-testid="roll-correction-reprint-ok">
            Job cetak {cetak.job.job_number} dibuat — label baru menunggu di printer gudang.</p>}
          {cetak.error && <p className="text-fs-12 text-kn-danger-text" role="alert" data-testid="roll-correction-reprint-error">{cetak.error}</p>}
          {canReprint && !cetak.job && <CetakSesudahKoreksi roll={roll} sibuk={cetak.busy} onCetak={cetakUlang} />}
          <div className="flex justify-end">
            <button type="button" className="primary-button" onClick={() => onDone?.(result)} data-testid="roll-correction-finish">Selesai</button>
          </div>
        </div>
      )}
    </section>
  );
}
