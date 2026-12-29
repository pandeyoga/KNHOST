"""G5-B putaran 5 — semua pintu menghormati barang yang sudah tiba untuk pesanan yang menunggu, dan pengisiannya aman diulang.

Hitungan tangan (A = pesanan yang dijanjikan 300; barangnya tiba selagi A dibuka orang, jadi rollnya masih bebas):
  tahan stok, WIP, perbaikan, potong sample → hanya yang bebas; kurang = ditolak dengan nomor A;
  tahan roll, retur ke pemasok, opname, salah catat, potong uji → tetap boleh; A langsung kehilangan bagiannya, satu kabar;
  server mati sebelum/sesudah pesanan tersimpan → sesudah dilanjutkan A memegang tepat 300, bukan 500;
  A batal / turun → yang lepas langsung ke Pending tertua, pesanan baru tidak mendahului.

    python -m pytest "backend/tests_mem/test_GB_G5-B_pintu.py" -n 0 -q
"""
from __future__ import annotations

from importlib import import_module

import pytest

from core_utils import now_iso
from pembantu_bsk import uid
from test_GB_G1D_lot import KSC

_h = import_module("test_GB_G5-B_hak")                # namanya bertanda hubung: tidak bisa `from ... import`
PELAKU, _ikatan, _kabar, _lihat, _pending, _po, _sales, _tiba = (
    _h.PELAKU, _h._ikatan, _h._kabar, _h._lihat, _h._pending, _h._po, _h._sales, _h._tiba)
h, siap, tanpa_qc, dibuka = _h.h, _h.siap, _h.tanpa_qc, _h.dibuka

pytestmark = pytest.mark.anyio


async def _kirim(klien, h, alamat: str, isi=None, kode: int = 200):
    r = await klien.post(f"/api{alamat}", headers=h, json=isi or {})
    assert r.status_code == kode, (alamat, r.status_code, r.text[:600])
    return r.json()


async def _roll(db, siap, **saring):
    return await db.inventory_rolls.find_one({"product_id": siap["pid"], "status": "available", **saring}, {"_id": 0})


# ── butir 1: per jumlah memakai yang bebas saja ─────────────────────────────────────────────────────────────────────
async def test_per_jumlah_melewati_yang_sudah_dijanjikan(klien, db, h, siap, dibuka):
    """PP-06 — tahan dan proses menurut jumlah sudah ditutup; yang masih menurut jumlah tinggal bahan makloon, dengan mesin yang sama."""
    from services.backorder_service import auto_fulfill_backorders
    from fastapi import HTTPException
    from services.stock_bucket_service import move_rolls_by_qty
    _, a, lepas = await dibuka(400)

    async def ambil(qty):
        try:
            return await move_rolls_by_qty(siap["pid"], siap["wh"], KSC, qty, "available", "subcon", {"type": "makloon", "id": "mko_uji"}, "subcon_issue")
        except HTTPException as exc:
            assert exc.status_code == 409
            return exc.detail
    galat = await ambil(150)
    assert a["number"] in galat["message"] and "Yang bebas 100" in galat["message"], galat
    assert await _lihat(klien, h, a) == (0, 300, 0)
    assert (await ambil(100))["moved"] == 100
    assert a["number"] in (await ambil(1))["message"]
    await lepas()
    await auto_fulfill_backorders(siap["pid"], KSC)
    assert await _lihat(klien, h, a) == (300, 0, 0) and not await _kabar(db, a)


async def test_perbaikan_menolak_roll_yang_dijanjikan_dan_menandainya_di_pilihan(klien, db, h, siap, dibuka):
    _, a, _ = await dibuka(300)
    r = await _roll(db, siap)
    pilihan = (await klien.get("/api/repair-orders/candidate-rolls", headers=h, params={"q": r["roll_no"]})).json()
    baris = pilihan if isinstance(pilihan, list) else pilihan.get("items") or pilihan.get("rolls")
    assert [x["dijanjikan_ke"] for x in baris if x["id"] == r["id"]] == [[a["number"]]], pilihan
    t = await klien.post("/api/repair-orders", headers=h, json={"kind": "perbaikan", "partner_type": "internal", "roll_ids": [r["id"]], "notes": "uji"})
    if t.status_code == 200:
        t = await klien.post(f"/api/repair-orders/{t.json()['id']}/send", headers=h, json={})
    assert t.status_code == 409 and a["number"] in t.text, t.text
    assert (await _roll(db, siap))["id"] == r["id"] and await _lihat(klien, h, a) == (0, 300, 0)


