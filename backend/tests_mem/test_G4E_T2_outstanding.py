"""G4-E T2 (N2-b; O1-6, O1-7) — outstanding per SO dan per pelanggan di "Penjualan Saya".

Fixture = pola `test_G2B_T7_penanggung_tagih` (jadwal tagihan + surat jalan + jurnal pendapatan): pelanggan X dulu milik Ani,
kini milik Budi. SO-1 dibuat Ani, tim Ani (PIC 70 %) + Cici (co 30 %); SO-2 dibuat Budi; keduanya terkirim dan lewat tempo.

* outstanding saya = `collection_worklist` (penanggung jawab tagih; co-sales melihat dengan `peran_tagih="co_sales"`);
* per pelanggan = agregasi baris per SO (jumlah sama);
* pemilik nonaktif -> tagihan SO lama pindah ke sales pelanggan sekarang;
* sort dibaca (`-outstanding`), cari, halaman; `by` tak dikenal 422;
* peran tanpa izin lihat harga jual menerima "••••" (jalur terdaftar di redaktor nominal) dan urut menurut uang diabaikan.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _id(awal: str) -> str:
    return f"{awal}_g4et2_{uuid.uuid4().hex[:8]}"


def _jam(tanggal: str) -> str:
    return f"{tanggal}T03:00:00+00:00"


async def _pesanan(db, cid: str, sales: dict, team: list, nilai: float = 1_000_000.0) -> dict:
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G4ET2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": "Toko X", "status": "shipped", "grand_total": nilai, "total_amount": nilai,
          "ppn_amount": 0.0, "payments": [], "paid_total": 0.0, "payment_status": "unpaid",
          "payment_term_code": "NET30", "payment_term_days": 30, "items": [], "sales_id": sales["id"],
          "sales_name": sales["name"], "sales_team": team, "created_at": _jam("2026-08-25"),
          "confirmed_at": _jam("2026-08-25")}
    await db.sales_orders.insert_one(dict(so))
    await bss.on_order_confirmed(so["id"])
    shid, nomor = _id("shp"), f"SJ-{so['number'][-5:]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": nomor, "order_id": so["id"], "entity_id": KSC,
                                   "status": "dispatched", "created_at": _jam("2026-09-01")})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": nilai, "credit": 0.0},
                                  {"account_code": "4-1000", "debit": 0.0, "credit": nilai}],
                           description=f"Pengakuan penjualan {so['number']} · {nomor}", date=_jam("2026-09-01"),
                           source_type="shipment_revenue", source_id=shid, entity_id=KSC, created_by="system",
                           source_label=nomor, ref={"order_id": so["id"], "order_number": so["number"]})
    await bss.on_shipment_posted(so["id"], nomor)
    return so


@pytest.fixture(scope="module")
async def d(db, akun):
    ani, budi, cici = [await akun("sales", entitas=(KSC,)) for _ in range(3)]
    cid = _id("cus")
    await db.customers.insert_one({"id": cid, "name": "Toko X", "entity_id": KSC, "status": "active",
                                   "payment_profile": {}, "deposit_balance": 0.0, "assigned_sales_id": budi["id"],
                                   "sales_team": [{"sales_id": budi["id"], "role": "pic", "split_pct": 100.0}]})
    so1 = await _pesanan(db, cid, ani, [{"sales_id": ani["id"], "role": "pic", "split_pct": 70.0},
                                        {"sales_id": cici["id"], "role": "co", "split_pct": 30.0}], 1_000_000.0)
    so2 = await _pesanan(db, cid, budi, [{"sales_id": budi["id"], "role": "pic", "split_pct": 100.0}], 400_000.0)
    return {"ani": ani, "budi": budi, "cici": cici, "so1": so1["id"], "so2": so2["id"], "cid": cid}


async def _ambil(klien, sesi, u, **params):
    r = await klien.get("/api/penjualan-saya/outstanding", headers=await sesi(u, entitas=KSC), params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_per_so_pemilik_dan_co_sales(klien, sesi, d):
    ani = {x["order_id"]: x for x in (await _ambil(klien, sesi, d["ani"], by="so"))["items"]}
    budi = {x["order_id"]: x for x in (await _ambil(klien, sesi, d["budi"], by="so"))["items"]}
    cici = {x["order_id"]: x for x in (await _ambil(klien, sesi, d["cici"], by="so"))["items"]}
    assert (set(ani), set(budi), set(cici)) == ({d["so1"]}, {d["so2"]}, {d["so1"]})
    assert ani[d["so1"]]["peran_tagih"] == "penanggung_jawab" and cici[d["so1"]]["peran_tagih"] == "co_sales"
    assert ani[d["so1"]]["outstanding"] == 1_000_000.0 and ani[d["so1"]]["overdue"] is True


async def test_per_pelanggan_agregat_sama_dengan_per_so(klien, sesi, d, db):
    await db.users.update_one({"id": d["ani"]["id"]}, {"$set": {"status": "inactive"}})
    so = await _ambil(klien, sesi, d["budi"], by="so")                       # pemilik nonaktif -> Budi menagih SO-1 juga
    pel = await _ambil(klien, sesi, d["budi"], by="pelanggan")
    assert {x["order_id"] for x in so["items"]} == {d["so1"], d["so2"]}
    (p,) = pel["items"]
    assert p["customer_id"] == d["cid"] and p["so_count"] == 2
    assert p["outstanding"] == sum(x["outstanding"] for x in so["items"]) == 1_400_000.0
    assert p["max_days_late"] == max(x["days_late"] for x in so["items"]) and p["overdue_count"] == 2
    assert so["ringkas"]["total"] == pel["ringkas"]["total"] == 1_400_000.0
    r = await klien.get("/api/penjualan-saya/ringkasan", headers=await sesi(d["budi"], entitas=KSC))
    assert r.json()["outstanding"] == {"so": 2, "pelanggan": 1, "total": 1_400_000.0, "terlambat": 2}
    await db.users.update_one({"id": d["ani"]["id"]}, {"$set": {"status": "active"}})


async def test_sort_cari_halaman(klien, sesi, d, db):
    await db.users.update_one({"id": d["ani"]["id"]}, {"$set": {"status": "inactive"}})
    j = await _ambil(klien, sesi, d["budi"], by="so", sort="outstanding")
    assert [x["outstanding"] for x in j["items"]] == [400_000.0, 1_000_000.0] and j["sort"] == "outstanding"
    j = await _ambil(klien, sesi, d["budi"], by="so", sort="-outstanding", page_size=1)
    assert [x["order_id"] for x in j["items"]] == [d["so1"]] and j["has_more"] is True and j["total"] == 2
    j = await _ambil(klien, sesi, d["budi"], by="so", q="G4ET2-" + d["so2"][-5:].upper())
    assert j["total"] in (0, 1)
    j = await _ambil(klien, sesi, d["budi"], by="so", sort="password")
    assert j["sort"] == "-days_late"
    await db.users.update_one({"id": d["ani"]["id"]}, {"$set": {"status": "active"}})


async def test_by_tak_dikenal_422(klien, sesi, d):
    r = await klien.get("/api/penjualan-saya/outstanding", headers=await sesi(d["ani"], entitas=KSC), params={"by": "x"})
    assert r.status_code == 422


async def test_harga_jual_tersamar_menyamarkan_uang_dan_urut(klien, db, akun, sesi, d, peran_tanpa_acuan):
    """Peran kustom tanpa izin lihat harga jual (`nominal.harga_jual`): angka uang "••••", urut menurut uang diabaikan."""
    rid = await peran_tanpa_acuan({"order": ["view"]}, label="Sales tersamar G4E")
    u = await akun(rid, entitas=(KSC,))
    await db.sales_orders.update_many({"id": {"$in": [d["so1"], d["so2"]]}}, {"$set": {
        "sales_id": u["id"], "created_by": u["id"], "sales_team": [{"sales_id": u["id"], "role": "pic", "split_pct": 100.0}]}})
    j = await _ambil(klien, sesi, u, by="so", sort="-outstanding")
    assert j["items"], j
    assert all(x["outstanding"] == "••••" for x in j["items"]), j["items"]
    assert j["sort"] == "-days_late"
    p = await _ambil(klien, sesi, u, by="pelanggan")
    assert all(x["outstanding"] == "••••" for x in p["items"])
    r = await klien.get("/api/penjualan-saya/pesanan", headers=await sesi(u, entitas=KSC))
    assert all(x["grand_total"] == "••••" for x in r.json()["items"])
