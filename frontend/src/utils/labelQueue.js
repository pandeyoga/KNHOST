// PRN-ERP M14 — pesan sesudah "Kirim ke antrean printer" (job Label QR 58 × 40). Sejak printer bawaan hanya mencetak
// tag RFID, server menyertakan `printer_warning` bila gudang tanpa printer yang dinyalakan untuk Label QR.
export function queuedLabelText(data, tail = " menunggu printer gudang.") {
  const base = `Antrean ${data?.job_number || ""} · ${data?.item_count ?? 0} label${tail}`;
  return data?.printer_warning ? `${base} ⚠ ${data.printer_warning}` : base;
}
