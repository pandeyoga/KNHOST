"""G1-H (tinjauan 7, F1) — PO yang ditolak padahal barangnya sudah datang tidak menjadi buntu.

Dulu menolak perubahan PO mematikan seluruh PO: barang yang sudah masuk gudang tidak bisa ditagih, diretur, maupun dilanjutkan.
Kini menolak perubahan = kembali ke isi yang terakhir disetujui; PO yang belum pernah berlaku ditutup sebatas yang sudah datang."""
import pytest

from core_utils import now_iso
from test_GB_G1H_ubah_po_menunggu import _batas, _terima, _ubah  # noqa: F401 — `_batas` = fixture
from test_latih_s2_amandemen_po import bahan, buat_po, tagih, terima_sebagian, tugas, uid  # noqa: F401

pytestmark = pytest.mark.anyio


async def _tolak(klien, h, po, alasan="Jangan ditutup, sisanya masih ditunggu"):
    r = await klien.post(f"/api/purchase-orders/{po['id']}/reject", headers=h, json={"reason": alasan})
    assert r.status_code == 200, r.text
    return r.json()


async def _kini(db, po):
    return await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})


async def _terbuka(db, po):
    return [(t["status"], t["expected_qty"]) for t in await tugas(db, po["id"]) if t["status"] not in ("completed", "cancelled", "qc_pending")]


# ═══ Menolak perubahan ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_tutup_sisa_ditolak_kembali_diterima_sebagian(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    tid = await terima_sebagian(klien, kepala_admin, db, bahan, po, 600)
    await db.wms_tasks.update_one({"id": tid}, {"$set": {"status": "completed"}})
    await _ubah(klien, bahan, po, quantity=600)
    d = await _tolak(klien, kepala_admin, po)
    kini = await _kini(db, po)
    assert (d["status"], kini["status"], kini["approval_status"]) == ("partial", "partial", "not_required"), kini["status"]
    assert (kini["items"][0]["quantity"], kini["items"][0]["received_qty"], kini["total_amount"], kini["grand_total"]) == (1000, 600, 10_000_000, 11_100_000)
    tolak = kini["perubahan_ditolak"]
    assert (tolak["reason"], tolak["by"]) == ("Jangan ditutup, sisanya masih ditunggu", kini["rejected_by"]) and "isi_berlaku" not in kini
    assert kini["version"] == 3 and "ditolak" in kini["amendments"][-1]["reason"].lower() and "Diterima sebagian" in d["pesan"]
    assert await _terbuka(db, po) == [("waiting_goods", 400)]   # sisanya ditunggu lagi
    r = await tagih(klien, bahan, po, 600)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


async def test_harga_barang_naik_ditolak_kembali_ke_harga_lama_tanpa_barang(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, price=13_000, notes="Pemasok minta naik", expected_delivery_date="2027-03-01")
    await _ubah(klien, bahan, po, quantity=1200, price=13_000)   # perubahan susulan: yang berlaku tetap isi semula
    await _tolak(klien, kepala_admin, po, "Harga kemahalan")
    kini = await _kini(db, po)
    assert (kini["status"], kini["items"][0]["price"], kini["items"][0]["quantity"], kini.get("notes") or "", kini.get("expected_delivery_date") or "") == ("pending", 10_000, 1000, "", "")
    assert await _terbuka(db, po) == [("waiting_goods", 1000)]
    d = await _ubah(klien, bahan, po, notes="Titip salam")   # berjalan biasa lagi
    assert d["status"] == "pending" and "perubahan_ditolak" not in await _kini(db, po)


async def test_barang_datang_selagi_menunggu_lalu_ditolak(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, quantity=6000)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 1000}})   # statusnya tetap menunggu
    d = await _tolak(klien, kepala_admin, po)
    kini = await _kini(db, po)
    assert (d["status"], kini["items"][0]["quantity"], kini["items"][0]["received_qty"]) == ("completed", 1000, 1000)
    assert await _terbuka(db, po) == []


async def test_disetujui_lalu_perubahan_berikutnya_ditolak_kembali_ke_yang_disetujui(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, quantity=6000)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200 and "isi_berlaku" not in await _kini(db, po), r.text
    await _ubah(klien, bahan, po, quantity=9000)
    await _tolak(klien, kepala_admin, po)
    kini = await _kini(db, po)
    assert (kini["status"], kini["approval_status"], kini["items"][0]["quantity"]) == ("pending", "approved", 6000)


