"""P1-C — simpanan orang lain tidak tertimpa diam-diam (pintunya: `services/simpan_usang.py`).

Layar mengirim isian yang berubah beserta nilai yang dilihat saat dibuka (`dilihat`). Isian yang sama sudah diubah orang lain → 409
yang menyebut isian mana, diubah siapa, kapan; isian lain yang diubah orang lain tidak ikut kembali ke nilai lama."""
import asyncio

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture
async def orang(klien, db, akun, sesi):
    """Dua orang yang sama-sama boleh mengubah pemasok, harga, dan pengiriman."""
    kepala = {}
    for siapa, nama in (("a", "Budi Satu"), ("b", "Sari Dua")):
        u = await akun("admin", entitas=[KSC])
        await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
        kepala[siapa] = await sesi(u["email"], entitas=KSC)
    await db.audit_logs.delete_many({"entity_id": {"$in": ["sup_u", "dlv_u"]}})
    return kepala


async def _pemasok(db, **isi):
    dok = {"id": "sup_u", "name": "Tekstil Jaya", "entity_id": KSC, "status": "active", "phone": "0812000111", "notes": "",
           "payment_term_code": "NET30", "lead_time_days": 7,
           "bank": {"bank_name": "BCA", "account_no": "111", "account_name": "Tekstil Jaya"}, **isi}
    await db.suppliers.delete_one({"id": "sup_u"})
    await db.suppliers.insert_one(dict(dok))
    return dok


async def _kirim(klien, kepala, data, dilihat=None, jalur="/api/suppliers/sup_u"):
    return await klien.patch(jalur, headers=kepala, json={"data": data, **({"dilihat": dilihat} if dilihat is not None else {})})


async def test_rekening_yang_baru_diganti_orang_lain_tidak_tertimpa(klien, db, orang):
    awal = await _pemasok(db)
    baru_a = {**awal["bank"], "account_no": "222"}
    r = await _kirim(klien, orang["a"], {"bank": baru_a}, {"bank": awal["bank"]})
    assert r.status_code == 200, r.text[:300]
    r = await _kirim(klien, orang["b"], {"bank": {**awal["bank"], "account_no": "333"}}, {"bank": awal["bank"]})
    assert r.status_code == 409, r.text[:300]
    d = r.json()["detail"]
    assert d["code"] == "ISIAN_USANG" and "Budi Satu" in d["message"] and "WIB" in d["message"], d
    assert [x["field"] for x in d["isian"]] == ["bank"] and d["terkini"]["bank"]["account_no"] == "222"
    assert "222" not in d["message"], "nilainya tidak ditulis di kalimat (bisa tersembunyi bagi pembacanya)"
    assert (await db.suppliers.find_one({"id": "sup_u"}))["bank"]["account_no"] == "222"


async def test_isian_lain_tidak_ikut_kembali(klien, db, orang):
    """Layar lama mengirim SELURUH isian; yang tidak diubah penyimpannya tidak boleh mengembalikan perubahan orang lain."""
    awal = await _pemasok(db)
    layar = {k: awal[k] for k in ("name", "phone", "notes", "payment_term_code", "bank")}
    r = await _kirim(klien, orang["a"], {"payment_term_code": "NET14"}, {"payment_term_code": "NET30"})
    assert r.status_code == 200, r.text[:300]
    r = await _kirim(klien, orang["b"], {**layar, "notes": "titip sampel"}, layar)
    assert r.status_code == 200, r.text[:300]
    dok = await db.suppliers.find_one({"id": "sup_u"})
    assert (dok["payment_term_code"], dok["notes"]) == ("NET14", "titip sampel")


async def test_nilai_sama_dari_dua_orang_bukan_bentrok(klien, db, orang):
    await _pemasok(db)
    for siapa in ("a", "b"):
        r = await _kirim(klien, orang[siapa], {"payment_term_code": "NET14"}, {"payment_term_code": "NET30"})
        assert r.status_code == 200, r.text[:300]


async def test_layar_lama_longgar_kecuali_uang(klien, db, orang):
    await _pemasok(db)
    assert (await _kirim(klien, orang["a"], {"notes": "tanpa penanda"})).status_code == 200
    for data in ({"payment_term_code": "NET14"}, {"bank": {"bank_name": "BCA", "account_no": "999", "account_name": "X"}}):
        r = await _kirim(klien, orang["a"], data)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "PENANDA_KURANG", r.text[:300]
        r = await _kirim(klien, orang["a"], data, {"notes": "tanpa penanda"})
        assert r.status_code == 409, "penanda yang tidak memuat isian uangnya sama saja dengan tanpa penanda"
    dok = await db.suppliers.find_one({"id": "sup_u"})
    assert (dok["payment_term_code"], dok["bank"]["account_no"]) == ("NET30", "111")
    # isian uang yang ikut terkirim tetapi nilainya memang masih sama tidak menghalangi klien lama
    r = await _kirim(klien, orang["a"], {"payment_term_code": "NET30", "bank": dok["bank"], "notes": "dua"})
    assert r.status_code == 200, r.text[:300]


async def test_dua_simpanan_bersamaan_satu_yang_masuk(klien, db, orang):
    await _pemasok(db)
    hasil = await asyncio.gather(*(_kirim(klien, orang[s], {"payment_term_code": t}, {"payment_term_code": "NET30"})
                                   for s, t in (("a", "NET14"), ("b", "NET60"))))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text[:200] for r in hasil]
    menang = next(t for r, t in zip(hasil, ("NET14", "NET60")) if r.status_code == 200)
    assert (await db.suppliers.find_one({"id": "sup_u"}))["payment_term_code"] == menang


