"""PLG-T6 — satu definisi "belanja" + aktivitas (belanja pertama/terakhir, kirim terakhir) di `customer_balances`.

Set pesanan uji pelanggan P di `ent_ksc` (tanggal = tanggal buku WIB; helper `pesanan` membaca `YYYY-MM-DD` sbg 10.00 WIB):
  SO1 confirmed 2026-10-01 · SO2 draft 11-20 · SO3 cancelled 11-25 · SO4 expired 11-26 · SO5 sample 11-27 ·
  SO6 pengganti retur 11-28 · SO7 reserved, created_at 2026-11-09T18:30:00Z (= 10 Nov 01.30 WIB).
Hitung tangan: yang dihitung belanja hanya SO1 dan SO7 → first_order_at 2026-10-01 (SO1), last_order_at 2026-11-10
(SO7, bukan 9 Nov: UTC 18.30 + 7 jam = 10 Nov WIB).
Surat jalan: SJ-a (SO1) 2026-10-05, SJ-b (SO7) 2026-11-12, SJ-c (SO6 pengganti) 2026-11-30, SJ-d (SO5 sampel) 2026-12-02,
SJ-e retur (`order_id` kosong) 2026-12-03 → last_shipped_at = 2026-11-12 (hanya SJ-a dan SJ-b milik belanja)."""
import uuid

import pytest

from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
S: dict = {}


def _uid(a: str) -> str:
    return f"{a}_plg6_{uuid.uuid4().hex[:8]}"


async def _sj(db, order_id: str, ent: str, tanggal: str):
    await db.shipments.insert_one({"id": _uid("shp"), "order_id": order_id, "entity_id": ent, "status": "dispatched",
                                   "created_at": f"{tanggal}T03:00:00+00:00"})


@pytest.fixture(scope="module")
async def p(db):
    cus = await pelanggan(db, nama="Toko P PLG6")
    so1 = await pesanan(db, cus, status="confirmed", created_at="2026-10-01")
    so2 = await pesanan(db, cus, status="draft", created_at="2026-11-20")
    so3 = await pesanan(db, cus, status="cancelled", created_at="2026-11-25")
    so4 = await pesanan(db, cus, status="expired", created_at="2026-11-26")
    so5 = await pesanan(db, cus, status="confirmed", order_type="sample", created_at="2026-11-27")
    so6 = await pesanan(db, cus, status="confirmed", created_at="2026-11-28",
                        replacement_for_return={"return_id": "ret_x", "return_number": "RTN-X"})
    so7 = await pesanan(db, cus, status="reserved", created_at="2026-11-09T18:30:00Z")
    await _sj(db, so1["id"], KSC, "2026-10-05")
    await _sj(db, so7["id"], KSC, "2026-11-12")
    await _sj(db, so6["id"], KSC, "2026-11-30")
    await _sj(db, so5["id"], KSC, "2026-12-02")
    await _sj(db, "", KSC, "2026-12-03")   # surat jalan retur: order_id kosong
    S.update(cus=cus, so=[so1, so2, so3, so4, so5, so6, so7])
    return cus


async def test_PLG6_U1_definisi(p, db):
    from services import customer_activity as ca
    so = S["so"]
    hasil = [o["status"] + ("/" + o["order_type"]) for o in so if ca.adalah_belanja(o)]
    assert [o["id"] for o in so if ca.adalah_belanja(o)] == [so[0]["id"], so[6]["id"]], hasil
    assert ca.tanggal_belanja(so[6]) == "2026-11-10"
    # kueri Mongo = padanan Python
    ids = {d["id"] async for d in db.sales_orders.find(ca.saring_belanja({"customer_id": p["id"]}), {"_id": 0, "id": 1})}
    assert ids == {so[0]["id"], so[6]["id"]}
    # `extra` menimpa/menambah
    assert ca.saring_belanja({"entity_id": KSC})["entity_id"] == KSC


