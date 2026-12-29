"""STOK-1 — satu dunia kecil berisi semua keadaan roll, dibaca lewat semua alamat: layar Stok, jendela barang, daftar roll, HP, dan unduhan.

Hitungan tangan (semua roll 50 yard, PT Sukacita, gudang Woven kecuali disebut lain):
  Tersedia 20 (1.000)   Dipesan 6 (300)   Keep 4 (200)   Disisihkan 2 (100)   belum bisa dipakai 3: 2 diperiksa, 1 di bawah kodenya
  Di jalan 5 (250, pindah gudang, belum dipesan)   Dibawa ke Transit 4 (200)   Akan datang 26 (PO 20 roll 1.000 + dari PT lain 6 roll 300)
  Ada di gudang 20 + 6 + 4 + 2 + 3 = 35 roll      Siap dijanjikan 1.000 + 250 + 1.300 − 0 = 2.550, 51 roll
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from tests_mem.pembantu_kirim import KANDA, KSC, hari, uid

pytestmark = pytest.mark.anyio
KARTU = {"tersedia": (20, 1000), "dipesan": (6, 300), "keep": (4, 200), "disisihkan": (2, 100), "di_jalan": (5, 250),
         "ke_transit": (4, 200), "akan_datang": (26, 1300)}


class Dunia:
    def __init__(self, db):
        self.db, self.n = db, 0

    async def roll(self, pid: str, banyak: int, status: str = "available", *, pt: str = KSC, wh: str = "", panjang: float = 50, **k) -> list:
        out = []
        for _ in range(banyak):
            self.n += 1
            out.append({"id": uid("roll"), "roll_no": f"RL-S1-{self.n:04d}", "product_id": pid, "owner_entity_id": pt, "warehouse_id": wh or self.woven,
                        "status": status, "length_initial": panjang, "length_remaining": panjang, "length": panjang, "unit": "yard", "grade": "A",
                        "lot": f"LOT-{self.n % 3}", "bin_id": "rak1", "bin_code": "A03", "po_number": "KSC/PO-RAHASIA", "unit_cost": 30000, "active_movement": None,
                        "created_at": now_iso(), **k})
        await self.db.inventory_rolls.insert_many([dict(r) for r in out])
        return out

    async def barang(self, nama: str, **k) -> str:
        pid = uid("prd")
        await self.db.products.insert_one({"id": pid, "sku": pid[-8:].upper(), "name": nama, "price": 50000, "base_unit": "yard", "grade": "A",
                                           "status": "active", "lifecycle": "produksi", "category": "uji", "is_active": True, **k})
        return pid

    async def pesanan(self, status: str, sales: dict, toko: str, **k) -> str:
        self.n += 1
        oid = uid("so")
        await self.db.sales_orders.insert_one({"id": oid, "number": f"KSC/SO-S1{self.n:03d}", "entity_id": KSC, "status": status, "customer_id": uid("cus"),
                                               "customer_name": toko, "created_by": sales["id"], "sales_id": sales["id"], "sales_name": sales["name"],
                                               "created_at": now_iso(), "items": [], **k})
        return oid

    async def saldo(self, *pids: str) -> None:
        from services.roll_service import rebuild_balance
        async for s in self.db.inventory_rolls.aggregate([{"$match": {"product_id": {"$in": list(pids)}}}, {"$group": {
                "_id": {"p": "$product_id", "w": "$warehouse_id", "o": "$owner_entity_id"}}}]):
            await rebuild_balance(s["_id"]["p"], s["_id"]["w"], s["_id"]["o"])


@pytest.fixture(scope="module")
async def d(db, akun, sesi):
    d = Dunia(db)
    situs = {}
    for nama, kota in (("Rancamalang", "Bandung"), ("Jakarta", "Jakarta")):
        situs[nama] = uid("site")
        await db.warehouse_sites.insert_one({"id": situs[nama], "name": nama, "city": kota, "active": True, "is_active": True})
    for kunci, nama, di in (("woven", "Gudang Woven", "Rancamalang"), ("transit", "Gudang Transit", "Rancamalang"), ("jakarta", "Gudang Jakarta", "Jakarta")):
        wid = uid("wh")
        setattr(d, kunci, wid)
        await db.warehouses.insert_one({"id": wid, "code": kunci.upper()[:3], "name": nama, "site_id": situs[di], "city": "Bandung" if di != "Jakarta" else "Jakarta",
                                        "sharing_mode": "shared", "active": True, "is_active": True, "created_at": now_iso()})
    s1, s2 = await akun("sales"), await akun("sales")
    gudang = await akun("warehouse", entitas=(KSC, KANDA))
    await db.users.update_one({"id": gudang["id"]}, {"$set": {"location_site_ids": [situs["Rancamalang"]], "location_warehouse_ids": [d.woven]}})
    d.h = {"manajer": await sesi(await akun("manager")), "sales": await sesi(s1), "sales2": await sesi(s2), "gudang": await sesi(gudang),
           "md": await sesi(await akun("md")), "finance": await sesi(await akun("finance"))}
    d.s1, d.s2 = s1, s2
    p = d.p = await d.barang("Katun Toyobo Putih Satu Dunia")
    # sisanya di gudang
    await d.roll(p, 17)
    await d.roll(p, 3, wh=d.jakarta)
    d.so_jalan = await d.pesanan("confirmed", s1, "Toko Melati")
    d.so_keep = await d.pesanan("reserved", s2, "Toko Mawar", reservation_expires_at=f"{hari(2)}T10:00:00+00:00")
    await d.roll(p, 6, "reserved", reserved_ref={"type": "sales_order", "id": d.so_jalan})
    await d.roll(p, 4, "reserved", reserved_ref={"type": "sales_order", "id": d.so_keep})
    await d.roll(p, 2, earmarked_for={"type": "customer", "id": "cus_anggrek", "name": "Toko Anggrek"})
    await d.roll(p, 2, "quarantine")
    await d.roll(p, 1, grade="B")
    # di jalan: pindah gudang biasa (rollnya mencatat pindahannya di `reserved_ref`), dan bawaan pesanan ke Transit
    for tid, kunci, isi in (("pindah", "t_pindah", {"source_warehouse_id": d.jakarta, "expected_arrival_date": hari(2)}),
                            ("bawa", "t_bawa", {"source_warehouse_id": d.woven, "jenis": "bawa_transit"})):
        setattr(d, kunci, uid("trn"))
        await db.warehouse_transfers.insert_one({"id": getattr(d, kunci), "code": f"KSC/TRF-{tid}", "number": f"KSC/TRF-{tid}", "status": "dispatched", "entity_id": KSC,
                                                 "transfer_kind": "intra_entity", "dest_warehouse_id": d.transit, "items": [], "created_at": now_iso(), **isi})
    await d.roll(p, 5, "in_transit_transfer", wh=d.jakarta, reserved_ref={"type": "wh_transfer", "id": d.t_pindah})
    await d.roll(p, 4, "in_transit_transfer", reserved_ref={"type": "sales_order", "id": d.so_jalan},
                 transfer_ref={"type": "wh_transfer", "id": d.t_bawa, "so_id": d.so_jalan})
    # belum berupa roll
    await db.purchase_orders.insert_one({"id": uid("po"), "po_number": "KSC/PO-S1", "status": "sent", "entity_id": KSC, "warehouse_id": d.woven,
                                         "expected_delivery_date": hari(7), "items": [{"product_id": p, "quantity": 1000, "unit": "yard", "qty_rolls": 20}]})
    await db.interco_transactions.insert_one({"id": uid("ict"), "number": "KSC/IC-S1", "role": "buyer", "status": "confirmed", "buyer_entity_id": KSC,
                                              "seller_entity_id": KANDA, "due_date": hari(3), "items": [{"product_id": p, "quantity": 300, "unit": "yard"}]})
    await d.roll(p, 14, pt=KANDA)
    await d.saldo(p)
    return d


async def baca(klien, h, alamat: str, **q):
    r = await klien.get(f"/api{alamat}", headers=h, params=q)
    assert r.status_code == 200, (alamat, r.status_code, r.text[:400])
    return r.json()


async def baris_papan(klien, h, pid: str, nama: str, **q) -> dict:
    j = await baca(klien, h, "/inventory/status-board", page=1, page_size=50, q=nama, **q)
    return next(r for r in j["items"] if r["product_id"] == pid)


def isi(kartu: dict) -> dict:
    return {k: (v["rolls"], v["qty"]) for k, v in kartu.items()}


async def semua_roll(klien, h, pid: str, **q) -> list:
    return (await baca(klien, h, "/inventory/rolls", page=1, page_size=200, product_id=pid, scope="stok", **q))["items"]


# ── tujuh kartu ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_tujuh_kartu_di_papan(klien, d):
    r = await baris_papan(klien, d.h["manajer"], d.p, "Satu Dunia")
    assert isi(r["kartu"]) == KARTU
    assert {k: (v["rolls"], v["qty"]) for k, v in r["sisa"].items()} == {"diperiksa": (2, 100), "di_bawah_kode": (1, 50)}
    assert (r["di_gudang"]["rolls"], r["di_gudang"]["qty"]) == (35, 1750)


async def test_kartu_sama_di_jendela(klien, d):
    j = await baca(klien, d.h["manajer"], f"/stock/figures/{d.p}")
    assert isi(j["kartu"]) == KARTU and j["di_gudang"]["rolls"] == 35


async def test_jumlah_kartu_sama_dengan_daftar_rollnya(klien, d):
    """INV-STOK-01 — tiap roll di satu kartu, dan isi kartunya = isi daftarnya."""
    rolls = await semua_roll(klien, d.h["manajer"], d.p)
    per, panjang = {}, {}
    for r in rolls:
        per[r["keadaan"]] = per.get(r["keadaan"], 0) + 1
        for k, n in r["bagian"].items():
            panjang[k] = panjang.get(k, 0) + n
    dari_roll = {k: v for k, v in KARTU.items() if k != "akan_datang"}
    assert {k: (per[k], panjang[k]) for k in dari_roll} == dari_roll
    assert per["belum_bisa"] == 3 and len(rolls) == 35 + 9
    for k, (banyak, _) in dari_roll.items():
        saring = await semua_roll(klien, d.h["manajer"], d.p, keadaan=k)
        assert len(saring) == banyak and {r["keadaan"] for r in saring} == {k}, k
    assert len(await semua_roll(klien, d.h["manajer"], d.p, keadaan="belum_bisa")) == 3


async def test_untuk_siapa(klien, d):
    per = {}
    for r in await semua_roll(klien, d.h["manajer"], d.p):
        per.setdefault(r["keadaan"], set()).add(r["untuk"])
    assert all("Toko Melati" in x and "SO-S1" in x for x in per["dipesan"] | per["ke_transit"])
    assert len(per["keep"]) == 1 and "Toko Mawar" in (keep := per["keep"].pop()) and "sampai" in keep
    assert per["disisihkan"] == {"Toko Anggrek, belum ada pesanan"}
    assert all(x.startswith("KSC/TRF-pindah, tiba ") for x in per["di_jalan"])
    assert per["tersedia"] == {""}


# ── satu rumus siap dijanjikan ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _siap_semua(klien, d, pid: str, nama: str) -> dict:
    """Siap dijanjikan barang yang sama menurut tiap alamat."""
    h = d.h["manajer"]
    papan, jendela = await baris_papan(klien, h, pid, nama), await baca(klien, h, f"/stock/figures/{pid}")
    sales = await baca(klien, d.h["sales"], f"/stock/figures/{pid}")
    r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": "inventory_balances", "columns": ["product_id", "siap_dijanjikan_barang"],
                                                                     "filter": {"field": "product_id", "op": "eq", "value": pid}})
    assert r.status_code == 200, r.text
    unduhan = {x["siap_dijanjikan_barang"] for x in r.json()["rows"]}
    assert len(unduhan) == 1, unduhan
    return {"papan": papan["siap"]["qty"], "papan_lama": papan["total_atp"], "jendela": jendela["siap"]["qty"], "sales": sales["siap"]["qty"], "unduhan": unduhan.pop()}


async def test_siap_dijanjikan_sama_di_semua_alamat(klien, d):
    """INV-STOK-02 — dulu 2.400, 2.100, 2.400, 2.150, dan 2.550 untuk barang yang sama."""
    assert set((s := await _siap_semua(klien, d, d.p, "Satu Dunia")).values()) == {2550}, s
    j = (await baca(klien, d.h["manajer"], f"/stock/figures/{d.p}"))["siap"]
    assert (j["rolls"], j["tersedia"]["qty"], j["di_jalan"]["qty"], j["akan_datang"]["qty"], j["menunggu"]["qty"], j["hari"]) == (51, 1000, 250, 1300, 0, 14)


async def test_po_tanpa_gudang_tujuan_tetap_dihitung(klien, db, d):
    p = await d.barang("Rayon Tanpa Tujuan")
    await d.roll(p, 2)
    await d.saldo(p)
    await db.purchase_orders.insert_one({"id": uid("po"), "po_number": "KSC/PO-S2", "status": "sent", "entity_id": KSC, "warehouse_id": "",
                                         "expected_delivery_date": hari(5), "items": [{"product_id": p, "quantity": 500, "unit": "yard"}]})
    await db.purchase_orders.insert_one({"id": uid("po"), "po_number": "KSC/PO-S3", "status": "sent", "entity_id": KSC, "warehouse_id": d.woven,
                                         "expected_delivery_date": hari(30), "items": [{"product_id": p, "quantity": 700, "unit": "yard"}]})
    s = await _siap_semua(klien, d, p, "Tanpa Tujuan")
    assert set(s.values()) == {600}, s     # yang 30 hari lagi: terlihat di Akan datang, belum bisa dijanjikan
    r = await baris_papan(klien, d.h["manajer"], p, "Tanpa Tujuan")
    assert isi(r["kartu"])["akan_datang"] == (24, 1200) and r["kartu"]["akan_datang"]["kira"] is True
    # disaring per gudang: yang belum bergudang ditulis sendiri, tidak hilang dan tidak ikut dijanjikan gudang itu
    j = await baca(klien, d.h["gudang"], f"/stock/figures/{p}")
    assert j["siap"]["qty"] == 100 and j["siap"]["tanpa_gudang"]["akan_datang"]["qty"] == 500


async def test_pesanan_menunggu_dikurangi_sekali(klien, d):
    p = await d.barang("Linen Biru Menunggu")
    await d.roll(p, 3, "reserved", reserved_ref={"type": "sales_order", "id": d.so_jalan})
    await d.saldo(p)
    await d.db.purchase_orders.insert_one({"id": uid("po"), "po_number": "KSC/PO-S4", "status": "sent", "entity_id": KSC, "warehouse_id": d.woven,
                                           "expected_delivery_date": hari(5), "items": [{"product_id": p, "quantity": 500, "unit": "yard", "qty_rolls": 10}]})
    await d.pesanan("waiting_stock", d.s1, "Toko Kenanga", has_backorder=True, backorders=[{"id": uid("bo"), "product_id": p, "backorder_qty": 200, "status": "waiting_stock"}])
    s = await _siap_semua(klien, d, p, "Biru Menunggu")
    assert set(s.values()) == {300}, s
    r = await baris_papan(klien, d.h["manajer"], p, "Biru Menunggu")
    assert (r["siap"]["rolls"], r["siap"]["menunggu"]["rolls"]) == (6, 4)


# ── roll yang dipesan untuk dipotong ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_roll_yang_seluruhnya_dipesan_potong_tetap_satu_roll(klien, d):
    p = await d.barang("Ceruty Potong")
    await d.roll(p, 6, "reserved", reserved_ref={"type": "sales_order", "id": d.so_jalan})
    ref = {"type": "sales_order", "id": d.so_jalan}
    await d.roll(p, 1, length_reserved=50, length_reservations=[{"id": uid("lr"), "qty": 50, "status": "reserved", "ref": ref}])
    sebagian, = await d.roll(p, 1, length_reserved=20, length_reservations=[{"id": uid("lr"), "qty": 20, "status": "reserved", "ref": ref}])
    await d.saldo(p)
    r = await baris_papan(klien, d.h["manajer"], p, "Ceruty Potong")
    assert r["di_gudang"]["rolls"] == 8                                                     # dulu 7
    assert isi(r["kartu"])["dipesan"] == (7, 370) and isi(r["kartu"])["tersedia"] == (1, 30)
    x = next(x for x in await semua_roll(klien, d.h["manajer"], p) if x["id"] == sebagian["id"])
    assert (x["keadaan"], x["bagian"], x["sebagian"]) == ("tersedia", {"tersedia": 30, "dipesan": 20}, "20 dari 50 yard dipesan")
    saldo = await d.db.inventory_balances.find_one({"product_id": p}, {"_id": 0, "on_hand_roll_count": 1, "roll_count": 1})
    assert (saldo["on_hand_roll_count"], saldo["roll_count"]) == (8, 1)


# ── yang dilihat tiap orang ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_sales_tidak_menerima_rak_nomor_po_dan_toko_sales_lain(klien, d):
    r = await klien.get("/api/inventory/rolls", headers=d.h["sales"], params={"product_id": d.p, "page": 1, "page_size": 200, "scope": "stok"})
    assert r.status_code == 200 and r.json()["items"]
    for rahasia in ("A03", "rak1", "PO-RAHASIA", "Toko Mawar", "Toko Anggrek", "LOT-", "Gudang Woven", "unit_cost", d.so_keep, d.woven):
        assert rahasia not in r.text, rahasia
    rolls = r.json()["items"]
    milik = [x for x in rolls if x["keadaan"] == "dipesan" and x["untuk"]]
    assert milik and all("Toko Melati" in x["untuk"] for x in milik)                         # pesanannya sendiri
    lain = [x for x in rolls if x["keadaan"] == "dipesan" and not x["untuk"]]
    assert len(lain) == 4 + 2                                                                # Keep dan sisihan sales lain: "Sudah dipesan" saja
    assert {x["warehouse_city"] for x in rolls if x["keadaan"] == "tersedia"} == {"Bandung", "Jakarta"}
    # tanpa halaman (bentuk lama) sama tertutupnya
    r = await klien.get("/api/inventory/rolls", headers=d.h["sales"], params={"product_id": d.p})
    assert r.status_code == 200 and "A03" not in r.text and "PO-RAHASIA" not in r.text and "Toko Mawar" not in r.text
    # kartu roll, letak rak, dan pilihan rak
    assert (await klien.get(f"/api/inventory/rolls/{rolls[0]['id']}/journey-timeline", headers=d.h["sales"])).status_code == 403
    assert (await klien.get("/api/inventory/roll-groups", headers=d.h["sales"], params={"level": "address", "product_id": d.p})).status_code == 403
    r = await klien.get("/api/inventory/roll-filter-options", headers=d.h["sales"], params={"warehouse_id": d.woven})
    assert r.status_code == 200 and not r.json().get("rak")


async def test_gudang_melihat_gudang_lain_jumlahnya_saja(klien, d):
    j = await baca(klien, d.h["gudang"], f"/stock/figures/{d.p}")
    assert isi(j["kartu"])["tersedia"] == (17 + 14, 850 + 700)                              # semua PT yang rollnya di gudangnya
    assert j["gudang_lain"] == {"rolls": 3, "qty": 150}
    assert d.jakarta not in str(j["gudang"])
    rolls = await semua_roll(klien, d.h["gudang"], d.p)
    assert {r["warehouse_name"] for r in rolls if r["keadaan"] != "di_jalan"} == {"Gudang Woven"}


async def test_dua_versi_warna_satu_baris_bagi_sales(klien, d):
    """V1 — sales melihat satu baris yang jumlahnya dua versi, dan rollnya dari keduanya; yang melihat pemasok melihat dua baris."""
    nama, k = f"Ceruty Merah {uid('w')}", uid("kj")
    a, b = [await d.barang(nama, kelompok_jual=k, versi_pemasok=n) for n in (1, 2)]
    await d.roll(a, 3)
    await d.roll(b, 2)
    await d.saldo(a, b)
    j = (await baca(klien, d.h["sales"], "/inventory/status-board", page=1, page_size=20, q=nama))["items"]
    assert [(r["product_id"], r["versi"], isi(r["kartu"])["tersedia"], r["siap"]["qty"]) for r in j] == [(a, 2, (5, 250), 250)]
    jendela = await baca(klien, d.h["sales"], f"/stock/figures/{a}", gabung=b)
    assert isi(jendela["kartu"])["tersedia"] == (5, 250) and len(await semua_roll(klien, d.h["sales"], a, gabung=b)) == 5
    j = (await baca(klien, d.h["manajer"], "/inventory/status-board", page=1, page_size=20, q=nama))["items"]
    assert sorted((r["product_id"], isi(r["kartu"])["tersedia"][0]) for r in j) == sorted([(a, 3), (b, 2)])


async def test_lokasi_rak_menggeser_yang_bukan_tersedia(klien, d):
    """Pohon rak memakai agregat Mongo (diuji di `tests/test_stok1_mongo.py`); di sini pergeserannya: yang di papan bukan Tersedia, di rak juga bukan."""
    from services.location_stock_tree import _bukan_tersedia
    geser = await _bukan_tersedia(d.woven, [KSC])
    jumlah = {k: round(sum(n for *_, isi in geser for g, n in isi if g == k), 2) for k in ("available", "reserved", "qc_hold")}
    papan = await baca(klien, d.h["manajer"], "/inventory/status-board", owner_entity_id=KSC)
    bebas = [r async for r in d.db.inventory_rolls.find({"warehouse_id": d.woven, "owner_entity_id": KSC, "status": "available"}, {"_id": 0})]
    mentah = sum(r["length_remaining"] - float(r.get("length_reserved") or 0) for r in bebas)
    assert mentah + jumlah["available"] == sum(w["available"] for r in papan for e in r["by_entity"] if e["entity_id"] == KSC for w in e["by_warehouse"] if w["warehouse_id"] == d.woven) > 0
    assert sum(jumlah.values()) == 0


async def test_finance_melihat_nilai(klien, d):
    j = await baca(klien, d.h["finance"], f"/stock/figures/{d.p}")
    assert j["nilai"]["di_gudang"] == 35 * 50 * 30000 and j["nilai"]["di_jalan"] == 9 * 50 * 30000 and j["nilai"]["tanpa_harga"] == 0
    rolls = await semua_roll(klien, d.h["finance"], d.p)
    assert rolls and not any(r["tanpa_harga"] for r in rolls)
    await d.db.inventory_rolls.update_one({"id": rolls[0]["id"]}, {"$set": {"unit_cost": None, "base_unit_cost": None}})
    j = await baca(klien, d.h["finance"], f"/stock/figures/{d.p}")
    assert j["nilai"]["tanpa_harga"] == 1 and [r["id"] for r in await semua_roll(klien, d.h["finance"], d.p) if r["tanpa_harga"]] == [rolls[0]["id"]]
    for siapa in ("sales", "gudang", "md"):
        assert not (await baca(klien, d.h[siapa], f"/stock/figures/{d.p}")).get("nilai"), siapa


# ── yang sudah ditutup ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("alamat", ["/stock/buckets", "/stock/holds", "/stock/wip", "/stock/pending-so", "/stock/atp?product_id=x", "/sales/stock-summary?product_id=x",
                                    "/products/x/stock-breakdown"])
async def test_alamat_lama_menyebut_gantinya(klien, d, alamat):
    r = await klien.get(f"/api{alamat}", headers=d.h["manajer"])
    assert r.status_code == 410 and "Stok" in r.json()["detail"], (alamat, r.status_code, r.text)


def test_siap_dijanjikan_hanya_dihitung_di_satu_tempat():
    """INV-STOK-JANJI-01 — rumusnya dipanggil satu fungsi, dan tidak ada yang menyimpan atau membaca angka tersimpannya."""
    import re
    from pathlib import Path
    akar = Path(__file__).resolve().parents[1]
    isi = {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in (akar / d).rglob("*.py")}
    assert {f for f, s in isi.items() if re.search(r"compute_atp\(", s)} == {"services/atp_policy.py", "services/stock_figures.py"}
    tersimpan = re.compile(r"""\.get\(["'](?:atp_qty|on_order_qty|incoming_qty|pending_demand_qty)["']|["'](?:atp_qty|on_order_qty|incoming_qty|pending_demand_qty)["']\s*:""")
    boleh = {"services/papan_stok.py"}          # nama kolom unduhan; isinya dari `BahanStok.siap`
    assert {f for f, s in isi.items() if tersimpan.search(s)} - boleh == set()

