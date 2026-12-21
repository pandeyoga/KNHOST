"""KODE Task 0 — fondasi kode produk baru `KF-WV26000001-L-ABC-002` (spec `docs/superpowers/specs/2026-12-22-kode-produk-
baru-design.md` §5.1–§5.5, ruling R-11/R-14).

Yang diuji: master kode singkat PT (`business_entities.kode_produk`), kategori (`product_categories.kode2`), pemasok
(`suppliers.kode_singkat`); nomor urut artikel per (PT, kategori, tahun WIB) di `number_sequences`; penyusun, pengurai, dan
penyamaran kode; kunci kode singkat sesudah dipakai; migrasi isi awal; kunci visibilitas `supplier`.

Database tiruan tidak menguji balapan: 10 pembuat serentak ada di `backend/tests/test_bp_KODE0_urut_serentak.py`.
"""
import pytest

from services import kode_produk_service as kps

KANDA, KSC = "ent_kanda", "ent_ksc"
FLAG = "kode_produk_master_2026_12_22"
SUP_ABC, SUP_KOSONG, SUP_KOSONG2 = "sup_k0_abc", "sup_k0_kosong", "sup_k0_kosong2"
KATEGORI_UJI = [
    {"id": "cat_k0_wv", "code": "WOVEN", "name": "WOVEN"},
    {"id": "cat_k0_kn", "code": "KNITTING", "name": "KNITTING"},
    {"id": "cat_k0_pr", "code": "PRINTING", "name": "PRINTING"},
    {"id": "cat_k0_lain", "code": "LAIN-K0", "name": "Lain K0"},
    {"id": "cat_k0_dk", "code": "DIPAKAI-K0", "name": "Dipakai K0"},
]


@pytest.fixture(scope="module")
async def master(db):
    """Kategori & pemasok uji; migrasi isi awal dijalankan ulang supaya kategori WOVEN/KNITTING/PRINTING terisi."""
    import bootstrap
    awal = {e["id"]: e.get("kode_produk", "") async for e in db.business_entities.find({}, {"_id": 0})}
    flag_awal = await db.migrations.find_one({"id": FLAG}, {"_id": 0})
    for c in KATEGORI_UJI:
        await db.product_categories.insert_one({**c, "base_unit": "meter", "status": "active", "sort_order": 99})
    await db.suppliers.insert_many([
        {"id": SUP_ABC, "code": "SUP-K0001", "name": "Pemasok ABC", "kode_singkat": "ABC", "status": "active",
         "entity_id": KSC},
        {"id": SUP_KOSONG, "code": "SUP-K0002", "name": "Pemasok Tanpa Kode", "status": "active", "entity_id": KSC},
        {"id": SUP_KOSONG2, "code": "SUP-K0003", "name": "Pemasok Tanpa Kode Dua", "status": "active",
         "entity_id": KSC},
    ])
    await db.migrations.delete_one({"id": FLAG})
    await bootstrap.migrate_kode_produk_master_2026_12_22()
    cst = await db.business_entities.find_one({"doc_prefix": "CST"}, {"_id": 0})
    return {"awal": awal, "flag_awal": flag_awal, "cst": cst["id"]}


