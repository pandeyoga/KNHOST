"""G5-D — saldo & kredit banyak pelanggan dibaca massal; angkanya sama dengan membaca satu per satu."""
import pytest

from core_utils import now_iso

KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def toko(aplikasi, db):
    from services import customer_balance_service as cbs
    for i in range(6):
        cid = f"cus_sm_{i}"
        await db.customers.insert_one({"id": cid, "name": f"Toko Massal {i}", "code": f"SM{i}", "status": "active", "entity_id": KSC,
                                       "credit_limit": 1000000 * i, "created_at": now_iso()})
        for n in range(i):
            oid = f"so_sm_{i}_{n}"
            await db.sales_orders.insert_one({
                "id": oid, "number": f"SM-{i}-{n}", "customer_id": cid, "entity_id": KSC, "status": "confirmed", "payment_status": "unpaid",
                "grand_total": 250000 * (n + 1), "payment_term_code": "net30", "payments": [], "items": [], "created_at": now_iso()})
            await db.shipments.insert_one({"id": f"sj_{oid}", "order_id": oid, "created_at": f"2026-01-0{n + 1}T00:00:00+00:00"})
            await db.journal_entries.insert_one({"id": f"je_{oid}", "source_type": "shipment_revenue", "ref": {"order_id": oid}, "status": "posted",
                                                 "entity_id": KSC, "lines": []})
        await db.ar_receipts.insert_one({"id": f"rc_{cid}", "customer_id": cid, "entity_id": KSC, "status": "posted", "amount": 10000,
                                         "method": "transfer", "receipt_date": "2026-01-05", "created_at": now_iso()})
        await cbs.refresh(cid, KSC)
    return [c async for c in db.customers.find({"id": {"$regex": "^cus_sm_"}}, {"_id": 0}).sort("id", 1)]


async def test_kredit_massal_sama_dengan_satu_per_satu(toko):
    from services.customer_service import enrich_banyak, enrich_customer
    satu = [await enrich_customer(c) for c in toko]
    assert await enrich_banyak(toko) == satu
    assert satu[5]["credit"]["ar_outstanding"] > 0


async def test_saldo_basi_tidak_dipakai_dari_bacaan_massal(toko, db):
    from services import customer_balance_service as cbs
    pasangan = [(c["id"], KSC) for c in toko]
    cache = {}
    await cbs.muat(cache, pasangan)
    assert set(cache["saldo"]) == set(pasangan)
    lama = cache["saldo"][("cus_sm_2", KSC)]
    # dokumen disisipkan langsung (tanpa `refresh`) → sidik berbeda → pasangan itu dihitung ulang, bukan dipakai apa adanya
    await db.sales_orders.insert_one({"id": "so_sm_basi", "number": "SM-B", "customer_id": "cus_sm_2", "entity_id": KSC, "status": "confirmed",
                                      "payment_status": "unpaid", "grand_total": 777000, "payment_term_code": "net30", "payments": [], "items": [],
                                      "created_at": now_iso()})
    cache = {}
    await cbs.muat(cache, pasangan)
    assert set(cache["saldo"]) == set(pasangan)
    assert cache["saldo"][("cus_sm_2", KSC)]["fingerprint"] != lama["fingerprint"]
    assert cache["saldo"][("cus_sm_2", KSC)] == await cbs.get("cus_sm_2", KSC)
    from services.customer_service import enrich_banyak, enrich_customer
    assert await enrich_banyak(toko) == [await enrich_customer(c) for c in toko]


async def test_jumlah_kueri_daftar_pelanggan_tidak_naik_dengan_jumlah_toko(toko, klien, kepala_admin, db, monkeypatch):
    from services import customer_balance_service as cbs
    from services.customer_service import enrich_banyak
    await enrich_banyak(toko)   # saldo yang basi dibetulkan dulu
    panggil = []
    asli = cbs.get

    async def _hitung(*a, **k):
        panggil.append(a)
        return await asli(*a, **k)
    monkeypatch.setattr(cbs, "get", _hitung)
    r = await klien.get("/api/customers", headers=kepala_admin, params={"q": "Toko Massal", "page": 1, "page_size": 50})
    assert r.json()["total"] == 6 and panggil == []
