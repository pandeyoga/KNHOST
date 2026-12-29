"""G1-D (gelombang besar, tinjauan 3) — dua orang mengubah pesanan yang sama bersamaan: tidak ada perubahan yang hilang.

Dulu: baca pesanan → hitung → kunci → tulis isi dari bacaan sebelum kunci. Perubahan orang lain yang selesai di antara
baca dan kunci tertimpa, sedangkan rollnya sudah terlanjur dicadangkan. Kini isi pesanan yang sudah berbeda ditolak dengan
kalimat, dan orang itu memuat ulang.

Hitungan tangan: barang P (stok 200, dipesan 30) dan Q (stok 100, dipesan 20). Orang pertama menaikkan P ke 100 tepat
sebelum orang kedua mengunci pesanan untuk Q. Sesudahnya P tetap 100 (roll 100, alokasi 100), Q belum berubah.

    python -m pytest backend/tests_mem/test_GB_G1D_bersamaan.py -n 0 -q
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi import HTTPException

from pembantu_ubah import nilai_langsung
from test_GB_G1D_lot import KSC, _kain, _masuk, _pegang, _so, _toko

pytestmark = pytest.mark.anyio
PELAKU = {"id": "u", "name": "Uji", "role": "admin"}
KALIMAT = "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi."


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture
async def siap(klien, db, h):
    p, q = await _kain(db, A=100, B=100), await _kain(db, Z=100)
    cus = await _toko(db, "allow_mixed")
    so = await _so(db, await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "allow_backorder": True,
        "items": [{"product_id": p, "quantity": 30, "unit": "yard"}, {"product_id": q, "quantity": 20, "unit": "yard"}]}))
    return {"id": so["id"], "p": p, "q": q, "cus": cus}


def _sela(monkeypatch, ubah) -> None:
    """Jalankan `ubah()` sekali, tepat sebelum pesanan dikunci (orang pertama menyimpan di antara baca dan kunci)."""
    from services import atomic_claim as ac
    asli, sudah = ac.claim, []

    async def claim(koleksi: str, *a: Any, **kw: Any) -> Dict[str, Any]:
        if koleksi == "sales_orders" and not sudah:
            sudah.append(1)
            await ubah()
        return await asli(koleksi, *a, **kw)
    monkeypatch.setattr(ac, "claim", claim)


async def _naikkan(siap, pid: str, qty: float) -> Dict[str, Any]:
    from services import so_override_service as ov
    return await ov.apply(siap["id"], {"lines": [{"product_id": pid, "quantity": qty}], "note": "toko menambah pesanan"}, PELAKU)


async def _baris(db, siap, pid: str) -> tuple:
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    it = next(i for i in so["items"] if i["product_id"] == pid)
    assert "saga_lock" not in so
    return it["quantity"], it["reserved_qty"], round(sum(a["quantity"] for a in so["allocations"] if a["product_id"] == pid), 2)


async def _tolak(klien, h, siap, jalur: str) -> tuple:
    """Orang kedua mengubah barang Q lewat `jalur` → (kode, isi jawaban)."""
    if jalur == "ubah_pesanan":
        async with nilai_langsung():   # G6-B — kuncinya yang diuji, bukan persetujuan perubahannya
            r = await klien.post(f"/api/sales-orders/{siap['id']}/changes", headers=h, json={
                "note": "toko menambah barang kedua", "lines": [{"product_id": siap["q"], "quantity": 40}]})
    elif jalur == "ganti_roll":
        r = await klien.post(f"/api/sales-orders/{siap['id']}/items/{siap['q']}/reallocate", headers=h,
                             json={"roll_lines": [{"roll_id": siap["roll_lain"], "take_qty": 20}]})
    elif jalur == "lepas_roll":
        r = await klien.post(f"/api/sales-orders/{siap['id']}/items/{siap['q']}/release-rolls", headers=h,
                             json={"roll_ids": [siap["roll_q"]], "reason": "roll cacat, perlu diperiksa"})
    else:
        r = await klien.post(f"/api/sales-orders/{siap['id']}/items/semua/release-rolls", headers=h, json={"roll_ids": [], "reason": "toko menunda"})
    return r.status_code, r.json()


@pytest.mark.parametrize("jalur", ["ubah_pesanan", "ganti_roll", "lepas_roll"])
async def test_perubahan_orang_pertama_tidak_hilang(klien, db, h, siap, monkeypatch, jalur):
    siap["roll_lain"] = (await _masuk(db, siap["q"], "Y", 20))["id"]
    if jalur == "lepas_roll":   # hanya roll utuh yang bisa dilepas satuan
        await klien.post(f"/api/sales-orders/{siap['id']}/items/{siap['q']}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": siap["roll_lain"], "take_qty": 20}]})
        siap["roll_q"] = siap["roll_lain"]
    _sela(monkeypatch, lambda: _naikkan(siap, siap["p"], 100))
    kode, isi = await _tolak(klien, h, siap, jalur)
    assert kode == 409 and isi["detail"]["message"] == KALIMAT, isi
    assert await _baris(db, siap, siap["p"]) == (100, 100, 100)
    assert await _baris(db, siap, siap["q"]) == (20, 20, 20)
    kode, isi = await _tolak(klien, h, siap, jalur)                       # sesudah dimuat ulang: berhasil
    assert kode == 200, isi
    assert await _baris(db, siap, siap["p"]) == (100, 100, 100)


async def test_barang_yang_sama_diubah_dua_orang_ditolak(db, siap, monkeypatch):
    _sela(monkeypatch, lambda: _naikkan(siap, siap["p"], 100))
    with pytest.raises(HTTPException) as e:
        await _naikkan(siap, siap["p"], 50)
    assert e.value.status_code == 409 and e.value.detail["message"] == KALIMAT
    assert await _baris(db, siap, siap["p"]) == (100, 100, 100)
    assert sum((await _pegang(db, siap["id"])).values()) == 120


async def test_isi_otomatis_di_antaranya_tidak_tertimpa(db, siap, monkeypatch):
    from services.backorder_service import auto_fulfill_backorders
    await _naikkan(siap, siap["q"], 130)                                  # stok Q 100 → kurang 30

    async def barang_datang() -> None:
        await _masuk(db, siap["q"], "Z", 30)
        await auto_fulfill_backorders(siap["q"], KSC)
    _sela(monkeypatch, barang_datang)
    with pytest.raises(HTTPException) as e:
        await _naikkan(siap, siap["p"], 100)
    assert e.value.detail["message"] == KALIMAT
    assert await _baris(db, siap, siap["q"]) == (130, 130, 130)


async def test_baris_pesanan_khusus_dibatalkan_bersamaan(db, siap, monkeypatch):
    from services import so_line_cancel_service as slc
    await db.sales_orders.update_one({"id": siap["id"], "items.product_id": siap["q"]},
                                     {"$set": {"items.$.special_order_item_id": "odi_1"}})
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    _sela(monkeypatch, lambda: _naikkan(siap, siap["p"], 100))
    with pytest.raises(HTTPException) as e:
        await slc.cancel_line(so, "odi_1", "toko membatalkan barang ini", PELAKU)
    assert e.value.detail["message"] == KALIMAT
    assert await _baris(db, siap, siap["p"]) == (100, 100, 100) and await _baris(db, siap, siap["q"]) == (20, 20, 20)


async def test_putusan_harga_khusus_tidak_menimpa_perubahan_jumlah(klien, db, h, siap, monkeypatch):
    entri = {"id": "apr_1", "type": "special_price", "status": "pending", "product_id": siap["q"], "ref_id": "pa_1",
             "requested_price": 25_000, "requested_by": "Sales", "requested_by_id": "usr_x", "item_index": 1}
    await db.price_approvals.insert_one({"id": "pa_1", "status": "pending", "product_id": siap["q"], "entity_id": KSC,
                                         "customer_id": siap["cus"]["id"], "requested_price": 25_000})
    await db.sales_orders.update_one({"id": siap["id"]}, {"$set": {"pending_approvals": [entri]}})
    _sela(monkeypatch, lambda: _naikkan(siap, siap["p"], 100))
    r = await klien.post(f"/api/sales-orders/{siap['id']}/approvals/apr_1/decide", headers=h, json={"decision": "approve"})
    assert r.status_code == 409 and r.json()["detail"]["message"] == KALIMAT, r.text
    assert await _baris(db, siap, siap["p"]) == (100, 100, 100)
    assert (await db.price_approvals.find_one({"id": "pa_1"}))["status"] == "pending"


async def test_koreksi_harga_menunggu_perubahan_yang_sedang_berjalan(db, siap, monkeypatch):
    """Penerapan amandemen dulu menulis baris pesanan tanpa kunci: perubahan yang sedang berjalan dan harganya saling
    menimpa. Kini ia menunggu kunci sebentar, lalu menghitung dari isi terbaru."""
    from services import amendment_service as am, atomic_claim as ac
    from services.sales_order_helpers import so_transition  # noqa: F401 — pastikan modul termuat
    kunci = await ac.claim("sales_orders", siap["id"], "so_override", actor="Orang pertama")

    async def selesai(_detik: float) -> None:                             # orang pertama selesai saat ditunggu
        await db.sales_orders.update_one({"id": siap["id"], "items.product_id": siap["p"]}, {"$set": {"items.$.quantity": 60, "items.$.base_quantity": 60}})
        await ac.release("sales_orders", siap["id"], kunci[ac.LOCK]["token"])
    monkeypatch.setattr(ac, "_jeda", selesai, raising=False)
    await am._apply_re_derive({"id": "amd1", "number": "AMD-1", "doc_id": siap["id"], "payload": {}, "reason_label": "salah harga",
                               "impact": {"amount_before": 0, "amount_after": 0},
                               "changes": [{"product_id": siap["q"], "field": "price", "to": 25_000}]}, PELAKU)
    so = await db.sales_orders.find_one({"id": siap["id"]}, {"_id": 0})
    assert [(i["quantity"], i["price"]) for i in so["items"]] == [(60, 30_000), (20, 25_000)] and "saga_lock" not in so


# ── barang tiba saat pesanannya sedang disimpan orang ─────────────────────────────────────────────────────────────────
@pytest.fixture
async def kurang(klien, db, h):
    """Pesan 50, stok 20 → 30 menunggu; pesanannya lalu dikunci orang lain."""
    pid, cus = await _kain(db, A=20), await _toko(db, "allow_mixed")
    so = await _so(db, await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "allow_backorder": True,
        "items": [{"product_id": pid, "quantity": 50, "unit": "yard"}]}))
    from services import atomic_claim as ac
    kunci = await ac.claim("sales_orders", so["id"], "so_override", actor="Rina")
    await _masuk(db, pid, "A", 40)
    return {"id": so["id"], "pid": pid, "token": kunci[ac.LOCK]["token"]}


async def test_isi_otomatis_menunggu_pesanan_yang_sedang_disimpan(db, kurang, monkeypatch):
    from services import atomic_claim as ac
    from services.backorder_service import auto_fulfill_backorders
    jeda = []

    async def selesai(detik):
        jeda.append(detik)
        await ac.release("sales_orders", kurang["id"], kurang["token"])
    monkeypatch.setattr(ac, "_jeda", selesai)
    r = await auto_fulfill_backorders(kurang["pid"], KSC)
    assert (r["qty_fulfilled"], len(jeda)) == (30, 1)


async def test_isi_otomatis_yang_tetap_terkunci_diulang_terjadwal(db, kurang, monkeypatch):
    from services import atomic_claim as ac
    from services.alert_ops_service import job_backorder_ready
    from services.backorder_service import ISI_TERTUNDA, auto_fulfill_backorders

    async def tanpa_jeda(_detik):
        return None
    monkeypatch.setattr(ac, "_jeda", tanpa_jeda)

    async def pesanan():
        return await db.sales_orders.find_one({"id": kurang["id"]}, {"_id": 0})
    assert (await auto_fulfill_backorders(kurang["pid"], KSC))["qty_fulfilled"] == 0
    await job_backorder_ready()                                            # masih terkunci: tetap diantre
    assert (await pesanan())[ISI_TERTUNDA] == [kurang["pid"]]
    await ac.release("sales_orders", kurang["id"], kurang["token"])
    await job_backorder_ready()
    so = await pesanan()
    assert ISI_TERTUNDA not in so and so["items"][0]["reserved_qty"] == 50 and not so["has_backorder"]


def test_penjaga_menolak_hasil_kunci_yang_dibuang():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/guardrails"))
    import verify_alokasi_pesanan as v
    salah = 'async def f(o):\n    await _saga.claim("sales_orders", o["id"], "x")\n'
    assert v.periksa_kunci(salah, "services/x.py")
    assert not v.periksa_kunci(salah.replace("    await _saga", "    o = await _saga"), "services/x.py")
    assert not v.periksa_kunci(salah.replace(".claim(", ".claim_terbaca("), "services/x.py")
    assert not v.periksa_kunci(salah.replace("sales_orders", "wms_tasks"), "services/x.py")
    assert v.periksa() == []
