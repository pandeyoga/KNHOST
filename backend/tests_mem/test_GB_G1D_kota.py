"""G1-D (gelombang besar) — satu penyeragam kota, stok per kota, dan urutan kota cadangan sebagai pengaturan.

Aturan pemilik (Sales 8): sales memilih KOTA; tingkatannya kota → lokasi → gudang. Rancamalang dan Soreang terhitung
Bandung; stok yang tampil dan yang boleh dicadangkan adalah semua stok di kota itu.

Hitungan tangan (lokasi baru di modul ini, PT ent_ksc, produk X):
  Bandung = Rancamalang 100 + Soreang 40 = 140 yard; Jakarta = 70 yard; gudang nonaktif di Bandung 999 (tidak dihitung).

    python -m pytest backend/tests_mem/test_GB_G1D_kota.py -n 0 -q
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


# ── penyeragam ──────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("nama", ["Bandung", "Kota Bandung", "kota  bandung", "KAB. BANDUNG", "Kabupaten Bandung",
                                  "Kab.Bandung", " bandung ", "Kodya Bandung"])
def test_bandung_satu_kunci(nama):
    from services.kota import kunci_kota
    assert kunci_kota(nama) == "bandung"


@pytest.mark.parametrize("nama", ["Jakarta", "Jakarta Pusat", "Kota Administrasi Jakarta Barat", "DKI Jakarta",
                                  "Kota Adm. Jakarta Selatan", "Kabupaten Administrasi Kepulauan Seribu"])
def test_jakarta_satu_kunci(nama):
    from services.kota import kunci_kota
    assert kunci_kota(nama) == "jakarta"


def test_kode_wilayah_menang_atas_nama_dan_kota_lain_tetap_beda():
    from services.kota import kunci_kota, nama_kota
    assert kunci_kota("Soreang", "32.04") == "bandung" and kunci_kota("", "3273") == "bandung"
    assert kunci_kota("apa saja", "31.74") == "jakarta"
    assert kunci_kota("Bandung", "99.99") == "bandung"             # kode tak dikenal → nama
    assert kunci_kota("Kabupaten Bandung Barat") == "bandung barat"
    assert kunci_kota("Solo") == kunci_kota("Kota Surakarta") == "surakarta"
    assert kunci_kota("Jogja") == kunci_kota("Kota Yogyakarta") == "yogyakarta"
    assert kunci_kota("") == "" and kunci_kota(None) == ""
    assert nama_kota("KAB. BANDUNG") == "Bandung" and nama_kota("Kota Administrasi Jakarta Barat") == "Jakarta"


# ── peringkat gudang ────────────────────────────────────────────────────────────────────────────────────────────────
def test_pelanggan_kota_bandung_dilayani_gudang_bandung_dulu():
    """Dulu "Kota Bandung" tidak dikenal daftar kota → gudang Jakarta didahulukan."""
    from services.roll_service import _wh_rank_factory
    whs = {"jkt": {"city": "Jakarta"}, "bdg": {"city": "Bandung"}, "sby": {"city": "Surabaya"}, "x": {"city": "Medan"}}
    rank = _wh_rank_factory(whs, "Kota Bandung")
    assert rank("bdg") < rank("jkt") < rank("sby") < rank("x")


def test_semua_lokasi_di_kota_pilihan_setara_sebelum_kota_pelanggan():
    from services.roll_service import _wh_rank_factory
    whs = {"rcm": {"city": "Bandung", "site_id": "s1"}, "srg": {"city": "Kab. Bandung", "site_id": "s2"},
           "jkt": {"city": "Jakarta", "site_id": "s3"}}
    rank = _wh_rank_factory(whs, "Jakarta", kota="bandung")
    assert rank("rcm") == rank("srg") < rank("jkt")
    rank = _wh_rank_factory(whs, "Jakarta", site_id="s2", kota="bandung")      # lokasi yang sudah ditentukan tetap pertama
    assert rank("srg") < rank("rcm") < rank("jkt")


async def test_urutan_kota_cadangan_dari_pengaturan(aplikasi, db):
    from services import config_resolver as cr
    from services.kota import baris_cadangan, urutan_cadangan
    bawaan = await baris_cadangan(KSC)
    assert urutan_cadangan("Kota Bandung", bawaan) == ["bandung", "jakarta", "surabaya"]     # perilaku lama
    assert urutan_cadangan("Denpasar", bawaan) == ["denpasar", "surabaya", "jakarta", "bandung"]
    assert urutan_cadangan("Medan", bawaan) == ["medan", "jakarta", "bandung", "surabaya"]   # kota lain
    await cr.set_value("allocation.city_fallback_order", [{"kota": "Kota Bandung", "cadangan": "Surabaya, Kota Jakarta"}],
                       scope_type="entity", scope_id=KSC, actor="uji", reason="uji urutan kota")
    baru = await baris_cadangan(KSC)
    assert urutan_cadangan("Bandung", baru) == ["bandung", "surabaya", "jakarta"]
    assert urutan_cadangan("Medan", baru) == ["medan"]                    # tanpa baris "Kota lain" = tanpa urutan tambahan
    assert await baris_cadangan("ent_kanda") == bawaan                    # per PT


# ── stok per kota ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _lokasi(db, nama, kota, kode=""):
    sid = f"site_{uuid.uuid4().hex[:8]}"
    await db.warehouse_sites.insert_one({"id": sid, "name": nama, "city": kota, "city_code": kode})
    return sid


async def _gudang(db, sid, kota, aktif=True):
    wid = f"wh_{uuid.uuid4().hex[:8]}"
    await db.warehouses.insert_one({"id": wid, "code": wid, "name": f"Gudang {wid}", "city": kota, "site_id": sid,
                                    "active": aktif, "roles": ["storage"]})
    return wid


async def _roll(db, pid, wid, panjang, lot="L1", owner=KSC, tgl="2026-01-01"):
    rid = f"roll_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid[-6:].upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": owner,
        "status": "available", "lot": lot, "grade": "A", "unit": "yard", "length_initial": panjang,
        "length_remaining": panjang, "length_reserved": 0, "length_reservations": [], "active_movement": None,
        "received_date": tgl, "created_at": f"{tgl}T00:00:00+00:00"})
    from services.roll_service import rebuild_balance
    await rebuild_balance(pid, wid, owner)
    return rid


@pytest.fixture(scope="module")
async def gudang_kota(db, aplikasi):
    pid = f"prd_{uuid.uuid4().hex[:8]}"
    await db.products.insert_one({"id": pid, "sku": pid, "name": "Kain Uji Kota", "base_unit": "yard", "status": "active",
                                  "price": 10_000, "created_at": now_iso()})
    rcm, srg, jkt = await _lokasi(db, "Rancamalang", "Kota Bandung"), await _lokasi(db, "Soreang", "", "32.04"), \
        await _lokasi(db, "Jakarta", "Kota Administrasi Jakarta Barat")
    w_rcm, w_srg, w_jkt = await _gudang(db, rcm, "Bandung"), await _gudang(db, srg, "Soreang"), \
        await _gudang(db, jkt, "Jakarta")
    w_mati = await _gudang(db, rcm, "Bandung", aktif=False)
    for wid, n in ((w_rcm, 100), (w_srg, 40), (w_jkt, 70), (w_mati, 999)):
        await _roll(db, pid, wid, n)
    return {"pid": pid, "rcm": rcm, "srg": srg, "jkt": jkt, "w_rcm": w_rcm, "w_srg": w_srg, "w_jkt": w_jkt, "w_mati": w_mati}


async def test_daftar_lokasi_membawa_kota(klien, kepala_admin, gudang_kota):
    g = gudang_kota
    r = await klien.get("/api/warehouse-sites", headers=kepala_admin)
    per = {s["id"]: s for s in r.json()["sites"]}
    assert {per[g["rcm"]]["city_key"], per[g["srg"]]["city_key"]} == {"bandung"}
    assert per[g["srg"]]["city_name"] == "Bandung" and per[g["jkt"]]["city_key"] == "jakarta"


async def test_stok_kota_menjumlah_semua_lokasi(klien, sesi, gudang_kota):
    g = gudang_kota
    h = await sesi("sales@kainnusantara.id")
    r = await klien.get("/api/pos/site-stock", headers=h, params={"city": "Kota Bandung", "product_ids": g["pid"]})
    assert r.status_code == 200, r.text
    assert r.json()["city"] == "bandung" and r.json()["stock"][g["pid"]]["own_qty"] == 140
    r = await klien.get("/api/pos/site-stock", headers=h, params={"site_id": g["rcm"], "product_ids": g["pid"]})
    assert r.json()["stock"][g["pid"]]["own_qty"] == 100                  # klien lama: satu lokasi tetap jalan
    r = await klien.get("/api/pos/site-stock", headers=h, params={"product_ids": g["pid"]})
    assert r.status_code == 400
    r = await klien.get("/api/stock/figures", headers=h, params={"city": "bandung", "product_ids": g["pid"]})
    assert r.json()["items"][g["pid"]]["local"]["qty"] == 140 and "Bandung" in r.json()["scope"]["label"]


async def test_kota_jualan_tersimpan_dan_data_lama_terbaca(klien, sesi, db, gudang_kota):
    g = gudang_kota
    h = await sesi("sales@kainnusantara.id")
    u = await db.users.find_one({"email": "sales@kainnusantara.id"})
    # data lama: hanya `pos_site_id` → seluruh kota lokasi itu
    await db.users.update_one({"id": u["id"]}, {"$set": {"pos_site_id": g["srg"]}, "$unset": {"pos_city": ""}})
    m = (await klien.get("/api/stock/my-site", headers=h)).json()
    assert (m["site_id"], m["city"], m["city_name"]) == (g["srg"], "bandung", "Bandung")
    f = (await klien.get("/api/stock/figures", headers=h, params={"product_ids": g["pid"]})).json()
    assert f["items"][g["pid"]]["local"]["qty"] == 140
    # simpan kota
    r = await klien.put("/api/stock/my-site", headers=h, json={"city": "Jakarta"})
    assert r.status_code == 200 and r.json()["city"] == "jakarta" and r.json()["site_id"] == g["jkt"]   # satu lokasi: otomatis
    f = (await klien.get("/api/stock/figures", headers=h, params={"product_ids": g["pid"]})).json()
    assert f["items"][g["pid"]]["local"]["qty"] == 70
    r = await klien.put("/api/stock/my-site", headers=h, json={"city": "bandung"})
    assert r.json()["site_id"] == "" and r.json()["city"] == "bandung"                                   # dua lokasi: belum ditentukan
    assert (await klien.put("/api/stock/my-site", headers=h, json={"city": "Kutub Utara"})).status_code == 400
    # klien lama mengirim lokasi
    r = await klien.put("/api/stock/my-site", headers=h, json={"site_id": g["rcm"]})
    assert (r.json()["site_id"], r.json()["city"]) == (g["rcm"], "bandung")


async def test_alokasi_kota_memakai_semua_lokasi_dan_melewati_gudang_nonaktif(db, gudang_kota):
    """Pesanan ber-kota Bandung: 120 dari Rancamalang (100) + Soreang (20), bukan Jakarta, bukan gudang nonaktif."""
    from services.roll_service import _available_rolls_for_order, _build_allocation_plan, _gudang_alokasi
    g = gudang_kota
    rolls = await _available_rolls_for_order(g["pid"], KSC, "so_uji")
    assert {r["warehouse_id"] for r in rolls} == {g["w_rcm"], g["w_srg"], g["w_jkt"]}
    plan = _build_allocation_plan(rolls, 120, "Kota Medan", await _gudang_alokasi(), {"_kota": "bandung"})
    urut, ambil = [], 0
    for r in plan["ordered_rolls"]:
        if ambil < 120:
            urut.append(r["warehouse_id"])
            ambil += r["length_remaining"]
    assert set(urut) == {g["w_rcm"], g["w_srg"]}


# ── pelanggan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_cek_kembar_mengenali_kota_yang_ditulis_berbeda(db, aplikasi):
    from services.customer_write_service import cari_kembar
    await db.customers.insert_one({"id": "c_kota", "code": "CUST-K1", "name": "Toko Kain Jaya", "name_key": "kain jaya uji",
                                   "city": "Kota Bandung", "entity_id": KSC, "status": "active", "created_at": now_iso()})
    out = await cari_kembar(name_key="kain jaya uji", city="Bandung", phone="", npwp_digits="")
    assert [(x["id"], x["sebab"]) for x in out] == [("c_kota", ["nama_kota"])]
    assert await cari_kembar(name_key="kain jaya uji", city="Surabaya", phone="", npwp_digits="") == []
