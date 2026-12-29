"""VP-2 — penjaga di sekitar pemindahan artikel, di aplikasi utuh: sakelarnya, kode singkat pemasok, kunci kelompok barang, dan dokumen yang lahir selagi atau sesudah
artikelnya dipindahkan.

    python -m pytest backend/tests_mem/test_VP2_sakelar_dan_kunci.py -n 0 -q
"""
import re

import pytest

from test_VP1_varian_pemasok import KF, ST, _artikel, _galat, _grade, _varian, _warna, master  # noqa: F401

pytestmark = pytest.mark.anyio
KUNCI = "katalog.pemasok_kedua"


async def _nyalakan(klien, h, *pt, **lain):
    return await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": KUNCI, "value": True, "scope_type": "entity", "scope_id": e, "reason": "uji pemasok kedua", **lain} for e in pt]})


@pytest.fixture
def dibuka(monkeypatch):
    """Keadaan sesudah VP-3 sampai VP-5 terpasang: status sakelarnya aktif."""
    import config_registry
    monkeypatch.setitem(config_registry.require(KUNCI), "status", "active")


async def _panjang(klien, h, db, kategori, pemasok, **kw):
    """Artikel berkode panjang di Kanda, lahir sebelum sakelarnya menyala."""
    await db.system_settings.update_one({"scope": KF}, {"$set": {KUNCI: False}})
    try:
        return await _artikel(klien, h, kategori, asal="lokal", supplier_id=pemasok, **kw)
    finally:
        await db.system_settings.update_one({"scope": KF}, {"$set": {KUNCI: True}})


# ─── sakelar ──────────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_sakelar_belum_bisa_dinyalakan(klien, kepala_admin, db, master):  # noqa: F811
    r = await _nyalakan(klien, kepala_admin, ST)
    assert r.status_code == 400 and "stoknya akan tercampur" in r.text, r.text
    assert not ((await db.system_settings.find_one({"scope": ST})) or {}).get("katalog")


async def test_sakelar_menunggu_artikelnya_dipindahkan(klien, kepala_admin, db, master, dibuka):  # noqa: F811
    from services import varian_pemasok_migrasi as vpm
    a = [await _artikel(klien, kepala_admin, "VP1 D", pt_pendaftar=ST, asal="lokal", supplier_id="sup_vp1_gst") for _ in range(2)]
    nama = (await db.business_entities.find_one({"id": ST}))["short_name"]
    r = await _nyalakan(klien, kepala_admin, ST)
    assert r.status_code == 400 and f"2 artikel {nama} masih berkode panjang" in r.text and "--terapkan" in r.text, r.text
    # Beberapa PT sekaligus: yang menahan disebut, dan tidak ada yang tersimpan.
    r = await _nyalakan(klien, kepala_admin, KF, ST)
    assert r.status_code == 400 and nama in r.text and not await db.config_values.count_documents({"key": KUNCI})
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{"key": KUNCI, "value": True, "scope_type": "global", "reason": "uji semua PT"}]})
    assert r.status_code == 400 and nama in r.text, r.text
    for t in a:
        await vpm.pindahkan(t["id"])
    r = await _nyalakan(klien, kepala_admin, ST, effective_from="2099-01-01")
    assert r.status_code == 400 and "dijadwalkan" in r.text, r.text
    r = await _nyalakan(klien, kepala_admin, ST)
    assert r.status_code == 200, r.text
    # Kartu pengaturannya menyebut keadaan artikel dan syarat kembali ke versi lama.
    r = await klien.get("/api/config/effective", headers=kepala_admin, params={"entity_id": ST})
    butir = next(x for x in r.json()["items"] if x["key"] == KUNCI)
    assert "2 artikel PT ini sudah berkode pendek" in butir["catatan"] and "--batalkan-semua" in butir["catatan"], butir
    await db.system_settings.update_one({"scope": ST}, {"$unset": {"katalog": ""}})
    await db.config_values.delete_many({"key": KUNCI})


# ─── kode singkat pemasok ─────────────────────────────────────────────────────────────────────────────────────────────

