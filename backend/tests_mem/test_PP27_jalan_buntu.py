"""PP-27 — pintu yang dulu buntu di sekitar mengubah pesanan: barang yang sama di dua baris, barang kurang di gudang, sisa yang ditutup belakangan,
persetujuan harga yang gugur, dan kabar yang menyuruh orang mengerjakan yang pasti ditolak."""
import pytest

from core_utils import now_iso
from tests_mem.pembantu_pp27 import (barang, dunia, kain, pesan, ajukan, pratinjau, putus, so_kini, tugas, ambil, setuju, kirim, roll_pesanan,  # noqa: F401
                                     dipegang, g6b)

pytestmark = pytest.mark.anyio
SISA = {"reason": "Toko tidak jadi mengambil sisanya"}


async def _tutup(klien, d, oid):
    """Tutup sisa oleh Admin; bila wajib persetujuan orang lain, manajer yang memutus."""
    r = await klien.post(f"/api/sales-orders/{oid}/close-remaining", headers=d["adm"], json=SISA)
    if r.status_code == 202:
        r = await klien.post(f"/api/sales-orders/{oid}/cancel-request/decision", headers=d["h_man"], json={"decision": "approve", "note": "setuju"})
    return r


async def _kembar(klien, db, d, kain):
    """Merah 100 @ 10.000 dan merah 50 @ 8.000, masing-masing barisnya sendiri."""
    so = await pesan(klien, db, d, kain, konfirmasi=False, items=[
        {"product_id": kain["merah"], "quantity": 100, "unit": "meter"}, {"product_id": kain["merah"], "quantity": 50, "unit": "meter"}])
    from services.config_service import compute_order_pricing
    items = [dict(i) for i in so["items"]]
    items[1]["price"] = 8000.0
    pr = await compute_order_pricing(items, entity_id=g6b.KSC)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {k: pr[k] for k in ("items", "total_amount", "net_subtotal", "dpp", "ppn_amount", "grand_total")}})
    for langkah, isi in (("review-release", {"note": "uji", "hold": True}), ("approve", None), ("review-release", {})):
        r = await klien.post(f"/api/sales-orders/{so['id']}/{langkah}", headers=d["adm"], **({"json": isi} if isi is not None else {}))
        assert r.status_code == 200, r.text
    so = await so_kini(db, so["id"])
    per = {a["line_id"]: a["id"] for a in so["allocations"]}
    assert len(per) == 2, so["allocations"]
    return so, per


async def _satu_tugas(klien, db, d, oid, alokasi, kirimkan=True):
    from services.shipment_service import dispatch_task
    t = await db.wms_tasks.find_one({"order_id": oid, "allocation_id": alokasi}, {"_id": 0})
    await ambil(klien, db, d, t, semua=kirimkan)
    if kirimkan:
        await klien.post(f"/api/outbound/so/{oid}/loading-check/override", headers=d["h_man"], json={"reason": "uji tanpa alat baca"})
        await dispatch_task(await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0}), None, "Gudang")


# ── PG-007 ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dikirim,harga", [("#1", 10000), ("#2", 8000)])
async def test_sisa_barang_di_dua_baris_bisa_ditutup(klien, db, dunia, kain, dikirim, harga):
    """Satu baris terkirim, baris satunya tidak jadi: yang tersisa baris yang benar, dengan harganya sendiri."""
    from services import gl_service as gl
    so, per = await _kembar(klien, db, dunia, kain)
    lid = kain["merah"] + ("" if dikirim == "#1" else "#2")
    await _satu_tugas(klien, db, dunia, so["id"], per[lid])
    r = await _tutup(klien, dunia, so["id"])
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    [it] = kini["items"]
    assert (it["price"], it["quantity"], kini["status"]) == (harga, 100 if dikirim == "#1" else 50, "shipped")
    buku = await gl.order_revenue_recognized(so["id"])
    assert kini["grand_total"] == pytest.approx(buku["revenue"] + buku["ppn"]) == pytest.approx(it["price"] * it["quantity"] * 1.11)
    assert not any(a.get("line_id") for a in kini["allocations"]) and [c["quantity"] for c in kini["closed_lines"]] == [50 if dikirim == "#1" else 100]
    assert await roll_pesanan(db, so["id"]) == sorted(e["roll_id"] for a in kini["allocations"] for e in a["rolls"])


