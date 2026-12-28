"""G2-C (SEK-11) — status data master hanya nilai yang dikenal; data lama yang statusnya asing tetap terbaca dan bisa disimpan."""
import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
#: (koleksi, jalan, isian lain yang sah untuk koleksi itu)
MASTER = [
    ("products", "/api/products/{}", {"description": "uji"}), ("uoms", "/api/uoms/{}", {"name": "Uji"}),
    ("document_templates", "/api/entity-masters/document-templates/{}", {"name": "Uji"}), ("suppliers", "/api/suppliers/{}", {"notes": "uji"}),
    ("supplier_price_lists", "/api/supplier-price-list/{}", {"notes": "uji"}),
    ("product_categories", "/api/product-categories/{}", {"description": "uji"}), ("hr_org_units", "/api/hr/org-units/{}", {"description": "uji"}),
    ("hr_employees", "/api/hr/employees/{}", {"address": "uji"}), ("hr_shifts", "/api/hr/shifts/{}", {"name": "Uji"}),
    ("hr_geofences", "/api/hr/geofences/{}", {"address": "uji"}), ("hr_devices", "/api/hr/devices/{}", {"location": "uji"}),
    ("hr_attendance", "/api/hr/attendance/{}", {"note": "uji"}), ("makloons", "/api/makloons/{}", {"notes": "uji"}),
    ("process_recipes", "/api/process-recipes/{}", {"notes": "uji"}), ("sales_return_policies", "/api/sales-return-policies/{}", {"notes": "uji"}),
    ("product_templates", "/api/product-templates/{}", {"description": "uji"}),
    ("incentive_rates", "/api/incentive-rates/{}", {"notes": "uji"}),
]


@pytest.mark.parametrize("kol,jalan,lain", MASTER, ids=[m[0] for m in MASTER])
async def test_SEK11_status_asing_ditolak(klien, db, kepala_admin, kol, jalan, lain):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    i = f"g2c_{kol}"
    await db[kol].insert_one({"id": i, "entity_id": KSC, "name": "Uji", "code": "UJI-G2C", "sku": "UJI-G2C", "status": "active"})
    isian = {"status": "sesuatu", **lain}
    r = await klien.patch(jalan.format(i), headers=h, json={"data": isian, **isian})   # induk artikel tanpa bungkus `data`
    assert r.status_code == 400 and "tidak dikenal" in r.text and "sesuatu" in r.text, (r.status_code, r.text)
    assert (await db[kol].find_one({"id": i}))["status"] == "active"


async def test_SEK11_nilai_sah_kosong_dan_data_lama(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.makloons.insert_one({"id": "mk1", "entity_id": KSC, "name": "Uji", "status": "active"})

    async def ubah(**data):
        r = await klien.patch("/api/makloons/mk1", headers=h, json={"data": data})
        return r.status_code, (await db.makloons.find_one({"id": "mk1"}))["status"]
    assert await ubah(status="inactive") == (200, "inactive")
    assert await ubah(status="active") == (200, "active")
    assert await ubah(status="", notes="kosong tidak mengubah status") == (200, "active")
    await db.makloons.update_one({"id": "mk1"}, {"$set": {"status": "lama_sekali"}})   # data lama: tersimpan ulang apa adanya
    assert await ubah(status="lama_sekali", notes="ganti catatan") == (200, "lama_sekali")
    assert (await ubah(status="asing_lain"))[0] == 400
    assert await ubah(status="active") == (200, "active")
    await db.hr_employees.insert_one({"id": "e1", "entity_id": KSC, "name": "Uji", "status": "active"})
    r = await klien.patch("/api/hr/employees/e1", headers=h, json={"data": {"status": "resigned"}})
    assert r.status_code == 200 and r.json()["status"] == "resigned", r.text
