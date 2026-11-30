"""G3-E2 T2 — kategori aset = pengaturan per PT (`aset.kategori`); akun aset/akumulasi/beban per kelompok dari Pemetaan
Akun (`aset.akun.<k>`, `aset.akumulasi.<k>`, `aset.beban.<k>`; akumulasi/beban tanpa pemetaan = ikut akun umum, persis
hari ini).

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900 di kedua PT (sumber dana hutang, tanpa kas). Aset dibuat
lewat API (alur). Akun 1-2910 "Akumulasi Penyusutan Kendaraan" dibuat sebagai fixture untuk uji pemetaan kelompok.
"""
from types import SimpleNamespace

import pytest

from _aset_g3e2 import (JT, KANDA, KSC, URL, baris, cabut_pengaturan, isi, jurnal, siapkan_hutang,
                        simpan_pengaturan, susutkan)
from pembantu import AKTOR_UJI, jumlah

KUNCI = "aset.kategori"


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    from services import gl_service as gl
    await gl.create_account(SimpleNamespace(code="1-2910", name="Akumulasi Penyusutan Kendaraan", type="asset",
                                            parent_code="1-2000", is_postable=True, currency="IDR", description=""))
    await gl.create_account(SimpleNamespace(code="6-6100", name="Beban Penyusutan Kendaraan", type="expense",
                                            parent_code="6-0000", is_postable=True, currency="IDR", description=""))
    return True


def _baris_bawaan():
    import config_registry as registry
    return [dict(r) for r in registry.require(KUNCI)["default"]]


# ── putaran t1_config (`02` §2.4) ───────────────────────────────────────────────────────────────────────────────────
async def test_G3E2_T2_putaran_t1_config_kategori(klien, kepala_admin, siap):
    import config_registry as registry
    from services.config_resolver import value_of
    e = registry.require(KUNCI)
    assert (e["type"], e["row_shape"], e["scopes"], e["permission"]) == ("table", "list", ["global", "entity"],
                                                                       ["accounting", "manage"])
    assert e["group"] == "pajak-pembukuan" and e["section"] == "aset-tetap" and e["requires_reason"] is True
    # bawaan = empat kategori hari ini, garis lurus, 60 bulan (isian form hari ini), residu 0 %
    assert [(r["nama"], r["kelompok"], r["metode"], r["masa_bulan"], r["residu_pct"]) for r in e["default"]] == [
        ("Peralatan & Mesin", "peralatan_mesin", "straight_line", 60, 0),
        ("Kendaraan", "kendaraan", "straight_line", 60, 0),
        ("Inventaris & Perabot Kantor", "inventaris", "straight_line", 60, 0),
        ("Bangunan", "bangunan", "straight_line", 60, 0)]
    assert await value_of(KUNCI) == e["default"]
    # tulis grup → terbaca; lapisan PT → hanya PT itu
    grup = _baris_bawaan()[:3]
    await simpan_pengaturan(klien, kepala_admin, KUNCI, grup)
    assert [r["nama"] for r in await value_of(KUNCI, {"entity_id": KSC})] == [r["nama"] for r in grup]
    pt = _baris_bawaan() + [{"aktif": True, "nama": "Komputer", "kelompok": "inventaris", "metode": "double_declining",
                             "masa_bulan": 36, "residu_pct": 0, "tarif_pct": 0, "satuan": ""}]
    await simpan_pengaturan(klien, kepala_admin, KUNCI, pt, "entity", KANDA)
    assert "Komputer" in [r["nama"] for r in await value_of(KUNCI, {"entity_id": KANDA})]
    assert "Komputer" not in [r["nama"] for r in await value_of(KUNCI, {"entity_id": KSC})]
    # nilai tak sah → 400: metode tak dikenal · nama kembar · saldo menurun tanpa tarif · semua nonaktif · residu 100 %
    salah = [
        [{**_baris_bawaan()[0], "metode": "garis"}],
        [_baris_bawaan()[0], _baris_bawaan()[0]],
        [{**_baris_bawaan()[0], "metode": "declining_balance", "tarif_pct": 0}],
        [{**_baris_bawaan()[0], "aktif": False}],
        [{**_baris_bawaan()[0], "residu_pct": 100}],
        "bukan-tabel",
    ]
    for v in salah:
        r = await simpan_pengaturan(klien, kepala_admin, KUNCI, v, harap=400)
        assert "Kategori aset" in r.text or "tabel" in r.text.lower(), r.text
    await cabut_pengaturan(klien, kepala_admin, KUNCI, KANDA)
    assert await value_of(KUNCI, {"entity_id": KANDA}) == e["default"]


