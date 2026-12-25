"""G1-H (tinjauan 5) — pesanan khusus mengikuti order makloonnya sampai akhir: biaya yang belum lengkap saat harga dikunci
dilengkapi, status bergerak sesudah klaim selisih diputus, dan bahan yang masih di mitra disebut sesudah order batal."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, uid, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.fixture
async def d(db):
    return await buat_dunia(db)


async def _harga_bahan(db, d, harga):
    from services.costing_service import invalidate_wac_cache
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": harga}})
    invalidate_wac_cache()   # harga pokok bahan disimpan 5 detik


async def _kunci(klien, h, od, harga):
    for jalur in ("pic-prices", "lock-price"):   # biaya belum lengkap: harga jualnya diisi petugas dulu
        r = await klien.post(f"/api/special-orders/{od['id']}/{jalur}", headers=h, json={"unit_price": harga})
        assert r.status_code == 200, r.text


async def _harga(db, od):
    return (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["pricing"]


async def _rugi(db, od):
    return await db.notifications.count_documents({"ref": {"$regex": od["id"]}, "type": "special_order_price_loss"})


async def test_biaya_belum_lengkap_dilengkapi_saat_realisasi(klien, kepala_admin, db, d):
    """Harga pokok bahan belum ada saat harga dikunci, lalu diisi: Realisasi menghitung ulang biayanya dan memberi tahu rugi."""
    await _harga_bahan(db, d, 0)
    w = await warna(db, d)   # jasa 9.000
    od = await pesanan(db, d, w, kunci=False)
    await _kunci(klien, kepala_admin, od, 25000)
    p = await _harga(db, od)
    assert (p["cost_price"], p["cost_incomplete"]) == (9000, True) and not await _rugi(db, od)
    await _harga_bahan(db, d, 20000)
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    p = await _harga(db, od)
    assert (p["cost_price"], p["cost_incomplete"], p["loss"], p["final_unit_price"]) == (29000, False, True, 25000)
    assert (p["material_cost_unit"], p["service_cost_unit"], p["cost_note"]) == (20000, 9000, "")
    assert await _rugi(db, od) == 1
    assert (await db.products.find_one({"id": w["v"]}, {"_id": 0}))["harga_pokok"] == 29000
    await _harga_bahan(db, d, 30000)   # sudah lengkap: tidak bergeser lagi
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    assert (await _harga(db, od))["cost_price"] == 29000 and await _rugi(db, od) == 1


async def test_biaya_masih_belum_lengkap_tidak_menambah_riwayat(klien, kepala_admin, db, d):
    await _harga_bahan(db, d, 0)
    od = await pesanan(db, d, await warna(db, d), kunci=False)
    await _kunci(klien, kepala_admin, od, 25000)
    r = await realisasi(klien, kepala_admin, od, d)   # tinjauan 6: nilai ordernya belum bisa dihitung
    assert r.status_code == 400 and "Harga pokok bahan" in r.json()["detail"] and await spk_pesanan(db, od) == [], r.text
    await _harga_bahan(db, d, 20000)
    kini = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert kini["pricing"]["cost_incomplete"] is True and kini["pricing"]["cost_price"] == 9000
    assert not any("dihitung ulang" in (h.get("note") or "") for h in kini["status_history"])


async def _diterima(db, mko, *, hasil, status="partial", klaim="pending_approval"):
    """Hasil langkah terakhir diterima; selisihnya menunggu putusan."""
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {
        "status": status, "steps.0.status": "received", "steps.0.actual_output_qty": hasil, "steps.0.received_at": now_iso(),
        "steps.0.claim": {"status": klaim, "action": "terima_catatan", "amount": 0.0, "reason": "susut", "submitted_by": "Orang Lain",
                          "shortage_qty": round(100 - hasil, 2), "history": []}}})


@pytest.mark.parametrize("hasil,akhir", [(99.0, "ready"), (80.0, "in_production")])
async def test_klaim_selisih_diputus_menggerakkan_pesanan(klien, kepala_admin, db, d, hasil, akhir):
    """Order makloon tertahan "Sebagian" sampai klaimnya diputus. Dulu sesudah diputus pesanannya tetap "Diproduksi"."""
    od = await pesanan(db, d, await warna(db, d))
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    mko, = await spk_pesanan(db, od)
    await _diterima(db, mko, hasil=hasil)
    r = await klien.post(f"/api/makloon-orders/{mko['id']}/claim/approve", headers=kepala_admin, json={"step_seq": 1, "note": "wajar"})
    assert r.status_code == 200, r.text
    assert (await db.makloon_orders.find_one({"id": mko["id"]}, {"_id": 0}))["status"] == "completed"
    assert (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["status"] == akhir   # 80 dari 100 belum cukup


async def test_bahan_di_mitra_disebut_sesudah_order_batal(klien, kepala_admin, db, d):
    od = await pesanan(db, d, await warna(db, d))
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    mko, = await spk_pesanan(db, od)
    roll = uid("roll")
    await db.inventory_rolls.insert_one({"id": roll, "product_id": d["m"], "entity_id": KSC, "status": "subcon", "length_remaining": 60.0,
                                         "unit": "yard", "bucket_ref": {"id": mko["steps"][0]["issue_ref"]}, "created_at": now_iso()})
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"status": "in_process", "steps.0.status": "issued"}})

    async def panel():
        r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)
        assert r.status_code == 200, r.text
        return [x for x in r.json()["items"][0]["warnings"] if "masih di" in x]
    assert await panel() == []
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/cancel", headers=kepala_admin,
                         json={"reason": "mitra tidak sanggup"})
    assert r.status_code == 200, r.text
    kalimat, = await panel()
    assert "60 yard" in kalimat and mko["mko_number"] in kalimat and "Pencelup A" in kalimat
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"length_remaining": 25.0}})   # sebagian sudah kembali
    assert "25 yard" in (await panel())[0]
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"status": "available"}})
    await db.makloon_orders.update_one({"id": mko["id"]}, {"$set": {"steps.0.awaiting_return": False, "material_at_partner": False}})
    assert await panel() == []
