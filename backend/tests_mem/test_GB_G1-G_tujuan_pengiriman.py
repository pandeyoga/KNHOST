"""G1-G butir 6 — tujuan pengiriman = alamat yang tercetak di surat jalannya.

Pesanan yang baru terkirim sebagian masih boleh diganti alamatnya. Surat jalan yang sudah keluar menyimpan alamat saat
berangkat, jadi daftar surat jalan, lembar pengiriman, dan telepon penerima harus memakai alamat itu, bukan alamat pesanan
terkini (dulu sopir membawa surat jalan ke alamat A dengan lembar pengiriman beralamat B)."""
import pytest

pytestmark = pytest.mark.anyio
PT = "ent_ksc"
LAMA = {"recipient_name": "Bu Ani", "phone": "0811-LAMA", "address": "Jl. Gudang Lama 1", "city": "Bandung"}
BARU = {"recipient_name": "Pak Budi", "phone": "0822-BARU", "address": "Jl. Gudang Baru 9", "city": "Cimahi"}


async def _data(db, ujung, *, metode="kirim", potret=(LAMA, BARU)):
    oid = f"so_tp_{ujung}"
    await db.customers.insert_one({"id": f"cu_tp_{ujung}", "name": f"Toko {ujung}", "phone": "0800"})
    await db.sales_orders.insert_one({
        "id": oid, "number": f"SO-TP-{ujung}", "entity_id": PT, "customer_id": f"cu_tp_{ujung}", "status": "confirmed",
        "customer_name": f"Toko {ujung}", "shipping_address": BARU, "fulfillment_method": metode})
    ids = []
    for i, a in enumerate(potret, 1):
        ids.append(f"shp_tp_{ujung}_{i}")
        await db.shipments.insert_one({
            "id": ids[-1], "shipment_no": f"SJ-TP-{ujung}-{i}", "entity_id": PT, "order_id": oid, "status": "dispatched",
            "product_id": "p", "product_name": "Katun", "qty": 10, "unit": "yard", "created_at": f"2026-12-0{i}T03:00:00+00:00",
            **({"ship_to": a} if a else {})})
    return ids


async def _daftar(sid):
    from services import logistics_service as ls
    return next(r for r in await ls.unassigned_shipments({"entity_id": PT}) if sid in (r.get("shipment_ids") or [r["id"]]))


async def _buat(ids, **isi):
    from services import logistics_service as ls
    return await ls.create_delivery({"shipment_ids": ids, "mode": "expedition", "courier_name": "Indah Cargo", **isi},
                                    {"id": "u", "name": "Petugas"}, PT)


async def test_tujuan_memakai_alamat_surat_jalannya(db):
    a, b = await _data(db, "a")
    assert "Jl. Gudang Lama 1" in (await _daftar(a))["shipping_address"]
    assert "Jl. Gudang Baru 9" in (await _daftar(b))["shipping_address"]
    d = await _buat([a])
    assert "Jl. Gudang Lama 1" in d["destination"] and "Gudang Baru" not in d["destination"]
    assert "Jl. Gudang Lama 1" in d["orders"][0]["destination"]
    assert (d["receiver_name_hint"], d["receiver_phone"]) == ("Bu Ani", "0811-LAMA")


async def test_dua_surat_jalan_beda_alamat_disebut_keduanya(db):
    d = await _buat(await _data(db, "b"))
    assert "Jl. Gudang Lama 1" in d["destination"] and "Jl. Gudang Baru 9" in d["destination"]


async def test_surat_jalan_lama_tanpa_potret_memakai_alamat_pesanan(db):
    (a,) = await _data(db, "c", potret=(None,))
    assert "Jl. Gudang Baru 9" in (await _daftar(a))["shipping_address"]
    d = await _buat([a])
    assert "Jl. Gudang Baru 9" in d["destination"] and d["receiver_phone"] == "0822-BARU"


async def test_ambil_sendiri_tetap_tanpa_alamat(db):
    (a,) = await _data(db, "d", metode="ambil", potret=(LAMA,))
    baris = await _daftar(a)
    assert baris["shipping_address"] == "" and "Gudang Lama" not in str(baris)
    d = await _buat([a], mode="self_pickup")
    assert "Gudang Lama" not in str(d) and d["destination"] == ""