async def test_migrasi_isi_awal(db, master):
    import bootstrap
    # Proses awal aplikasi sudah menjalankan migrasi (flag tercatat) dan mengisi kode PT dari nama.
    assert master["flag_awal"], "migrasi kode_produk_master_2026_12_22 berjalan saat start"
    assert master["awal"][KANDA] == "KF" and master["awal"][KSC] == "ST" and master["awal"][master["cst"]] == "CS"

    async def keadaan():
        pt = {e["id"]: e.get("kode_produk", "") async for e in db.business_entities.find({}, {"_id": 0})}
        kat = {c["id"]: c.get("kode2", "") async for c in db.product_categories.find({}, {"_id": 0})}
        return pt, kat

    pt, kat = await keadaan()
    assert (pt[KANDA], pt[KSC], pt[master["cst"]]) == ("KF", "ST", "CS")
    assert (kat["cat_k0_wv"], kat["cat_k0_kn"], kat["cat_k0_pr"]) == ("WV", "KN", "PR")
    assert kat["cat_k0_lain"] == "" and kat["cat_k0_dk"] == ""
    assert all(v == "" for k, v in kat.items() if not k.startswith("cat_k0_")), "kategori lain dibiarkan kosong"
    # Idempoten: jalan ulang (flag ada) tidak menulis; tanpa flag pun tidak menimpa isi yang sudah ada.
    await bootstrap.migrate_kode_produk_master_2026_12_22()
    await db.migrations.delete_one({"id": FLAG})
    await bootstrap.migrate_kode_produk_master_2026_12_22()
    assert await keadaan() == (pt, kat)
    assert await db.migrations.count_documents({"id": FLAG}) == 1


async def test_artikel_pertama(master):
    kode = await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-22")
    assert kode == "KF-WV26000001-L-ABC"
    # Kategori dicari per NAMA tanpa peka huruf besar; asal tanpa peka huruf besar.
    kode2 = await kps.kode_artikel_baru(entity_id=KANDA, kategori="woven", asal="Lokal", supplier_id=SUP_ABC,
                                        tanggal="2026-12-22")
    assert kode2 == "KF-WV26000002-L-ABC"


async def test_urut_per_pt_kategori_tahun(master):
    assert await kps.kode_artikel_baru(entity_id=KSC, kategori="WOVEN", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-22") == "ST-WV26000001-L-ABC"
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="KNITTING", asal="impor", supplier_id=SUP_ABC,
                                       tanggal="2026-12-22") == "KF-KN26000001-I-ABC"
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="impor", supplier_id=SUP_ABC,
                                       tanggal="2026-12-22") == "KF-WV26000003-I-ABC"


async def test_batas_tahun_wib(db, master):
    # 31 Des 23.30 WIB = 16.30 UTC → tahun buku 2026; 1 Jan 00.10 WIB = 17.10 UTC → 2027, urut mulai lagi.
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="PRINTING", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-31T16:30:00Z") == "KF-PR26000001-L-ABC"
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="PRINTING", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-31T17:10:00Z") == "KF-PR27000001-L-ABC"
    seq = await db.number_sequences.find_one({"entity_id": KANDA, "doc_type": "ARTIKEL:PR27"}, {"_id": 0})
    assert seq and seq["last_no"] == 1


async def test_benih_dari_kode_baru_yang_ada(db, master):
    await db.number_sequences.delete_many({"entity_id": KANDA, "doc_type": "ARTIKEL:WV26"})
    await db.products.insert_many([
        {"id": "prod_k0_b1", "sku": "KF-WV26000041-L-ABC-001", "name": "Benih 41", "status": "active"},
        {"id": "prod_k0_b2", "sku": "KF-WV26000007-L-ABC-999", "name": "Benih warna 999", "status": "active"},
        {"id": "prod_k0_b3", "sku": "KF-WV25000077-L-ABC", "name": "Tahun lain", "status": "active"},
        {"id": "prod_k0_b4", "sku": "KF-KN26000090-L-ABC", "name": "Kategori lain", "status": "active"},
        {"id": "prod_k0_b5", "sku": "ST-WV26000080-L-ABC", "name": "PT lain", "status": "active"},
        {"id": "prod_k0_b6", "sku": "KNWVN0099-L-NVYX-XA-XX-XX", "name": "Format lama", "status": "active"},
        {"id": "prod_k0_b7", "sku": "TMP-0005000", "name": "Ekor angka", "status": "active"},
    ])
    await db.product_templates.insert_one({"id": "tpl_k0_b", "name": "Induk benih", "sku_prefix": "KF-WV26000030-L-ABC"})
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-22") == "KF-WV26000042-L-ABC"


