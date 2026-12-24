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


@pytest.mark.parametrize("nama,kunci", [
    ("Bandung Kab.", "bandung"), ("Bandung (Kab)", "bandung"), ("Bandung Kota", "bandung"), ("Bandung, Jawa Barat", "bandung"),
    ("Kab. Bandung, Jabar", "bandung"), ("Bandung Kab. - Jawa Barat", "bandung"), ("Bandung Barat, Jawa Barat", "bandung barat"),
    ("Jakbar", "jakarta"), ("Jaksel", "jakarta"), ("Jaktim", "jakarta"), ("Jakut", "jakarta"), ("Jakpus", "jakarta"),
    ("Jakarta Barat, DKI Jakarta", "jakarta"), ("Daerah Khusus Ibukota Jakarta", "jakarta"),
    ("D.I. Yogyakarta", "yogyakarta"), ("DI Yogyakarta", "yogyakarta"), ("DIY", "yogyakarta"),
    ("Daerah Istimewa Yogyakarta", "yogyakarta"), ("Sleman, D.I. Yogyakarta", "sleman"), ("Surabaya, Jatim", "surabaya"),
    # nama kota yang memang memuat nama provinsi atau kata "kota" tidak terpotong
    ("Banda Aceh", "banda aceh"), ("Kota Jambi", "jambi"), ("Muaro Jambi", "muaro jambi"), ("Jambi, Jambi", "jambi"),
    ("Bandar Lampung, Lampung", "bandar lampung"), ("Kabupaten Lima Puluh Kota", "lima puluh kota"),
    ("Kab. Lima Puluh Kota, Sumatera Barat", "lima puluh kota"), ("Papua Barat", "papua barat")])
def test_ragam_tulisan_kota(nama, kunci):
    from services.kota import kunci_kota
    assert kunci_kota(nama) == kunci
    assert kunci_kota(kunci) == kunci          # kunci yang tersimpan di pesanan terbaca sama lagi


def test_kota_banjar_dan_kabupaten_banjar_dua_tempat():
    """Kota Banjar di Jawa Barat (32.79), Kabupaten Banjar di Kalimantan Selatan (63.03)."""
    from services.kota import kunci_kota, nama_kota, sama_kota
    for jabar in ("Kota Banjar", "Banjar", "Banjar, Jawa Barat", "Kota Banjar, Jabar"):
        assert kunci_kota(jabar) == "banjar", jabar
    for kalsel in ("Kab. Banjar", "Kabupaten Banjar", "Banjar Kab.", "Banjar, Kalimantan Selatan", "Kab. Banjar, Kalsel"):
        assert kunci_kota(kalsel) == "banjar kalsel", kalsel
    assert kunci_kota("Banjar", "32.79") == "banjar" and kunci_kota("Banjar", "63.03") == "banjar kalsel"
    assert not sama_kota("Kota Banjar", "Kab. Banjar") and sama_kota("banjar kalsel", "Kabupaten Banjar")
    assert nama_kota("Kab. Banjar") == "Banjar Kalsel"
    assert len({kunci_kota(x) for x in ("Banjar", "Kab. Banjar", "Banjarbaru", "Banjarmasin", "Banjarnegara")}) == 5


def test_nama_kembar_lintas_provinsi_hanya_banjar():
    """Seluruh daftar wilayah: dua wilayah beda provinsi tidak pernah berbagi kunci (Jakarta & Banjar sudah diatur)."""
    from services import wilayah_service as ws
    from services.kota import kunci_kota
    per = {}
    for kode, r in ws._db()["reg"].items():
        k = kunci_kota(r["name"], kode)
        assert k == kunci_kota(r["name"]) == kunci_kota(k), r["name"]
        per.setdefault(k, set()).add(kode[:2])
    assert not {k: v for k, v in per.items() if len(v) > 1}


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


# ── kota pada pesanan ───────────────────────────────────────────────────────────────────────────────────────────────
async def _pesan(klien, db, h, pid, qty=10, **lain):
    from pembantu_bsk import harga_pt
    from pembantu_plg import pelanggan
    cus = await pelanggan(db, nama=f"Toko Kota {uuid.uuid4().hex[:6]}", ent=KSC)
    await harga_pt(db, KSC, pid, 30_000)
    return await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
        "items": [{"product_id": pid, "quantity": qty, "unit": "yard"}], **lain})


async def test_pesanan_menyimpan_kota_dan_lokasi_hanya_bila_pasti(klien, sesi, db, gudang_kota):
    g, h = gudang_kota, await sesi("admin@kainnusantara.id")
    pid = g["pid"]
    r = await _pesan(klien, db, h, pid, 110, fulfillment_city="Kota Bandung")          # 100 Rancamalang + 40 Soreang
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert (so["fulfillment_city"], so["fulfillment_site_id"], so["items"][0]["reserved_qty"]) == ("bandung", "", 110)
    assert {a["warehouse_id"] for a in so["allocations"]} == {g["w_rcm"], g["w_srg"]}
    r = await _pesan(klien, db, h, pid, 5, fulfillment_site_id=g["srg"])                # klien lama: lokasi → kotanya
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert (so["fulfillment_city"], so["fulfillment_site_id"]) == ("bandung", g["srg"])
    r = await _pesan(klien, db, h, pid, 5, fulfillment_city="Atlantis")
    assert r.status_code == 400 and "Atlantis" in r.json()["detail"]


