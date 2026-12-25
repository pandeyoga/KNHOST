"""G3-C putaran 2 — dua orang mengerjakan barang yang sama: hasil yang sudah tercatat tidak tertimpa kiriman yang ditulis sebelum
hasil itu ada, satu kedatangan tidak punya dua SPK 4 poin yang terbuka, dan lebar kain selalu tersimpan dalam meter."""
from __future__ import annotations

import asyncio
import base64

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis

pytestmark = pytest.mark.anyio

KSC, WH, KAIN = "ent_ksc", "wh_g3cb", "prod_g3cb"
KUNCI, OTOMATIS = "Idempotency-Key", {"X-Idempotency-Auto": "true"}
JPG = b"\xff\xd8\xff\xe0" + b"kain" * 20


def foto(ref: str) -> dict:
    return {"id": ref, "name": "cacat.jpg", "type": "image/jpeg", "data": base64.b64encode(JPG).decode()}


def roll(rid: str, status: str = "available", **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": "LOT-G3CB", "owner_entity_id": KSC, "entity_id": KSC,
            "warehouse_id": WH, "status": status, "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0,
            "length_reserved": 0.0, "unit": "yard", "grade": "A", "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    rak = [{"id": f"bin_g3cb_{x}", "code": f"G3CB-{x}", "capacity_rolls": 50} for x in ("A", "B", "C")]
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Dua Orang", "code": "WH-G3CB", "active": True, "sharing_mode": "shared", "entity_ids": [],
                                    "zones": [{"id": "z1", "code": "Z1", "name": "Z1", "racks": [{"id": "r1", "code": "R1", "name": "R1", "levels": [
                                        {"id": "l1", "code": "L1", "name": "L1", "bins": rak}]}]}]})
    await db.products.insert_one({"id": KAIN, "sku": "G3CB-1", "name": "Kain Dua Orang", "base_unit": "yard", "unit": "yard", "active": True})
    for t in ("tk_g3cb1", "tk_g3cb2", "tk_g3cb3"):
        await db.wms_tasks.insert_one({"id": t, "flow_type": "inbound", "status": "qc_pending", "po_id": "", "po_number": f"PO-{t}", "product_id": KAIN,
                                       "warehouse_id": WH, "entity_id": KSC, "unit": "yard", "expected_qty": 100.0, "received_qty": 100.0,
                                       "created_at": now_iso(), "updated_at": now_iso()})
    await db.inventory_rolls.insert_many(
        [roll(f"g3cb-r{i}") for i in range(1, 9)] + [roll(f"g3cb-t{n}{x}", "quarantine", qc_task_id=f"tk_g3cb{n}") for n in (1, 2, 3) for x in "abc"]
        + [roll("g3cb-rak", bin_id="bin_g3cb_A", bin_code="G3CB-A")])
    a, b = await akun("qc", entitas=(KSC,)), await akun("qc", entitas=(KSC,))
    await db.users.update_one({"id": b["id"]}, {"$set": {"name": "Budi Kedua"}})
    return {"a": await sesi(a), "b": await sesi(b), "md": await sesi(await akun("md_quality", entitas=(KSC,))),
            "gudang": await sesi(await akun("warehouse", entitas=(KSC,))), "admin": kepala_admin, "akun_a": a, "akun_b": b}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


async def _spk(klien, h, **isi) -> dict:
    return _ok(await klien.post("/api/inspections/qc-4point", headers=h, json=isi))


def _baris(doc: dict, rid: str) -> dict:
    return next(ln for ln in doc["lines"] if ln["roll_id"] == rid)


async def _isi(klien, h, spk, rid, *, kunci="", otomatis=False, **isi):
    kepala = {**h, **({KUNCI: kunci} if kunci else {}), **(OTOMATIS if otomatis else {})}
    return await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, rid)['id']}/inspect", headers=kepala, json={"part": "qc", **isi})


HASIL_A = {"grade": "A", "decision": "terima", "defects": [{"point_value": 1, "count": 1}], "photos": [foto("fa")]}
HASIL_B = {"grade": "BS", "decision": "tolak", "defects": [{"point_value": 4, "count": 9}], "remark": "Sobek panjang", "photos": [foto("fb")]}