# ── kategori tak dikenal / nonaktif ditolak sebelum tulisan apa pun ─────────────────────────────────────────────────
async def test_G3E2_T2_kategori_tak_dikenal_dan_nonaktif_ditolak(klien, kepala_admin, db, siap):
    n_aset, n_je = await jumlah("fin_fixed_assets", {}), await jumlah("journal_entries", {})
    r = await klien.post(URL, headers=kepala_admin, json=isi(name="Tanah X", category="Tanah"))
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == ('Kategori aset "Tanah" tidak ada di daftar kategori PT ini. Pilih kategori lain '
                                  'atau tambahkan di Pengaturan › Pajak, pembukuan & antar-PT › Aset tetap.')
    nonaktif = _baris_bawaan()
    nonaktif[3]["aktif"] = False
    await simpan_pengaturan(klien, kepala_admin, KUNCI, nonaktif, "entity", KSC)
    try:
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Gudang X", category="Bangunan"))
        assert r.status_code == 400 and "tidak ada di daftar kategori" in r.text, r.text
        meta = (await klien.get(f"{URL}/meta", headers=kepala_admin, params={"entity_id": KSC})).json()
        assert "Bangunan" not in [c["name"] for c in meta["categories"]]
    finally:
        await cabut_pengaturan(klien, kepala_admin, KUNCI, KSC)
    assert (await jumlah("fin_fixed_assets", {}), await jumlah("journal_entries", {})) == (n_aset, n_je)


# ── kategori baru per PT: akun aset dari kelompoknya, kebijakan dipotret ────────────────────────────────────────────
async def test_G3E2_T2_kategori_baru_per_pt(klien, kepala_admin, db, siap):
    rows = _baris_bawaan() + [{"aktif": True, "nama": "Komputer", "kelompok": "inventaris", "metode": "straight_line",
                               "masa_bulan": 36, "residu_pct": 10, "tarif_pct": 0, "satuan": ""}]
    await simpan_pengaturan(klien, kepala_admin, KUNCI, rows, "entity", KSC)
    try:
        ksc = (await klien.get(f"{URL}/meta", headers=kepala_admin, params={"entity_id": KSC})).json()
        kanda = (await klien.get(f"{URL}/meta", headers=kepala_admin, params={"entity_id": KANDA})).json()
        komp = next(c for c in ksc["categories"] if c["name"] == "Komputer")
        assert (komp["group"], komp["asset_account"], komp["life_months"], komp["salvage_pct"]) == \
            ("inventaris", "1-2300", 36, 10)
        assert ksc["category_account"]["Komputer"] == "1-2300"
        assert "Komputer" not in [c["name"] for c in kanda["categories"]]
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Laptop T2", category="Komputer",
                                                                 acquisition_cost=9 * JT, useful_life_months=36))
        assert r.status_code == 200, r.text
        a = r.json()
        assert (a["gl_account_asset"], a["account_group"]) == ("1-2300", "inventaris")
        assert a["category_policy"]["nama"] == "Komputer" and a["category_policy"]["masa_bulan"] == 36
        # Dr 1-2300 9.000.000 / Cr 2-1900 9.000.000
        assert baris((await jurnal(db, "fixed_asset_acquisition", a["id"]))[0]) == {
            ("1-2300", 9 * JT, 0.0), ("2-1900", 0.0, 9 * JT)}
        # PT lain tidak punya kategori itu
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Laptop K", category="Komputer", entity_id=KANDA))
        assert r.status_code == 400, r.text
    finally:
        await cabut_pengaturan(klien, kepala_admin, KUNCI, KSC)


# ── tanpa pemetaan kelompok = jurnal sama dengan hari ini ───────────────────────────────────────────────────────────
async def test_G3E2_T2_tanpa_pemetaan_sama_dengan_hari_ini(klien, kepala_admin, db, siap):
    r = await klien.post(URL, headers=kepala_admin, json=isi(name="Mobil T2", category="Kendaraan",
                                                             acquisition_date="2025-03-05"))
    assert r.status_code == 200, r.text
    a = r.json()
    assert (a["gl_account_asset"], a["gl_account_acc_dep"], a["gl_account_dep_exp"]) == ("1-2200", "1-2900", "6-6000")
    assert baris((await jurnal(db, "fixed_asset_acquisition", a["id"]))[0]) == {
        ("1-2200", 12 * JT, 0.0), ("2-1900", 0.0, 12 * JT)}
    res = await susutkan(a["id"], "2025-03")
    assert res["posted"] == 1, res
    # 12.000.000 / 48 = 250.000 → Dr 6-6000 / Cr 1-2900
    assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2025-03"))[0]) == {
        ("6-6000", 250000.0, 0.0), ("1-2900", 0.0, 250000.0)}