async def test_batal_satu_baris_barang_kembar(klien, db, dunia, kain):
    """Barang pesanan khusus yang sama di dua baris: yang dibatalkan hanya barisnya; roll, tugas, dan nilai baris satunya tetap."""
    from services import so_line_cancel_service as slc
    so, per = await _kembar(klien, db, dunia, kain)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.special_order_item_id": "odi_1", "items.1.special_order_item_id": "odi_2"}})
    await _satu_tugas(klien, db, dunia, so["id"], per[kain["merah"] + "#2"], kirimkan=False)      # baris yang tetap sudah mulai diambil
    r = await slc.cancel_line(await so_kini(db, so["id"]), "odi_1", "Toko batal yang merah pertama", {"id": "u", "name": "Admin Sales", "role": "admin"})
    kini = await so_kini(db, so["id"])
    assert r["released_qty"] == 100 and [(i["quantity"], i["price"]) for i in kini["items"]] == [(50, 8000)]
    [a] = kini["allocations"]
    assert a["id"] == per[kain["merah"] + "#2"] and "line_id" not in a and kini["grand_total"] == pytest.approx(400_000 * 1.11)
    assert await dipegang(db, so["id"], kain["merah"]) == 50
    assert [(t["allocation_id"], t["quantity"], t["picked_qty"]) for t in await tugas(db, so["id"])] == [(a["id"], 50, 50)]


# ── PG-031, PG-032 ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("dp", [0, 500_000, 1_942_500])
async def test_barang_kurang_di_gudang(klien, db, dunia, kain, dp):
    """Dibayar atau belum: jumlahnya turun dengan alasan, jumlah semula tersimpan, sales dikabari, dan kelebihan bayarnya jadi titipan."""
    so = await pesan(klien, db, dunia, kain, dp=dp)
    [t] = await tugas(db, so["id"], kain["merah"])
    await ambil(klien, db, dunia, t)
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/escalate", headers=dunia["adm"], params={"reason": "Satu roll tidak ketemu di rak"})
    assert r.status_code == 200, r.text
    alamat = f"/api/outbound/tasks/{t['id']}/resolve-escalation"
    r = await klien.post(alamat, headers=dunia["adm"], params={"adjusted_qty": 50})
    assert r.status_code == 400 and "Alasan" in r.text, r.text
    r = await klien.post(alamat, headers=dunia["adm"], params={"adjusted_qty": 50, "resolution_notes": "roll kedua hilang, toko diberi tahu"})
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    it = next(i for i in kini["items"] if i["product_id"] == kain["merah"])
    assert (it["quantity"], it["quantity_ordered_original"]) == (50, 100) and kini["grand_total"] == 1_387_500
    kabar = await db.notifications.find({"recipient_user": dunia["sales"]["id"], "title": {"$regex": "kurang di gudang"}}, {"_id": 0}).to_list(None)
    assert any(so["number"] in k["title"] and "100 menjadi 50" in k["body"] and "roll kedua hilang" in k["body"] for k in kabar), kabar
    lebih = max(dp - 1_387_500, 0)
    assert sum(float(x["amount"]) for x in (kini.get("titipan_harga_turun") or {}).values()) == lebih and float(kini.get("paid_total") or 0) == dp - lebih


# ── PG-743, PG-752 ───────────────────────────────────────────────────────────
async def test_sisa_ditutup_sesudah_semua_kiriman_diterima_jadi_selesai(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    await db.shipments.update_many({"order_id": so["id"]}, {"$set": {"logistics_status": "completed", "status": "delivered"}})
    r = await _tutup(klien, dunia, so["id"])
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert kini["status"] == "done" and kini["delivered_via"] == "pod" and not kini.get("saga_lock")


async def test_kiriman_terakhir_gagal_menyebut_jalan_keluarnya(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "meter"}])
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    await db.shipments.update_many({"order_id": so["id"]}, {"$set": {"logistics_status": "failed"}})
    nomor = (await db.shipments.find_one({"order_id": so["id"]}))["shipment_no"]
    for r in (await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=dunia["adm"], json=SISA), await _tutup(klien, dunia, so["id"])):
        assert r.status_code == 409 and nomor in r.text and "membatalkan surat jalan" in r.text, r.text