async def test_ambil_sendiri_butuh_satu_lokasi(klien, sesi, db, gudang_kota):
    from datetime import date, timedelta
    g, h = gudang_kota, await sesi("admin@kainnusantara.id")
    ambil = {"fulfillment_method": "ambil", "pickup_date": (date.today() + timedelta(days=2)).isoformat(),
             "fulfillment_city": "bandung"}
    r = await _pesan(klien, db, h, g["pid"], 5, **ambil)
    assert r.status_code == 400 and "tempat ambil" in r.json()["detail"].lower() and "Soreang" in r.json()["detail"]
    r = await _pesan(klien, db, h, g["pid"], 5, **ambil, fulfillment_site_id=g["jkt"])    # lokasi di kota lain
    assert r.status_code == 400
    r = await _pesan(klien, db, h, g["pid"], 5, **ambil, fulfillment_site_id=g["srg"])
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert (so["fulfillment_city"], so["fulfillment_site_id"]) == ("bandung", g["srg"])


async def test_ubah_pesanan_menjadi_ambil_meminta_tempat_ambil(klien, sesi, db, gudang_kota):
    from datetime import date, timedelta
    from services import so_override_service as ov
    g, h = gudang_kota, await sesi("admin@kainnusantara.id")
    so_id = (await _pesan(klien, db, h, g["pid"], 5, fulfillment_city="bandung")).json()["id"]
    pelaku = {"id": "u", "name": "Uji", "role": "admin"}
    header = {"fulfillment_method": "ambil", "pickup_date": (date.today() + timedelta(days=2)).isoformat()}
    with pytest.raises(ov.OverrideError, match="[Tt]empat ambil"):
        await ov.apply(so_id, {"header": header, "note": "toko mau ambil sendiri"}, pelaku)
    await ov.apply(so_id, {"header": {**header, "fulfillment_site_id": g["srg"]}, "note": "toko mau ambil sendiri"}, pelaku)
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    assert (so["fulfillment_method"], so["fulfillment_site_id"]) == ("ambil", g["srg"])


async def test_kota_tanpa_lokasi_pasti_tujuan_beli_tetap_di_kota_itu(db, gudang_kota):
    from services.restock_service import _default_warehouse
    g = gudang_kota
    wid = await _default_warehouse({"entity_id": KSC, "allocations": [], "fulfillment_city": "jakarta", "fulfillment_site_id": ""})
    w = await db.warehouses.find_one({"id": wid})
    from services.kota import kota_gudang
    sites = {s["id"]: s async for s in db.warehouse_sites.find({})}
    assert kota_gudang(w, sites) == "jakarta"


async def test_saran_genapkan_roll_mendahulukan_kota_pilihan(klien, sesi, db):
    """Dulu roll tertua se-PT: pesanan Bandung disarankan mengambil roll Jakarta walau stok Bandung cukup."""
    from pembantu_bsk import produk, uid
    pid = await produk(db, f"Kain Saran {uid('k')[-5:]}")
    jkt, bdg = await _gudang(db, await _lokasi(db, "Saran Jkt", "Jakarta"), "Jakarta"), await _gudang(
        db, await _lokasi(db, "Saran Bdg", "Kab. Bandung"), "Kab. Bandung")
    await _roll(db, pid, jkt, 50, lot="L1", tgl="2025-01-01")
    pilihan = await _roll(db, pid, bdg, 50, lot="L1", tgl="2026-01-01")
    r = await klien.post("/api/sales-orders/preview-roll-reconcile", headers=await sesi("admin@kainnusantara.id"), json={
        "items": [{"product_id": pid, "quantity": 50}], "entity_id": KSC, "fulfillment_city": "Kota Bandung"})
    assert r.status_code == 200, r.text
    assert [x["roll_id"] for x in r.json()[0]["options"]["round_up"]["roll_lines"]] == [pilihan]


# ── Sesudah G2-A: kota toko (domisili) terpisah dari kota alamat kirim ──────────────────────────────────────────────
async def test_pencadangan_memakai_kota_kirim_bukan_domisili(db, aplikasi):
    from services import alokasi_pesanan as ap
    so = {"id": "so_x", "entity_id": KSC, "customer_id": "", "customer_city": "Kota Jakarta Barat", "items": []}
    assert (await ap.dari_pesanan({**so, "shipping_city": "Kota Bandung"})).kota_pelanggan == "Kota Bandung"
    assert (await ap.dari_pesanan(so)).kota_pelanggan == "Kota Jakarta Barat"      # pesanan lama tanpa kota kirim


@pytest.mark.parametrize("kota_alamat", ["Kabupaten Bandung", "Kota Jakarta Selatan"])
async def test_melengkapi_kota_toko_tidak_menimpa_alamat_kirim_di_wilayah_lain(db, aplikasi, kota_alamat):
    """Untuk stok, Kab. Bandung terhitung Bandung; untuk alamat kirim tidak: kecamatan dan kode posnya berbeda."""
    from pembantu_plg import pelanggan
    from services import wilayah_service as ws
    from services.data_hygiene_service import fix_location
    cus = await pelanggan(db, nama=f"Toko Domisili {uuid.uuid4().hex[:6]}", ent=KSC)
    alamat = {"id": "a1", "is_primary": True, "address": "Jl. Raya 1", "city": kota_alamat}
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"city": "Bandung", "addresses": [alamat]}})
    kode = "32.73" if "Bandung" in kota_alamat else "31.73"
    await fix_location("customers", cus["id"], {
        "city_code": kode, "postal_code": sorted(ws._db()["reg_pos"][kode])[0]}, "Uji")
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["location_status"] == "verified" and c["city"] != kota_alamat
    assert c["addresses"] == [alamat]