async def test_pratinjau_tanpa_mengonsumsi(db, master):
    arg = dict(entity_id=KSC, kategori="KNITTING", asal="impor", supplier_id=SUP_ABC, tanggal="2026-12-22")
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN26000001-I-ABC"
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN26000001-I-ABC"
    assert not await db.number_sequences.find_one({"entity_id": KSC, "doc_type": "ARTIKEL:KN26"})
    assert await kps.kode_artikel_baru(**arg) == "ST-KN26000001-I-ABC"
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN26000002-I-ABC"


async def test_kode_varian():
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "A") == "KF-WV26000001-L-ABC-002"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2) == "KF-WV26000001-L-ABC-002"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "B") == "KF-WV26000001-L-ABC-002-B"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "A1") == "KF-WV26000001-L-ABC-002-A1"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 12, "bs") == "KF-WV26000001-L-ABC-012-BS"
    for salah in (("KNWVN0012", 1, "A"), ("KF-WV26000001-L-ABC-002", 3, "A"), ("KF-WV26000001-L-ABC", 0, "A"),
                  ("KF-WV26000001-L-ABC", 1000, "A"), ("KF-WV26000001-L-ABC", 1, "B KILO")):
        with pytest.raises(ValueError):
            kps.kode_varian(*salah)


async def test_nomor_warna_berikut(db, master):
    await db.product_templates.insert_one({"id": "tpl_k0_w", "name": "Induk warna", "sku_prefix": "KF-WV26000005-L-ABC"})
    assert await kps.nomor_warna_berikut("tpl_k0_w") == 1
    await db.products.insert_many([
        {"id": "prod_k0_w1", "template_id": "tpl_k0_w", "sku": "KF-WV26000005-L-ABC-001", "name": "W1"},
        {"id": "prod_k0_w3", "template_id": "tpl_k0_w", "sku": "KF-WV26000005-L-ABC-003-B", "name": "W3 B"},
        {"id": "prod_k0_wx", "template_id": "tpl_lain", "sku": "KF-WV26000006-L-ABC-009", "name": "Induk lain"},
    ])
    assert await kps.nomor_warna_berikut("tpl_k0_w") == 4


async def test_urai_dan_samarkan():
    d = kps.urai_kode("KF-WV26000001-L-ABC-002-B")
    assert d["sup"] == "ABC" and d["pt"] == "KF" and d["kat"] == "WV" and d["yy"] == "26"
    assert d["urut"] == "000001" and d["asal"] == "L" and d["warna"] == "002" and d["grade"] == "B"
    induk = kps.urai_kode("KF-WV26000001-L-ABC")
    assert induk["warna"] == "" and induk["grade"] == ""
    assert kps.urai_kode("KNWVN0012-L-NVYX-XA-XX-XX") is None
    assert kps.urai_kode("KF-WV26000001-X-ABC") is None and kps.urai_kode("") is None

    semua = {"origin", "supplier", "grade"}
    assert kps.samarkan_kode("KF-WV26000001-L-ABC-002", semua) == "KF-WV26000001-•-•••-002-••"
    assert kps.samarkan_kode("KF-WV26000001-L-ABC-002-B", semua) == "KF-WV26000001-•-•••-002-••"
    assert kps.samarkan_kode("KF-WV26000001-L-ABC-002-B", {"supplier"}) == "KF-WV26000001-L-•••-002-B"
    assert kps.samarkan_kode("KF-WV26000001-L-ABC-002", {"grade"}) == "KF-WV26000001-L-ABC-002-••"
    assert kps.samarkan_kode("KF-WV26000001-L-ABC", semua) == "KF-WV26000001-•-•••"
    assert kps.samarkan_kode("KF-WV26000001-L-ABC-002-B", set()) == "KF-WV26000001-L-ABC-002-B"
    # Format lama tetap lewat penyamaran lama.
    assert kps.samarkan_kode("KNWVN0012-L-NVYX-XA-XX-XX", {"origin", "grade", "lot"}) == "KNWVN0012-•-NVYX-••-XX-••"

    # Penyaring respons (field_visibility.redact) menyamarkan kode baru di teks mana pun dan membuang kunci pemasok.
    from services.field_visibility import redact
    sales = {"grade", "lot", "origin", "supplier"}
    out = redact({"id": "prod_x", "sku": "KF-WV26000001-L-ABC-002-B", "supplier": "Pemasok ABC",
                  "supplier_id": SUP_ABC, "note": "Ganti ke KF-WV26000001-L-ABC-002-B, lihat KNWVN0012-L-NVYX-XA-XX-XX"},
                 sales)
    assert out["sku"] == "KF-WV26000001-•-•••-002-••"
    assert "supplier" not in out and "supplier_id" not in out
    assert out["note"] == "Ganti ke KF-WV26000001-•-•••-002-••, lihat KNWVN0012-•-NVYX-••-XX-••"
    assert redact({"sku": "KF-WV26000001-L-ABC-002", "supplier": "X"}, {"grade"}) == \
        {"sku": "KF-WV26000001-L-ABC-002-••", "supplier": "X"}