async def test_cadangan_makloon_tidak_menahan_pemilik_janji(klien, db, h, siap, dibuka):
    """400 tiba, 300 untuk A: Order Makloon yang butuh 150 hanya mencadangkan 100. Dulu 150 tercatat, 50 di antaranya tidak pernah
    dapat roll tetapi ikut mengurangi yang boleh diambil A."""
    from services import material_reservation_service as mres
    from services.backorder_service import auto_fulfill_backorders
    _, a, lepas = await dibuka(400)
    m = await mres.reserve_for_mko({"id": uid("mko"), "mode": "process_only", "status": "draft", "entity_id": KSC, "mko_number": "MKO-UJI",
                                    "material_product_id": siap["pid"], "material_qty": 150, "from_warehouse_id": siap["wh"]}, "Orang")
    assert (m["qty"], m["locked_qty"], m["shortage_qty"]) == (100, 100, 50), m
    await lepas()
    await auto_fulfill_backorders(siap["pid"], KSC)
    assert await _lihat(klien, h, a) == (300, 0, 0)


async def test_potong_sample_di_hp_hanya_dari_yang_bebas(klien, db, h, siap, dibuka):
    """Layar HP gudang memindai nomor rollnya: roll yang seluruhnya untuk A ditolak, yang masih bebas 100 boleh dipotong."""
    for po, kode in ((300, 409), (400, 200)):
        _, a, lepas = await dibuka(po)
        r, tid = await _roll(db, siap), uid("tsk")
        s = await _pending(klien, h, siap["x"], siap, 1)
        await db.sales_orders.update_one({"id": s["id"]}, {"$set": {"has_backorder": False, "backorders": [], "items.0.is_sample": True}})
        await db.wms_tasks.insert_one({"id": tid, "flow_type": "outbound", "task_subtype": "sample_cut", "status": "created", "order_id": s["id"],
                                       "product_id": siap["pid"], "quantity": 2, "unit": "yard", "entity_id": KSC, "created_at": now_iso()})
        t = await _kirim(klien, h, f"/outbound/tasks/{tid}/cut-sample", {"epc": r["roll_no"], "actual_length": 2}, kode)
        assert kode == 200 or a["number"] in str(t["detail"]), t
        assert await _lihat(klien, h, a) == (0, 300, 0)
        await lepas()
        await klien.post(f"/api/sales-orders/{a['id']}/cancel", headers=h, json={"reason": "uji selesai"})
        await db.inventory_rolls.delete_many({"product_id": siap["pid"]})


# ── butir 1: keadaan barangnya sendiri tidak ditolak, tetapi yang menekan dan salesnya tahu ─────────────────────────
@pytest.mark.parametrize("cara", ["tahan", "retur", "retur_rma"])
async def test_fakta_barang_boleh_dan_pesanannya_langsung_dikabari(klien, db, h, siap, dibuka, cara):
    _, a, lepas = await dibuka(300)
    await lepas(isi=False)
    r = await _roll(db, siap)
    if cara == "tahan":
        alamat, aksi = f"/inventory/rolls/{r['id']}", ("hold", {"reason": "Kain belang di tengah"})
    else:
        d = await _kirim(klien, h, "/purchase-returns", {
            "supplier_id": siap["sup"], "warehouse_id": siap["wh"], "entity_id": KSC, "submit_now": True, "reason": "Kain cacat",
            "supplier_flow": cara == "retur_rma",
            "items": [{"product_id": siap["pid"], "quantity": 300, "unit": "yard", "price": 1000, "reason": "cacat", "roll_ids": [r["id"]]}]})
        alamat, aksi = f"/purchase-returns/{d['id']}", ("approve", {"notes": "uji"})
    kena = (await klien.get(f"/api{alamat}/janji-terdampak", headers=h)).json()["pesanan"]
    assert [(x["number"], x["qty"]) for x in kena] == [(a["number"], 300)], kena
    await _kirim(klien, h, f"{alamat}/{aksi[0]}", aksi[1])
    if cara == "retur_rma":   # P2-A — rollnya ditahan sejak disetujui (dulu baru saat dikirim, jadi bisa dipakai orang lain di antaranya)
        assert await _lihat(klien, h, a) == (0, 0, 300) and len(await _kabar(db, a)) == 1
        await _kirim(klien, h, f"{alamat}/ship-to-supplier", {"ship_method": "own_fleet", "carrier": "Pak Ujang", "ship_date": now_iso()[:10]})
    assert await _lihat(klien, h, a) == (0, 0, 300) and len(await _kabar(db, a)) == 1
    if cara == "tahan":
        await _kirim(klien, h, f"{alamat}/release", {"note": "Ternyata bagus sesudah dilihat"})
        assert await _lihat(klien, h, a) == (300, 0, 0), "begitu dilepas langsung untuk Pending yang menunggu"
        assert (await klien.get(f"/api{alamat}/janji-terdampak", headers=h)).json()["pesanan"] == []
    elif cara == "retur_rma":
        await _kirim(klien, h, f"{alamat}/supplier-reject", {"notes": "ditolak", "reason": "bukan cacat pemasok"})
        await _kirim(klien, h, f"{alamat}/goods-back", {"notes": "kembali"})
        assert await _lihat(klien, h, a) == (300, 0, 0)
    assert len(await _kabar(db, a)) == 1


