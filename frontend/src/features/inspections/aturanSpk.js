/**
 * aturanSpk — siapa boleh apa di satu SPK, dan apa yang dituntut keputusannya. Dipakai rincian SPK di komputer dan aplikasi HP
 * mutu, supaya keduanya menampilkan tombol yang sama. Hak datang dari server (`/inspections/meta`) dan izin akun.
 */
import { can } from "../../config/roles";
import { MD_QUALITY_KINDS } from "./inspectionsApi";

export const SPK_TERBUKA = ["draft", "assigned", "in_progress"];
export const SPK_BERJALAN = ["assigned", "in_progress"];

export function aturanSpk(doc, meta, permissions) {
  const isRandom = doc.kind === "random_check";
  // Trial 22 Okt (E9) — SPK QC 4-point tersendiri; SPK penerimaan baru = MD Quality saja (`md_only`).
  const isQc4 = doc.kind === "qc_4point";
  const isPesanan = doc.kind === "sales_order";   // GQ-1 — QC yang diminta sales: petugas mengirim hasilnya sendiri, tanpa keputusan kedua
  const mdOnly = Boolean(doc.md_only);
  // F-14 (keputusan owner Q-03a) — SPK penerimaan PO: keputusan ini SEKALIGUS memutus karantina.
  // + SPK hasil makloon BER-TUGAS QC (karantina hasil langkah terakhir Order Makloon) — keputusan yang sama.
  const isMakloonQc = doc.kind === "makloon_output" && Boolean(doc.task_id);
  const isPoReceipt = (doc.kind === "po_receipt" || isMakloonQc) && Boolean(doc.task_id);
  // 23 Okt — SPK retur pelanggan: petugas QC (`qc.release`) menutupnya = QC retur selesai; uang tetap diputus Manajer.
  const isReturnCustomer = doc.kind === "return_customer";
  const isMdKind = (meta?.md_quality_kinds || MD_QUALITY_KINDS).includes(doc.kind);
  // Sisir lanjutan gerbang peran (2026-10-21) — hanya dari server (tanpa tebakan nama peran saat meta belum ada)
  const canInspectAll = Boolean(meta?.can_inspect_all);
  const canMdq = isMdKind && Boolean(meta?.can_md_quality);
  const canQc = Boolean(meta?.can_qc) || canInspectAll;
  return {
    isRandom, isQc4, isPesanan, perRoll: isRandom || isQc4 || isPesanan, mdOnly, isMakloonQc, isPoReceipt, isReturnCustomer, isMdKind, canInspectAll, canMdq, canQc,
    canInspect: canInspectAll || canQc,
    canAssign: can(permissions, "inspection", "assign"),   // FE-04
    canDecide: can(permissions, "inspection", "decide") || ((isRandom || isPoReceipt || isQc4 || isReturnCustomer) && Boolean(meta?.can_qc_release))
      // UAT 24 Okt (P11.6, keputusan pemilik) — MD Quality boleh menutup SPK MD-nya sendiri.
      || (mdOnly && Boolean(meta?.can_md_quality_decide)) || (isPesanan && canQc),
    canReleaseHold: !isRandom && (Boolean(meta?.can_release_hold) || (isMdKind && Boolean(meta?.can_md_quality_decide))),
    // Ambang panjang alasan datang dari SERVER (`policy.min_reason_length`), bukan ditebak layar: server menolak alasan pendek
    // dengan 400, jadi pop-up harus memakai angka yang SAMA — kalau tidak, tombolnya bisa ditekan untuk aturan yang sudah
    // pasti ditolak. Cadangan 15 hanya untuk meta yang belum termuat.
    minAlasan: Number(meta?.policy?.min_reason_length) || 15,
    open: SPK_TERBUKA.includes(doc.status), berjalan: SPK_BERJALAN.includes(doc.status),
  };
}

/** B1 (keputusan pemilik 26 Okt) — "Diterima seluruhnya" padahal masih ada roll ditahan/gagal QC: bawaan PERINGATAN (dialog),
 *  setelan Pusat Pengaturan `qc.accept_all_with_hold_action` = blokir → tombol mati + alasan. Daftar roll dari server
 *  (`held_rolls`, termasuk tahanan QC 4-point yang menunggu lepas karantina); cadangan dari baris. */
export function tahananSpk(doc, meta) {
  const gagal = ["qc_4point", "random_check"].includes(doc.kind);
  const rolls = Array.isArray(doc.held_rolls) ? doc.held_rolls
    : (doc.lines || []).filter((ln) => ln.hold || (gagal && ln.decision === "tolak"))
      .map((ln) => ({ line_id: ln.id, roll_no: ln.roll_no || ln.sku || "", reason: ln.hold_reason || "" }));
  return { rolls, blokir: (meta?.policy?.accept_all_with_hold_action || "peringatkan") === "blokir",
    nomor: rolls.slice(0, 6).map((h) => h.roll_no || "—").join(", ") + (rolls.length > 6 ? " …" : "") };
}

/** Roll yang ditolak dari kedatangan harus diapakan. Hasil makloon: tuntutan ke mitra lewat Klaim Selisih MKO, bukan Nota Debit. */
export const pilihanDisposisi = (isMakloonQc) => (isMakloonQc
  ? [{ value: "damaged", label: "Simpan sebagai barang rusak, klaim di order makloon" }]
  : [{ value: "return", label: "Kembalikan ke pemasok (nota debit)" }, { value: "damaged", label: "Simpan sebagai barang rusak" }]);