# ── Butir 1: hasil lama dari antrean HP ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("penanda", [{"seen": []}, {}], ids=["hp_baru", "hp_versi_lama"])
async def test_antrean_lama_tidak_menimpa_hasil_petugas_lain(klien, uji, db, penanda):
    rid = "g3cb-r1" if penanda else "g3cb-r2"
    spk = await _spk(klien, uji["a"], roll_ids=[rid])
    tercatat = _baris(_ok(await _isi(klien, uji["b"], spk, rid, kunci=f"b-{rid}", seen=[], **HASIL_B)), rid)
    roll_b = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "inspection": 1, "grade": 1})
    r = await _isi(klien, uji["a"], spk, rid, kunci=f"a-{rid}", otomatis=True, **HASIL_A, **penanda)   # A mengisi sebelum B, terkirim sesudahnya
    assert r.status_code == 409, r.text[:300]
    d = r.json()["detail"]
    assert d["code"] == "BARIS_BERUBAH" and "Budi Kedua" in d["message"]
    t = d["tercatat"]
    assert (t["by"], t["grade"], t["decision"], t["points"], t["remark"]) == ("Budi Kedua", "BS", "tolak", 36, "Sobek panjang")
    assert t["at"] == tercatat["qc_at"] and [f["ref"] for f in t["photos"]] == ["fb"] and "path" not in t["photos"][0]
    kini = _baris(await db.inspections.find_one({"id": spk["id"]}), rid)
    assert (kini["grade_after"], kini["decision"], kini["qc_by"]) == ("BS", "tolak", "Budi Kedua") and [f["ref"] for f in kini["qc_photos"]] == ["fb"]
    assert await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "inspection": 1, "grade": 1}) == roll_b, "rollnya tidak ikut berubah"


async def test_memilih_hasil_sendiri_menyimpan_hasil_yang_digantikan(klien, uji, db):
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r3"])
    b = _baris(_ok(await _isi(klien, uji["b"], spk, "g3cb-r3", seen=[], **HASIL_B)), "g3cb-r3")
    a = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cb-r3", seen=[b["qc_at"]], **HASIL_A)), "g3cb-r3")
    assert a["grade_after"] == "A" and [f["ref"] for f in a["qc_photos"]] == ["fa"]
    lama = a["hasil_lama"][-1]
    assert (lama["by"], lama["grade"], lama["decision"], lama["points"], lama["part"]) == ("Budi Kedua", "BS", "tolak", 36, "qc") and lama["replaced_by"] == a["qc_by"]
    r = await klien.get(f"/api/inspections/{spk['id']}/lines/{a['id']}/photos/{b['qc_photos'][0]['id']}", headers=uji["a"])
    assert r.status_code == 200 and r.content == JPG, "foto hasil yang digantikan masih bisa dibuka"
    # Isian yang tadinya antre membawa foto dari hasil sendiri yang sudah digantikan orang lain: fotonya tetap dikenali.
    b2 = _baris(_ok(await _isi(klien, uji["b"], spk, "g3cb-r3", seen=[a["qc_at"]], **HASIL_B)), "g3cb-r3")
    a2 = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cb-r3", seen=[a["qc_at"], b2["qc_at"]], **{**HASIL_A, "photos": [{"id": "fa"}]})), "g3cb-r3")
    assert [f["ref"] for f in a2["qc_photos"]] == ["fa"]
    n = len(a2["hasil_lama"])
    a3 = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cb-r3", seen=[a2["qc_at"]], **HASIL_A)), "g3cb-r3")
    assert len(a3["hasil_lama"]) == n, "memperbaiki hasil sendiri tidak menambah arsip"
    dok = await db.inspections.find_one({"id": spk["id"]})
    assert any("Budi Kedua" in str(h.get("detail") or h.get("note") or h) for h in dok["history"][-2:]), "riwayat menyebut hasil siapa yang digantikan"


