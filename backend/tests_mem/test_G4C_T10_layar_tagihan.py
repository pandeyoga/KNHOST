"""G4-C T10 (VB-2, rancangan vendor biaya §5.9) — isian form tagihan biaya: pilihan pemasok non-produk ikut
`GET /expense-bills/meta`, jadi pembuat tagihan biaya (izin `expense_bill.*`) tidak butuh izin master `vendor_biaya.view`.
"""
import pytest

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    a = (await klien.post("/api/expense-vendors", headers=kepala_admin,
                          json={"name": "Listrik T10", "default_expense_account_code": "6-4100"})).json()
    b = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Lama T10"})).json()
    await db.suppliers.update_one({"id": b["id"]}, {"$set": {"status": "inactive"}})
    await db.suppliers.insert_one({"id": "sup_t10", "name": "Pemasok Kain T10", "entity_id": KSC, "status": "active"})
    return {"a": a, "b": b}


async def test_G4C_T10_meta_membawa_pilihan_pemasok(klien, akun, sesi, peran_tanpa_acuan, siap):
    h = await sesi(await akun(await peran_tanpa_acuan({"expense_bill": ["view", "create"]}, label="Pembuat Biaya T10")))
    assert (await klien.get("/api/expense-vendors", headers=h)).status_code == 403   # master pemasok tidak dibuka
    r = await klien.get("/api/expense-bills/meta", headers=h)
    assert r.status_code == 200, r.text
    pemasok = r.json()["pemasok"]
    assert [p["id"] for p in pemasok] == [siap["a"]["id"]]          # aktif & non-produk saja
    p = pemasok[0]
    assert set(p) == {"id", "code", "name", "default_expense_account_code", "payment_term_code"}
    assert (p["name"], p["default_expense_account_code"]) == ("Listrik T10", "6-4100")


async def test_G4C_T10_rincian_pemasok_hutang_biaya_per_pt(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, siap):
    from core_utils import now_iso
    from services import config_resolver as resolver
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C T10")
    vid = siap["a"]["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "bill_date": now_iso()[:10],
        "lines": [{"description": "Listrik Nov", "expense_account_code": "6-4100", "amount": 450000}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    r = await klien.get(f"/api/expense-vendors/{vid}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert r.json()["per_pt"] == [{"entity_id": KSC, "bill_count": 1, "outstanding": 450000}]
    # G7-L4 — kolom "Sisa hutang" di daftar: angka yang sama dengan rincian, hanya bagi pemegang `expense_bill.view`.
    r = await klien.get("/api/expense-vendors", params={"page": 1, "page_size": 20}, headers=kepala_admin)
    assert {v["id"]: v["outstanding"] for v in r.json()["items"]}.get(vid) == 450000, r.text
    h = await sesi(await akun(await peran_tanpa_acuan({"vendor_biaya": ["view"]}, label="Master Pemasok T10")))
    r = await klien.get("/api/expense-vendors", params={"page": 1, "page_size": 20}, headers=h)
    assert r.status_code == 200 and all("outstanding" not in v for v in r.json()["items"]), r.text
    r = await klien.get(f"/api/expense-vendors/{vid}", headers=h)
    assert r.status_code == 200 and "per_pt" not in r.json(), r.text   # nominal hutang hanya bagi expense_bill.view