async def test_PLG6_U2_hitung(p, db):
    from services import customer_activity as ca
    from services import customer_balance_service as cbs
    so = S["so"]
    a = await ca.hitung_aktivitas(p["id"], KSC)
    assert a == {"first_order_at": "2026-10-01", "first_order_id": so[0]["id"], "last_order_at": "2026-11-10",
                 "last_order_id": so[6]["id"], "last_order_number": so[6]["number"], "last_shipped_at": "2026-11-12"}
    # `compute` memuat keenam field dan `FIELDS` ikut menjaganya
    doc = await cbs.compute(p["id"], KSC)
    assert all(doc[k] == v for k, v in a.items())
    assert set(a) <= set(cbs.FIELDS)
    # PT lain tanpa pesanan → kosong
    assert await ca.hitung_aktivitas(p["id"], KANDA) == dict(ca.KOSONG)


async def test_PLG6_U3_tersimpan_saat_pesanan_dibuat(klien, db, akun, sesi):
    cus = await pelanggan(db, nama="Toko U3 PLG6")
    adm = await sesi("admin@kainnusantara.id", entitas=KSC)
    pid = _uid("prd")
    await db.products.insert_one({"id": pid, "sku": f"PLG6-{pid[-6:]}", "name": "Kain PLG6", "price": 20000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": f"wh_plg6_{pid[-6:]}", "name": "Gudang PLG6", "entity_id": KSC, "city": "Bandung"})
    await db.inventory_rolls.insert_one({
        "id": _uid("roll"), "roll_no": _uid("R"), "product_id": pid, "owner_entity_id": KSC,
        "warehouse_id": f"wh_plg6_{pid[-6:]}", "status": "available", "active_movement": None, "length_remaining": 50.0,
        "lot": "L-PLG6", "created_at": "2026-12-01T00:00:00+00:00"})
    assert await db.customer_balances.find_one({"customer_id": cus["id"]}) is None
    r = await klien.post("/api/sales-orders", headers=adm, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
        "payment_term_code": "NET30", "items": [{"product_id": pid, "quantity": 50, "unit": "meter"}]})
    assert r.status_code == 200, r.text
    baru = r.json()
    row = await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC}, {"_id": 0})
    assert row and row["last_order_id"] == baru["id"] and row["first_order_id"] == baru["id"]
    assert row["last_order_number"] == baru["number"] and row["last_order_at"] == row["first_order_at"] != ""


async def test_PLG6_U4_kedaluwarsa_menyegarkan(db):
    from services import customer_balance_service as cbs
    from services.inventory_service import _kedaluwarsakan
    cus = await pelanggan(db, nama="Toko U4 PLG6")
    lama = await pesanan(db, cus, status="confirmed", created_at="2026-10-01")
    akhir = await pesanan(db, cus, status="reserved", created_at="2026-11-10")
    await cbs.refresh(cus["id"], KSC)
    row = await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC})
    assert row["last_order_id"] == akhir["id"] and row["last_order_at"] == "2026-11-10"

    async def masih(_o):
        return True
    ok = await _kedaluwarsakan(akhir, precondition={"status": "reserved"}, masih_kedaluwarsa=masih, alasan="uji PLG6",
                               aksi_audit="reservation_expired", catatan_audit="uji", catatan_batal="uji")
    assert ok is True
    assert (await db.sales_orders.find_one({"id": akhir["id"]}))["status"] == "expired"
    row = await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC})
    # hitung tangan: reservasi 10 Nov kedaluwarsa → belanja terakhir mundur ke SO lama 1 Okt
    assert row["last_order_id"] == lama["id"] and row["last_order_at"] == "2026-10-01"


