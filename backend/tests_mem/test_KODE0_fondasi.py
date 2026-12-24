"""KODE Task 0 — fondasi kode produk baru `KF-WV26000001-L-ABC-002` (spec `docs/superpowers/specs/2026-12-22-kode-produk-
baru-design.md` §5.1–§5.5, ruling R-11/R-14).

Yang diuji: master kode singkat PT (`business_entities.kode_produk`), kategori (`product_categories.kode2`), pemasok
(`suppliers.kode_singkat`); nomor urut artikel per (PT, kategori, tahun WIB) di `number_sequences`; penyusun, pengurai, dan
penyamaran kode; kunci kode singkat sesudah dipakai; migrasi isi awal; kunci visibilitas `supplier` (hanya data
produk/katalog; dokumen pembelian & keuangan tetap memuat pemasok).

Tiap uji berdiri sendiri (tidak bergantung urutan): ruang nomor (PT, kategori, tahun) dipisah per uji, data yang memengaruhi
benih dibersihkan oleh ujinya sendiri. Database tiruan tidak menguji balapan: 10 pembuat serentak ada di
`backend/tests/test_bp_KODE0_urut_serentak.py`.
"""
import datetime

import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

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
    {"id": "cat_k0_tanpa", "code": "TANPA-K0", "name": "Tanpa Kode K0"},
    {"id": "cat_k0_ren", "code": "REN-K0", "name": "Ren K0"},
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


class _Koleksi:
    """Koleksi tiruan untuk memaksa `DuplicateKeyError` (database tiruan tidak menegakkan indeks unik parsial)."""

    def __init__(self, asli, metode: str, pesan: str):
        self._asli, self._metode, self._pesan = asli, metode, pesan

    def __getattr__(self, nama):
        if nama == self._metode:
            async def gagal(*a, **k):
                raise DuplicateKeyError(self._pesan)
            return gagal
        return getattr(self._asli, nama)


class _Db:
    def __init__(self, asli, koleksi: str, metode: str, pesan: str):
        self._asli, self._koleksi, self._metode, self._pesan = asli, koleksi, metode, pesan

    def __getattr__(self, nama):
        c = getattr(self._asli, nama)
        return _Koleksi(c, self._metode, self._pesan) if nama == self._koleksi else c

    def __getitem__(self, nama):
        return getattr(self, nama)


async def test_migrasi_isi_awal(db, master):
    import bootstrap
    # Proses awal aplikasi sudah menjalankan migrasi (flag tercatat) dan mengisi kode PT dari nama.
    assert master["flag_awal"], "migrasi kode_produk_master_2026_12_22 berjalan saat start"
    assert master["awal"][KANDA] == "KF" and master["awal"][KSC] == "ST" and master["awal"][master["cst"]] == "CT"

    async def keadaan():
        pt = {e["id"]: e.get("kode_produk", "") async for e in db.business_entities.find({}, {"_id": 0})}
        kat = {c["id"]: c.get("kode2", "") async for c in db.product_categories.find({}, {"_id": 0})}
        return pt, kat

    pt, kat = await keadaan()
    assert (pt[KANDA], pt[KSC], pt[master["cst"]]) == ("KF", "ST", "CT")
    assert (kat["cat_k0_wv"], kat["cat_k0_kn"], kat["cat_k0_pr"]) == ("WV", "KN", "PR")
    assert kat["cat_k0_tanpa"] == ""
    bawaan = {c["id"] async for c in db.product_categories.find({"name": {"$in": list(bootstrap.CATEGORY_BASE_UNIT)}})}
    assert bawaan and all(kat[i] == "" for i in bawaan), "kategori lain dibiarkan kosong"
    # Idempoten: jalan ulang (flag ada) tidak menulis; tanpa flag pun tidak menimpa isi yang sudah ada.
    await bootstrap.migrate_kode_produk_master_2026_12_22()
    await db.migrations.delete_one({"id": FLAG})
    await bootstrap.migrate_kode_produk_master_2026_12_22()
    assert await keadaan() == (pt, kat)
    assert await db.migrations.count_documents({"id": FLAG}) == 1


