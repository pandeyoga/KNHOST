"""G2-B — notifikasi: rujukan dokumen di setiap baris, terbaca tidak sama dengan selesai, dan kembali ke tahap yang sama
memberi tahu lagi."""
import pytest

from db import db
from services import notification_read, turn_notification_service as tns
from services.notification_doc_ref import attach_doc_refs
from services.notification_service import create_notification, resolve_action

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _so(so_id, status, **isi):
    doc = {"id": so_id, "number": f"SO-{so_id}", "status": status, "entity_id": KSC, "customer_name": "Toko Uji",
           "created_at": "2026-12-24T00:00:00+00:00", "updated_at": "2026-12-24T00:00:00+00:00", **isi}
    await db.sales_orders.delete_many({"id": so_id})
    await db.sales_orders.insert_one(dict(doc))
    return doc


async def _pindah(doc, status):
    doc["status"] = status
    await db.sales_orders.update_one({"id": doc["id"]}, {"$set": {"status": status}})
    return await tns.notify_turn("sales_orders", doc)


async def _giliran(klien, h, doc_id):
    r = await klien.get("/api/desks/me", headers=h)
    assert r.status_code == 200, r.text
    q = next(x for x in r.json()["queues"] if x["id"] == "giliran_saya")
    return [x for x in q["rows"] if x["ref_id"] == doc_id]


async def test_terbaca_tidak_mengosongkan_giliran_saya(klien, akun, sesi):
    u = await akun("warehouse", entitas=(KSC,))
    h = await sesi(u)
    doc = await _so("so_baca", "confirmed")
    assert await tns.notify_turn("sales_orders", doc)
    assert await _giliran(klien, h, "so_baca")
    await notification_read.mark_read({"action_id": "sales_orders:so_baca"}, u["id"])
    assert await _giliran(klien, h, "so_baca"), "pekerjaan hilang hanya karena notifikasinya dibaca"
    await _pindah(doc, "done")
    await tns.tutup_yang_beres()
    assert not await _giliran(klien, h, "so_baca"), "dokumen sudah pindah tahap, gilirannya selesai"


async def test_kabar_hilang_saat_dibaca(klien, akun, sesi):
    u = await akun("sales", entitas=(KSC,))
    h = await sesi(u)
    doc = await _so("so_kabar", "cancelled", created_by=u["email"], created_by_id=u["id"])
    assert await tns.notify_turn("sales_orders", doc)
    assert await _giliran(klien, h, "so_kabar")
    await notification_read.mark_read({"action_id": "sales_orders:so_kabar"}, u["id"])
    assert not await _giliran(klien, h, "so_kabar")


async def test_masuk_status_yang_sama_lagi_memberi_tahu_lagi(akun):
    u = await akun("warehouse", entitas=(KSC,))
    doc = await _so("so_ulang", "confirmed")
    assert await tns.notify_turn("sales_orders", doc)
    assert not await tns.notify_turn("sales_orders", doc), "status tidak berubah: tidak diberi tahu dua kali"
    await _pindah(doc, "picked")
    await _pindah(doc, "confirmed")
    rows = await db.notifications.find({"recipient_user": u["id"], "action_id": "sales_orders:so_ulang"}).to_list(20)
    masuk = [n for n in rows if ":confirmed" in n["ref"]]
    assert len(masuk) == 2 and sum("resolved_at" not in n for n in masuk) == 1


async def test_giliran_selesai_tanpa_pindah_status(klien, akun, sesi):
    """Pesanan tetap "Dikirim" sesudah fakturnya terbit; gilirannya ikut selesai."""
    u = await akun("finance", entitas=(KSC,))
    h = await sesi(u)
    doc = await _so("so_faktur", "shipped", needs_tax_invoice=True)
    assert await tns.notify_turn("sales_orders", doc)
    await notification_read.mark_read({"action_id": "sales_orders:so_faktur"}, u["id"])
    assert await _giliran(klien, h, "so_faktur")
    await db.tax_invoices.insert_one({"id": "fkt_uji", "order_id": "so_faktur", "status": "normal", "entity_id": KSC})
    assert not await _giliran(klien, h, "so_faktur")
    assert await tns.tutup_yang_beres() >= 1
    n = await db.notifications.find_one({"recipient_user": u["id"], "action_id": "sales_orders:so_faktur"})
    assert n["resolved_at"]


