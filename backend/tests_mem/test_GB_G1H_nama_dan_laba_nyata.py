"""G1-H (tinjauan 2) — teks di pesanan khusus tidak menyebut nama pemasok/mitra kepada pembaca yang nama itu disamarkan, dan
"Laba nyata" memakai HPP yang sudah dijurnal saat barang keluar gudang."""
import json

import pytest

from core_utils import now_iso
from services import od_pricing_service as odp
from pembantu_g1h import KSC, buat_dunia, pesanan, uid, warna

pytestmark = pytest.mark.anyio
NAMA = "CV Celup Rahasia Jaya"


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db, harga_bahan=20000)


@pytest.fixture(scope="module")
async def sales(akun, sesi):
    return await sesi((await akun("sales"))["email"])


async def _isi(klien, h, jalur):
    r = await klien.get(f"/api/special-orders/{jalur}", headers=h)
    assert r.status_code == 200, r.text
    return json.dumps(r.json(), ensure_ascii=False)


async def test_nama_mitra_tidak_terbaca_dari_kalimat(klien, kepala_admin, sales, db, d):
    od = await pesanan(db, d, await warna(db, d))
    it = od["items"][0]["id"]
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.supplier_name": NAMA}})
    await db.makloons.insert_one({"id": uid("mak"), "name": NAMA, "status": "active"})
    odp._nama_mitra = (0.0, ())
    # Kalimat lama tersimpan beserta namanya, dan alasan yang diketik orang.
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {
        "pricing.supplier_name": NAMA, "procurement_error": f"Item 1: Pemenang sample item ini mitra makloon ({NAMA}), belum ada pemasok barang jadinya.",
        f"fulfillment.{it}": {"route": "purchase", "reason": f"Mengikuti pemenang sample KSC/SMP-9 ({NAMA})", "version": 1,
                              "history": [{"reason": f"harga {NAMA} naik", "after": "purchase"}]}},
        "$push": {"status_history": {"status": "confirmed", "timestamp": now_iso(), "user": "x", "note": f"Dipindah dari {NAMA} karena mahal"}}})
    for jalur in (od["id"], f"{od['id']}/fulfillment", f"{od['id']}/pricing"):
        tertutup, terbuka = await _isi(klien, sales, jalur), await _isi(klien, kepala_admin, jalur)
        assert NAMA not in tertutup, jalur
        assert NAMA in terbuka, jalur
    panel = json.loads(await _isi(klien, sales, f"{od['id']}/fulfillment"))["items"][0]
    assert panel["state"]["reason"] == "Mengikuti pemenang sample KSC/SMP-9" and panel["state"]["history"][0]["reason"] == "harga (nama disamarkan) naik"
    assert any("mitra makloon, belum ada pemasok" in b for b in panel["blockers"])
    assert "Item 1: Pemenang sample item ini mitra makloon, belum ada" in await _isi(klien, sales, od["id"])
    # Pesan galat dan alasan otomatis yang baru tidak memuat namanya sama sekali.
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{it}/route", headers=kepala_admin, json={"route": "makloon"})
    assert r.status_code == 200 and NAMA not in r.json()["state"]["reason"]
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{it}/route", headers=kepala_admin, json={"route": "purchase"})
    assert r.status_code == 400 and NAMA not in r.text and "alasan" in r.text


async def _terkirim(db, od, *, jurnal=(1_200_000, 700_000), status="shipped", dibalik=False):
    so = uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": KSC, "status": status, "items": [], "grand_total": 2_775_000,
                                      "ppn_amount": 275_000, "created_at": now_iso()})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"linked_sales_order_id": so}})
    for n, hpp in enumerate(jurnal):
        sj = uid("sj")
        await db.shipments.insert_one({"id": sj, "order_id": so, "status": "in_transit", "qty": 50, "created_at": now_iso()})
        if hpp:
            await db.journal_entries.insert_one({
                "id": uid("je"), "source_type": "shipment_cogs", "source_id": sj, "ref": {"order_id": so}, "status": "posted", "entity_id": KSC,
                "lines": [{"account_code": "5-1000", "debit": hpp, "credit": 0}, {"account_code": "1-1300", "debit": 0, "credit": hpp}],
                **({"reversed_by_entry_id": "x"} if dibalik and n else {})})


async def test_laba_nyata_dari_hpp_terjurnal(klien, kepala_admin, sales, db, d):
    async def lihat(h, **kw):
        od = await pesanan(db, d, await warna(db, d))
        await _terkirim(db, od, **kw)
        r = await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=h)
        assert r.status_code == 200, r.text
        return r.json().get("actual_profit")
    assert await lihat(kepala_admin) == {"revenue": 2_500_000, "cogs": 1_900_000, "profit": 600_000, "pct": 31.58}
    assert await lihat(kepala_admin, status="partially_shipped") is None      # belum seluruhnya terkirim
    assert await lihat(kepala_admin, jurnal=(1_200_000, 0)) is None           # HPP satu surat jalan belum ada: tidak ditebak
    assert await lihat(kepala_admin, dibalik=True) is None
    assert await lihat(sales) is None                                         # tanpa izin melihat HPP