async def test_artikel_pertama(db, master):
    await db.number_sequences.delete_many({"entity_id": KANDA, "doc_type": "ARTIKEL:WV26"})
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
    # Deret KF/WV/26 berlanjut (nomor berapa pun yang sudah dipakai uji lain): pratinjau = nomor yang lalu dikeluarkan.
    arg = dict(entity_id=KANDA, kategori="WOVEN", asal="impor", supplier_id=SUP_ABC, tanggal="2026-12-22")
    harap = await kps.pratinjau_kode_artikel(**arg)
    assert await kps.kode_artikel_baru(**arg) == harap


async def test_batas_tahun_wib(db, master):
    # 31 Des 23.30 WIB = 16.30 UTC → tahun buku 2026; 1 Jan 00.10 WIB = 17.10 UTC → 2027, urut mulai lagi.
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="PRINTING", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-31T16:30:00Z") == "KF-PR26000001-L-ABC"
    assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="PRINTING", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2026-12-31T17:10:00Z") == "KF-PR27000001-L-ABC"
    seq = await db.number_sequences.find_one({"entity_id": KANDA, "doc_type": "ARTIKEL:PR27"}, {"_id": 0})
    assert seq and seq["last_no"] == 1


async def test_benih_dari_kode_baru_yang_ada(db, master):
    """Berdiri sendiri: penghitung KF/WV/26 dihapus dulu, data benih dibersihkan sesudahnya (uji lain tidak terpengaruh)."""
    produk = [
        {"id": "prod_k0_b1", "sku": "KF-WV26000041-L-ABC-001", "name": "Benih 41", "status": "active"},
        {"id": "prod_k0_b2", "sku": "KF-WV26000007-L-ABC-999", "name": "Benih warna 999", "status": "active"},
        {"id": "prod_k0_b3", "sku": "KF-WV25000077-L-ABC", "name": "Tahun lain", "status": "active"},
        {"id": "prod_k0_b4", "sku": "KF-KN26000090-L-ABC", "name": "Kategori lain", "status": "active"},
        {"id": "prod_k0_b5", "sku": "ST-WV26000080-L-ABC", "name": "PT lain", "status": "active"},
        {"id": "prod_k0_b6", "sku": "KNWVN0099-L-NVYX-XA-XX-XX", "name": "Format lama", "status": "active"},
        {"id": "prod_k0_b7", "sku": "TMP-0005000", "name": "Ekor angka", "status": "active"},
    ]
    q_seq = {"entity_id": KANDA, "doc_type": "ARTIKEL:WV26"}
    await db.number_sequences.delete_many(q_seq)
    await db.products.insert_many(produk)
    await db.product_templates.insert_one({"id": "tpl_k0_b", "name": "Induk benih", "sku_prefix": "KF-WV26000030-L-ABC"})
    try:
        assert await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_ABC,
                                           tanggal="2026-12-22") == "KF-WV26000042-L-ABC"
    finally:
        await db.products.delete_many({"id": {"$in": [p["id"] for p in produk]}})
        await db.product_templates.delete_many({"id": "tpl_k0_b"})
        await db.number_sequences.delete_many(q_seq)


async def test_pratinjau_tanpa_mengonsumsi(db, master):
    arg = dict(entity_id=KSC, kategori="KNITTING", asal="impor", supplier_id=SUP_ABC, tanggal="2023-05-01")
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN23000001-I-ABC"
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN23000001-I-ABC"
    assert not await db.number_sequences.find_one({"entity_id": KSC, "doc_type": "ARTIKEL:KN23"})
    assert await kps.kode_artikel_baru(**arg) == "ST-KN23000001-I-ABC"
    assert await kps.pratinjau_kode_artikel(**arg) == "ST-KN23000002-I-ABC"


async def test_kode_varian():
    # P-14 (pemilik 24 Des 2026) — grade A juga berakhiran: `-A` (dulu tanpa akhiran).
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "A") == "KF-WV26000001-L-ABC-002-A"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2) == "KF-WV26000001-L-ABC-002-A"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "") == "KF-WV26000001-L-ABC-002-A"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "B") == "KF-WV26000001-L-ABC-002-B"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 2, "A1") == "KF-WV26000001-L-ABC-002-A1"
    assert kps.kode_varian("KF-WV26000001-L-ABC", 12, "bs") == "KF-WV26000001-L-ABC-012-BS"
    for salah in (("KNWVN0012", 1, "A"), ("KF-WV26000001-L-ABC-002", 3, "A"), ("KF-WV26000001-L-ABC", 0, "A"),
                  ("KF-WV26000001-L-ABC", 1000, "A"), ("KF-WV26000001-L-ABC", 1, "B KILO")):
        with pytest.raises(ValueError):
            kps.kode_varian(*salah)


