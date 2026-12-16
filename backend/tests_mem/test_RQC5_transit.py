"""RQC-T5 — nilai dalam perjalanan MENDARAT saat barang tiba, pindah gudang roll bernilai, tandai hilang, pembalikan
penyelesaian qc2, invarian transit (INV-RQC-02), stok "akan datang" retur qc2.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3) (pembalikan), §5.5(5), §6.2, §7,
§11 M5, §12 (`HILANG_BELUM_BISA`, `PEMBALIKAN_SUDAH_ADA_NASIB`), §14 P8/P14. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc,
sakelar `returns.alur_dua_tahap` nyala; SO lunas PPN 11 %, harga neto 50.000/yd, potret HPP Surat Jalan 30.000/yd).

Keadaan awal = keadaan U4 Task 4 (fixture `retur_a`, Ruling R2): retur A (R1 utuh 100 yd + R2 dipotong
perkiraan 50 yd) disetujui, kedua roll diambil sales, R1 diterima di GDJ, Finance Store Credit → R1 bernilai di GDJ
(Dr 1-1300 3.000.000), R2 masih dibawa sales → transit 1.500.000 `open` (Dr 1-1320 1.500.000). Urutan berkas: U9, U1, U3,
U4, U7, U6, U5, U8 (U9 sebelum R2 tiba; U7 sebelum ada transit lain sehingga saldo 1-1320 PT = 0).

Hitung tangan (spec §7):
  U9  akan datang: R2 klaim 50 yd (dibawa sales, sudah dinota-kredit) → satu baris retur qc2 qty 50.
  U1  R2 tiba di RCM: roll anak 50 yd × 30.000 = 1.500.000 → Dr 1-1300 1.500.000 / Cr 1-1320 1.500.000; saldo 1-1320
      PT = 1.500.000 − 1.500.000 = 0; nilai roll dan buku besar 1-1300 sama-sama +1.500.000.
  U3  R1 pindah GDJ → RCM: 100 yd tetap 30.000/yd; mutasi keluar GDJ 100 + masuk RCM 100; tanpa jurnal.
  U7  pembalikan: jurnal nota kredit dibalik (Dr 2-1450 8.325.000 …; Cr 1-1300 3.000.000, Cr 1-1320 1.500.000 / Dr 5-1000
      4.500.000) + jurnal pendaratan R2 dibalik (Dr 1-1320 1.500.000 / Cr 1-1300 1.500.000) → saldo 1-1320 =
      1.500.000 − 1.500.000 − 1.500.000 + 1.500.000 = 0; saldo pelanggan − 8.325.000. Finance mengulang: kedua roll sudah
      di gudang KN → Dr 1-1300 4.500.000, tanpa transit.
  U6  retur B (B1 10 yd) belum diproses → hilang ditolak; sesudah diproses (B1 di pelanggan) → transit 10 × 30.000 =
      300.000 `open`.
  U5  retur lain R2 50 yd belum tiba: transit 1.500.000 → hilang: Dr 5-9500 1.500.000 / Cr 1-1320 1.500.000.
Balapan, periode tertutup, jurnal dipaksa gagal, pembalikan roll hilang: `test_RQC5_transit_b.py`.
"""
from typing import Any, Dict

import pytest

from pembantu import jurnal_dari, saldo_akun
from pembantu_rqc import (KSC, akun_jurnal, ambil, balik, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai,
                          proses_uang, setujui, tandai_hilang, transit_terbuka, uid, vdi)