async def test_kode_pemasok_terkunci_walau_variannya_belum_lahir(klien, kepala_admin, db, master):  # noqa: F811
    from services import varian_pemasok_migrasi as vpm
    s = (await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru Satu", "kode_singkat": "PBS", "entity_id": KF})).json()
    t = await _panjang(klien, kepala_admin, db, "VP1 E", s["id"])
    assert (await vpm.pindahkan(t["id"]))["kode_baru"] + "-L-PBS" == t["sku_prefix"]
    r = await klien.patch(f"/api/suppliers/{s['id']}", headers=kepala_admin, json={"data": {"kode_singkat": "QQQ"}})
    assert r.status_code == 409 and _galat(r) == "KODE_SUDAH_DIPAKAI" and t["sku_prefix"] in r.text, r.text
    v = await _varian(klien, kepala_admin, t["id"])
    assert {k[:-6] for k in v} == {t["sku_prefix"]}


# ─── kunci kelompok ───────────────────────────────────────────────────────────────────────────────────────────────────

async def test_kunci_kelompok_satu_untuk_satu_warna(klien, kepala_admin, akun, sesi, db, master):  # noqa: F811
    """Isi barang satu warna yang diterima layar sales tidak berbeda selain id, sidik variannya, dan waktu."""
    from services import varian_pemasok_service as vps
    t = await _artikel(klien, kepala_admin, "VP1 A", axes=[_warna("HITAM", "MAUVE"), _grade("A", "B")])
    v = await _varian(klien, kepala_admin, t["id"], supplier_id="sup_vp1_gst")
    a, b = (v[f"{t['sku_prefix']}-L-GST-001-{m}"] for m in "AB")
    assert a["kelompok_jual"] == b["kelompok_jual"] == f"{t['id']}:001"
    assert [p["id"] for p in await vps.saudara_versi(a, {"_id": 0, "id": 1})] == [a["id"]], "di server versinya tetap per mutu"
    h = await sesi(await akun("sales", entitas=(KF,)), entitas=KF)
    for url in (f"/api/product-templates/{t['id']}", f"/api/products?template_id={t['id']}"):
        r = await klien.get(url, headers=h)
        isi = r.json()
        rows = isi if isinstance(isi, list) else isi.get("variants") or isi["items"]
        satu, dua = (next(x for x in rows if x["id"] == p["id"]) for p in (a, b))
        beda = {k for k in set(satu) | set(dua) if satu.get(k) != dua.get(k)} - {"id", "variant_key", "created_at", "updated_at"}
        assert not beda, (url, {k: (satu.get(k), dua.get(k)) for k in beda})


SEMUA_ATRIBUT = ("grade", "lot", "origin", "supplier")
#: Peran bawaan sales, dan enam peran kustom yang masing-masing tidak melihat sebagian atau semua atribut barang.
TERTUTUP = (("grade",), ("supplier",), ("lot",), ("origin",), ("grade", "supplier"), SEMUA_ATRIBUT)


def _kunci_di(isi, nama):
    """Berapa kali isian `nama` muncul di mana pun di jawaban ini."""
    if isinstance(isi, dict):
        return (nama in isi) + sum(_kunci_di(v, nama) for v in isi.values())
    return sum(_kunci_di(v, nama) for v in isi) if isinstance(isi, list) else 0


@pytest.fixture(scope="module")
async def sesi_tertutup(akun, sesi, peran_tanpa_acuan):
    out = [("sales", ("grade", "lot", "origin", "supplier"), await sesi(await akun("sales", entitas=(KF,)), entitas=KF))]
    for tutup in TERTUTUP:
        peran = await peran_tanpa_acuan({"product": ["view"], "inventory": ["view", "manual_in"], "audit": ["view"], "field_visibility": [a for a in SEMUA_ATRIBUT if a not in tutup]})
        out.append((peran, tutup, await sesi(await akun(peran, entitas=(KF,)), entitas=KF)))
    return out


async def test_kunci_varian_hanya_untuk_yang_berhak(klien, kepala_admin, db, master, sesi_tertutup):  # noqa: F811
    t = await _artikel(klien, kepala_admin, "VP1 A", axes=[_warna("HITAM"), _grade("A", "B")])
    a = list((await _varian(klien, kepala_admin, t["id"], supplier_id="sup_vp1_gst")).values())[0]
    # Satu perubahan supaya riwayatnya berisi barang ini. Dulu harganya; sejak PP-08 (A13) harga diganti di Harga per PT, bukan di kartu barang.
    r = await klien.patch(f"/api/products/{a['id']}", headers=kepala_admin, json={"data": {"gramasi": 175}, "dilihat": {"gramasi": a.get("gramasi")}})
    assert r.status_code == 200, r.text
    alamat = (f"/api/product-templates/{t['id']}", f"/api/product-templates/{t['id']}/summary", "/api/product-templates", "/api/products", f"/api/products?template_id={t['id']}",
              "/api/products?page=1&page_size=100", "/api/products/katalog", f"/api/products/{a['id']}", f"/api/products/{a['id']}/stock-breakdown", f"/api/audit-logs?q={a['id']}")
    for url in alamat:   # yang berhak tetap menerimanya; daftar artikel dan riwayat tidak pernah memuatnya, tetapi riwayatnya memang berisi barang ini
        r = await klien.get(url, headers=kepala_admin)
        assert bool(_kunci_di(r.json(), "variant_key")) == (url not in ("/api/product-templates", alamat[-1])), url
    assert "gramasi" in r.text and a["id"] in r.text, r.text
    for peran, tutup, h in sesi_tertutup:
        for url in alamat:
            r = await klien.get(url, headers=h)
            assert r.status_code in (200, 403), (peran, url, r.text)
            assert not _kunci_di(r.json(), "variant_key"), (tutup, url)


async def test_id_pemasok_hanya_untuk_yang_berhak(klien, kepala_admin, db, master, toko, sesi_tertutup):  # noqa: F811
    from services.config_resolver import set_value
    await set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KF, actor="uji", reason="uji barang masuk manual")
    await db.supplier_contracts.insert_one({"id": "ctr_vp2", "entity_id": KF, "status": "active", "contract_type": "purchase", "contract_number": "KTR-VP2", "partner_id": "sup_vp1_gst"})
    t, (hitam, _) = await _dengan_stok(klien, kepala_admin, db)
    isi = {"warehouse_id": "wh_vp2", "supplier_id": "sup_vp1_gst", "supplier_name": "Gistex", "note": "awal",
           "lines": [{"product_id": hitam["id"], "grade": "A", "lot": "L1", "unit": "meter", "lengths": [50.0]}]}
    admin = {**kepala_admin, "X-Entity-Id": KF}
    r = await klien.post("/api/inventory/manual-receipts", headers=admin, json=isi)
    assert r.status_code == 200, r.text
    bmm = r.json()
    alamat = ("/api/product-routes/step-options", "/api/inventory/manual-receipts", f"/api/inventory/manual-receipts/{bmm['id']}")
    for url in alamat:
        assert "sup_vp1_gst" in (await klien.get(url, headers=admin)).text, url
    for peran, tutup, h in sesi_tertutup:
        for url in alamat:
            r = await klien.get(url, headers=h)
            assert r.status_code == 200, (peran, url, r.text)
            assert ("sup_vp1_" in r.text) == ("supplier" not in tutup), (tutup, url)
        assert (await klien.get(alamat[1], headers=h)).json()["items"], "dokumennya sendiri tetap tampil"
    # Yang tidak melihat pemasoknya tetap bisa mengubah drafnya: pemasoknya tidak hilang, dan nama lain yang diketik tidak menempel ke pemasok lama.
    h = next(h for _, tutup, h in sesi_tertutup if tutup == ("supplier",))
    lihat = (await klien.get(alamat[2], headers=h)).json()
    baru = {**isi, "supplier_id": "", "supplier_name": lihat["supplier_name"], "note": "diubah"}
    r = await klien.put(alamat[2], headers=h, json=baru)
    simpan = await db.manual_receipts.find_one({"id": bmm["id"]})
    assert r.status_code == 200 and (simpan["supplier_id"], simpan["supplier_name"], simpan["note"]) == ("sup_vp1_gst", "Gistex", "diubah"), (r.text, simpan)
    r = await klien.put(alamat[2], headers=h, json={**baru, "supplier_name": "Toko Kain Lain"})
    simpan = await db.manual_receipts.find_one({"id": bmm["id"]})
    assert r.status_code == 200 and (simpan["supplier_id"], simpan["supplier_name"]) == ("", "Toko Kain Lain"), (r.text, simpan)
    await set_value("inventory.mode_adaptasi", False, scope_type="entity", scope_id=KF, actor="uji", reason="uji barang masuk manual selesai")


