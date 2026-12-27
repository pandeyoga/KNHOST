"""G1-I putaran 2 butir 1 — koreksi pesanan memeriksa SEMUA barang tambahan sebelum stok disentuh.

* U1  jumlah diturunkan sekaligus menambah barang berharga Rp0 → 400; stok yang dipegang pesanan tidak berubah.
* U2  dua barang ditambah, yang kedua berharga Rp0 → 400; barang pertama tidak ikut terpesan (stok yatim).
* U3  galat lain di jalur yang sama (barang tidak ada, barang kembar, jumlah terlalu kecil) juga sebelum stok berubah.
* U4  galat sesudah stok mulai berubah → stok yang dipegang kembali seperti semula, dan pesanan bisa dikoreksi lagi.
* U5  jalur sah tetap jalan: turun jumlah + tambah barang + hapus baris dalam satu koreksi.
* U7  galat sesudah pesanan tersimpan: stok mengikuti pesanan yang baru, tidak dikembalikan.
U4–U7 memakai roll utuh 100 yd: melepas sebagian panjang roll tidak didukung basis data tiruan; versi sebagiannya
(300 → 60, 250 → 30) dibuktikan di MongoDB asli.

    python -m pytest backend/tests_mem/test_GB_G1-I_koreksi_pesanan.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from pembantu_bsk import produk, roll, uid
from pembantu_plg import pelanggan
from pembantu_ubah import nilai_langsung

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _barang(db, harga: float, panjang=(100.0, 100.0, 100.0)) -> str:
    pid = await produk(db, f"Kain Koreksi {uid('x')[-4:]}")
    await db.products.update_one({"id": pid}, {"$set": {"price": harga}})
    for p in panjang:
        await roll(db, KSC, length=p, product_id=pid)
    return pid


async def _pegang(db, oid: str) -> Dict[str, float]:
    """Stok yang dipegang pesanan per barang = roll utuh + reservasi potong."""
    out: Dict[str, float] = {}
    async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": oid}, {"length_reservations.ref.id": oid}]}):
        q = float(r["length_remaining"]) if (r.get("reserved_ref") or {}).get("id") == oid else 0.0
        q += sum(float(x["qty"]) for x in r.get("length_reservations") or [] if x["ref"]["id"] == oid)
        out[r["product_id"]] = round(out.get(r["product_id"], 0.0) + q, 2)
    return out


async def _pesanan(klien, db, h, pid: str, qty: float) -> Dict[str, Any]:
    cus = await pelanggan(db, nama=f"Toko Koreksi {uid('x')[-4:]}")
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
        "confirm_mixed_lot": True, "items": [{"product_id": pid, "quantity": qty, "unit": "yard"}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _koreksi(klien, h, oid: str, **isi: Any):
    async with nilai_langsung():   # G6-B — stoknya yang diuji, bukan persetujuan perubahannya
        return await klien.post(f"/api/sales-orders/{oid}/changes", headers=h, json={"note": "uji koreksi pesanan", **isi})


async def test_G1I_P2_1_U1_turun_jumlah_dan_barang_nol(klien, db, kepala_admin):
    a, b = await _barang(db, 20_000), await _barang(db, 0, (50.0,))
    so = await _pesanan(klien, db, kepala_admin, a, 300)
    assert await _pegang(db, so["id"]) == {a: 300.0}
    sebelum = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    r = await _koreksi(klien, kepala_admin, so["id"], lines=[{"product_id": a, "quantity": 60}],
                       add_items=[{"product_id": b, "quantity": 10}])
    assert r.status_code == 400 and "belum ditetapkan" in r.json()["detail"], r.text
    assert await _pegang(db, so["id"]) == {a: 300.0}
    assert await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}) == sebelum


async def test_G1I_P2_1_U2_dua_barang_yang_kedua_nol(klien, db, kepala_admin):
    a, c, b = await _barang(db, 20_000), await _barang(db, 15_000), await _barang(db, 0, (50.0,))
    so = await _pesanan(klien, db, kepala_admin, a, 100)
    r = await _koreksi(klien, kepala_admin, so["id"], add_items=[{"product_id": c, "quantity": 50},
                                                                 {"product_id": b, "quantity": 10}])
    assert r.status_code == 400, r.text
    assert await _pegang(db, so["id"]) == {a: 100.0}, "barang pertama ikut terpesan tanpa baris pesanan"
    d = await db.inventory_rolls.find({"product_id": c}, {"_id": 0}).to_list(None)
    assert all(x["status"] == "available" and not x.get("length_reservations") for x in d)


@pytest.mark.parametrize("salah", ["tidak_ada", "kembar", "sudah_di_pesanan", "terlalu_kecil"])
async def test_G1I_P2_1_U3_galat_lain_sebelum_stok(klien, db, kepala_admin, salah):
    a, c = await _barang(db, 20_000), await _barang(db, 15_000)
    so = await _pesanan(klien, db, kepala_admin, a, 300)
    akhir = {"tidak_ada": {"product_id": "prd_tidak_ada", "quantity": 5}, "kembar": {"product_id": c, "quantity": 5},
             "sudah_di_pesanan": {"product_id": a, "quantity": 5},
             "terlalu_kecil": {"product_id": await _barang(db, 9_000), "quantity": 0.001}}[salah]
    r = await _koreksi(klien, kepala_admin, so["id"], lines=[{"product_id": a, "quantity": 60}],
                       add_items=[{"product_id": c, "quantity": 50}, akhir])
    assert r.status_code == 400, r.text
    assert await _pegang(db, so["id"]) == {a: 300.0}


async def test_G1I_P2_1_U4_galat_di_tengah_stok_dipulihkan(klien, db, kepala_admin, monkeypatch):
    from services import so_override_service as svc
    a, c, d = await _barang(db, 20_000), await _barang(db, 15_000), await _barang(db, 11_000)
    so = await _pesanan(klien, db, kepala_admin, a, 300)
    asli = svc._reserve

    async def gagal(*arg, **kw):
        if d in arg:
            raise svc.OverrideError("Gudang sedang sibuk.")
        return await asli(*arg, **kw)
    monkeypatch.setattr(svc, "_reserve", gagal)
    r = await _koreksi(klien, kepala_admin, so["id"], lines=[{"product_id": a, "quantity": 100}],
                       add_items=[{"product_id": c, "quantity": 50}, {"product_id": d, "quantity": 5}])
    assert r.status_code == 400, r.text
    assert await _pegang(db, so["id"]) == {a: 300.0}
    monkeypatch.setattr(svc, "_reserve", asli)
    r = await _koreksi(klien, kepala_admin, so["id"], add_items=[{"product_id": c, "quantity": 50}])
    assert r.status_code == 200, r.text
    assert await _pegang(db, so["id"]) == {a: 300.0, c: 50.0}


async def test_G1I_P2_1_U5_koreksi_sah(klien, db, kepala_admin):
    a, c, d = await _barang(db, 20_000), await _barang(db, 15_000), await _barang(db, 11_000)
    so = await _pesanan(klien, db, kepala_admin, a, 300)
    r = await _koreksi(klien, kepala_admin, so["id"], lines=[{"product_id": a, "quantity": 100}],
                       add_items=[{"product_id": c, "quantity": 50}, {"product_id": d, "quantity": 20}])
    assert r.status_code == 200, r.text
    assert await _pegang(db, so["id"]) == {a: 100.0, c: 50.0, d: 20.0}
    assert {i["product_id"]: i["quantity"] for i in (await db.sales_orders.find_one({"id": so["id"]}))["items"]} == {a: 100.0, c: 50.0, d: 20.0}
    # hapus baris lalu tambah lagi barang yang sama dalam satu koreksi
    r = await _koreksi(klien, kepala_admin, so["id"], lines=[{"product_id": c, "remove": True}],
                       add_items=[{"product_id": c, "quantity": 30}])
    assert r.status_code == 200, r.text
    assert await _pegang(db, so["id"]) == {a: 100.0, c: 30.0, d: 20.0}


async def test_G1I_P2_1_U6_alokasi_ikut_stok_yang_dipulihkan(klien, db, kepala_admin, monkeypatch):
    """Sesudah koreksi gagal, pesanan memegang lagi roll yang sama dan daftar alokasinya menunjuk roll itu."""
    from services import so_override_service as svc
    a, d = await _barang(db, 20_000, (100.0,) * 5), await _barang(db, 11_000)
    so = await _pesanan(klien, db, kepala_admin, a, 300)
    semula = {r["id"] async for r in db.inventory_rolls.find({"reserved_ref.id": so["id"]})}
    asli = svc._reserve

    async def gagal(*arg, **kw):
        if d in arg:
            raise RuntimeError("putus")
        return await asli(*arg, **kw)
    monkeypatch.setattr(svc, "_reserve", gagal)
    with pytest.raises(RuntimeError):
        await svc.apply(so["id"], {"note": "uji koreksi pesanan", "lines": [{"product_id": a, "quantity": 100}],
                                   "add_items": [{"product_id": d, "quantity": 5}]}, {"id": "usr_admin", "name": "Uji"})
    assert await _pegang(db, so["id"]) == {a: 300.0}
    doc = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    dipegang = {r["id"] async for r in db.inventory_rolls.find(
        {"$or": [{"reserved_ref.id": so["id"]}, {"length_reservations.ref.id": so["id"]}]})}
    assert {r["roll_id"] for x in doc["allocations"] for r in x["rolls"]} == dipegang == semula
    assert round(sum(x["quantity"] for x in doc["allocations"]), 2) == 300.0 and not doc.get("saga_lock")


async def test_G1I_P2_1_U7_galat_sesudah_tersimpan(klien, db, kepala_admin, monkeypatch):
    """Galat saat merapikan roll tahanan, sesudah pesanan tersimpan: koreksinya berlaku, stok mengikuti pesanan baru."""
    from services import alokasi_pesanan, so_override_service as svc
    a = await _barang(db, 20_000)
    so = await _pesanan(klien, db, kepala_admin, a, 300)

    async def putus(order):
        raise RuntimeError("putus")
    monkeypatch.setattr(alokasi_pesanan, "rapikan_tahanan", putus)
    with pytest.raises(RuntimeError):
        await svc.apply(so["id"], {"note": "uji koreksi pesanan", "lines": [{"product_id": a, "quantity": 100}]},
                        {"id": "usr_admin", "name": "Uji"})
    doc = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert doc["items"][0]["quantity"] == 100.0 and await _pegang(db, so["id"]) == {a: 100.0}
    assert not doc.get("saga_lock")
