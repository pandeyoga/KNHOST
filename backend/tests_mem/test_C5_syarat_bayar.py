"""C5 — syarat bayar di semua jalur: CBD lunas, DP masuk, pelanggan tidak menunggak, sebelum tugas gudang lahir dan sebelum surat
jalan terbit. Pintunya `services/syarat_kirim.py`; hitungannya tetap `dispatch_payment_gate` dan `credit_gate`.

    cd backend && python -m pytest tests_mem/test_C5_syarat_bayar.py -q -n 0
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_c5 import (JUTA, KSC, _barang, _bayar, _biasa, _crt3, _dipesan, _id, _izin, _lepas, _menunggak, _pesan, _pesanan_khusus,  # noqa: F401
                         _sebagian, _so, _toko, _tugas, siap)

pytestmark = pytest.mark.anyio


# ── pesanan khusus ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pesanan_khusus_cbd_dipesan_dulu_tugas_sesudah_bayar(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    for _ in range(3):                                    # barang diterima berkali-kali tidak meloloskannya
        await od2.on_goods_received(od)
    so = await _so(db, oid)
    assert _dipesan(so) == 100 and not await _tugas(db, oid), so["status"]
    assert so["status"] not in ("confirmed", "shipped") and so["tugas_tertahan"]["sebab"] == ["bayar"]
    await _bayar(siap, cus, oid, 400_000)
    assert not await _tugas(db, oid)                      # belum lunas
    await _bayar(siap, cus, oid, 600_000)
    so = await _so(db, oid)
    assert [t["quantity"] for t in await _tugas(db, oid)] == [100] and so["status"] == "confirmed" and not so.get("tugas_tertahan")
    assert (await db.special_orders.find_one({"id": od}))["outbound_task_ids"]
    await od2.on_goods_received(od)
    assert len(await _tugas(db, oid)) == 1


async def test_pesanan_khusus_cbd_diizinkan_kirim_tanpa_lunas(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    assert not await _tugas(db, oid)
    r = await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release", headers=siap["h_fin"], json={"reason": "transfer sore ini"})
    assert r.status_code == 200, r.text
    assert len(await _tugas(db, oid)) == 1


async def test_pesanan_khusus_bayar_dulu_sebelum_barang_datang(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _bayar(siap, cus, oid, 1 * JUTA)
    assert not await _tugas(db, oid)                      # barangnya belum ada
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["status"] == "confirmed"


async def test_pesanan_khusus_tempo_menunggak_lalu_diizinkan(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    await _menunggak(db, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    so = await _so(db, oid)
    assert so["credit_hold"] is True and _dipesan(so) == 100 and not await _tugas(db, oid)
    r = await _izin(klien, siap, cus, oid)
    assert r.status_code == 200, r.text
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["credit_hold"] is False


async def test_pesanan_khusus_lancar_langsung_turun(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    await _barang(db, 60, prd=prd)
    await od2.on_goods_received(od)
    assert [t["quantity"] for t in await _tugas(db, oid)] == [60]
    await _barang(db, 40, prd=prd)
    await od2.on_goods_received(od)
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [40, 60]


# ── sisa pesanan yang stoknya baru datang ────────────────────────────────────────────────────────────────────────────
async def test_sisa_pesanan_menunggak_ditahan_lalu_turun_sekali_sesudah_dibayar(klien, db, siap):
    from services.backorder_service import auto_fulfill_backorders
    cus, prd, oid = await _sebagian(klien, db, siap)
    lama = await _menunggak(db, cus)
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    so = await _so(db, oid)
    assert _dipesan(so) == 100 and [t["quantity"] for t in await _tugas(db, oid)] == [60]   # yang sudah turun tidak dihapus
    assert so["tugas_tertahan"]["sebab"] == ["kredit"] and so["credit_hold"] is True and so["fulfillment"]["total_qty"] == 100
    await _bayar(siap, cus, lama, 1 * JUTA)
    so = await _so(db, oid)
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [40, 60] and not so.get("tugas_tertahan") and so["credit_hold"] is False
    await auto_fulfill_backorders(prd, KSC)
    assert len(await _tugas(db, oid)) == 2


async def test_sisa_pesanan_cbd_yang_izinnya_dicabut(klien, db, siap):
    from services.backorder_service import auto_fulfill_backorders
    cus = await _toko(db)
    prd = await _barang(db, 60)
    oid = (await _pesan(klien, siap, cus, prd, "CBD"))["id"]
    jalur = f"/api/sales-orders/{oid}/dispatch-payment-release"
    assert (await _lepas(klien, siap, oid))["released"] is False
    assert (await klien.post(jalur, headers=siap["h_fin"], json={"reason": "transfer sore ini"})).status_code == 200
    assert len(await _tugas(db, oid)) == 1
    assert (await klien.post(f"{jalur}/revoke", headers=siap["h_fin"], json={"reason": "transfernya batal"})).status_code == 200
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["tugas_tertahan"]["sebab"] == ["bayar"]
    await _bayar(siap, cus, oid, 1 * JUTA)
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [40, 60]


async def test_pesanan_menunggu_stok_yang_menunggak_ditahan_di_pintu_yang_sama(klien, db, siap):
    """Seluruh barangnya Pending dan sudah diperiksa Admin Sales: begitu stoknya tiba, lepas otomatisnya ditahan."""
    from services.backorder_service import auto_fulfill_backorders
    cus = await _toko(db)
    prd = await _barang(db)
    oid = (await _pesan(klien, siap, cus, prd))["id"]
    await db.sales_orders.update_one({"id": oid}, {"$set": {"release": {"requested": True, "by": "Admin"}, "verification": {"status": "verified"}}})
    lama = await _menunggak(db, cus)
    await _barang(db, 100, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    so = await _so(db, oid)
    assert so["credit_hold"] is True and not await _tugas(db, oid) and so["status"] == "approved"
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["status"] == "confirmed"


# ── pesanan biasa ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_menunggak_sesudah_pesanan_dibuat_ditahan_lalu_turun_sendiri(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    lama = await _menunggak(db, cus)
    for _ in range(3):                                    # tekan berkali-kali tidak meloloskan
        r = await _lepas(klien, siap, oid, 409)
        assert "ditahan kredit" in r["detail"]
    so = await _so(db, oid)
    assert so["status"] == "approved" and so["credit_hold"] is True and not await _tugas(db, oid)
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["status"] == "confirmed"


@pytest.mark.parametrize("pt, toko, ditahan", [(30, None, False), (7, None, True), (14, 30, False), (30, 7, True)])
async def test_batas_hari_menunggak_mengikuti_pengaturan(klien, db, siap, pt, toko, ditahan):
    """Batas harinya diatur (pemilik, 29 Des): bawaan PT, dan boleh berbeda untuk satu toko. Yang berlaku di gudang angka yang sama. Toko ini telat 20 hari."""
    cus, _prd, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    if toko is not None:
        await db.customer_credit_profiles.insert_one({"id": _id("ccp"), "customer_id": cus, "entity_id": KSC, "overdue_block_days": toko, "credit_status": "aktif", "version": 1})
    r = await klien.put("/api/config/values", headers=siap["h"], json={"items": [{"key": "ar.overdue_block_days", "value": pt, "scope_type": "entity", "scope_id": KSC, "reason": "uji batas hari"}]})
    assert r.status_code == 200, r.text
    try:
        r = await _lepas(klien, siap, oid, *([409] if ditahan else []))
        assert (len(await _tugas(db, oid)) == 0) is ditahan and (not ditahan or "batas 7 hari" in r["detail"])
    finally:
        await klien.put("/api/config/values", headers=siap["h"], json={"items": [{"key": "ar.overdue_block_days", "value": 14, "scope_type": "entity", "scope_id": KSC, "reason": "pulih"}]})


async def test_menunggak_lalu_finance_mengizinkan(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    r = await _izin(klien, siap, cus, oid)
    assert r.status_code == 200, r.text
    assert len(await _tugas(db, oid)) == 1
    r = await klien.post(f"/api/credit-overrides/{r.json()['id']}/decision", headers=siap["h_fin"], json={"decision": "approve", "reason": "lagi"})
    assert r.status_code == 409 and len(await _tugas(db, oid)) == 1


async def test_belum_diperiksa_admin_sales_tidak_ikut_turun(klien, db, siap):
    """Uang yang masuk tidak melompati pemeriksaan Admin Sales."""
    cus, _, oid = await _biasa(klien, db, siap)
    lama = await _menunggak(db, cus)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"credit_hold": True, "credit_hold_info": {"reasons": []}}})
    await _bayar(siap, cus, lama, 1 * JUTA)
    so = await _so(db, oid)
    assert so["credit_hold"] is False and not await _tugas(db, oid) and not so.get("lepas_lanjut")


async def test_cbd_lunas_tidak_ditahan_tunggakan_pesanan_lain(klien, db, siap):
    """K-27 — pelanggan yang menunggak tetap boleh membeli bayar penuh di muka: satu gerbang, yaitu lunas."""
    cus = await _toko(db)
    await _menunggak(db, cus)
    prd = await _barang(db, 100)
    oid = (await _pesan(klien, siap, cus, prd, "CBD"))["id"]
    assert (await _lepas(klien, siap, oid))["release_state"]["waiting"] == "bayar"
    assert not (await _so(db, oid)).get("credit_hold")
    await _bayar(siap, cus, oid, 1 * JUTA)
    assert len(await _tugas(db, oid)) == 1


async def test_dp_masuk_tetapi_menunggak(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap, "DP50")
    lama = await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    await _bayar(siap, cus, oid, 500_000)
    assert not await _tugas(db, oid)
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert len(await _tugas(db, oid)) == 1


async def test_sakelar_dimatikan_per_pt(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _crt3.atur("ar.periksa_kredit_lepas_gudang", False, KSC)
    try:
        assert (await _lepas(klien, siap, oid))["released"] is True
    finally:
        await _crt3.cabut("ar.periksa_kredit_lepas_gudang", KSC)
    assert len(await _tugas(db, oid)) == 1


# ── pintu tugas yang lain ────────────────────────────────────────────────────────────────────────────────────────────
async def test_tugas_yang_belum_lahir_ditahan_tanpa_angka_uang(klien, db, siap):
    """Dipanggil penyapu dan pesanan contoh; kalimatnya sampai ke orang gudang, jadi tanpa angka uang."""
    from services.fulfillment_status import lahirkan_tugas
    cus, _, oid = await _biasa(klien, db, siap)
    await _lepas(klien, siap, oid)
    await db.wms_tasks.delete_many({"order_id": oid})     # tugasnya tidak pernah lahir (server lama mati di tengah)
    await _menunggak(db, cus)
    for _ in range(2):
        with pytest.raises(HTTPException) as e:
            await lahirkan_tugas(oid, {"id": "u", "name": "Uji"})
        teks = str(e.value.detail)
        assert e.value.status_code == 409 and "Rp" not in teks and "1.000.000" not in teks and "telat 20 hari" in teks, teks
    assert not await _tugas(db, oid)


async def test_tambah_barang_di_pesanan_berjalan(klien, db, siap):
    """Koreksi pesanan yang menambah barang: tugas lama tetap, tugas barunya ditahan sampai tunggakannya lunas."""
    cus, prd, oid = await _biasa(klien, db, siap)
    await _lepas(klien, siap, oid)
    lama = await _menunggak(db, cus)
    lain = await _barang(db, 30)
    from services import so_override_service as sov
    so = await _so(db, oid)
    await db.sales_orders.update_one({"id": oid}, {"$push": {"allocations": {
        "id": _id("al"), "product_id": lain, "warehouse_id": "wh_c5", "quantity": 30, "rolls": []}}})
    await sov._regen_tasks(oid, "uji")
    assert [t["quantity"] for t in await _tugas(db, oid)] == [100] and (await _so(db, oid))["tugas_tertahan"]["alokasi"]
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert sorted(t["quantity"] for t in await _tugas(db, oid)) == [30, 100] and so["status"] == "confirmed"


# ── surat jalan ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _siap_kirim(klien, db, siap, term="NET30"):
    cus, prd, oid = await _biasa(klien, db, siap, term)
    if term != "NET30":
        await _bayar(siap, cus, oid, 1 * JUTA)
    await _lepas(klien, siap, oid)
    (t,) = await _tugas(db, oid)
    roll = await db.inventory_rolls.find_one({"product_id": prd})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=siap["h"], params={"roll_id": roll["id"], "actual_qty": 100})
    assert r.status_code == 200, r.text
    await db.sales_orders.update_one({"id": oid}, {"$set": {"loading_check": {"result": "override", "at": now_iso()}}})
    return cus, oid, t["id"]


@pytest.fixture
def muat_beres(monkeypatch):
    """Cek muat dan label bukan yang diuji di sini."""
    from services import loading_check_service as lcs

    async def lolos(*_a, **_k):
        return None
    monkeypatch.setattr(lcs, "pastikan_muat", lolos)


async def _berangkat(klien, siap, oid):
    from tests_mem import pembantu_kirim as pk
    d = {"h_log": siap["h"], "wid": "wh_c5"}
    (k,) = await pk.siap_dimuat(klien, d, oid)
    ada = siap.setdefault("pj", {})
    if oid not in ada:
        r = next(x for x in await pk.kiriman(klien, d, oid) if x["id"] == k["rencana_id"])
        ada[oid] = (await pk.susun_truk(klien, d, oid, r))["id"]
    x = await pk.isi_pengiriman(klien, d, ada[oid])
    return pk.Jawaban(x) if x.status_code != 200 else await pk.berangkatkan(klien, d, ada[oid])


async def test_surat_jalan_ditahan_selama_menunggak(klien, db, siap, muat_beres):
    cus, oid, tid = await _siap_kirim(klien, db, siap)
    lama = await _menunggak(db, cus)
    for _ in range(2):
        r = await _berangkat(klien, siap, oid)
        assert r.status_code == 409 and "ditahan kredit" in r.text and "1.000.000" not in r.text, r.text
    assert not await db.shipments.count_documents({"order_id": oid}) and len(await _tugas(db, oid)) == 1
    await _bayar(siap, cus, lama, 1 * JUTA)
    r = await _berangkat(klien, siap, oid)
    assert r.status_code == 200, r.text
    assert await db.shipments.count_documents({"order_id": oid}) == 1


async def test_bayar_dibatalkan_tepat_sebelum_surat_jalan(klien, db, siap, muat_beres, monkeypatch):
    """Layarnya masih menulis boleh, lalu kwitansinya dibatalkan sebelum kunci pesanan didapat: surat jalan tidak terbit."""
    from services import terbit_sj
    _, oid, tid = await _siap_kirim(klien, db, siap, "CBD")
    asli = terbit_sj.satu_truk

    async def lolos_lalu_batal(*a, **k):      # pembacaan terakhir sebelum semua pesanan di truk dikunci
        if await db.perjalanan_kirim.count_documents({"muatan.order_id": oid, "photos.0": {"$exists": True}}):
            await db.sales_orders.update_one({"id": oid}, {"$set": {"paid_total": 0, "payments": [], "payment_status": "pending"}})
        return await asli(*a, **k)
    monkeypatch.setattr(terbit_sj, "satu_truk", lolos_lalu_batal)
    r = await _berangkat(klien, siap, oid)
    assert r.status_code == 409 and "belum dibayar" in r.text and "Rp" not in r.text, r.text
    assert not await db.shipments.count_documents({"order_id": oid})


async def test_daftar_barang_keluar_menyebut_sebab_dan_jalannya(klien, db, siap):
    cus, oid, tid = await _siap_kirim(klien, db, siap)
    await _menunggak(db, cus)
    from services import loading_check_service as lcs
    with pytest.raises(HTTPException):
        await lcs.dispatch_guard(oid, "wh_c5", "", tid)
    r = await klien.get("/api/outbound/tasks", headers=siap["h"])
    (t,) = [x for x in r.json() if x["id"] == tid]
    assert t["held_reason"] == "Menunggak"
    assert "Finance" in t["tahan_kirim"]["kalimat"] and "Rp" not in str(t["tahan_kirim"])


async def test_pesanan_yang_belum_turun_terlihat_di_barang_keluar(klien, db, siap):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    r = await klien.get("/api/outbound/tertahan", headers=siap["h"])
    (b,) = [x for x in r.json()["rows"] if x["order_id"] == oid]
    assert b["judul"] == "Belum dibayar" and "Finance" in b["kalimat"] and "Rp" not in r.text and "1000000" not in r.text
    await _bayar(siap, cus, oid, 1 * JUTA)
    r = await klien.get("/api/outbound/tertahan", headers=siap["h"])
    assert oid not in r.text


# ── contoh, dan pesanan yang sudah berjalan ──────────────────────────────────────────────────────────────────────────
async def test_pesanan_contoh_memakai_gerbangnya_sendiri(klien, db, siap):
    cus = await _toko(db)
    await _menunggak(db, cus)
    prd, oid = await _barang(db, 50), _id("so")
    await db.sales_orders.insert_one({"id": oid, "number": f"SMP/{oid}", "entity_id": KSC, "customer_id": cus, "customer_name": "Toko", "status": "approved",
                                      "order_type": "sample", "is_sample": True, "sample_billing": "paid", "sample_payment_status": "awaiting_approval",
                                      "grand_total": 20_000.0, "items": [{"product_id": prd, "quantity": 2, "unit": "meter", "base_quantity": 2,
                                                                          "base_unit": "meter", "is_sample": True, "suggested_warehouse_id": "wh_c5"}],
                                      "allocations": [], "created_at": now_iso()})
    from services.so_lifecycle_service import lepas_ke_gudang
    aktor = {"id": "u", "name": "Admin Sample"}
    with pytest.raises(HTTPException) as e:               # pintunya sendiri menolak, bukan hanya rutenya
        await lepas_ke_gudang(oid, aktor, dari=["approved"], catatan="sample_forwarded_to_warehouse")
    assert e.value.status_code == 409 and "ample" in str(e.value.detail)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"sample_payment_status": "approved"}})
    await lepas_ke_gudang(oid, aktor, dari=["approved"], catatan="sample_forwarded_to_warehouse")
    assert len(await _tugas(db, oid)) == 1


# ── dua orang bersamaan, dan server mati di tengah ───────────────────────────────────────────────────────────────────
async def test_bayar_lawan_lepas_bersamaan(klien, db, siap):
    for jeda in (0, 0.01, 0.05):
        cus, _, oid = await _biasa(klien, db, siap, "CBD")

        async def lepas():
            await asyncio.sleep(jeda)
            return await klien.post(f"/api/sales-orders/{oid}/review-release", headers=siap["h"], json={})
        await asyncio.gather(_bayar(siap, cus, oid, 1 * JUTA), lepas(), lepas())
        so = await _so(db, oid)
        if so["status"] == "approved":                    # lepas menilai sebelum uangnya masuk: penyapu atau tekan lagi
            from services import syarat_kirim
            await syarat_kirim.sapu()
        assert len(await _tugas(db, oid)) == 1, (jeda, (await _so(db, oid)).get("status"))


# ── tepi ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_blokir_manual_tidak_dilepas_izin_lalu_blokirnya_dibuka(klien, db, siap):
    from services import credit_profile_service as cps
    cus, _, oid = await _biasa(klien, db, siap)
    await _crt3.profil(db, cus, KSC, plafon=None, credit_status=cps.STATUS_BLOKIR, block_reason="cek kosong")
    r = await _lepas(klien, siap, oid, 409)
    assert "diblokir" in r["detail"]
    await _izin(klien, siap, cus, oid)
    assert (await _so(db, oid))["credit_hold"] is True and not await _tugas(db, oid)
    r = await klien.post(f"/api/customers/{cus}/credit-profile-requests", headers=siap["h"], json={
        "entity_id": KSC, "changes": {"credit_status": "normal"}, "reason": "ceknya sudah cair"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/credit-profile-requests/{r.json()['id']}/decision", headers=siap["h"], json={"decision": "approve", "note": "ok"})
    assert r.status_code == 200, r.text
    assert len(await _tugas(db, oid)) == 1 and (await _so(db, oid))["credit_hold"] is False


async def test_izin_yang_sudah_dipakai_tidak_hangus_sebelum_berangkat(klien, db, siap):
    """Masa berlaku menghanguskan izin yang belum dipakai; pesanan yang sudah turun dengan izin itu tetap boleh berangkat."""
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    izin = (await _izin(klien, siap, cus, oid)).json()["id"]
    await db.credit_overrides.update_one({"id": izin}, {"$set": {"valid_until": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}})
    await syarat_kirim.pastikan_kirim(oid)
    lain = (await _pesan_lagi(klien, db, siap, cus))
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(lain)


async def _pesan_lagi(klien, db, siap, cus):
    """Pesanan kedua toko yang sama, dibuat sebelum aturan kreditnya memeriksa."""
    await _crt3.atur("ar.periksa_kredit_pesanan_dibuat", False, KSC)
    try:
        return (await _pesan(klien, siap, cus, await _barang(db, 100)))["id"]
    finally:
        await _crt3.cabut("ar.periksa_kredit_pesanan_dibuat", KSC)


async def test_daftar_termin_dipersempit_belakangan_tidak_menahan(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    await _crt3.profil(db, cus, KSC, plafon=None, allowed_term_codes=["CASH"])
    assert (await _lepas(klien, siap, oid))["released"] is True


async def test_pesanan_khusus_yang_tertahan_tidak_gugur_sendiri(klien, db, siap):
    from services import special_order_phase2 as od2
    from services.inventory_service import expire_old_reservations
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    lalu = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    for status in ("approved", "reserved"):   # reserved = servernya mati tepat sebelum pesanannya disetujui
        await db.sales_orders.update_one({"id": oid}, {"$set": {"reservation_expires_at": lalu, "status": status}})
        await expire_old_reservations()
        assert (await _so(db, oid))["status"] == status and _dipesan(await _so(db, oid)) == 100
    from services import syarat_kirim
    await syarat_kirim.sapu()
    so = await _so(db, oid)
    assert so["status"] == "approved" and so["pay_hold"] and "due_at" not in so["pay_hold"] and not await _tugas(db, oid)


async def test_izin_dicabut_atau_dibatalkan_sesudah_turun_tidak_menarik_tugas(klien, db, siap):
    from services import syarat_kirim
    cus = await _toko(db)
    oid = (await _pesan(klien, siap, cus, await _barang(db, 100), "CBD"))["id"]
    await _lepas(klien, siap, oid)
    jalur = f"/api/sales-orders/{oid}/dispatch-payment-release"
    assert (await klien.post(jalur, headers=siap["h_fin"], json={"reason": "transfer sore ini"})).status_code == 200
    assert (await klien.post(f"{jalur}/revoke", headers=siap["h_fin"], json={"reason": "transfernya batal"})).status_code == 200
    assert len(await _tugas(db, oid)) == 1
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(oid)
    await _bayar(siap, cus, oid, 1 * JUTA)
    await syarat_kirim.pastikan_kirim(oid)
    assert len(await _tugas(db, oid)) == 1


async def test_dibatalkan_selagi_tertahan(klien, db, siap):
    from services import special_order_phase2 as od2
    from services import syarat_kirim
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    r = await klien.post(f"/api/sales-orders/{oid}/cancel", headers=siap["h"], json={"reason": "toko batal"})
    assert r.status_code == 200, r.text
    await syarat_kirim.sapu()
    assert not await syarat_kirim.lanjutkan(oid, None, "uji") and not await _tugas(db, oid)
    r = await klien.get("/api/outbound/tertahan", headers=siap["h"])
    assert oid not in r.text


async def test_antrean_finance_dan_pelacak(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    lama = await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)

    async def baris():
        r = await klien.get("/api/finance/desk", headers=siap["h_fin"])
        assert r.status_code == 200, r.text
        return [x for q in r.json()["queues"] if q["id"] == "ditahan_kredit" for x in q["rows"] if x["ref_id"] == oid]
    (b,) = await baris()
    assert "telat 20 hari" in b["subtitle"] and b["badge"] == "belum ke gudang"
    t = next(x for x in (await klien.get("/api/desks/so-tracker?desk=finance", headers=siap["h_fin"])).json()["rows"] if x["id"] == oid)
    assert t["owner_roles"] == ["finance"] and "menunggak" in t["next_step"]
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert not await baris()


async def test_gudang_lain_tidak_melihat_dan_hp_membaca_sebab_yang_sama(klien, db, siap, akun, sesi):
    from services import special_order_phase2 as od2
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    await od2.on_goods_received(od)
    r = await klien.get("/api/outbound/tertahan", headers=siap["h_gudang"])
    assert r.status_code == 200 and [x["order_id"] for x in r.json()["rows"] if x["order_id"] == oid] == [oid], r.text
    await db.warehouses.update_one({"id": "wh_c5b"}, {"$set": {"id": "wh_c5b", "name": "Gudang C5 B", "entity_id": KSC, "city": "Bandung"}}, upsert=True)
    lain = await akun("warehouse")
    await db.users.update_one({"id": lain["id"]}, {"$set": {"location_warehouse_ids": ["wh_c5b"]}})
    r = await klien.get("/api/outbound/tertahan", headers=await sesi(lain))
    assert r.status_code == 200 and oid not in r.text, r.text
    assert (await klien.get("/api/outbound/tertahan", headers=await sesi(await akun("sales")))).status_code == 403
    r = await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release", headers=siap["h_fin"], json={"reason": "transfer sore ini"})
    assert r.status_code == 200 and (await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release/revoke", headers=siap["h_fin"], json={"reason": "transfernya batal"})).status_code == 200
    r = await klien.get("/api/wms/tasks", headers=siap["h_gudang"], params={"jenis": "keluar"})
    (t,) = [x for x in r.json() if x["order_id"] == oid]
    assert t["held_reason"] == "Belum dibayar" and "Finance" in t["tahan_kirim"]["kalimat"] and "1.000.000" not in r.text


@pytest.mark.parametrize("jalur", ["biasa", "sisa", "khusus"])
async def test_tunggakan_lunas_tepat_saat_dinilai(klien, db, siap, monkeypatch, jalur):
    """Dinilai menunggak, lalu tagihannya dibayar sebelum pesanannya sempat ditandai: pembayaran itu tidak melihat apa-apa untuk dilepas, jadi
    pintunya menilai sekali lagi. Pesanannya tidak menunggu penyapu."""
    from services import credit_gate as cg
    from services import special_order_phase2 as od2
    from services.backorder_service import auto_fulfill_backorders
    if jalur == "sisa":
        cus, prd, oid = await _sebagian(klien, db, siap)
    elif jalur == "khusus":
        cus = await _toko(db)
        od, oid, prd = await _pesanan_khusus(klien, db, siap, cus, "NET30")
    else:
        cus, prd, oid = await _biasa(klien, db, siap)
    lama = await _menunggak(db, cus)
    asli, sekali = cg.hold, []

    async def bayar_dulu(order_id, *a, **k):
        if not sekali:
            sekali.append(1)
            await _bayar(siap, cus, lama, 1 * JUTA)
        return await asli(order_id, *a, **k)
    monkeypatch.setattr(cg, "hold", bayar_dulu)
    if jalur == "sisa":
        await _barang(db, 40, prd=prd)
        await auto_fulfill_backorders(prd, KSC)
    elif jalur == "khusus":
        await _barang(db, 100, prd=prd)
        await od2.on_goods_received(od)
    else:
        assert (await _lepas(klien, siap, oid))["released"] is True
    so = await _so(db, oid)
    assert sekali and so["credit_hold"] is False and len(await _tugas(db, oid)) == (2 if jalur == "sisa" else 1), so["status"]
    assert not so.get("tugas_tertahan") and not so.get("lepas_lanjut")


async def test_lunas_tepat_saat_pesanan_khusus_ditandai(klien, db, siap, monkeypatch):
    from services import special_order_phase2 as od2
    from services import syarat_kirim
    cus = await _toko(db)
    od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
    await _barang(db, 100, prd=prd)
    asli, sekali = syarat_kirim.tandai, []

    async def bayar_dulu(*a, **k):
        if not sekali:
            sekali.append(1)
            await _bayar(siap, cus, oid, 1 * JUTA)
        return await asli(*a, **k)
    monkeypatch.setattr(syarat_kirim, "tandai", bayar_dulu)
    await od2.on_goods_received(od)
    so = await _so(db, oid)
    assert sekali and so["status"] == "confirmed" and len(await _tugas(db, oid)) == 1 and not so.get("tugas_tertahan")


def test_yang_ditahan_kredit_tidak_disebut_bisa_dikonfirmasi():
    from services.so_status import derive_stage_substatus
    assert derive_stage_substatus({"status": "approved", "credit_hold": True})[1] == ["tahan_kredit"]


async def test_nilai_nol_bukan_belum_terisi(klien, db, siap):
    """Pesanan CBD yang seluruhnya gratis (nilai 0) tidak menunggu pembayaran; yang nilainya belum tersimpan tetap dinilai dari jumlah barangnya."""
    from services import dispatch_payment_gate as dpg
    _, _, oid = await _biasa(klien, db, siap, "CBD")
    so = await _so(db, oid)
    assert (await dpg.evaluate(so))["blocked"]
    nol = await dpg.evaluate({**so, "grand_total": 0.0})
    assert nol["grand_total"] == nol["required"] == 0 and not nol["blocked"]
    for kosong in ({**so, "grand_total": None}, {k: v for k, v in so.items() if k != "grand_total"}):
        st = await dpg.evaluate(kosong)
        assert st["grand_total"] == so["total_amount"] and st["blocked"]


# ── plafon hanya dinilai saat pesanan dibuat, kecuali diminta ────────────────────────────────────────────────────────
async def _lewat_plafon(db, cus: str) -> None:
    """Batas kreditnya terlampaui sesudah pesanannya dibuat (pesanan lain, atau batasnya diturunkan)."""
    await _crt3.profil(db, cus, KSC, plafon=1000.0)


async def test_lewat_plafon_tidak_menahan_di_gudang(klien, db, siap):
    cus, _, oid = await _biasa(klien, db, siap)
    await _lewat_plafon(db, cus)
    assert (await _lepas(klien, siap, oid))["released"] is True and len(await _tugas(db, oid)) == 1
    from services import syarat_kirim
    await syarat_kirim.pastikan_kirim(oid)
    assert not (await _so(db, oid)).get("credit_hold")


async def test_plafon_menahan_di_gudang_bila_dinyalakan_lalu_turun_saat_dimatikan(klien, db, siap):
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    cus2, _, oid2 = await _biasa(klien, db, siap)
    await _lepas(klien, siap, oid2)
    await _lewat_plafon(db, cus)
    await _lewat_plafon(db, cus2)
    await _crt3.atur("ar.periksa_plafon_di_gudang", True, KSC)
    try:
        r = await _lepas(klien, siap, oid, 409)
        assert "plafon" in r["detail"]
        with pytest.raises(HTTPException) as e:
            await syarat_kirim.pastikan_kirim(oid2)
        assert "Batas kredit pelanggan ini terlampaui" in str(e.value.detail)
        await syarat_kirim.sapu()
        assert (await _so(db, oid))["credit_hold"] is True and not await _tugas(db, oid)
    finally:
        await _crt3.cabut("ar.periksa_plafon_di_gudang", KSC)
    await syarat_kirim.sapu()                              # dimatikan lagi: yang tertahan karenanya turun sendiri
    assert (await _so(db, oid))["credit_hold"] is False and len(await _tugas(db, oid)) == 1
    await syarat_kirim.pastikan_kirim(oid2)


async def test_tunggakan_dibayar_walau_masih_lewat_plafon(klien, db, siap):
    """Yang ditahan karena menunggak turun begitu tunggakannya lunas; plafonnya tidak menahannya lagi di pintu yang sama."""
    cus, _, oid = await _biasa(klien, db, siap)
    lama = await _menunggak(db, cus)
    await _lewat_plafon(db, cus)
    await _lepas(klien, siap, oid, 409)
    so = await _so(db, oid)
    assert [r["code"] for r in so["credit_hold_info"]["reasons"]] == ["TELAT"]
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert (await _so(db, oid))["credit_hold"] is False and len(await _tugas(db, oid)) == 1


async def test_plafon_yang_ditahan_saat_nilainya_dinaikkan_tetap_ditahan(klien, db, siap):
    """Titik "nilai pesanan naik" (bawaan mati) tetap menilai plafon, juga saat diperiksa ulang."""
    from services import credit_gate as cg
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _lewat_plafon(db, cus)
    await _crt3.atur("ar.periksa_kredit_pesanan_diubah", True, KSC)
    try:
        assert (await cg.check_order(await _so(db, oid), cg.PESANAN_DIUBAH, siap["finance"]))["result"] == "tahan"
    finally:
        await _crt3.cabut("ar.periksa_kredit_pesanan_diubah", KSC)
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["credit_hold"] is True
    await _lepas(klien, siap, oid, 409)


async def test_sebab_di_pelacak_mengikuti_alasannya():
    from services.so_tracker_service import next_step
    so = {"status": "approved", "credit_hold": True, "credit_hold_info": {"reasons": [{"code": "TELAT", "hari": 20}]}}
    assert next_step(so)["step"] == "Ditahan: pelanggan menunggak"


async def test_daftar_yang_akan_tertahan_sama_dengan_pintunya_dan_hanya_membaca(klien, db, siap):
    """`scripts/lapor_pesanan_akan_tertahan.py`: yang disebut memang ditahan pintunya, yang tidak disebut memang jalan, dan tidak ada yang ditulis."""
    import copy
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import lapor_pesanan_akan_tertahan as skrip
    from services import syarat_kirim
    cus, _, telat = await _biasa(klien, db, siap)                       # belum di gudang, menunggak
    cus2, _, gudang = await _biasa(klien, db, siap)                     # sudah di gudang, menunggak
    await _lepas(klien, siap, gudang)
    for c in (cus, cus2):
        await _menunggak(db, c)
    od, khusus, _ = await _pesanan_khusus(klien, db, siap, await _toko(db))   # pesanan khusus CBD yang belum dibayar
    _, _, cbd = await _biasa(klien, db, siap, "CBD")                    # CBD biasa: hari ini pun sudah menunggu bayar
    _, _, lancar = await _biasa(klien, db, siap)
    cus3, _, plafon = await _biasa(klien, db, siap)
    await _lewat_plafon(db, cus3)
    ids = {"telat": telat, "gudang": gudang, "khusus": khusus, "cbd": cbd, "lancar": lancar, "plafon": plafon}
    no = {k: (await _so(db, v))["number"] for k, v in ids.items()}

    async def potret():
        return {n: [d async for d in db[n].find({}, {"_id": 0})] for n in sorted(await db.list_collection_names())}
    awal = None
    while awal != (kini := copy.deepcopy(await potret())):              # catatan riwayat ditulis di latar: tunggu sampai diam
        awal = kini
        await asyncio.sleep(0.3)
    baru = {r["nomor"]: r for r in await skrip.lapor(KSC)}
    semua = {r["nomor"]: r for r in await skrip.lapor(KSC, semua=True)}
    assert await potret() == awal
    assert no["telat"] in baru and no["gudang"] in baru and no["khusus"] in baru
    assert not {no["cbd"], no["lancar"], no["plafon"]} & set(baru) and no["cbd"] in semua and semua[no["cbd"]]["baru"] == "tidak"
    assert (baru[no["telat"]]["sebab"], baru[no["telat"]]["telat_hari"], baru[no["telat"]]["di_gudang"]) == ("Pelanggan menunggak", 20, "belum")
    assert baru[no["gudang"]]["di_gudang"] == "sudah" and baru[no["khusus"]]["sebab"] == "Belum dibayar"
    for k in ("telat", "cbd"):
        with pytest.raises(HTTPException):
            await syarat_kirim.pastikan_kirim(ids[k])
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(gudang)
    for k in ("lancar", "plafon"):
        await syarat_kirim.pastikan_kirim(ids[k])
