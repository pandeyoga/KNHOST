"""G5-B putaran 4 — roll yang sudah dijanjikan hanya untuk pemilik janjinya, siapa pun yang membaca stok lebih dulu.

Hitungan tangan (stok 0, PO Januari; A = pesanan yang dijanjikan 300 darinya):
  PO 400 tiba selagi A dibuka orang → 300 untuk A, 100 bebas; pesanan baru 200 mendapat 100; A dilepas → A 300 tanpa disuruh;
  PO 300 tiba selagi A dibuka orang → 0 bebas untuk siapa pun: pesanan, antar-PT, pindah gudang, makloon, sampel, penyisihan;
  PO Januari ternyata BS             → A kehilangan 300 (dikabarkan) dan tidak menyentuh PO Februari milik X;
  A batal / turun 300 → 50           → 300 / 250 pindah ke B dan TERSIMPAN; PO ditutup → B dikabari;
  toko ambil di Jakarta, PO tiba di Bandung → tidak dijanjikan; roll Bandung bebas untuk pesanan kirim.

    python -m pytest "backend/tests_mem/test_GB_G5-B_hak.py" -n 0 -q
"""
from __future__ import annotations

from importlib import import_module

import pytest
from fastapi import HTTPException

from test_GB_G1D_kota import gudang_kota  # noqa: F401 — fixture dipakai ulang
from test_GB_G1D_lot import KSC

_j = import_module("test_GB_G5-B_janji")               # namanya bertanda hubung: tidak bisa `from ... import`
PELAKU, _b_lalu_a, _ikatan, _kabar, _lihat, _pending, _po, _putus, _sales, _tiba = (
    _j.PELAKU, _j._b_lalu_a, _j._ikatan, _j._kabar, _j._lihat, _j._pending, _j._po, _j._putus, _j._sales, _j._tiba)
h, siap, tanpa_qc = _j.h, _j.siap, _j.tanpa_qc

pytestmark = pytest.mark.anyio


@pytest.fixture
async def dibuka(klien, db, h, siap, tanpa_qc, monkeypatch):
    """Pesanan A (300 dari PO Januari) sedang dibuka orang saat barangnya tiba: rollnya bebas, A belum terisi."""
    from services import atomic_claim as saga
    from services.backorder_service import ISI_TERTUNDA
    monkeypatch.setattr(saga, "JEDA_TUNGGU", ())

    async def buat(qty_po: float):
        po = await _po(db, siap, qty_po, "2027-01-05")
        a = await _pending(klien, h, siap["a"], siap, 300)
        await _sales(db, a)
        k = await saga.claim("sales_orders", a["id"], "so_edit", actor="Orang")
        await _tiba(klien, h, db, siap, po, qty_po)
        assert await _lihat(klien, h, a) == (0, 300, 0) and await _ikatan(db, a) == [(po, 300)]

        async def lepas(isi: bool = True):
            """Orang itu selesai: barangnya langsung diisikan. `isi=False`: belum sempat, jadi rollnya masih bebas."""
            if not isi:
                await db.sales_orders.update_one({"id": a["id"]}, {"$unset": {ISI_TERTUNDA: ""}})
            await saga.release("sales_orders", a["id"], k[saga.LOCK]["token"])
        return po, a, lepas
    return buat


# ── butir 1: siapa pun yang membaca stok lebih dulu ─────────────────────────────────────────────────────────────────
async def test_pesanan_baru_hanya_mendapat_yang_belum_dijanjikan(klien, db, h, siap, dibuka):
    from services import kunci_pesanan as kp, stock_figures as sf
    po, a, lepas = await dibuka(400)
    [s] = [x for x in await sf.segments([siap["pid"]]) if x["on_hand_qty"]]
    assert (s["available_qty"], s["reserved_qty"], s["janji_qty"], s["on_hand_qty"]) == (100, 300, 300, 400)
    c = await _pending(klien, h, siap["x"], siap, 200)
    assert await _lihat(klien, h, c) == (100, 0, 100) and await _ikatan(db, c) == []
    assert await _lihat(klien, h, a) == (0, 300, 0) and await _ikatan(db, a) == [(po, 300)]
    await lepas()
    async with kp.kunci_pesanan(a["id"], "ubah pesanan"):
        pass                                           # orang itu selesai: tidak ada yang perlu menekan apa pun
    assert await _lihat(klien, h, a) == (300, 0, 0) and await _lihat(klien, h, c) == (100, 0, 100)
    assert not await _kabar(db, a)