async def test_kiriman_sendiri_yang_jawabannya_hilang_boleh_diperbaiki(klien, uji):
    """HP mengirim, server mencatat, jawabannya hilang di jalan; petugas memperbaiki lalu menyimpan lagi: bukan milik orang lain."""
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r4"])
    _ok(await _isi(klien, uji["a"], spk, "g3cb-r4", kunci="hilang-1", seen=[], grade="A"))
    d = _ok(await _isi(klien, uji["a"], spk, "g3cb-r4", kunci="hilang-2", otomatis=True, seen=["hilang-1"], grade="B"))
    assert _baris(d, "g3cb-r4")["grade_after"] == "B"


async def test_dua_kiriman_bersamaan_satu_yang_tercatat(klien, uji, db):
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r5"])
    j = await asyncio.gather(_isi(klien, uji["a"], spk, "g3cb-r5", kunci="bareng-a", seen=[], **HASIL_A),
                             _isi(klien, uji["b"], spk, "g3cb-r5", kunci="bareng-b", seen=[], **HASIL_B))
    assert sorted(r.status_code for r in j) == [200, 409], [r.text[:200] for r in j]
    menang = "BS" if j[1].status_code == 200 else "A"
    kini = _baris(await db.inspections.find_one({"id": spk["id"]}), "g3cb-r5")
    r = await db.inventory_rolls.find_one({"id": "g3cb-r5"})
    assert kini["grade_after"] == menang == r["grade"] and [f["ref"] for f in kini["qc_photos"]] == ["fb" if menang == "BS" else "fa"]


async def test_hasil_warna_tidak_menghalangi_hasil_cacat(klien, uji, db):
    """SPK gabungan: bagian warna diisi MD Quality dan bagian cacat diisi QC, masing-masing dengan penandanya sendiri."""
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r6"])
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "po_receipt"}})
    alamat = f"/api/inspections/{spk['id']}/lines/{_baris(spk, 'g3cb-r6')['id']}/inspect"
    _ok(await klien.post(alamat, headers=uji["md"], json={"part": "md_quality", "color_result": "sesuai", "handfeel_result": "sesuai", "seen": []}))
    d = _ok(await klien.post(alamat, headers=uji["a"], json={"part": "qc", "grade": "A", "seen": []}))
    ln = _baris(d, "g3cb-r6")
    assert ln["color_result"] == "sesuai" and ln["grade_after"] == "A" and not ln.get("hasil_lama")
    r = await klien.post(alamat, headers=uji["md"], json={"part": "md_quality", "color_result": "tolak", "handfeel_result": "sesuai", "seen": []})
    assert r.status_code == 409 and r.json()["detail"]["tercatat"]["color_result"] == "sesuai"


# ── Butir 2: satu kedatangan, satu SPK 4 poin yang terbuka ───────────────────────────────────────────────────────────
async def test_dua_petugas_menekan_periksa_bersamaan(klien, uji, db):
    j = await asyncio.gather(*(_spk(klien, uji[x], task_id="tk_g3cb1") for x in "abab"))
    assert len({d["id"] for d in j}) == 1
    assert await db.inspections.count_documents({"kind": "qc_4point", "source_task_id": "tk_g3cb1"}) == 1
    # Roll-roll yang sama dari daftar roll juga menunjuk SPK yang sudah terbuka itu.
    assert (await _spk(klien, uji["b"], roll_ids=["g3cb-t1a"]))["id"] == j[0]["id"]


async def test_sebagian_roll_sudah_di_spk_terbuka(klien, uji):
    satu = await _spk(klien, uji["a"], task_id="tk_g3cb2", roll_ids=["g3cb-t2a"])
    dua = await _spk(klien, uji["b"], task_id="tk_g3cb2")
    assert dua["id"] != satu["id"] and {ln["roll_id"] for ln in dua["lines"]} == {"g3cb-t2b", "g3cb-t2c"}, "SPK baru hanya untuk roll yang belum punya SPK"
    assert satu["number"] in dua["remark"]


