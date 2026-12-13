"""PLG-T7 — semua pembaca "belanja terakhir" memakai SATU definisi (`customer_activity`): kartu pelanggan (`customer_360`),
top pelanggan, Tanya KN `inactive_customers`, kartu tindak lanjut asisten, dan estimasi "dipesan" profitabilitas.

Set pesanan Task 6 (pelanggan P, `ent_ksc`; tanggal = tanggal buku WIB; `pesanan` membaca `YYYY-MM-DD` sbg 10.00 WIB):
  SO1 confirmed 2026-10-01 Rp100.000 · SO2 draft 11-20 Rp200.000 · SO3 cancelled 11-25 Rp300.000 · SO4 expired 11-26 Rp400.000 ·
  SO5 sample 11-27 Rp500.000 · SO6 pengganti retur 11-28 Rp600.000 · SO7 reserved, `2026-11-09T18:30:00Z` (= 10 Nov WIB) Rp50.000.
Hitung tangan: belanja = SO1 + SO7 → LTV = 150.000, 2 pesanan, belanja terakhir = 2026-11-10 di SEMUA pembaca
(UTC-nya 9 Nov; WIB 10 Nov)."""
import types

import pytest

from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
S: dict = {}


@pytest.fixture(scope="module")
async def p(db):
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama="Toko P PLG7", created_at="2026-01-01")   # PLB-T11: patokan tanpa belanja = belanja terakhir
    so = [await pesanan(db, cus, status="confirmed", created_at="2026-10-01", total=100_000),
          await pesanan(db, cus, status="draft", created_at="2026-11-20", total=200_000),
          await pesanan(db, cus, status="cancelled", created_at="2026-11-25", total=300_000),
          await pesanan(db, cus, status="expired", created_at="2026-11-26", total=400_000),
          await pesanan(db, cus, status="confirmed", order_type="sample", created_at="2026-11-27", total=500_000),
          await pesanan(db, cus, status="confirmed", created_at="2026-11-28", total=600_000,
                        replacement_for_return={"return_id": "ret_x", "return_number": "RTN-X"}),
          await pesanan(db, cus, status="reserved", created_at="2026-11-09T18:30:00Z", total=50_000)]
    await cbs.refresh(cus["id"], KSC)
    S.update(cus=cus, so=so)
    return cus


def _ctx():
    return types.SimpleNamespace(allowed_entity_ids=[KSC], is_cross_entity=False, can_view_combined=False,
                                 active_entity_id=KSC, view_all=False)


async def _admin(db):
    return await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})


async def _inactive(db, hari=1):
    from services import ai_tools
    res = await ai_tools.list_records({"record_type": "inactive_customers", "days": hari, "limit": 500},
                                      await _admin(db), _ctx())
    return {r["customer"]: r["last_order"] for r in res["rows"]}


async def _kartu(db, jenis, cids):
    from services import ai_actions, analytics_engine as engine
    user = await _admin(db)
    sc = await engine.build_scope(user, _ctx())
    return (await ai_actions._reminders(jenis, {"customer_ids": cids}, user, sc))["reminders"]


async def test_PLG7_U1_belanja_terakhir_sama_di_semua_pembaca(p, db, klien, kepala_admin):
    from services.customer_service import customer_360
    # kartu pelanggan
    c360 = await customer_360(p["id"])
    assert c360["stats"]["last_order_date"] == "2026-11-10"
    # top pelanggan (HTTP)
    r = await klien.get("/api/reports/top-customers", headers=kepala_admin, params={"limit": 500, "entity_id": KSC})
    assert r.status_code == 200, r.text
    baris = {x["customer_id"]: x for x in r.json()}
    assert baris[p["id"]]["last_order_date"] == "2026-11-10"
    # Tanya KN — ambang 1 hari
    assert (await _inactive(db, 1))[p["name"]] == "2026-11-10"
    # kartu tindak lanjut pelanggan tidak aktif
    kartu = await _kartu(db, "customer_followup", [p["id"]])
    assert [k["last_order"] for k in kartu if k["customer_id"] == p["id"]] == ["2026-11-10"]


async def test_PLG7_U2_ltv_tanpa_draf_sampel(p, db, klien, kepala_admin):
    from services.customer_service import customer_360
    st = (await customer_360(p["id"]))["stats"]
    # hitung tangan: SO1 100.000 + SO7 50.000 = 150.000 (draf/batal/kedaluwarsa/sampel/pengganti tidak masuk)
    assert st["lifetime_value"] == 150_000 and st["total_orders"] == 2 and st["cancelled_orders"] == 5
    # top pelanggan: jumlah & omzet sama (tanpa PPN: ppn_amount 0)
    r = await klien.get("/api/reports/top-customers", headers=kepala_admin, params={"limit": 500, "entity_id": KSC})
    x = {y["customer_id"]: y for y in r.json()}[p["id"]]
    assert x["order_count"] == 2 and x["total_revenue"] == 150_000


