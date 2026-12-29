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
    await rol.rebuild_balance(pid, d["wid"], KSC)
    assert {r["id"] for r in await rol.roll_layak(pid, KSC, "")} == {bagus["id"]}
    assert (await sf.available_by_owner([pid], umum=True))[(pid, KSC)] == {"qty": 50, "rolls": 1}, "layar menghitungnya sama dengan yang dibagikan"
    assert await sf.tidak_dibagikan([pid]) == []
    assert {r["id"] for r in await rol.roll_layak(pid, KSC, "", "", "B")} == {turun["id"]}, "pengganti retur grade B tetap mendapatkannya"
    pilih = await rol.reserve_specific_rolls([{"roll_id": turun["id"], "take_qty": 0}], {"type": "sales_order", "id": uid("so")}, pid)
    assert pilih[0]["id"] == turun["id"], "sales yang memilih rollnya tahu mutunya"


SEBUT = {"qty": 70, "rolls": 2, "grades": [{"grade": "B", "qty": 70, "rolls": 2}]}


async def test_tersedia_satu_arti_di_semua_layar(klien, kepala_admin, db, d):
    """A 50 + 40 dan B 45 + 25 di kode A. Bisa dipesan tanpa memilih roll = 90 di setiap layar; yang 70 disebut terpisah; di gudang tetap 160."""
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, "Kain Satu Arti", rol=(50, 40, 45, 25))
    await db.products.update_one({"id": pid}, {"$set": {"grade": "A"}})
    await db.inventory_rolls.update_many({"product_id": pid, "length_remaining": {"$in": [45, 25]}}, {"$set": {"grade": "B"}})
    await rebuild_balance(pid, d["wid"], KSC)
    s, a, P = d["h_sales"], kepala_admin, {"product_id": pid}

    async def ambil(h, jalur, **p):
        r = await klien.get(f"/api{jalur}", headers=h, params=p)
        assert r.status_code == 200, (jalur, r.text[:300])
        return r.json()
    kartu, = [x for x in await ambil(s, "/products", ids=pid) if x["id"] == pid]
    kasir = (await ambil(s, "/pos/site-stock", city="Bandung", product_ids=pid))["stock"][pid]
    rinci = await ambil(a, f"/stock/figures/{pid}")
    papan, = await ambil(a, "/inventory/status-board", **P)
    kantong, = await ambil(a, "/stock/buckets", **P)
    saldo, = [x for x in await ambil(a, "/inventory/balances", **P) if x["product_id"] == pid]
    pecah = await ambil(a, f"/products/{pid}/stock-breakdown")
    pilih = await ambil(a, "/inventory/rolls/available", **P)
    ringkas = (await ambil(a, "/sales/stock-summary", entity_id=KSC, **P))["rows"][0]
    tersedia = {
        "kartu katalog": kartu["available_qty"], "kartu kasir": kasir["own_qty"], "rincian": rinci["global"]["qty"], "gudang": rinci["by_site"][0]["available_qty"],
        "sales": rinci["sales"]["tersedia"]["qty"], "papan": papan["total_available"], "Stok terinci": kantong["totals"]["available_qty"], "saldo": saldo["available_qty"],
        "ATP": (await ambil(a, "/stock/atp", owner_entity_id=KSC, **P))["available"], "saldo barang": pecah["balances"][0]["available_qty"],
        "per lot": sum(x["available_qty"] for x in pecah["ownership_matrix"]), "pemilih roll": pilih["available_total"], "ringkasan sales": ringkas["free"]}
    assert {k: v for k, v in tersedia.items() if v != 90} == {}
    assert SEBUT == rinci["global"]["pilih_roll"] == rinci["sales"]["pilih_roll"] == saldo["pilih_roll"] == pilih["pilih_roll"] == ringkas["pilih_roll"]
    # sales tidak boleh melihat mutu: jumlahnya disebut, gradenya tidak, dan rollnya tetap diberi tanda
    assert {"qty": 70, "rolls": 2} == kartu["stock_figures"]["global"]["pilih_roll"] == kasir["pilih_roll"]
    r = (await ambil(s, "/inventory/rolls/available", **P))["items"]
    assert sorted((x["length_remaining"], x["beda_mutu"]) for x in r) == [(25, True), (40, False), (45, True), (50, False)] and "grade_label" not in r[0]
    assert papan["total_pilih_roll"] == kantong["totals"]["pilih_roll_qty"] == 70 and papan["total_hold"] == rinci["sales"]["tidak_bisa_dipesan"] == 0
    assert papan["total_on_hand"] == saldo["on_hand_qty"] == rinci["on_hand"]["global"]["qty"] == rinci["sales"]["di_gudang"] == 160, "tetap dihitung di gudang"
    # pemilih roll: mutunya terbaca sebelum dipilih; yang sama dengan kodenya tidak diberi label
    assert sorted((x["length_remaining"], x["grade_label"]) for x in pilih["items"]) == [(25, "Grade B"), (40, ""), (45, "Grade B"), (50, "")]
    # saran menggenapkan roll hanya dari yang 90
    r = await klien.post("/api/sales-orders/preview-roll-reconcile", headers=s, json={"items": [{"product_id": pid, "quantity": 120, "unit": "meter"}], "entity_id": KSC})
    assert r.status_code == 200 and "90" in r.text and "Grade B" not in r.text, r.text[:400]
    turun = {x["id"] for x in await rolls(db, pid) if x["grade"] == "B"}
    assert not any(i in r.text for i in turun)