#: id yang dipakai uji lanjutan
BAG: Dict[str, Any] = {}
TRANSIT = "1-1320"
HILANG_BELUM_BISA = "Roll {roll} belum punya nilai dalam perjalanan — proses uang pelanggan dulu, atau roll sudah tiba."
SUDAH_NASIB = ("Penyelesaian tidak bisa dibalik otomatis: roll {roll} sudah diberi nasib QC. Koreksi lewat jurnal.")


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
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
    """Keadaan U4 Task 4: retur A (R1 utuh + R2 dipotong perkiraan 50) disetujui, kedua roll diambil sales, R1 diterima
    di GDJ, Finance Store Credit → R1 bernilai di GDJ, R2 transit 1.500.000 `open`."""
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, ret["id"])
    await ambil(klien, h_sales, ret["id"], [r1["roll_no"], r2["roll_no"]])
    await pindai(klien, kepala_admin, ret["id"], "received", r1["roll_no"], dunia["gdj"])
    r = await proses_uang(klien, kepala_admin, ret["id"], {r1["id"]: "store_credit", r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    return ret["id"]


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def anak_r2(db, dunia, rid: str) -> Dict[str, Any]:
    return await db.inventory_rolls.find_one({"return_intake.source_roll_id": dunia["rolls"]["R2"]["id"],
                                              "return_intake.return_id": rid}, {"_id": 0})


# ═══ U9 — stok "akan datang": retur qc2 sudah dinota-kredit, roll belum diterima (spec §11 M5) ═════════════════════
async def test_RQC5_U9_stok_akan_datang(db, dunia, retur_a):
    from services import stock_figures as sf
    assert (await retur(db, retur_a))["status"] == "credit_settled"
    rows = [x for x in await sf.incoming_rows([dunia["produk"]]) if x["source"] == "return" and x["doc_id"] == retur_a]
    assert [(x["qty"], x["label"], x["status"]) for x in rows] == [
        (50, "Retur sudah dinota-kredit, belum diterima", "credit_settled")], rows   # R1 sudah di gudang: tidak dihitung
    assert (rows[0]["product_id"], rows[0]["owner_entity_id"], rows[0]["in_atp"], rows[0]["in_global"]) == (
        dunia["produk"], KSC, False, True), rows


# ═══ U1 — R2 tiba di RCM: dinilai pada biaya transitnya, jurnal pendaratan ══════════════════════════════════════════
async def test_RQC5_U1_r2_tiba_dinilai(klien, kepala_admin, db, dunia, retur_a):
    from services import gl_service as gl
    r2 = dunia["rolls"]["R2"]
    [tv] = await db.return_transit_values.find({"return_id": retur_a}, {"_id": 0}).to_list(5)
    assert (tv["roll_id"], tv["status"], tv["amount"]) == (r2["id"], "open", 1_500_000), tv
    assert round(await saldo_akun(TRANSIT, KSC), 2) == 1_500_000 == await transit_terbuka()
    assert (await retur(db, retur_a))["roll_locations"][r2["id"]]["stage"] == "with_holder"   # Ruling R2: langsung terima
    awal = (await gl.inventory_reconciliation([KSC]))["rows"][0]
    out = await pindai(klien, kepala_admin, retur_a, "received", r2["roll_no"], dunia["rcm"])
    anak = await anak_r2(db, dunia, retur_a)
    assert (anak["parent_roll_id"], anak["length_remaining"], anak["unit_cost"], anak["base_unit_cost"]) == (
        r2["id"], 50, 30_000, 30_000), anak
    assert (anak["return_intake"]["state"], anak["warehouse_id"], anak["status"]) == ("valued", dunia["rcm"], "quarantine")
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["value_state"], tv["gl_status"], tv["landed_roll_id"], tv["landed_warehouse_id"]) == (
        "landed", "done", "posted", anak["id"], dunia["rcm"]), tv
    assert [x["id"] for x in out["transit_landed"]] == [tv["id"]] and "amount" not in out["transit_landed"][0], out
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert akun_jurnal(je) == {"1-1300": (1_500_000, 0), TRANSIT: (0, 1_500_000)}, je
    assert tv["journal_entry_id"] == je["id"]
    assert round(await saldo_akun(TRANSIT, KSC), 2) == 0 == await transit_terbuka()
    # sinkron: nilai roll dan buku besar 1-1300 sama-sama +1.500.000 (selisih benih PT tidak bergeser, Ruling T4)
    rekon = (await gl.inventory_reconciliation([KSC]))["rows"][0]
    assert round(rekon["subledger_value"] - awal["subledger_value"], 2) == 1_500_000, (awal, rekon)
    assert round(rekon["gl_balance"] - awal["gl_balance"], 2) == 1_500_000, (awal, rekon)
    assert rekon["difference"] == awal["difference"], (awal, rekon)
    assert (await retur(db, retur_a))["goods_stage"] == "at_warehouse"   # R1 di GDJ, R2 di area QC
    assert await vdi().inv_rqc_01(db) == []


# ═══ U3 — roll bernilai pindah gudang (gudang terdekat → RCM) ═══════════════════════════════════════════════════════
async def test_RQC5_U3_pindah_gudang_roll_bernilai(klien, kepala_admin, db, dunia, retur_a):
    r1 = dunia["rolls"]["R1"]
    n_jurnal = await db.journal_entries.count_documents({})
    await pindai(klien, kepala_admin, retur_a, "dispatched", r1["roll_no"], dunia["gdj"], to_warehouse_id=dunia["rcm"])
    assert (await retur(db, retur_a))["goods_stage"] == "in_transit"
    out = await pindai(klien, kepala_admin, retur_a, "arrived", r1["roll_no"], dunia["rcm"])
    assert out["stock_intake"] == {"moved": [r1["id"]]}, out
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["warehouse_id"], roll["unit_cost"], roll["base_unit_cost"], roll["status"]) == (
        dunia["rcm"], 30_000, 30_000, "quarantine"), roll
    assert (roll["return_intake"]["state"], roll["return_intake"]["warehouse_id"]) == ("valued", dunia["rcm"]), roll
    mut = [(m["type"], m["warehouse_id"], m["quantity"]) async for m in db.inventory_movements.find(
        {"roll_id": r1["id"], "type": {"$in": ["return_quarantine_out", "return_quarantine_in"]}}, {"_id": 0})]
    assert sorted(mut) == sorted([("return_quarantine_in", dunia["gdj"], 100), ("return_quarantine_out", dunia["gdj"], 100),
                                  ("return_quarantine_in", dunia["rcm"], 100)]), mut
    assert await db.journal_entries.count_documents({}) == n_jurnal   # PT pemilik sama: tanpa jurnal
    assert (await retur(db, retur_a))["goods_stage"] == "at_qc"


