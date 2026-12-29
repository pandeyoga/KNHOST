"""G3-C putaran 3 — satu simpan = satu hasil utuh dari satu orang: yang tersimpan sama dengan yang dilihat petugas, tidak ada isian
hasil lama yang ikut terbawa, dan seluruh hasil yang digantikan masuk arsip. Berikut lebar, kode cacat, dan rak dari putaran yang sama."""
from __future__ import annotations

import base64
import re
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from pembantu_rqc import KSC, ambil, buat_qc2, dunia_rqc, nyalakan_qc2, pindai, setujui
from pembantu_rqc_qc import baris_spk, isi_baris, spk_retur, tugaskan
from services import hasil_baris as hb

pytestmark = pytest.mark.anyio

WH, KAIN = "wh_g3cu", "prod_g3cu"
JPG = b"\xff\xd8\xff\xe0" + b"kain" * 20
LAYAR = Path(__file__).resolve().parents[2] / "frontend/src/features/inspections/isianHasil.js"


def foto(ref: str) -> dict:
    return {"id": ref, "name": "cacat.jpg", "type": "image/jpeg", "data": base64.b64encode(JPG).decode()}


def roll(rid: str, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": "LOT-G3CU", "owner_entity_id": KSC, "entity_id": KSC, "warehouse_id": WH,
            "status": "available", "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "yard",
            "grade": "A", "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi):
    rak = [{"id": f"bin_g3cu_{x}", "code": f"G3CU-{x}", "capacity_rolls": 50} for x in "ABC"]
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Hasil Utuh", "code": "WH-G3CU", "active": True, "sharing_mode": "shared", "entity_ids": [],
                                    "zones": [{"id": "z1", "code": "Z1", "name": "Z1", "racks": [{"id": "r1", "code": "R1", "name": "R1", "levels": [
                                        {"id": "l1", "code": "L1", "name": "L1", "bins": rak}]}]}]})
    await db.products.insert_one({"id": KAIN, "sku": "G3CU-1", "name": "Kain Hasil Utuh", "base_unit": "yard", "unit": "yard", "active": True})
    await db.inventory_rolls.insert_many([roll(f"g3cu-r{i}") for i in range(1, 12)] + [roll("g3cu-rak", bin_id="bin_g3cu_A", bin_code="G3CU-A")])
    a, b = await akun("qc", entitas=(KSC,)), await akun("qc", entitas=(KSC,))
    m, n = await akun("md_quality", entitas=(KSC,)), await akun("md_quality", entitas=(KSC,))
    for u, nama in ((b, "Budi Kedua"), (n, "Nina Mutu")):
        await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
    return {"a": await sesi(a), "b": await sesi(b), "m": await sesi(m), "n": await sesi(n), "admin": {**kepala_admin, "X-Entity-Id": KSC},
            "gudang": await sesi(await akun("warehouse", entitas=(KSC,)))}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


def _baris(doc: dict, rid: str) -> dict:
    return next(ln for ln in doc["lines"] if ln["roll_id"] == rid)


async def _spk(klien, h, rid: str) -> dict:
    return _ok(await klien.post("/api/inspections/qc-4point", headers=h, json={"roll_ids": [rid]}))


async def _isi(klien, h, spk, rid, part="qc", **isi):
    return await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, rid)['id']}/inspect", headers=h, json={"part": part, **isi})


# ── Satu daftar isian ────────────────────────────────────────────────────────────────────────────────────────────────
def test_satu_daftar_isian_untuk_pengirim_penyimpan_arsip_dan_pembanding():
    from schemas_inspection import InspectionLineInspect
    js = LAYAR.read_text(encoding="utf-8")
    for bagian, isian in hb.ISIAN.items():
        potong = re.search(rf"^  {bagian}: \[(.*?)^  \]", js, re.S | re.M).group(1)
        assert set(re.findall(r'key: "(\w+)"', potong)) == set(isian), f"daftar {bagian} di layar dan di server harus sama"
    dikirim = set(InspectionLineInspect.model_fields) - {"part", "seen", "photos", "supplier_lot", "dye_lot", "shade_ref"}
    assert dikirim == {k for v in hb.ISIAN.values() for k in v}, "isian baru wajib masuk daftar"


PENUH = {"grade": "BS", "decision": "tolak", "defects": [{"point_value": 4, "count": 9, "code": "KO", "at_yard": 12.5}], "inspect_length_yard": 48.5,
         "gsm_actual": 175, "width_actual": 148, "yard_split": {"A": 10, "A1": 0, "B": 38.5}, "repair_note": "Dijahit ulang",
         "remark": "Sobek panjang di tepi", "photos": [foto("fb")]}