# ── PG-1256 ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["harga", "hapus"])
@pytest.mark.parametrize("diperiksa", [True, False])
async def test_harga_khusus_yang_gugur_tidak_menggantung_pesanannya(klien, db, dunia, kain, cara, diperiksa):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    pa = [{"id": "ap1", "type": "special_price", "status": "pending", "product_id": kain["linen"], "product_name": "Linen Polos", "required_role": "manager", "requested_at": now_iso()}]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "waiting_approval", "pending_approvals": pa, **(
        {"release": {"requested": True, "hold": False, "by": "Admin Sales", "at": now_iso()}, "verification": {"status": "verified"}} if diperiksa else {})}})
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["linen"], **({"price": 14000} if cara == "harga" else {"remove": True})}]})
    assert [p["status"] for p in kini["pending_approvals"]] == ["cancelled"] and kini["status"] == ("confirmed" if diperiksa else "approved"), kini["status"]


async def test_pesanan_lama_yang_menunggu_tidak_disetujui_sendiri(klien, db, dunia, kain):
    """Menunggu persetujuan tanpa ada pengajuan harga yang gugur: mengubah barangnya tidak menyetujui pesanannya."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "waiting_approval", "pending_approvals": []}})
    assert (await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 60}]}))["status"] == "waiting_approval"


# ── PG-742, PG-1253, PG-1260: orang lain diberi tahu ─────────────────────────────────────────
async def test_pemutus_pesanan_melihat_perubahan_yang_menunggu(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 500}]})).json()
    m = (await klien.get(f"/api/sales-orders/{so['id']}", headers=dunia["h_man"])).json()["perubahan_menunggu"]
    assert m["number"] == amd["number"] and [(c["label"], c["from"], c["to"]) for c in m["changes"]] == [("Jumlah", 50, 500)] and m["delta"] > 0


async def test_gudang_dikabari_menahan_lalu_melanjutkan(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 25}]})).json()
    q = {"type": "ubah_pesanan_gudang", "ref": {"$regex": amd["id"]}}
    assert "tahan dulu Linen Polos" in (await db.notifications.find_one(q))["title"]
    await putus(klien, dunia["h_man"], amd["id"], "reject", "tidak jadi dikurangi")
    assert await db.notifications.find_one({**q, "title": {"$regex": "lanjutkan pengambilan"}})
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 90}]})).json()
    assert not await db.notifications.find_one({"type": "ubah_pesanan_gudang", "ref": {"$regex": amd["id"]}}), "menambah tidak menahan gudang"


async def test_giliran_gudang_berhenti_selama_tutup_sisa_menunggu(klien, db, dunia, kain):
    from services import turn_notification_service as turn
    so = await pesan(klien, db, dunia, kain)
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    await turn.check_doc("sales_orders", so["id"])

    async def giliran():
        return [n["title"] async for n in db.notifications.find({"type": "turn", "action_id": f"sales_orders:{so['id']}", "resolved_at": {"$exists": False}}, {"_id": 0, "title": 1})]
    assert giliran and all("Lanjutkan pengiriman sisa" in t for t in await giliran()) and await giliran()
    req = {"id": "scr_1", "status": "pending", "action": "close_remaining", "requested_at": now_iso()}
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"cancel_request": req}})
    await turn.check_doc("sales_orders", so["id"])
    assert await giliran() and all("tunggu keputusan" in t for t in await giliran()), await giliran()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"cancel_request.status": "rejected"}})
    await turn.check_doc("sales_orders", so["id"])
    assert await giliran() and all("Lanjutkan pengiriman sisa" in t for t in await giliran()), await giliran()