async def test_nomor_warna_berikut(db, master):
    await db.product_templates.insert_one({"id": "tpl_k0_w", "name": "Induk warna", "sku_prefix": "KF-WV22000005-L-ABC"})
    assert await kps.nomor_warna_berikut("tpl_k0_w") == 1
    await db.products.insert_many([
        {"id": "prod_k0_w1", "template_id": "tpl_k0_w", "sku": "KF-WV22000005-L-ABC-001", "name": "W1"},
        {"id": "prod_k0_w3", "template_id": "tpl_k0_w", "sku": "KF-WV22000005-L-ABC-003-B", "name": "W3 B"},
        {"id": "prod_k0_wx", "template_id": "tpl_lain", "sku": "KF-WV22000006-L-ABC-009", "name": "Induk lain"},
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

    # Penyaring respons (field_visibility.redact) menyamarkan kode baru di teks mana pun; kunci pemasok dibuang HANYA di
    # data produk/katalog (dict produk/induk/varian beserta isinya), tidak di kepala dokumen pembelian/keuangan.
    from services.field_visibility import query_keys_for, redact
    sales = {"grade", "lot", "origin", "supplier"}
    out = redact({"id": "prod_x", "sku": "KF-WV26000001-L-ABC-002-B", "supplier": "Pemasok ABC",
                  "supplier_id": SUP_ABC, "supplier_codes": [{"supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC",
                                                              "supplier_sku": "ABC-77"}],
                  "rincian": [{"supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC", "berat": 120}],
                  "note": "Ganti ke KF-WV26000001-L-ABC-002-B, lihat KNWVN0012-L-NVYX-XA-XX-XX"}, sales)
    assert out["sku"] == "KF-WV26000001-•-•••-002-••"
    assert "supplier" not in out and "supplier_id" not in out
    assert out["rincian"] == [{"berat": 120}], "konteks katalog menurun ke isi produk"
    assert "supplier_codes" not in out, "G5-D — kode barang menurut pemasok ikut kelompok pemasok"
    assert out["note"] == "Ganti ke KF-WV26000001-•-•••-002-••, lihat KNWVN0012-•-NVYX-••-XX-••"
    induk = redact({"id": "ptpl_x", "sku_prefix": "KF-WV26000001-L-ABC", "supplier": "Pemasok ABC",
                    "supplier_id": SUP_ABC}, sales)
    assert induk == {"id": "ptpl_x", "sku_prefix": "KF-WV26000001-•-•••"}
    po = {"id": "po_x", "supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC", "supplier_code": "SUP-K0001",
          "items": [{"product_id": "prod_x", "sku": "KF-WV26000001-L-ABC-002", "qty": 1}]}
    po_out = redact(po, {"supplier"})
    assert (po_out["supplier_id"], po_out["supplier_name"], po_out["supplier_code"]) == (SUP_ABC, "Pemasok ABC",
                                                                                         "SUP-K0001")
    assert redact({"sku": "KF-WV26000001-L-ABC-002", "supplier": "X"}, {"grade"}) == \
        {"sku": "KF-WV26000001-L-ABC-002-••", "supplier": "X"}
    # Penyaring kueri pemasok dibuang hanya di jalur produk & katalog.
    assert {"supplier", "supplier_id"} <= query_keys_for({"supplier"}, "/api/products")
    assert {"supplier", "supplier_id"} <= query_keys_for({"supplier"}, "/api/product-templates")
    for jalur in ("/api/purchase-orders/resolve-sourcing", "/api/contra-bons/unbilled-receipts", "/api/render/po/x"):
        assert query_keys_for({"supplier"}, jalur) == set(), jalur
    assert query_keys_for({"supplier", "origin"}, "/api/contra-bons") == {"origin"}


async def test_kode_belum_lengkap(db, master):
    assert issubclass(kps.KodeBelumLengkap, ValueError)
    sebelum = await db.number_sequences.count_documents({})
    with pytest.raises(kps.KodeBelumLengkap) as e:
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_KOSONG2,
                                    tanggal="2026-12-22")
    assert "Pemasok Tanpa Kode Dua" in str(e.value)
    with pytest.raises(kps.KodeBelumLengkap):
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="Tanpa Kode K0", asal="lokal", supplier_id=SUP_ABC)
    with pytest.raises(kps.KodeBelumLengkap):
        await kps.kode_artikel_baru(entity_id=KANDA, kategori="Tidak Ada", asal="lokal", supplier_id=SUP_ABC)
    await db.business_entities.update_one({"id": "ent_k0_kosong"}, {"$set": {
        "legal_name": "PT Uji Kosong K0", "short_name": "Kosong K0", "status": "active"}}, upsert=True)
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
    """Berdiri sendiri: kode singkat KF (PT Kanda), WV (WOVEN), ABC (pemasok) dipakai lewat kode artikel yang dibuat di sini
    (ruang nomor KF/WV/20, tidak dipakai uji lain)."""
    kode = await kps.kode_artikel_baru(entity_id=KANDA, kategori="WOVEN", asal="lokal", supplier_id=SUP_ABC,
                                       tanggal="2020-03-01")
    await db.products.update_one({"id": "prod_k0_kunci"}, {"$set": {"sku": f"{kode}-001", "name": "Kunci K0"}},
                                 upsert=True)
    r = await klien.patch("/api/product-categories/cat_k0_wv", headers=kepala_admin, json={"data": {"kode2": "WX"}})
    assert r.status_code == 409 and _kode_galat(r) == "KODE_SUDAH_DIPAKAI", r.text
    assert "WV" in r.json()["detail"]["message"]
    assert (await db.product_categories.find_one({"id": "cat_k0_wv"}))["kode2"] == "WV"
    # Nilai sama = bukan perubahan → boleh (isian lain tetap tersimpan).
    r = await klien.patch("/api/product-categories/cat_k0_wv", headers=kepala_admin,
                          json={"data": {"kode2": "WV", "description": "Tenun"}})
    assert r.status_code == 200, r.text
    # Dipakai hanya lewat teks kode (tanpa penghitung): induk ber-kode DK.
    r = await klien.patch("/api/product-categories/cat_k0_dk", headers=kepala_admin, json={"data": {"kode2": "DK"}})
    assert r.status_code == 200, r.text
    await db.product_templates.update_one({"id": "tpl_k0_dk"}, {"$set": {"name": "Induk DK",
                                                                         "sku_prefix": "ST-DK26000005-I-QQ9"}}, upsert=True)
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
    r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": "cx"}})
    assert r.status_code == 200 and r.json()["kode_produk"] == "CX", r.text
    r = await klien.patch(f"/api/entities/{cst}", headers=kepala_admin, json={"data": {"kode_produk": "CT"}})
    assert r.status_code == 200 and r.json()["kode_produk"] == "CT", r.text
    # Kunci awalan dokumen PT tidak ikut terkunci oleh penghitung nomor artikel.
    from services.entity_lifecycle_service import first_issued_document
    await db.business_entities.update_one({"id": "ent_k0_kunci"}, {"$set": {"legal_name": "PT Uji Kunci K0"}},
                                          upsert=True)
    await db.number_sequences.update_one({"entity_id": "ent_k0_kunci", "doc_type": "ARTIKEL:WV26"},
                                         {"$set": {"last_no": 3}}, upsert=True)
    assert await first_issued_document("ent_k0_kunci") is None


