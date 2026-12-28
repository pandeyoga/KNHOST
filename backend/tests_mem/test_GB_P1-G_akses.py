"""P1-G — tulisan atas satu dokumen memakai pagar yang sama dengan pembacaannya (badan usaha dan lokasi kerja).

Aturannya: yang tidak boleh dibuka lewat id juga tidak boleh diubah lewat id, dan jawabannya tidak memuat isi dokumennya.
Data master berlapis: baris bersama tetap boleh diubah pemegang izinnya, baris badan usaha lain tidak. Pemeriksa polanya:
`scripts/guardrails/verify_doc_fence.py` dan `verify_scope_guard.py`. Dokumen disisip langsung (FIXTURE, bukan alur).
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


def _id(awal: str) -> str:
    return f"{awal}_p1g_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def orang(akun, sesi, peran_tanpa_acuan):
    """Pemegang semua izin yang dipakai di sini, masing-masing hanya ditugaskan di satu badan usaha."""
    peran = await peran_tanpa_acuan({
        "order": ["view", "update"], "template": ["view", "update", "delete"], "sales_return": ["view", "policy"],
        "contra_bon": ["view", "update"], "cash_settlement": ["view", "manage"], "supplier": ["view"], "settings": ["view"]})
    return {"ksc": await sesi(await akun(peran, entitas=(KSC,))), "kanda": await sesi(await akun(peran, entitas=(KANDA,)), entitas=KANDA)}


async def _pesanan_khusus(db, status: str) -> str:
    oid = _id("sord")
    await db.special_orders.insert_one({
        "id": oid, "number": oid.upper(), "entity_id": KSC, "status": status, "customer_name": "Toko Rahasia",
        "shipping_address": {"address": "Jl. Uji No. 9", "phone": "6281200000009"}, "items": [], "status_history": [],
        "created_at": now_iso(), "updated_at": now_iso()})
    return oid


@pytest.mark.parametrize("dari,ke", [("confirmed", "in_production"), ("ready", "shipped"), ("shipped", "done")])
async def test_status_pesanan_khusus_berpagar(klien, db, orang, dari, ke):
    oid = await _pesanan_khusus(db, dari)
    r = await klien.post(f"/api/special-orders/{oid}/status", json={"status": ke}, headers=orang["kanda"])
    assert r.status_code == 404, r.text
    assert "Jl. Uji" not in r.text and "6281200000009" not in r.text
    assert (await db.special_orders.find_one({"id": oid}))["status"] == dari
    r = await klien.post(f"/api/special-orders/{oid}/status", json={"status": ke}, headers=orang["ksc"])
    assert r.status_code == 200, r.text
    assert (await db.special_orders.find_one({"id": oid}))["status"] == ke


async def _master(db, koleksi: str, awal: str, ent, **kw) -> str:
    mid = _id(awal)
    await db[koleksi].insert_one({"id": mid, "entity_id": ent, "name": "Asli", "status": "active", "created_at": now_iso(),
                                  "updated_at": now_iso(), **kw})
    return mid


@pytest.mark.parametrize("koleksi,awal,jalur,tolak,bersama_ok", [
    # Template lewat Master per PT (PP-02): punya PT lain 403, baris bersama harus "Buat khusus" dulu (409)
    ("document_templates", "tmpl", "/api/entity-masters/document-templates/{}", 403, 409),
    ("sales_return_policies", "srp", "/api/sales-return-policies/{}", 404, 200)])
async def test_master_badan_usaha_lain_tidak_bisa_diubah(klien, db, orang, koleksi, awal, jalur, tolak, bersama_ok):
    milik = await _master(db, koleksi, awal, KSC, document_type="invoice", scope="global")
    for cara in ("PATCH", "DELETE"):
        r = await klien.request(cara, jalur.format(milik), headers=orang["kanda"],
                                **({"json": {"data": {"name": "Diganti"}}} if cara == "PATCH" else {}))
        assert r.status_code == tolak, (cara, r.text)
    d = await db[koleksi].find_one({"id": milik})
    assert (d["name"], d["status"]) == ("Asli", "active")
    assert (await klien.patch(jalur.format(milik), json={"data": {"name": "Baru"}}, headers=orang["ksc"])).status_code == 200
    bersama = await _master(db, koleksi, awal, "all", document_type="invoice", scope="global")
    assert (await klien.patch(jalur.format(bersama), json={"data": {"name": "Baru"}}, headers=orang["kanda"])).status_code == bersama_ok


async def test_kebijakan_retur_tidak_dipindah_ke_badan_usaha_lain(klien, db, orang):
    milik = await _master(db, "sales_return_policies", "srp", KANDA, scope="global")
    jalur = f"/api/sales-return-policies/{milik}"
    r = await klien.patch(jalur, json={"data": {"entity_id": KSC}}, headers=orang["kanda"])
    assert r.status_code == 403, r.text
    assert (await db.sales_return_policies.find_one({"id": milik}))["entity_id"] == KANDA
    assert (await klien.patch(jalur, json={"data": {"entity_id": KANDA, "notes": "x"}}, headers=orang["kanda"])).status_code == 200
    r = await klien.post("/api/sales-return-policies", json={"name": "Titipan", "scope": "global", "entity_id": KSC}, headers=orang["kanda"])
    assert r.status_code == 403, r.text


async def test_rincian_kebijakan_retur_sama_dengan_daftarnya(klien, db, orang):
    milik = await _master(db, "sales_return_policies", "srp", KSC, scope="global")
    assert (await klien.get(f"/api/sales-return-policies/{milik}", headers=orang["kanda"])).status_code == 404
    assert (await klien.get(f"/api/sales-return-policies/{milik}", headers=orang["ksc"])).status_code == 200


async def test_jadwal_tukar_faktur_pemasok_berpagar(klien, db, orang):
    milik = await _master(db, "suppliers", "sup", KSC)
    jalur, isi = f"/api/suppliers/{milik}/invoice-exchange", {"mode": "weekly", "weekday": 2}
    assert (await klien.put(jalur, json=isi, headers=orang["kanda"])).status_code == 404
    assert "invoice_exchange" not in await db.suppliers.find_one({"id": milik})
    assert (await klien.put(jalur, json=isi, headers=orang["ksc"])).status_code == 200
    bersama = await _master(db, "suppliers", "sup", "all")
    assert (await klien.put(f"/api/suppliers/{bersama}/invoice-exchange", json=isi, headers=orang["kanda"])).status_code == 200


async def test_kategori_biaya_yang_diubah_adalah_yang_tampil(klien, db, orang, kepala_admin):
    """Satu kode bisa punya baris bersama dan baris per badan usaha: yang diubah = baris yang berlaku di badan usaha aktif."""
    kode = _id("kat")
    jalur = "/api/entity-masters/expense-categories/{}"   # cara lama `/expense-categories/{kode}` ditutup PP-02
    lain = await _master(db, "expense_categories", "excat", KSC, code=kode, label="KSC", account_code="6-4900", active=True)
    r = await klien.patch(jalur.format(lain), json={"label": "Diganti"}, headers=orang["kanda"])
    assert r.status_code == 403, r.text
    bersama = await _master(db, "expense_categories", "excat", "all", code=kode, label="Bersama", account_code="6-4900", active=True)
    r = await klien.patch(jalur.format(bersama), json={"label": "Bersama baru"}, headers=orang["kanda"])
    assert r.status_code == 409 and "Buat khusus" in r.json()["detail"], r.text   # dari dalam satu PT tidak mengubah semua PT
    r = await klien.patch(jalur.format(bersama), json={"label": "Bersama baru"}, headers={**kepala_admin, "X-Entity-Id": "all"})
    assert r.status_code == 200 and r.json()["id"] == bersama, r.text
    r = await klien.patch(jalur.format(lain), json={"label": "KSC baru"}, headers=orang["ksc"])
    assert r.status_code == 200 and r.json()["id"] == lain, r.text
    label = {d["id"]: d["label"] async for d in db.expense_categories.find({"code": kode})}
    assert label == {lain: "KSC baru", bersama: "Bersama baru"}
