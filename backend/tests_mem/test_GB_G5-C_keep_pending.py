"""G5-C / S14 — Keep = barangnya ada dan ditahan; Pending = barangnya belum ada; "belum diverifikasi Admin Sales" = status
pesanan tersendiri. Per barang (siapa menahan, berapa, sejak, sampai / menunggu kedatangan mana) dan per pesanan.

Hitungan tangan kain merah (PT ent_ksc, yard):
  Keep    K1 50 (dua roll 20 + 30) · K2 30 (panjang di roll 100) · A1 10 (menunggu bayar)   = 90 untuk 3 pesanan
          pesanan yang sudah jalan C1 40 → angka terpisah, bukan Keep
  Pending K2 20 · W1 100                                                                    = 120 untuk 2 pesanan
  PO-MERAH 70 datang 2027-01-05: antrean menurut umur pesanan → K2 20, W1 50; W1 50 lagi belum ada jadwal.

    python -m pytest "backend/tests_mem/test_GB_G5-C_keep_pending.py" -n 0 -q
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MERAH, BIRU, HIJAU = "prd_g5c_merah", "prd_g5c_biru", "prd_g5c_hijau"


def _lalu(hari: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat()


def _nanti(hari: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=hari)).isoformat()


T_K1, T_K1B, T_K2 = _lalu(2.5), _lalu(2), _lalu(1)
SAMPAI_K1, SAMPAI_K2, BAYAR_A1 = _nanti(0.5), _nanti(2), _nanti(1.5)


def _so(sid, sales, *, umur=3.0, status="reserved", **lain):
    return {"id": sid, "number": sid.upper(), "entity_id": KSC, "customer_id": f"cus_{sid}", "customer_name": f"Toko {sid}",
            "status": status, "sales_id": sales["id"], "created_by": sales["id"], "sales_name": sales["name"],
            "created_at": _lalu(umur), "grand_total": 1_000_000, "has_backorder": False, "backorders": [], "items": [], **lain}


def _item(pid, qty, *, ada=0.0, kurang=0.0):
    return {"product_id": pid, "product_name": {MERAH: "Kain Merah", BIRU: "Kain Biru", HIJAU: "Kain Hijau"}[pid], "sku": pid.upper(),
            "quantity": qty, "base_quantity": qty, "base_unit": "yard", "reserved_qty": ada, "backorder_qty": kurang}


def _kurang(sid, pid, qty):
    return {"id": f"bo_{sid}_{pid}", "product_id": pid, "entity_id": KSC, "backorder_qty": qty, "reserved_qty": 0,
            "status": "waiting_stock"}


async def _roll(db, rid, pid, panjang, order="", *, status="available", sejak="", bagian=None):
    ref = {"type": "sales_order", "id": order}
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid.upper(), "product_id": pid, "warehouse_id": "wh_g5c", "owner_entity_id": KSC,
        "status": status, "lot": "L1", "grade": "A", "unit": "yard", "length_initial": panjang, "length_remaining": panjang,
        "length_reserved": sum(b["qty"] for b in bagian or []), "length_reservations": bagian or [],
        **({"reserved_ref": ref} if order and not bagian else {}), "created_at": _lalu(40),
        **({"status_history": [{"status": "reserved", "timestamp": _lalu(30), "action": "reserve", "ref_id": "so_lama"},
                               {"status": "reserved", "timestamp": sejak, "action": "reserve", "ref_id": order}]}
           if sejak and not bagian else {})})


@pytest.fixture(scope="module")
async def dunia(db, aplikasi, akun):
    ani, budi = await akun("sales"), await akun("sales")
    for pid, nama, warna in ((MERAH, "Kain Merah", "Merah"), (BIRU, "Kain Biru", "Biru")):
        await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": nama, "color": warna, "base_unit": "yard",
                                      "status": "active", "price": 10_000, "created_at": now_iso()})
    await db.warehouses.insert_one({"id": "wh_g5c", "code": "G5C", "name": "Gudang G5C", "active": True,
                                    "roles": ["storage"], "entity_ids": [KSC], "sharing_mode": "shared"})
    await db.customers.insert_many([
        {"id": f"cus_so_g5c_{k}", "name": f"Toko so_g5c_{k}", "entity_id": KSC, "assigned_sales_id": ani["id"]}
        for k in ("k1", "k2", "w1", "c1", "a1", "l1", "s1")])
    lolos = {"verification": {"status": "verified"}}
    await db.sales_orders.insert_many([
        _so("so_g5c_k1", ani, items=[_item(MERAH, 50, ada=50)], reservation_expires_at=SAMPAI_K1),
        _so("so_g5c_k2", ani, umur=2.5, items=[_item(MERAH, 50, ada=30, kurang=20)], has_backorder=True,
            backorders=[_kurang("k2", MERAH, 20)], reservation_expires_at=SAMPAI_K2),
        _so("so_g5c_w1", budi, umur=2, status="waiting_stock", items=[_item(MERAH, 100, kurang=100)], has_backorder=True,
            backorders=[_kurang("w1", MERAH, 100)], reservation_expires_at=_nanti(1)),
        _so("so_g5c_c1", ani, status="confirmed", items=[_item(MERAH, 40, ada=40)], **lolos),
        _so("so_g5c_a1", budi, status="approved", items=[_item(MERAH, 10, ada=10)], pay_hold={"due_at": BAYAR_A1},
            reservation_expires_at=_lalu(1), **lolos),
        # pesanan lama: tanpa batas waktu dan tanpa daftar roll; jumlahnya hanya ada di pembagian stoknya
        _so("so_g5c_l1", ani, umur=30, items=[_item(BIRU, 25, ada=25)],
            allocations=[{"id": "al1", "product_id": BIRU, "quantity": 25, "warehouse_id": "wh_g5c"}]),
        _so("so_g5c_s1", ani, order_type="sample", items=[_item(BIRU, 1)]),
    ])
    await _roll(db, "rl_g5c_1", MERAH, 20, "so_g5c_k1", status="reserved", sejak=T_K1)
    await _roll(db, "rl_g5c_2", MERAH, 30, "so_g5c_k1", status="reserved", sejak=T_K1B)
    await _roll(db, "rl_g5c_3", MERAH, 100, bagian=[
        {"id": "rsv1", "ref": {"type": "sales_order", "id": "so_g5c_k2"}, "qty": 30, "status": "reserved", "created_at": T_K2}])
    await _roll(db, "rl_g5c_4", MERAH, 40, "so_g5c_c1", status="committed", sejak=_lalu(3))
    await _roll(db, "rl_g5c_5", MERAH, 10, "so_g5c_a1", status="committed", sejak=_lalu(3))
    await db.purchase_orders.insert_one({
        "id": "po_g5c", "po_number": "PO-MERAH", "entity_id": KSC, "status": "pending", "warehouse_id": "wh_g5c",
        "expected_delivery_date": "2027-01-05", "created_at": now_iso(),
        "items": [{"product_id": MERAH, "quantity": 70, "received_qty": 0, "unit": "yard"}]})
    return {"ani": ani, "budi": budi}


async def _ambil(klien, kepala, **q):
    r = await klien.get("/api/sales/keep-pending", headers=kepala, params={"entity_id": KSC, **q})
    assert r.status_code == 200, r.text
    return r.json()


def _mirip(a, b, detik=2):
    return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).total_seconds()) < detik


async def test_keep_per_barang(klien, kepala_admin, dunia):
    d = await _ambil(klien, kepala_admin)
    b = next(x for x in d["keep_products"] if x["product_id"] == MERAH)
    assert (b["qty"], b["so_count"], b["qty_jalan"], b["unit"], b["color"]) == (90, 3, 40, "yard", "Merah")
    per = {o["order_id"]: o for o in b["orders"]}
    assert {k: v["qty"] for k, v in per.items()} == {"so_g5c_k1": 50, "so_g5c_k2": 30, "so_g5c_a1": 10}
    # sejak = saat pertama ditahan untuk pesanan INI (bukan untuk pesanan lama di roll yang sama)
    assert _mirip(per["so_g5c_k1"]["sejak"], T_K1) and _mirip(per["so_g5c_k2"]["sejak"], T_K2)
    # sampai = batas pesan, atau batas bayar bila pesanannya disetujui dan menunggu bayar
    assert (per["so_g5c_k1"]["sampai"], per["so_g5c_k1"]["jenis_batas"]) == (SAMPAI_K1, "pesan")
    assert (per["so_g5c_a1"]["sampai"], per["so_g5c_a1"]["jenis_batas"]) == (BAYAR_A1, "bayar")
    assert per["so_g5c_k1"]["segera_habis"] and not per["so_g5c_k2"]["segera_habis"]
    assert [o["order_id"] for o in b["orders"]][0] == "so_g5c_k1"      # yang paling dekat habis di atas


async def test_data_lama_tetap_terbaca(klien, kepala_admin, dunia):
    d = await _ambil(klien, kepala_admin)
    b = next(x for x in d["keep_products"] if x["product_id"] == BIRU)
    assert b["qty"] == 25 and b["orders"][0]["sampai"] == "" and b["orders"][0]["jenis_batas"] == ""
    assert b["orders"][0]["sejak"][:10] == _lalu(30)[:10]


async def test_pending_per_barang_menyebut_kedatangan(klien, kepala_admin, dunia):
    d = await _ambil(klien, kepala_admin)
    p = next(x for x in d["pending"] if x["product_id"] == MERAH)
    assert (p["short_qty"], p["so_count"]) == (120, 2)
    per = {o["order_id"]: o for o in p["orders"]}
    datang = {k: [(a["number"], a["eta"], a["qty"]) for a in v["kedatangan"]] for k, v in per.items()}
    # G5-B putaran 6: 70 yard yang bebas di gudang sudah menjadi hak yang menunggu, tertua dulu; sisanya dari PO
    assert datang == {"so_g5c_k2": [("", "", 20)], "so_g5c_w1": [("", "", 50), ("PO-MERAH", "2027-01-05", 50)]}
    assert {k: v["belum_ada_pasokan"] for k, v in per.items()} == {"so_g5c_k2": 0, "so_g5c_w1": 0}
    assert {k: v["terikat"] for k, v in per.items()} == {"so_g5c_k2": 20, "so_g5c_w1": 50}


def _bagian(x):
    return tuple(x[k] for k in ("short_qty", "terikat", "perkiraan", "ditahan_lot", "belum_ada_pasokan"))


async def test_terikat_beda_dari_belum_ada_pasokan(klien, kepala_admin, db, dunia):
    """Kedatangan yang sudah diikat ke pesanan (`backorders[].kedatangan`, G5-B) terbaca sendiri, dan jumlah per barang utuh.

    Hitungan tangan kain hijau (PO-HIJAU 70 yard): T1 paling tua 40 tanpa ikatan · T2 60, 50 di antaranya terikat ·
    T3 15, 10 di antaranya ada di lot lain dan menunggu persetujuan toko.
      T2 memegang 50 (tidak direbut T1) → sisa 20 menjadi perkiraan T1.
      T1 0 terikat + 20 perkiraan + 20 belum ada · T2 50 + 10 belum ada · T3 10 lot + 5 belum ada
      jumlah 115 = 50 terikat + 20 perkiraan + 10 lot lain + 35 belum ada pasokannya."""
    ani, budi = dunia["ani"], dunia["budi"]
    ikat = {"source": "po", "doc_id": "po_g5c_hijau", "label": "PO", "number": "PO-HIJAU", "eta": "2027-02-01", "qty": 50, "at": _lalu(1)}
    await db.products.insert_one({"id": HIJAU, "sku": HIJAU.upper(), "name": "Kain Hijau", "color": "Hijau", "base_unit": "yard",
                                  "status": "active", "price": 10_000, "created_at": now_iso()})
    await db.purchase_orders.insert_one({
        "id": "po_g5c_hijau", "po_number": "PO-HIJAU", "entity_id": KSC, "status": "pending", "warehouse_id": "wh_g5c",
        "expected_delivery_date": "2027-02-01", "created_at": now_iso(),
        "items": [{"product_id": HIJAU, "quantity": 70, "received_qty": 0, "unit": "yard"}]})
    await db.sales_orders.insert_many([
        _so("so_g5c_t1", ani, umur=5, status="waiting_stock", items=[_item(HIJAU, 40, kurang=40)], has_backorder=True,
            backorders=[_kurang("t1", HIJAU, 40)]),
        _so("so_g5c_t2", budi, umur=1, status="waiting_stock", items=[_item(HIJAU, 60, kurang=60)], has_backorder=True,
            backorders=[{**_kurang("t2", HIJAU, 60), "kedatangan": [ikat]}]),
        _so("so_g5c_t3", ani, umur=0.5, status="waiting_stock", items=[_item(HIJAU, 15, kurang=15)], has_backorder=True,
            backorders=[{**_kurang("t3", HIJAU, 15), "lot_hold": {"qty": 10, "lots": ["L9"], "at": now_iso()}}])])
    try:
        d = await _ambil(klien, kepala_admin)
        p = next(x for x in d["pending"] if x["product_id"] == HIJAU)
        per = {o["order_id"]: o for o in p["orders"]}
        assert {k: _bagian(v) for k, v in per.items()} == {
            "so_g5c_t1": (40, 0, 20, 0, 20), "so_g5c_t2": (60, 50, 0, 0, 10), "so_g5c_t3": (15, 0, 0, 10, 5)}
        assert _bagian(p) == (115, 50, 20, 10, 35) and sum(_bagian(p)[1:]) == p["short_qty"]
        assert [(k["number"], k["eta"], k["qty"], k["terikat"]) for k in per["so_g5c_t2"]["kedatangan"]] == [("PO-HIJAU", "2027-02-01", 50, 50)]
        assert [(k["qty"], k["terikat"]) for k in per["so_g5c_t1"]["kedatangan"]] == [(20, 0)]
        # per pesanan: angka yang sama, dan sama pula dengan rincian pesanannya
        t2 = next(k for k in d["pending_orders"] if k["order_id"] == "so_g5c_t2")
        assert [(b["kurang"], b["terikat"], b["belum_ada_pasokan"]) for b in t2["barang"]] == [(60, 50, 10)] and t2["eta"] == "2027-02-01" and t2["lengkap"] == ""
        t1 = next(k for k in d["pending_orders"] if k["order_id"] == "so_g5c_t1")
        assert t1["lengkap"] == "", "20 yard-nya belum ada pasokannya, jadi tanggal lengkapnya tidak ditulis"
        r = (await klien.get("/api/sales-orders/so_g5c_t2", headers=kepala_admin)).json()["pasokan"][0]
        assert (r["kurang"], r["dari_kedatangan"], r["belum_ada_pasokan"]) == (60, 50, 10)
        # kedatangannya batal → ikatannya tidak lagi disebut, jumlah yang ditunggu tetap
        await db.purchase_orders.update_one({"id": "po_g5c_hijau"}, {"$set": {"status": "cancelled"}})
        p = next(x for x in (await _ambil(klien, kepala_admin))["pending"] if x["product_id"] == HIJAU)
        assert _bagian(p) == (115, 0, 0, 10, 105) and p["eta"] == ""
    finally:
        await db.sales_orders.delete_many({"id": {"$in": ["so_g5c_t1", "so_g5c_t2", "so_g5c_t3"]}})
        await db.purchase_orders.delete_one({"id": "po_g5c_hijau"})


async def test_tiap_pesanan_satu_keadaan(klien, kepala_admin, dunia):
    d = await _ambil(klien, kepala_admin)
    keep, pending = [k["order_id"] for k in d["keep"]], [k["order_id"] for k in d["pending_orders"]]
    assert set(keep) == {"so_g5c_k1", "so_g5c_a1", "so_g5c_l1"} and set(pending) == {"so_g5c_k2", "so_g5c_w1"}
    k2 = next(k for k in d["pending_orders"] if k["order_id"] == "so_g5c_k2")
    assert [(b["product_id"], b["ditahan"], b["kurang"]) for b in k2["barang"]] == [(MERAH, 30, 20)]
    c = d["counts"]
    assert (c["keep"], c["pending_orders"], c["both"], c["unique_orders"]) == (3, 2, 0, 5)
    # Tombol mengikuti keadaan: diajukan hanya selama belum diajukan, dilepas ke gudang juga saat menunggu bayar, dan
    # yang tidak menahan barang apa pun tidak ditawari "Lepas" atau "Perpanjang".
    bisa = {k["order_id"]: k["bisa"] for k in d["keep"] + d["pending_orders"]}
    assert bisa["so_g5c_k1"]["ajukan"] and bisa["so_g5c_k1"]["lepas_gudang"] and bisa["so_g5c_k1"]["lepas"]
    assert not bisa["so_g5c_a1"]["ajukan"] and bisa["so_g5c_a1"]["lepas_gudang"]
    assert not bisa["so_g5c_w1"]["lepas"] and not bisa["so_g5c_w1"]["perpanjang"] and bisa["so_g5c_w1"]["ajukan"]


async def test_belum_diverifikasi_status_tersendiri(klien, kepala_admin, dunia):
    d = await _ambil(klien, kepala_admin)
    belum = {k["order_id"] for k in d["belum_verifikasi"]}
    assert belum == {"so_g5c_k1", "so_g5c_k2", "so_g5c_w1", "so_g5c_l1"}      # contoh & yang sudah diperiksa tidak
    assert d["counts"]["belum_verifikasi"] == 4
    assert d["batas"] == {"hari_tahan": 3, "hari_tunggu": 7, "hari_umur": 0, "jam_ingat": 24}


async def test_sales_hanya_melihat_miliknya(klien, sesi, dunia):
    d = await _ambil(klien, await sesi(dunia["budi"]))
    assert {k["order_id"] for k in d["keep"]} == {"so_g5c_a1"}
    assert {k["order_id"] for k in d["pending_orders"]} == {"so_g5c_w1"}
    p = next(x for x in d["pending"] if x["product_id"] == MERAH)
    # antrean tetap dihitung dari semua pesanan: 20 yard pertama milik pesanan sales lain
    assert p["orders"][0]["kedatangan"][0]["qty"] == 50


async def test_perpanjang(klien, sesi, db, dunia):
    ani = await sesi(dunia["ani"])
    r = await klien.post("/api/sales-orders/so_g5c_k1/extend-reservation", headers=ani, json={"batas_lama": SAMPAI_K1})
    assert r.status_code == 200, r.text
    baru = r.json()["sampai"]
    assert _mirip(baru, _nanti(3), 30)
    so = await db.sales_orders.find_one({"id": "so_g5c_k1"})
    assert so["reservation_expires_at"] == baru and so["status"] == "reserved"
    assert so["status_history"][-1]["stage"] == "batas_diperpanjang" and so["status_history"][-1]["user"] == dunia["ani"]["name"]
    # orang kedua masih melihat batas lama: tidak digeser dua kali
    r = await klien.post("/api/sales-orders/so_g5c_k1/extend-reservation", headers=ani, json={"batas_lama": SAMPAI_K1})
    assert r.status_code == 409 and "sudah" in str(r.json()["detail"]).lower()
    assert (await db.sales_orders.find_one({"id": "so_g5c_k1"}))["reservation_expires_at"] == baru


async def test_perpanjang_ditolak(klien, sesi, kepala_admin, db, dunia):
    budi = await sesi(dunia["budi"])
    async def coba(sid, kepala=budi):
        return (await klien.post(f"/api/sales-orders/{sid}/extend-reservation", headers=kepala, json={})).status_code
    assert await coba("so_g5c_k2") == 403                    # milik sales lain
    assert await coba("so_g5c_w1") == 409                    # tidak ada barang yang ditahan
    assert await coba("so_g5c_a1") == 409                    # batasnya batas bayar, bukan batas pesan
    assert await coba("so_tidak_ada") == 404


async def test_batas_umur_menahan_perpanjangan(klien, sesi, kepala_admin, db, dunia, monkeypatch):
    """`sales.keep_max_age_days` = 4: pesanan umur 2,5 hari hanya bisa diperpanjang sampai hari ke-4; umur 30 hari tidak bisa
    lagi oleh sales. Pemegang izin verifikasi boleh lewat."""
    from services import nilai_pengaturan as np
    asli = np.nilai

    async def nilai(kunci, *a, **k):
        return 4 if kunci == "sales.keep_max_age_days" else await asli(kunci, *a, **k)
    monkeypatch.setattr(np, "nilai", nilai)
    ani = await sesi(dunia["ani"])
    await db.sales_orders.update_one({"id": "so_g5c_l1"}, {"$set": {"reservation_expires_at": _nanti(0.1)}})
    r = await klien.post("/api/sales-orders/so_g5c_l1/extend-reservation", headers=ani, json={})
    assert r.status_code == 409 and "4 hari" in r.json()["detail"]
    r = await klien.post("/api/sales-orders/so_g5c_l1/extend-reservation", headers=kepala_admin, json={})
    assert r.status_code == 200
    await db.sales_orders.update_one({"id": "so_g5c_k2"}, {"$set": {"reservation_expires_at": _nanti(0.1)}})
    r = await klien.post("/api/sales-orders/so_g5c_k2/extend-reservation", headers=ani, json={})
    so = await db.sales_orders.find_one({"id": "so_g5c_k2"})
    batas = (datetime.fromisoformat(so["created_at"]) + timedelta(days=4)).isoformat()
    assert r.status_code == 200 and _mirip(r.json()["sampai"], batas, 5)


async def test_ajukan_menunggu_lepas_yang_sedang_berjalan(klien, sesi, db, dunia):
    """Orang lain sedang melepas barangnya → pengajuan ditolak dan kuncinya tidak dicabut; sesudah kuncinya lepas, pengajuan
    pertama berhasil, yang kedua ditolak tanpa menimpa daftar persetujuannya."""
    ani = await sesi(dunia["ani"])
    await db.sales_orders.insert_one({**_so("so_g5c_kunci", dunia["ani"]), "items": [_item(MERAH, 1, ada=1)],
                                      "saga_lock": {"action": "release_reservation", "by": "Rina", "started_at": now_iso(), "token": "lk_uji"}})
    jalan = "/api/sales-orders/so_g5c_kunci/submit-for-approval"
    r = await klien.post(jalan, headers=ani, json={})
    so = await db.sales_orders.find_one({"id": "so_g5c_kunci"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_IN_PROGRESS"
    assert so["status"] == "reserved" and so["saga_lock"]["token"] == "lk_uji" and not so.get("pending_approvals")
    await db.sales_orders.update_one({"id": "so_g5c_kunci"}, {"$unset": {"saga_lock": ""}})
    r = await klien.post(jalan, headers=ani, json={})
    assert r.status_code == 200 and "saga_lock" not in r.json()
    so = await db.sales_orders.find_one({"id": "so_g5c_kunci"})
    r = await klien.post(jalan, headers=ani, json={})
    lagi = await db.sales_orders.find_one({"id": "so_g5c_kunci"})
    assert r.status_code == 409 and "saga_lock" not in lagi
    assert lagi.get("pending_approvals") == so.get("pending_approvals") and lagi["status"] == so["status"]
    await db.sales_orders.delete_one({"id": "so_g5c_kunci"})


async def test_pending_terisi_memberi_tahu_sales_pesanan(db, dunia):
    """Pemberitahuan sampai ke sales PESANAN; dulu hanya ke pemegang toko (di sini Ani, padahal pesanannya milik Budi)."""
    from services.alert_ops_service import notify_backorder_ready
    so = await db.sales_orders.find_one({"id": "so_g5c_w1"}, {"_id": 0})
    assert await notify_backorder_ready(so, MERAH, kind="fulfilled", qty=70) >= 2
    pesan = await db.notifications.find({"type": "backorder_ready", "recipient_user": {"$in": [dunia["budi"]["id"], dunia["ani"]["id"]]}},
                                        {"_id": 0}).to_list(10)
    assert {p["recipient_user"] for p in pesan} == {dunia["budi"]["id"], dunia["ani"]["id"]}
    teks = " ".join(p["title"] + p["body"] for p in pesan).lower()
    assert "pending" in teks and "70 yard" in teks and "masih menunggu 100" in teks
    assert not any(k in teks for k in ("backorder", "ter-reservasi", "pendingan", "order "))
    # pengisian kedua di hari yang sama (sisanya berubah) tetap diberitahukan; yang persis sama tidak diulang
    assert await notify_backorder_ready(so, MERAH, kind="fulfilled", qty=70) == 0
    so["backorders"][0]["backorder_qty"] = 30
    assert await notify_backorder_ready(so, MERAH, kind="fulfilled", qty=70) >= 2


async def test_satu_kosakata():
    from doc_status_registry import KEADAAN_BARANG, JENIS, kamus_layar
    from services.penjualan_saya_service import KELOMPOK_STATUS
    from services.so_status import SUBSTATUS_LABELS
    assert KEADAAN_BARANG == {"keep": "Keep", "pending": "Pending", "belum_verifikasi": "Belum diverifikasi Admin Sales"}
    assert kamus_layar()["ranah"]["keadaan_barang"] == KEADAAN_BARANG
    assert JENIS["sales_order"]["status"]["waiting_stock"][0].startswith("Pending")
    assert SUBSTATUS_LABELS["menunggu_stok"].startswith("Pending") and "Pending" in SUBSTATUS_LABELS["sebagian_menunggu_stok"]
    assert SUBSTATUS_LABELS["menunggu_validasi"] == "Belum diverifikasi Admin Sales"
    assert (KELOMPOK_STATUS["keep"][0], KELOMPOK_STATUS["pending_stok"][0], KELOMPOK_STATUS["belum_verifikasi"][0]) == (
        "Keep", "Pending", "Belum diverifikasi Admin Sales")


async def test_unduhan_berisi_pesanan_yang_sama_dengan_layar(klien, sesi, kepala_admin, dunia):
    for kepala in ({**kepala_admin, "X-Entity-Id": KSC}, await sesi(dunia["ani"])):
        d = await _ambil(klien, kepala)
        harap = {"keep": {r["number"] for r in d["keep"]}, "pending": {r["number"] for r in d["pending_orders"]},
                 "belum": {r["number"] for r in d["belum_verifikasi"]},
                 "keep_barang": {o["number"] for b in d["keep_products"] for o in b["orders"]}}
        assert harap["keep"] and harap["pending"]
        for pilihan, nomor in harap.items():
            r = await klien.post("/api/export-center/preview", headers=kepala, json={
                "limit": 200, "dataset": "sales_orders", "columns": ["number"], "screen_filter": f"keep_pending:{pilihan}"})
            assert r.status_code == 200, r.text
            assert {x["number"] for x in r.json()["rows"]} == nomor, pilihan
    r = await klien.post("/api/export-center/preview", headers=kepala, json={
        "limit": 5, "dataset": "sales_orders", "columns": ["number"], "screen_filter": "keep_pending:lain"})
    assert r.status_code == 422


async def test_pelacak_dan_cetakan_memakai_kata_yang_sama():
    """Meja Admin Sales menaruh Pelacak SO dan Keep & Pending berdampingan: status yang sama harus tertulis sama."""
    import doc_status_registry as kamus
    from services.pdf_engine import status_label
    from services.so_tracker_service import STATUS_LABEL
    for kode in ("draft", "reserved", "waiting_approval", "approved", "waiting_stock", "confirmed", "partially_shipped", "shipped"):
        assert STATUS_LABEL[kode] == kamus.label("sales_order", kode), kode
    for kode in ("reserved", "waiting_stock"):
        assert status_label(kode) == kamus.label("sales_order", kode), kode


async def test_sudah_diverifikasi_tidak_disebut_belum():
    from services.so_status import derive_stage_substatus, read_sub_status
    so = {"status": "reserved", "approval_required": True, "sub_status": ["menunggu_validasi"]}
    assert derive_stage_substatus(so)[1] == ["menunggu_validasi"] == read_sub_status(so)
    so["verification"] = {"status": "verified"}
    assert derive_stage_substatus(so)[1] == ["siap_disahkan"] == read_sub_status(so)
