"""RQC-T8 — "Terapkan nasib" barang retur qc2 per roll: koreksi panjang hasil QC, masuk stok + penurunan nilai, potong
(potongan baik masuk stok, potongan BS + penurunan nilai), buang (hapus-buku), temuan pelanggan.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(7), §6.2 (`return_roll_fates`,
`customer_return_findings`), §7 (contoh hitung QC), §12 (`UANG_PELANGGAN_BELUM_DIPROSES`, `HASIL_QC_BELUM_ADA`,
`NASIB_SUDAH_DITERAPKAN`), §14 P4/P7/P17. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar nyala; harga daftar
50.000/yd, potret HPP Surat Jalan 30.000/yd; faktor grade A 100 · B 70 · BS 10).

Keadaan:
  * `retur_a` (contoh §7): R1 utuh 100 yd + R2 dipotong pelanggan perkiraan 50 yd; R1 diterima GDJ sebelum Finance,
    Store Credit 8.325.000; R1 dikirim ke RCM, R2 diterima langsung di RCM (nilai transit mendarat). SPK: R1 `stok`
    grade B (pemasok), R2 QC 48 yd `potong` 40–48 BS (pelanggan, temuan).
  * `retur_b`: B1 + B2 (10 yd) diterima langsung di RCM, uang BELUM diproses; SPK baru B1 terisi (`stok` A, QC 9 yd).
Urutan berkas: U1 → U2 → U3 (retur A) → U5 (retur B sebelum & sesudah Finance) → U4 → U6 → U7 → U8 → U9.

Hitung tangan (spec §7):
  U1  R1 grade B 100 yd: 50.000 × (100 − 70) % = 15.000/yd ≤ buku 30.000 → 100 × 15.000 = 1.500.000 (Dr 5-9500 /
      Cr 1-1300); biaya roll 30.000 − 15.000 = 15.000. Nota kredit & saldo pelanggan tetap (+8.325.000).
  U2  R2 dinilai 50 yd (perkiraan disetujui), QC 48 → kurang 2 × 30.000 = 60.000 (Dr 5-9500 / Cr 1-1300).
  U3  R2 48 yd potong 40–48 BS: baik 0–40 = 40 × 30.000 = 1.200.000 grade A; BS 8 yd: 50.000 × (100 − 10) % = 45.000
      > buku 30.000 → dibatasi 30.000/yd → 8 × 30.000 = 240.000 → nilai 0.
  U4  B2 10 yd × 30.000 = 300.000 → hapus-buku (Dr 5-9500 / Cr 1-1300), biaya roll 0.
  U8  B1 dinilai 10 yd, QC 9 → kurang 1 × 30.000 = 30.000.
"""
from typing import Any, Dict

import pytest

from pembantu import buka_periode, jurnal_dari, tutup_periode
from pembantu_rqc import (KSC, akun_jurnal, ambil, baris_panel, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          pindai, proses_uang, setujui, vdi)
from pembantu_rqc_nasib import daftar_nasib, fid, jurnal_aktif, nasib, roll_fisik, temuan, terapkan
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

BELUM_DIPROSES = "Nasib barang baru bisa diterapkan sesudah Finance memproses uang pelanggan untuk roll {roll}."
BELUM_QC = "Roll {roll} belum diperiksa di SPK QC retur."
SUDAH = "Nasib roll {roll} sudah diterapkan ({nasib})."
RENTANG_WAJIB = "Usulan Potong bagian cacat butuh rentang cacat dari–sampai (yard)."
TEMUAN = "Pelanggan memotong sendiri lalu menyimpan sisa roll di gudang lembap."
STOK_B = {"grade": "B", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}
POTONG_BS = {"grade": "A", "actual_qty": 48, "fate": "potong", "cut_from": 40, "cut_to": 48, "cut_treatment": "bs",
             "cause": "pelanggan", "finding": TEMUAN}