async def test_perubahan_lama_tanpa_salinan_disusun_dari_riwayat(klien, kepala_admin, db, bahan):  # noqa: F811
    """PO yang sudah menunggu sebelum aturan ini hanya punya potret ringkas."""
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _ubah(klien, bahan, po, quantity=600)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$unset": {"isi_berlaku": ""}})
    await _tolak(klien, kepala_admin, po)
    kini = await _kini(db, po)
    assert (kini["status"], kini["items"][0]["quantity"], kini["grand_total"]) == ("partial", 1000, 11_100_000)


async def test_barang_tambahan_yang_telanjur_datang_tidak_hilang(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    lain = uid("prd")
    await db.products.insert_one({"id": lain, "name": "Barang tambahan", "sku": f"T-{lain[-6:]}", "base_unit": "yard", "stage": "grey", "status": "active",
                                  "lifecycle": "produksi", "harga_pokok": 60_000, "price": 70_000, "is_active": True, "created_at": now_iso()})
    d = await _ubah(klien, bahan, po, items=[{"product_id": bahan["pid"], "quantity": 1000, "unit": "yard", "price": 10_000},
                                            {"product_id": lain, "quantity": 1000, "unit": "yard", "price": 60_000}])
    assert d["status"] == "waiting_approval"
    await db.purchase_orders.update_one({"id": po["id"], "items.product_id": lain}, {"$set": {"items.$.received_qty": 50}})
    await _tolak(klien, kepala_admin, po)
    kini = await _kini(db, po)
    assert [(i["product_id"], i["quantity"], i.get("received_qty")) for i in kini["items"]] == [(bahan["pid"], 1000, 0), (lain, 50, 50)]
    assert kini["status"] == "partial" and kini["total_amount"] == 13_000_000 and kini["grand_total"] > kini["total_amount"]


async def test_tugas_selisih_terbuka_lagi(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    tid = uid("pvt")
    await db.po_variance_tasks.insert_one({"id": tid, "po_id": po["id"], "status": "pending_amendment", "decision": "amend", "line_key": "L1", "product_id": bahan["pid"]})
    await _ubah(klien, bahan, po, quantity=600)
    await _tolak(klien, kepala_admin, po)
    t = await db.po_variance_tasks.find_one({"id": tid})
    assert t["status"] == "open" and not t.get("decision")


# ═══ Belum pernah disetujui ══════════════════════════════════════════════════════════════════════════════════════════
async def _baru_menunggu(db, bahan, terima=0.0):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "status": "waiting_approval", "approval_status": "pending", "approval_required": True, "approval_reason": "amount_threshold", "items.0.received_qty": terima}})
    return po


async def test_belum_pernah_disetujui_tanpa_barang_tetap_ditolak(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await _baru_menunggu(db, bahan)
    d = await _tolak(klien, kepala_admin, po, "Tidak perlu")
    assert (d["status"], d["approval_status"], d["rejection_reason"]) == ("rejected", "rejected", "Tidak perlu") and await tugas(db, po["id"]) == []


async def test_belum_pernah_disetujui_barang_telanjur_datang(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await _baru_menunggu(db, bahan, 600)
    await db.wms_tasks.insert_one({"id": uid("tsk"), "flow_type": "inbound", "status": "waiting_goods", "po_id": po["id"], "product_id": bahan["pid"],
                                   "warehouse_id": bahan["wid"], "entity_id": po["entity_id"], "expected_qty": 400, "received_qty": 0, "unit": "yard"})
    d = await _tolak(klien, kepala_admin, po, "Pemasok salah")
    kini = await _kini(db, po)
    assert (d["status"], kini["status"], kini["approval_status"], kini["rejection_reason"], kini["items"][0]["received_qty"]) == \
        ("closed_short", "closed_short", "rejected", "Pemasok salah", 600)
    assert await _terbuka(db, po) == [] and "ditagih" in d["pesan"] and "diretur" in d["pesan"]
    r = await tagih(klien, bahan, po, 600)
    assert r.status_code == 200, r.text
    r = await tagih(klien, bahan, po, 100)
    assert r.status_code == 400   # hanya yang sudah diterima


# ═══ PO lama yang telanjur "Ditolak" ═════════════════════════════════════════════════════════════════════════════════
async def _telanjur(klien, db, bahan):  # noqa: F811
    """Keadaan yang ditinggalkan aturan lama: PO diterima 600, sisanya ditutup, lalu ditolak."""
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _ubah(klien, bahan, po, quantity=600)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$unset": {"isi_berlaku": ""}, "$set": {
        "status": "rejected", "approval_status": "rejected", "rejected_by": "Pak Lama", "rejection_reason": "Jangan ditutup", "rejected_at": now_iso()}})
    return po