async def test_pengisian_mendahulukan_pemilik_janji_walau_pesanan_lain_lebih_tua(klien, db, h, siap, dibuka):
    from services.backorder_service import auto_fulfill_backorders, isi_yang_tertunda
    _po_id, a, lepas = await dibuka(300)
    tua = await _pending(klien, h, siap["x"], siap, 200)
    await db.sales_orders.update_one({"id": tua["id"]}, {"$set": {"created_at": "2020-01-01T00:00:00+00:00"}})
    await auto_fulfill_backorders(siap["pid"], KSC)
    assert await _lihat(klien, h, tua) == (0, 0, 200) and await _lihat(klien, h, a) == (0, 300, 0)
    await lepas()
    await isi_yang_tertunda()
    assert await _lihat(klien, h, a) == (300, 0, 0) and await _lihat(klien, h, tua) == (0, 0, 200)


async def test_pengambil_yang_bukan_pesanan_ditolak_dengan_nama_pemiliknya(klien, db, h, siap, dibuka):
    from services import hak_roll, makloon_roll_lock as mk, roll_service as rs, sample_sale_service as ss
    _po_id, a, _ = await dibuka(300)
    r = await db.inventory_rolls.find_one({"product_id": siap["pid"]}, {"_id": 0})
    pid, wh = siap["pid"], r["warehouse_id"]

    async def ditolak(jalan) -> str:
        with pytest.raises(HTTPException) as e:
            await jalan
        assert e.value.status_code == 409, e.value.detail
        kini = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
        assert (kini["status"], kini["length_remaining"], kini.get("length_reserved") or 0) == ("available", 300, 0)
        return str(e.value.detail)
    assert a["number"] in await ditolak(rs.reserve_rolls_for_transfer(pid, KSC, 100, "ict_uji", roll_ids=[r["id"]]))
    assert a["number"] in await ditolak(rs.reserve_rolls_for_wh_transfer(pid, wh, KSC, 300, "trf_uji", roll_ids=[r["id"]]))
    assert a["number"] in await ditolak(rs.reserve_specific_rolls([{"roll_id": r["id"], "take_qty": 50}], {"type": "uji", "id": "u1"}, pid))
    await ditolak(rs.reserve_rolls_for_transfer(pid, KSC, 100, "ict_uji2"))
    await ditolak(rs.reserve_rolls_for_wh_transfer(pid, wh, KSC, 100, "trf_uji2"))
    assert await ss.suggest_roll(pid, 1.0, [KSC]) is None
    assert await mk.candidates({"product_id": pid, "owner_entity_id": KSC}) == []
    x = await _pending(klien, h, siap["x"], siap, 10)
    for tipe, siapa in (("customer", siap["x"]["id"]), ("order", x["id"])):
        t = await klien.post(f"/api/inventory/rolls/{r['id']}/earmark", headers=h, json={"ref_type": tipe, "ref_id": siapa})
        assert t.status_code == 409 and a["number"] in t.text, t.text
    assert await hak_roll.tolak({r["id"]: 0.0}, a["id"]) == {r["id"]: 0}, "pemiliknya sendiri boleh"


async def test_roll_yang_ditunjuk_orang_untuk_pesanan_lain_ditolak(klien, db, h, siap, dibuka):
    """Ganti Roll dan "isi dari stok" dengan roll pilihan: roll milik janji A ditolak dengan nama A, pesanannya tidak berubah."""
    from services.backorder_service import fulfill_from_stock
    _po_id, a, _ = await dibuka(300)
    x = await _pending(klien, h, siap["x"], siap, 50)
    r = await db.inventory_rolls.find_one({"product_id": siap["pid"]}, {"_id": 0})
    t = await klien.post(f"/api/sales-orders/{x['id']}/items/{siap['pid']}/reallocate", headers=h,
                         json={"roll_lines": [{"roll_id": r["id"], "take_qty": 50}], "reason": "roll ini lebih bagus"})
    assert t.status_code == 409 and a["number"] in t.text, t.text
    with pytest.raises(HTTPException) as e:
        await fulfill_from_stock(x["id"], siap["pid"], 50, "Orang", [r["id"]])
    assert e.value.status_code == 409 and a["number"] in str(e.value.detail)
    assert await _lihat(klien, h, x) == (0, 0, 50) and await _lihat(klien, h, a) == (0, 300, 0)


