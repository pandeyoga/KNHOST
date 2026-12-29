import { sebabMuatan } from "../muat/muatTruk";

/**
 * Sebab tombol kirim PASTI ditolak server, dari data yang sudah ada di layar (urutannya sama dengan `dispatch_guard` di
 * `backend/services/loading_check_service.py`). Kosong = boleh dicoba; server tetap penentu, mis. kewajiban cek muat per gudang.
 * Yang dinilai seluruh roll yang tercentang (PP-03): satu barang belum boleh jalan → semuanya menunggu. `naik` = roll yang tercentang
 * (kosong = semua roll di jawaban server), `isian` = truk yang dipilih untuk kiriman yang belum punya truk.
 */
export function sebabBelumBolehKirim({ task, cekMuat, naik, isian, user }) {
  if (task?.tahan_kirim) return task.tahan_kirim.kalimat;   // C5 — belum dibayar atau menunggak, tanpa angka uang
  if (task?.payment_hold?.blocked) return task.payment_hold.message || "Pesanan ini belum dibayar sesuai syarat bayarnya.";
  if (task?.held_reason && !task.tahan_ubah) return `${task.held_reason}.`.replace("..", ".");
  if (!cekMuat || cekMuat.terhenti) return "";
  const rolls = naik || cekMuat.rolls || [];
  const ikut = new Set(rolls.map((r) => r.roll_no));
  const saring = (nos) => (naik ? (nos || []).filter((no) => ikut.has(no)) : nos || []);
  if (cekMuat.sj_terbit?.length || cekMuat.pilih_truk || (cekMuat.perlu_truk && user && sebabMuatan(cekMuat, isian, user).startsWith("Menunggu"))) return sebabMuatan(cekMuat, isian, user);
  const qc = cekMuat.qc;
  if (qc?.sebab && !(qc.semua && rolls.length > 0 && rolls.every((r) => qc.per?.[r.id] === "lulus"))) return qc.sebab;      // GQ-1 — QC yang diminta sales
  const tahan = saring((cekMuat.ditolak || []).filter((r) => !r.izin).map((r) => r.roll_no));
  if (tahan.length) return `Roll ${tahan.join(", ")} ditahan. Lepas centangnya, ganti rollnya, atau minta izin kirim.`;
  if (cekMuat.open_session) return "Cek muat masih berjalan. Selesaikan dulu.";
  const h0 = cekMuat.last_result;
  const lolos = ["clean", "override", "simulated"].includes(h0?.result);
  if (cekMuat.wajib_cek && !rolls.length && !(h0 && !lolos)) return "Gudang ini mewajibkan cek muat. Cek dulu roll yang naik truk.";
  if (naik && !rolls.length && !(h0 && !lolos)) return cekMuat.rolls?.length || cekMuat.calon?.length ? "Centang dulu roll yang dikirim." : "Belum ada roll yang diambil.";
  const muatan = sebabMuatan(cekMuat, isian, user);
  if (muatan) return muatan;
  const susulan = saring(cekMuat.roll_susulan);
  // hasil yang tidak memuat satu pun roll ini tidak berlaku baginya: syarat biasa (label) yang dipakai, sama dengan server
  const h = lolos && rolls.length > 0 && susulan.length === rolls.length ? null : h0;
  const tanpaTag = saring(cekMuat.untagged_rolls);
  if (!h) return tanpaTag.length ? `${tanpaTag.length} roll belum bertag: ${tanpaTag.slice(0, 5).join(", ")}. Pasang tagnya, atau minta izin kirim.` : "";
  if (lolos && susulan.length) return `${susulan.length} roll diambil sesudah cek muat dan izinnya: ${susulan.slice(0, 5).join(", ")}. Cek muat lagi atau minta izin baru.`;
  const lengkap = !(h.missing?.length || h.extra?.length || h.untagged_unresolved?.length);
  if (["clean", "override"].includes(h.result) || (h.result === "simulated" && lengkap && cekMuat.rfid_simulation)) return "";
  if (h.result === "simulated") return "Cek muat terakhir hanya percobaan. Ulangi dengan alat pindai atau minta izin.";
  if (h.result === "manual_unverified") return "Kode tagnya hanya diketik. Pindai dengan alat atau minta izin.";
  return "Isi muatan belum cocok. Ulangi cek muat atau perbaiki muatannya.";
}