async def test_opname_kurang_memindahkan_janjinya(klien, db, h, siap, dibuka):
    _, a, lepas = await dibuka(300)
    await lepas(isi=False)
    sid = (await _kirim(klien, h, "/cycle-count/sessions", {"warehouse_id": siap["wh"], "name": "Opname uji"}))["id"]
    await _kirim(klien, h, f"/cycle-count/sessions/{sid}/roll-scope", {"node_id": ""})      # PP-18 (A03) — dihitung per roll
    kurang = 50.0
    async for r in db.inventory_rolls.find({"product_id": siap["pid"], "warehouse_id": siap["wh"], "status": "available", "length_remaining": {"$gt": 0}}, {"_id": 0}):
        ukur = max(float(r["length_remaining"]) - kurang, 0.0)
        kurang -= float(r["length_remaining"]) - ukur
        await _kirim(klien, h, f"/cycle-count/sessions/{sid}/roll-scans", {"code": r["roll_no"], "bin_id": "", "measured_qty": ukur})
    await _kirim(klien, h, f"/cycle-count/sessions/{sid}/submit")
    await _kirim(klien, h, f"/cycle-count/sessions/{sid}/approve", {"reason": "Selisih opname uji"})
    dapat, datang, kurang = await _lihat(klien, h, a)
    assert (dapat + datang, kurang) == (250, 50) and len(await _kabar(db, a)) == 1