async def test_konteks_banyak_pesanan_sama_dengan_satu_per_satu(klien, db, h, siap):
    """`dari_banyak` (dipakai menghitung bagian janji) tidak boleh berbeda aturan dengan `dari_pesanan` (dipakai mencadangkan)."""
    from services import alokasi_pesanan as ap, roll_service as rs
    a, b = await _pending(klien, h, siap["a"], siap, 10), await _pending(klien, h, siap["x"], siap, 20)
    await db.customers.update_one({"id": siap["x"]["id"]}, {"$set": {"enforce_single_dye_lot": True}})
    lokasi = await db.warehouse_sites.find_one({}, {"_id": 0, "id": 1}) or {"id": "tidak_ada"}
    await db.sales_orders.update_one({"id": b["id"]}, {"$set": {   # pesanan lama: lokasinya ada, kotanya tidak
        "fulfillment_site_id": lokasi["id"], "fulfillment_method": "ambil", "fulfillment_city": "", "quality_class": "bs"}})
    orders = [await db.sales_orders.find_one({"id": o["id"]}, {"_id": 0}) for o in (a, b)]
    banyak = await ap.dari_banyak(orders)
    for o in orders:
        satu = await ap.dari_pesanan(o)
        kini = banyak[o["id"]]
        assert (await rs._lengkapi_lokasi(await ap._kebijakan(satu, siap["pid"], False, False), o["id"], KSC)
                == await rs._lengkapi_lokasi(await ap._kebijakan(kini, siap["pid"], False, False), "", KSC))
        assert (satu.grade_wajib, satu.wajib_satu, satu.kota_pelanggan) == (kini.grade_wajib, kini.wajib_satu, kini.kota_pelanggan)
    assert banyak[b["id"]].wajib_satu and not banyak[a["id"]].wajib_satu


async def test_sisa_yang_bebas_tetap_bisa_dipakai_orang_lain(klien, db, h, siap, dibuka):
    """400 tiba, 300 dijanjikan: antar-PT boleh mengambil 100, tidak 101; pemilik janjinya tetap mendapat 300."""
    from services import roll_service as rs
    from services.backorder_service import isi_yang_tertunda
    _po_id, a, lepas = await dibuka(400)
    with pytest.raises(HTTPException):
        await rs.reserve_rolls_for_transfer(siap["pid"], KSC, 101, "ict_uji")
    diambil = await rs.reserve_rolls_for_transfer(siap["pid"], KSC, 100, "ict_uji")
    assert sum(float(x["length_remaining"]) for x in diambil) == 100
    await lepas()
    await isi_yang_tertunda()
    assert await _lihat(klien, h, a) == (300, 0, 0)


async def test_dua_orang_membaca_bersamaan_tidak_memakan_bagian_orang_ketiga(klien, db, h, siap, dibuka, monkeypatch):
    """Dua pesanan 100 melihat 100 bebas yang sama. Yang kalah melepas lagi, bukan mengambil bagian A."""
    from services import hak_roll
    _po_id, a, _ = await dibuka(400)
    basi = await hak_roll.hitung([siap["pid"]], KSC)
    satu = await _pending(klien, h, siap["x"], siap, 100)
    assert await _lihat(klien, h, satu) == (100, 0, 0)
    asli, dipakai = hak_roll.hitung, []

    async def potret_lama(ids, pt="", rolls=None, *lain):
        if rolls is not None and not dipakai:          # pembacaan pertama pesanan kedua = keadaan sebelum pesanan pertama
            dipakai.append(1)
            for r in rolls:
                r.update({"length_reserved": 0.0, "length_reservations": []})
            return basi
        return await asli(ids, pt, rolls, *lain)
    monkeypatch.setattr(hak_roll, "hitung", potret_lama)
    dua = await _pending(klien, h, siap["b"], siap, 100)
    monkeypatch.setattr(hak_roll, "hitung", asli)
    assert dipakai and await _lihat(klien, h, dua) == (0, 0, 100) and await _lihat(klien, h, a) == (0, 300, 0)


# ── butir 2: janji hanya dari barang yang layak ─────────────────────────────────────────────────────────────────────
async def test_barang_bs_tidak_membuat_janjinya_mengambil_kedatangan_orang_lain(klien, db, h, siap):
    jan, feb, b, a = await _b_lalu_a(klien, h, db, siap, a=400.0)
    tid = await _tiba(klien, h, db, siap, jan, 300)
    await db.inventory_rolls.update_many({"product_id": siap["pid"]}, {"$set": {"grade": "BS"}})   # dicatat BS saat diterima
    await _putus(klien, h, tid, True)
    assert (await db.inventory_rolls.find_one({"product_id": siap["pid"]}))["grade"] == "BS"
    assert await _lihat(klien, h, b) == (0, 0, 300) and len(await _kabar(db, b)) == 1
    tid = await _tiba(klien, h, db, siap, feb, 400)
    await _putus(klien, h, tid, True)
    assert await _lihat(klien, h, a) == (400, 0, 0) and await _lihat(klien, h, b) == (0, 0, 300) and not await _kabar(db, a)


