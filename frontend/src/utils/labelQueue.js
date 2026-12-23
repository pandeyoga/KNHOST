// PRN-ERP M14 — pesan sesudah "Kirim ke antrean printer" (job Label QR 58 × 40). Sejak printer bawaan hanya mencetak
// tag RFID, server menyertakan `printer_warning` bila gudang tanpa printer yang dinyalakan untuk Label QR.
// G1-B — menyebut printer tujuannya bila dipilih (printer gudang mana pun).
export const sebutPrinter = (nama) => (/^printer\b/i.test(nama || "") ? nama : `printer ${nama}`);

export function queuedLabelText(data, tail = "") {
  const akhir = tail || (data?.target_device_name ? ` menunggu di ${sebutPrinter(data.target_device_name)}.` : " menunggu printer gudang.");
  const base = `Antrean ${data?.job_number || ""} · ${data?.item_count ?? 0} label${akhir}`;
  return data?.printer_warning ? `${base} ⚠ ${data.printer_warning}` : base;
}
