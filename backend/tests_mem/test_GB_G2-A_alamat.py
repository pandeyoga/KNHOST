"""G2-A — daftar pelanggan cukup sampai kota; alamat boleh banyak dan baru diminta saat pertama kali mengirim.

Keputusan pemilik (22 Des 2026, S2): pendaftaran = nama toko, PIC, HP, kota. Kota itu DOMISILI (dipakai cek kembar), bukan
alamat kirim. Lingkungan B; toko langsung lewat `pembantu_plg.pelanggan` atau lewat API; pesanan lewat `POST /api/sales-orders`.

    python -m pytest "backend/tests_mem/test_GB_G2-A_alamat.py" -n 0 -q
"""
from __future__ import annotations

import datetime
import html as _html
import re
import uuid

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
BESOK = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
_HP = iter(range(100, 999))


def _hp() -> str:
    return f"0817220{next(_HP):03d}5"


def _toko(nama: str, **kw) -> dict:
    return {"name": nama, "pic_name": "Bu Sinta", "phone": _hp(), "city": "Bandung", **kw}


def _alamat(**kw) -> dict:
    return {"label": "Gudang", "recipient_name": "pak joko", "phone": "081355550000", "city": "Surabaya",
            "address": "Jl. Baru No. 2", **kw}


def _kode(r, kode: str, status: int = 409) -> dict:
    assert r.status_code == status, r.text
    d = r.json()["detail"]
    assert isinstance(d, dict) and d["code"] == kode, d
    return d


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin):
    s1 = await akun("sales", entitas=(KSC,))
    return {"s1": s1, "h1": await sesi(s1), "adm": kepala_admin}


@pytest.fixture(scope="module")
async def barang(db):
    prd = f"prd_g2a_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": prd, "sku": f"G2A-{prd[-6:]}", "name": "Kain G2A", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_g2a", "name": "Gudang G2A", "entity_id": KSC, "city": "Bandung"})
    for i in range(30):
        await db.inventory_rolls.insert_one({
            "id": f"roll_g2a_{uuid.uuid4().hex[:8]}", "roll_no": f"R-G2A-{i}", "product_id": prd, "owner_entity_id": KSC,
            "warehouse_id": "wh_g2a", "status": "available", "active_movement": None, "length_remaining": 100.0,
            "lot": "L-G2A", "created_at": now_iso()})
    return prd


def _so(cid: str, prd: str, **kw) -> dict:
    return {"customer_id": cid, "entity_id": KSC, "items": [{"product_id": prd, "quantity": 5, "unit": "meter"}], **kw}


async def _pesan(klien, h, cid, prd, **kw):
    return await klien.post("/api/sales-orders", headers=h, json=_so(cid, prd, **kw))


async def _baca(db, cid) -> dict:
    return await db.customers.find_one({"id": cid}, {"_id": 0})


async def _tambah(klien, h, cid, **kw) -> dict:
    r = await klien.post(f"/api/customers/{cid}/addresses", headers=h, json=_alamat(**kw))
    assert r.status_code == 200, r.text
    return next(a for a in r.json()["addresses"] if a["label"] == kw.get("label", "Gudang"))


async def _cetak(klien, h, jenis, sid) -> str:
    r = await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})
    assert r.status_code == 200, r.text[:300]
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", r.text)))


# ═══ 1. Daftar cukup sampai kota ═════════════════════════════════════════════════════════════════════════════════════
async def test_daftar_hanya_kota_lalu_ambil_sendiri_sampai_diverifikasi(klien, db, uji, barang):
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Kota Saja"))
    assert r.status_code == 200, r.text
    c = await _baca(db, r.json()["id"])
    assert (c["city"], c["province"], c["addresses"]) == ("Kota Bandung", "Jawa Barat", [])   # domisili, belum ada alamat kirim
    r = await _pesan(klien, uji["h1"], c["id"], barang, fulfillment_method="ambil", pickup_date=BESOK)
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["customer_city"] == "Kota Bandung" and not so["shipping_address"]
    r = await klien.get(f"/api/sales-orders/{so['id']}/verification", headers=uji["adm"])
    assert r.status_code == 200, r.text
    baris = {x["id"]: x for x in r.json()["checks"]}
    assert baris["alamat"]["ok"] and "Ambil sendiri" in baris["alamat"]["detail"]
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=uji["adm"], json={"note": "", "hold": True})
    assert r.status_code == 200, r.text