async def test_harga_pemasok(klien, db, orang):
    await _pemasok(db)
    await db.supplier_price_lists.delete_one({"id": "spl_u"})
    await db.supplier_price_lists.insert_one({"id": "spl_u", "supplier_id": "sup_u", "entity_id": KSC, "price": 30_000.0, "status": "active",
                                              "notes": ""})
    jalur = "/api/supplier-price-list/spl_u"
    assert (await _kirim(klien, orang["a"], {"price": 31_000}, {"price": 30_000}, jalur)).status_code == 200
    r = await _kirim(klien, orang["b"], {"price": 29_000}, {"price": 30_000}, jalur)
    assert r.status_code == 409 and "Budi Satu" in r.json()["detail"]["message"], r.text[:300]
    assert (await _kirim(klien, orang["b"], {"price": 29_000}, jalur=jalur)).status_code == 409, "harga tanpa penanda ditolak"
    assert (await _kirim(klien, orang["b"], {"price": 29_000}, {"price": 31_000}, jalur)).status_code == 200


async def test_pengiriman(klien, db, orang):
    """Resinya punya pintu sendiri sejak C4 (`test_C4_ekspedisi.py`), jadi isian yang diperebutkan di sini catatannya."""
    await db.logistics_deliveries.delete_one({"id": "dlv_u"})
    await db.logistics_deliveries.insert_one({"id": "dlv_u", "number": "KSC/KRM-00001", "entity_id": KSC, "status": "planned", "mode": "expedition",
                                    "courier_name": "JNE", "tracking_no": "", "destination": "Jl. Lama 1", "notes": "", "timeline": [], "photos": []})
    layar = {"courier_name": "JNE", "destination": "Jl. Lama 1", "notes": ""}

    async def simpan(siapa, isi, dilihat):
        return await klien.patch("/api/logistics/deliveries/dlv_u", headers=orang[siapa], json={**isi, "dilihat": dilihat})
    r = await simpan("a", {**layar, "notes": "titip satpam"}, layar)
    assert r.status_code == 200, r.text[:300]
    r = await simpan("b", {**layar, "destination": "Jl. Baru 2"}, layar)
    assert r.status_code == 200, r.text[:300]
    dok = await db.logistics_deliveries.find_one({"id": "dlv_u"})
    assert (dok["notes"], dok["destination"]) == ("titip satpam", "Jl. Baru 2")
    r = await simpan("b", {**layar, "notes": "telepon dulu"}, layar)
    assert r.status_code == 409 and "Catatan" in r.json()["detail"]["message"] and "Budi Satu" in r.json()["detail"]["message"], r.text[:300]


async def test_pengiriman_berubah_keadaan_di_tengah_simpan(klien, db, orang, monkeypatch):
    """Gabungan dengan P1-B: isiannya masih sama, tetapi kirimannya keburu dibatalkan → tidak ikut tertulis."""
    from services import simpan_usang
    await db.logistics_deliveries.delete_one({"id": "dlv_t"})
    await db.logistics_deliveries.insert_one({"id": "dlv_t", "number": "KSC/KRM-00002", "entity_id": KSC, "status": "planned", "mode": "expedition",
                                              "courier_name": "JNE", "destination": "Jl. Lama 1", "notes": "", "timeline": [], "photos": []})
    asli = simpan_usang.periksa

    async def keburu_batal(*a, **k):
        await db.logistics_deliveries.update_one({"id": "dlv_t"}, {"$set": {"status": "cancelled"}})
        return await asli(*a, **k)
    monkeypatch.setattr(simpan_usang, "periksa", keburu_batal)
    r = await klien.patch("/api/logistics/deliveries/dlv_t", headers=orang["a"], json={"notes": "titip satpam", "dilihat": {"notes": ""}})
    assert r.status_code == 409 and "Muat ulang" in str(r.json()["detail"]), r.text[:300]
    dok = await db.logistics_deliveries.find_one({"id": "dlv_t"})
    assert (dok["status"], dok["notes"]) == ("cancelled", "")


@pytest.mark.parametrize("a, b, hasil", [
    (True, True, True), (True, False, False), (False, True, False), (False, False, True), (False, None, True), (True, None, False),
    (True, 1, True), (1, True, True), (True, "ya", False), ({"aktif": True, "n": 1}, {"aktif": True, "n": "1"}, True),
    ([True, False], [True, True], False)])
def test_sakelar_dibandingkan_apa_adanya(a, b, hasil):
    from services.simpan_usang import sama
    assert sama(a, b) is hasil


async def test_sakelar_bisa_dimatikan(klien, db, orang):
    """Menonaktifkan rekening: tidak ada orang lain yang mengubahnya, jadi tidak boleh ditolak "sudah diubah orang lain"."""
    await db.bank_accounts.delete_one({"id": "bank_u"})
    await db.bank_accounts.insert_one({"id": "bank_u", "entity_id": KSC, "code": "BCA-U", "name": "BCA Uji", "bank_name": "BCA", "account_number": "",
                                       "is_active": True, "show_on_documents": True, "notes": "", "currency": "IDR", "purposes": []})
    for isian in ("show_on_documents", "is_active"):
        r = await klien.patch("/api/bank-accounts/bank_u", headers=orang["a"], json={isian: False, "dilihat": {isian: True}})
        assert r.status_code == 200, r.text[:300]
        assert (await db.bank_accounts.find_one({"id": "bank_u"}))[isian] is False
    r = await klien.patch("/api/bank-accounts/bank_u", headers=orang["b"], json={"is_active": True, "dilihat": {"is_active": True}})
    assert r.status_code == 200, r.text[:300]
    assert (await db.bank_accounts.find_one({"id": "bank_u"}))["is_active"] is False, "yang tidak diubah penyimpannya tidak menghidupkan lagi"
