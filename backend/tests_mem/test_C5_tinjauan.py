"""C5, sesudah ditinjau — sisa yang ditutup tidak melahirkan tugas lagi, koreksi jumlah ikut dinilai, izin hanya untuk alasannya dan sampai nilai
yang dilihat pemberinya, sakelar yang dimatikan menurunkan yang tertahan, dan pelunasan yang melepas banyak pesanan.

    cd backend && python -m pytest tests_mem/test_C5_tinjauan.py -q -n 0
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_c5 import (JUTA, KSC, _barang, _bayar, _berangkat, _biasa, _crt3, _id, _izin, _lepas, _menunggak, _pesan, _pesanan_khusus,  # noqa: F401
                         _sebagian, _so, _toko, _tugas, siap)

pytestmark = pytest.mark.anyio
ALASAN = "pelanggan tidak jadi mengambil sisanya"


@pytest.fixture(autouse=True)
def muat_beres(monkeypatch):
    """Cek muat dan label bukan yang diuji di sini."""
    from services import loading_check_service as lcs

    async def lolos(*_a, **_k):
        return None
    monkeypatch.setattr(lcs, "pastikan_muat", lolos)


async def _kirim(klien, db, siap, oid, jumlah):
    """Tugas yang ada diambil dan dikirim seluruhnya."""
    (t,) = await _tugas(db, oid)
    roll = await db.inventory_rolls.find_one({"product_id": t["product_id"], "reserved_ref.id": oid})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=siap["h"], params={"roll_id": roll["id"], "actual_qty": jumlah})
    assert r.status_code == 200, r.text
    r = await _berangkat(klien, siap, oid)
    assert r.status_code == 200, r.text


async def _tutup(siap, oid):
    from services import so_close_remaining_service as scr
    return await scr.execute_close_remaining(oid, siap["finance"], ALASAN)


async def _tertahan_sesudah_kirim(klien, db, siap):
    """100 dipesan, 60 terkirim, pelanggannya menunggak, lalu 40 datang dan tertahan. → (pelanggan, pesanan, tagihan yang telat)."""
    from services.backorder_service import auto_fulfill_backorders
    cus, prd, oid = await _sebagian(klien, db, siap)
    await _kirim(klien, db, siap, oid, 60)
    lama = await _menunggak(db, cus)
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    so = await _so(db, oid)
    assert so["status"] == "partially_shipped" and so["tugas_tertahan"]["alokasi"] and so["credit_hold"] is True
    return cus, oid, lama


# ── 1. Pesanan yang sudah berakhir tidak melahirkan tugas ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("sesudahnya", ["dibayar", "diizinkan"])
async def test_sisa_yang_ditutup_tidak_turun_lagi(klien, db, siap, sesudahnya):
    from services import syarat_kirim
    cus, oid, lama = await _tertahan_sesudah_kirim(klien, db, siap)
    await _tutup(siap, oid)
    so = await _so(db, oid)
    dasar = so["closed_short"]["commission_basis"]
    assert so["status"] == "shipped" and [a["quantity"] for a in so["allocations"]] == [60]
    assert not so.get("tugas_tertahan") and not so.get("lepas_lanjut") and so["credit_hold"] is False
    assert so["credit_hold_history"][-1]["release_reason"]
    assert oid not in (await klien.get("/api/outbound/tertahan", headers=siap["h"])).text
    if sesudahnya == "dibayar":
        await _bayar(siap, cus, lama, 1 * JUTA)
    else:
        assert (await _izin(klien, siap, cus, oid)).status_code == 200
    await syarat_kirim.sapu()
    so = await _so(db, oid)
    assert so["status"] == "shipped" and [t["quantity"] for t in await _tugas(db, oid)] == [60]
    with pytest.raises(HTTPException):                     # tutup sisa kedua tidak menimpa dasar komisinya
        await _tutup(siap, oid)
    assert (await _so(db, oid))["closed_short"]["commission_basis"] == dasar


async def test_dikirim_ulang_sesudah_ditutup_tahanannya_tidak_tersangkut(klien, db, siap):
    """Sisanya ditutup, surat jalannya dibatalkan, dikirim ulang saat menunggak: ditahan; begitu tunggakannya dibayar jalan lagi."""
    from services import batal_sj, syarat_kirim
    cus, oid, lama = await _tertahan_sesudah_kirim(klien, db, siap)
    await _tutup(siap, oid)
    sj = await db.shipments.find_one({"order_id": oid, "status": "dispatched"}, {"_id": 0})
    r = await klien.post(f"/api/logistics/deliveries/{sj['logistics_id']}/transition", headers=siap["h"], json={"to": "failed", "reason": "Salah muat ke truk lain"})
    assert r.status_code == 200, r.text      # truknya sudah jalan: gagal dulu, baru suratnya dibatalkan
    await batal_sj.batalkan(sj["id"], "salah muat ke truk lain", siap["finance"])
    (t,) = await _tugas(db, oid)
    r = await _berangkat(klien, siap, oid)
    assert r.status_code == 409 and (await _so(db, oid))["credit_hold"] is True, r.text
    await syarat_kirim.sapu()
    assert (await _so(db, oid))["credit_hold"] is True      # masih menunggak
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert (await _so(db, oid))["credit_hold"] is False
    baris = [x for x in (await klien.get("/api/outbound/tasks", headers=siap["h"])).json() if x["id"] == t["id"]]
    assert baris and not baris[0]["tahan_kirim"] and not baris[0]["held_reason"]
    r = await _berangkat(klien, siap, oid)
    assert r.status_code == 200 and [x["quantity"] for x in await _tugas(db, oid)] == [60], r.text


async def test_cbd_yang_izinnya_dicabut_lalu_ditutup_sisanya(klien, db, siap):
    from services.backorder_service import auto_fulfill_backorders
    cus, prd = await _toko(db), await _barang(db, 60)
    oid = (await _pesan(klien, siap, cus, prd, "CBD"))["id"]
    await _lepas(klien, siap, oid)
    izin = f"/api/sales-orders/{oid}/dispatch-payment-release"
    assert (await klien.post(izin, headers=siap["h_fin"], json={"reason": "transfer sore ini"})).status_code == 200
    await _kirim(klien, db, siap, oid, 60)
    assert (await klien.post(f"{izin}/revoke", headers=siap["h_fin"], json={"reason": "transfernya batal"})).status_code == 200
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    assert (await _so(db, oid))["tugas_tertahan"]
    await _tutup(siap, oid)
    await _bayar(siap, cus, oid, 600_000)
    so = await _so(db, oid)
    assert so["status"] == "shipped" and len(await _tugas(db, oid)) == 1 and not so.get("tugas_tertahan")


async def test_pintu_tugas_menolak_pesanan_yang_sisanya_ditutup(klien, db, siap):
    """Data yang terlanjur: tanda dan alokasinya tertinggal di pesanan yang sudah ditutup. Tidak ada tugas yang lahir, dan tandanya dibersihkan."""
    from services import syarat_kirim
    from services.fulfillment_status import create_outbound_tasks_for_order
    _, oid, _ = await _tertahan_sesudah_kirim(klien, db, siap)
    semula = await _so(db, oid)
    await _tutup(siap, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"allocations": semula["allocations"], "tugas_tertahan": semula["tugas_tertahan"]}})
    assert oid not in (await klien.get("/api/outbound/tertahan", headers=siap["h"])).text
    assert await create_outbound_tasks_for_order(oid, "uji", lolos=True) == []
    await syarat_kirim.lanjutkan(oid, None, "uji")
    await syarat_kirim.tandai(oid, ["bayar"], [semula["allocations"][-1]["id"]])
    assert len(await _tugas(db, oid)) == 1 and not (await _so(db, oid)).get("tugas_tertahan")


@pytest.mark.parametrize("akhir", ["dibatalkan", "kedaluwarsa"])
async def test_akhir_lain_mencabut_tandanya(klien, db, siap, akhir):
    from services import inventory_service
    from services import special_order_phase2 as od2
    from services import syarat_kirim
    cus = await _toko(db)
    if akhir == "dibatalkan":
        od, oid, prd = await _pesanan_khusus(klien, db, siap, cus)
        await _barang(db, 100, prd=prd)
        await od2.on_goods_received(od)
        assert (await _so(db, oid))["tugas_tertahan"]
        from services import so_cancel_service as scs
        await scs.execute_cancel(oid, siap["finance"], "pelanggan batal")
    else:
        prd = await _barang(db, 100)
        oid = (await _pesan(klien, siap, cus, prd))["id"]
        await _menunggak(db, cus)
        await _lepas(klien, siap, oid, 409)
        await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "reserved", "reservation_expires_at": "2020-01-01T00:00:00+00:00"}})
        await inventory_service.expire_old_reservations()
    so = await _so(db, oid)
    assert so["status"] == ("cancelled" if akhir == "dibatalkan" else "expired")
    assert not so.get("tugas_tertahan") and not so.get("lepas_lanjut") and not so.get("credit_hold")
    await syarat_kirim.sapu()
    assert not await _tugas(db, oid)


# ── 2. Koreksi jumlah ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jumlah", [50, 80, 120])
async def test_koreksi_jumlah_tidak_menurunkan_yang_tertahan(klien, db, siap, jumlah):
    """60 sudah turun dan 40 tertahan. Dinaikkan: tugas lamanya tetap 60, kelebihannya menunggu. Diturunkan di bawahnya: tidak ada lagi yang menunggu."""
    from services import so_override_service as sov
    from services.backorder_service import auto_fulfill_backorders
    cus, prd, oid = await _sebagian(klien, db, siap)
    lama = await _menunggak(db, cus)
    await _barang(db, 40, prd=prd)
    await auto_fulfill_backorders(prd, KSC)
    await _barang(db, 20, prd=prd)
    await sov.apply(oid, {"lines": [{"product_id": prd, "quantity": jumlah}], "note": "uji"}, {**siap["finance"], "role": "admin"})
    so, boleh = await _so(db, oid), min(jumlah, 60)
    assert [t["quantity"] for t in await _tugas(db, oid)] == [boleh], [t["quantity"] for t in await _tugas(db, oid)]
    assert round(sum(a["quantity"] for a in so["allocations"]), 2) == jumlah and bool(so.get("tugas_tertahan")) is (jumlah > 60)
    pegang = [r async for r in db.inventory_rolls.find({"product_id": prd}, {"_id": 0})]
    assert round(sum(r["length_remaining"] for r in pegang if (r.get("reserved_ref") or {}).get("id") == oid)
                 + sum(x["qty"] for r in pegang for x in r.get("length_reservations") or []), 2) == jumlah
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert round(sum(t["quantity"] for t in await _tugas(db, oid)), 2) == jumlah and not (await _so(db, oid)).get("tugas_tertahan")


async def test_koreksi_jumlah_pelanggan_lancar_tetap_satu_tugas(klien, db, siap):
    from services import so_override_service as sov
    cus, prd, oid = await _biasa(klien, db, siap)
    await _lepas(klien, siap, oid)
    await _barang(db, 50, prd=prd)
    await sov.apply(oid, {"lines": [{"product_id": prd, "quantity": 150}], "note": "uji"}, {**siap["finance"], "role": "admin"})
    assert [t["quantity"] for t in await _tugas(db, oid)] == [150]


# ── 4. Izin: untuk alasannya, sampai nilai yang dilihat pemberinya ───────────────────────────────────────────────────
async def test_izin_plafon_tidak_membebaskan_tunggakan_yang_menyusul(klien, db, siap):
    from services import credit_override_service as cos
    cus, prd = await _toko(db), await _barang(db, 100)
    await _crt3.profil(db, cus, KSC, plafon=1000.0)
    pel = await db.customers.find_one({"id": cus}, {"_id": 0})
    izin = await cos.create(pel, KSC, scope="pelanggan", amount=1 * JUTA, reason_code="cr_jaminan", note="", actor=siap["finance"])
    await cos.decide(izin["id"], "approve", "ada giro", siap["finance"], periksa=False)
    so = await _pesan(klien, siap, cus, prd)                # lahir dengan izin plafonnya
    assert so["credit_override_id"] == izin["id"]
    lama = await _menunggak(db, cus)
    await _lepas(klien, siap, so["id"], 409)
    assert (await _so(db, so["id"]))["credit_hold"] is True and not await _tugas(db, so["id"])
    assert (await _izin(klien, siap, cus, so["id"])).status_code == 200    # izin baru, untuk tunggakannya
    assert len(await _tugas(db, so["id"])) == 1 and lama


async def test_izin_lingkup_pelanggan_hanya_sebesar_yang_dipakai_pesanannya(klien, db, siap):
    from services import credit_override_service as cos
    from services import syarat_kirim
    cus, prd = await _toko(db), await _barang(db, 100)
    await _menunggak(db, cus)
    pel = await db.customers.find_one({"id": cus}, {"_id": 0})
    izin = await cos.create(pel, KSC, scope="pelanggan", amount=5 * JUTA, reason_code="cr_jaminan", note="", actor=siap["finance"])
    await cos.decide(izin["id"], "approve", "ada giro", siap["finance"], periksa=False)
    oid = (await _pesan(klien, siap, cus, prd))["id"]       # memakai Rp 1 juta dari jatah Rp 5 juta
    await _lepas(klien, siap, oid)
    await db.sales_orders.update_one({"id": oid}, {"$set": {"grand_total": 4 * JUTA, "total_amount": 4 * JUTA}})
    await db.credit_overrides.update_one({"id": izin["id"]}, {"$set": {"remaining_amount": 1 * JUTA}})   # sisanya dipakai pesanan lain
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(oid)


async def test_izin_tunggakan_berlaku_sampai_yang_dilihat_pemberinya(klien, db, siap):
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    assert (await _izin(klien, siap, cus, oid)).status_code == 200
    await syarat_kirim.pastikan_kirim(oid)                 # tunggakan yang sama: tidak diminta lagi
    await _menunggak(db, cus)                              # tagihan lain ikut telat: lebih besar dari yang dilihat pemberinya
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(oid)


async def test_izin_tunggakan_tidak_gugur_karena_tagihan_yang_belum_melewati_batas(klien, db, siap):
    """Batasnya 14 hari: tagihan lain yang baru telat 1 hari tidak menahan pesanan, jadi tidak menggugurkan izinnya."""
    from services import customer_balance_service as cbs
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    assert (await _izin(klien, siap, cus, oid)).status_code == 200
    for telat in (1, 14):
        await _crt3.pesanan_terkirim(db, cus, KSC, 5 * JUTA, telat=telat)
        await cbs.refresh(cus, KSC)
        await syarat_kirim.pastikan_kirim(oid)
    await _crt3.pesanan_terkirim(db, cus, KSC, 5 * JUTA, telat=15)
    await cbs.refresh(cus, KSC)
    with pytest.raises(HTTPException):
        await syarat_kirim.pastikan_kirim(oid)


@pytest.mark.parametrize("izin", ["kredit", "tanpa_lunas"])
async def test_ongkir_yang_ditagihkan_sesudahnya_tidak_menggugurkan_izin(klien, db, siap, izin):
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap, "NET30" if izin == "kredit" else "CBD")
    if izin == "kredit":
        await _menunggak(db, cus)
        await _lepas(klien, siap, oid, 409)
        assert (await _izin(klien, siap, cus, oid)).status_code == 200
    else:
        await _lepas(klien, siap, oid)
        r = await klien.post(f"/api/sales-orders/{oid}/dispatch-payment-release", headers=siap["h_fin"], json={"reason": "transfer sore ini"})
        assert r.status_code == 200, r.text
    baris = {"id": _id("xbl"), "debit_note_id": _id("cn"), "debit_note_number": "DN-ONGKIR", "net": 75_000.0, "ppn": 0.0, "gross": 75_000.0, "due_date": "2026-01-01"}
    await db.sales_orders.update_one({"id": oid}, {"$push": {"extra_billing_lines": {**baris, "jenis": "ongkir"}}})
    await syarat_kirim.pastikan_kirim(oid)
    await db.sales_orders.update_one({"id": oid}, {"$push": {"extra_billing_lines": {**baris, "id": _id("xbl"), "debit_note_number": "DN-KOREKSI"}}})
    with pytest.raises(HTTPException):                     # tagihan tambahan selain ongkir menaikkan nilainya
        await syarat_kirim.pastikan_kirim(oid)


async def test_izin_kredit_tidak_ikut_nilai_yang_dinaikkan(klien, db, siap):
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    assert (await _izin(klien, siap, cus, oid)).status_code == 200
    for nilai, boleh in ((900_000, True), (1 * JUTA, True), (10 * JUTA, False)):
        await db.sales_orders.update_one({"id": oid}, {"$set": {"grand_total": nilai, "total_amount": nilai}})
        if boleh:
            await syarat_kirim.pastikan_kirim(oid)
        else:
            with pytest.raises(HTTPException):
                await syarat_kirim.pastikan_kirim(oid)


async def test_izin_tanpa_lunas_berlaku_sampai_kekurangan_yang_dilihat(klien, db, siap):
    from services import dispatch_payment_gate as dpg
    from services import pay_hold_service as phs
    _, _, oid = await _biasa(klien, db, siap, "CBD")
    await _lepas(klien, siap, oid)
    izin = f"/api/sales-orders/{oid}/dispatch-payment-release"
    assert (await klien.post(izin, headers=siap["h_fin"], json={"reason": "transfer sore ini"})).status_code == 200
    for nilai, boleh in ((800_000, True), (1 * JUTA, True), (10 * JUTA, False)):
        await db.sales_orders.update_one({"id": oid}, {"$set": {"grand_total": nilai, "total_amount": nilai}})
        st = await dpg.evaluate(await _so(db, oid))
        assert (st["blocked"], bool(st["released"])) == (not boleh, boleh), nilai
    assert "1.000.000" in st["message"]                     # menyebut sampai berapa izin lamanya
    await db.sales_orders.update_one({"id": oid}, {"$set": {"status": "approved"}})
    assert await phs.wajib_bayar_sebelum_gudang(await _so(db, oid)) is True
    r = await klien.post(izin, headers=siap["h_fin"], json={"reason": "sudah lihat nilai barunya"})
    assert r.status_code == 200 and r.json()["blocked"] is False, r.text
    so = await _so(db, oid)
    assert so["dispatch_payment_release"]["shortfall_at_release"] == 10 * JUTA and len(so["dispatch_payment_release_history"]) == 1
    assert (await klien.post(izin, headers=siap["h_fin"], json={"reason": "sekali lagi"})).status_code == 409


# ── 5. Sakelar tunggakan ─────────────────────────────────────────────────────────────────────────────────────────────
async def test_sakelar_tunggakan_dimatikan_yang_tertahan_turun_sendiri(klien, db, siap):
    from services import syarat_kirim
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    await syarat_kirim.sapu()
    assert not await _tugas(db, oid)
    await _crt3.atur("ar.periksa_kredit_lepas_gudang", False, KSC)
    try:
        await syarat_kirim.sapu()
        assert (await _so(db, oid))["credit_hold"] is False and len(await _tugas(db, oid)) == 1
        with pytest.raises(HTTPException):                 # titik "barang dikirim" masih menyala
            await syarat_kirim.pastikan_kirim(oid)
        await _crt3.atur("ar.periksa_kredit_surat_jalan", False, KSC)
        await syarat_kirim.pastikan_kirim(oid)             # tidak perlu menunggu penyapu
    finally:
        await _crt3.cabut("ar.periksa_kredit_lepas_gudang", KSC)
        await _crt3.cabut("ar.periksa_kredit_surat_jalan", KSC)


# ── 6. Banyak pesanan sekaligus ──────────────────────────────────────────────────────────────────────────────────────
async def _banyak(klien, db, siap, n):
    cus, oids = await _toko(db), []
    for _ in range(n):
        oids.append((await _pesan(klien, siap, cus, await _barang(db, 100)))["id"])
    lama = await _menunggak(db, cus)
    for o in oids:
        await _lepas(klien, siap, o, 409)
    return cus, oids, lama


async def test_pelunasan_menjawab_dulu_sisanya_di_latar(klien, db, siap):
    from services import syarat_kirim as sk
    cus, oids, lama = await _banyak(klien, db, siap, sk.LANGSUNG + 3)
    await _bayar(siap, cus, lama, 1 * JUTA)
    turun = [bool(await _tugas(db, o)) for o in oids]
    assert turun[:sk.LANGSUNG] == [True] * sk.LANGSUNG      # tertua dulu, langsung
    await asyncio.gather(*sk.LATAR)
    assert [len(await _tugas(db, o)) for o in oids] == [1] * len(oids)


async def test_pelunasan_server_mati_sesudah_menjawab(klien, db, siap, monkeypatch):
    """Kwitansinya sudah dijawab, servernya mati sebelum yang di latar sempat jalan: penyapu menurunkannya, tepat satu tugas per pesanan."""
    from services import syarat_kirim as sk
    from services import niat
    cus, oids, lama = await _banyak(klien, db, siap, sk.LANGSUNG + 2)
    monkeypatch.setattr(sk, "menyusul", lambda *a, **k: None)
    await _bayar(siap, cus, lama, 1 * JUTA)
    assert not await _tugas(db, oids[-1])
    await niat.sapu()
    assert [len(await _tugas(db, o)) for o in oids] == [1] * len(oids)


# ── 3. Potret kredit di pesanan ──────────────────────────────────────────────────────────────────────────────────────
def _angka(x, jejak=""):
    """Semua angka yang terbaca di `x`, beserta letaknya."""
    if isinstance(x, dict):
        return [y for k, v in x.items() for y in _angka(v, f"{jejak}.{k}")]
    if isinstance(x, list):
        return [y for v in x for y in _angka(v, jejak)]
    return [jejak] if isinstance(x, (int, float)) and not isinstance(x, bool) else []


async def test_potret_kredit_dan_izin_disamarkan_seluruhnya(klien, db, siap):
    """Yang diperiksa daftar isiannya, bukan satu nama: isian baru di potret kredit ikut tertutup atau ujinya merah."""
    from services import credit_gate as cg
    cus, _, oid = await _biasa(klien, db, siap)
    await _menunggak(db, cus)
    await _lepas(klien, siap, oid, 409)
    so = await _so(db, oid)
    hasil = await cg.evaluate(customer_id=cus, entity_id=KSC, checkpoint=cg.PERIKSA_ULANG, order=so)
    info, izin = so["credit_hold_info"], {"by": "x", "at": now_iso(), "paid_at_release": 1.0, "required_at_release": 2.0, "shortfall_at_release": 3.0}
    assert set(info["exposure"]) == set(hasil["exposure"]) and len(info["exposure"]) >= 8
    await db.sales_orders.update_one({"id": oid}, {"$set": {
        "credit_hold_history": [info], "credit_gate_at_order": cg.ringkas(hasil), "dispatch_payment_release_history": [izin], "pay_hold": {"required": 4.0}}})
    bukan_uang = {"hari", "days", "block_days", "warning_pct"}
    for jalur in ("/api/sales-orders", f"/api/sales-orders/{oid}"):
        r = await klien.get(jalur, headers=siap["h_gudang"])
        assert r.status_code == 200, r.text
        d = r.json()
        if isinstance(d, list) or "items" in d and "id" not in d:
            d = next(x for x in (d if isinstance(d, list) else d["items"]) if x["id"] == oid)
        ada = [k for k in ("credit_hold_info", "credit_hold_history", "credit_gate_at_order", "dispatch_payment_release_history", "pay_hold") if d.get(k)]
        assert "credit_hold_info" in ada, sorted(d)
        assert set(d["credit_hold_info"]["exposure"]) == set(hasil["exposure"])
        terbaca = [j for k in ada for j in _angka(d[k], k) if j.split(".")[-1] not in bukan_uang]
        assert not terbaca, (jalur, terbaca)