async def test_pemilih_toko_membawa_wilayah_supaya_kota_tidak_diminta_lagi(klien, db, uji):
    """Alamat pertama diisi di langkah kirim: kotanya sudah diketahui sejak pendaftaran, jadi formnya terisi sendiri."""
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Bawa Wilayah"))
    assert r.status_code == 200, r.text
    asal = await _baca(db, r.json()["id"])
    r = await klien.get("/api/customer-picker", headers=uji["h1"], params={"q": "Toko Bawa Wilayah"})
    baris = next(x for x in r.json()["items"] if x["id"] == asal["id"])
    assert baris["bisa_pilih"] and asal["city_code"]
    for kunci in ("country_code", "province", "province_code", "city", "city_code"):
        assert baris[kunci] == asal[kunci], kunci


async def test_kota_wajib_di_form_dan_impor(klien, db, uji):
    d = _kode(await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Tanpa Kota", city="")), "KOTA_WAJIB", 400)
    assert d["message"] == "Pilih kota toko lebih dulu. Alamat lengkapnya boleh menyusul."
    isi = "name,pic_name,phone,sales_email,city\n" \
          f"Toko Impor Kota,Ani,{_hp()},{uji['s1']['email']},Bandung\nToko Impor Kosong,Ani,{_hp()},{uji['s1']['email']},\n"
    for uji_coba in ("true", "false"):
        r = await klien.post(f"/api/master-data/import-customers?dry_run={uji_coba}", headers=uji["adm"],
                             files={"file": ("p.csv", isi.encode(), "text/csv")})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["created"] == 1 and len(out["errors"]) == 1 and "Pilih kota toko" in out["errors"][0], out
    assert (await db.customers.find_one({"name": "Toko Impor Kota"}))["addresses"] == []


async def test_daftar_dengan_alamat_tetap_membuat_alamat_utama(klien, db, uji):
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Alamat Lengkap", address="Jl. Braga 1"))
    assert r.status_code == 200, r.text
    a = (await _baca(db, r.json()["id"]))["addresses"]
    assert len(a) == 1 and a[0]["is_primary"] and (a[0]["address"], a[0]["city"]) == ("Jl. Braga 1", "Kota Bandung")


# ═══ 2. Domisili bukan alamat kirim; cek kembar memakai domisili ═════════════════════════════════════════════════════
async def test_cek_kembar_memakai_domisili(klien, db, uji):
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Kembar Domisili"))
    cid = r.json()["id"]
    await _tambah(klien, uji["h1"], cid)          # alamat kirim pertama di Surabaya
    assert (await _baca(db, cid))["city"] == "Kota Bandung"
    d = _kode(await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Kembar Domisili")), "KEMUNGKINAN_KEMBAR")
    assert [(k["id"], k["sebab"]) for k in d["kembar"]] == [(cid, ["nama_kota"])]
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Kembar Domisili", city="Surabaya"))
    assert r.status_code == 200, r.text           # kota domisili lain = bukan kembar


async def test_domisili_diubah_lewat_data_pelanggan_dan_dicek_kembar(klien, db, uji):
    a = (await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Pindah Domisili"))).json()
    b = (await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Pindah Domisili", city="Surabaya"))).json()
    url = f"/api/customers/{b['id']}"
    r = await klien.patch(url, headers=uji["h1"], json={"data": {"city": "Malang"}})
    assert r.status_code == 200, r.text
    c = await _baca(db, b["id"])
    assert (c["city"], c["province"]) == ("Kota Malang", "Jawa Timur")     # provinsi ikut kotanya, bukan sisa lama
    d = _kode(await klien.patch(url, headers=uji["h1"], json={"data": {"city": "Kota Bandung"}}), "KEMUNGKINAN_KEMBAR")
    assert d["kembar"][0]["id"] == a["id"]
    _kode(await klien.patch(url, headers=uji["h1"], json={"data": {"city": ""}}), "KOTA_WAJIB", 400)
    _kode(await klien.patch(url, headers=uji["h1"], json={"data": {"addresses": []}}), "LEWAT_ALAMAT", 400)
    n = await db.audit_logs.count_documents({"entity_id": b["id"], "action": "customer_updated"})
    r = await klien.patch(url, headers=uji["h1"], json={"data": {"city": "Kota Malang"}})
    assert r.status_code == 200 and n == await db.audit_logs.count_documents({"entity_id": b["id"], "action": "customer_updated"})


# ═══ 3. Alamat diminta saat mengirim ═════════════════════════════════════════════════════════════════════════════════
async def test_pesan_kirim_diminta_alamat_lalu_jalan(klien, db, uji, barang):
    c = (await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Kirim Pertama"))).json()
    n = await db.sales_orders.count_documents({"customer_id": c["id"]})
    _kode(await _pesan(klien, uji["h1"], c["id"], barang), "ALAMAT_KOSONG")
    assert await db.sales_orders.count_documents({"customer_id": c["id"]}) == n
    # Tambah alamat tanpa nama penerima & HP: potret pesanan memakai PIC pelanggan.
    r = await klien.post(f"/api/customers/{c['id']}/addresses", headers=uji["h1"],
                         json={"label": "Toko", "city": "Bandung", "address": "Jl. Otista 5", "notes": "Turun di gang belakang"})
    assert r.status_code == 200, r.text
    a = r.json()["addresses"][0]
    assert a["is_primary"] and a["notes"] == "Turun di gang belakang"
    r = await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id=a["id"])
    assert r.status_code == 200, r.text
    s = r.json()["shipping_address"]
    assert (s["address"], s["recipient_name"], s["phone"]) == ("Jl. Otista 5", "Bu Sinta", c["phone"])


async def test_pelanggan_lama_berentri_kota_saja_tetap_terbaca(klien, db, uji, barang):
    """Data sebelum keputusan ini: entri alamat berisi kota tanpa jalan. Tetap terbaca; dilengkapi di tempat saat mengirim."""
    c = await pelanggan(db, nama="Toko Lama Kota", sales_id=uji["s1"]["id"], addresses=[
        {"id": "addr_g2a_lama", "label": "Alamat Utama", "recipient_name": "", "phone": "", "address": "", "city": "Bandung",
         "is_primary": True}])
    r = await klien.get("/api/customers?for_order=true", headers=uji["h1"])
    assert r.status_code == 200 and next(x for x in r.json() if x["id"] == c["id"])["addresses"][0]["id"] == "addr_g2a_lama"
    d = _kode(await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id="addr_g2a_lama"), "ALAMAT_BELUM_LENGKAP")
    assert d["kurang"] == ["alamat jalan"] and d["address_id"] == "addr_g2a_lama"
    r = await _pesan(klien, uji["h1"], c["id"], barang, fulfillment_method="ambil", pickup_date=BESOK)
    assert r.status_code == 200, r.text
    r = await klien.patch(f"/api/customers/{c['id']}/addresses/addr_g2a_lama", headers=uji["h1"], json={"address": "Jl. Lama 7"})
    assert r.status_code == 200, r.text
    assert (await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id="addr_g2a_lama")).status_code == 200


async def test_dua_alamat_dipilih_benar_dan_yang_diarsipkan_tidak(klien, db, uji, barang):
    c = await pelanggan(db, nama="Toko Dua Alamat", sales_id=uji["s1"]["id"])
    dua = await _tambah(klien, uji["h1"], c["id"])
    r = await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id=dua["id"])
    assert r.status_code == 200 and r.json()["shipping_address"]["address"] == "Jl. Baru No. 2", r.text
    so = r.json()
    r = await _pesan(klien, uji["h1"], c["id"], barang)      # tanpa pilihan = alamat kirim utama
    assert r.json()["shipping_address"]["address"] == "Jl. Uji No. 1"
    url = f"/api/customers/{c['id']}/addresses"
    _kode(await klien.post(f"{url}/{c['addresses'][0]['id']}/archive", headers=uji["h1"]), "ALAMAT_UTAMA")
    r = await klien.post(f"{url}/{dua['id']}/archive", headers=uji["h1"])
    assert r.status_code == 200, r.text
    assert next(a for a in r.json()["addresses"] if a["id"] == dua["id"])["archived_at"]      # tetap tersimpan
    _kode(await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id=dua["id"]), "ALAMAT_DIARSIPKAN")
    _kode(await klien.post(f"{url}/{dua['id']}/primary", headers=uji["h1"]), "ALAMAT_DIARSIPKAN")
    assert (await db.sales_orders.find_one({"id": so["id"]}))["shipping_address"]["address"] == "Jl. Baru No. 2"
    r = await klien.post(f"{url}/{dua['id']}/restore", headers=uji["h1"])
    assert r.status_code == 200 and (await _pesan(klien, uji["h1"], c["id"], barang, shipping_address_id=dua["id"])).status_code == 200