async def test_PLG6_U5_toko_lintas_pt(p, db):
    from services import customer_activity as ca
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama="Toko U5 PLG6")
    await pesanan(db, cus, status="confirmed", created_at="2026-10-15", ent=KSC)
    so_k = await pesanan(db, cus, status="confirmed", created_at="2026-12-01", ent=KANDA)
    so_k0 = await pesanan(db, cus, status="confirmed", created_at="2026-09-20", ent=KANDA)
    await cbs.refresh(cus["id"])
    await _sj(db, so_k["id"], KANDA, "2026-12-04")
    await cbs.refresh(cus["id"], KANDA)
    # baris ent_ksc: last 2026-11-10 (sesuai brief) ditulis langsung supaya angka hitung tangan sama dengan rencana
    await db.customer_balances.update_one({"customer_id": cus["id"], "entity_id": KSC},
                                          {"$set": {"last_order_at": "2026-11-10", "last_order_id": "so_ksc"}})
    a = (await ca.aktivitas_toko([cus["id"], "tidak_ada"]))
    t = a[cus["id"]]
    assert t["last_order_at"] == "2026-12-01" and t["last_entity_id"] == KANDA and t["last_order_id"] == so_k["id"]
    # belanja pertama = terkecil lintas PT: ent_kanda 2026-09-20
    assert t["first_order_at"] == "2026-09-20" and t["first_entity_id"] == KANDA and t["first_order_id"] == so_k0["id"]
    assert t["last_shipped_at"] == "2026-12-04"
    assert a["tidak_ada"]["last_order_at"] == "" and a["tidak_ada"]["last_entity_id"] == ""
    assert await ca.aktivitas_toko([]) == {}
    await cbs.refresh(cus["id"], KSC)   # pulihkan baris yang disunting tangan di atas


async def test_PLG6_U6_walk_in_kosong(db):
    from services import customer_activity as ca
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama="Walk-in PLG6", shared_walk_in=True)
    so = await pesanan(db, cus, status="confirmed", created_at="2026-11-01")
    await _sj(db, so["id"], KSC, "2026-11-02")
    assert await ca.hitung_aktivitas(cus["id"], KSC) == dict(ca.KOSONG)
    await cbs.refresh(cus["id"], KSC)
    t = (await ca.aktivitas_toko([cus["id"]]))[cus["id"]]
    assert t["first_order_at"] == t["last_order_at"] == t["last_shipped_at"] == ""


async def test_PLG6_U7_invarian(p, db):
    import importlib
    from services import customer_balance_service as cbs
    await cbs.refresh(p["id"], KSC)
    st = await cbs.verify_stored()
    assert st["bad"] == [], st["bad"]
    # data basi → INV-BAL-01 menangkap (aktivitas ikut dibandingkan)
    await db.customer_balances.update_one({"customer_id": p["id"], "entity_id": KSC}, {"$set": {"last_order_at": "2020-01-01"}})
    st = await cbs.verify_stored()
    assert any("last_order_at" in b for b in st["bad"]), st["bad"]
    await cbs.refresh(p["id"], KSC)
    assert (await cbs.verify_stored())["bad"] == []
    # INV-PLG-01: dua baris terbuka disisip paksa; INV-PLG-02: PIC tim ≠ pemegang
    ip = importlib.import_module("integrity_pelanggan")
    bersih = await ip.periksa_pelanggan(db)
    cus = await pelanggan(db, nama="Toko U7 PLG6", sales_id="usr_a")
    # indeks unik satu-baris-terbuka (Task 2) dicabut agar pelanggaran bisa disisip paksa — jaring kedua INV-PLG-01;
    # DIPULIHKAN di `finally` supaya uji lain dalam sesi yang sama tidak terpengaruh
    dicabut = {n: i for n, i in (await db.customer_owner_history.index_information()).items()
               if i.get("unique") and n != "_id_"}
    for n in dicabut:
        await db.customer_owner_history.drop_index(n)
    try:
        await _invarian_plg(db, ip, cus, bersih)
    finally:
        await db.customer_owner_history.delete_many({"customer_id": cus["id"]})
        for n, i in dicabut.items():
            ekstra = {k: i[k] for k in ("partialFilterExpression", "sparse") if k in i}
            await db.customer_owner_history.create_index(i["key"], name=n, unique=True, **ekstra)
    vdi = importlib.import_module("verify_data_integrity")
    assert any(k == "pelanggan" and "INV-PLG" in prefix for k, _f, _d, prefix in vdi._layer_registry())