async def test_potong_uji_mengurangi_janji_sebesar_potongannya(klien, db, h, siap):
    po = await _po(db, siap, 300, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    await _sales(db, a)
    tid = await _tiba(klien, h, db, siap, po, 300)
    spk = await db.inspections.find_one({"task_id": tid}, {"_id": 0})
    await _kirim(klien, h, f"/inspections/{spk['id']}/lines/{spk['lines'][0]['id']}/mdq-cut", {"cut_yard": 2, "reason": "uji luntur"})
    assert await _lihat(klien, h, a) == (0, 298, 2) and len(await _kabar(db, a)) == 1
    await _h._putus(klien, h, tid, True)
    assert await _lihat(klien, h, a) == (298, 0, 2) and len(await _kabar(db, a)) == 1


# ── butir 3: server mati di antara roll dipegang dan pesanan disimpan ───────────────────────────────────────────────
class Mati(BaseException):
    """Proses berhenti seketika: tidak ada `except Exception` yang sempat jalan."""


@pytest.mark.parametrize("titik", ["sebelum", "sesudah"])
@pytest.mark.parametrize("cara", ["antrean", "jumlah", "roll"])
async def test_server_mati_di_tengah_pengisian_tidak_memegang_dua_kali(klien, db, h, siap, tanpa_qc, monkeypatch, titik, cara):
    """A 300: 100 sudah dipegang, 200 baru tiba, lalu server mati saat 200 itu diisikan."""
    from services import alokasi_pesanan as ap, atomic_claim as saga, backorder_service as bo, niat, pegangan
    monkeypatch.setattr(saga, "JEDA_TUNGGU", ())
    batas = niat.batas_basi   # umur kuncinya dianggap sudah lewat
    monkeypatch.setattr(niat, "batas_basi", lambda menit=0: batas(menit) if menit else _tua(now_iso(), -1))
    po = await _po(db, siap, 300, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    await _sales(db, a)
    await _tiba(klien, h, db, siap, po, 100)
    assert await _lihat(klien, h, a) == (100, 200, 0)
    k = await saga.claim("sales_orders", a["id"], "so_edit", actor="Orang")
    await _tiba(klien, h, db, siap, po, 200)
    await db.sales_orders.update_one({"id": a["id"]}, {"$unset": {bo.ISI_TERTUNDA: ""}})   # tanpa ini lepasnya kunci langsung mengisi
    await saga.release("sales_orders", a["id"], k[saga.LOCK]["token"])
    asli = ap.simpan_pesanan

    async def mati(saring, ubah, **lain):
        if "allocations" not in (ubah.get("$push") or {}):
            return await asli(saring, ubah, **lain)
        if titik == "sesudah":
            await asli(saring, ubah, **lain)
        raise Mati
    with monkeypatch.context() as m, pytest.raises(Mati), pegangan.lingkup():   # satu proses: pegangannya ikut mati
        m.setattr(ap, "simpan_pesanan", mati)
        if cara == "antrean":
            await bo.auto_fulfill_backorders(siap["pid"], KSC)
        elif cara == "jumlah":
            await bo.fulfill_from_stock(a["id"], siap["pid"], 120, "Orang", None)
        else:
            await bo.fulfill_from_stock(a["id"], siap["pid"], 200, "Orang", [(await _roll(db, siap))["id"]])
    so = await db.sales_orders.find_one({"id": a["id"]}, {"_id": 0})
    ambil = 120 if cara == "jumlah" else 200
    assert so[saga.LOCK]["action"] == bo.AKSI_ISI and await _dipegang(db, siap, a) == 100 + ambil, "bukti keadaan tengah jalannya"
    await db.order_work_locks.delete_many({})
    for _ in range(2):   # disapu dua kali: hasilnya sama
        hasil = await niat.sapu()
        assert not hasil["sisa"], hasil
        so = await db.sales_orders.find_one({"id": a["id"]}, {"_id": 0})
        tercatat = round(sum(x["quantity"] for x in so["allocations"]), 2)
        assert saga.LOCK not in so and await _dipegang(db, siap, a) == tercatat == so["items"][0]["reserved_qty"] == 300, "yang tersisa ikut terisi"
        assert await _mutasi(db, a) == tercatat, "mutasi tahan dan lepasnya ikut seimbang"
    assert not await _kabar(db, a)


def _tua(iso: str, menit: int = 30) -> str:
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(iso) - timedelta(minutes=menit)).isoformat()


async def _dipegang(db, siap, so) -> float:
    n = 0.0
    async for r in db.inventory_rolls.find({"product_id": siap["pid"]}, {"_id": 0}):
        if (r.get("reserved_ref") or {}).get("id") == so["id"] and r["status"] in ("reserved", "committed"):
            n += r["length_remaining"]
        n += sum(x["qty"] for x in r.get("length_reservations") or [] if x["ref"]["id"] == so["id"])
    return round(n, 2)


async def _mutasi(db, so) -> float:
    tanda = {"reservation": 1, "release_reservation": -1}
    return round(sum([tanda.get(m["movement_type"], 0) * m["quantity"] async for m in db.inventory_movements.find({"source_document": so["id"]})]), 2)


async def test_pengisian_yang_galat_melepas_lagi_dan_tidak_mengunci(klien, db, h, siap, dibuka, monkeypatch):
    from services import alokasi_pesanan as ap, backorder_service as bo
    _, a, lepas = await dibuka(300)
    await lepas(isi=False)
    asli = ap.simpan_pesanan

    async def galat(saring, ubah, **lain):
        if "allocations" in (ubah.get("$push") or {}):
            raise RuntimeError("basis data menolak")
        return await asli(saring, ubah, **lain)
    with monkeypatch.context() as m, pytest.raises(RuntimeError):
        m.setattr(ap, "simpan_pesanan", galat)
        await bo.auto_fulfill_backorders(siap["pid"], KSC)
    assert await _dipegang(db, siap, a) == 0 and await _mutasi(db, a) == 0 and await _lihat(klien, h, a) == (0, 300, 0)
    await bo.auto_fulfill_backorders(siap["pid"], KSC)
    assert await _dipegang(db, siap, a) == 300 == await _mutasi(db, a) and await _lihat(klien, h, a) == (300, 0, 0)


# ── butir 4: roll yang lepas dari pesanan batal ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara,b_dapat,c_dapat", [("batal", 250, 50), ("turun", 100, 0)])
async def test_roll_yang_lepas_ditawarkan_ke_pending_tertua(klien, db, h, siap, tanpa_qc, cara, b_dapat, c_dapat):
    """A memegang 300. A batal (300 lepas) atau turun ke 200 (100 lepas) → B 250 dulu, baru C 100, lalu pesanan baru."""
    from services import so_override_service as ov
    po = await _po(db, siap, 300, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    b = await _pending(klien, h, siap["b"], siap, 250)
    c = await _pending(klien, h, siap["x"], siap, 100)
    for n in (100, 200):   # yang lepas tepat satu roll: basis data tiruan tidak bisa memotong roll yang dipegang (diuji di yang asli)
        await _tiba(klien, h, db, siap, po, n)
    assert await _lihat(klien, h, a) == (300, 0, 0) and await _lihat(klien, h, b) == (0, 0, 250)
    if cara == "batal":
        await _kirim(klien, h, f"/sales-orders/{a['id']}/cancel", {"reason": "toko tidak jadi"})
    else:
        await ov.apply(a["id"], {"lines": [{"product_id": siap["pid"], "quantity": 200}], "note": "toko mengurangi pesanan"}, PELAKU)
    baru = await _pending(klien, h, siap["x"], siap, 50)
    assert [(await _lihat(klien, h, x))[0] for x in (b, c, baru)] == [b_dapat, c_dapat, 0]


async def test_tutup_sisa_memindahkan_janji_ke_yang_menunggu(klien, db, h, siap, akun, monkeypatch):
    """A 100: dikirim 40, 40 dipegang, 20 dijanjikan dari PO 100; B 100 kebagian 80. Sisa A ditutup → B memegang 40, 60 dari PO."""
    from services import alokasi_pesanan as ap
    bt = import_module("test_BTP4_tutup_sisa")
    k = await bt._kirim_sebagian(klien, db, {"h": h, "pid": siap["pid"], "wid": siap["wh"], "sales": await akun("sales")}, monkeypatch, backorder=20.0)
    a = k["so"]
    po = await _po(db, siap, 100, "2027-01-05")
    await ap.barang_berubah(KSC, [siap["pid"]])
    b = await _pending(klien, h, siap["b"], siap, 100)
    assert (await _ikatan(db, a), await _ikatan(db, b)) == ([(po, 20)], [(po, 80)])
    r = await klien.post(f"/api/sales-orders/{a['id']}/close-remaining", headers=h, json={"reason": "toko tidak menunggu lagi"})
    assert r.status_code == 200, r.text
    assert await _ikatan(db, a) == [] and await _ikatan(db, b) == [(po, 60)] and await _lihat(klien, h, b) == (40, 60, 0)


# ── butir 5: selama dipindah ke gudang simpan ───────────────────────────────────────────────────────────────────────
async def test_selama_putaway_tidak_tertulis_belum_ada_pasokan(klien, db, h, siap, dibuka):
    po, a, _ = await dibuka(300)
    pa = uid("pao")
    await db.putaway_orders.insert_one({"id": pa, "number": "PA-UJI", "status": "in_transit", "entity_id": KSC, "from_warehouse_id": siap["wh"],
                                        "to_warehouse_id": "wh_tujuan_uji", "items": [], "created_at": now_iso()})
    for status in ("available", "in_transit_transfer"):
        await db.inventory_rolls.update_many({"product_id": siap["pid"]}, {"$set": {"status": status, "active_movement": {"type": "putaway", "id": pa}}})
        assert await _lihat(klien, h, a) == (0, 300, 0), status
        d = (await klien.get(f"/api/sales-orders/{a['id']}", headers=h)).json()
        assert [(k["doc_id"], k["tahap"], k["qty"]) for k in d["pasokan"][0]["kedatangan"]] == [(po, "dipindah", 300)], d["pasokan"]