async def test_validasi_format_master(klien, kepala_admin, db, master):
    for salah in ("W1", "WVX", "W", "W-"):
        r = await klien.patch("/api/product-categories/cat_k0_lain", headers=kepala_admin,
                              json={"data": {"kode2": salah}})
        assert r.status_code == 400, (salah, r.text)
    r = await klien.patch("/api/product-categories/cat_k0_lain", headers=kepala_admin, json={"data": {"kode2": "WV"}})
    assert r.status_code == 409, r.text
    # §5.1 — kategori BARU wajib kode2; kategori lama tanpa kode2 tetap bisa diubah isian lainnya.
    for isian in ({"name": "Baru K0"}, {"name": "Baru K0", "kode2": "  "}):
        r = await klien.post("/api/product-categories", headers=kepala_admin, json=isian)
        assert r.status_code == 400 and "wajib" in r.json()["detail"], (isian, r.text)
    r = await klien.patch("/api/product-categories/cat_k0_tanpa", headers=kepala_admin,
                          json={"data": {"description": "lama tanpa kode"}})
    assert r.status_code == 200 and not r.json().get("kode2"), r.text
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
    assert (await db.business_entities.find_one({"id": cst}))["kode_produk"] == "CT"
    # Kode produk LAMA PT (pemilik 23 Des 2026: Cipta Sandang CS → CT) tidak boleh dipakai PT lain.
    await db.business_entities.update_one({"id": cst}, {"$set": {"kode_produk_lama": ["CS"]}})
    try:
        with pytest.raises(HTTPException) as galat:
            await kps.tolak_kode_ganda("pt", "CS", kecuali_id=KANDA)
        assert galat.value.status_code == 409
        await kps.tolak_kode_ganda("pt", "CS", kecuali_id=cst)   # PT itu sendiri boleh memakai kembali kode lamanya
    finally:
        await db.business_entities.update_one({"id": cst}, {"$unset": {"kode_produk_lama": ""}})