@pytest.mark.parametrize("rid,isi", [("g3cu-r1", {"grade": "A", "decision": "terima", "defects": [], "remark": "", "photos": [], "yard_split": {}, "repair_note": ""}),
                                     ("g3cu-r2", {"grade": "A"})], ids=["isian_kosong_dikirim", "isian_kosong_tidak_dikirim"])
async def test_hasil_lolos_menggantikan_hasil_gagal_seluruhnya(klien, uji, db, rid, isi):
    spk = await _spk(klien, uji["a"], rid)
    b = _baris(_ok(await _isi(klien, uji["b"], spk, rid, seen=[], **PENUH)), rid)
    a = _baris(_ok(await _isi(klien, uji["a"], spk, rid, seen=[b["qc_at"]], **isi)), rid)
    kini = hb.tercatat(a, "qc")
    sisa = {k: v for k, v in kini.items() if k in hb.ISIAN["qc"] and k not in ("grade", "decision") and v}
    assert not sisa and not kini["photos"] and kini["points"] == 0 and kini["grade"] == "A", f"terbawa dari hasil lama: {sisa}"
    [lama] = a["hasil_lama"]
    assert lama["by"] == "Budi Kedua" and [f["ref"] for f in lama["photos"]] == ["fb"] and lama["points"] == 36
    for k in ("grade", "decision", "inspect_length_yard", "gsm_actual", "width_actual", "yard_split", "repair_note", "remark"):
        assert lama[k] == PENUH[k], f"{k} tidak diarsipkan"
    assert (lama["defects"][0]["code"], lama["defects"][0]["at_yard"]) == ("KO", 12.5)
    _ok(await klien.post(f"/api/inspections/{spk['id']}/finish", headers=uji["admin"], json={"decision": "terima", "remark": "Selesai diperiksa"}))
    r = await db.inventory_rolls.find_one({"id": rid})
    assert r["status"] == "available" and r["grade"] == "A" and not (r["inspection"].get("hold") or {}).get("held"), "roll lolos tidak boleh ikut tertahan"
    tutup = _baris(await db.inspections.find_one({"id": spk["id"]}), rid)
    assert "ditahan" not in str(tutup.get("qc_result") or "") and tutup["decision"] != "tolak"


async def test_hasil_gagal_menggantikan_hasil_lolos(klien, uji, db):
    spk = await _spk(klien, uji["a"], "g3cu-r3")
    a = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cu-r3", seen=[], grade="A", decision="terima", remark="Rapi")), "g3cu-r3")
    _ok(await _isi(klien, uji["b"], spk, "g3cu-r3", seen=[a["qc_at"]], **PENUH))
    _ok(await klien.post(f"/api/inspections/{spk['id']}/finish", headers=uji["admin"], json={"decision": "terima", "remark": "Selesai diperiksa"}))
    r = await db.inventory_rolls.find_one({"id": "g3cu-r3"})
    assert r["status"] == "blocked" and "Sobek panjang di tepi" in str(r) and "Rapi" not in str(r.get("inspection"))


async def test_isi_hasil_sendiri_yang_diubah_tetap_ada_jejaknya(klien, uji):
    spk = await _spk(klien, uji["a"], "g3cu-r4")
    satu = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cu-r4", seen=[], grade="B", remark="Kotor")), "g3cu-r4")
    dua = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cu-r4", seen=[satu["qc_at"]], grade="A")), "g3cu-r4")
    assert [(h["grade"], h["remark"]) for h in dua["hasil_lama"]] == [("B", "Kotor")] and dua["qc_remark"] == ""
    tiga = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cu-r4", seen=[dua["qc_at"]], grade="A")), "g3cu-r4")
    assert len(tiga["hasil_lama"]) == 1, "menyimpan isi yang sama tidak menambah arsip"


async def test_bentrok_dengan_hasil_sendiri_tidak_menyebut_orang_lain(klien, uji):
    """Antrean versi lama tidak membawa penanda: bentroknya bisa dengan hasil petugas itu sendiri dari layar lain."""
    spk = await _spk(klien, uji["a"], "g3cu-r5")
    _ok(await _isi(klien, uji["b"], spk, "g3cu-r5", grade="A"))
    r = await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, 'g3cu-r5')['id']}/inspect", json={"part": "qc", "grade": "B"},
                         headers={**uji["b"], "Idempotency-Key": "g3cu-lama", "X-Idempotency-Auto": "true"})
    d = r.json()["detail"]
    assert r.status_code == 409 and d["tercatat"]["sendiri"] is True and "Budi Kedua" not in d["message"] and "Anda" in d["message"]
    r = await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, 'g3cu-r5')['id']}/inspect", json={"part": "qc", "grade": "B"},
                         headers={**uji["a"], "Idempotency-Key": "g3cu-lama2", "X-Idempotency-Auto": "true"})
    assert r.json()["detail"]["tercatat"]["sendiri"] is False and "Budi Kedua" in r.json()["detail"]["message"]