# ═══ U4 — retur lama: roll bernilai TIDAK ikut pindah gudang (perilaku lama) ════════════════════════════════════════
async def test_RQC5_U4_retur_lama_pindah_tetap(db, dunia):
    """Retur lama (tanpa `flow`) berstatus `inspected`; RX diterima di GDJ lalu dinilai oleh penyelesaian per roll
    sebagian (retur masih terbuka). Dikirim → tiba di RCM: dokumen mencatat tiba, roll bernilai tetap di GDJ."""
    from core_utils import now_iso
    from services import return_journey_service as journey
    rx, so = dunia["rolls"]["RX"], dunia["so"]["lain"]
    sr = uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/RQC5/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
        "order_number": so["number"], "customer_id": dunia["lain"]["id"], "customer_name": "Toko Lain",
        "created_at": now_iso(),
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 50,
                   "unit": "yard", "condition": "ok", "reason": "salah warna", "roll_ids": [rx["id"]],
                   "roll_qtys": {rx["id"]: 50}}]})
    await journey.scan(sr, "received", [rx["roll_no"]], dunia["gdj"], "uji")
    await db.inventory_rolls.update_one({"id": rx["id"]}, {"$set": {   # penyelesaian per roll sebagian menilai roll ini
        "return_intake.state": "valued", "unit_cost": 30_000.0, "base_unit_cost": 30_000.0}})
    await journey.scan(sr, "dispatched", [rx["roll_no"]], dunia["gdj"], "uji", dunia["rcm"])
    out = await journey.scan(sr, "arrived", [rx["roll_no"]], dunia["rcm"], "uji")
    assert out["stock_intake"] == {"moved": []} and "transit_landed" not in out, out
    roll = await db.inventory_rolls.find_one({"id": rx["id"]}, {"_id": 0})
    assert (roll["warehouse_id"], roll["unit_cost"], roll["return_intake"]["state"]) == (dunia["gdj"], 30_000, "valued")
    assert not await db.inventory_movements.find_one({"roll_id": rx["id"], "type": "return_quarantine_out"})
    doc = await retur(db, sr)
    assert doc["roll_locations"][rx["id"]]["warehouse_id"] == dunia["rcm"], doc["roll_locations"]
    assert "flow" not in doc and "goods_stage" not in doc, doc


