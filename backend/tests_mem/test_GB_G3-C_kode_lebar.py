"""G3-C putaran 4 — satu aturan bentuk kode cacat untuk Pengaturan, lembar, HP, dan cetakan; layar versi lama tidak menimpa hasil yang
sudah tercatat; batas lebar hanya diperiksa bila lebarnya diubah."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from pembantu_rqc import KSC
from services import kode_cacat

pytestmark = pytest.mark.anyio
WH, KAIN = "wh_g3ck", "prod_g3ck"
LAYAR = Path(__file__).resolve().parents[2] / "frontend/src/features/inspections/kodeCacat.js"
LAMA = "Layar ini versi lama. Muat ulang, lalu simpan lagi."


def roll(rid: str, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": "LOT-G3CK", "owner_entity_id": KSC, "entity_id": KSC, "warehouse_id": WH,
            "status": "available", "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "yard",
            "grade": "A", "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Kode", "code": "WH-G3CK", "active": True, "sharing_mode": "shared", "entity_ids": [], "zones": []})
    await db.products.insert_one({"id": KAIN, "sku": "G3CK-1", "name": "Kain Kode", "base_unit": "yard", "unit": "yard", "active": True})
    await db.inventory_rolls.insert_many([roll(f"g3ck-r{i}") for i in range(1, 4)])
    a, b = await akun("qc", entitas=(KSC,)), await akun("qc", entitas=(KSC,))
    await db.users.update_one({"id": b["id"]}, {"$set": {"name": "Budi Kedua"}})
    return {"a": await sesi(a), "b": await sesi(b), "admin": {**kepala_admin, "X-Entity-Id": KSC}}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


async def _simpan_kode(klien, uji, baris):
    return await klien.put("/api/config/values", headers=uji["admin"], json={"items": [{"key": "qc.defect_codes", "value": baris, "scope_type": "global",
                                                                                        "reason": "uji bentuk kode"}]})


# ── Kode cacat ───────────────────────────────────────────────────────────────────────────────────────────────────────
def test_bentuk_kode_di_layar_sama_dengan_di_server():
    js = LAYAR.read_text(encoding="utf-8")
    assert re.search(r"BENTUK_KODE = /\^(.+)\$/;", js).group(1) == kode_cacat.BENTUK.pattern
    assert int(re.search(r"MAKS_KODE = (\d+)", js).group(1)) == kode_cacat.MAKS and re.search(r'TANPA_KODE = "(\w)"', js).group(1) == kode_cacat.TANPA_KODE


@pytest.mark.parametrize("kode,sebut", [
    (["KO", "ko"], "dua kali"), (["K O"], "huruf dan angka"), (["K,O"], "huruf dan angka"), (["1K"], "diawali huruf"), (["BENANGPUTUS"], "paling panjang 10"),
    (["X"], "tanpa kode"), (["C", "C1"], "tertukar"), (["C1", "C"], "tertukar"), (["KO", ""], "belum diisi")])
async def test_pengaturan_menolak_kode_yang_tidak_terbaca_di_lembar(klien, uji, kode, sebut):
    r = await _simpan_kode(klien, uji, [{"code": k, "label": f"Arti {i}"} for i, k in enumerate(kode)])
    assert r.status_code == 400 and sebut in r.text, r.text


async def test_kode_yang_diterima_pengaturan_sampai_ke_layar(klien, uji):
    from config_registry import default_of
    try:
        _ok(await _simpan_kode(klien, uji, [{"code": "c1", "label": "Coretan"}, {"code": "KOTOR", "label": ""}, {"code": "C9", "label": ""}]))
        kode = _ok(await klien.get("/api/inspections/meta", headers=uji["a"]))["defect_codes"]
        assert [k["code"] for k in kode] == ["C1", "KOTOR", "C9"]
    finally:
        _ok(await _simpan_kode(klien, uji, default_of("qc.defect_codes")))


async def test_kode_lama_yang_sudah_tersimpan_tetap_terbaca(monkeypatch):
    from services import config_resolver, inspection_service

    async def lama(*_a, **_k):
        return [{"code": "ko", "label": "Kotor"}, {"code": "", "label": "x"}, {"code": "K O", "label": ""}, {"code": "KO", "label": "Noda"}]
    monkeypatch.setattr(config_resolver, "value_of", lama)
    assert await inspection_service.defect_codes(KSC) == [{"code": "KO", "label": "Noda"}, {"code": "K O", "label": ""}]


# ── Layar versi lama ─────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("rid,sama", [("g3ck-r1", False), ("g3ck-r2", True)], ids=["hasil_orang_lain", "hasil_sendiri"])
async def test_layar_versi_lama_tidak_menghapus_diam_diam(klien, uji, db, rid, sama):
    spk = _ok(await klien.post("/api/inspections/qc-4point", headers=uji["a"], json={"roll_ids": [rid]}))
    alamat, hp = f"/api/inspections/{spk['id']}/lines/{spk['lines'][0]['id']}/inspect", uji["a" if sama else "b"]
    satu = _ok(await klien.post(alamat, headers=hp, json={"part": "qc", "grade": "BS", "decision": "tolak", "remark": "Sobek", "defects": [{"point_value": 4, "count": 9}]}))
    r = await klien.post(alamat, headers=uji["a"], json={"part": "qc", "grade": "A", "decision": "terima"})
    d = r.json()["detail"]
    assert r.status_code == 409 and (d["code"], d["message"]) == ("BARIS_BERUBAH", LAMA)
    assert (d["tercatat"]["grade"], d["tercatat"]["points"], d["tercatat"]["remark"], d["tercatat"]["sendiri"]) == ("BS", 36, "Sobek", sama), "yang tercatat ikut dikirim untuk dibandingkan"
    kini = (await db.inspections.find_one({"id": spk["id"]}))["lines"][0]
    assert (kini["grade_after"], kini["qc_at"]) == ("BS", satu["lines"][0]["qc_at"]) and not kini.get("hasil_lama")
    # kiriman antrean HP versi lama: dibandingkan, bukan disuruh muat ulang
    r = await klien.post(alamat, json={"part": "qc", "grade": "A"}, headers={**uji["a"], "Idempotency-Key": f"g3ck-{rid}", "X-Idempotency-Auto": "true"})
    d = r.json()["detail"]
    assert r.status_code == 409 and d["message"] != LAMA and "Bandingkan" in d["message"] and d["tercatat"]["grade"] == "BS"
    _ok(await klien.post(alamat, headers=uji["a"], json={"part": "qc", "grade": "A", "decision": "terima", "seen": [d["tercatat"]["at"]]}))


async def test_layar_versi_lama_boleh_mengisi_baris_yang_masih_kosong(klien, uji):
    spk = _ok(await klien.post("/api/inspections/qc-4point", headers=uji["a"], json={"roll_ids": ["g3ck-r3"]}))
    _ok(await klien.post(f"/api/inspections/{spk['id']}/lines/{spk['lines'][0]['id']}/inspect", headers=uji["a"], json={"part": "qc", "grade": "A"}))


# ── Lebar ────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def induk(klien, uji, db):
    await db.product_categories.insert_one({"id": "cat_g3ck", "code": "G3CK KAIN", "name": "Kain G3CK", "kode2": "QK", "base_unit": "meter", "status": "active", "sort_order": 96})
    await db.suppliers.insert_one({"id": "sup_g3ck", "code": "SUP-G3CK", "name": "Pemasok G3CK", "kode_singkat": "KGK", "status": "active"})
    isi = {"name": "Induk Kode", "category": "Kain G3CK", "fabric_type": "woven", "stage": "finished", "gramasi": 120, "lebar": 150, "base_unit": "meter",
           "base_price": 50000, "pt_pendaftar": KSC, "asal": "lokal", "supplier_id": "sup_g3ck", "axes": [{"key": "color", "label": "Warna", "options": [{"label": "Biru"}]}]}
    return isi


@pytest.mark.parametrize("tulis,jadi", [("1,5 m", 1.5), ("60 inci", 1.524), ("150 cm", 1.5), ("1,45", 1.45), (160, 1.6)])
async def test_api_induk_menerima_lebar_bersatuan(klien, uji, induk, tulis, jadi):
    tpl = _ok(await klien.post("/api/product-templates", headers=uji["admin"], json={**induk, "name": f"Induk {tulis}", "lebar": tulis}))
    assert tpl["lebar"] == pytest.approx(jadi)
    assert _ok(await klien.patch(f"/api/product-templates/{tpl['id']}", headers=uji["admin"], json={"lebar": tulis}))["lebar"] == pytest.approx(jadi)
    for salah in ("12 meter", "lebar sekali", -5):
        r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=uji["admin"], json={"lebar": salah})
        assert r.status_code == 400 and "Lebar kain" in r.text, r.text


@pytest.mark.parametrize("lama", [16000, 0.05])
async def test_lebar_lama_di_luar_batas_tidak_menghalangi_simpan(klien, uji, induk, db, lama):
    h, urut = uji["admin"], f"{lama}"
    tpl = _ok(await klien.post("/api/product-templates", headers=h, json={**induk, "name": f"Induk lama {urut}"}))
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"lebar": lama}})
    alamat = f"/api/product-templates/{tpl['id']}"
    assert _ok(await klien.patch(alamat, headers=h, json={"lebar": lama, "description": "Diperbaiki"}))["lebar"] == lama, "lebar yang tidak diubah tidak diperiksa dan tidak berganti"
    assert (await klien.patch(alamat, headers=h, json={"lebar": lama * 2})).status_code == 400
    v = _ok(await klien.post(f"{alamat}/generate-variants", headers=h, json={}))["variants"][0]
    assert v["lebar"] == lama, "varian mewarisi lebar induknya apa adanya, bukan ditebak"
    produk = f"/api/products/{v['id']}"
    p = _ok(await klien.patch(produk, headers=h, json={"data": {"lebar": lama, "description": "Kain lama"}}))
    assert p["lebar"] == lama and p["description"] == "Kain lama" and any("Lebar" in w for w in p["domain_warnings"])
    assert _ok(await klien.patch(produk, headers=h, json={"data": {"description": "Tanpa lebar"}}))["lebar"] == lama
    r = await klien.patch(produk, headers=h, json={"data": {"lebar": lama * 2}})
    assert r.status_code == 400 and "Lebar kain" in r.text


async def test_impor_csv_lebar_lama_yang_tidak_diubah(klien, uji, db):
    await db.products.insert_one({"id": "prod_g3ck_csv", "sku": "G3CK-CSV", "name": "Kain CSV", "category": "Kain", "color": "Biru", "grade": "A", "motif": "Polos",
                                  "base_unit": "yard", "price": 1000, "gramasi": 180, "lebar": 16000, "stage": "finished", "fabric_type": "woven", "status": "active",
                                  "variant_attrs": {}, "uom_conversions": [], "created_at": now_iso(), "updated_at": now_iso()})

    async def impor(lebar: str) -> dict:
        berkas = f"sku,name,category,color,grade,stage,fabric_type,price,gramasi,lebar\nG3CK-CSV,Kain CSV,Kain,Biru,A,finished,woven,1000,190,{lebar}\n"
        return _ok(await klien.post("/api/master-data/import-products", headers=uji["admin"], files={"file": ("p.csv", berkas.encode(), "text/csv")}))
    hasil = await impor("16000")
    p = await db.products.find_one({"id": "prod_g3ck_csv"})
    assert hasil["updated"] == 1 and (p["gramasi"], p["lebar"]) == (190, 16000), hasil
    hasil = await impor("17000")
    assert not hasil["updated"] and "Lebar kain" in hasil["errors"][0]


@pytest.mark.parametrize("tulis,jadi", [("1,5", 1.5), ("150", 1.5), ("0,3", 0.3), ("4,5", 4.5), ("5,1", None), ("29 cm", None), ("0", None)])
def test_impor_bmm_memakai_batas_lebar_yang_sama(tulis, jadi):
    from services.bmm_import_service import _periksa_isian
    isi, alasan = _periksa_isian({"nama": "Kain", "warna": "Biru", "pemasok": "PT A", "asal": "Lokal", "grade": "A", "total_roll": 1, "total_yard": 50, "yards": [50],
                                  "lebar": tulis}, False)
    if jadi is None:
        assert isi is None and "30 cm dan 5 meter" in alasan, alasan
    else:
        assert not alasan and isi["lebar"] == jadi