async def test_daftar_basi_sesudah_spk_selesai(klien, uji, db):
    """Petugas menekan Periksa dari daftar yang belum dimuat ulang, padahal kedatangan itu sudah selesai diperiksa."""
    satu = await _spk(klien, uji["a"], task_id="tk_g3cb3")
    await db.inspections.update_one({"id": satu["id"]}, {"$set": {"status": "completed"}})
    assert (await _spk(klien, uji["b"], task_id="tk_g3cb3", hanya_pertama=True))["id"] == satu["id"]
    lagi = await _spk(klien, uji["a"], task_id="tk_g3cb3")
    assert lagi["id"] != satu["id"], "memeriksa ulang dengan sengaja tetap bisa"
    # Data lama yang sudah terlanjur dobel tidak membuat galat: yang terbaru dipakai.
    kembar = {**(await db.inspections.find_one({"id": lagi["id"]}, {"_id": 0})), "id": "ins_kembar", "number": "INS-KEMBAR", "created_at": "2099-01-01"}
    await db.inspections.insert_one(kembar)
    assert (await _spk(klien, uji["b"], task_id="tk_g3cb3"))["id"] == "ins_kembar"


# ── Butir 3: lebar selalu meter ──────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("tulis,jadi", [("150", 1.5), ("1,5", 1.5), ("150 cm", 1.5), ("", 0)])
async def test_impor_csv_lebar(tulis, jadi):
    from routers.admin import _validate_and_enrich_product
    prod, galat = _validate_and_enrich_product({"sku": "G3CB-CSV", "name": "Kain CSV", "price": "1000", "gramasi": "180", "lebar": tulis}, 0)
    assert not galat, galat
    assert prod["lebar"] == jadi


async def test_lebar_mustahil_ditolak(klien, uji):
    from routers.admin import _validate_and_enrich_product
    prod, galat = _validate_and_enrich_product({"sku": "G3CB-CSV", "name": "Kain CSV", "price": "1000", "lebar": "15000"}, 0)
    assert prod is None and "lebar" in galat.lower()


async def test_lebar_induk_dan_produk(klien, uji, db):
    h = {**uji["admin"], "X-Entity-Id": KSC}
    await db.product_categories.insert_one({"id": "cat_g3cb", "code": "G3CB KAIN", "name": "Kain G3CB", "kode2": "QG", "base_unit": "meter", "status": "active", "sort_order": 97})
    await db.suppliers.insert_one({"id": "sup_g3cb", "code": "SUP-G3CB", "name": "Pemasok G3CB", "kode_singkat": "KGB", "status": "active"})
    isi = {"name": "Induk Lebar", "category": "Kain G3CB", "fabric_type": "woven", "stage": "finished", "gramasi": 120, "lebar": 150, "base_unit": "meter",
           "base_price": 50000, "pt_pendaftar": KSC, "asal": "lokal", "supplier_id": "sup_g3cb", "axes": [{"key": "color", "label": "Warna", "options": [{"label": "Biru"}]}]}
    tpl = _ok(await klien.post("/api/product-templates", headers=h, json=isi))
    assert tpl["lebar"] == 1.5
    varian = _ok(await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=h, json={}))["variants"][0]
    assert varian["lebar"] == 1.5
    r = await klien.post("/api/product-templates", headers=h, json={**isi, "name": "Induk Mustahil", "lebar": 15000})
    assert r.status_code == 400 and "lebar" in r.text.lower()
    alamat = f"/api/product-templates/{tpl['id']}"
    ubah = klien.patch
    assert _ok(await ubah(alamat, headers=h, json={"lebar": 160}))["lebar"] == 1.6
    assert (await ubah(alamat, headers=h, json={"lebar": 16000})).status_code == 400
    produk = f"/api/products/{KAIN}"   # varian mengikuti lebar induknya; yang bisa diubah langsung hanya barang tanpa induk
    assert _ok(await ubah(produk, headers=h, json={"data": {"lebar": "145", "fabric_type": "woven", "gramasi": 120}}))["lebar"] == 1.45
    assert (await ubah(produk, headers=h, json={"data": {"lebar": 14500}})).status_code == 400


