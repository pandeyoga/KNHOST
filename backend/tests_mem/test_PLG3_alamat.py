"""PLG-T3 — alamat pelanggan per alamat (tepat satu utama) + kontak penerima satu fungsi.

Lingkungan B (database tiruan). Fixture: toko disisip langsung (`pembantu_plg.pelanggan`: satu alamat utama,
PIC `Bu Rina`, HP `6281200000000`). Alamat lewat API `…/addresses`; pesanan lewat `POST /api/sales-orders`.
"""
from __future__ import annotations

import uuid

import pytest

from pembantu_plg import pelanggan
from core_utils import now_iso

KSC = "ent_ksc"
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji PLG3 tanpa PPN"}


def _alamat(**kw):
    return {"label": "Gudang", "recipient_name": "pak joko", "phone": "081355550000", "city": "Surabaya",
            "address": "Jl. Baru No. 2", **kw}


def _utama(cus: dict) -> list:
    return [a["id"] for a in cus["addresses"] if a.get("is_primary")]


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin):
    s1 = await akun("sales", entitas=(KSC,))
    s2 = await akun("sales", entitas=(KSC,))
    return {"s1": s1, "s2": s2, "h1": await sesi(s1), "h2": await sesi(s2), "adm": kepala_admin}


# ═══ U1 — tambah alamat utama melepas utama lama ═══════════════════════════════════════════════════════════════════
async def test_PLG3_U1_tambah_utama_melepas_lama(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Satu PLG3", sales_id=uji["s1"]["id"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"],
                         json=_alamat(is_primary=True))
    assert r.status_code == 200, r.text
    out = r.json()
    # Hitungan tangan: 1 alamat lama (utama) + 1 baru (utama) → lama dilepas → tepat 1 utama (yang baru), 2 alamat.
    assert len(out["addresses"]) == 2 and len(_utama(out)) == 1
    baru = next(a for a in out["addresses"] if a["is_primary"])
    assert baru["city"] == "Kota Surabaya" and baru["recipient_name"] == "Pak Joko" and baru["phone"] == "6281355550000"
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    # G2-A (keputusan pemilik S2, 22 Des 2026): kota pelanggan = domisili, bukan alamat kirim (dulu ikut tertimpa).
    assert c["city"] == "Bandung"
    assert await db.audit_logs.find_one({"action": "customer_address_changed", "entity_id": cus["id"]})
    # alamat bukan-utama tidak mengubah utama & tingkat atas
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"],
                         json=_alamat(label="Cabang", city="Malang"))
    assert r.status_code == 200 and len(_utama(r.json())) == 1
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["city"] == "Bandung"