async def test_po_lama_ditolak_diselesaikan(klien, db, bahan):  # noqa: F811
    po = await _telanjur(klien, db, bahan)
    r = await tagih(klien, bahan, po, 600)
    assert r.status_code == 400 and "rejected" not in r.text and "Lanjutkan PO ini" in r.text, r.text   # menyebut jalan keluarnya
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 200, r.text
    kini = await _kini(db, po)
    assert (r.json()["status"], kini["status"], kini["items"][0]["quantity"], kini["perubahan_ditolak"]["by"]) == ("partial", "partial", 1000, "Pak Lama")
    r = await tagih(klien, bahan, po, 600)
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 409


async def test_po_lama_tidak_bisa_disusun_ulang_ditutup_sebatas_yang_datang(klien, db, bahan):  # noqa: F811
    po = await _telanjur(klien, db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"amendments.0.snapshot_before.grand_total": 9_999}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 200 and r.json()["status"] == "closed_short", r.text
    assert (await tagih(klien, bahan, po, 600)).status_code == 200


async def test_po_ditolak_tanpa_barang_tidak_dihidupkan(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await _baru_menunggu(db, bahan)
    await _tolak(klien, kepala_admin, po)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 409 and (await _kini(db, po))["status"] == "rejected"


# ═══ PR asalnya ══════════════════════════════════════════════════════════════════════════════════════════════════════
async def _dengan_pr(db, bahan, po, *, qty=1000, voided=False, terbeli=0.0):  # noqa: F811
    prid = uid("pr")
    rekam = {"type": "purchase_order", "ref_id": po["id"], "ref_number": po["po_number"], "qty": 0 if voided else qty, **({"qty": qty, "voided": True} if voided else {})}
    await db.purchase_requisitions.insert_one({
        "id": prid, "number": f"PR/{prid[-6:]}", "entity_id": po["entity_id"], "status": "approved" if voided else "converted", "po_id": "" if voided else po["id"],
        "items": [{"line_no": 1, "product_id": bahan["pid"], "sku": f"S2-{bahan['pid'][-6:]}", "quantity": qty, "unit": "yard", "fulfillment_mode": "purchase",
                   "realized_qty": terbeli if voided else qty, "realizations": [rekam]}], "created_at": now_iso(), "updated_at": now_iso()})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"pr_ids": [prid], "pr_id": prid}})
    return prid


async def _tercatat(db, prid, po):
    from services.pr_sourcing_service import jumlah_tercatat
    pr = await db.purchase_requisitions.find_one({"id": prid}, {"_id": 0})
    return jumlah_tercatat(pr, po["id"]), pr["items"][0]["realized_qty"], pr["status"]


async def test_pr_tetap_terbeli_sesudah_perubahan_ditolak(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    prid = await _dengan_pr(db, bahan, po)
    await _ubah(klien, bahan, po, quantity=600)
    assert (await _tercatat(db, prid, po))[0] == 600
    await _tolak(klien, kepala_admin, po)
    assert await _tercatat(db, prid, po) == (1000, 1000, "converted")   # tidak terbuka untuk dibeli dua kali


async def test_po_lama_mencatat_lagi_di_pr(klien, db, bahan):  # noqa: F811
    po = await _telanjur(klien, db, bahan)
    prid = await _dengan_pr(db, bahan, po, voided=True)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 200 and r.json()["status"] == "partial", r.text
    assert await _tercatat(db, prid, po) == (1000, 1000, "converted")


async def test_po_lama_yang_sisanya_sudah_dibeli_ulang_tidak_menunggu_barang_lagi(klien, db, bahan):  # noqa: F811
    po = await _telanjur(klien, db, bahan)
    prid = await _dengan_pr(db, bahan, po, voided=True, terbeli=1000.0)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/lanjutkan-ditolak", headers=bahan["h_buat"], json={})
    assert r.status_code == 200 and r.json()["status"] == "closed_short", r.text
    assert (await _tercatat(db, prid, po))[1] == 1000