async def test_patch_kategori_kode_ganda_tidak_mengganti_nama_produk(klien, kepala_admin, db, master, monkeypatch):
    """Kategori ditulis sebelum nama produk diganti: `DuplicateKeyError` (balapan indeks `uq_kode2`) → 409, produk tetap
    bernama kategori lama, kunci saga dilepas; tanpa galat → kategori & produk berganti nama."""
    import routers.categories as rc
    await db.products.update_one({"id": "prod_k0_ren"}, {"$set": {"sku": "REN-K0-1", "name": "Ren", "category": "Ren K0"}},
                                 upsert=True)
    monkeypatch.setattr(rc, "db", _Db(rc.db, "product_categories", "update_one", "E11000 duplicate key uq_kode2"))
    r = await klien.patch("/api/product-categories/cat_k0_ren", headers=kepala_admin,
                          json={"data": {"name": "Ren K0 Baru", "kode2": "RN"}})
    assert r.status_code == 409, r.text
    assert (await db.products.find_one({"id": "prod_k0_ren"}))["category"] == "Ren K0"
    kat = await db.product_categories.find_one({"id": "cat_k0_ren"}, {"_id": 0})
    assert kat["name"] == "Ren K0" and not kat.get("kode2") and "saga_lock" not in kat
    monkeypatch.undo()
    r = await klien.patch("/api/product-categories/cat_k0_ren", headers=kepala_admin,
                          json={"data": {"name": "Ren K0 Baru", "kode2": "RN"}})
    assert r.status_code == 200 and r.json()["name"] == "Ren K0 Baru" and r.json()["kode2"] == "RN", r.text
    assert (await db.products.find_one({"id": "prod_k0_ren"}))["category"] == "Ren K0 Baru"
    assert "saga_lock" not in await db.product_categories.find_one({"id": "cat_k0_ren"}, {"_id": 0})


async def test_pt_baru_kode_produk_ganda_409(klien, kepala_admin, db, master, monkeypatch):
    import services.entity_provisioning_service as prov
    isian = {"legal_name": "PT Uji Ganda K0", "short_name": "Ganda K0", "type": "PT", "default_tax_mode": "non_ppn"}
    r = await klien.post("/api/entities", headers=kepala_admin, json={**isian, "kode_produk": "kf"})
    assert r.status_code == 409, r.text
    monkeypatch.setattr(prov, "db", _Db(prov.db, "business_entities", "insert_one",
                                        'E11000 duplicate key error index: uq_kode_produk dup key: { kode_produk: "QX" }'))
    r = await klien.post("/api/entities", headers=kepala_admin, json={**isian, "kode_produk": "QX"})
    assert r.status_code == 409 and "QX" in r.json()["detail"], r.text
    monkeypatch.undo()
    assert not await db.business_entities.find_one({"short_name": "Ganda K0"})