async def test_dokumen_yang_dihapus_tidak_menjadi_giliran(klien, akun, sesi):
    u = await akun("warehouse", entitas=(KSC,))
    h = await sesi(u)
    doc = await _so("so_hapus", "confirmed")
    assert await tns.notify_turn("sales_orders", doc)
    await db.sales_orders.delete_one({"id": "so_hapus"})
    await tns.tutup_yang_beres()   # sapuan 5 menitan
    assert not await _giliran(klien, h, "so_hapus")


@pytest.mark.parametrize("notif_type,ref,action_id,harap", [
    ("turn", "turn:purchase_orders:po_a1:pending", "purchase_orders:po_a1", ("purchase_order", "po_a1")),
    ("po_approval", "po_appr:po_a2", "po_a2", ("purchase_order", "po_a2")),
    ("so_custom", "so_custom_appr:sord_a3", "", ("special_order", "sord_a3")),
    ("credit_note", "cn_a4b5c6d7e8f9:issued", "", ("credit_note", "cn_a4b5c6d7e8f9")),
    ("ap_due", "ap_due:vbill_a5", "", ("vendor_bill", "vbill_a5")),
    ("tugas_in", "po_arrival_wh:wms_g2bin", "", ("grn", "wms_g2bin")),
    ("tugas_out", "outbound_escalation:wms_g2bout:warehouse", "", ("picking_task", "wms_g2bout")),
    ("inspection_assigned", "ins_assigned:ins_85336a5c6fc8:user_5ed4ef1f6ebf", "", ("inspection", "ins_85336a5c6fc8")),
    ("customer_owner_changed", "cust_6008614db48c:coh_1f102da06286", "", ("customer", "cust_6008614db48c")),
    ("kas_keluar_diputus", "pkk_afdb3c6f64fc:ditolak#user_d3f7374bfc9f", "", ("cash_out_request", "pkk_afdb3c6f64fc")),
    ("budget", "budget:ent_ksc:operasional:2026-12", "", ("", "")),
])
async def test_setiap_notifikasi_menyebut_dokumennya(aplikasi, notif_type, ref, action_id, harap):
    await db.wms_tasks.delete_many({"id": {"$in": ["wms_g2bin", "wms_g2bout"]}})
    await db.wms_tasks.insert_many([{"id": "wms_g2bin", "flow_type": "inbound"}, {"id": "wms_g2bout", "flow_type": "outbound"}])
    n = await create_notification(notif_type=notif_type, title="x", body="", ref=ref, action_id=action_id, dedupe=False)
    assert (n["doc_type"], n["doc_id"]) == harap
    lama = {k: v for k, v in n.items() if k not in ("doc_type", "doc_id", "_id")}   # notifikasi sebelum G2-B
    assert (await attach_doc_refs([lama]))[0]["doc_type"] == harap[0]


async def test_rujukan_eksplisit_dipakai_apa_adanya(aplikasi):
    n = await create_notification(notif_type="x", title="x", body="", ref="po_a9", dedupe=False,
                                  doc_type="sales_order", doc_id="so_z")
    assert (n["doc_type"], n["doc_id"]) == ("sales_order", "so_z")


async def test_penutupan_tahap_lama_tidak_menutup_giliran_baru(akun):
    u = await akun("warehouse", entitas=(KSC,))
    doc = await _so("so_tutup", "confirmed")
    await tns.notify_turn("sales_orders", doc)
    await resolve_action("turn", "sales_orders:so_tutup", kecuali_ref="turn:sales_orders:so_tutup:confirmed")
    assert await db.notifications.count_documents({"recipient_user": u["id"], "action_id": "sales_orders:so_tutup",
                                                   "resolved_at": {"$exists": False}}) == 1


