/** Kekurangan uang sample berbayar: total − uang tercatat (`paid_total` dari kwitansi); 0 bila lunas / gratis. */
export function sampleKurangBayar(o) {
  if (!o || o.sample_billing !== "paid") return 0;
  const k = Math.round(((Number(o.grand_total) || 0) - (Number(o.paid_total) || 0)) * 100) / 100;
  return k > 0.5 ? k : 0;
}

/** Pemeriksaan uang masuk untuk persetujuan bayar sample — satu aturan untuk daftar dan meja. */
export function cekUangMasukSample(o) {
  return { total: Number(o?.grand_total) || 0, masuk: Number(o?.paid_total) || 0, kurang: sampleKurangBayar(o) };
}

/**
 * G2-C — keadaan persetujuan bayar sample, dibaca dari permintaan terakhir (sama dengan `so_approvals.entri_bayar_sampel`):
 * `ditolak` = permintaan yang ditolak dan belum diajukan lagi (atau null); `menunggu` = belum ada yang memutus.
 * Sudah disetujui di pintu mana pun → keduanya kosong, juga pada pesanan lama yang status bayarnya tertinggal.
 */
export function keadaanBayar(o) {
  if (!o || o.sample_billing !== "paid" || o.sample_payment_status === "approved") return { ditolak: null, menunggu: false };
  const kini = (o.pending_approvals || []).filter((p) => p.type === "pembayaran_sampel" && ["pending", "approved", "rejected"].includes(p.status)).pop();
  const ditolak = kini?.status === "rejected" ? kini : null;
  return { ditolak, menunggu: !ditolak && (kini?.status !== "approved" || o.sample_payment_status === "reapproval_required") };
}