# ─── dokumen selagi dan sesudah dipindahkan ───────────────────────────────────────────────────────────────────────────

@pytest.fixture
async def toko(db):
    await db.customers.update_one({"id": "cus_vp2"}, {"$set": {"id": "cus_vp2", "name": "Toko VP2", "entity_id": KF, "status": "active", "addresses": [
        {"id": "adr_vp2", "label": "Utama", "city": "Bandung", "address": "Jl. Uji 2", "recipient_name": "Bu Uji", "phone": "081200000022"}]}}, upsert=True)
    await db.warehouses.update_one({"id": "wh_vp2"}, {"$set": {"id": "wh_vp2", "name": "Gudang VP2", "entity_id": KF, "city": "Bandung"}}, upsert=True)


async def _dengan_stok(klien, h, db):
    t = await _panjang(klien, h, db, "VP1 B", "sup_vp1_gst")
    v = await _varian(klien, h, t["id"])
    for i, p in enumerate(v.values()):
        await db.inventory_rolls.insert_many([{
            "id": f"roll_{p['id']}_{n}", "roll_no": f"R-{p['id'][-6:]}-{n}", "product_id": p["id"], "owner_entity_id": KF, "warehouse_id": "wh_vp2", "status": "available",
            "active_movement": None, "length_remaining": 50.0, "length_initial": 50.0, "grade": "A", "lot": f"L{i}", "unit": "meter"} for n in range(3)])
    return t, sorted(v.values(), key=lambda p: p["sku"])