async def test_PLG3_U1b_ubah_alamat_utama_domisili_tetap(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Ubah PLG3", sales_id=uji["s1"]["id"])
    aid = cus["addresses"][0]["id"]
    r = await klien.patch(f"/api/customers/{cus['id']}/addresses/{aid}", headers=uji["adm"],
                          json={"city": "Kota Cimahi", "address": "Jl. Cimahi 9"})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert c["addresses"][0]["address"] == "Jl. Cimahi 9" and c["addresses"][0]["recipient_name"] == "Bu Rina"
    assert c["addresses"][0]["city"] == "Kota Cimahi" and c["city"] == "Bandung"      # G2-A — domisili tetap
    r = await klien.patch(f"/api/customers/{cus['id']}/addresses/{aid}", headers=uji["adm"], json={"is_primary": False})
    assert r.status_code == 422      # extra="forbid"


# ═══ U2 — jadikan utama ════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG3_U2_jadikan_utama(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Dua PLG3", sales_id=uji["s1"]["id"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"], json=_alamat())
    kedua = next(a["id"] for a in r.json()["addresses"] if not a["is_primary"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses/{kedua}/primary", headers=uji["adm"])
    assert r.status_code == 200, r.text
    assert _utama(r.json()) == [kedua]      # tepat satu, yaitu alamat kedua
    assert (await db.customers.find_one({"id": cus["id"]}, {"_id": 0}))["city"] == "Bandung"      # G2-A — domisili tetap
    assert (await klien.post(f"/api/customers/{cus['id']}/addresses/tidak_ada/primary",
                             headers=uji["adm"])).status_code == 404


# ═══ U3 — arsip (menghapus ditutup PP-02: tidak ada tombolnya, dan alamat yang dipakai pesanan tidak boleh hilang) ════
async def test_PLG3_U3_arsip_dipakai_pesanan_dan_utama(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Tiga PLG3", sales_id=uji["s1"]["id"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"], json=_alamat())
    kedua = next(a["id"] for a in r.json()["addresses"] if not a["is_primary"])
    await db.sales_orders.insert_one({"id": f"so_{uuid.uuid4().hex[:8]}", "customer_id": cus["id"],
                                      "shipping_address_id": kedua, "status": "confirmed"})
    r = await klien.delete(f"/api/customers/{cus['id']}/addresses/{kedua}", headers=uji["adm"])
    assert r.status_code == 410 and "Arsipkan" in r.json()["detail"], r.text
    r = await klien.post(f"/api/customers/{cus['id']}/addresses/{kedua}/archive", headers=uji["adm"])
    assert r.status_code == 200, r.text   # tetap tersimpan untuk pesanannya, tidak ditawarkan lagi
    tersimpan = {a["id"]: a.get("archived_at") for a in (await db.customers.find_one({"id": cus["id"]}))["addresses"]}
    assert len(tersimpan) == 2 and tersimpan[kedua]
    utama = cus["addresses"][0]["id"]
    r = await klien.post(f"/api/customers/{cus['id']}/addresses/{utama}/archive", headers=uji["adm"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALAMAT_UTAMA", r.text


# ═══ U4 — akses ════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG3_U4_tanpa_akses(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Empat PLG3", sales_id=uji["s1"]["id"])
    aid = cus["addresses"][0]["id"]
    for metode, url, kw in (("post", "", {"json": _alamat()}), ("patch", f"/{aid}", {"json": {"city": "X"}}),
                            ("post", f"/{aid}/primary", {}), ("post", f"/{aid}/archive", {})):
        r = await getattr(klien, metode)(f"/api/customers/{cus['id']}/addresses{url}", headers=uji["h2"], **kw)
        assert r.status_code == 403, (metode, url, r.text)
    # PP-02 — hapus alamat cara lama ditutup bagi siapa pun; alamatnya tetap ada
    assert (await klien.delete(f"/api/customers/{cus['id']}/addresses/{aid}", headers=uji["adm"])).status_code == 410
    assert (await db.customers.find_one({"id": cus["id"]}))["addresses"][0]["id"] == aid
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["h1"], json=_alamat())
    assert r.status_code == 200, r.text      # pemegangnya sendiri boleh


# ═══ U5 — pelanggan nonaktif ═══════════════════════════════════════════════════════════════════════════════════════
async def test_PLG3_U5_pelanggan_nonaktif(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Lima PLG3", sales_id=uji["s1"]["id"], status="inactive")
    aid = cus["addresses"][0]["id"]
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"], json=_alamat())
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PELANGGAN_NONAKTIF", r.text
    r = await klien.patch(f"/api/customers/{cus['id']}/addresses/{aid}", headers=uji["adm"], json={"city": "X"})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "PELANGGAN_NONAKTIF")


# ═══ U6 — pesanan memakai alamat utama ═════════════════════════════════════════════════════════════════════════════
@pytest.fixture(scope="module")
async def bahan_so(db):
    prd = f"prd_plg3_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": prd, "sku": f"PLG3-{prd[-6:]}", "name": "Kain PLG3", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_plg3", "name": "Gudang PLG3", "entity_id": KSC, "city": "Bandung"})
    await db.inventory_rolls.insert_one({
        "id": f"roll_plg3_{uuid.uuid4().hex[:6]}", "roll_no": f"R-PLG3-{uuid.uuid4().hex[:12]}", "product_id": prd,
        "owner_entity_id": KSC, "warehouse_id": "wh_plg3", "status": "available", "active_movement": None,
        "length_remaining": 100.0, "lot": "L-PLG3", "created_at": now_iso()})
    return prd


def _so(cus_id, prd):
    return {"customer_id": cus_id, "shipping_address_id": "", "entity_id": KSC,
            "items": [{"product_id": prd, "quantity": 5, "unit": "meter"}], **TANPA_PPN}


async def test_PLG3_U6_pesanan_pakai_alamat_utama(klien, db, uji, bahan_so):
    cus = await pelanggan(db, nama="Toko Enam PLG3", sales_id=uji["s1"]["id"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"],
                         json=_alamat(is_primary=True, label="Utama Baru"))
    kedua = next(a["id"] for a in r.json()["addresses"] if a["is_primary"])
    r = await klien.post("/api/sales-orders", headers=uji["adm"], json=_so(cus["id"], bahan_so))
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["shipping_address"]["id"] == kedua and so["shipping_address_id"] == kedua   # alamat KEDUA (utama), bukan [0]
    # pelanggan tanpa alamat → 409 ALAMAT_KOSONG, bukan 500
    kosong = await pelanggan(db, nama="Toko Kosong PLG3", sales_id=uji["s1"]["id"], addresses=[])
    r = await klien.post("/api/sales-orders", headers=uji["adm"], json=_so(kosong["id"], bahan_so))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "ALAMAT_KOSONG", "message": "Lengkapi alamat pelanggan dulu."}


# ═══ U7 — kontak penerima satu fungsi ══════════════════════════════════════════════════════════════════════════════
async def test_PLG3_U7_kontak_penerima(klien, db, uji):
    from services.delivery_service import _phone_from_ref
    from services.logistics_service import _receiver_contact
    cus = await pelanggan(db, nama="Toko Tujuh PLG3", sales_id=uji["s1"]["id"], whatsapp="6289999999999",
                          contacts=[{"name": "Kontak Lama", "phone": "6281111111111", "is_primary": True}])
    # Sesudah PIC diubah (PATCH customer), pembaca mengikuti PIC — bukan `whatsapp` / kontak lama.
    r = await klien.patch(f"/api/customers/{cus['id']}", headers=uji["adm"],
                          json={"data": {"pic_name": "Christine", "phone": "081277770000"}})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["pic_name"], c["phone"]) == ("Christine", "6281277770000")
    phone, _ = await _phone_from_ref("customers", cus["id"])
    assert phone == "6281277770000"
    kontak = _receiver_contact({"shipping_address": {}}, c, pickup=False)
    assert kontak == {"receiver_name_hint": "Christine", "receiver_phone": "6281277770000"}
    # tanpa PIC → kontak utama, bukan `whatsapp`
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"pic_name": ""}})
    phone, _ = await _phone_from_ref("customers", cus["id"])
    assert phone == "6281111111111"