# ── MD Quality ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_hasil_warna_utuh_dan_roll_tetap_ditahan(klien, uji, db):
    spk = await _spk(klien, uji["admin"], "g3cu-r6")
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "po_receipt", "md_only": True}})
    satu = _baris(_ok(await _isi(klien, uji["n"], spk, "g3cu-r6", "md_quality", seen=[], color_result="tolak", handfeel_result="beda", handfeel_score=2, delta_e=3.4,
                                 remark="Warna turun", photos=[foto("mn")])), "g3cu-r6")
    assert satu["hold"] is True
    r = await _isi(klien, uji["m"], spk, "g3cu-r6", "md_quality", seen=[], color_result="sesuai")
    t = r.json()["detail"]["tercatat"]
    assert r.status_code == 409 and t["ditahan"] is True
    assert (t["color_result"], t["handfeel_result"], t["handfeel_score"], t["delta_e"], t["remark"]) == ("tolak", "beda", 2, 3.4, "Warna turun")
    dua = _baris(_ok(await _isi(klien, uji["m"], spk, "g3cu-r6", "md_quality", seen=[satu["md_quality_at"]], color_result="sesuai")), "g3cu-r6")
    kini = hb.tercatat(dua, "md_quality")
    assert {k: v for k, v in kini.items() if k in hb.ISIAN["md_quality"] and v} == {"color_result": "sesuai"} and not kini["photos"]
    [lama] = dua["hasil_lama"]
    assert (lama["by"], lama["handfeel_result"], lama["handfeel_score"], lama["delta_e"], lama["remark"]) == ("Nina Mutu", "beda", 2, 3.4, "Warna turun")
    assert dua["hold"] is True, "mengganti hasil tidak melepas tahanan"
    gulungan = await db.inventory_rolls.find_one({"id": "g3cu-r6"})
    assert gulungan["status"] == "blocked" and gulungan["inspection"]["handfeel_result"] == "" and gulungan["inspection"]["delta_e"] is None
    meta = _ok(await klien.get("/api/inspections/meta", headers=uji["m"]))["pelepas_tahanan"]
    assert "MD Quality" in meta["po_receipt"] and "MD Quality" not in meta["qc_4point"] and meta["qc_4point"]


async def test_dua_bagian_tidak_saling_menyentuh(klien, uji, db):
    """SPK gabungan: hasil cacat yang baru tidak mengosongkan hasil warna, dan sebaliknya; barang yang ditolak MD Quality tetap ditolak."""
    spk = await _spk(klien, uji["admin"], "g3cu-r7")
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "production_order", "md_only": False}})
    _ok(await _isi(klien, uji["n"], spk, "g3cu-r7", "md_quality", seen=[], color_result="sesuai", handfeel_score=4, remark="Warna baik", photos=[foto("mn")]))
    ln = _baris(_ok(await _isi(klien, uji["b"], spk, "g3cu-r7", seen=[], **PENUH)), "g3cu-r7")
    assert (ln["color_result"], ln["handfeel_score"], ln["md_remark"], [f["ref"] for f in ln["md_photos"]]) == ("sesuai", 4, "Warna baik", ["mn"])
    ln = _baris(_ok(await _isi(klien, uji["n"], spk, "g3cu-r7", "md_quality", seen=[ln["md_quality_at"]], color_result="sesuai")), "g3cu-r7")
    assert (ln["grade_after"], ln["qc_remark"], ln["gsm_actual"], ln["yard_split"], [f["ref"] for f in ln["qc_photos"]]) == \
        ("BS", PENUH["remark"], 175, PENUH["yard_split"], ["fb"])
    await db.inspections.update_one({"id": spk["id"], "lines.roll_id": "g3cu-r7"}, {"$set": {"lines.$.md_quality_decision": {"action": "reject"}}})
    ln = _baris(_ok(await _isi(klien, uji["b"], spk, "g3cu-r7", seen=[ln["qc_at"]], grade="A", decision="terima")), "g3cu-r7")
    assert ln["decision"] == "tolak"