async def _invarian_plg(db, ip, cus, bersih):
    for sid in ("usr_a", "usr_b"):
        await db.customer_owner_history.insert_one({"id": _uid("coh"), "customer_id": cus["id"], "entity_id": KSC,
                                                    "sales_id": sid, "terbuka": True, "kind": "buat",
                                                    "valid_from": "2026-12-01T00:00:00+00:00", "valid_to": None})
    r = await ip.periksa_pelanggan(db)
    assert len(r["plg01"]) == len(bersih["plg01"]) + 1 and any(cus["id"] in x and "2 baris" in x for x in r["plg01"])
    assert not any(cus["id"] in x for x in r["plg02"])
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"assigned_sales_id": "usr_z"}})
    r = await ip.periksa_pelanggan(db)
    assert any(cus["id"] in x for x in r["plg02"])
    # satu baris terbuka yang cocok → bersih; pelanggan tanpa riwayat dilewati (data lama)
    await db.customer_owner_history.delete_many({"customer_id": cus["id"]})
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"assigned_sales_id": "usr_a"}})
    r = await ip.periksa_pelanggan(db)
    assert not any(cus["id"] in x for x in r["plg01"] + r["plg02"])


async def test_PLG6_U8_pengganti_retur_ditautkan_sesudah_dibuat(db):
    """Pesanan pengganti dibuat (kait `create_order` menyegarkan: ia tampak belanja), LALU tautan `replacement_for_return`
    ditulis tanpa refresh. Sidik kini memuat bendera itu → baris basi terdeteksi (WARN, bukan merah) dan `get` menghitung
    ulang; `segarkan_pesanan` (dipanggil `return_replacement_service.create` sesudah tautan) membetulkan baris tersimpan."""
    from services import customer_activity as ca
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama="Toko U8 PLG6")
    asal = await pesanan(db, cus, status="confirmed", created_at="2026-10-01")
    peng = await pesanan(db, cus, status="confirmed", created_at="2026-11-15")
    await cbs.refresh(cus["id"], KSC)
    row = await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC})
    assert row["last_order_id"] == peng["id"]   # belum bertaut: dihitung belanja
    await db.sales_orders.update_one({"id": peng["id"]}, {"$set": {"replacement_for_return": {"return_id": "ret_u8"}}})
    st = await cbs.verify_stored()
    assert (cus["id"], KSC) in [tuple(x) for x in st["stale"]] and st["bad"] == []   # sidik berubah, bukan merah
    assert (await cbs.get(cus["id"], KSC))["last_order_id"] == asal["id"]
    # jalur kait: tautan ditulis lalu `segarkan_pesanan`
    await db.customer_balances.update_one({"customer_id": cus["id"], "entity_id": KSC},
                                          {"$set": {"last_order_id": peng["id"], "last_order_at": "2026-11-15"}})
    await ca.segarkan_pesanan(peng["id"])
    row = await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC})
    assert row["last_order_id"] == asal["id"] and row["last_order_at"] == "2026-10-01"
    assert (await cbs.verify_stored())["bad"] == []


async def test_PLG6_U9_surat_jalan_tanpa_refresh_terdeteksi(db):
    """Surat jalan terbit tetapi `sync_order` kembali lebih awal (rencana cicilan manual / jadwal void) sehingga tak ada
    refresh. Sidik kini memuat banyak + surat jalan terbaru → baris basi terdeteksi, `get` menghitung ulang; kait
    `segarkan_pesanan` di `dispatch_task` memperbarui `last_shipped_at` tersimpan."""
    from services import customer_activity as ca
    from services import customer_balance_service as cbs
    cus = await pelanggan(db, nama="Toko U9 PLG6")
    so = await pesanan(db, cus, status="confirmed", created_at="2026-10-01")
    await cbs.refresh(cus["id"], KSC)
    assert (await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC}))["last_shipped_at"] == ""
    await _sj(db, so["id"], KSC, "2026-10-09")
    st = await cbs.verify_stored()
    assert (cus["id"], KSC) in [tuple(x) for x in st["stale"]] and st["bad"] == []
    assert (await cbs.get(cus["id"], KSC))["last_shipped_at"] == "2026-10-09"
    await _sj(db, so["id"], KSC, "2026-10-20")
    await ca.segarkan_pesanan(so["id"])
    assert (await db.customer_balances.find_one({"customer_id": cus["id"], "entity_id": KSC}))["last_shipped_at"] == "2026-10-20"
    assert (await cbs.verify_stored())["bad"] == []