async def test_alamat_baru_wajib_jalan_dan_kota(klien, db, uji):
    c = await pelanggan(db, nama="Toko Alamat Kurang", sales_id=uji["s1"]["id"])
    url = f"/api/customers/{c['id']}/addresses"
    d = _kode(await klien.post(url, headers=uji["h1"], json=_alamat(address="-")), "ALAMAT_BELUM_LENGKAP", 400)
    assert d["kurang"] == ["alamat jalan"]
    d = _kode(await klien.post(url, headers=uji["h1"], json=_alamat(city="")), "ALAMAT_BELUM_LENGKAP", 400)
    assert d["kurang"] == ["kota"]
    _kode(await klien.patch(f"{url}/{c['addresses'][0]['id']}", headers=uji["h1"], json={"address": ""}), "ALAMAT_BELUM_LENGKAP", 400)


# ═══ 4. Lanjutan pesanan khusus dan perbaikan pesanan ═══════════════════════════════════════════════════════════════
async def test_pesanan_khusus_tanpa_alamat_tetap_terbit_dan_ditahan_verifikasi(klien, db, uji, barang):
    c = await pelanggan(db, nama="Toko Khusus Kota", sales_id=uji["s1"]["id"], addresses=[], city="Kota Bandung")
    od = {"id": f"spo_{uuid.uuid4().hex[:8]}", "number": "OD-G2A-1", "customer_id": c["id"], "customer_name": c["name"],
          "entity_id": KSC, "status": "confirmed", "request_types": [], "linked_product_id": barang,
          "custom_item": {"description": "Motif G2A", "quantity": 5, "unit": "meter"}, "shipping_address": {},
          "created_by": "uji", "created_at": now_iso()}
    await db.special_orders.insert_one(dict(od))
    r = await klien.post(f"/api/special-orders/{od['id']}/convert-to-so", headers=uji["adm"])
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"source_special_order_id": od["id"]}, {"_id": 0})
    assert so["customer_city"] == "Kota Bandung" and not so["shipping_address"]
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=uji["adm"], json={"note": "", "hold": True})
    assert r.status_code == 409, r.text
    baris = next(x for x in (await klien.get(f"/api/sales-orders/{so['id']}/verification", headers=uji["adm"])).json()["checks"]
                 if x["id"] == "alamat")
    assert not baris["ok"] and baris["detail"] == "Belum ada alamat kirim"
    # Dilengkapi lewat Ubah Pesanan: alamat baru dipilih → verifikasi jalan.
    a = await _tambah(klien, uji["adm"], c["id"])
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=uji["adm"],
                         json={"note": "alamat kirim menyusul", "header": {"shipping_address_id": a["id"]}, "lines": []})
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert (so["shipping_address"]["address"], so["shipping_city"], so["customer_city"]) == \
        ("Jl. Baru No. 2", "Kota Surabaya", "Kota Bandung")


