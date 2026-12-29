"""PP-17 — mutu kain tidak berubah sendiri: roll B tetap B dari datang sampai terkirim, dan siapa pun yang mengubahnya lewat satu pintu.

Hitungan tangan (roll 50 m, modal 10.000 per meter = 500.000):
  perbaikan, hasil 48 m grade B, ongkos 0   → pindah ke kode B, modal 500.000 / 48 = 10.416,6667, riwayat mutunya ada;
  perbaikan, hasil 50 m grade BS            → pindah ke kode BS, nilai buku 500.000 turun ke 0 dengan jurnalnya;
  sisa potong 1,5 m di bawah batas 2 (BS)   → riwayat, nilai 15.000 turun ke 0;
  barang masuk manual 20 m BS               → nilai turun ke 0 begitu diposting;
  roll B di kode A yang belum punya kode B  → tidak dibagikan sendiri ke pesanan grade A, tetap bisa dipilih.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu_prn import larik_tapis
from services import grade_service as gs
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, barang, pesan, uid
from tests_mem.test_KODE7_grade_varian import _grade, _gudang, _induk, _r, _roll, _warna, master  # noqa: F401 — fixture

pytestmark = pytest.mark.anyio
UJI = {"id": "usr_pp17", "name": "Lestari", "role": "admin"}
ALASAN = "Belang di sepanjang pinggir"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def rolls(db, pid: str) -> list:
    return [r async for r in db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1)]


async def _dua_kode(klien, h, *grade) -> dict:
    """{grade: id barang} satu artikel yang kodenya membawa grade."""
    ind = await _induk(klien, h, [_warna("Merah"), _grade(*grade)])
    return {v.get("grade"): v["id"] for v in ind["variants"].values()}


# ── PG-336: roll pesanan ──────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ke", ["C", "BS"])
async def test_koreksi_grade_roll_pesanan_ditolak(klien, kepala_admin, db, d, ke):
    pid = await barang(db, d, "Kain Dipesan PP17", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False)
    r, = await rolls(db, pid)
    await db.md_grades.update_one({"code": ke}, {"$set": {"active": True}})
    from services import grade_master_service as gm
    await gm.load()
    j = await klien.post(f"/api/inventory/rolls/{r['id']}/grade-override", headers=kepala_admin, json={"grade": ke, "reason": ALASAN})
    assert j.status_code == 409 and so["number"] in j.json()["detail"]["message"], j.text
    kini = await _r(db, r["id"])
    assert (kini["grade"], kini["unit_cost"], kini.get("grade_history")) == (r["grade"], r["unit_cost"], r.get("grade_history"))
    # dipesan orang di sela membaca dan menulis: tulisannya sendiri yang menolak
    with pytest.raises(HTTPException):
        await gs.set_roll_grade(r["id"], ke, source="roll_correction", reason=ALASAN, actor=UJI)


async def test_hasil_qc_roll_pesanan_mengabari_salesnya(klien, db, d):
    pid = await barang(db, d, "Kain QC PP17", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False)
    r, = await rolls(db, pid)
    for grade in ("B", "A"):                                             # turun dikabari, naik tidak
        await gs.set_roll_grade(r["id"], grade, source="qc_inspection", reason="4 titik", actor=UJI)
    kabar = [n async for n in db.notifications.find({"ref": {"$regex": f"^turun_mutu:{so['id']}"}}, {"_id": 0})]
    assert len(kabar) >= 1 and all(so["number"] in n["title"] and "dari A menjadi B" in n["body"] for n in kabar), kabar
    assert (await _r(db, r["id"]))["reserved_ref"]["id"] == so["id"], "pesanannya tidak diubah sendiri"


# ── PG-414: hasil perbaikan ───────────────────────────────────────────────────────────────────────────────────
async def _kirim_perbaikan(db, rid: str) -> str:
    from services import repair_order_service as ro
    dok = await ro.create({"kind": "perbaikan", "roll_ids": [rid]}, UJI, KSC)
    await ro.send(dok["id"], UJI)
    return dok["id"]


@pytest.mark.parametrize("ke,hasil,modal,turun", [("B", 48, 10416.6667, 0), ("BS", 50, 0, 500_000)])
async def test_hasil_perbaikan_lewat_pintu_mutu(klien, kepala_admin, db, master, ke, hasil, modal, turun):
    from services import repair_order_service as ro
    kode = await _dua_kode(klien, kepala_admin, "A", "B", "BS")
    r = await _roll(db, kode["A"], panjang=50, harga=10000.0)
    dok = await _kirim_perbaikan(db, r["id"])
    out = await ro.receive(dok, {"lines": [{"roll_id": r["id"], "qty_out": hasil, "grade": ke}], "actual_cost": 0}, UJI)
    kini = await _r(db, r["id"])
    assert (kini["grade"], kini["product_id"], kini["status"]) == (ke, kode[ke], "available")
    assert round(kini["unit_cost"], 4) == modal and out["lines"][0]["result_product_id"] == kode[ke]
    h = kini["grade_history"][-1]
    assert (h["grade_before"], h["grade_after"], h["source"], h["changed_by"], h["order_id"]) == ("A", ke, "repair_receive", "Lestari", dok)
    nilai = [x async for x in db.bs_penurunan_nilai.find({"roll_id": r["id"]}, {"_id": 0})]
    assert [(x["selisih"], x["gl_status"]) for x in nilai] == ([(turun, "posted")] if turun else [])
    assert await db.inventory_rolls.count_documents({"product_id": kode["A"], "status": "available"}) == 0


async def test_hasil_perbaikan_mati_sebelum_mutunya_tuntas(klien, kepala_admin, db, master, monkeypatch):
    from services import atomic_claim as saga, repair_order_service as ro
    kode = await _dua_kode(klien, kepala_admin, "A", "B", "BS")
    r = await _roll(db, kode["A"], panjang=50, harga=10000.0)
    dok = await _kirim_perbaikan(db, r["id"])

    async def mati(*a, **k):
        raise SystemExit
    monkeypatch.setattr(gs, "tuntaskan", mati)
    with pytest.raises(SystemExit):
        await ro.receive(dok, {"lines": [{"roll_id": r["id"], "qty_out": 50, "grade": "BS"}], "actual_cost": 0}, UJI)
    monkeypatch.undo()
    await db.repair_orders.update_one({"id": dok}, {"$set": {f"{saga.LOCK}.started_at": "2026-01-01T00:00:00+00:00"}})
    await ro.lanjutkan(await db.repair_orders.find_one({"id": dok}, {"_id": 0}), UJI)
    kini = await _r(db, r["id"])
    assert (kini["grade"], kini["product_id"], kini["unit_cost"]) == ("BS", kode["BS"], 0) and len(kini["grade_history"]) == 1
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": r["id"]}) == 1


# ── PG-315: sisa potong ───────────────────────────────────────────────────────────────────────────────────────
async def test_sisa_potong_menjadi_bs_lewat_pintu_mutu(db, d):
    from services import config_resolver as cr
    from services.roll_service import apply_remnant_rule
    pid = await barang(db, d, "Kain Sisa Potong", rol=(1.5,))
    r, = await rolls(db, pid)
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"unit_cost": 10000.0, "base_unit_cost": 10000.0}})
    await cr.set_value("cutting.remnant_grade", "BS", scope_type="global", reason="uji PP-17", actor="uji")
    try:
        assert (await apply_remnant_rule(r["id"], pid, KSC, "Lestari"))["grade"] == "BS"
    finally:
        await cr.set_value("cutting.remnant_grade", "keep", scope_type="global", reason="uji PP-17", actor="uji")
    kini = await _r(db, r["id"])
    h = kini["grade_history"][-1]
    assert (kini["is_remnant"], kini["unit_cost"], h["source"], h["changed_by"], kini["remnant"]["prev_grade"]) == (True, 0, "cutting_remnant", "Lestari", r["grade"])
    assert (await db.bs_penurunan_nilai.find_one({"roll_id": r["id"]}))["selisih"] == 15_000


# ── PG-719: roll yang mutunya di bawah kodenya ────────────────────────────────────────────────────────────────
async def test_roll_di_bawah_kodenya_tidak_dibagikan_sendiri(klien, db, d):
    from services import roll_service as rol, stock_figures as sf
    pid = await barang(db, d, "Kain Kode Lama", rol=(50, 40))
    await db.products.update_one({"id": pid}, {"$set": {"grade": "A"}})
    bagus, turun = await rolls(db, pid)
    await db.inventory_rolls.update_one({"id": turun["id"]}, {"$set": {"grade": "B"}})
    assert {r["id"] for r in await rol.roll_layak(pid, KSC, "")} == {bagus["id"]}
    assert [r["qty"] for r in await sf.tidak_dibagikan([pid], umum=True)] == [40], "layar menghitungnya sama dengan yang dibagikan"
    assert await sf.tidak_dibagikan([pid]) == []
    assert {r["id"] for r in await rol.roll_layak(pid, KSC, "", "", "B")} == {turun["id"]}, "pengganti retur grade B tetap mendapatkannya"
    pilih = await rol.reserve_specific_rolls([{"roll_id": turun["id"], "take_qty": 0}], {"type": "sales_order", "id": uid("so")}, pid)
    assert pilih[0]["id"] == turun["id"], "sales yang memilih rollnya tahu mutunya"


# ── PG-898: barang masuk manual ───────────────────────────────────────────────────────────────────────────────
async def test_barang_masuk_manual_bs_berizin_dan_bernilai_turun(klien, kepala_admin, db, d):
    from services import manual_receipt_service as bmm
    pid, wh = await barang(db, d, "Kain Masuk BS", rol=()), await _gudang(db)
    nyala = lambda v: klien.put("/api/config/values", headers=kepala_admin, json={"items": [{   # noqa: E731
        "key": "inventory.mode_adaptasi", "value": v, "scope_type": "entity", "scope_id": KSC, "reason": "uji PP-17 barang masuk manual"}]})
    assert (await nyala(True)).status_code == 200
    try:
        r = await klien.post("/api/inventory/manual-receipts", headers=kepala_admin, json={
            "warehouse_id": wh["id"], "supplier_name": "CV Uji", "supplier_dn_number": "SJ-17", "note": "uji", "entity_id": KSC,
            "lines": [{"product_id": pid, "lot": "L17", "grade": "BS", "unit": "meter", "lengths": [20], "unit_cost": 16560}]})
        assert r.status_code == 200, r.text
        with pytest.raises(HTTPException) as e:
            await bmm.post(r.json()["id"], {"id": "usr_gudang_x", "name": "Gudang", "role": "tidak_berizin"})
        assert e.value.status_code == 403
        r = await klien.post(f"/api/inventory/manual-receipts/{r.json()['id']}/post", headers=kepala_admin)
        assert r.status_code == 200, r.text
        x, = await rolls(db, pid)
        assert (x["grade"], x["unit_cost"], (await db.bs_penurunan_nilai.find_one({"roll_id": x["id"]}))["selisih"]) == ("BS", 0, 331_200)
    finally:
        await nyala(False)


# ── PG-1062: grade baru tanpa persen harga ────────────────────────────────────────────────────────────────────
async def test_turun_ke_grade_tanpa_persen_ditolak(klien, kepala_admin, db):
    from services import return_grade_impairment as rgi
    r = await klien.post("/api/master/grades", headers=kepala_admin, json={"code": "Z9", "name": "Uji", "rank": 77})
    assert r.status_code == 200, r.text
    daftar = {g["code"]: g["persen_harga"] for g in (await klien.get("/api/master/grades", headers=kepala_admin)).json()}
    assert daftar["Z9"] is None and daftar["B"] == 70
    with pytest.raises(ValueError, match="Grade Z9 belum punya persen harga"):
        await rgi.record({"id": "ret_x"}, {"id": uid("roll"), "owner_entity_id": KSC, "length_remaining": 10, "unit_cost": 5}, "A", "Z9", "uji")
    await rgi.wajib_berpersen("A", "B", KSC)
    await rgi.wajib_berpersen("Z9", "Z9", KSC)                           # tidak berubah: tidak ada yang dihitung
    await db.md_grades.update_one({"code": "Z9"}, {"$set": {"active": False}})


async def test_grade_hasil_makloon_tak_dikenal_ditolak():
    from services.makloon_order_service import periksa_grade_hasil
    await periksa_grade_hasil([{"grade": "B"}, {"grade": ""}, {}])
    with pytest.raises(HTTPException) as e:
        await periksa_grade_hasil([{"grade": "QQ"}])
    assert e.value.status_code == 400 and "QQ" in e.value.detail


def test_tulisan_mutu():
    kolom, h = gs.tulisan({"grade": "A", "roll_no": "RL-1"}, "b", "quarantine_release", "x", UJI)
    assert (kolom["grade"], h["grade_before"], h["direction"], h["changed_by_id"], h["roll_no"]) == ("B", "A", "turun", "usr_pp17", "RL-1")
    assert gs.tulisan({"grade": "A2"}, "a2", "repair_receive") == ({"grade": "A2"}, None), "grade lama yang nonaktif tidak ditolak bila tidak diubah"


# ── PG-1023 dan PG-719: hitungan petugas sampai ke keputusan QC ───────────────────────────────────────────────
async def _tugas_qc(db, pid: str, *mutu: str) -> tuple:
    from core_utils import now_iso
    wh, tid = await _gudang(db), uid("tsk")
    tugas = {"id": tid, "flow_type": "inbound", "source_type": "makloon_order", "status": "qc_pending", "owner_entity_id": KSC, "entity_id": KSC,
             "product_id": pid, "warehouse_id": wh["id"], "unit": "meter", "qc_plan": {"mode": "none"}, "mko_number": "MKO-PP17", "created_at": now_iso()}
    await db.wms_tasks.insert_one(dict(tugas))
    return tugas, [(await _roll(db, pid, gudang=wh, tag=False, panjang=30, status="quarantine", qc_task_id=tid, grade=g))["id"] for g in mutu]


async def test_keputusan_qc_tidak_mengubah_grade_hitungan(klien, kepala_admin, db, d):
    """Dulu "Diterima" menulis A ke semua roll: yang dihitung B menjadi A tanpa ada yang memilihnya."""
    pid = await barang(db, d, "Kain Hitungan B", rol=())
    await db.products.update_one({"id": pid}, {"$set": {"grade": "A"}})
    tugas, ids = await _tugas_qc(db, pid, "A", "B")
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/qc-decision", headers=kepala_admin, json={"accept_qty": 60, "reject_qty": 0, "reason": ""})
    assert r.status_code == 200, r.text
    kini = [await _r(db, i) for i in ids]
    assert [(x["status"], x["grade"], x["qc_grade"]) for x in kini] == [("available", "A", "A"), ("available", "B", "B")]
    teks, = r.json()["varian_grade_peringatan"]
    assert kini[1]["roll_no"] in teks and "belum punya kode grade B" in teks and kini[0]["roll_no"] not in teks, teks
    tugas, ids = await _tugas_qc(db, pid, "A", "B")                       # memilih grade tetap berlaku untuk semuanya
    r = await klien.post(f"/api/inbound/tasks/{tugas['id']}/qc-decision", headers=kepala_admin, json={"accept_qty": 60, "reject_qty": 0, "accept_grade": "B"})
    assert r.status_code == 200 and [(await _r(db, i))["grade"] for i in ids] == ["B", "B"], r.text


def test_retur_dibalik_memulihkan_mutu_dengan_riwayat():
    from services.return_identity_service import mutu_dipulihkan
    snap = {"grade": "A", "unit_cost": 5}
    h = mutu_dipulihkan({"grade": "BS", "roll_no": "RL-2"}, snap, "Lestari")
    assert (snap["grade"], snap["grade_source"], h["grade_before"], h["changed_by"]) == ("A", "return_reversed", "BS", "Lestari")
    assert mutu_dipulihkan({"grade": "A"}, {"grade": "A"}) is None and mutu_dipulihkan({"grade": "A"}, {}) is None
