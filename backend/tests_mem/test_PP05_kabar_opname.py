"""PP-05 — kabar hasil opname yang disesuaikan di belakang layar membawa tautan ke opnamenya, bukan hanya ke Operasi Gudang."""
from services import notification_service as ns
from services.notification_doc_ref import attach_doc_refs


async def test_kabar_opname_membuka_opnamenya(aplikasi, db):
    await db.cycle_count_sessions.insert_one({"id": "cc_kabar", "name": "Opname Zona A", "status": "submitted", "entity_id": "ent_ksc",
                                              "warehouse_id": "wh_x", "terhenti": {"sebab": "disk penuh."}})
    s = await db.cycle_count_sessions.find_one({"id": "cc_kabar"}, {"_id": 0})
    await ns.notify_opname_gudang(s, ["user_admin_01"], gagal=True)
    n = await db.notifications.find_one({"type": ns.OPNAME_GUDANG_TYPE, "doc_id": "cc_kabar"}, {"_id": 0})
    assert "disk penuh" in n["body"]
    n = (await attach_doc_refs([n]))[0]
    assert (n["doc"]["ref_type"], n["doc"]["ref_id"]) == ("cycle_count", "cc_kabar") and "Opname Zona A" in n["doc"]["label"]


async def test_opname_yang_sudah_tidak_ada_tetap_tampil_tanpa_tautan(aplikasi, db):
    n = (await attach_doc_refs([{"type": ns.OPNAME_GUDANG_TYPE, "ref": "cc_hilang:gagal#u1", "doc_type": "cycle_count", "doc_id": "cc_hilang"}]))[0]
    assert "doc" not in n