async def test_hanya_tersisa_mutu_di_bawah_kodenya(klien, kepala_admin, db, d):
    """Tidak ditulis "Habis" atau "Tertahan": barangnya masih bisa dipesan dengan memilih rollnya."""
    from services import roll_service as rol, stock_figures as sf
    pid = await barang(db, d, "Kain Sisa B", rol=(45,))
    await db.products.update_one({"id": pid}, {"$set": {"grade": "A"}})
    await db.inventory_rolls.update_one({"product_id": pid}, {"$set": {"grade": "B"}})
    await rol.rebuild_balance(pid, d["wid"], KSC)
    papan, = (await klien.get("/api/inventory/status-board", headers=kepala_admin, params={"product_id": pid})).json()
    assert (papan["total_available"], papan["state"], papan["stock_figures"]["global"]["state"]) == (0, "pilih_roll", "pilih_roll")
    # bahan produksi dan makloon memakai mutu apa pun
    assert (await sf.available_by_owner([pid], semua_mutu=True))[(pid, KSC)] == {"qty": 45, "rolls": 1}


# ── PG-898: barang masuk manual ───────────────────────────────────────────────────────────────────────────────
async def test_barang_masuk_manual_bs_bernilai_turun(klien, kepala_admin, db, d, akun, sesi):
    """Petugas dan Admin Gudang tetap bisa mempostingnya; nilainya yang turun. Batas nilai untuk orang kedua (C03) menyusul."""
    pid, wh = await barang(db, d, "Kain Masuk BS", rol=()), await _gudang(db)
    nyala = lambda v: klien.put("/api/config/values", headers=kepala_admin, json={"items": [{   # noqa: E731
        "key": "inventory.mode_adaptasi", "value": v, "scope_type": "entity", "scope_id": KSC, "reason": "uji PP-17 barang masuk manual"}]})
    assert (await nyala(True)).status_code == 200
    try:
        r = await klien.post("/api/inventory/manual-receipts", headers=kepala_admin, json={
            "warehouse_id": wh["id"], "supplier_name": "CV Uji", "supplier_dn_number": "SJ-17", "note": "uji", "entity_id": KSC,
            "lines": [{"product_id": pid, "lot": "L17", "grade": "BS", "unit": "meter", "lengths": [20], "unit_cost": 16560}]})
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/inventory/manual-receipts/{r.json()['id']}/post", headers=await sesi(await akun("warehouse_admin", entitas=(KSC,))))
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


@pytest.mark.parametrize("cara", ["grade_lain", "per_roll", "diganti_dulu"])
async def test_roll_yang_dihitung_bs_diputus_yang_berwenang(db, klien, akun, sesi, cara):
    """Kedatangan PO: yang dihitung BS tetap diputus pemegang izin barang BS, grade apa pun yang dipilih. Yang dihitung A tidak ikut tertahan."""
    from services import bs_po
    from tests_mem.test_BSK5_bs_po import _tugas_qc as tugas_po
    tid, (r1, r2) = await tugas_po(db, [50, 30])
    await db.inventory_rolls.update_one({"id": r2["id"]}, {"$set": {"grade": "BS"}})
    gdg = await akun("warehouse")
    isi = {"accept_qty": 80, "reject_qty": 0, "accept_grade": "A", "reason": "Ternyata bagus sesudah dibuka"}
    if cara == "per_roll":
        with pytest.raises(HTTPException) as e:
            await bs_po.gerbang_qc(await db.wms_tasks.find_one({"id": tid}), accept_qty=80, accept_grade="", roll_grades={r2["id"]: "A"}, alasan=isi["reason"],
                                   actor=gdg, rolls=[await _r(db, r1["id"]), await _r(db, r2["id"])])
        assert e.value.status_code == 403
    if cara == "diganti_dulu":
        await gs.set_roll_grade(r2["id"], "A", source="qc_inspection", actor=gdg)
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=await sesi(gdg), json=isi)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "BS_PO_PERLU_PERSETUJUAN", r.text
    assert (await _r(db, r2["id"]))["roll_no"] in r.json()["detail"]["message"] and (await _r(db, r1["id"]))["roll_no"] not in r.json()["detail"]["message"]
    assert (await _r(db, r2["id"]))["status"] == "quarantine"
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=await sesi(await akun("manager")), json=isi)
    assert r.status_code == 200 and (await _r(db, r2["id"]))["grade"] == "A", r.text


def test_retur_dibalik_memulihkan_mutu_dengan_riwayat():
    from services.return_identity_service import mutu_dipulihkan
    snap = {"grade": "A", "unit_cost": 5}
    h = mutu_dipulihkan({"grade": "BS", "roll_no": "RL-2"}, snap, "Lestari")
    assert (snap["grade"], snap["grade_source"], h["grade_before"], h["changed_by"]) == ("A", "return_reversed", "BS", "Lestari")
    assert mutu_dipulihkan({"grade": "A"}, {"grade": "A"}) is None and mutu_dipulihkan({"grade": "A"}, {}) is None