# ── pemetaan kelompok per PT: akun tetap, tidak dialihkan pemetaan umum; PT lain tidak ikut ─────────────────────────
async def test_G3E2_T2_pemetaan_kelompok_per_pt(klien, kepala_admin, db, siap):
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.akumulasi.kendaraan", KSC, "1-2910", "uji G3-E2 akumulasi kendaraan", AKTOR_UJI)
    await glm.set_mapping("aset.beban.kendaraan", KSC, "6-6100", "uji G3-E2 beban kendaraan", AKTOR_UJI)
    try:
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Truk T2", category="Kendaraan",
                                                                 acquisition_date="2025-04-02"))
        assert r.status_code == 200, r.text
        a = r.json()
        assert (a["gl_account_acc_dep"], a["gl_account_dep_exp"]) == ("1-2910", "6-6100")
        assert (await susutkan(a["id"], "2025-04"))["posted"] == 1
        # 250.000 → Dr 6-6100 / Cr 1-2910
        assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2025-04"))[0]) == {
            ("6-6100", 250000.0, 0.0), ("1-2910", 0.0, 250000.0)}
        # PT lain: kategori sama, akun umum
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Truk K", category="Kendaraan", entity_id=KANDA,
                                                                 acquisition_date="2025-04-02"))
        b = r.json()
        assert (b["gl_account_acc_dep"], b["gl_account_dep_exp"]) == ("1-2900", "6-6000")
        assert (await susutkan(b["id"], "2025-04"))["posted"] == 1
        assert baris((await jurnal(db, "fixed_asset_depreciation", f"{b['id']}:2025-04"))[0]) == {
            ("6-6000", 250000.0, 0.0), ("1-2900", 0.0, 250000.0)}
        # layar Pemetaan menampilkan akun yang benar-benar dipakai
        kanda = {x["key"]: x for x in (await glm.list_mappings(KANDA))["rows"]}
        assert kanda["aset.akumulasi.kendaraan"]["account_code"] == "1-2900"   # tanpa pemetaan = akun umum
        assert kanda["aset.akun.kendaraan"]["account_code"] == "1-2200"
        ksc = {x["key"]: x for x in (await glm.list_mappings(KSC))["rows"]}
        assert (ksc["aset.akumulasi.kendaraan"]["account_code"], ksc["aset.akumulasi.kendaraan"]["source"]) == \
            ("1-2910", "entity")
        # pelepasan memakai akun akumulasi yang dipotret aset: Dr 1-2910 250.000, Dr rugi 11.750.000 / Cr 1-2200
        r = await klien.post(f"{URL}/{a['id']}/dispose", headers=kepala_admin,
                             json={"proceeds": 0, "date": "2025-04-30"})
        assert r.status_code == 200, r.text
        assert baris((await jurnal(db, "fixed_asset_disposal", a["id"]))[0]) == {
            ("1-2910", 250000.0, 0.0), ("6-9500", 11_750_000.0, 0.0), ("1-2200", 0.0, 12 * JT)}
    finally:
        for k in ("aset.akumulasi.kendaraan", "aset.beban.kendaraan"):
            await glm.reset_mapping(k, KSC, "pulihkan uji G3-E2", AKTOR_UJI)


async def test_G3E2_T2_akun_kelompok_tidak_dialihkan_pemetaan_umum(klien, kepala_admin, db, siap):
    """Kelompok Peralatan & mesin KSC dipetakan TEPAT ke 1-2900 sementara akumulasi umum KSC dialihkan ke 1-2910:
    jurnal penyusutan aset kelompok itu tetap Cr 1-2900 (akun kelompok tidak ditarik pengalihan umum)."""
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.akumulasi_penyusutan", KSC, "1-2910", "uji G3-E2 umum KSC", AKTOR_UJI)
    await glm.set_mapping("aset.akumulasi.peralatan_mesin", KSC, "1-2900", "uji G3-E2 kelompok mesin", AKTOR_UJI)
    try:
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin tetap T2", acquisition_date="2025-06-02"))
        a = r.json()
        assert (await susutkan(a["id"], "2025-06"))["posted"] == 1
        assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2025-06"))[0]) == {
            ("6-6000", 250000.0, 0.0), ("1-2900", 0.0, 250000.0)}
    finally:
        await glm.reset_mapping("aset.akumulasi.peralatan_mesin", KSC, "pulihkan uji G3-E2", AKTOR_UJI)
        await glm.reset_mapping("aset.akumulasi_penyusutan", KSC, "pulihkan uji G3-E2", AKTOR_UJI)


async def test_G3E2_T2_pemetaan_umum_tetap_berlaku_untuk_kelompok_tanpa_pemetaan(klien, kepala_admin, db, siap):
    """Hari ini: pemetaan umum `aset.akumulasi_penyusutan` PT → akun lain mengalihkan semua jurnal penyusutan PT itu.
    Sesudah T2 tetap begitu untuk kelompok yang tidak dipetakan sendiri."""
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.akumulasi_penyusutan", KANDA, "1-2910", "uji G3-E2 umum", AKTOR_UJI)
    try:
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Bor K", entity_id=KANDA,
                                                                 acquisition_date="2025-05-02"))
        a = r.json()
        assert (await susutkan(a["id"], "2025-05"))["posted"] == 1
        assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2025-05"))[0]) == {
            ("6-6000", 250000.0, 0.0), ("1-2910", 0.0, 250000.0)}
        rows = {x["key"]: x for x in (await glm.list_mappings(KANDA))["rows"]}
        assert rows["aset.akumulasi.peralatan_mesin"]["account_code"] == "1-2910"   # ikut akun umum
    finally:
        await glm.reset_mapping("aset.akumulasi_penyusutan", KANDA, "pulihkan uji G3-E2", AKTOR_UJI)