async def test_isian_gabungan_menyimpan_foto_di_bagiannya(klien, uji, db):
    """Akun yang memegang kedua bagian mengirim semuanya sekaligus: foto kain tetap milik bagian warna, foto baru masuk bagian cacat."""
    spk = await _spk(klien, uji["admin"], "g3cu-r11")
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "production_order", "md_only": False}})
    _ok(await _isi(klien, uji["admin"], spk, "g3cu-r11", grade="A", photos=[foto("c1")]))
    ada = _baris(_ok(await _isi(klien, uji["admin"], spk, "g3cu-r11", part="md_quality", color_result="sesuai", photos=[foto("k1")])), "g3cu-r11")
    ln = _baris(_ok(await _isi(klien, uji["admin"], spk, "g3cu-r11", part="", grade="A", color_result="sesuai", handfeel_result="sesuai", remark="Noda di tepi",
                               seen=[ada["qc_at"], ada["md_quality_at"]], photos=[{"id": "c1"}, {"id": "k1"}, foto("c2")])), "g3cu-r11")
    assert [[f["ref"] for f in ln[k]] for k in ("qc_photos", "md_photos")] == [["c1", "c2"], ["k1"]]
    assert (ln["qc_remark"], ln["md_remark"]) == ("Noda di tepi", ""), "catatan pemeriksa cacat tidak disalin menjadi catatan MD Quality"


async def test_catatan_gabungan_lama_tidak_diwarisi(klien, uji, db):
    """Hasil sebelum catatan QC dan MD Quality dipisah menyimpan satu `remark`."""
    spk = await _spk(klien, uji["a"], "g3cu-r8")
    lama = {"grade_after": "B", "remark": "Catatan lama", "qc_at": "2026-01-01T00:00:00+00:00", "qc_by": "Petugas Lama", "inspected_at": "2026-01-01T00:00:00+00:00"}
    await db.inspections.update_one({"id": spk["id"], "lines.roll_id": "g3cu-r8"}, {"$set": {f"lines.$.{k}": v for k, v in lama.items()}})
    ln = _baris(_ok(await _isi(klien, uji["a"], spk, "g3cu-r8", seen=[lama["qc_at"]], grade="A")), "g3cu-r8")
    assert ln["qc_remark"] == "" and ln["remark"] == "" and ln["hasil_lama"][0]["remark"] == "Catatan lama"


# ── Retur ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_retur_nasib_barang_ikut_dibandingkan_dan_diarsipkan(klien, uji, db, kepala_admin, sesi):
    dunia = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    h, r1 = await sesi(dunia["sales"]), dunia["rolls"]["R1"]
    [ret] = await buat_qc2(klien, h, dunia, [{"kode": "R1"}])
    await setujui(klien, kepala_admin, ret["id"])
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(ret["id"]))["id"])
    await ambil(klien, h, ret["id"], r1["roll_no"])
    await pindai(klien, kepala_admin, ret["id"], "received", r1["roll_no"], dunia["rcm"])
    satu = {"grade": "BS", "condition": "damaged", "actual_qty": 40, "fate": "potong", "cut_from": 5, "cut_to": 9, "cut_treatment": "dispose",
            "cause": "pelanggan", "finding": "Terkena noda minyak", "remark": "Noda"}
    _ok(await isi_baris(klien, kepala_admin, spk["id"], r1["id"], seen=[], **satu))
    dua = {"grade": "A", "condition": "ok", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}
    r = await isi_baris(klien, kepala_admin, spk["id"], r1["id"], seen=[], **dua)
    t = r.json()["detail"]["tercatat"]
    assert r.status_code == 409 and {k: t[k] for k in satu} == satu
    ln = await baris_spk(spk["id"], r1["id"])
    _ok(await isi_baris(klien, kepala_admin, spk["id"], r1["id"], seen=[ln["qc_at"]], **dua))
    ln = await baris_spk(spk["id"], r1["id"])
    kini = hb.tercatat(ln, "qc")
    assert {k: kini[k] for k in dua} == dua and not any(kini[k] for k in ("cut_from", "cut_to", "cut_treatment", "finding", "remark"))
    assert {k: ln["hasil_lama"][-1][k] for k in satu} == satu


# ── Lebar ────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("tulis,jadi", [("150", 1.5), (150, 1.5), ("1,5", 1.5), ("1.5 m", 1.5), ("150cm", 1.5), ("60 inci", 1.524), ("44\"", 1.1176), ("0,3 m", 0.3),
                                        ("5 meter", 5), ("", 0), (None, 0), (0, 0)])
def test_lebar_dibaca_menurut_satuannya(tulis, jadi):
    from services.uom_service import lebar_isian
    assert lebar_isian(tulis) == pytest.approx(jadi)