STOK_A9 = {"grade": "A", "actual_qty": 9, "fate": "stok", "cause": "pengiriman"}
BUANG = {"grade": "BS", "actual_qty": 10, "fate": "buang", "cause": "tidak_diketahui"}
BEBAN, PERSEDIAAN = "5-9500", "1-1300"
BAG: Dict[str, Any] = {}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # `_apply` penyelesaian per roll & baris SPK: `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture(scope="module")
async def retur_a(klien, h_sales, kepala_admin, dunia):
    from services import gl_service as gl
    from services import store_credit_service as sc
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    spk = (await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"]))["id"]
    await ambil(klien, h_sales, rid, [r1["roll_no"], r2["roll_no"]])
    await pindai(klien, kepala_admin, rid, "received", r1["roll_no"], dunia["gdj"])
    saldo0 = await sc.balance(dunia["sari"]["id"], KSC)
    r = await proses_uang(klien, kepala_admin, rid, {r1["id"]: "store_credit", r2["id"]: "store_credit"})
    assert r.status_code == 200 and r.json()["status"] == "credit_settled", r.text
    await pindai(klien, kepala_admin, rid, "dispatched", r1["roll_no"], dunia["gdj"], to_warehouse_id=dunia["rcm"])
    await pindai(klien, kepala_admin, rid, "arrived", r1["roll_no"], dunia["rcm"])
    await pindai(klien, kepala_admin, rid, "received", r2["roll_no"], dunia["rcm"])   # nilai transit R2 mendarat
    for kode, isian in (("R1", STOK_B), ("R2", POTONG_BS)):
        r = await isi_baris(klien, kepala_admin, spk, dunia["rolls"][kode]["id"], **isian)
        assert r.status_code == 200, r.text
    return {"id": rid, "saldo0": saldo0, "rekon": (await gl.inventory_reconciliation([KSC]))["rows"][0]}


@pytest.fixture(scope="module")
async def retur_b(klien, h_sales, kepala_admin, dunia):
    b1, b2 = dunia["rolls"]["B1"], dunia["rolls"]["B2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1"}, {"kode": "B2"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    spk = (await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"]))["id"]
    await ambil(klien, h_sales, rid, [b1["roll_no"], b2["roll_no"]])
    await pindai(klien, kepala_admin, rid, "received", [b1["roll_no"], b2["roll_no"]], dunia["rcm"])
    r = await isi_baris(klien, kepala_admin, spk, b1["id"], **STOK_A9)
    assert r.status_code == 200, r.text
    return {"id": rid, "spk": spk}


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


def galat(r, kode: str, pesan: str) -> None:
    assert r.status_code == 409 and r.json()["detail"] == {"code": kode, "message": pesan}, r.text


async def rekon_sinkron(awal: Dict[str, Any]) -> None:
    """Buku besar persediaan bergerak sama dengan nilai roll: selisih rekonsiliasi PT tidak bergeser."""
    from services import gl_service as gl
    rekon = (await gl.inventory_reconciliation([KSC]))["rows"][0]
    assert rekon["difference"] == awal["difference"], (awal, rekon)


# ═══ U1 — R1 `stok` grade B: tersedia grade B, penurunan nilai 1.500.000, uang pelanggan tetap ══════════════════════
async def test_RQC8_U1_stok_grade_b_impairment(klien, kepala_admin, db, dunia, retur_a):
    from services import store_credit_service as sc
    r1, rid = dunia["rolls"]["R1"], retur_a["id"]
    r = await terapkan(klien, kepala_admin, rid, r1["id"])
    assert r.status_code == 200, r.text
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["status"], roll["grade"], roll["unit_cost"], roll["length_remaining"]) == ("available", "B", 15_000,
                                                                                            100), roll
    assert (roll["grade_source"], roll["grade_history"][-1]["grade_after"]) == ("quarantine_release", "B"), roll
    [imp] = await db.return_grade_impairments.find({"return_id": rid, "roll_id": r1["id"]}, {"_id": 0}).to_list(5)
    assert (imp["grade_before"], imp["grade_after"], imp["amount"]) == ("A", "B", 1_500_000), imp
    [je] = await jurnal_dari("return_grade_impairment", f"{rid}:{r1['id']}")
    assert akun_jurnal(je) == {BEBAN: (1_500_000, 0), PERSEDIAAN: (0, 1_500_000)}, je
    f = await nasib(rid, r1["id"])
    harap = (fid(rid, r1["id"]), "done", "stok", "B", "A")
    assert (f["id"], f["status"], f["fate"], f["grade"], f["sold_grade"]) == harap, f
    assert (f["steps"]["adjust"], f["steps"]["value"], f["impairment_amount"]) == ("skip", "done", 1_500_000), f
    assert await db.inventory_movements.find_one({"roll_id": r1["id"], "movement_type": "quarantine_release",
                                                  "ref_id": rid})
    [cn] = await db.credit_notes.find({"return_id": rid}, {"_id": 0}).to_list(5)   # uang pelanggan tidak berubah
    assert cn["gross_amount"] == 8_325_000, cn
    assert round(await sc.balance(dunia["sari"]["id"], KSC) - retur_a["saldo0"], 2) == 8_325_000
    doc = await retur(db, rid)
    assert (doc["status"], doc["goods_stage"], "saga_lock" in doc) == ("credit_settled", "qc_done", False), doc
    await rekon_sinkron(retur_a["rekon"])
    assert await vdi().inv_rqc_01(db) == []


# ═══ U2 — R2 dinilai 50 yd, QC 48 → koreksi panjang 60.000 ═════════════════════════════════════════════════════════
async def test_RQC8_U2_koreksi_panjang_kurang(klien, kepala_admin, db, dunia, retur_a):
    r2, rid = dunia["rolls"]["R2"], retur_a["id"]
    child = await roll_fisik(rid, r2["id"])
    assert (child["length_remaining"], child["unit_cost"]) == (50, 30_000), child
    BAG["r2_fisik"] = child["id"]
    r = await terapkan(klien, kepala_admin, rid, r2["id"])
    assert r.status_code == 200, r.text
    f = await nasib(rid, r2["id"])
    harap = (50, 50, 48, -2, 60_000)
    assert (f["qty_claim"], f["qty_valued"], f["qty_qc"], f["adjust_qty"], f["adjust_amount"]) == harap, f
    assert (f["steps"]["adjust"], f["adjust_gl_status"]) == ("done", "posted"), f
    [je] = await jurnal_dari("return_qc_qty_adjust", f["id"])
    assert akun_jurnal(je) == {BEBAN: (60_000, 0), PERSEDIAAN: (0, 60_000)}, je
    assert f["adjust_journal_entry_id"] == je["id"], f
    mv = await db.inventory_movements.find_one({"roll_id": child["id"], "movement_type": "return_qc_adjust",
                                                "ref_id": rid}, {"_id": 0})
    assert (mv["direction"], mv["quantity"]) == ("out", 2), mv
    assert sum(p["qty"] for p in f["split"]["pieces"]) == 48   # roll yang dipecah sepanjang hasil ukur QC


# ═══ U3 — R2 potong 40–48 BS: potongan baik 40 yd masuk stok, BS 8 yd bernilai 0 ═══════════════════════════════════
async def test_RQC8_U3_potong_bs(db, dunia, retur_a):
    r2, rid = dunia["rolls"]["R2"], retur_a["id"]
    f = await nasib(rid, r2["id"])
    assert (f["status"], f["steps"]["split"], f["fate"]) == ("done", "done", "potong"), f
    baik, bs = f["split"]["pieces"]
    assert (baik["kind"], baik["qty"], baik["grade"], baik["value"]) == ("good", 40, "A", 1_200_000), baik
    assert (bs["kind"], bs["qty"], bs["grade"], bs["treatment"]) == ("defect", 8, "BS", "bs"), bs
    rb = await db.inventory_rolls.find_one({"id": baik["roll_id"]}, {"_id": 0})
    assert (rb["id"], rb["status"], rb["grade"], rb["length_remaining"], rb["unit_cost"]) == (
        BAG["r2_fisik"], "available", "A", 40, 30_000), rb
    rs = await db.inventory_rolls.find_one({"id": bs["roll_id"]}, {"_id": 0})
    assert (rs["status"], rs["grade"], rs["length_remaining"], rs["unit_cost"]) == ("available", "BS", 8, 0), rs
    assert rs["grade_source"] == "quarantine_release", rs
    [imp] = await db.return_grade_impairments.find({"return_id": rid, "roll_id": rs["id"]}, {"_id": 0}).to_list(5)
    assert (imp["grade_before"], imp["grade_after"], imp["unit_price_diff"], imp["unit_loss"], imp["amount"]) == (
        "A", "BS", 45_000, 30_000, 240_000), imp
    [je] = await jurnal_dari("return_grade_impairment", f"{rid}:{rs['id']}")
    assert akun_jurnal(je) == {BEBAN: (240_000, 0), PERSEDIAAN: (0, 240_000)}, je
    assert await db.shipments.count_documents({"return_id": rid, "kind": "cutloss_return"}) == 0   # tidak dikirim balik
    [e] = (await retur(db, rid))["cutloss"]
    assert (e["id"], e["source"], e["split"]["status"], e["split"]["good_to_stock"]) == (
        f"qc2_{r2['id']}", "qc2", "done", True), e
    await rekon_sinkron(retur_a["rekon"])


# ═══ U3b — gabung RQC × BSK (ruling R4): grade dari nasib tidak diturunkan lagi oleh kait turun mutu BS ═════════════
async def test_RQC8_U3b_nasib_tanpa_turun_mutu_bs_ganda(db, dunia, retur_a):
    """Roll retur qc2 yang masuk stok / dipotong turun grade sudah diturunkan nilainya SEKALI lewat
    `return_grade_impairment` (5-9500). Kait BSK `bs_regrade.kait_grade` (5-9600) tidak boleh menurunkannya lagi:
    tulisan grade nasib bersumber `quarantine_release` (tanpa `grade_service.set_roll_grade`), dan sumber itu dilewati
    kait (`bs_regrade.KAIT_GRADE_LEWAT`)."""
    from services import bs_nilai, bs_regrade
    rid = retur_a["id"]
    _, bs = (await nasib(rid, dunia["rolls"]["R2"]["id"]))["split"]["pieces"]
    ids = [bs["roll_id"], dunia["rolls"]["R1"]["id"]]
    for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(5):
        assert (r["grade_source"], "bs_nilai" in r) == ("quarantine_release", False), r
    assert "quarantine_release" in bs_regrade.KAIT_GRADE_LEWAT
    assert await bs_regrade.kait_grade(bs["roll_id"], "A", "BS", source="quarantine_release", actor={},
                                       changed_at="2026-12-17T00:00:00+00:00") == []
    assert await db[bs_nilai.COLL].count_documents({"roll_id": {"$in": ids}}) == 0
    assert await db.journal_entries.count_documents({"lines.account_code": "5-9600"}) == 0


# ═══ U5 — uang belum diproses → 409; hasil QC belum ada → 409; usulan dikoreksi tetap divalidasi ═══════════════════
async def test_RQC8_U5_belum_dinilai_ditolak(klien, h_sales, kepala_admin, db, dunia, retur_b):
    b1, b2, rid = dunia["rolls"]["B1"], dunia["rolls"]["B2"], retur_b["id"]
    r = await terapkan(klien, kepala_admin, rid, b1["id"])
    galat(r, "UANG_PELANGGAN_BELUM_DIPROSES", BELUM_DIPROSES.format(roll=b1["roll_no"]))
    r = await terapkan(klien, h_sales, rid, b1["id"])   # sales tanpa `treat_cutloss`
    assert r.status_code == 403, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit", b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await terapkan(klien, kepala_admin, rid, b2["id"])   # baris SPK B2 belum diisi
    galat(r, "HASIL_QC_BELUM_ADA", BELUM_QC.format(roll=b2["roll_no"]))
    r = await terapkan(klien, kepala_admin, rid, b1["id"], {"fate": "potong"})   # koreksi usulan tanpa rentang
    assert r.status_code == 400 and r.json()["detail"] == RENTANG_WAJIB, r.text
    assert await db.return_roll_fates.count_documents({"return_id": rid}) == 0
    assert (await roll_fisik(rid, b1["id"]))["status"] == "quarantine"
    r = await isi_baris(klien, kepala_admin, retur_b["spk"], b2["id"], **BUANG)
    assert r.status_code == 200, r.text


# ═══ U4 — B2 `buang`: rusak, biaya 0, jurnal hapus-buku sebesar nilai buku ═════════════════════════════════════════
async def test_RQC8_U4_buang(klien, kepala_admin, db, dunia, retur_b):
    from services import gl_service as gl
    b2, rid = dunia["rolls"]["B2"], retur_b["id"]
    awal = (await gl.inventory_reconciliation([KSC]))["rows"][0]
    r = await terapkan(klien, kepala_admin, rid, b2["id"])
    assert r.status_code == 200, r.text
    roll = await db.inventory_rolls.find_one({"id": b2["id"]}, {"_id": 0})
    assert (roll["status"], roll["unit_cost"], roll["writeoff_amount"], roll["writeoff_unit_cost"]) == (
        "damaged", 0, 300_000, 30_000), roll
    [je] = await jurnal_dari("inventory_writeoff", b2["id"])
    assert akun_jurnal(je) == {BEBAN: (300_000, 0), PERSEDIAAN: (0, 300_000)}, je
    f = await nasib(rid, b2["id"])
    assert (f["status"], f["writeoff_amount"], f["writeoff_gl_status"], f["writeoff_journal_entry_id"]) == (
        "done", 300_000, "posted", je["id"]), f
    assert not await db.return_grade_impairments.find_one({"roll_id": b2["id"]})   # buang ≠ penurunan grade
    await rekon_sinkron(awal)


# ═══ U6 — nasib kedua untuk roll yang sama → 409, tanpa jurnal baru ════════════════════════════════════════════════
async def test_RQC8_U6_dua_kali_ditolak(klien, kepala_admin, db, dunia, retur_a):
    r1, rid = dunia["rolls"]["R1"], retur_a["id"]
    n_je = await db.journal_entries.count_documents({})
    r = await terapkan(klien, kepala_admin, rid, r1["id"], {"grade": "C"})
    galat(r, "NASIB_SUDAH_DITERAPKAN", SUDAH.format(roll=r1["roll_no"], nasib="Masuk stok"))
    assert await db.journal_entries.count_documents({}) == n_je
    assert len(await jurnal_dari("return_grade_impairment", f"{rid}:{r1['id']}")) == 1
    assert "saga_lock" not in await retur(db, rid)


# ═══ U7 — penyebab pelanggan → satu temuan di kartu pelanggan; sales lain → 403 ═══════════════════════════════════
async def test_RQC8_U7_temuan_pelanggan(klien, akun, sesi, kepala_admin, h_sales, db, dunia, retur_a):
    r2, rid, sari = dunia["rolls"]["R2"], retur_a["id"], dunia["sari"]["id"]
    [t] = await db.customer_return_findings.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (t["customer_id"], t["roll_id"], t["roll_no"], t["note"], t["qty_claim"], t["qty_qc"], t["entity_id"]) == (
        sari, r2["id"], r2["roll_no"], TEMUAN, 50, 48, KSC), t
    for h in (kepala_admin, h_sales):   # pemilik toko juga boleh membaca
        r = await temuan(klien, h, sari)
        assert r.status_code == 200 and [x["id"] for x in r.json()["items"]] == [t["id"]], r.text
        assert r.json()["items"][0]["return_number"] == (await retur(db, rid))["number"], r.text
    r = await temuan(klien, await sesi(await akun("sales")), sari)   # sales lain: toko bukan miliknya
    assert r.status_code == 403 and "items" not in r.text, r.text
    assert not await db.customer_return_findings.find_one({"roll_id": dunia["rolls"]["R1"]["id"]})   # R1: pemasok


# ═══ U8 — kontrak posting koreksi panjang: periode tertutup → tanpa tulisan; jurnal gagal → panel → ulang sekali ════
async def test_RQC8_U8_jurnal_gagal_diulang(klien, kepala_admin, db, dunia, retur_b, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    b1, rid = dunia["rolls"]["B1"], retur_b["id"]
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        r = await terapkan(klien, kepala_admin, rid, b1["id"])
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    assert await nasib(rid, b1["id"]) is None and (await roll_fisik(rid, b1["id"]))["length_remaining"] == 10
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_qc_qty_adjust") as gagal:
        r = await terapkan(klien, kepala_admin, rid, b1["id"])
        assert r.status_code == 200, r.text
    f = await nasib(rid, b1["id"])
    assert len(gagal) == 1 and (f["status"], f["adjust_gl_status"], f["adjust_amount"]) == ("done", "failed",
                                                                                            30_000), f
    assert jurnal_aktif(await jurnal_dari("return_qc_qty_adjust", f["id"])) == []
    roll = await db.inventory_rolls.find_one({"id": b1["id"]}, {"_id": 0})
    assert (roll["status"], roll["grade"], roll["length_remaining"]) == ("available", "A", 9), roll
    baris = await baris_panel(klien, kepala_admin, "return_roll_fate_adjust", f["id"])
    assert baris and (baris["amount"], baris["link"]["focus_id"]) == (30_000, rid), baris
    r = await klien.post(f"/api/finance/posting-failures/return_roll_fate_adjust/{f['id']}/retry",
                         headers=kepala_admin)
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    [je] = jurnal_aktif(await jurnal_dari("return_qc_qty_adjust", f["id"]))
    assert akun_jurnal(je) == {BEBAN: (30_000, 0), PERSEDIAAN: (0, 30_000)}, je
    assert await baris_panel(klien, kepala_admin, "return_roll_fate_adjust", f["id"]) is None


# ═══ U9 — semua roll yang ditunggu sudah bernasib → tahap barang `done`; daftar nasib per roll ══════════════════════
async def test_RQC8_U9_goods_stage_tuntas(klien, kepala_admin, db, dunia, retur_a, retur_b):
    for rid, n in ((retur_a["id"], 2), (retur_b["id"], 2)):
        doc = await retur(db, rid)
        assert (doc["goods_stage"], doc["goods_counts"]) == ("done", {"done": n}), doc
    r = await daftar_nasib(klien, kepala_admin, retur_a["id"])
    assert r.status_code == 200, r.text
    rows = {x["roll_id"]: x for x in r.json()["items"]}
    r1, r2 = dunia["rolls"]["R1"]["id"], dunia["rolls"]["R2"]["id"]
    assert (rows[r1]["qc"]["grade_after"], rows[r1]["proposal"]["fate"], rows[r1]["fate_status"]) == (
        "B", "stok", "done"), rows
    assert (rows[r2]["qc"]["actual_qty"], rows[r2]["proposal"]["cut_to"], rows[r2]["fate_status"]) == (
        48, 48, "done"), rows
    [cn] = await db.credit_notes.find({"return_id": retur_a["id"]}, {"_id": 0}).to_list(5)
    assert cn["gross_amount"] == 8_325_000, cn
    assert await vdi().inv_rqc_01(db) == []
