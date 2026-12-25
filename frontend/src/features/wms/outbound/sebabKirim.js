/**
 * Sebab tombol kirim PASTI ditolak server, dari data yang sudah ada di layar (urutannya sama dengan `dispatch_guard` di
 * `backend/services/loading_check_service.py`). Kosong = boleh dicoba; server tetap penentu, mis. kewajiban cek muat per gudang.
 */
export function sebabBelumBolehKirim({ task, cekMuat }) {
  if (task?.payment_hold?.blocked) return task.payment_hold.message || "Pesanan ini belum dibayar sesuai syarat bayarnya.";
  if (task?.held_reason) return `${task.held_reason}.`.replace("..", ".");
  if (!cekMuat) return "";
  const tahan = (cekMuat.ditolak || []).filter((r) => !r.izin).map((r) => r.roll_no);
  if (tahan.length) return `Roll ${tahan.join(", ")} ditahan. Ganti rollnya atau minta izin kirim.`;
  if (cekMuat.open_session) return "Cek muat masih berjalan. Selesaikan dulu.";
  const h = cekMuat.last_result;
  const tanpaTag = cekMuat.untagged_rolls || [];
  if (!h) return tanpaTag.length ? `${tanpaTag.length} roll belum bertag: ${tanpaTag.slice(0, 5).join(", ")}. Pasang tagnya atau jalankan cek muat.` : "";
  const lengkap = !(h.missing?.length || h.extra?.length || h.untagged_unresolved?.length);
  if (["clean", "override"].includes(h.result) || (h.result === "simulated" && lengkap && cekMuat.rfid_simulation)) return "";
  if (h.result === "simulated") return "Cek muat terakhir hanya percobaan. Ulangi dengan alat pindai atau minta izin.";
  if (h.result === "manual_unverified") return "Kode tagnya hanya diketik. Pindai dengan alat atau minta izin.";
  return "Isi muatan belum cocok. Ulangi cek muat atau perbaiki muatannya.";
}
