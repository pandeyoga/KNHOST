// Rantai persetujuan PO + pertanyaan "boleh memutus?" ke server — satu tempat untuk Persetujuan Pembelian, panel kompak,
// dan panel rincian PO (KP-T4; G2-C1 Fase 0 audit 06 P7: tombol Setujui dari jawaban server, bukan peringkat nama peran).

/**
 * Bentuk rantai approval dari PO. Bila PO lama tidak punya `approval_chain`,
 * sintesis 1 tingkat dari `required_approval_role`/`approval_status` (backward-compatible).
 */
export function getChain(po) {
  if (Array.isArray(po.approval_chain) && po.approval_chain.length) return po.approval_chain;
  const status = po.approval_status === "approved" ? "approved" : (po.status === "rejected" ? "rejected" : "pending");
  return [{
    level: 1,
    required_role: po.required_approval_role || "manager",
    label: "Persetujuan",
    status,
    approved_by: po.approved_by || "",
    approved_at: po.approved_at || "",
  }];
}

export function pendingLevelOf(chain) {
  return (chain || []).find((l) => l.status !== "approved" && l.status !== "rejected") || null;
}

// KP-T4 — pertanyaan "boleh memutus?" untuk PO yang menunggu: jenis (paksa bila jenjang 1 tersimpan berjenis
// penyimpangan harga), PT, nilai dasar ambang (`total_amount`), jenjang berjalan. G2-C1 — sekaligus kontrol dua orang
// `setujui_po` atas pembuat PO (nominal = nilai PO, sama dengan server `_po_nominal`).
export const poDecideParams = (po) => {
  if (!po || po.status !== "waiting_approval") return null;
  const cur = pendingLevelOf(getChain(po));
  if (!cur) return null;
  return { docKind: cur.policy_kind || "purchase_order", entityId: po.entity_id, amount: po.total_amount || 0,
    level: cur.level || 1, kontrol: "setujui_po", pengajuId: po.created_by_id || "",
    nominal: Number(po.grand_total ?? po.total_amount ?? 0) };
};

/** Pembuat PO yang tidak boleh menyetujuinya sendiri (jawaban server `kontrol.ditolak`; tanpa jawaban = terblokir). */
export function ownBlocked(po, currentUser, dec) {
  const own = !!po?.created_by_id && !!currentUser?.id && po.created_by_id === currentUser.id;
  if (!own) return false;
  return dec?.kontrol ? !!dec.kontrol.ditolak : true;
}
