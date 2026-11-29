"""G1-A T6 — butir rendah jalur uang (rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 6):

  T6a 09-CC-04 — jejak "putus sendiri" (Admin di bawah `kontrol.admin_boleh_sendiri`) mencatat aksi SEBENARNYA
                 (tolak/batal), bukan selalu "approve".
  T6b 09-CC-05 — Meja Keuangan "Hutang supplier jatuh tempo" memuat tagihan pemasok tanpa PO (`open_payables`).
  T6c 09-CC-06 — butir tutup buku "Uang muka cocok" menyebut tanggal penilaiannya bila periode sudah lewat.
  T6d 10-CC-03 — alasan minimal tolak/batal uang masuk = satu pengaturan `payment.alasan_min_huruf` (bawaan 5, K-14).
  T6e 10-IZ-03 — pembulatan selisih bayar otomatis tercatat sebagai pelaku sistem, bukan Admin.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


# ═══ T6a — 09-CC-04 ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_G1A_T6a_jejak_putus_sendiri_mencatat_aksi_sebenarnya(db):
    """Admin menolak dokumen yang ia ajukan sendiri, kontrol dua orang harga khusus + `kontrol.admin_boleh_sendiri` (bawaan ya) →
    lolos, jejak persetujuan `action == "reject"` (dulu selalu "approve")."""
    from services import dual_control as dc
    from services import config_resolver as resolver
    admin = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}
    dok = {"id": "doc_g1a6a", "number": "UJI-G1A6A", "entity_id": "ent_ksc", "created_by": "Budi Santoso",
           "submitted_by_id": "user_admin_01"}
    await resolver.set_value(dc.kunci_min_orang("harga_khusus"), "2", scope_type="entity", scope_id="ent_ksc",
                             actor="uji", reason="uji G1A T6a")
    try:
        res = await dc.tolak_bila_pelaku_sama("harga_khusus", dok, admin, "ent_ksc", pengaju=["user_admin_01"],
                                              tindakan="reject")
        assert res["admin_sendiri"] is True, res
        from services import approval_matrix_service as amx
        jejak = await db[amx.LOG_COLL].find({"doc_id": "doc_g1a6a"}, {"_id": 0}).to_list(5)
        assert [j["action"] for j in jejak] == ["reject"], jejak
        assert "menolak sendiri" in jejak[0]["note"], jejak[0]["note"]
        # tanpa `tindakan` → tetap "approve" (pemanggil lama)
        await dc.tolak_bila_pelaku_sama("harga_khusus", {**dok, "id": "doc_g1a6a2"}, admin, "ent_ksc",
                                        pengaju=["user_admin_01"])
        j2 = await db[amx.LOG_COLL].find({"doc_id": "doc_g1a6a2"}, {"_id": 0}).to_list(5)
        assert [j["action"] for j in j2] == ["approve"], j2
    finally:
        await resolver.set_value(dc.kunci_min_orang("harga_khusus"), "1", scope_type="entity", scope_id="ent_ksc",
                                 actor="uji", reason="uji G1A T6a pulih")