async def test_PLG7_U3_ganti_nama_tetap_tergabung(p, db, klien, kepala_admin, monkeypatch):
    from services import ai_tools
    cus = await pelanggan(db, nama="Toko Lama PLG7")
    so = await pesanan(db, cus, status="confirmed", created_at="2026-10-01")   # customer_name = "Toko Lama PLG7"
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"name": "Toko Baru PLG7"}})

    async def piutang(sc, overdue_only, limit, cfilter=None, with_id=False):
        assert with_id, "pembaca tindak lanjut harus meminta id pelanggan"
        return [{"number": so["number"], "customer": so["customer_name"], "customer_id": so["customer_id"],
                 "due_date": "2026-10-31", "days_overdue": 42, "outstanding": 100_000.0, "payment_status": "unpaid"}]
    monkeypatch.setattr(ai_tools, "_ar_orders", piutang)
    kartu = await _kartu(db, "collection_followup", [cus["id"]])
    assert [(k["customer"], k["orders"]) for k in kartu] == [("Toko Baru PLG7", [so["number"]])]
    # top pelanggan memakai nama toko hidup, bukan potret nama di pesanan
    r = await klien.get("/api/reports/top-customers", headers=kepala_admin, params={"limit": 500, "entity_id": KSC})
    assert {y["customer_id"]: y for y in r.json()}[cus["id"]]["customer_name"] == "Toko Baru PLG7"


async def test_PLG7_U4_merged_tidak_ikut(p, db):
    cus = await pelanggan(db, nama="Toko Merged PLG7", status="merged")
    # PLB-T11 — "tanpa belanja" dihitung dari patokan (dibuat/diserahkan) bila belum pernah belanja: toko dibuat lama
    # (2026-01-01) sudah lewat batas, toko yang baru dibuat hari ini belum.
    aktif = await pelanggan(db, nama="Toko Tanpa Belanja PLG7", created_at="2026-01-01")
    nonaktif = await pelanggan(db, nama="Toko Nonaktif PLG7", status="inactive")
    walk = await pelanggan(db, nama="Walk-in PLG7", shared_walk_in=True)
    hasil = await _inactive(db, 1)
    assert cus["name"] not in hasil and nonaktif["name"] not in hasil and walk["name"] not in hasil
    assert hasil[aktif["name"]] == "—"   # aktif, belum pernah belanja
    # kartu tindak lanjut otomatis (tanpa daftar id) juga melewati toko merged
    from services import ai_actions, analytics_engine as engine
    user = await _admin(db)
    sc = await engine.build_scope(user, _ctx())
    nama = {k["customer"] for k in (await ai_actions._reminders("customer_followup", {}, user, sc))["reminders"]}
    assert cus["name"] not in nama and aktif["name"] in nama


async def test_PLG7_U5_profitabilitas_dipesan_satu_definisi(p, db):
    from services import customer_activity as ca
    # padanan kueri "dipesan": hanya SO1 dan SO7 milik P (draf, batal, kedaluwarsa, sampel, pengganti retur tidak)
    ids = {o["id"] async for o in db.sales_orders.find(ca.saring_belanja({"customer_id": p["id"]}), {"_id": 0, "id": 1})}
    assert ids == {S["so"][0]["id"], S["so"][6]["id"]}
    import services.profitability_service as ps
    assert not hasattr(ps, "SOLD_STATUSES")
    import services.customer_service as cs
    assert not hasattr(cs, "DEAD_ORDER_STATUSES")


# ═══ PLG-AKHIR (M1) — pesanan tanpa pelanggan di 10 besar tidak membuat top pelanggan 500 ═══════════════════════════
async def test_PLG7_U6_top_pelanggan_pesanan_tanpa_pelanggan(p, db, klien, kepala_admin):
    yatim = [{"id": f"so_plg7_yatim_{i}", "number": f"SO-PLG7-Y{i}", "entity_id": KSC, "customer_name": "Tanpa Toko",
              "status": "confirmed", "order_type": "regular", "grand_total": 99_000_000.0, "total_amount": 99_000_000.0,
              "ppn_amount": 0.0, "payments": [], "created_at": "2026-11-01T03:00:00+00:00", **isi}
             for i, isi in enumerate(({"customer_id": None}, {"customer_id": ""}, {}))]
    await db.sales_orders.insert_many([dict(x) for x in yatim])
    try:
        r = await klien.get("/api/reports/top-customers", headers=kepala_admin, params={"limit": 10, "entity_id": KSC})
        assert r.status_code == 200, r.text   # dulu KeyError `akt[None]` → 500
        assert all(x["customer_id"] for x in r.json()) and p["id"] in {x["customer_id"] for x in r.json()}, r.json()
    finally:
        await db.sales_orders.delete_many({"id": {"$in": [x["id"] for x in yatim]}})