async def test_migrasi_izin_pemasok_semua_kecuali_sales(db):
    """Matriks tersimpan sebelum KODE: semua peran (bawaan maupun kustom, dengan atau tanpa `origin`) mendapat
    `supplier`, kecuali sales dan peran kustom beracuan sales; pencabutan Admin sesudahnya tidak dihidupkan lagi."""
    import bootstrap
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert kps.MIGRASI_IZIN_ID in rec["migrations_applied"], "berjalan saat start"
    assert "supplier" in rec["matrix"]["sales_admin"]["field_visibility"]
    assert "field_visibility" not in rec["matrix"]["sales"]
    matrix = rec["matrix"]
    matrix["warehouse"]["field_visibility"] = ["grade", "lot", "origin"]
    matrix["finance"]["field_visibility"] = ["grade", "lot"]   # asal dicabut Admin
    matrix["cr_k0_asal"] = {"field_visibility": ["origin"], "product": ["view"]}
    matrix["cr_k0_lot"] = {"field_visibility": ["lot"], "product": ["view"]}
    matrix["cr_k0_beli"] = {"purchase_order": ["view"], "contra_bon": ["view"]}   # tanpa field_visibility sama sekali
    matrix["cr_k0_sales"] = {"order": ["view"], "product": ["view"]}
    applied = rec["defaults_applied"]
    for r in applied:
        if "field_visibility" in applied[r]:
            applied[r]["field_visibility"] = [a for a in applied[r]["field_visibility"] if a != "supplier"]
    await db.permission_settings.update_one({"id": "default"}, {
        "$set": {"matrix": matrix, "defaults_applied": applied},
        "$pull": {"migrations_applied": kps.MIGRASI_IZIN_ID}})
    await db.custom_roles.insert_many([
        {"id": "cr_k0_asal", "label": "Uji K0 asal", "base_role": "warehouse", "levels": {},
         "pending_defaults": {"field_visibility": ["supplier"]}},
        {"id": "cr_k0_sales", "label": "Uji K0 sales", "base_role": "sales", "levels": {}, "pending_defaults": {}},
    ])
    hasil = await kps.migrasi_izin_pemasok()
    assert "sales" not in hasil["diberi"] and "cr_k0_sales" not in hasil["diberi"]
    assert {"warehouse", "finance", "cr_k0_asal", "cr_k0_lot", "cr_k0_beli"} <= set(hasil["diberi"])
    m = (await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))["matrix"]
    assert m["warehouse"]["field_visibility"] == ["grade", "lot", "origin", "supplier"]
    assert m["finance"]["field_visibility"] == ["grade", "lot", "supplier"], "tidak bergantung origin"
    assert m["cr_k0_lot"]["field_visibility"] == ["lot", "supplier"]
    assert m["cr_k0_beli"]["field_visibility"] == ["supplier"]
    assert "field_visibility" not in m["sales"] and "field_visibility" not in m["cr_k0_sales"]
    assert (await db.custom_roles.find_one({"id": "cr_k0_asal"}, {"_id": 0}))["pending_defaults"] == {}
    # Admin mencabut pemasok dari Gudang → sync tidak menambahkannya lagi; migrasi tidak berjalan dua kali.
    m["warehouse"]["field_visibility"] = ["grade", "lot", "origin"]
    await db.permission_settings.update_one({"id": "default"}, {"$set": {"matrix": m}})
    await bootstrap.sync_permission_modules()
    m2 = (await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))["matrix"]
    assert m2["warehouse"]["field_visibility"] == ["grade", "lot", "origin"]
    assert (await kps.migrasi_izin_pemasok())["diberi"] == [], "sekali jalan"


def _kunci(o, out=None):
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(k)
            _kunci(v, out)
    elif isinstance(o, list):
        for v in o:
            _kunci(v, out)
    return out


async def _produk_vis(db):
    await db.products.update_one({"id": "prod_k0_vis"}, {"$set": {
        "sku": "KF-WV21000042-L-ABC-001", "name": "Kain Uji K0 Hitam", "category": "WOVEN", "template_id": "ptpl_k0_vis",
        "supplier": "Pemasok ABC", "supplier_id": SUP_ABC, "grade": "A", "status": "active", "base_unit": "meter",
        "price": 1000}}, upsert=True)
    await db.product_templates.update_one({"id": "ptpl_k0_vis"}, {"$set": {
        "name": "Induk Uji K0", "sku_prefix": "KF-WV21000042-L-ABC", "category": "WOVEN", "supplier": "Pemasok ABC",
        "supplier_id": SUP_ABC, "status": "active", "axes": []}}, upsert=True)
    await db.supplier_items.update_one({"id": "si_k0_vis"}, {"$set": {
        "product_id": "prod_k0_vis", "supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC", "supplier_sku": "XQ-77",
        "supplier_item_name": "Katun Versi Pabrik", "status": "active"}}, upsert=True)