# ═══ U8 — tulis bersamaan: tepat satu utama, tak ada alamat hilang ═════════════════════════════════════════════════
async def _sela(monkeypatch, klien, sela):
    """Pada bacaan segar PERTAMA sebuah rute, jalankan `sela()` (tulisan lain) sekali — meniru tulisan yang menyela
    antara baca dan tulis. Bacaan berikutnya (percobaan ulang) normal."""
    from routers import customer_addresses as modul
    asli = modul._baca
    keadaan = {"sudah": False}

    async def _baca_sela(cid):
        out = await asli(cid)
        if not keadaan["sudah"]:
            keadaan["sudah"] = True
            await sela()
        return out
    monkeypatch.setattr(modul, "_baca", _baca_sela)


async def _alamat_kedua(klien, db, uji, nama):
    cus = await pelanggan(db, nama=nama, sales_id=uji["s1"]["id"])
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"], json=_alamat())
    return cus, next(a["id"] for a in r.json()["addresses"] if not a["is_primary"])


async def test_PLG3_U8a_arsip_disela_jadikan_utama(klien, db, uji, monkeypatch):
    cus, kedua = await _alamat_kedua(klien, db, uji, "Toko Delapan A PLG3")
    # Arsip membaca (kedua = bukan utama); sebelum menulis, set_primary(kedua) masuk. Tanpa CAS: kedua diarsipkan → 0 utama.
    await _sela(monkeypatch, klien, lambda: klien.post(
        f"/api/customers/{cus['id']}/addresses/{kedua}/primary", headers=uji["adm"]))
    r = await klien.post(f"/api/customers/{cus['id']}/addresses/{kedua}/archive", headers=uji["adm"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALAMAT_UTAMA", r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    # Hitungan tangan: 2 alamat, tidak ada yang diarsipkan, tepat 1 utama (= kedua).
    assert len(c["addresses"]) == 2 and _utama(c) == [kedua] and not any(a.get("archived_at") for a in c["addresses"])


async def test_PLG3_U8b_ubah_disela_jadikan_utama(klien, db, uji, monkeypatch):
    cus, kedua = await _alamat_kedua(klien, db, uji, "Toko Delapan B PLG3")
    pertama = cus["addresses"][0]["id"]
    # PATCH alamat pertama (utama) membaca; set_primary(kedua) menyela. Tanpa CAS: pertama ditulis ulang is_primary=True.
    await _sela(monkeypatch, klien, lambda: klien.post(
        f"/api/customers/{cus['id']}/addresses/{kedua}/primary", headers=uji["adm"]))
    r = await klien.patch(f"/api/customers/{cus['id']}/addresses/{pertama}", headers=uji["adm"],
                          json={"address": "Jl. Ubah Disela 7"})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert len(c["addresses"]) == 2 and _utama(c) == [kedua]      # tepat 1 utama
    assert next(a for a in c["addresses"] if a["id"] == pertama)["address"] == "Jl. Ubah Disela 7"   # perubahan tidak hilang
    assert c["city"] == "Bandung"      # G2-A — domisili tidak ikut alamat kirim utama


async def test_PLG3_U8c_tambah_disela_tambah_lain(klien, db, uji, monkeypatch):
    cus = await pelanggan(db, nama="Toko Delapan C PLG3", sales_id=uji["s1"]["id"])
    await _sela(monkeypatch, klien, lambda: klien.post(
        f"/api/customers/{cus['id']}/addresses", headers=uji["adm"], json=_alamat(label="Penyela", city="Medan")))
    r = await klien.post(f"/api/customers/{cus['id']}/addresses", headers=uji["adm"],
                         json=_alamat(label="Utama Baru", is_primary=True))
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    # Hitungan tangan: 1 awal + 1 penyela + 1 baru = 3 alamat (tak ada yang hilang), tepat 1 utama (= "Utama Baru").
    assert sorted(a["label"] for a in c["addresses"]) == ["Penyela", "Toko", "Utama Baru"]
    assert [a["label"] for a in c["addresses"] if a["is_primary"]] == ["Utama Baru"]