async def test_kode_belum_lengkap(db, master):
    assert issubclass(kps.KodeBelumLengkap, ValueError)
    sebelum = await db.number_sequences.count_documents({})
    with pytest.raises(kps.KodeBelumLengkap) as e:
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_KOSONG,
                                    tanggal="2026-12-22")
    assert "Pemasok Tanpa Kode" in str(e.value)
    with pytest.raises(kps.KodeBelumLengkap):
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="Lain K0", asal="lokal", supplier_id=SUP_ABC)
    with pytest.raises(kps.KodeBelumLengkap):
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="Tidak Ada", asal="lokal", supplier_id=SUP_ABC)
    await db.business_entities.insert_one({"id": "ent_k0_kosong", "legal_name": "PT Uji Kosong K0",
                                           "short_name": "Kosong K0", "status": "active"})
    with pytest.raises(kps.KodeBelumLengkap) as e:
        await kps.kode_pt("ent_k0_kosong")
    assert str(e.value).startswith("Kode produk PT")
    for asal in ("", "X", "local"):
        with pytest.raises(ValueError):
            await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal=asal, supplier_id=SUP_ABC)
    with pytest.raises(ValueError, match="Asal wajib Lokal atau Impor"):
        kps.kode_asal("")
    assert kps.kode_asal("lokal") == "L" and kps.kode_asal("IMPOR") == "I"
    assert await db.number_sequences.count_documents({}) == sebelum, "isian kurang tidak mengonsumsi nomor"


def _kode_galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


