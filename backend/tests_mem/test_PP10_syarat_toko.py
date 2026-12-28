"""PP-10 — cara bayar dan PPN toko dibaca di semua pesanan: ubah kartu tokonya, lalu buat pesanan dari tiap pintu."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_bsk import produk, roll, uid
from pembantu_plg import pelanggan
from services import cara_bayar_toko as cbt, pricelist_service as pls

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _kartu(cara, hari=30, dp=0, boleh=None, kali=0):
    return {"allowed_methods": boleh or [cara], "default_method": cara, "term_days": hari, "dp_percent": dp, "installment_count": kali}


@pytest.fixture
async def dunia(klien, db, kepala_admin, akun, sesi):
    pid = await produk(db, "Kain Syarat")
    await db.products.update_one({"id": pid}, {"$set": {"price": 20_000, "status": "active", "lifecycle": "produksi"}})
    await db.business_entities.update_one({"id": KSC}, {"$set": {"default_tax_mode": "ppn"}})
    await roll(db, KSC, length=900.0, product_id=pid)
    h_asm = await sesi((await akun("sales_admin", entitas=(KSC,)))["email"], entitas=KSC)

    class Dunia:
        h, asm, barang = kepala_admin, h_asm, pid

        async def toko(self, kartu=None, **kw):
            return await pelanggan(db, nama=f"Toko {uid('x')[-4:]}", **({"payment_profile": kartu} if kartu else {}), **kw)

        async def kredit(self, cus, *izin, bawaan=""):
            await db.customer_credit_profiles.insert_one({"id": uid("ccp"), "customer_id": cus["id"], "entity_id": KSC, "limit_mode": "ikut_pt", "credit_limit": None,
                                                          "allowed_term_codes": list(izin), "default_term_code": bawaan, "credit_status": "normal", "version": 1})

        async def pesan(self, cus, header=None, **lain):
            return await klien.post("/api/sales-orders", headers=header or self.h, json={
                "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "items": [{"product_id": pid, "quantity": 10, "unit": "yard"}], **lain})

        async def bs(self, cus):
            i = await produk(db, "Kain BS", grade="BS")
            await db.products.update_one({"id": i}, {"$set": {"price": 5_000, "status": "active", "lifecycle": "produksi"}})
            await db.customer_grade_rules.update_one({"customer_id": cus["id"]}, {"$set": {"id": uid("cgr"), "customer_id": cus["id"], "accept_bs": True}}, upsert=True)
            r = await roll(db, KSC, grade="BS", length=10.0, product_id=i)
            return await klien.post("/api/sales-orders", headers=self.h, json={
                "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "quality_class": "bs",
                "items": [{"product_id": i, "quantity": 10, "unit": "yard", "purchase_mode": "roll", "roll_lines": [{"roll_id": r["id"], "take_qty": 0}], "rounding_choice": "exact_whole", "target_quantity": 10}]})

        async def khusus(self, cus, header=None, **lain):
            return await klien.post("/api/special-orders", headers=header or self.h, json={
                "customer_id": cus["id"], "entity_id": KSC, "title": "Motif khusus", "expected_delivery": "2031-01-01",
                "custom_item": {"description": "Kain motif", "quantity": 10, "unit": "yard", "target_price": 30_000}, **lain})
    return Dunia()


# ─── PG-048, 060, 024 ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kartu,kode", [
    (_kartu("tunai"), "CASH"), (_kartu("tempo", 14), "NET14"), (_kartu("dp", 14, 50), "DP50"), (_kartu("bertahap", kali=3), "INST3"), (_kartu("tempo", 30), "NET30"),
    (_kartu("tempo", 30, boleh=["tunai"]), "CASH")])
async def test_termin_dari_kartu_toko_di_tiap_pintu(dunia, kartu, kode):
    cus = await dunia.toko(kartu)
    for nama, r in (("checkout", await dunia.pesan(cus)), ("bs", await dunia.bs(cus)), ("sample", await dunia.pesan(cus, order_type="sample", sample_billing="paid", items=[
            {"product_id": dunia.barang, "quantity": 2, "unit": "yard"}]))):
        assert r.status_code == 200, (nama, r.text)
        assert (r.json()["payment_term_code"], r.json()["payment_term_source"]) == (kode, "kartu_toko"), nama
    r = await dunia.khusus(cus)
    assert r.status_code == 200 and (r.json()["payment_term_code"], r.json()["payment_term_source"]) == (kode, "kartu_toko"), r.text


async def test_kartu_kosong_dan_tidak_ada_yang_cocok_disebut(dunia):
    r = (await dunia.pesan(await dunia.toko())).json()
    assert (r["payment_term_code"], r["payment_term_source"]) == ("NET30", "pt") and "belum menyebut cara bayar" in r["payment_term_note"], r["payment_term_note"]
    r = (await dunia.pesan(await dunia.toko(_kartu("tempo", 45)))).json()
    assert (r["payment_term_code"], r["payment_term_source"]) == ("NET30", "pt") and "tempo 45 hari" in r["payment_term_note"], "tidak ditebak diam-diam"


async def test_urutan_kredit_lalu_kartu_dan_yang_diizinkan(dunia, klien):
    a = await dunia.toko(_kartu("tempo", 14))
    await dunia.kredit(a, bawaan="NET7")                                     # PG-060 — bawaan tanpa daftar izin
    assert (await dunia.pesan(a)).json()["payment_term_code"] == "NET7"
    b = await dunia.toko(_kartu("tempo", 14))
    await dunia.kredit(b, "CBD", "DP50")
    r = (await dunia.pesan(b)).json()
    assert (r["payment_term_code"], r["payment_term_source"]) == ("CBD", "izin_kredit") and r["payment_term_note"], r
    assert (await dunia.pesan(b, payment_term_code="NET30")).status_code == 400, "yang menolak tetap daftar izinnya"
    d = (await klien.get(f"/api/customers/{b['id']}/syarat-pesanan", headers=dunia.h, params={"entity_id": KSC})).json()
    assert [t["code"] for t in d["pilihan"]] == ["CBD", "DP50"] or {t["code"] for t in d["pilihan"]} == {"CBD", "DP50"}
    c = await dunia.toko(_kartu("tunai"))
    d = (await klien.get(f"/api/customers/{c['id']}/syarat-pesanan", headers=dunia.h, params={"entity_id": KSC})).json()
    assert d["termin"]["code"] == "CASH" and "tidak membolehkan tempo" in next(t for t in d["pilihan"] if t["code"] == "NET30")["peringatan"]


async def test_kartu_diubah_pesanan_lama_tetap(dunia, db):
    cus = await dunia.toko(_kartu("tempo", 14))
    lama = (await dunia.pesan(cus)).json()
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"payment_profile": _kartu("tunai"), "tax_profile": {"tanpa_ppn": True, "tanpa_ppn_alasan": "kawasan berikat"}}})
    d = await db.sales_orders.find_one({"id": lama["id"]})
    assert (d["payment_term_code"], d["payment_term_days"], d["tax_override"], d["ppn_amount"]) == ("NET14", 14, "", lama["ppn_amount"]) and d["ppn_amount"] > 0
    baru = (await dunia.pesan(cus)).json()
    assert (baru["payment_term_code"], baru["tax_override"], baru["ppn_amount"]) == ("CASH", "non_ppn", 0)


# ─── PG-1261 ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_tanpa_ppn_dari_kartu_toko_di_tiap_pintu(dunia, klien, db):
    cus = await dunia.toko(_kartu("tempo", 30))
    alamat = f"/api/customers/{cus['id']}"
    isi = {"tax_profile": {"tanpa_ppn": True, "tanpa_ppn_alasan": "kawasan berikat Cikarang"}}
    r = await klien.patch(alamat, headers=dunia.asm, json={"data": isi})
    assert r.status_code == 403, "hanya pemegang izin pesanan tanpa PPN"
    r = await klien.patch(alamat, headers=dunia.h, json={"data": {"tax_profile": {"tanpa_ppn": True, "tanpa_ppn_alasan": "ya"}}})
    assert r.status_code == 400, r.text
    assert (await klien.patch(alamat, headers=dunia.h, json={"data": isi})).status_code == 200
    # Admin Sales tanpa izin itu tetap bisa membuatkan pesanannya
    for nama, r in (("checkout", await dunia.pesan(cus, dunia.asm)), ("bs", await dunia.bs(cus)), ("sample", await dunia.pesan(cus, order_type="sample", sample_billing="paid", items=[
            {"product_id": dunia.barang, "quantity": 2, "unit": "yard"}])), ("khusus", await dunia.khusus(cus, dunia.asm))):
        assert r.status_code == 200, (nama, r.text)
        d = r.json()
        assert (d["tax_override"], d["tax_source"]) == ("non_ppn", "kartu_toko") and "kawasan berikat" in d["tax_override_reason"], nama
        assert nama == "khusus" or (d["ppn_amount"] == 0 and d["grand_total"] == d["net_subtotal"]), nama
    assert (await dunia.pesan(cus, dunia.asm, tax_override="ppn")).status_code == 403
    r = await dunia.pesan(cus, tax_override="ppn")
    assert r.json()["ppn_amount"] > 0 and r.json()["tax_source"] == "pesanan"
    # Admin Sales mengubah isian lain di kartu: tandanya tidak ikut lepas dan tidak ditolak
    r = await klien.patch(alamat, headers=dunia.asm, json={"data": {"tax_profile": {**isi["tax_profile"], "tax_name": "PT Berikat"}}})
    assert r.status_code == 200 and (await db.customers.find_one({"id": cus["id"]}))["tax_profile"]["tanpa_ppn"], r.text


async def test_ppn_diubah_lewat_ubah_pesanan(dunia, klien, db):
    so = (await dunia.pesan(await dunia.toko(_kartu("tempo", 30)))).json()
    alamat = f"/api/sales-orders/{so['id']}"
    k = (await klien.get(f"{alamat}/change-context", headers=dunia.h)).json()
    assert k["can"]["tax"] and k["order"]["tax_override"] == ""
    r = await klien.post(f"{alamat}/change-preview", headers=dunia.asm, json={"header": {"tax_override": "non_ppn", "tax_override_reason": "kawasan berikat Cikarang"}})
    assert r.status_code == 403, r.text
    r = await klien.post(f"{alamat}/change-preview", headers=dunia.h, json={"header": {"tax_override": "non_ppn", "tax_override_reason": "x"}})
    assert r.status_code == 400 and "Alasan" in r.text
    r = await klien.post(f"{alamat}/changes", headers={**dunia.h, "Idempotency-Key": uid("k")}, json={"header": {"tax_override": "non_ppn", "tax_override_reason": "kawasan berikat Cikarang"}})
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending_approval":
        assert (await db.sales_orders.find_one({"id": so["id"]}))["ppn_amount"] == so["ppn_amount"], "belum disetujui: belum berubah"
        from services import amendment_service as amd
        await amd.decide(r.json()["id"], "approve", {"id": "usr_lain", "name": "Manajer Lain", "role": "admin"}, "ok")
    d = await db.sales_orders.find_one({"id": so["id"]})
    assert (d["tax_override"], d["ppn_amount"], d["grand_total"], d["tax_source"]) == ("non_ppn", 0, so["net_subtotal"], "pesanan"), {k: d.get(k) for k in ("tax_override", "ppn_amount", "grand_total")}
    assert d["tax_override_reason"] == "kawasan berikat Cikarang" and d["tax_override_by"]


# ─── PG-005, 023, C06 ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_pesanan_khusus_memakai_termin_yang_diizinkan(dunia):
    cus = await dunia.toko(_kartu("tempo", 30))
    await dunia.kredit(cus, "CBD")
    r = (await dunia.khusus(cus)).json()
    assert r["payment_term_code"] == "CBD" and r["syarat_bayar"]["kredit"]["tertahan"] is False
    r = await dunia.khusus(cus, payment_term_code="NET30")
    assert r.status_code == 400 and "tidak diizinkan" in r.json()["detail"], r.text


async def test_uang_muka_pesanan_khusus_per_pt_dan_pelanggan(dunia, klien):
    async def atur(nilai, tipe, i):
        r = await klien.put("/api/config/values", headers=dunia.h, json={"items": [{"key": cbt.KUNCI_UANG_MUKA, "value": nilai, "scope_type": tipe, "scope_id": i, "reason": "uji C06"}]})
        assert r.status_code == 200, r.text
    a, b, c = await dunia.toko(_kartu("tempo", 30)), await dunia.toko(_kartu("tempo", 30)), await dunia.toko(_kartu("tunai"))
    await atur(50, "entity", KSC)
    try:
        await atur(0, "customer", b["id"])
        r = (await dunia.khusus(a)).json()
        assert (r["payment_term_code"], r["payment_term_source"], r["syarat_bayar"]["uang_muka_wajib"]) == ("DP50", "uang_muka_khusus", 50), r
        assert (await dunia.khusus(b)).json()["payment_term_code"] == "NET30", "pelanggan ini tidak wajib"
        assert (await dunia.pesan(a)).json()["payment_term_code"] == "NET30", "hanya untuk pesanan khusus"
        r = await dunia.khusus(a, payment_term_code="NET30")
        assert r.status_code == 400 and r.json()["detail"]["code"] == "UANG_MUKA_WAJIB", r.text
        assert (await dunia.khusus(c)).json()["payment_term_code"] in ("DP50", "CBD")
    finally:
        await atur(0, "entity", KSC)


async def test_kunci_harga_ditahan_sebelum_terkunci(dunia, db):
    from services import special_order_bayar as bayar
    cus = await dunia.toko(_kartu("tempo", 30))
    od = (await dunia.khusus(cus)).json()
    await db.customer_credit_profiles.insert_one({"id": uid("ccp"), "customer_id": cus["id"], "entity_id": KSC, "limit_mode": "ikut_pt", "credit_limit": None, "allowed_term_codes": ["CBD"],
                                                  "default_term_code": "", "credit_status": "normal", "version": 1})
    with pytest.raises(Exception) as e:
        await bayar.periksa_kunci(od, 300_000)
    assert e.value.status_code == 409 and "Ganti terminnya" in e.value.detail["message"]
    await db.customer_credit_profiles.update_one({"customer_id": cus["id"]}, {"$set": {"allowed_term_codes": [], "credit_status": "blokir_manual", "block_reason": "macet"}})
    assert (await bayar.keadaan(od))["kredit"] == {"tertahan": True, "sebab": "Pelanggan sedang diblokir."}, "PG-023: terlihat sejak dibuat"
    with pytest.raises(Exception) as e:
        await bayar.periksa_kunci(od, 300_000)
    assert e.value.detail["code"] == "KREDIT_TERTAHAN" and "Rp" not in e.value.detail["message"]


async def test_termin_khusus_ikut_ke_pesanan_penjualannya(dunia, klien, db):
    cus = await dunia.toko(_kartu("dp", 14, 50))
    od = (await dunia.khusus(cus, tax_override="non_ppn", tax_override_reason="kawasan berikat Cikarang")).json()
    r = await klien.put(f"/api/special-orders/{od['id']}/syarat-bayar", headers=dunia.h, json={"payment_term_code": "CBD"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENANDA_KURANG", "layar lama tidak menimpa diam-diam"
    r = await klien.put(f"/api/special-orders/{od['id']}/syarat-bayar", headers=dunia.asm, json={"payment_term_code": "CBD", "dilihat": {"payment_term_code": "DP50"}})
    assert r.status_code == 200 and (r.json()["payment_term_code"], r.json()["tax_override"]) == ("CBD", "non_ppn"), "PPN yang tidak disentuh tetap"
    r = await klien.put(f"/api/special-orders/{od['id']}/syarat-bayar", headers=dunia.h, json={"payment_term_code": "CASH", "dilihat": {"payment_term_code": "DP50"}})
    assert r.status_code == 409, "orang lain sudah menggantinya"
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"status": "confirmed"}})
    r = await klien.post(f"/api/special-orders/{od['id']}/convert-to-so", headers=dunia.asm, json={})
    assert r.status_code == 200, r.text
    so = r.json()["sales_order"]
    assert (so["payment_term_code"], so["tax_override"], so["ppn_amount"], so["tax_source"]) == ("CBD", "non_ppn", 0, "pesanan"), so
    r = await klien.put(f"/api/special-orders/{od['id']}/syarat-bayar", headers=dunia.h, json={"payment_term_code": "NET30", "dilihat": {"payment_term_code": "CBD"}})
    assert r.status_code == 409 and "Ubah pesanan" in r.text, "sesudah pesanannya lahir: lewat Ubah pesanan"


async def test_pt_bukan_pkp_tidak_membaca_tandanya():
    assert await pls.pt_aktif()
    assert cbt.dari_kartu(None, [])["termin"] is None and cbt.di_luar_kartu({}, {"type": "credit"}) == ""