# ═══ U7 — pembalikan penyelesaian qc2 (spec §5.5(3), P14) ═══════════════════════════════════════════════════════════
async def test_RQC5_U7_pembalikan_qc2(klien, kepala_admin, db, dunia, retur_a):
    from services import store_credit_service as sc
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    sid = (await retur(db, retur_a))["settlements"][0]["id"]
    saldo_awal = await sc.balance(dunia["sari"]["id"], KSC)
    # roll yang sudah diberi nasib QC → 409, tanpa tulisan
    await db.return_roll_fates.insert_one({"id": uid("rrf"), "return_id": retur_a, "roll_id": r1["id"],
                                           "roll_no": r1["roll_no"], "status": "done"})
    r = await balik(klien, kepala_admin, retur_a)
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "PEMBALIKAN_SUDAH_ADA_NASIB", "message": SUDAH_NASIB.format(roll=r1["roll_no"])}, r.text
    await db.return_roll_fates.delete_many({"return_id": retur_a})
    doc = await retur(db, retur_a)
    assert doc["status"] == "credit_settled" and "saga_lock" not in doc and doc["settlements"], doc["status"]
    r = await balik(klien, kepala_admin, retur_a)
    assert r.status_code == 200, r.text
    doc = await retur(db, retur_a)
    assert doc["status"] == "approved" and doc["status_history"][-1]["status"] == "approved", doc["status_history"][-1]
    assert not doc["settlements"] and not doc["roll_outcomes"] and not doc.get("reversed"), doc
    assert "saga_lock" not in doc and doc["goods_stage"] == "at_qc", doc
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["unit_cost"], roll["return_intake"]["state"], roll["status"], roll["warehouse_id"]) == (
        0, "received", "quarantine", dunia["rcm"]), roll   # barang tetap di gudang KN, nilai kembali nol
    anak = await anak_r2(db, dunia, retur_a)
    assert (anak["unit_cost"], anak["return_intake"]["state"]) == (0, "received"), anak
    [tv] = await db.return_transit_values.find({"return_id": retur_a}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["reversed_from"], tv["reversal_gl_status"]) == ("reversed", "landed", "posted"), tv
    assert len(await jurnal_dari("sales_return_reversal", f"{retur_a}:{sid}")) == 1
    [jr] = await jurnal_dari("return_transit_landing_reversal", tv["id"])
    assert akun_jurnal(jr) == {"1-1300": (0, 1_500_000), TRANSIT: (1_500_000, 0)}, jr
    assert round(await saldo_akun(TRANSIT, KSC), 2) == 0
    assert round(await sc.balance(dunia["sari"]["id"], KSC) - saldo_awal, 2) == -8_325_000
    assert (await db.credit_notes.find_one({"return_id": retur_a}, {"_id": 0}))["status"] == "void"
    # Finance mengulang: kedua roll sudah di gudang KN → langsung persediaan, tanpa nilai dalam perjalanan baru
    r = await proses_uang(klien, kepala_admin, retur_a, {r1["id"]: "store_credit", r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, retur_a)
    assert doc["status"] == "credit_settled", doc["status"]
    [je] = await jurnal_dari("sales_return", f"{retur_a}:{doc['settlements'][0]['id']}")
    assert akun_jurnal(je)["1-1300"] == (4_500_000, 0) and TRANSIT not in akun_jurnal(je), je
    for x in (await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0}), await anak_r2(db, dunia, retur_a)):
        assert (x["unit_cost"], x["return_intake"]["state"]) == (30_000, "valued"), x
    assert await db.return_transit_values.count_documents({"return_id": retur_a, "status": {"$ne": "reversed"}}) == 0
    assert round(await saldo_akun(TRANSIT, KSC), 2) == 0


