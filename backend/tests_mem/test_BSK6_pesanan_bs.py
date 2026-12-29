"""BSK Task 6 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.6, §8, §14; keputusan perancang R7–R9) —
Pesanan BS: pelanggan terima BS, karung dijual utuh, roll BS tidak bocor ke pesanan reguler.

Alur lewat API: `POST /api/sales-orders` (pola `test_G2B_T5_tim_pesanan.py`), Ganti Roll
`POST /api/sales-orders/{id}/items/{pid}/reallocate`, kandidat `GET …/roll-candidates`, konfirmasi `POST …/confirm`,
ambil `POST /api/outbound/tasks/{id}/scan-pick`; kirim satu muatan = Buat pengiriman dan Berangkat (pola
`test_G1E_sj_muatan.py`). Pesanan reguler lama (U10) = fixture: aturan baru tidak bisa lagi membuatnya.

Hitungan tangan:
  U2  karung 25,5 + 30 kg = 55,5 kg × Rp 4.000/kg = Rp 222.000 (subtotal baris).
  U5  produk X: roll A 50 yd + roll BS 50 yd (lot berbeda).
      Pesanan BS 30 yd (mode jumlah) → roll BS dipesan 30 yd (reservasi panjang, induk tetap `available`); roll A 0.
      Pesanan reguler 80 yd + backorder → kolam tanpa BS = roll A 50 → 50 dipesan utuh, 80 − 50 = 30 backorder; roll
      BS tidak dipesan pesanan reguler (tetap `available`, cadangannya hanya 30 milik Pesanan BS).
  U10 pesanan reguler lama memegang roll BS 40 yd (`committed`) → konfirmasi → ambil 40 → kirim: 1 baris SJ 40 yd.

    python -m pytest backend/tests_mem/test_BSK6_pesanan_bs.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_bsk import harga_pt, jenis_campur, karung, pelanggan_bs, produk, produk_dua_grade, uid

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TEKS_BERUBAH = "{nomor} sudah berubah (dijual, dipindah, atau diproses) — muat ulang."


@pytest.fixture(scope="module")
async def siap(db, kepala_admin):
    campur = await jenis_campur()
    await harga_pt(db, KSC, campur, 4_000.0)                       # Daftar Harga PT: Campur Rp 4.000/kg
    return {"h": {**kepala_admin, "X-Entity-Id": KSC}, "campur": campur, "cus": await pelanggan_bs(db, KSC)}


def _isi(cus: Dict[str, Any], items: List[Dict[str, Any]], **lain: Any) -> Dict[str, Any]:
    return {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "items": items,
            **lain}


def _baris_karung(krg: List[Dict[str, Any]], ambil: Dict[str, float] = None) -> Dict[str, Any]:
    """Baris BS kiloan "Beli per Roll": karung utuh (`take_qty` 0) kecuali `ambil` = {id karung: take_qty}."""
    ambil = ambil or {}
    return {"product_id": krg[0]["product_id"], "quantity": round(sum(k["length_remaining"] for k in krg), 2),
            "unit": "kg", "purchase_mode": "roll",
            "roll_lines": [{"roll_id": k["id"], "take_qty": ambil.get(k["id"], 0)} for k in krg]}


def _baris_roll(pid: str, rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"product_id": pid, "quantity": round(sum(r["length_remaining"] for r in rolls), 2), "unit": "yard",
            "purchase_mode": "roll", "roll_lines": [{"roll_id": r["id"], "take_qty": 0} for r in rolls]}


async def _pesan(klien, h, isi: Dict[str, Any]):
    return await klien.post("/api/sales-orders", headers=h, json=isi)


async def _nomor(db) -> List[Dict[str, Any]]:
    """Potret semua deret nomor dokumen — penolakan tidak boleh memakai nomor (U1)."""
    return sorted(await db.number_sequences.find({}, {"_id": 0, "updated_at": 0}).to_list(None), key=str)


async def _roll(db, rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0}) for r in rolls]


def _galat(r, status: int, kode: str) -> str:
    assert r.status_code == status, r.text
    d = r.json()["detail"]
    assert isinstance(d, dict) and d.get("code") == kode, d
    return d["message"]


def _dipesan(r: Dict[str, Any], oid: str) -> float:
    """Panjang roll `r` yang dipegang pesanan `oid`: roll utuh (`reserved_ref`) + reservasi panjang (WM-02)."""
    utuh = (float(r["length_remaining"]) if (r.get("reserved_ref") or {}).get("id") == oid
            and r.get("status") in ("reserved", "committed") else 0.0)
    return round(utuh + sum(float(x.get("qty") or 0) for x in r.get("length_reservations") or []
                            if (x.get("ref") or {}).get("id") == oid), 2)


async def test_BSK6_U1_belum_terima_bs(klien, db, siap):
    cus = await pelanggan_bs(db, KSC, accept_bs=False)
    krg = await karung(db, KSC)
    nomor, jumlah = await _nomor(db), await db.sales_orders.count_documents({})
    r = await _pesan(klien, siap["h"], _isi(cus, [_baris_karung(krg)], quality_class="bs"))
    assert _galat(r, 409, "PELANGGAN_BELUM_TERIMA_BS") == (
        f"Pelanggan {cus['name']} belum ditandai menerima BS. Tandai di aturan grade pelanggan (Admin Sales) dulu.")
    assert await _nomor(db) == nomor and await db.sales_orders.count_documents({}) == jumlah
    assert [k["status"] for k in await _roll(db, krg)] == ["available", "available"]
    await db.customer_grade_rules.delete_many({"customer_id": cus["id"]})          # tanpa aturan grade sama sekali
    r = await _pesan(klien, siap["h"], _isi(cus, [_baris_karung(krg)], quality_class="bs"))
    _galat(r, 409, "PELANGGAN_BELUM_TERIMA_BS")
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [_baris_karung(krg)], quality_class="BS"))   # hanya "" / "bs"
    _galat(r, 400, "MUTU_PESANAN_TIDAK_DIKENAL")
    assert await _nomor(db) == nomor and await db.sales_orders.count_documents({}) == jumlah


async def test_BSK6_U2_karung_utuh(klien, db, siap):
    krg = await karung(db, KSC)                                      # 25,5 + 30 kg
    baris = _baris_karung(krg, ambil={krg[0]["id"]: 25.5})            # take_qty = sisa karung juga "utuh"
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [baris], quality_class="bs"))
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert so["quality_class"] == "bs" and [it["quality_class"] for it in so["items"]] == ["bs"]
    (it,) = so["items"]
    assert (it["quantity"], it["unit"], it["price"], it["subtotal"]) == (55.5, "kg", 4_000.0, 222_000.0)
    assert (it["reserved_qty"], it["backorder_qty"]) == (55.5, 0.0)
    for k in await _roll(db, krg):
        assert (k["status"], k["reserved_ref"]["id"], k["length_remaining"]) == ("reserved", so["id"],
                                                                                 k["length_initial"])


async def test_BSK6_U3_karung_sebagian(klien, db, siap):
    (krg,) = await karung(db, KSC, berat=(25.5,))
    nomor = await _nomor(db)
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [_baris_karung([krg], ambil={krg["id"]: 10})],
                                            quality_class="bs"))
    assert _galat(r, 422, "KARUNG_DIJUAL_UTUH") == (
        f"Karung {krg['roll_no']} dijual utuh (25,5 kg) — tidak bisa diambil sebagian.")
    assert await _nomor(db) == nomor
    assert (await _roll(db, [krg]))[0]["status"] == "available"
    # Ganti Roll pada Pesanan BS: tambah karung kedua sebagian → 422, tidak ada yang berubah
    k1, k2 = await karung(db, KSC, berat=(20.0, 12.25))
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [_baris_karung([k1])], quality_class="bs"))
    assert r.status_code == 200, r.text
    so_id = r.json()["id"]
    r = await klien.post(f"/api/sales-orders/{so_id}/items/{k1['product_id']}/reallocate", headers=siap["h"],
                         json={"roll_lines": [{"roll_id": k1["id"], "take_qty": 0}, {"roll_id": k2["id"], "take_qty": 5}]})
    assert _galat(r, 422, "KARUNG_DIJUAL_UTUH") == (
        f"Karung {k2['roll_no']} dijual utuh (12,25 kg) — tidak bisa diambil sebagian.")
    n1, n2 = await _roll(db, [k1, k2])
    assert (n1["status"], n1["reserved_ref"]["id"], n2["status"]) == ("reserved", so_id, "available")
    assert not n2.get("length_reservations")


async def test_BSK6_U4_kiloan_di_reguler(klien, db, siap):
    (krg,) = await karung(db, KSC, berat=(15.0,))
    nomor = await _nomor(db)
    for baris in ({"product_id": siap["campur"], "quantity": 15, "unit": "kg"}, _baris_karung([krg])):
        r = await _pesan(klien, siap["h"], _isi(siap["cus"], [baris], allow_backorder=True))   # pelanggan accept_bs
        assert _galat(r, 409, "BS_HANYA_PESANAN_BS") == "BS Kiloan Campur adalah BS kiloan — jual lewat Pesanan BS."
    assert await _nomor(db) == nomor and (await _roll(db, [krg]))[0]["status"] == "available"


async def test_BSK6_U5_alokasi(klien, db, siap):
    x = await produk_dua_grade(db, KSC)                              # roll A 50 yd + roll BS 50 yd
    pid = x["product_id"]
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [{"product_id": pid, "quantity": 30, "unit": "yard"}],
                                            quality_class="bs"))
    assert r.status_code == 200, r.text
    so_bs = r.json()["id"]
    a, bs = await _roll(db, [x["a"], x["bs"]])
    assert (_dipesan(bs, so_bs), _dipesan(a, so_bs)) == (30.0, 0.0)
    assert a["status"] == "available" and not a.get("length_reservations") and not a.get("reserved_ref")
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [{"product_id": pid, "quantity": 80, "unit": "yard"}],
                                            allow_backorder=True))
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert "quality_class" not in so and "quality_class" not in so["items"][0]
    assert (so["items"][0]["reserved_qty"], so["items"][0]["backorder_qty"]) == (50.0, 30.0)
    assert [b["backorder_qty"] for b in so["backorders"]] == [30.0]
    a, bs = await _roll(db, [x["a"], x["bs"]])
    assert (a["status"], _dipesan(a, so["id"])) == ("reserved", 50.0)
    assert (bs["status"], _dipesan(bs, so["id"]), _dipesan(bs, so_bs)) == ("available", 0.0, 30.0)
    # pratinjau lot POS memakai kolam yang sama: roll A sudah dipesan, sisa bebas roll BS (20 yd) bukan stok reguler
    r = await klien.post("/api/sales-orders/preview-lots", headers=siap["h"],
                         json={"items": [{"product_id": pid, "quantity": 20, "unit": "yard"}], "entity_id": KSC,
                               "customer_id": siap["cus"]["id"]})
    assert r.status_code == 200, r.text
    (ln,) = r.json()["lines"]
    assert (ln["total_available"], ln["lots_used"], ln["backorder_qty"]) == (0.0, [], 20.0), ln


async def test_BSK6_U6_ganti_roll_reguler(klien, db, siap):
    h, cus = siap["h"], siap["cus"]                                   # pelanggan accept_bs
    x = await produk_dua_grade(db, KSC)
    pid, a, bs = x["product_id"], x["a"], x["bs"]
    # pilih roll di checkout pesanan reguler: roll BS ditolak walau pelanggan accept_bs (R8)
    r = await _pesan(klien, h, _isi(cus, [_baris_roll(pid, [bs])]))
    assert _galat(r, 409, "GRADE_DITOLAK") == f"Roll {bs['roll_no']}: BS dijual lewat Pesanan BS."
    r = await _pesan(klien, h, _isi(cus, [{"product_id": pid, "quantity": 50, "unit": "yard"}]))   # roll A utuh
    assert r.status_code == 200, r.text
    so_id = r.json()["id"]
    r = await klien.post(f"/api/sales-orders/{so_id}/items/{pid}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": bs["id"], "take_qty": 0}]})
    assert r.status_code == 409 and r.json()["detail"] == f"Roll {bs['roll_no']}: BS dijual lewat Pesanan BS.", r.text
    na, nbs = await _roll(db, [a, bs])
    assert (na["status"], na["reserved_ref"]["id"], nbs["status"]) == ("reserved", so_id, "available")
    r = await klien.get(f"/api/sales-orders/{so_id}/items/{pid}/roll-candidates", headers=h)
    assert r.status_code == 200, r.text
    rows = {row["id"]: row for row in r.json()["items"]}
    assert r.json()["line_is_bs"] is False
    assert rows[bs["id"]]["eligible"] is False and "BS dijual lewat Pesanan BS" in rows[bs["id"]]["reasons"]
    assert rows[a["id"]]["current"] is True and rows[a["id"]]["eligible"] is True
    # Pesanan BS: roll pilihan non-BS ditolak (teks `grade_block_reason`), kandidat menandai roll A tidak layak
    y = await produk_dua_grade(db, KSC)
    r = await _pesan(klien, h, _isi(cus, [_baris_roll(y["product_id"], [y["a"]])], quality_class="bs"))
    assert _galat(r, 409, "GRADE_DITOLAK") == f"Roll {y['a']['roll_no']}: Baris ini pilihan BS — hanya roll BS."
    r = await _pesan(klien, h, _isi(cus, [_baris_roll(y["product_id"], [y["bs"]])], quality_class="bs"))
    assert r.status_code == 200, r.text
    so_bs = r.json()["id"]
    r = await klien.get(f"/api/sales-orders/{so_bs}/items/{y['product_id']}/roll-candidates", headers=h)
    rows = {row["id"]: row for row in r.json()["items"]}
    assert r.json()["line_is_bs"] is True
    assert rows[y["a"]["id"]]["eligible"] is False
    assert "Baris ini pilihan BS — hanya roll BS" in rows[y["a"]["id"]]["reasons"]
    r = await klien.post(f"/api/sales-orders/{so_bs}/items/{y['product_id']}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": y["a"]["id"], "take_qty": 0}]})
    assert r.status_code == 409 and "Baris ini pilihan BS — hanya roll BS" in r.json()["detail"], r.text


async def test_BSK6_U7_harga_kosong(klien, db, siap, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    pid = await produk(db, "BS Kiloan Tanpa Harga", base_unit="kg", grade="BS", bs_kiloan=True)
    krg = await karung(db, KSC, berat=(10.0,), product_id=pid)
    nomor = await _nomor(db)
    r = await _pesan(klien, siap["h"], _isi(siap["cus"], [_baris_karung(krg)], quality_class="bs"))
    e = await db.business_entities.find_one({"id": KSC}, {"_id": 0}) or {}
    pt = e.get("short_name") or e.get("name") or e.get("legal_name") or KSC
    assert _galat(r, 409, "HARGA_BS_KOSONG") == f"Harga BS Kiloan Tanpa Harga belum diisi di Daftar Harga {pt}."
    assert await _nomor(db) == nomor and (await _roll(db, krg))[0]["status"] == "available"
    # GET /api/bs/harga — harga jual per kg dari Daftar Harga PT untuk layar Jual BS (izin `order.create`)
    q = {"customer_id": siap["cus"]["id"], "product_ids": f"{siap['campur']},{pid}"}
    r = await klien.get("/api/bs/harga", headers=siap["h"], params=q)
    assert r.status_code == 200, r.text
    harga = r.json()["harga"]
    c = harga[siap["campur"]]
    assert (c["harga"], c["sumber"], c["satuan"], c["kosong"], c["nama"]) == (4_000.0, "entity", "kg", False,
                                                                                "BS Kiloan Campur")
    assert (harga[pid]["harga"], harga[pid]["kosong"]) == (0.0, True)
    jual = await akun(await peran_tanpa_acuan({"order": ["create"]}), entitas=(KSC,))
    assert (await klien.get("/api/bs/harga", headers=await sesi(jual, entitas=KSC), params=q)).status_code == 200
    kosong = await akun(await peran_manajer_kosong(), entitas=(KSC,))
    assert (await klien.get("/api/bs/harga", headers=await sesi(kosong, entitas=KSC), params=q)).status_code == 403
    r = await klien.get("/api/bs/harga", headers=siap["h"], params={"customer_id": "tidak_ada", "product_ids": pid})
    assert r.status_code == 404, r.text


async def test_BSK6_U8_barang_berubah(klien, db, siap):
    h, cus = siap["h"], siap["cus"]
    k_lain, k_hold, k_klaim, k_ok = await karung(db, KSC, berat=(11.0, 12.0, 13.0, 14.0))
    r = await _pesan(klien, h, _isi(cus, [_baris_karung([k_lain])], quality_class="bs"))   # terjual ke pesanan lain
    assert r.status_code == 200, r.text
    await db.inventory_rolls.update_one({"id": k_hold["id"]}, {"$set": {"status": "hold", "bs_hapus_id": uid("hbs")}})
    await db.inventory_rolls.update_one({"id": k_klaim["id"]}, {"$set": {"status": "quarantine",
                                                                         "bs_po": {"keputusan": "klaim"}}})
    nomor, jumlah = await _nomor(db), await db.sales_orders.count_documents({})
    for k in (k_lain, k_hold, k_klaim):
        r = await _pesan(klien, h, _isi(cus, [_baris_karung([k_ok, k])], quality_class="bs"))
        assert _galat(r, 409, "BARANG_BERUBAH") == TEKS_BERUBAH.format(nomor=k["roll_no"])
    assert await _nomor(db) == nomor and await db.sales_orders.count_documents({}) == jumlah
    (ok,) = await _roll(db, [k_ok])
    assert ok["status"] == "available" and not ok.get("reserved_ref") and not ok.get("length_reservations")
    # roll BS (bukan karung) yang sudah tidak tersedia
    x = await produk_dua_grade(db, KSC)
    await db.inventory_rolls.update_one({"id": x["bs"]["id"]}, {"$set": {"status": "quarantine"}})
    r = await _pesan(klien, h, _isi(cus, [_baris_roll(x["product_id"], [x["bs"]])], quality_class="bs"))
    assert _galat(r, 409, "BARANG_BERUBAH") == TEKS_BERUBAH.format(nomor=x["bs"]["roll_no"])
    assert await _nomor(db) == nomor


async def test_BSK6_U9_roll_pick_sales_mati(klien, db, akun, sesi, siap):
    from services import config_resolver as resolver
    s = await akun("sales", entitas=(KSC,))
    hs = {**(await sesi(s, entitas=KSC)), "X-Entity-Id": KSC}
    cus = await pelanggan_bs(db, KSC, sales_id=s["id"])
    krg = await karung(db, KSC, berat=(18.5,))
    x = await produk_dua_grade(db, KSC)
    await resolver.set_value("allocation.roll_pick_sales", False, scope_type="entity", scope_id=KSC, actor="uji",
                             reason="uji BSK6 U9")
    try:
        r = await _pesan(klien, hs, _isi(cus, [_baris_karung(krg)], quality_class="bs"))
        assert r.status_code == 200, r.text
        assert (await _roll(db, krg))[0]["reserved_ref"]["id"] == r.json()["id"]
        r = await _pesan(klien, hs, _isi(cus, [_baris_roll(x["product_id"], [x["a"]])]))   # pesanan reguler
        assert r.status_code == 400, r.text
        assert "Pemilihan roll saat checkout sedang dinonaktifkan untuk sales" in r.json()["detail"]
    finally:
        await resolver.set_value("allocation.roll_pick_sales", True, scope_type="entity", scope_id=KSC, actor="uji",
                                 reason="uji BSK6 U9 pulih")


async def test_BSK6_U11_isi_kekurangan(klien, db, siap):
    """Isi kekurangan (backorder) sesudah stok datang: FIFO memakai kolam yang sama (reguler tanpa BS, Pesanan BS hanya
    BS, karung tidak pernah otomatis); roll pilihan Admin Sales tunduk aturan Ganti Roll.
    Hitungan: reguler 80 → A 50 + kurang 30; Pesanan BS 70 → BS 50 + kurang 20. Datang A2 30 + BS2 30 →
    Pesanan BS dapat 20 dari BS2 (sisa bebas BS2 10 tidak ke reguler), reguler dapat 30 dari A2."""
    from fastapi import HTTPException
    from pembantu_bsk import roll
    from services import backorder_service as bos
    from services.bs_penjualan import saring_alokasi
    h, cus = siap["h"], siap["cus"]
    x = await produk_dua_grade(db, KSC)
    pid = x["product_id"]
    r = await _pesan(klien, h, _isi(cus, [{"product_id": pid, "quantity": 80, "unit": "yard"}], allow_backorder=True))
    assert r.status_code == 200, r.text
    so_reg = r.json()["id"]
    r = await _pesan(klien, h, _isi(cus, [{"product_id": pid, "quantity": 70, "unit": "yard"}], allow_backorder=True,
                                    quality_class="bs"))
    assert r.status_code == 200, r.text
    so_bs = r.json()["id"]
    a2, bs2 = await roll(db, KSC, "A", 30.0, product_id=pid), await roll(db, KSC, "BS", 30.0, product_id=pid)
    with pytest.raises(HTTPException) as e:
        await bos.fulfill_from_stock(so_reg, pid, 30, "Admin Uji", roll_ids=[bs2["id"]])
    assert e.value.status_code == 409 and e.value.detail == {
        "code": "GRADE_DITOLAK", "message": f"Roll {bs2['roll_no']}: BS dijual lewat Pesanan BS."}
    with pytest.raises(HTTPException) as e:
        await bos.fulfill_from_stock(so_bs, pid, 20, "Admin Uji", roll_ids=[a2["id"]])
    # G5-B: roll A yang baru datang sudah dijanjikan ke pesanan reguler yang lebih dulu kurang, jadi itu alasan yang disebut
    assert e.value.status_code == 409 and e.value.detail["code"] == "ROLL_DIJANJIKAN", e.value.detail
    n_a2, n_bs2 = await _roll(db, [a2, bs2])
    assert (n_a2["status"], n_bs2["status"], n_bs2.get("length_reservations")) == ("available", "available", None)
    assert await bos.fulfill_from_stock(so_bs, pid, 20, "Admin Uji") == 20.0
    # stok bebas selalu masuk ke Pending tertua: begitu Pesanan BS diisi, kekurangan pesanan reguler terisi sendiri dari A2
    assert await bos.fulfill_from_stock(so_reg, pid, 30, "Admin Uji") == 0.0
    n_a2, n_bs2 = await _roll(db, [a2, bs2])
    assert (_dipesan(n_bs2, so_bs), _dipesan(n_a2, so_reg)) == (20.0, 30.0)
    assert (_dipesan(n_bs2, so_reg), _dipesan(n_a2, so_bs)) == (0.0, 0.0)
    (krg,) = await karung(db, KSC, berat=(9.0,))
    assert await saring_alokasi([krg, n_bs2], "BS") == [n_bs2]


async def test_BSK6_U12_jumlah_karung(klien, db, siap):
    """Perbaikan review 1: jumlah baris kiloan = Σ berat karung terpilih (± 0,005 kg), saat buat dan saat Ganti Roll.
    Hitungan: karung K1 25,5 kg. Pesan 10 kg / 100 kg → ditolak (tagihan 40.000 untuk 25,5 kg; backorder 74,5 yang tidak
    pernah terisi). Ganti Roll K1 → K2 20 kg (Σ 20 ≠ 25,5) atau K1 + K3 30 kg (Σ 55,5) → ditolak; K1 → K4 25,5 kg → boleh."""
    h, cus = siap["h"], siap["cus"]
    k1, k2, k3, k4 = await karung(db, KSC, berat=(25.5, 20.0, 30.0, 25.5))
    nomor, jumlah = await _nomor(db), await db.sales_orders.count_documents({})
    teks = "Jumlah BS Kiloan Campur harus sama dengan total berat karung terpilih (25,5 kg)."
    for qty in (10, 100, 25.49):
        r = await _pesan(klien, h, _isi(cus, [{**_baris_karung([k1]), "quantity": qty}], quality_class="bs",
                                        allow_backorder=True))
        assert _galat(r, 422, "JUMLAH_KARUNG_BEDA") == teks
    assert await _nomor(db) == nomor and await db.sales_orders.count_documents({}) == jumlah
    assert (await _roll(db, [k1]))[0]["status"] == "available"
    r = await _pesan(klien, h, _isi(cus, [{**_baris_karung([k1]), "quantity": 25.504}], quality_class="bs"))
    assert r.status_code == 200, r.text                               # dalam toleransi 0,005 kg
    so_id, pid = r.json()["id"], k1["product_id"]
    url = f"/api/sales-orders/{so_id}/items/{pid}/reallocate"
    sebelum = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "items": 1, "backorders": 1, "allocations": 1})
    for lines, baru in (([k2], "20"), ([k1, k3], "55,5")):
        r = await klien.post(url, headers=h, json={"roll_lines": [{"roll_id": k["id"], "take_qty": 0} for k in lines]})
        assert _galat(r, 422, "JUMLAH_KARUNG_BEDA") == (
            f"Total berat karung pengganti ({baru} kg) harus sama dengan baris (25,5 kg) — buat Pesanan BS baru untuk "
            "karung lain.")
    assert await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "items": 1, "backorders": 1,
                                                          "allocations": 1}) == sebelum
    n1, n2, n3 = await _roll(db, [k1, k2, k3])
    assert (n1["status"], n1["reserved_ref"]["id"], n2["status"], n3["status"]) == (
        "reserved", so_id, "available", "available")
    r = await klien.post(url, headers=h, json={"roll_lines": [{"roll_id": k4["id"], "take_qty": 0}]})
    assert r.status_code == 200, r.text
    n1, n4 = await _roll(db, [k1, k4])
    assert (n1["status"], n4["status"], n4["reserved_ref"]["id"]) == ("available", "reserved", so_id)
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    assert (so["items"][0]["reserved_qty"], so["items"][0]["backorder_qty"], so["backorders"]) == (25.5, 0.0, [])


async def test_BSK6_U13_pengganti_retur_bs(klien, db, siap):
    """Perbaikan review 2: baris pengganti retur ber-`required_grade "BS"` di pesanan reguler (dibentuk seperti
    `return_replacement_service`, di sini fixture) tidak terkunci — kandidat, Ganti Roll, dan isi kekurangan memakai roll
    BS; roll A tetap ditolak. Hitungan: baris 60 yd = BS2 20 (dipegang) + kurang 40. Ganti Roll BS2 → BS3 20 → kurang
    40. Isi kekurangan: pilih BS2 20 → kurang 20; FIFO 20 dari BS1 (50) → kurang 0. Roll A 50 tidak tersentuh."""
    from fastapi import HTTPException
    from pembantu_bsk import roll
    from services import backorder_service as bos
    h, cus = siap["h"], siap["cus"]
    x = await produk_dua_grade(db, KSC)                               # A 50, BS1 50
    pid, a, bs1 = x["product_id"], x["a"], x["bs"]
    so_id = uid("so")
    bs2 = await roll(db, KSC, "BS", 20.0, product_id=pid, status="reserved",
                     reserved_ref={"type": "sales_order", "id": so_id})
    bs3 = await roll(db, KSC, "BS", 20.0, product_id=pid)
    await db.sales_orders.insert_one({
        "id": so_id, "number": f"SO-BSK6-{so_id[-6:].upper()}", "entity_id": KSC, "customer_id": cus["id"],
        "customer_name": cus["name"], "customer_city": "Bandung", "status": "reserved", "order_type": "regular",
        "items": [{"product_id": pid, "sku": f"SKU-{pid}", "product_name": "Kain X BSK", "quantity": 60.0,
                   "unit": "yard", "base_quantity": 60.0, "base_unit": "yard", "price": 30_000.0,
                   "subtotal": 1_800_000.0, "required_grade": "BS", "reserved_qty": 20.0, "backorder_qty": 40.0}],
        "allocations": [{"id": uid("alloc"), "product_id": pid, "warehouse_id": bs2["warehouse_id"],
                         "owner_entity_id": KSC, "quantity": 20.0, "lot": bs2["lot"], "lots": [bs2["lot"]],
                         "rolls": [{"roll_id": bs2["id"], "roll_no": bs2["roll_no"], "lot": bs2["lot"], "length": 20.0}],
                         "status": "allocated"}],
        "backorders": [{"id": uid("bo"), "product_id": pid, "entity_id": KSC, "customer_city": "Bandung",
                        "requested_qty": 60.0, "reserved_qty": 20.0, "backorder_qty": 40.0, "status": "waiting_stock",
                        "created_at": now_iso(), "updated_at": now_iso()}],
        "has_backorder": True, "total_amount": 1_800_000.0, "grand_total": 1_800_000.0, "ppn_amount": 0.0,
        "payment_term_code": "NET30", "created_at": now_iso(), "updated_at": now_iso()})
    r = await klien.get(f"/api/sales-orders/{so_id}/items/{pid}/roll-candidates", headers=h)
    assert r.status_code == 200, r.text
    rows = {row["id"]: row for row in r.json()["items"]}
    assert r.json()["line_is_bs"] is True
    assert (rows[bs1["id"]]["eligible"], rows[bs3["id"]]["eligible"], rows[bs2["id"]]["current"]) == (True, True, True)
    assert rows[a["id"]]["eligible"] is False
    r = await klien.post(f"/api/sales-orders/{so_id}/items/{pid}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": bs3["id"], "take_qty": 0}]})
    assert r.status_code == 200, r.text
    n2, n3 = await _roll(db, [bs2, bs3])
    assert (n2["status"], n3["status"], n3["reserved_ref"]["id"]) == ("available", "reserved", so_id)
    with pytest.raises(HTTPException) as e:
        await bos.fulfill_from_stock(so_id, pid, 20, "Admin Uji", roll_ids=[a["id"]])
    assert e.value.status_code == 409 and e.value.detail == {
        "code": "GRADE_DITOLAK", "message": f"Roll {a['roll_no']}: Baris ini pilihan BS — hanya roll BS."}
    assert await bos.fulfill_from_stock(so_id, pid, 20, "Admin Uji", roll_ids=[bs2["id"]]) == 20.0
    assert await bos.fulfill_from_stock(so_id, pid, 20, "Admin Uji") == 20.0     # FIFO: hanya roll BS
    na, n1, n2, n3 = await _roll(db, [a, bs1, bs2, bs3])
    assert (_dipesan(na, so_id), _dipesan(n1, so_id), _dipesan(n2, so_id), _dipesan(n3, so_id)) == (
        0.0, 20.0, 20.0, 20.0)
    assert na["status"] == "available" and not na.get("length_reservations")
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    assert (so["items"][0]["reserved_qty"], so["items"][0]["backorder_qty"]) == (60.0, 0.0)


async def test_BSK6_U10_pesanan_lama(klien, db, siap):
    """Pesanan reguler lama (sebelum aturan ini, fixture) yang sudah memegang roll BS: aturan baru hanya pada alokasi
    baru — kandidat & Ganti Roll mempertahankan roll itu, konfirmasi, ambil, dan kirim berjalan seperti biasa."""
    h, cus = siap["h"], siap["cus"]
    x = await produk_dua_grade(db, KSC, panjang=40.0)
    pid, bs = x["product_id"], x["bs"]
    so_id = uid("so")
    await db.inventory_rolls.update_one({"id": bs["id"]}, {"$set": {
        "status": "committed", "reserved_ref": {"type": "sales_order", "id": so_id}}})
    await db.sales_orders.insert_one({
        "id": so_id, "number": f"SO-BSK6-{so_id[-6:].upper()}", "entity_id": KSC, "customer_id": cus["id"],
        "customer_name": cus["name"], "status": "approved", "order_type": "regular",
        "items": [{"product_id": pid, "sku": f"SKU-{pid}", "product_name": "Kain X BSK", "quantity": 40.0,
                   "unit": "yard", "base_quantity": 40.0, "base_unit": "yard", "price": 30_000.0,
                   "subtotal": 1_200_000.0, "reserved_qty": 40.0, "backorder_qty": 0.0}],
        "allocations": [{"id": uid("alloc"), "product_id": pid, "warehouse_id": bs["warehouse_id"],
                         "owner_entity_id": KSC, "quantity": 40.0, "lot": bs["lot"], "lots": [bs["lot"]],
                         "rolls": [{"roll_id": bs["id"], "roll_no": bs["roll_no"], "lot": bs["lot"], "length": 40.0}],
                         "status": "allocated"}],
        "backorders": [], "total_amount": 1_200_000.0, "grand_total": 1_200_000.0, "ppn_amount": 0.0,
        "payment_term_code": "NET30", "payment_status": "pending", "payments": [], "paid_total": 0.0,
        "verification": {"status": "verified"}, "admin_verified": True, "approval_required": False,
        "pending_approvals": [], "fulfillment_method": "kirim", "shipping_address": cus["addresses"][0],
        "qc_request": {"mode": "none", "status": "not_required"}, "created_at": now_iso(), "updated_at": now_iso()})
    r = await klien.get(f"/api/sales-orders/{so_id}/items/{pid}/roll-candidates", headers=h)
    row = next(row for row in r.json()["items"] if row["id"] == bs["id"])
    assert (row["current"], row["eligible"]) == (True, True)
    r = await klien.post(f"/api/sales-orders/{so_id}/items/{pid}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": bs["id"], "take_qty": 0}]})    # roll yang dipegang tetap
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/sales-orders/{so_id}/review-release", headers=h, json={})
    assert r.status_code == 200, r.text
    assert r.json()["order"]["status"] == "confirmed"
    t = await db.wms_tasks.find_one({"order_id": so_id, "flow_type": "outbound"}, {"_id": 0})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=h, params={"roll_id": bs["roll_no"]})
    assert r.status_code == 200, r.text
    from tests_mem.pembantu_kirim import kirim_muatan
    r = await kirim_muatan(klien, {"h_log": h, "wid": bs["warehouse_id"]}, so_id, izin=True)
    assert r.status_code == 200, r.text
    muatan = r.json()
    assert (muatan["lines"], muatan["qty"]) == (1, 40.0)
    (nbs,) = await _roll(db, [bs])
    assert nbs["status"] in ("in_transit_sales", "delivered") and nbs["grade"] == "BS"
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    assert "quality_class" not in so and so["status"] in ("shipped", "partially_shipped", "delivered", "done")