async def test_visibilitas_supplier(klien, akun, sesi, db, master):
    """Sales tidak menerima pemasok di respons produk & induk (termasuk `supplier_codes[]` di dalam produk); Admin Sales
    menerima."""
    await _produk_vis(db)
    h_sales = await sesi(await akun("sales"))
    r = await klien.get("/api/products/prod_k0_vis", headers=h_sales)
    assert r.status_code == 200, r.text
    assert not {"supplier", "supplier_id", "supplier_name"} & _kunci(r.json()), r.json()
    assert r.json()["sku"] == "KF-WV21000042-•-•••-001-••"
    assert "ABC" not in r.text and "Pemasok ABC" not in r.text
    assert "supplier" in r.headers.get("x-kn-fields-hidden", "").split(",")
    r = await klien.get("/api/products", headers=h_sales)
    assert r.status_code == 200, r.text
    baris = next(p for p in r.json() if p["id"] == "prod_k0_vis")
    assert not {"supplier", "supplier_id", "supplier_name"} & _kunci(baris), baris
    assert "supplier_codes" not in baris and "XQ-77" not in r.text and "Katun Versi Pabrik" not in r.text   # G5-D
    r = await klien.get("/api/product-templates/ptpl_k0_vis", headers=h_sales)
    assert r.status_code == 200, r.text
    assert not {"supplier", "supplier_id", "supplier_name"} & _kunci(r.json()), r.json()
    assert r.json()["sku_prefix"] == "KF-WV21000042-•-•••" and "Pemasok ABC" not in r.text

    h_sa = await sesi(await akun("sales_admin"))
    r = await klien.get("/api/products/prod_k0_vis", headers=h_sa)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["supplier"] == "Pemasok ABC" and j["supplier_id"] == SUP_ABC and j["sku"] == "KF-WV21000042-L-ABC-001"
    r = await klien.get("/api/product-templates/ptpl_k0_vis", headers=h_sa)
    assert r.status_code == 200 and r.json()["supplier_id"] == SUP_ABC, r.text


async def test_pemasok_tetap_di_dokumen_pembelian(klien, akun, sesi, db, master, peran_tanpa_acuan):
    """Peran TANPA `field_visibility.supplier` tetap melihat pemasok di PO & kontrabon, dan penyaring `supplier_id`
    kontrabonnya tetap menyaring; di data produk pemasok tetap tersembunyi."""
    await _produk_vis(db)
    sekarang = datetime.datetime.now(datetime.timezone.utc).isoformat()
    await db.purchase_orders.update_one({"id": "po_k0_1"}, {"$set": {
        "po_number": "KSC/PO-K0-1", "supplier_id": SUP_ABC, "supplier_name": "Pemasok ABC", "entity_id": KSC,
        "status": "draft", "total_amount": 10000, "created_at": sekarang,
        "items": [{"product_id": "prod_k0_vis", "sku": "KF-WV21000042-L-ABC-001", "product_name": "Kain Uji K0 Hitam",
                   "quantity": 10, "unit_price": 1000}]}}, upsert=True)
    for cid, sid, nama in (("cb_k0_1", SUP_ABC, "Pemasok ABC"), ("cb_k0_2", SUP_KOSONG, "Pemasok Tanpa Kode")):
        await db.contra_bons.update_one({"id": cid}, {"$set": {
            "number": f"KSC/CB-{cid}", "supplier_id": sid, "supplier_name": nama, "supplier_code": "SUP-K",
            "entity_id": KSC, "status": "draft", "bills": [], "created_at": sekarang}}, upsert=True)
    peran = await peran_tanpa_acuan({"purchase_order": ["view"], "contra_bon": ["view"], "product": ["view"],
                                     "field_visibility": ["grade", "lot", "origin"]}, label="Uji K0 Beli Tanpa Pemasok")
    h = await sesi(await akun(peran))

    r = await klien.get("/api/purchase-orders/po_k0_1", headers=h)
    assert r.status_code == 200, r.text
    assert "supplier" in r.headers.get("x-kn-fields-hidden", "").split(","), "peran memang tanpa visibilitas pemasok"
    assert r.json()["supplier_id"] == SUP_ABC and r.json()["supplier_name"] == "Pemasok ABC"

    r = await klien.get(f"/api/contra-bons?supplier_id={SUP_ABC}", headers=h)
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json() if x["id"].startswith("cb_k0_")] == ["cb_k0_1"], "penyaring supplier_id berlaku"
    assert r.json()[0]["supplier_id"] == SUP_ABC and r.json()[0]["supplier_name"] == "Pemasok ABC"

    r = await klien.get("/api/products/prod_k0_vis", headers=h)
    assert r.status_code == 200, r.text
    assert not {"supplier", "supplier_id"} & _kunci(r.json()), r.json()