# ── Butir 4 dan pemakai antrean lain ─────────────────────────────────────────────────────────────────────────────────
async def test_ambil_ditekan_dua_kali_oleh_orang_yang_sama(klien, uji, db):
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r7"])
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"status": "draft", "assigned_to": "", "assigned_name": ""}})
    # Yang boleh mengambil hanya yang boleh mengisi hasilnya: cacat = izin QC, warna dan handfeel = izin MD Quality.
    alamat = f"/api/inspections/{spk['id']}/ambil"
    assert (await klien.post(alamat, headers=uji["md"])).status_code == 403
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "po_receipt", "md_only": True}})
    assert [(await klien.post(alamat, headers=uji[x])).status_code for x in ("gudang", "a")] == [403, 403]
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "qc_4point", "md_only": False}})
    satu = _ok(await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["a"]))
    dua = _ok(await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["a"]))
    assert dua["assigned_to"] == uji["akun_a"]["id"] == satu["assigned_to"] and len(dua["history"]) == len(satu["history"])
    r = await klien.post(f"/api/inspections/{spk['id']}/ambil", headers=uji["b"])
    assert r.status_code == 400 and "sudah dipegang" in r.text


async def test_taruh_rak_dari_antrean_tidak_memindahkan_roll_yang_sudah_dipindah(klien, uji, db):
    taruh = lambda rak, **k: klien.post("/api/inventory/putaway", headers=uji["gudang"], json={"roll_id": "g3cb-rak", "bin_id": f"bin_g3cb_{rak}", **k})  # noqa: E731
    _ok(await taruh("B", seen_bin_id="bin_g3cb_A"))
    r = await taruh("C", seen_bin_id="bin_g3cb_A")   # ditulis sewaktu rollnya masih di rak A
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RAK_BERUBAH" and "G3CB-B" in r.json()["detail"]["message"]
    assert (await db.inventory_rolls.find_one({"id": "g3cb-rak"}))["bin_id"] == "bin_g3cb_B"
    _ok(await taruh("B", seen_bin_id="bin_g3cb_A"))   # tujuannya sama: tidak ada yang berubah, tidak perlu ditolak
    _ok(await taruh("C"))   # layar yang tidak mengirim penanda berjalan seperti biasa


# ── Butir 5: jenis dan letak cacat dari HP ───────────────────────────────────────────────────────────────────────────
async def test_letak_cacat_dari_hp(klien, uji, db):
    """HP menulis letak persis (yard ke berapa); interval lembar inspeksinya diturunkan server, jadi lembar di komputer ikut terisi."""
    spk = await _spk(klien, uji["a"], roll_ids=["g3cb-r8"])
    cacat = [{"point_value": 2, "count": 1, "code": "ko", "at_yard": 32.5}, {"point_value": 1, "count": 3}]
    ln = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cb-r8", grade="A", defects=cacat, seen=[])), "g3cb-r8")
    rinci, polos = ln["defects"]
    assert (rinci["code"], rinci["at_yard"], rinci["interval"], rinci["from_yard"], rinci["to_yard"]) == ("KO", 32.5, 2, 30, 45)
    assert "interval" not in polos and "at_yard" not in polos and ln["points_snapshot"] == 5, "yang tidak dirinci tetap terhitung"
    r = await _isi(klien, uji["a"], spk, "g3cb-r8", grade="A", defects=[{"point_value": 2, "count": 1, "at_yard": 9000}], seen=[ln["qc_at"]])
    assert r.status_code == 400 and "yard 9.000" in r.text
    r = await _isi(klien, uji["a"], spk, "g3cb-r8", grade="A", defects=[{"point_value": 2, "count": 1, "at_yard": 60}], seen=[ln["qc_at"]])
    assert r.status_code == 400 and "50 yard" in r.text, "roll 50 yard, panjangnya belum diukur"
    r = await _isi(klien, uji["a"], spk, "g3cb-r8", grade="A", defects=[{"point_value": 2, "count": 1, "at_yard": 60}], inspect_length_yard=62, seen=[ln["qc_at"]])
    assert _baris(_ok(r), "g3cb-r8")["defects"][0]["at_yard"] == 60, "panjang yang diukur lebih dipercaya daripada label"