@pytest.mark.parametrize("tulis", ["5 cm", "29 cm", "0,29", "501", "6", "12 meter", "15000", "sesuai sample", "60 yard", "-5"])
def test_lebar_di_luar_batas_ditolak(tulis):
    from services.uom_service import lebar_isian
    with pytest.raises(ValueError, match="30 cm dan 5 meter"):
        lebar_isian(tulis)


async def test_impor_kolom_lebar_kosong_tidak_menghapus_lebar(klien, uji, db):
    await db.products.insert_one({"id": "prod_g3cu_csv", "sku": "G3CU-CSV", "name": "Kain CSV", "category": "Kain", "color": "Biru", "grade": "A", "motif": "Polos",
                                  "base_unit": "yard", "price": 1000, "gramasi": 180, "lebar": 1.5, "stage": "finished", "fabric_type": "woven", "status": "active",
                                  "variant_attrs": {}, "uom_conversions": [], "created_at": now_iso(), "updated_at": now_iso()})

    async def impor(judul: str, isi: str) -> dict:
        berkas = f"sku,name,category,color,grade,stage,fabric_type,price,{judul}\nG3CU-CSV,Kain CSV,Kain,Biru,A,finished,woven,2500,{isi}\n"
        return _ok(await klien.post("/api/master-data/import-products", headers=uji["admin"], files={"file": ("p.csv", berkas.encode(), "text/csv")}))

    hasil = await impor("gramasi,lebar", ",")
    p = await db.products.find_one({"id": "prod_g3cu_csv"})
    assert hasil["updated"] == 1, hasil
    # PP-08 (A13): harga barang yang sudah ada tidak lagi diganti lewat impor barang; kolomnya dilewati dan disebut, isian lain tetap masuk.
    assert (p["price"], p["lebar"], p["gramasi"]) == (1000, 1.5, 180) and not p.get("needs_review")
    assert [(x["kode"], x["kolom"]) for x in hasil["diabaikan"]] == [("G3CU-CSV", "Harga jual")] and "Harga per PT" in hasil["diabaikan"][0]["alasan"]
    await impor("gramasi,lebar", "200,160 cm")
    p = await db.products.find_one({"id": "prod_g3cu_csv"})
    assert (p["lebar"], p["gramasi"]) == (1.6, 200)
    hasil = await impor("gramasi,lebar", "200,5 cm")
    assert not hasil["updated"] and "Lebar kain 5 cm" in hasil["errors"][0]


async def test_lebar_pesanan_khusus_lewat_pintu_yang_sama():
    from services.special_order_items import ItemError, build_items, lebar_pesanan
    barang = {"source_type": "customer_reference", "request_types": ["handfeel"], "quantity": 10, "description": "Kain contoh"}
    for tulis, jadi in (("150 cm", 150), (1.5, 150), ("60 inci", 152.4), (None, None)):
        assert lebar_pesanan(tulis, "Item 1") == jadi
    with pytest.raises(ItemError, match="Item 1: Lebar kain 5 cm"):
        await build_items([{**barang, "lebar": "5 cm"}], KSC)


# ── Kode cacat, rak ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_arti_kode_cacat_dari_pengaturan(klien, uji):
    from services.config_resolver import set_value
    kode = _ok(await klien.get("/api/inspections/meta", headers=uji["a"]))["defect_codes"]
    assert [k["code"] for k in kode] == ["CG", "KO", "BL", "M", "CR", "BT"] and not any(k["label"] for k in kode), "artinya diisi pemilik, tidak dikarang"
    await set_value("qc.defect_codes", [{"code": "ko", "label": "Kotor"}, {"code": "XY", "label": ""}], scope_type="global", actor="Uji", reason="uji arti kode")
    try:
        assert _ok(await klien.get("/api/inspections/meta", headers=uji["a"]))["defect_codes"] == [{"code": "KO", "label": "Kotor"}, {"code": "XY", "label": ""}]
    finally:
        await set_value("qc.defect_codes", kode, scope_type="global", actor="Uji", reason="selesai uji")


async def test_rak_berubah_menyebut_letaknya_tanpa_menuduh(klien, uji):
    taruh = lambda rak, **k: klien.post("/api/inventory/putaway", headers=uji["gudang"], json={"roll_id": "g3cu-rak", "bin_id": f"bin_g3cu_{rak}", **k})  # noqa: E731
    _ok(await taruh("B", seen_bin_id="bin_g3cu_A"))
    d = (await taruh("C", seen_bin_id="bin_g3cu_A")).json()["detail"]
    assert d["code"] == "RAK_BERUBAH" and d["bin_code"] == "G3CU-B" and "G3CU-B" in d["message"] and "orang lain" not in d["message"]
    _ok(await taruh("C", seen_bin_id="bin_g3cu_B"))