async def test_kunci_sesudah_dipakai(klien, kepala_admin, db, master):
    # Kategori WV (dipakai kode KF-WV…/ST-WV…), pemasok ABC, PT KF sudah dipakai kode artikel di uji sebelumnya.
    r = await klien.patch("/api/product-categories/cat_k0_wv", headers=kepala_admin, json={"data": {"kode2": "WX"}})
    assert r.status_code == 409 and _kode_galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert "WV" in r.json()["detail"]["message"]
    assert (await db.product_categories.find_one({"id": "cat_k0_wv"}))["kode2"] == "WV"
    # Nilai sama = bukan perubahan → boleh (isian lain tetap tersimpan).
    r = await klien.patch("/api/product-categories/cat_k0_wv", headers=kepala_admin,
                          json={"data": {"kode2": "WV", "description": "Tenun"}})
    assert r.status_code == 200, r.text
    # Dipakai hanya lewat teks kode (tanpa penghitung): induk ber-kode DK.
    await klien.patch("/api/product-categories/cat_k0_dk", headers=kepala_admin, json={"data": {"kode2": "DK"}})
    await db.product_templates.insert_one({"id": "tpl_k0_dk", "name": "Induk DK", "sku_prefix": "ST-DK26000005-I-QQ9"})
    r = await klien.patch("/api/product-categories/cat_k0_dk", headers=kepala_admin, json={"data": {"kode2": "DL"}})
    assert r.status_code == 409 and _kode_galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    # Belum dipakai → boleh diubah berulang.
    for k in ("LN", "LM"):
        r = await klien.patch("/api/product-categories/cat_k0_lain", headers=kepala_admin, json={"data": {"kode2": k}})
        assert r.status_code == 200 and r.json()["kode2"] == k, r.text

    r = await klien.patch(f"/api/suppliers/{SUP_ABC}", headers=kepala_admin, json={"data": {"kode_singkat": "ABD"}})
    assert r.status_code == 409 and _kode_galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert (await db.suppliers.find_one({"id": SUP_ABC}))["kode_singkat"] == "ABC"
    r = await klien.patch(f"/api/suppliers/{SUP_KOSONG}", headers=kepala_admin, json={"data": {"kode_singkat": "xy1"}})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "XY1", r.text
    r = await klien.patch(f"/api/suppliers/{SUP_KOSONG}", headers=kepala_admin, json={"data": {"kode_singkat": "XY2"}})
    assert r.status_code == 200, r.text

    r = await klien.patch(f"/api/entities/{KANDA}", headers=kepala_admin, json={"data": {"kode_produk": "KX"}})
    assert r.status_code == 409 and _kode_galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert (await db.business_entities.find_one({"id": KANDA}))["kode_produk"] == "KF"
    cst = master["cst"]
    r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": "ct"}})
    assert r.status_code == 200 and r.json()["kode_produk"] == "CT", r.text
    r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": "CS"}})
    assert r.status_code == 200 and r.json()["kode_produk"] == "CS", r.text
    # Kunci awalan dokumen PT tidak ikut terkunci oleh penghitung nomor artikel.
    from services.entity_lifecycle_service import first_issued_document
    await db.number_sequences.insert_one({"entity_id": "ent_k0_kosong", "doc_type": "ARTIKEL:WV26", "last_no": 3})
    assert await first_issued_document("ent_k0_kosong") is None


async def test_validasi_format_master(klien, kepala_admin, db, master):
    for salah in ("W1", "WVX", "W", "W-"):
        r = await klien.patch("/api/product-categories/cat_k0_lain", headers=kepala_admin,
                              json={"data": {"kode2": salah}})
        assert r.status_code == 400, (salah, r.text)
    r = await klien.patch("/api/product-categories/cat_k0_lain", headers=kepala_admin, json={"data": {"kode2": "WV"}})
    assert r.status_code == 409, r.text
    r = await klien.post("/api/product-categories", headers=kepala_admin,
                         json={"name": "Baru K0", "kode2": "w1"})
    assert r.status_code == 400, r.text
    r = await klien.post("/api/product-categories", headers=kepala_admin, json={"name": "Baru K0", "kode2": "kn"})
    assert r.status_code == 409, r.text
    r = await klien.post("/api/product-categories", headers=kepala_admin, json={"name": "Baru K0", "kode2": "bk"})
    assert r.status_code == 200 and r.json()["kode2"] == "BK", r.text

    for salah in ("AB", "ABCD", "A-C", "AB "):
        r = await klien.patch(f"/api/suppliers/{SUP_KOSONG2}", headers=kepala_admin,
                              json={"data": {"kode_singkat": salah}})
        assert r.status_code == 400, (salah, r.text)
    r = await klien.patch(f"/api/suppliers/{SUP_KOSONG2}", headers=kepala_admin, json={"data": {"kode_singkat": "abc"}})
    assert r.status_code == 409, r.text
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru K0", "kode_singkat": "Q1"})
    assert r.status_code == 400, r.text
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru K0", "kode_singkat": "ABC"})
    assert r.status_code == 409, r.text
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": "Pemasok Baru K0", "kode_singkat": "q01"})
    assert r.status_code == 200 and r.json()["kode_singkat"] == "Q01", r.text

    cst = master["cst"]
    for salah in ("K1", "KFX", "K"):
        r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": salah}})
        assert r.status_code == 400, (salah, r.text)
    r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": "kf"}})
    assert r.status_code == 409, r.text
    assert (await db.business_entities.find_one({"id": cst}))["kode_produk"] == "CS"