async def test_ambil_sendiri_diganti_kirim_butuh_alamat(klien, db, uji, barang):
    c = (await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Ganti Kirim"))).json()
    so = (await _pesan(klien, uji["h1"], c["id"], barang, fulfillment_method="ambil", pickup_date=BESOK)).json()
    url, isi = f"/api/sales-orders/{so['id']}/changes", {"note": "pelanggan minta dikirim", "lines": []}
    r = await klien.post(url, headers=uji["adm"], json={**isi, "header": {"fulfillment_method": "kirim"}})
    assert r.status_code == 400 and "alamat" in r.json()["detail"].lower(), r.text
    a = await _tambah(klien, uji["adm"], c["id"])
    r = await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=uji["adm"])
    assert [x["id"] for x in r.json()["addresses"]] == [a["id"]] and r.json()["customer"]["id"] == c["id"]
    r = await klien.post(url, headers=uji["adm"], json={**isi, "header": {"fulfillment_method": "kirim", "shipping_address_id": a["id"]}})
    assert r.status_code == 200, r.text
    assert (await db.sales_orders.find_one({"id": so["id"]}))["shipping_address"]["address"] == "Jl. Baru No. 2"


# ═══ 5. Alamat tagih: faktur, cetakan, faktur pajak, verifikasi ══════════════════════════════════════════════════════
async def test_alamat_tagih_dipakai_faktur_dan_potretnya_tetap(klien, db, uji, barang):
    from services.tax_config_service import customer_tax
    c = await pelanggan(db, nama="Toko Tagih Beda", sales_id=uji["s1"]["id"])
    kantor = await _tambah(klien, uji["h1"], c["id"], label="Kantor", address="Jl. Kantor 9", city="Cimahi", phone="081211119999")
    url = f"/api/customers/{c['id']}/addresses/{kantor['id']}"
    r = await klien.post(f"{url}/billing", headers=uji["h1"])
    assert r.status_code == 200 and [a["label"] for a in r.json()["addresses"] if a.get("is_billing")] == ["Kantor"], r.text
    _kode(await klien.post(f"{url}/archive", headers=uji["h1"]), "ALAMAT_TAGIH")
    so = (await _pesan(klien, uji["h1"], c["id"], barang)).json()
    assert so["shipping_address"]["address"] == "Jl. Uji No. 1" and so["billing_address"]["address"] == "Jl. Kantor 9"
    assert "Jl. Kantor 9" in customer_tax(await _baca(db, c["id"]))["tax_address"]
    await klien.patch(url, headers=uji["h1"], json={"address": "Jl. Sudah Pindah 1"})
    teks = await _cetak(klien, uji["adm"], "invoice", so["id"])
    assert "Jl. Kantor 9" in teks and "Sudah Pindah" not in teks and "belum lengkap" not in teks
    assert "6281211119999" in teks, "telepon di kotak tagihan = telepon alamat faktur, bukan penerima di alamat kirim"
    assert "Jl. Uji No. 1" in await _cetak(klien, uji["adm"], "sales_order", so["id"])


