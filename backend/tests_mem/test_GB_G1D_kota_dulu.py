"""G1-D (gelombang besar, tinjauan) — KOTA PILIHAN LEBIH DULU, umur lot kedua.

Keputusan: ambil sendiri hanya dari kota yang dipilih; dikirim = kota pilihan dulu, baru kota lain menurut urutan kota.

Hitungan tangan (kota pilihan Bandung = Rancamalang + Soreang; urutan cadangan Jakarta lalu Surabaya; satuan yard):
  wajib satu lot, pesan 80 · Jakarta TUA 100, Bandung BARU 100            → 80 BARU dari Bandung
                           · Bandung A 60, Jakarta B 100, Surabaya C 100  → 80 B dari Jakarta (C walau lebih tua tidak)
                           · lot S: Bandung 60 + Jakarta 60               → 60 Bandung + 20 Jakarta (tetap satu lot)
              pesan 100    · Bandung A 60, Jakarta B 70                   → pilihan: lot terbesar B 70, 30 menunggu toko
  boleh campur, pesan 80   · Bandung A 50 + B 50, Jakarta C 100           → 50 A + 30 B, semuanya Bandung
                           · Bandung A 50, Jakarta C 100                  → 50 A + 30 C
  ambil sendiri, pesan 80  · Bandung A 50, Jakarta C 100                  → 50, sisa 30 menunggu; Jakarta 100 hanya disebut

    python -m pytest backend/tests_mem/test_GB_G1D_kota_dulu.py -n 0 -q
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List

import pytest

from test_GB_G1D_kota import KSC, _gudang, _lokasi, _roll
from test_GB_G1D_lot import _kain, _pesan, _so, _toko

pytestmark = pytest.mark.anyio

GUDANG = {"rcm": {"city": "Bandung", "site_id": "s1"}, "srg": {"city": "Kab. Bandung", "site_id": "s2"},
          "jkt": {"city": "Jakarta", "site_id": "s3"}, "sby": {"city": "Surabaya", "site_id": "s4"}}
URUTAN = [{"kota": "Bandung", "cadangan": "Jakarta, Surabaya"}]


def _r(wh: str, lot: str, panjang: float, tgl: str = "2026-11-01", **kw: Any) -> Dict[str, Any]:
    return {"id": f"{wh}-{lot}-{panjang:g}", "lot": lot, "length_remaining": panjang, "warehouse_id": wh, "created_at": tgl, **kw}


def _rencana(rolls: List[Dict[str, Any]], qty: float, mode: str = "strict_single", **kw: Any) -> Dict[str, Any]:
    from services.roll_service import _build_allocation_plan
    return _build_allocation_plan(rolls, qty, "Bandung", GUDANG, {"lot_mode": mode, "_cadangan": URUTAN, "_kota": "bandung", **kw})


def _kota(p: Dict[str, Any]) -> Dict[str, float]:
    return {x["city"]: x["qty"] for x in p["from_cities"]}


TUA = "2025-01-01"


@pytest.mark.parametrize("mode", ["strict_single", "prefer_single", "allow_mixed"])
def test_kota_pilihan_cukup_tidak_diambil_dari_kota_lain_walau_lebih_tua(mode):
    p = _rencana([_r("jkt", "TUA", 100, TUA), _r("srg", "BARU", 100)], 80, mode)
    assert (p["reserved_qty"], p["lots_used"], _kota(p), p["city_note"]) == (80, ["BARU"], {"Bandung": 80}, "")
    assert {r["warehouse_id"] for r in p["ordered_rolls"]} == {"srg"}      # kalah cepat pun tidak bergeser ke Jakarta


def test_di_kota_yang_sama_lot_tertua_dulu():
    p = _rencana([_r("rcm", "B", 100), _r("srg", "A", 100, TUA), _r("jkt", "C", 100, "2020-01-01")], 80)
    assert p["lots_used"] == ["A"]


def test_wajib_satu_kota_lain_menurut_urutan_kota_dan_layar_diberi_tahu():
    p = _rencana([_r("rcm", "A", 60), _r("jkt", "B", 100), _r("sby", "C", 100, TUA)], 80)
    assert (p["reserved_qty"], p["lots_used"], _kota(p), p["lot_blocked_qty"]) == (80, ["B"], {"Jakarta": 80}, 0)
    assert "Di Bandung tidak ada satu lot yang cukup" in p["city_note"] and "Jakarta 80" in p["city_note"]


def test_wajib_satu_lot_yang_sama_di_dua_kota_digabung_sebelum_minta_persetujuan():
    p = _rencana([_r("jkt", "S", 60, TUA), _r("rcm", "S", 60)], 80)
    assert (p["reserved_qty"], p["lots_used"], _kota(p)) == (80, ["S"], {"Bandung": 60, "Jakarta": 20})
    p = _rencana([_r("jkt", "S", 60, TUA), _r("rcm", "S", 60), _r("jkt", "X", 90)], 80)
    assert (p["lots_used"], _kota(p)) == (["X"], {"Jakarta": 80})           # satu kota yang cukup lebih dulu


def test_wajib_satu_tanpa_lot_cukup_di_kota_mana_pun_tetap_menawarkan_pilihan():
    p = _rencana([_r("rcm", "A", 60), _r("jkt", "B", 70)], 100)
    assert (p["largest_lot"], p["reserved_qty"], p["lot_blocked_qty"], p["other_lots"]) == ("B", 70, 30, [{"lot": "A", "qty": 60}])
    p = _rencana([_r("jkt", "B", 70, TUA), _r("rcm", "A", 70)], 100)        # sama besar → yang di kota pilihan
    assert p["largest_lot"] == "A"
    p = _rencana([_r("rcm", "A", 60), _r("jkt", "B", 70)], 100, _lot_campur=True)
    assert _kota(p) == {"Bandung": 60, "Jakarta": 40}                       # toko setuju campur: Bandung dihabiskan dulu


@pytest.mark.parametrize("mode,tanya", [("prefer_single", True), ("allow_mixed", False)])
def test_boleh_campur_menghabiskan_kota_pilihan_dulu(mode, tanya):
    stok = [_r("rcm", "A", 50), _r("srg", "B", 50, "2026-11-02"), _r("jkt", "C", 100, TUA)]
    p = _rencana(stok, 80, mode)
    assert (sorted(p["lots_used"]), _kota(p), p["requires_confirmation"]) == (["A", "B"], {"Bandung": 80}, tanya)
    p = _rencana([_r("rcm", "A", 50), _r("jkt", "C", 100, TUA), _r("jkt", "A", 40)], 80, mode)
    assert _kota(p) == {"Bandung": 50, "Jakarta": 30} and "Stok di Bandung tidak cukup" in p["city_note"]
    assert p["lots_used"] == ["A"]                                          # sisanya dari lot yang sama bila ada


def test_ambil_sendiri_hanya_dari_kota_pilihan():
    stok = [_r("rcm", "A", 50), _r("jkt", "C", 100, TUA)]
    for mode in ("strict_single", "prefer_single", "allow_mixed"):
        p = _rencana(stok, 80, mode, _ambil=True, _site_id="s1")
        assert (p["reserved_qty"], p["backorder_qty"], _kota(p), p["lot_blocked_qty"]) == (50, 30, {"Bandung": 50}, 0), mode
        assert p["stock_elsewhere"] == [{"city": "Jakarta", "qty": 100}] and "Jakarta 100" in p["city_note"]
    p = _rencana([_r("srg", "A", 100, TUA), _r("rcm", "B", 100)], 80, _ambil=True, _site_id="s1")
    assert {r["warehouse_id"] for r in p["ordered_rolls"]} == {"rcm"}       # tempat ambilnya sendiri mendahului umur lot
    p = _rencana([_r("srg", "A", 100, TUA), _r("rcm", "B", 60)], 80, _ambil=True, _site_id="s1")
    assert p["lots_used"] == ["A"] and p["stock_elsewhere"] == []           # masih satu kota


def test_roll_yang_disisihkan_untuk_pesanan_ini_tetap_didahulukan():
    p = _rencana([_r("jkt", "P", 90, earmarked_for={"type": "order", "id": "so1"}), _r("rcm", "A", 100)], 80, "allow_mixed")
    assert p["lots_used"] == ["P"]


def test_tanpa_kota_pilihan_umur_lot_menentukan_seperti_semula():
    p = _rencana([_r("jkt", "TUA", 100, TUA), _r("rcm", "BARU", 100)], 80, "allow_mixed", _kota="")
    assert p["lots_used"] == ["TUA"] and p["city_note"] == ""


def test_gulungan_paling_sedikit_pun_tetap_di_kota_pilihan():
    stok = [_r("jkt", "S", 200), _r("rcm", "S", 40), _r("srg", "S", 60)]
    p = _rencana(stok, 80, "allow_mixed", location_pref="fewest_splits")
    assert _kota(p) == {"Bandung": 80}


# ── lewat aplikasi ──────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture
async def dua_kota(db):
    """Dua kota karangan supaya tidak bersinggungan dengan gudang bawaan: Garut (Tarogong, Kota Wetan) dan Cirebon."""
    garut = [await _lokasi(db, n, "Garut", "32.05") for n in ("Tarogong", "Kota Wetan")]
    crb = await _lokasi(db, "Harjamukti", "Kota Cirebon", "32.74")
    out = {"tarogong": garut[0], "wh_garut": await _gudang(db, garut[0], "Garut"), "wh_crb": await _gudang(db, crb, "Cirebon")}
    yield out
    ids = [*garut, crb]
    await db.warehouses.delete_many({"site_id": {"$in": ids}})
    await db.warehouse_sites.delete_many({"id": {"$in": ids}})


def _ambil(kota) -> Dict[str, Any]:
    from services.analytics_time import now_wib
    tgl = now_wib().date() + timedelta(days=1)
    while tgl.weekday() == 6:
        tgl += timedelta(days=1)
    return {"fulfillment_method": "ambil", "fulfillment_city": "Garut", "fulfillment_site_id": kota["tarogong"],
            "pickup_date": tgl.isoformat()}


def _dari(so: Dict[str, Any]) -> Dict[str, float]:
    return {a["warehouse_id"]: a["quantity"] for a in so["allocations"]}


async def test_pesanan_ambil_sendiri_tidak_mengambil_kota_lain(klien, db, h, dua_kota):
    pid = await _kain(db)
    await _roll(db, pid, dua_kota["wh_crb"], 100, "TUA", tgl="2025-01-01")
    await _roll(db, pid, dua_kota["wh_garut"], 50, "BARU")
    cus = await _toko(db, "allow_mixed")
    r = await _pesan(klien, h, cus, pid, 80, allow_backorder=False, **_ambil(dua_kota))
    assert r.status_code == 409 and "Cirebon 100" in r.text, r.text         # ditawarkan pindah kota, bukan diambil diam-diam
    so = await _so(db, await _pesan(klien, h, cus, pid, 80, allow_backorder=True, **_ambil(dua_kota)))
    assert _dari(so) == {dua_kota["wh_garut"]: 50} and so["backorders"][0]["backorder_qty"] == 30

    # barang tiba di kota lain: pesanan ambil sendiri tetap menunggu, antrean di belakangnya tetap dilayani
    lain = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 120, allow_backorder=True,
                                      fulfillment_city="Garut"))
    assert lain["backorders"][0]["backorder_qty"] == 20
    await _roll(db, pid, dua_kota["wh_crb"], 40, "TIBA")
    from services.backorder_service import auto_fulfill_backorders
    await auto_fulfill_backorders(pid, KSC)
    so, lain = [await db.sales_orders.find_one({"id": x["id"]}, {"_id": 0}) for x in (so, lain)]
    assert _dari(so) == {dua_kota["wh_garut"]: 50} and so["has_backorder"] is True
    assert lain["has_backorder"] is False


async def test_pesanan_dikirim_kota_pilihan_dulu_dan_menyebut_kota_asal(klien, db, h, dua_kota):
    pid = await _kain(db)
    await _roll(db, pid, dua_kota["wh_crb"], 100, "TUA", tgl="2025-01-01")
    await _roll(db, pid, dua_kota["wh_garut"], 60, "BARU")
    cus = await _toko(db)
    so = await _so(db, await _pesan(klien, h, cus, pid, 50, fulfillment_city="Garut"))
    assert _dari(so) == {dua_kota["wh_garut"]: 50}
    r = await klien.post("/api/sales-orders/preview-lots", headers=h, json={
        "entity_id": KSC, "customer_id": cus["id"], "fulfillment_city": "Garut",
        "items": [{"product_id": pid, "quantity": 80, "unit": "yard"}]})
    ln = r.json()["lines"][0]
    assert ln["from_cities"] == [{"city": "Cirebon", "qty": 80}] and "Cirebon 80" in ln["city_note"], ln
    so = await _so(db, await _pesan(klien, h, cus, pid, 80, fulfillment_city="Garut"))
    assert _dari(so) == {dua_kota["wh_crb"]: 80}
    assert "Cirebon" in so["allocations"][0]["allocation_explanation"]


async def test_pratinjau_ambil_sendiri_sama_dengan_pesanannya(klien, db, h, dua_kota):
    pid = await _kain(db)
    await _roll(db, pid, dua_kota["wh_crb"], 100, "TUA", tgl="2025-01-01")
    await _roll(db, pid, dua_kota["wh_garut"], 50, "BARU")
    cus = await _toko(db)
    isi = {"entity_id": KSC, "customer_id": cus["id"], "fulfillment_city": "Garut", "fulfillment_method": "ambil",
           "fulfillment_site_id": dua_kota["tarogong"], "items": [{"product_id": pid, "quantity": 80, "unit": "yard"}]}
    b = (await klien.post("/api/sales-orders/preview-lots", headers=h, json=isi)).json()
    ln = b["lines"][0]
    assert (ln["reserved_qty"], ln["backorder_qty"], b["requires_lot_choice"]) == (50, 30, False), b
    assert ln["stock_elsewhere"] == [{"city": "Cirebon", "qty": 100}]
    b = (await klien.post("/api/sales-orders/preview-roll-reconcile", headers=h, json=isi)).json()[0]
    dipakai = {x["roll_id"] for o in b["options"].values() for x in o["roll_lines"]}
    asal = {r["warehouse_id"] async for r in db.inventory_rolls.find({"id": {"$in": sorted(dipakai)}}, {"_id": 0})}
    assert asal == {dua_kota["wh_garut"]}, b                               # saran "Genapkan" pun tidak ke kota lain