# ═══ U6 — tandai hilang sebelum nota kredit / sesudah tiba → 409 (P8) ═══════════════════════════════════════════════
async def test_RQC5_U6_hilang_sebelum_nota_ditolak(klien, h_sales, kepala_admin, db, dunia, retur_a):
    b1, r2 = dunia["rolls"]["B1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1"}])
    await setujui(klien, kepala_admin, ret["id"])
    rid = ret["id"]
    r = await tandai_hilang(klien, kepala_admin, rid, b1["id"])
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "HILANG_BELUM_BISA", "message": HILANG_BELUM_BISA.format(roll=b1["roll_no"])}, r.text
    r = await tandai_hilang(klien, kepala_admin, retur_a, r2["id"])   # R2 sudah tiba (dan dinilai sebagai persediaan)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HILANG_BELUM_BISA", r.text
    r = await tandai_hilang(klien, h_sales, rid, b1["id"])   # sales tanpa `sales_return.post`
    assert r.status_code == 403, r.text
    doc = await retur(db, rid)
    assert not doc.get("roll_locations") and "saga_lock" not in doc, doc
    # Finance memproses B1 yang masih di pelanggan → nilai dalam perjalanan 300.000 `open` (dipakai U8)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["amount"]) == ("open", 300_000), tv
    BAG["tv_b"] = tv["id"]


# ═══ U5 — tandai hilang: nilai dalam perjalanan ke beban penghapusan ════════════════════════════════════════════════
async def test_RQC5_U5_tandai_hilang(klien, sesi, kepala_admin, db):
    d2 = await dunia_rqc(db)
    r2 = d2["rolls"]["R2"]
    h2 = await sesi(d2["sales"])
    [ret] = await buat_qc2(klien, h2, d2, [{"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, ret["id"])
    rid = ret["id"]
    await ambil(klien, h2, rid, r2["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    r = await proses_uang(klien, kepala_admin, rid, {r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["amount"]) == ("open", 1_500_000), tv
    assert (await retur(db, rid))["goods_stage"] == "with_holder"
    r = await tandai_hilang(klien, kepala_admin, rid, r2["id"], reason="ada")   # alasan < 5 huruf
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    saldo = await saldo_akun(TRANSIT, KSC)
    r = await tandai_hilang(klien, kepala_admin, rid, r2["id"])
    assert r.status_code == 200, r.text
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["loss_gl_status"], tv["lost_reason"]) == ("lost", "posted", "hilang di ekspedisi JNE"), tv
    [je] = await jurnal_dari("return_transit_loss", tv["id"])
    assert akun_jurnal(je) == {"5-9500": (1_500_000, 0), TRANSIT: (0, 1_500_000)}, je
    assert tv["loss_journal_entry_id"] == je["id"]
    assert round(await saldo_akun(TRANSIT, KSC) - saldo, 2) == -1_500_000
    doc = await retur(db, rid)
    assert doc["roll_locations"][r2["id"]]["stage"] == "lost" and doc["goods_stage"] == "lost", doc["roll_locations"]
    assert doc["journey_events"][-1]["doc_no"].endswith("/HLG-1") and "saga_lock" not in doc, doc["journey_events"][-1]
    r = await tandai_hilang(klien, kepala_admin, rid, r2["id"])   # kedua kali → bukan lagi nilai dalam perjalanan
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "HILANG_BELUM_BISA", "message": HILANG_BELUM_BISA.format(roll=r2["roll_no"])}, r.text
    assert len(await jurnal_dari("return_transit_loss", tv["id"])) == 1
    assert not await db.inventory_rolls.find_one({"return_intake.source_roll_id": r2["id"]})   # tidak pernah masuk stok
    assert await vdi().inv_rqc_01(db) == []


# ═══ U8 — invarian INV-RQC-02: Σ nilai dalam perjalanan = saldo akun pemetaan per PT ════════════════════════════════
async def test_RQC5_U8_invarian_transit(db):
    v = vdi()
    assert await v.inv_rqc_02(db) == []
    assert await v.inv_rqc_01(db) == []
    tid = BAG["tv_b"]
    await db.return_transit_values.update_one({"id": tid}, {"$inc": {"amount": 1_000}})
    try:
        hasil = await v.inv_rqc_02(db)
        assert len(hasil) == 1 and KSC in hasil[0], hasil
    finally:
        await db.return_transit_values.update_one({"id": tid}, {"$inc": {"amount": -1_000}})
    assert await v.inv_rqc_02(db) == []
