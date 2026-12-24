/**
 * G1-B (keputusan pemilik 23 Des) — pemilih **Printer tujuan**, dipakai semua layar cetak label (komputer dan HP).
 *
 * Tidak semua gudang punya printer, jadi daftar memuat semua printer aktif di gudang mana pun. Server mengurutkannya:
 * printer di gudang sendiri dan yang siap ada di atas; pilihan terakhir pengguna diingat server, sehingga sama di
 * komputer dan di HP. Printer yang mati tetap boleh dipilih: label menunggu di antreannya sampai printer menyala.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import axios, { API } from "../../services/apiClient";
import { useLoadTurn } from "../../hooks/useLiveList";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";

const NADA = { siap: "success", periksa: "warning", mati: "danger" };
const IKON = { siap: "check", periksa: "alert", mati: "x" };

/** Satu baris pilihan: nama · tempat · siap/mati. */
export const labelPrinter = (p) => [p.nama, p.lokasi, p.status_label].filter(Boolean).join(" · ");

/** Kalimat di bawah pilihan: apa yang terjadi pada label yang dikirim ke printer ini. */
export function kalimatPrinter(p) {
  if (!p) return "";
  const antre = p.antrean_label > 0 ? ` ${p.antrean_label} label lain sudah menunggu di sana.` : "";
  if (p.status === "mati") return `Printer ini sedang mati. Label menunggu dan keluar sendiri begitu printer menyala.${antre}`;
  if (p.status === "periksa") return `${p.status_label}. Label menunggu sampai printer dibereskan.${antre}`;
  return antre.trim();
}

/**
 * Daftar printer + pilihan aktif. `warehouseId` = gudang roll (menentukan urutan), `kind` = jenis label yang harus bisa
 * dicetak ("rfid_tag" | "qr_label" | "" = apa saja), `kecuali` = printer yang tidak ditawarkan (pindah printer).
 * `siap` = daftar sudah dimuat (atau gagal dimuat), jadi pemanggil boleh memakai `printerId`.
 */
export function usePrinterTujuan({ warehouseId = "", kind = "", kecuali = "" } = {}) {
  const [semua, setSemua] = useState({ siap: false, printers: [], ingat: "", gagal: false });
  const [pilihan, setPilihan] = useState("");
  const giliran = useLoadTurn();
  const muat = useCallback(async (opts) => {
    const turn = giliran(opts);
    try {
      const { data } = await axios.get(`${API}/rfid/printers/tujuan`, {
        params: { ...(warehouseId ? { warehouse_id: warehouseId } : {}), ...(kind ? { kind } : {}) } });
      if (turn.current()) setSemua({ siap: true, printers: data?.printers || [], ingat: data?.dipilih || "", gagal: false });
    } catch (_) {
      if (turn.current() && !turn.quiet) setSemua({ siap: true, printers: [], ingat: "", gagal: true });
    } finally { turn.end(); }
  }, [warehouseId, kind, giliran]);
  useEffect(() => { muat(); }, [muat]);
  useRfidLive(RFID_TOPICS.printer, muat);
  return useMemo(() => {
    const printers = semua.printers.filter((p) => p.id !== kecuali);
    const ada = (id) => (id && printers.some((p) => p.id === id) ? id : "");
    const printerId = ada(pilihan) || ada(semua.ingat) || printers[0]?.id || "";
    return { siap: semua.siap, gagal: semua.gagal, printers, printerId, setPrinterId: setPilihan, muat,
      printer: printers.find((p) => p.id === printerId) || null };
  }, [semua, pilihan, kecuali, muat]);
}

export default function PilihPrinter({ tujuan, testId = "printer-tujuan", label = "Printer tujuan", disabled = false,
  kosong = "Belum ada printer yang bisa mencetak label ini." }) {
  const { siap, gagal, printers, printer, printerId, setPrinterId, muat } = tujuan;
  return (
    <div data-testid={testId}>
      <span className="field-label">{label}</span>
      {!siap && <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-loading`}>Memuat daftar printer…</p>}
      {siap && gagal && (
        <p className="text-fs-13 text-kn-danger-text" role="alert" data-testid={`${testId}-error`}>Daftar printer belum bisa dimuat.{" "}
          <button type="button" className="link-button" onClick={() => muat()}>Coba lagi</button></p>)}
      {siap && !gagal && printers.length === 0 && (
        <p className="text-fs-13 text-kn-warning-text" data-testid={`${testId}-empty`}>{kosong}</p>)}
      {printers.length > 0 && (
        <>
          <KNSelect data-testid={`${testId}-select`} aria-label={label} className="field field-touch w-full" value={printerId}
            onValueChange={setPrinterId} disabled={disabled} options={printers.map((p) => ({ value: p.id, label: labelPrinter(p) }))} />
          {printer && (
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-fs-12 text-kn-text-2" data-testid={`${testId}-status`}>
              <StatusBadge tone={NADA[printer.status] || "neutral"} icon={IKON[printer.status]} label={printer.status_label}
                testId={`${testId}-badge`} />
              <span>{kalimatPrinter(printer)}</span></p>)}
        </>)}
    </div>
  );
}