async def test_migrasi_izin_pemasok_ikut_asal(db):
    """Matriks tersimpan sebelum KODE: peran yang melihat asal barang (bawaan maupun kustom) mendapat `supplier`; peran
    tanpa asal tidak; pencabutan Admin sesudahnya tidak dihidupkan lagi oleh `sync_permission_modules`."""
    import bootstrap
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert kps.MIGRASI_IZIN_ID in rec["migrations_applied"], "berjalan saat start"
    assert "supplier" in rec["matrix"]["sales_admin"]["field_visibility"]
    assert "field_visibility" not in rec["matrix"]["sales"]
    matrix = rec["matrix"]
    matrix["warehouse"]["field_visibility"] = ["grade", "lot", "origin"]
    matrix["cr_k0_asal"] = {"field_visibility": ["origin"], "product": ["view"]}
    matrix["cr_k0_lot"] = {"field_visibility": ["lot"], "product": ["view"]}
    matrix["finance"]["field_visibility"] = ["grade", "lot"]   # asal dicabut Admin
    applied = rec["defaults_applied"]
    for r in applied:
        if "field_visibility" in applied[r]:
            applied[r]["field_visibility"] = [a for a in applied[r]["field_visibility"] if a != "supplier"]
    await db.permission_settings.update_one({"id": "default"}, {
        "$set": {"matrix": matrix, "defaults_applied": applied},
        "$pull": {"migrations_applied": kps.MIGRASI_IZIN_ID}})
    await db.custom_roles.insert_one({"id": "cr_k0_asal", "label": "Uji K0 asal", "levels": {},
                                      "pending_defaults": {"field_visibility": ["supplier"]}})
    hasil = await kps.migrasi_izin_pemasok()
    assert sorted(hasil["diberi"]) == ["cr_k0_asal", "warehouse"]
    await bootstrap.sync_permission_modules()
    m = (await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))["matrix"]
    assert m["warehouse"]["field_visibility"] == ["grade", "lot", "origin", "supplier"]
    assert m["cr_k0_asal"]["field_visibility"] == ["origin", "supplier"]
    assert m["cr_k0_lot"]["field_visibility"] == ["lot"]
    assert m["finance"]["field_visibility"] == ["grade", "lot"], "asal dicabut → pemasok tidak ditambahkan sync"
    cr = await db.custom_roles.find_one({"id": "cr_k0_asal"}, {"_id": 0})
    assert cr["pending_defaults"] == {}
    assert (await kps.migrasi_izin_pemasok())["diberi"] == [], "sekali jalan"


async def test_visibilitas_supplier(klien, akun, sesi, db, master):
    await db.products.insert_one({
        "id": "prod_k0_vis", "sku": "KF-WV26000042-L-ABC-001", "name": "Kain Uji K0 Hitam", "category": "WOVEN",
        "supplier": "Pemasok ABC", "supplier_id": SUP_ABC, "grade": "A", "status": "active", "base_unit": "meter",
        "price": 1000})

    def kunci(o, out=None):
        out = set() if out is None else out
        if isinstance(o, dict):
            for k, v in o.items():
                out.add(k)
                kunci(v, out)
        elif isinstance(o, list):
            for v in o:
                kunci(v, out)
        return out

    h_sales = await sesi(await akun("sales"))
    r = await klien.get("/api/products/prod_k0_vis", headers=h_sales)
    assert r.status_code == 200, r.text
    assert not {"supplier", "supplier_id"} & kunci(r.json()), r.json()
    assert r.json()["sku"] == "KF-WV26000042-•-•••-001-••"
    assert "ABC" not in r.text and "Pemasok ABC" not in r.text
    assert "supplier" in r.headers.get("x-kn-fields-hidden", "").split(",")

    h_sa = await sesi(await akun("sales_admin"))
    r = await klien.get("/api/products/prod_k0_vis", headers=h_sa)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["supplier"] == "Pemasok ABC" and j["supplier_id"] == SUP_ABC and j["sku"] == "KF-WV26000042-L-ABC-001"