# ── butir 3: janji yang dilepas pindah dan tersimpan ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["batal", "turun"])
async def test_pesanan_batal_atau_turun_menyimpan_janji_pesanan_berikutnya(klien, db, h, siap, tanpa_qc, cara):
    from services import so_override_service as ov
    po = await _po(db, siap, 300, "2027-01-05")
    a = await _pending(klien, h, siap["a"], siap, 300)
    b = await _pending(klien, h, siap["b"], siap, 300)
    await _sales(db, a, b)
    assert await _ikatan(db, b) == []
    if cara == "batal":
        r = await klien.post(f"/api/sales-orders/{a['id']}/cancel", headers=h, json={"reason": "toko tidak jadi"})
        assert r.status_code == 200, r.text
    else:
        await ov.apply(a["id"], {"lines": [{"product_id": siap["pid"], "quantity": 50}], "note": "toko mengurangi pesanan"}, PELAKU)
    dapat = {"batal": 300, "turun": 250}[cara]
    assert await _ikatan(db, b) == [(po, dapat)] and await _lihat(klien, h, b) == (0, dapat, 300 - dapat)
    r = await klien.post(f"/api/purchase-orders/{po}/close", headers=h, json={"reason": "Pemasok kehabisan benang"})
    assert r.status_code == 200, r.text
    [n] = await _kabar(db, b)
    assert f"{dapat} yard" in n["body"] and await _ikatan(db, b) == []
    catat = await db.doc_events.find({"doc_id": b["id"], "event": {"$ne": "status"}}).to_list(20)
    assert any(f"{dapat} yard" in e["note"] for e in catat), catat


async def test_roll_yang_dilepas_pesanan_batal_diterima_pemilik_janjinya(klien, db, h, siap, dibuka):
    """400 tiba: 300 milik A, 100 dipegang C. C batal → 100 itu bebas untuk pesanan lain; hak A tidak berubah."""
    from services.backorder_service import isi_yang_tertunda
    _po_id, a, lepas = await dibuka(400)
    c = await _pending(klien, h, siap["x"], siap, 100)
    d = await _pending(klien, h, siap["b"], siap, 60)
    assert await _lihat(klien, h, c) == (100, 0, 0) and await _lihat(klien, h, d) == (0, 0, 60)
    r = await klien.post(f"/api/sales-orders/{c['id']}/cancel", headers=h, json={"reason": "toko tidak jadi"})
    assert r.status_code == 200, r.text
    await lepas()
    await isi_yang_tertunda()
    assert await _lihat(klien, h, a) == (300, 0, 0) and not await _kabar(db, a)


# ── butir 4: kota tempat ambil ──────────────────────────────────────────────────────────────────────────────────────
async def test_ambil_sendiri_tidak_dijanjikan_barang_kota_lain(klien, db, h, siap, tanpa_qc, gudang_kota):  # noqa: F811
    from test_GB_G1D_ambil_sendiri import BESOK
    g = gudang_kota
    ambil = {"fulfillment_method": "ambil", "pickup_date": BESOK, "fulfillment_site_id": g["rcm"], "fulfillment_city": "bandung"}
    jkt = await _po(db, {**siap, "wh": g["w_jkt"]}, 300, "2027-01-05")
    from test_GB_G1D_lot import _pesan
    r = await _pesan(klien, h, siap["a"], siap["pid"], 200, allow_backorder=True, **ambil)
    assert r.status_code == 200, r.text
    a = r.json()
    b = await _pending(klien, h, siap["b"], siap, 300)
    assert await _ikatan(db, a) == [] and await _ikatan(db, b) == [(jkt, 300)], "yang tiba di Jakarta untuk pesanan kirim"
    assert await _lihat(klien, h, a) == (0, 0, 200)
    bdg = await _po(db, {**siap, "wh": g["w_rcm"]}, 200, "2027-02-05")
    from services.alokasi_pesanan import kedatangan_berubah
    await kedatangan_berubah(await db.purchase_orders.find_one({"id": bdg}, {"_id": 0}))
    assert await _ikatan(db, a) == [(bdg, 200)]
    await _tiba(klien, h, db, {**siap, "wh": g["w_jkt"]}, jkt, 300)
    await _tiba(klien, h, db, {**siap, "wh": g["w_rcm"]}, bdg, 200)
    assert await _lihat(klien, h, b) == (300, 0, 0) and await _lihat(klien, h, a) == (200, 0, 0)