async def _pesan(klien, h, p, jumlah=50):
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": "cus_vp2", "shipping_address_id": "adr_vp2", "entity_id": KF, "payment_term_code": "NET30", "tax_override": "non_ppn", "tax_override_reason": "uji VP2 tanpa PPN",
        "items": [{"product_id": p["id"], "quantity": jumlah, "unit": "meter"}]})
    assert r.status_code == 200, r.text
    return r.json()


async def test_pesanan_tersimpan_selagi_artikelnya_dipindahkan(klien, kepala_admin, db, master, toko, monkeypatch):  # noqa: F811
    """Pesanannya jadi dan stoknya dicadangkan; alatnya melihat stok berubah, mengembalikan artikelnya, dan jalan berikutnya menyelesaikan."""
    from services import varian_pemasok_migrasi as vpm
    t, (hitam, mauve) = await _dengan_stok(klien, kepala_admin, db)
    asli, so = vpm._langkah_b, []

    async def _ada_pesanan(tpl, batch):
        if not so:
            so.append(await _pesan(klien, kepala_admin, hitam))
        return await asli(tpl, batch)
    monkeypatch.setattr(vpm, "_langkah_b", _ada_pesanan)
    h = await vpm.terapkan([t["id"]], backup_ok=True)
    assert so and h["ringkasan"]["dipindahkan"] == 0 and [x["id"] for x in h["kembali"]] == [t["id"]] == [x["id"] for x in h["tertinggal"]], h
    kini = await db.product_templates.find_one({"id": t["id"]})
    assert kini["sku_prefix"] == t["sku_prefix"] and "pemasok" not in kini and "saga_lock" not in kini
    simpan = await db.sales_orders.find_one({"id": so[0]["id"]})
    assert [(b["product_id"], b["quantity"]) for b in simpan["items"]] == [(hitam["id"], 50)] and simpan["status"] not in ("cancelled", "draft")
    h = await vpm.terapkan([t["id"]], backup_ok=True)
    assert h["ringkasan"]["dipindahkan"] == 1 and not h["kembali"] and not h["berubah_di_luar"], h
    sesudah = await db.sales_orders.find_one({"id": so[0]["id"]})
    assert {k: v for k, v in sesudah.items() if k != "updated_at"} == {k: v for k, v in simpan.items() if k != "updated_at"}
    assert await db.inventory_rolls.count_documents({"product_id": hitam["id"], "status": {"$ne": "available"}}) == 1
    # Pesanan berikutnya, sesudah dipindahkan.
    lagi = await _pesan(klien, kepala_admin, mauve)
    assert lagi["items"][0]["product_id"] == mauve["id"]


async def test_po_baru_sesudah_dipindahkan(klien, kepala_admin, db, master, toko):  # noqa: F811
    from services import varian_pemasok_migrasi as vpm
    t, (hitam, _) = await _dengan_stok(klien, kepala_admin, db)
    await vpm.pindahkan(t["id"])
    isi = {"supplier_id": "sup_vp1_gst", "supplier": "Gistex", "warehouse_id": "wh_vp2", "entity_id": KF,
           "items": [{"product_id": hitam["id"], "quantity": 100, "unit": "meter", "price": 20000, "expected_grade": "A"}]}
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"id": r.json()["id"]})
    assert (po["items"][0]["product_id"], po["items"][0]["sku"], po["supplier_id"]) == (hitam["id"], hitam["sku"], "sup_vp1_gst")
    assert re.fullmatch(r"KF-VB\d{8}-L-GST-001-A", po["items"][0]["sku"])
    # Artikelnya tetap bisa dikembalikan: PO menyimpan kode varian, yang tidak pernah berubah.
    await vpm.balikkan(t["id"], backup_ok=True)
    assert (await db.purchase_orders.find_one({"id": po["id"]})) == po