async def test_alamat_tagih_belum_lengkap_diberi_tahu_tanpa_menahan(klien, db, uji, barang):
    c = (await klien.post("/api/customers", headers=uji["h1"], json=_toko("Toko Tagih Kosong"))).json()
    so = (await _pesan(klien, uji["h1"], c["id"], barang, fulfillment_method="ambil", pickup_date=BESOK)).json()
    baris = next(x for x in (await klien.get(f"/api/sales-orders/{so['id']}/verification", headers=uji["adm"])).json()["checks"]
                 if x["id"] == "alamat_tagih")
    assert not baris["ok"] and not baris["blocking"] and "Kota Bandung" in baris["detail"]
    for jenis in ("invoice", "sales_order"):
        assert "Kota Bandung (alamat tagih belum lengkap)" in await _cetak(klien, uji["adm"], jenis, so["id"]), jenis
    await _tambah(klien, uji["h1"], c["id"])            # dilengkapi belakangan → cetakan berikutnya lengkap
    teks = await _cetak(klien, uji["adm"], "invoice", so["id"])
    assert "Jl. Baru No. 2" in teks and "belum lengkap" not in teks


# ═══ 6. Satu pemilih ═════════════════════════════════════════════════════════════════════════════════════════════════
def test_pemilih_alamat():
    from services.customer_identity import alamat_kirim, alamat_tagih, alamat_utama, kekurangan_alamat
    a, b, c = {"id": "a", "address": "Jl. A"}, {"id": "b", "is_primary": True}, {"id": "c", "is_billing": True}
    p = {"pic_name": "Bu Ani", "phone": "62811", "addresses": [a, b, c]}
    assert (alamat_utama(p)["id"], alamat_kirim(p)["id"], alamat_kirim(p, "a")["id"], alamat_tagih(p)["id"]) == ("b", "b", "a", "c")
    arsip = {"addresses": [{**a, "archived_at": "2026-12-01"}, {"id": "d"}]}
    assert alamat_utama(arsip)["id"] == "d" and alamat_tagih(arsip)["id"] == "d" and alamat_kirim(arsip, "a")["id"] == "d"
    assert alamat_utama({}) is None and alamat_tagih({"addresses": []}) is None and alamat_kirim({}, "x") is None
    assert kekurangan_alamat({"address": "Jl. A 1", "city": "Solo"}, p) == []
    assert kekurangan_alamat({"address": "-", "city": ""}, {}) == ["alamat jalan", "kota", "nama penerima", "telepon penerima"]


async def test_gabung_pelanggan_tidak_menggandakan_utama_kirim_dan_tagih(db):
    from services.customer_merge_service import _gabung_alamat
    t = await pelanggan(db, nama="Target Gabung G2A")
    s = await pelanggan(db, nama="Sumber Gabung G2A", addresses=[
        {"id": "s1", "address": "Jl. S 1", "city": "Solo", "is_primary": True, "is_billing": True}])
    await _gabung_alamat(s, t["id"], actor="uji", reason="uji", ts=now_iso())
    a = (await _baca(db, t["id"]))["addresses"]
    assert len(a) == 2 and [x["id"] for x in a if x.get("is_primary")] == [f"addr_{t['id']}"] and not any(x.get("is_billing") for x in a)
    kosong = await pelanggan(db, nama="Target Kosong G2A", addresses=[])
    s2 = await pelanggan(db, nama="Sumber Arsip G2A", addresses=[
        {"id": "x1", "address": "Jl. Arsip", "city": "Solo", "archived_at": "2026-12-01"},
        {"id": "x2", "address": "Jl. Aktif", "city": "Solo", "is_primary": True}])
    await _gabung_alamat(s2, kosong["id"], actor="uji", reason="uji", ts=now_iso())
    assert [x["id"] for x in (await _baca(db, kosong["id"]))["addresses"] if x.get("is_primary")] == ["x2"]