async def test_sapuan_melanjutkan_dari_batas_sebelumnya(akun, monkeypatch):
    """500 giliran terlama yang belum selesai tidak menghalangi giliran sesudahnya diperiksa."""
    u = await akun("warehouse", entitas=(KSC,))
    await db.notifications.delete_many({})
    tns._SAMPAI["created_at"] = ""
    await _so("so_s1", "confirmed")
    for i, sid in enumerate(["so_s1", "so_hilang"]):
        await db.notifications.insert_one({"id": f"n{i}", "type": "turn", "recipient_user": u["id"], "action_type": "turn",
                                           "action_id": f"sales_orders:{sid}", "ref": f"turn:sales_orders:{sid}:confirmed",
                                           "created_at": f"2026-12-2{i}T00:00:00+00:00"})
    assert await tns.tutup_yang_beres(batas=1) == 0
    assert await tns.tutup_yang_beres(batas=1) == 1


# ── Putaran 2: terbaca berlaku per orang, dan kabar tidak menyembunyikan pekerjaan lama ────────────────────────────
async def test_dibaca_satu_orang_tidak_menutup_giliran_rekannya(klien, akun, sesi):
    """Pesanan tanpa permintaan faktur cukup diketahui: yang membaca selesai, rekannya masih perlu diberi tahu."""
    a, b = await akun("finance", entitas=(KSC,)), await akun("finance", entitas=(KSC,))
    ha, hb = await sesi(a), await sesi(b)
    doc = await _so("so_rekan", "shipped", needs_tax_invoice=False)
    assert await tns.notify_turn("sales_orders", doc)
    assert await _giliran(klien, ha, "so_rekan") and await _giliran(klien, hb, "so_rekan")
    await notification_read.mark_read({"action_id": "sales_orders:so_rekan"}, a["id"])
    tns._SAMPAI["created_at"] = ""
    assert await tns.tutup_yang_beres() == 1, "hanya milik yang membaca yang ditutup"
    assert not await _giliran(klien, ha, "so_rekan")
    assert await _giliran(klien, hb, "so_rekan"), "belum dibaca rekannya"
    n = await db.notifications.find_one({"action_id": "sales_orders:so_rekan", "recipient_user": b["id"]})
    assert not n.get("read") and "resolved_at" not in n
    # faktur terbit = pekerjaannya selesai untuk semua orang
    await db.tax_invoices.insert_one({"id": "fp_rekan", "order_id": "so_rekan", "status": "normal", "entity_id": KSC})
    tns._SAMPAI["created_at"] = ""
    await tns.tutup_yang_beres()
    assert not await _giliran(klien, hb, "so_rekan")


async def test_kabar_terbaca_tidak_menyembunyikan_pekerjaan_lama(klien, akun, sesi):
    u = await akun("warehouse", entitas=(KSC,))
    h = await sesi(u)
    doc = await _so("so_tua", "confirmed")
    assert await tns.notify_turn("sales_orders", doc)
    await db.notifications.update_many({"action_id": "sales_orders:so_tua"}, {"$set": {"created_at": "2026-11-01T00:00:00+00:00"}})
    await db.notifications.insert_many([{
        "id": f"ntf_kabar_{u['id']}_{i}", "type": "turn", "recipient_user": u["id"], "read": True, "entity_id": KSC,
        "action_type": "turn", "action_id": f"sales_orders:so_kbr_{i}", "ref": f"turn:sales_orders:so_kbr_{i}:cancelled#{u['id']}",
        "title": f"Pesanan dibatalkan: SO-{i}", "body": "", "created_at": f"2026-12-20T00:{i // 60:02d}:{i % 60:02d}+00:00"}
        for i in range(320)])
    assert await _giliran(klien, h, "so_tua"), "pekerjaan lama tertutup kabar yang sudah dibaca"
