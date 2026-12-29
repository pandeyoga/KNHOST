/** GQ-1 — QC yang diminta sales (`cekMuat.qc`). Satu barang saja: roll barang lain tidak menahannya, kecuali yang diminta contohnya. */
function sebabQc({ qc, rolls = [] }, task, satuTugas) {
  if (!qc?.sebab) return "";
  if (!satuTugas || !qc.semua) return qc.sebab;
  const belum = rolls.filter((r) => r.task_id === task?.id && ["belum", "ditolak"].includes(qc.per?.[r.id])).map((r) => r.roll_no);
  return belum.length ? `Roll ${belum.join(", ")} belum lulus QC yang diminta sales.` : "";
}

/**
 * Sebab tombol kirim PASTI ditolak server, dari data yang sudah ada di layar (urutannya sama dengan `dispatch_guard` di
 * `backend/services/loading_check_service.py`). Kosong = boleh dicoba; server tetap penentu, mis. kewajiban cek muat per gudang.
 * `satuTugas` = hanya barang tugas ini yang dikirim, jadi roll barang lain di muatan yang sama tidak menahannya.
 */
export function sebabBelumBolehKirim({ task, cekMuat, satuTugas = false }) {
  if (task?.tahan_kirim) return task.tahan_kirim.kalimat;   // C5 — belum dibayar atau menunggak, tanpa angka uang
  if (task?.payment_hold?.blocked) return task.payment_hold.message || "Pesanan ini belum dibayar sesuai syarat bayarnya.";
  if (task?.held_reason && !task.tahan_ubah) return `${task.held_reason}.`.replace("..", ".");
  if (!cekMuat) return "";
  const qc = sebabQc(cekMuat, task, satuTugas);
  if (qc) return qc;
  const lain = new Set((satuTugas ? cekMuat.rolls || [] : []).filter((r) => r.task_id && r.task_id !== task?.id).map((r) => r.roll_no));
  const ikut = (nomor) => (nomor || []).filter((no) => !lain.has(no));
  const tahan = (cekMuat.ditolak || []).filter((r) => !r.izin && !lain.has(r.roll_no)).map((r) => r.roll_no);
  if (tahan.length) return `Roll ${tahan.join(", ")} ditahan. Ganti rollnya atau minta izin kirim.`;
  if (cekMuat.open_session) return "Cek muat masih berjalan. Selesaikan dulu.";
  const susulan = ikut(cekMuat.roll_susulan);
  const jumlah = ikut((cekMuat.rolls || []).map((r) => r.roll_no)).length;
  const lolos = ["clean", "override", "simulated"].includes(cekMuat.last_result?.result);
  // hasil yang tidak memuat satu pun roll ini tidak berlaku baginya: syarat biasa (label) yang dipakai, sama dengan server
  const h = lolos && jumlah > 0 && susulan.length === jumlah ? null : cekMuat.last_result;
  const tanpaTag = ikut(cekMuat.untagged_rolls);
  if (!h) return tanpaTag.length ? `${tanpaTag.length} roll belum bertag: ${tanpaTag.slice(0, 5).join(", ")}. Pasang tagnya atau jalankan cek muat.` : "";
  if (lolos && susulan.length) return `${susulan.length} roll diambil sesudah cek muat dan izinnya: ${susulan.slice(0, 5).join(", ")}. Cek muat lagi atau minta izin baru.`;
  const lengkap = !(h.missing?.length || h.extra?.length || h.untagged_unresolved?.length);
  if (["clean", "override"].includes(h.result) || (h.result === "simulated" && lengkap && cekMuat.rfid_simulation)) return "";
  if (h.result === "simulated") return "Cek muat terakhir hanya percobaan. Ulangi dengan alat pindai atau minta izin.";
  if (h.result === "manual_unverified") return "Kode tagnya hanya diketik. Pindai dengan alat atau minta izin.";
  return "Isi muatan belum cocok. Ulangi cek muat atau perbaiki muatannya.";
}
