"""PP-28 — satu gerbang ke gudang, satu jalan kembali: Lepas roll tidak mematikan pesanan, dan pesanan yang belum disetujui atau sedang
diajukan batal tidak pernah sampai ke gudang (A15, C19, C32).

    cd backend && python -m pytest tests_mem/test_PP28_satu_gerbang.py -q -n 0
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from pembantu_c5 import (JUTA, KSC, _barang, _bayar, _biasa, _dipesan, _id, _lepas, _n, _pesan, _pesanan_khusus, _so, _toko, _tugas, siap)  # noqa: F401

pytestmark = pytest.mark.anyio
ALASAN = "toko minta ditunda"


def _jam(n: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=n)).isoformat()


async def _lepas_semua(klien, h, oid: str, alasan: str = ALASAN, harap: int = 200):
    r = await klien.post(f"/api/sales-orders/{oid}/items/semua/release-rolls", headers=h, json={"roll_ids": [], "reason": alasan})
    assert r.status_code == harap, r.text
    return r.json()


async def _pesan_ulang(klien, h, oid: str, harap: int = 200):
    r = await klien.post(f"/api/sales-orders/{oid}/extend-reservation", headers=h, json={"pesan_ulang": True})
    assert r.status_code == harap, r.text
    return r.json()


async def _roll(db, oid: str) -> float:
    return round(sum([r["length_remaining"] async for r in db.inventory_rolls.find({"reserved_ref.id": oid})]), 2)


def _putusan(tipe: str = "nilai", jam: float = 0, **lain) -> dict:
    return {"id": _id("soappr"), "type": tipe, "required_role": "manager", "status": "pending", "requested_at": _jam(jam), "requested_by": "Sales",
            "amount": JUTA, **lain}


async def _butuh_persetujuan(db, oid: str, status: str = "waiting_approval", jam: float = 0, **lain) -> str:
    p = _putusan(jam=jam)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": status, "pending_approvals": [p], "approval_required": True, **lain}})
    return p["id"]


async def _putuskan(klien, siap, oid: str, pid: str, apa: str = "approve", harap: int = 200):
    r = await klien.post(f"/api/sales-orders/{oid}/approvals/{pid}/decide", headers=siap["h"], json={"decision": apa, "notes": "sudah dicek"})
    assert r.status_code == harap, r.text
    return r.json()


async def _sapu():
    from services.inventory_service import expire_old_reservations
    return await expire_old_reservations()


# ── Lepas roll: semuanya (A15) ───────────────────────────────────────────────────────────────────────────────────────
async def test_lepas_semua_pesanannya_tetap_hidup_lalu_dipesan_ulang(klien, db, siap):
    cus, prd, oid = await _biasa(klien, db, siap)
    hasil = await _lepas_semua(klien, siap["h"], oid)
    so = await _so(db, oid)
    assert (hasil["status"], so["status"], _dipesan(so), await _roll(db, oid)) == ("waiting_stock", "waiting_stock", 0, 0)
    it = so["items"][0]
    assert (it["reserved_qty"], it["backorder_qty"]) == (0, 100) and [b["backorder_qty"] for b in so["backorders"]] == [100]
    [catatan] = so["reservation_releases"]
    assert (catatan["reason"], catatan["qty"], len(catatan["roll_ids"])) == (ALASAN, 100, 1) and catatan["by"]
    assert await _sapu() == 0 and (await _so(db, oid))["status"] == "waiting_stock"          # Pending tidak gugur sendiri
    await _lepas_semua(klien, siap["h"], oid, ALASAN, 409)                                    # ditekan dua kali: tidak ada catatan kedua
    assert len((await _so(db, oid))["reservation_releases"]) == 1
    from services.backorder_service import auto_fulfill_backorders
    await auto_fulfill_backorders(prd, KSC)
    assert await _roll(db, oid) == 0, "roll yang baru dilepas orang tidak diambilnya kembali sendiri"
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    so = await _so(db, oid)
    assert (ulang["ditahan"], ulang["kurang"], so["status"], _dipesan(so), await _roll(db, oid)) == (100, 0, "reserved", 100, 100)
    assert so["reservation_expires_at"] > _jam(71), "masa tahannya mulai lagi dari awal"
    await _pesan_ulang(klien, siap["h"], oid, 409)                                            # ditekan dua kali
    assert (await _lepas(klien, siap, oid))["released"] is True and len(await _tugas(db, oid)) == 1


async def test_lepas_semua_wajib_alasan_dan_izin_pemenuhan(klien, db, siap, akun, sesi):
    _cus, _prd, oid = await _biasa(klien, db, siap)
    await _lepas_semua(klien, siap["h"], oid, "  ", 422)
    sales = await akun("sales")
    await db.sales_orders.update_one({"id": oid}, {"$set": {"sales_id": sales["id"], "created_by": sales["id"]}})
    await _lepas_semua(klien, await sesi(sales), oid, ALASAN, 403)
    r = await klien.post(f"/api/sales-orders/{oid}/release-reservation", headers=siap["h"])
    assert r.status_code == 410 and "Lepas semua roll" in r.text
    assert (await _so(db, oid))["status"] == "reserved" and await _roll(db, oid) == 100


async def test_lepas_roll_terakhir_sama_dengan_lepas_semua(klien, db, siap):
    _cus, prd, oid = await _biasa(klien, db, siap)
    roll = (await db.inventory_rolls.find_one({"reserved_ref.id": oid}))["id"]
    r = await klien.post(f"/api/sales-orders/{oid}/items/{prd}/release-rolls", headers=siap["h"], json={"roll_ids": [roll], "reason": ALASAN})
    assert r.status_code == 200 and r.json()["status"] == "waiting_stock", r.text
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(-1)}})
    await _sapu()
    assert (await _so(db, oid))["status"] == "waiting_stock"


async def test_pesanan_disetujui_dan_sudah_dibayar_tetap_disetujui(klien, db, siap):
    """PG-011 — uang, kode bayar, dan persetujuannya tidak tersangkut: pesanannya masih akan dikirim. Batas bayarnya berhenti."""
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    assert (await _lepas(klien, siap, oid))["released"] is False
    await _bayar(siap, cus, oid, 400_000)
    assert (await _so(db, oid))["pay_hold"]["due_at"]
    await _lepas_semua(klien, siap["h"], oid)
    so = await _so(db, oid)
    assert so["status"] == "approved" and so["pay_hold"] and not so["pay_hold"].get("due_at") and so["paid_total"] == 400_000
    assert so["sub_status"][0] == "menunggu_bayar" and "menunggu_stok" in so["sub_status"]
    await _bayar(siap, cus, oid, 600_000)                                                     # lunas selagi barangnya belum ada
    so = await _so(db, oid)
    assert so["status"] == "approved" and not await _tugas(db, oid), "tidak dilepas tanpa barang"
    await _pesan_ulang(klien, siap["h"], oid)
    assert (await _so(db, oid))["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100]


async def test_disetujui_lalu_barangnya_datang_turun_sendiri(klien, db, siap):
    """Rollnya dilepas semua sesudah disetujui dan diperiksa; barang berikutnya datang → ke gudang tanpa menekan apa pun, juga bila server
    mati tepat sesudah barangnya tercatat (tandanya diteruskan penyapu)."""
    from services import syarat_kirim
    from services.backorder_service import auto_fulfill_backorders
    _cus, prd, oid = await _biasa(klien, db, siap)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "approved", "release": {"requested": True, "by": "Admin"},
                                                            "verification": {"status": "verified"}}})
    await _lepas_semua(klien, siap["h"], oid)
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["status"] == "approved" and not await _tugas(db, oid)
    await _barang(db, 100, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    assert (await _so(db, oid)).get("lepas_lanjut") or (await _so(db, oid))["status"] == "confirmed"
    for t in list(syarat_kirim.LATAR):
        t.cancel()                                                                            # server mati sebelum yang di latar jalan
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100]


async def test_batas_bayar_mulai_lagi_saat_barangnya_ditahan_lagi(klien, db, siap):
    _cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"pay_hold.due_at": _jam(1)}})
    await _lepas_semua(klien, siap["h"], oid)
    await _sapu()
    await _pesan_ulang(klien, siap["h"], oid)
    so = await _so(db, oid)
    assert so["status"] == "approved" and _dipesan(so) == 100 and so["pay_hold"]["due_at"] > _jam(71)


async def test_persetujuan_sesudah_roll_dilepas_tetap_berarti(klien, db, siap):
    _cus, _prd, oid = await _biasa(klien, db, siap)
    pid = await _butuh_persetujuan(db, oid, release={"requested": True, "by": "Admin"}, verification={"status": "verified"})
    await _lepas_semua(klien, siap["h"], oid)
    assert (await _so(db, oid))["status"] == "waiting_stock"
    await _putuskan(klien, siap, oid, pid)
    so = await _so(db, oid)
    assert so["status"] == "approved" and so["sub_status"] == ["menunggu_stok"] and not await _tugas(db, oid)
    await _pesan_ulang(klien, siap["h"], oid)
    assert (await _so(db, oid))["status"] == "confirmed" and len(await _tugas(db, oid)) == 1


async def test_yang_menunggu_lebih_lama_didahulukan(klien, db, siap):
    """Pesan ulang tidak mendahului pesanan lain yang sudah menunggu barang yang sama."""
    cus, prd, oid = await _biasa(klien, db, siap)
    lain = await _pesan(klien, siap, await _toko(db), prd, qty=70)
    await db.sales_orders.update_one({"id": lain["id"]}, {"$set": {"created_at": "2026-01-01T00:00:00+00:00"}})
    await _lepas_semua(klien, siap["h"], oid)
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    assert _dipesan(await _so(db, lain["id"])) == 70 and ulang["ditahan"] == 30 and ulang["kurang"] == 70


@pytest.mark.parametrize("pemegang", ["disisihkan untuk toko lain", "ditahan", "sedang diperbaiki"])
async def test_pesan_ulang_tidak_mengambil_roll_yang_dipegang_pihak_lain(klien, db, siap, pemegang):
    """PP-06 — roll yang dilepas lalu dipegang pihak lain bukan lagi milik pesanan ini: pesan ulang bertanya ke pintu yang sama."""
    from services import pemegang_roll, roll_hold_service as rh
    _cus, prd, oid = await _biasa(klien, db, siap)
    await _lepas_semua(klien, siap["h"], oid)
    [roll] = await db.inventory_rolls.find({"product_id": prd}, {"_id": 0}).to_list(None)
    assert pemegang_roll.catatan(roll) == [] and roll["status"] == "available", "lepas roll membebaskannya sepenuhnya"
    if pemegang == "ditahan":
        await rh.hold_roll(roll, "cek noda", {"id": "u", "name": "QC"})
    elif pemegang == "sedang diperbaiki":
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"status": "wip", "repair_open": "rpr_x", "bucket_ref": {"type": "repair", "id": "rpr_x"}}})
    else:
        await pemegang_roll.sisihkan(roll, {"type": "customer", "id": "cus_lain", "name": "Toko Lain", "by": "MD", "at": now_iso()})
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    assert (ulang["ditahan"], ulang["kurang"]) == (0, 100) and await _roll(db, oid) == 0 and (await _so(db, oid))["status"] == "waiting_stock"


# ── pesanan draf lama (PG-002, PG-718, PG-726) ───────────────────────────────────────────────────────────────────────
async def _draf_lama(klien, db, siap, masih: float = 0.0) -> tuple:
    """Pesanan 100 yang dulu "Lepas reservasi"; `masih` = panjang yang terkunci lagi karena drafnya sempat diubah."""
    cus = await _toko(db)
    prd = await _barang(db, *([masih] if masih else []), 100 - masih)
    oid = (await _pesan(klien, siap, cus, prd))["id"]
    await db.inventory_rolls.update_many({"reserved_ref.id": oid, **({"length_remaining": {"$ne": masih}} if masih else {})},
                                         {"$set": {"status": "available", "reserved_ref": None}})
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "draft", "allocations": [], "backorders": [], "has_backorder": False}})
    return cus, prd, oid


@pytest.mark.parametrize("masih", [0.0, 30.0])
async def test_draf_lama_dipesan_ulang_dari_layar(klien, db, siap, masih):
    _cus, _prd, oid = await _draf_lama(klien, db, siap, masih)
    r = await klien.get(f"/api/sales-orders/{oid}", headers=siap["h"])
    assert r.json()["sub_status"] == ["barang_dilepas"], "bukan Siap disahkan"
    r = await klien.post(f"/api/sales-orders/{oid}/changes", headers=siap["h"], json={"note": "naikkan jumlahnya", "lines": [
        {"product_id": _prd, "quantity": 120}]})
    assert r.status_code in (400, 409) and "Pesan ulang barangnya" in r.text and await _roll(db, oid) == masih
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    so = await _so(db, oid)
    assert (so["status"], _dipesan(so), await _roll(db, oid), ulang["kurang"]) == ("reserved", 100, 100, 0)
    assert (await _lepas(klien, siap, oid))["released"] is True and round(sum(t["quantity"] for t in await _tugas(db, oid)), 2) == 100


async def test_draf_lama_tanpa_stok_masuk_antrean_pending(klien, db, siap):
    _cus, prd, oid = await _draf_lama(klien, db, siap)
    await db.inventory_rolls.delete_many({"product_id": prd})
    ulang = await _pesan_ulang(klien, siap["h"], oid)
    assert (ulang["ditahan"], ulang["kurang"], (await _so(db, oid))["status"]) == (0, 100, "waiting_stock")
    from services.backorder_service import auto_fulfill_backorders
    await _barang(db, 100, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    assert (await _so(db, oid))["status"] == "reserved"


# ── gerbang ke gudang (PG-006, PG-028) ───────────────────────────────────────────────────────────────────────────────
async def test_pesanan_khusus_belum_disetujui_tidak_sampai_ke_gudang(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    pid = await _butuh_persetujuan(db, oid, status="waiting_stock")
    await _barang(db, 100, prd=prd)
    for _ in range(2):
        hasil = await od2.on_goods_received(od)
        assert "persetujuan" in hasil["tertahan"], hasil
    so = await _so(db, oid)
    assert _dipesan(so) == 100 and not await _tugas(db, oid) and so["status"] not in ("approved", "confirmed") and not so.get("admin_verified")
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(-1)}})
    from services import syarat_kirim
    await _sapu()
    await syarat_kirim.sapu()                                                                 # barangnya tidak dilepas, dan tidak lolos
    assert _dipesan(await _so(db, oid)) == 100 and not await _tugas(db, oid)
    await _putuskan(klien, siap, oid, pid)
    so = await _so(db, oid)
    assert so["status"] == "confirmed" and [t["quantity"] for t in await _tugas(db, oid)] == [100] and not so.get("tugas_tertahan")


async def _ajukan_batal(db, oid: str) -> None:
    await db.sales_orders.update_one({"id": oid}, {"$set": {"cancel_request": {
        "id": _id("scr"), "status": "pending", "action": "cancel", "reason": "toko ragu", "requested_by": "Sales", "requested_by_id": "u_sales",
        "requested_at": now_iso(), "amount": JUTA}}})


async def test_pesanan_khusus_diajukan_batal_menunggu_putusannya(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    await _barang(db, 100, prd=prd)
    await _ajukan_batal(db, oid)
    assert "batal" in (await od2.on_goods_received(od))["tertahan"]
    assert not await _tugas(db, oid) and (await _so(db, oid))["status"] != "confirmed"
    r = await klien.post(f"/api/sales-orders/{oid}/cancel-request/decision", headers=siap["h"], json={"decision": "reject", "note": "tetap dikirim"})
    assert r.status_code == 200, r.text
    assert (await _so(db, oid))["status"] == "confirmed" and len(await _tugas(db, oid)) == 1


async def test_sisa_pesanan_diajukan_batal_tidak_turun(klien, db, siap):
    from pembantu_c5 import _sebagian
    from services.backorder_service import auto_fulfill_backorders
    _cus, prd, oid = await _sebagian(klien, db, siap)
    await _ajukan_batal(db, oid)
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    assert [t["quantity"] for t in await _tugas(db, oid)] == [60] and (await _so(db, oid))["tugas_tertahan"]["sebab"] == ["batal"]
    r = await klien.post(f"/api/sales-orders/{oid}/cancel-request/decision", headers=siap["h"], json={"decision": "reject", "note": "tetap dikirim"})
    assert r.status_code == 200, r.text
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [40, 60]


@pytest.mark.parametrize("lewat", ["setujui", "putuskan"])
async def test_disetujui_dari_mana_pun_tidak_dilepas_tanpa_barang(klien, db, siap, lewat):
    """PG-028 — pesanan khusus yang barangnya belum ada, sudah diperiksa Admin Sales, lalu disetujui dari dua tempat."""
    cus = await _toko(db)
    _od, oid, _prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    pid = await _butuh_persetujuan(db, oid, release={"requested": True, "by": "Admin"}, verification={"status": "verified"})
    if lewat == "setujui":
        r = await klien.post(f"/api/sales-orders/{oid}/approve", headers=siap["h"])
        assert r.status_code == 200, r.text
    else:
        await _putuskan(klien, siap, oid, pid)
    assert (await _so(db, oid))["status"] == "approved" and not await _tugas(db, oid)


# ── menunggu manajer (C32, PG-1257) ──────────────────────────────────────────────────────────────────────────────────
async def _menunggu_manajer(klien, db, siap, jam: float, batas: float) -> tuple:
    """Diajukan `jam` jam yang lalu; batas tahan yang tersimpan = `batas` jam dari sekarang."""
    cus, prd, oid = await _biasa(klien, db, siap)
    pid = await _butuh_persetujuan(db, oid, jam=-jam, reservation_expires_at=_jam(batas))
    return prd, oid, pid


async def test_lewat_tiga_hari_menunggu_manajer_barangnya_tetap_ditahan(klien, db, siap):
    _prd, oid, pid = await _menunggu_manajer(klien, db, siap, 80, -8)
    assert await _sapu() == 0
    so = await _so(db, oid)
    assert so["status"] == "waiting_approval" and await _roll(db, oid) == 100 and _jam(87) < so["reservation_expires_at"] < _jam(89)
    await _putuskan(klien, siap, oid, pid)
    assert (await _so(db, oid))["status"] == "approved"


async def test_lewat_tujuh_hari_barangnya_lepas_pesanannya_tetap_ada(klien, db, siap, akun):
    _prd, oid, pid = await _menunggu_manajer(klien, db, siap, 169, -1)
    sales = await akun("sales")
    await db.sales_orders.update_one({"id": oid}, {"$set": {"sales_id": sales["id"]}})
    for _ in range(2):
        await _sapu()
    so = await _so(db, oid)
    assert (so["status"], await _roll(db, oid), so["pending_approvals"][0]["status"]) == ("waiting_stock", 0, "pending")
    kabar = await db.notifications.find({"doc_id": oid, "recipient_user": sales["id"], "ref": {"$regex": "^lepas_tunggu"}}).to_list(None)
    assert len(kabar) == 1 and "tetap ada" in kabar[0]["body"]
    await _putuskan(klien, siap, oid, pid)
    await _pesan_ulang(klien, siap["h"], oid)
    assert (await _so(db, oid))["status"] == "approved" and await _roll(db, oid) == 100


async def test_ditolak_manajer_masa_tahannya_mulai_lagi(klien, db, siap):
    _prd, oid, _pid = await _menunggu_manajer(klien, db, siap, 160, 1)
    p = _putusan("special_price", -160, product_id=_prd, requested_price=9000, normal_price=10000)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"pending_approvals": [p]}})
    await _putuskan(klien, siap, oid, p["id"], "reject")
    assert _jam(71) < (await _so(db, oid))["reservation_expires_at"] < _jam(73)


async def test_diajukan_dari_pesanan_batas_tahannya_ikut_menjadi_tujuh_hari(klien, db, siap, akun):
    _cus, prd, oid = await _biasa(klien, db, siap)
    assert (await _so(db, oid))["reservation_expires_at"] < _jam(73)
    r = await klien.post(f"/api/sales-orders/{oid}/request-special-price", headers=siap["h"], json={
        "product_id": prd, "requested_price": 9000, "reason": "langganan lama, minta harga khusus"})
    assert r.status_code == 200, r.text
    so = await _so(db, oid)
    assert _jam(167) < so["reservation_expires_at"] < _jam(169)
    r = await klien.post(f"/api/sales-orders/{oid}/extend-reservation", headers=siap["h"], json={"batas_lama": so["reservation_expires_at"]})
    assert r.status_code == 409


async def test_perpanjang_tidak_melewati_batas_menunggu(klien, db, siap):
    _prd, oid, _pid = await _menunggu_manajer(klien, db, siap, 160, 8)
    batas = (await _so(db, oid))["reservation_expires_at"]
    r = await klien.post(f"/api/sales-orders/{oid}/extend-reservation", headers=siap["h"], json={"batas_lama": batas})
    assert r.status_code == 409 and "keputusan manajer" in r.text, r.text


async def test_manajer_diingatkan_tiap_hari_dan_sales_sebelum_lepas(klien, db, siap, akun, monkeypatch):
    from services import approval_reminder as ar
    from services import notification_service as ns
    _prd, oid, _pid = await _menunggu_manajer(klien, db, siap, 26, 20)
    sales = await akun("sales")
    await db.sales_orders.update_one({"id": oid}, {"$set": {"sales_id": sales["id"], "pending_approvals.0.requested_at": _jam(-150)}})
    nomor = (await _so(db, oid))["number"]
    await db.notifications.delete_many({"type": "approval_backlog"})
    for hari in ("2026-12-28", "2026-12-28", "2026-12-29"):
        monkeypatch.setattr(ns, "tanggal_buku", lambda *a, hari=hari: hari)
        await ar.remind_entity(KSC)
    kabar = await db.notifications.find({"type": "approval_backlog", "ref": f"approval_backlog:{KSC}"}).to_list(None)
    assert len(kabar) == 2 and all(nomor in k["body"] and "barangnya lepas" in k["body"] for k in kabar)
    await ns.generate_system_notifications()
    [k] = await db.notifications.find({"ref": f"resv:{oid}#{sales['id']}"}).to_list(None)
    assert "tetap ada sebagai Pending" in k["body"] and "gugur" not in k["body"]


async def test_pending_yang_barangnya_datang_tidak_langsung_gugur(klien, db, siap):
    """Batas tahan pesanan Pending dulu masih batas saat ia dibuat, jadi gugur begitu barangnya datang."""
    from services.backorder_service import auto_fulfill_backorders
    cus, prd = await _toko(db), await _barang(db)
    oid = (await _pesan(klien, siap, cus, prd))["id"]
    await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": _jam(-200)}})
    await _barang(db, 100, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    await _sapu()
    so = await _so(db, oid)
    assert so["status"] == "reserved" and await _roll(db, oid) == 100 and so["reservation_expires_at"] > _jam(71)


# ── giro belum cair (C19, PG-1090) dan uang dari titipan bank atau Kasus (PG-026) ────────────────────────────────────
async def _giro(siap, cus: str, oid: str, nominal: float) -> dict:
    from services import ar_receipt_service as ars
    return await ars.create_receipt({"customer_id": cus, "entity_id": KSC, "amount": nominal, "method": "giro", "account_id": siap["rek"],
                                     "reference_no": f"BG-{next(_n)}", "giro_due_date": "2027-01-10",
                                     "allocations": [{"order_id": oid, "amount": nominal}]}, siap["finance"])


@pytest.fixture
async def giro_boleh(klien, siap):
    r = await klien.get(f"/api/bank-accounts/{siap['rek']}", headers=siap["h"])
    kode = (r.json() if r.status_code == 200 else {}).get("payment_method_codes") or ["transfer"]
    if "giro" not in kode:
        await klien.patch(f"/api/bank-accounts/{siap['rek']}", headers=siap["h"], json={"payment_method_codes": [*kode, "giro"]})


async def test_giro_belum_cair_tidak_melepas_pesanan_bayar_dulu(klien, db, siap, giro_boleh):
    from services import dispatch_payment_gate as dpg
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    rc = await _giro(siap, cus, oid, JUTA)
    st = await dpg.evaluate(await _so(db, oid))
    assert st["blocked"] and st["paid_giro_pending"] == JUTA and "belum cair" in st["message"] and not await _tugas(db, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"pay_hold.due_at": _jam(-1)}})
    await _sapu()
    assert (await _so(db, oid))["status"] == "approved", "gironya sudah di tangan kita: tidak digugurkan"
    from services.bank_recon_service import _lepas_tahan_bayar
    await db.ar_receipts.update_one({"id": rc["id"]}, {"$set": {"bank_verified": True}})
    await _lepas_tahan_bayar([rc["id"]], "Finance")
    assert (await _so(db, oid))["status"] == "confirmed" and len(await _tugas(db, oid)) == 1


async def test_giro_belum_cair_manajer_melepas_dengan_alasan(klien, db, siap, giro_boleh):
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await _giro(siap, cus, oid, JUTA)
    r = await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release", headers=siap["h"], json={"reason": "giro bank besar, toko lama"})
    assert r.status_code == 200, r.text
    assert len(await _tugas(db, oid)) == 1


async def test_giro_dianggap_uang_bila_sakelarnya_dimatikan(klien, db, siap, giro_boleh, monkeypatch):
    from services import dispatch_payment_gate as dpg
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")

    async def tidak(*_a):
        return False
    monkeypatch.setattr(dpg, "_giro_dianggap_belum_uang", tidak)
    await _lepas(klien, siap, oid)
    await _giro(siap, cus, oid, JUTA)
    assert len(await _tugas(db, oid)) == 1


async def test_giro_ditolak_kembali_belum_dibayar_dan_sempat_diganti(klien, db, siap, giro_boleh):
    from services import ar_receipt_service as ars
    from services import dispatch_payment_gate as dpg
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    rc = await _giro(siap, cus, oid, JUTA)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"pay_hold.due_at": _jam(-30)}})   # batasnya lewat selagi gironya ditunggu
    await ars.void_receipt(rc["id"], siap["finance"], "giro ditolak bank")
    so, st = await _so(db, oid), await dpg.evaluate(await _so(db, oid))
    assert st["blocked"] and (st["paid"], st["paid_giro_pending"], st["paid_giro_batal"]) == (0, 0, JUTA) and not await _tugas(db, oid)
    assert "ditolak atau dibatalkan, jadi pesanan ini kembali belum dibayar" in st["message"] and "belum cair" not in st["message"]
    assert so["pay_hold"]["due_at"] > _jam(0) and any("uang masuk" in (h.get("note") or "") for h in so["status_history"])
    await _sapu()
    assert (await _so(db, oid))["status"] == "approved", "toko sempat mengganti pembayarannya"
    await ars.create_receipt({"customer_id": cus, "entity_id": KSC, "amount": JUTA, "method": "transfer", "account_id": siap["rek"],
                              "reference_no": f"TR-{next(_n)}", "allocations": [{"order_id": oid, "amount": JUTA}]}, siap["finance"])
    assert (await _so(db, oid))["status"] == "confirmed" and len(await _tugas(db, oid)) == 1


async def test_giro_tidak_menahan_yang_barangnya_sudah_berangkat(klien, db, siap, giro_boleh):
    from services import dispatch_payment_gate as dpg
    cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    await _giro(siap, cus, oid, JUTA)
    so = await _so(db, oid)
    assert [(await dpg.evaluate({**so, "status": s}))["blocked"] for s in ("confirmed", "partially_shipped", "shipped", "done")] == [True, True, False, False]


async def _toko_menunggak_bergiro(db, siap, telat: int = 40) -> str:
    """Tagihan telat yang seluruhnya dibayar giro belum cair."""
    from pembantu_crt3 import pesanan_terkirim, profil
    from services import customer_balance_service as cbs
    cid = _id("cus_giro")
    await db.customers.insert_one({"id": cid, "name": f"Toko {cid[-4:]}", "status": "active", "entity_ids": [KSC]})
    await profil(db, cid, KSC, plafon=100 * JUTA)
    await _giro(siap, cid, await pesanan_terkirim(db, cid, KSC, JUTA, telat=telat), JUTA)
    await cbs.refresh(cid, KSC)
    return cid


async def test_tunggakan_bergiro_menurut_sakelarnya_bawaan_mati(klien, db, siap, giro_boleh):
    from services import credit_gate as cg
    from pembantu_crt3 import atur, cabut
    cid = await _toko_menunggak_bergiro(db, siap)

    async def nilai():
        h = await cg.evaluate(customer_id=cid, entity_id=KSC, checkpoint=cg.PESANAN_DIBUAT, order_amount=JUTA, term_code="NET30")
        return h["result"], h["overdue"]["days"], h["overdue"]["blocking_amount"], " ".join(r["message"] for r in h["reasons"])
    assert (await nilai())[:3] == ("lolos", 0, 0), "bawaan: sama dengan sebelum versi ini"
    await atur(cg.KUNCI_GIRO_TELAT, True, KSC)
    try:
        hasil, hari, menahan, kalimat = await nilai()
        assert (hasil, hari, menahan) == ("tahan", 40, JUTA) and "termasuk yang dibayar giro belum cair" in kalimat
        await db.ar_receipts.update_many({"customer_id": cid}, {"$set": {"bank_verified": True}})   # cair
        from services import customer_balance_service as cbs
        await cbs.refresh(cid, KSC)
        assert (await nilai())[:3] == ("lolos", 0, 0)
    finally:
        await cabut(cg.KUNCI_GIRO_TELAT, KSC)


async def test_uang_dari_kasus_dan_titipan_bank_langsung_melepas(klien, db, siap, monkeypatch):
    from services import bank_recon_service as brs
    from services import finance_case_actions as fca
    dilepas = []
    for jalan in ("kasus", "titipan"):
        cus, _prd, oid = await _biasa(klien, db, siap, "CBD")
        await _lepas(klien, siap, oid)
        kasus = {"id": _id("fc"), "number": "KSS-1", "customer_id": cus, "entity_id": KSC}
        if jalan == "kasus":
            async def aksi(case, _p, _a, oid=oid):
                await fca._apply_payment(oid, JUTA, case, "transfer")
                return {"documents": []}
            monkeypatch.setitem(fca.EXECUTORS, "uji_pp28", aksi)
            await fca.execute("uji_pp28", kasus, {}, {"id": "u", "name": "Finance"}, op_id="op_1")
        else:
            from services import ar_allocation_service as aas
            await aas.allocate(kind="kasus", order_id=oid, amount=JUTA, source_id=_id("src"), source_number="T-1", customer_id=cus, entity_id=KSC,
                               date=now_iso(), actor="Finance", method="transfer", seq="1")
            await brs._titipan_melepas([oid], "Finance")
        dilepas.append((await _so(db, oid))["status"])
    assert dilepas == ["confirmed", "confirmed"]


# ── setiap keadaan punya jalan maju dan jalan batal ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("keadaan", ["draft", "reserved", "waiting_approval", "ditolak", "waiting_stock", "approved", "approved_tanpa_roll"])
async def test_setiap_keadaan_punya_jalan_maju_dan_batal(klien, db, siap, keadaan):
    async def buat():
        if keadaan == "draft":
            return (await _draf_lama(klien, db, siap))[2], ""
        _c, _p, oid = await _biasa(klien, db, siap)
        pid = ""
        if keadaan in ("waiting_approval", "ditolak"):
            pid = await _butuh_persetujuan(db, oid)
            if keadaan == "ditolak":
                await db.sales_orders.update_one({"id": oid}, {"$set": {"pending_approvals": [_putusan("special_price", id=pid, status="rejected", product_id=_p)]}})
        elif keadaan in ("waiting_stock", "approved_tanpa_roll", "approved"):
            if keadaan != "waiting_stock":
                await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "approved"}})
            if keadaan != "approved":
                await _lepas_semua(klien, siap["h"], oid)
        return oid, pid

    oid, pid = await buat()
    if keadaan in ("draft", "waiting_stock", "approved_tanpa_roll"):
        await _pesan_ulang(klien, siap["h"], oid)
    elif keadaan == "waiting_approval":
        await _putuskan(klien, siap, oid, pid)
    elif keadaan == "ditolak":
        r = await klien.post(f"/api/sales-orders/{oid}/approvals/{pid}/continue-normal-price", headers=siap["h"])
        assert r.status_code == 200, r.text
    assert (await _lepas(klien, siap, oid))["released"] is True and len(await _tugas(db, oid)) == 1
    oid, _ = await buat()
    r = await klien.post(f"/api/sales-orders/{oid}/cancel", headers=siap["h"], json={"reason": "toko tidak jadi pesan"})
    assert r.status_code == 200 and (await _so(db, oid))["status"] == "cancelled" and await _roll(db, oid) == 0, r.text


# ── skrip hanya-baca ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_skrip_menyebut_pesanan_terjebak_tanpa_mengubahnya(klien, db, siap, giro_boleh):
    """`scripts/lapor_pesanan_terjebak.py`, dan pesanan giro di `scripts/lapor_pesanan_akan_tertahan.py`."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import lapor_pesanan_akan_tertahan as tertahan
    import lapor_pesanan_terjebak as terjebak
    _c, _p, draf = await _draf_lama(klien, db, siap, 30.0)
    _c, _p, tanpa_tugas = await _biasa(klien, db, siap)
    await db.sales_orders.update_one({"id": tanpa_tugas}, {"$set": {"status": "confirmed"}})
    _c, _p, gantung = await _biasa(klien, db, siap)
    await _butuh_persetujuan(db, gantung, status="approved")
    _c, _p, sehat = await _biasa(klien, db, siap)
    cus, _p, giro = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, giro)
    await _giro(siap, cus, giro, JUTA)
    toko = await _toko_menunggak_bergiro(db, siap)
    from pembantu_crt3 import pesanan_terbuka
    andai = await pesanan_terbuka(db, toko, KSC, JUTA, status="reserved")
    sebelum = {o["id"]: o async for o in db.sales_orders.find({}, {"_id": 0})}
    nomor = {k: sebelum[v]["number"] for k, v in {"draf": draf, "tugas": tanpa_tugas, "gantung": gantung, "sehat": sehat, "giro": giro}.items()}
    rows = {r["nomor"]: r for r in await terjebak.lapor(KSC)}
    assert rows[nomor["draf"]]["terkunci"] == 30 and "Pesan ulang" in rows[nomor["draf"]]["jalan_keluar"]
    assert "Ubah pesanan" in rows[nomor["tugas"]]["jalan_keluar"] and rows[nomor["tugas"]]["id"] == tanpa_tugas and "Pusat Persetujuan" in rows[nomor["gantung"]]["jalan_keluar"]
    assert nomor["sehat"] not in rows
    semua = {r["nomor"]: r for r in await tertahan.lapor(KSC)}
    g, a = semua[nomor["giro"]], semua[sebelum[andai]["number"]]
    assert g["bagian"] == tertahan.GIRO and g["sebab"] == "Giro belum cair" and "gironya cair" in g["jalan_keluar"]
    assert a["bagian"] == tertahan.ANDAI and a["telat_hari"] == 40 and "gironya cair" in a["jalan_keluar"]
    assert {o["id"]: o async for o in db.sales_orders.find({}, {"_id": 0})} == sebelum
