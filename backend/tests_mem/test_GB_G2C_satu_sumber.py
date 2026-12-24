"""G2-C (SSOT-15..18, SSOT-20) — angka dan pilihan yang sama datang dari satu tempat."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from core_utils import now_iso
from pembantu_bsk import pemasok, roll, uid

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
BACKEND = Path(__file__).resolve().parents[1]


async def _retur_ditolak(klien, h, db, rolls) -> str:
    """Retur beli yang ditolak pemasok; barangnya siap kembali ke gudang."""
    sup = await pemasok(db, KSC)
    r = await klien.post("/api/purchase-returns", headers=h, json={
        "supplier_id": sup, "warehouse_id": rolls[0]["warehouse_id"], "entity_id": KSC, "supplier_flow": True, "reason": "cacat tenun",
        "items": [{"product_id": x["product_id"], "quantity": 0, "unit": "yard", "price": 10_000, "roll_ids": [x["id"]],
                   "reason": "cacat tenun"} for x in rolls]})
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["rolls"][0]["grade"] == "A"   # layar menulis grade sekarang di pilihan "Tetap"
    rid = r.json()["id"]
    for aksi in ("submit", "approve", "ship-to-supplier", "supplier-reject"):
        r = await klien.post(f"/api/purchase-returns/{rid}/{aksi}", headers=h, json={"reason": "di luar masa klaim"})
        assert r.status_code == 200, (aksi, r.text)
    return rid


async def test_SSOT15_grade_barang_kembali_lewat_pintu_grade(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    rolls = [await roll(db, KSC, "A", 80, 14_500.0), await roll(db, KSC, "A", 50, 10_000.0), await roll(db, KSC, "A", 30, 10_000.0)]
    rid = await _retur_ditolak(klien, h, db, rolls)
    jurnal = await db.journal_entries.count_documents({})
    # Grade di luar Master Grade atau nonaktif ditolak sebelum apa pun berubah, dan returnya tidak terkunci.
    for asing in ("ZZ", "C"):
        r = await klien.post(f"/api/purchase-returns/{rid}/goods-back", headers=h, json={"regrade": [
            {"roll_id": rolls[1]["id"], "grade": "B"}, {"roll_id": rolls[0]["id"], "grade": asing}]})
        assert r.status_code == 400 and asing in r.text, r.text
    for x in rolls:
        assert (await db.inventory_rolls.find_one({"id": x["id"]}))["status"] != "available"
    r = await klien.post(f"/api/purchase-returns/{rid}/goods-back", headers=h, json={"regrade": [
        {"roll_id": rolls[0]["id"], "grade": "BS"}, {"roll_id": rolls[1]["id"], "grade": "B"}]})
    assert r.status_code == 200 and r.json()["goods_back_regraded"] == 2, r.text
    bs, b, tetap = [await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}) for x in rolls]
    assert [(x["grade"], x["status"]) for x in (bs, b, tetap)] == [("BS", "available"), ("B", "available"), ("A", "available")]
    assert [x["grade_history"][-1]["source"] for x in (bs, b)] == ["supplier_return"] * 2 and not tetap.get("grade_history")
    # 80 yard × 14.500 = 1.160.000 turun nilai dengan jurnal, sama seperti pintu grade biasa.
    turun = await db.bs_penurunan_nilai.find_one({"roll_id": rolls[0]["id"]}, {"_id": 0})
    assert (turun["gl_status"], turun["selisih"]) == ("posted", 1_160_000.0) and bs["unit_cost"] == 0
    assert await db.journal_entries.count_documents({}) == jurnal + 1


async def test_SSOT16_daftar_awal_hp_memakai_grade_master(aplikasi, db):
    import domain_registry as dr
    from services import handheld_tasks as ht
    wh = {"id": uid("wh"), "name": "Gudang HP", "sharing_mode": "shared", "entity_ids": [], "is_active": True, "active": True}
    await db.warehouses.insert_one(dict(wh))
    sid = uid("cc")
    await db.cycle_count_sessions.insert_one({"id": sid, "mode": "registration", "status": "running", "warehouse_id": wh["id"],
                                              "entity_id": KSC, "registration": {}})
    ctx = SimpleNamespace(entity_ids=[KSC], assert_warehouse=lambda *_: None)
    reg = (await ht._exp_registration(ctx, "registration", sid))["registration"]
    assert reg["grades"] == dr.active_grade_values() and "C" not in reg["grades"]
    pt = await db.business_entities.find_one({"id": KSC}, {"_id": 0})
    assert [o["name"] for o in reg["owners"]] and reg["owners"][0]["name"] != KSC, (reg["owners"], pt)


async def test_SSOT17_konsolidasi_satu_rumus(klien, db, kepala_admin):
    async def jurnal(ent, tgl, baris):
        await db.journal_entries.insert_one({
            "id": uid("je"), "number": uid("JE"), "entity_id": ent, "date": tgl, "period": tgl[:7], "status": "posted",
            "source_type": "manual", "total_debit": 1000, "total_credit": 1000, "created_at": now_iso(),
            "lines": [{"account_code": k, "account_name": k, "debit": d, "credit": c} for k, d, c in baris]})
    from services.book_date import tanggal_buku
    hari = tanggal_buku()
    await jurnal(KSC, hari, [("1-1100", 1000, 0), ("4-1000", 0, 1000)])
    await jurnal(KANDA, hari, [("1-1100", 400, 0), ("4-1000", 0, 400)])
    await db.intercompany_eliminations.insert_one({
        "id": uid("elim"), "name": "Uji eliminasi", "effective_date": hari, "scope": "both", "statement": "both", "status": "active",
        "entity_from": KSC, "entity_to": KANDA, "balanced": True, "total_debit": 400, "total_credit": 400,
        "impact": {"revenue": -400.0, "cogs": -400.0},
        "lines": [{"account_code": "4-1000", "debit": 400, "credit": 0}, {"account_code": "5-1000", "debit": 0, "credit": 400}]})
    lama = await klien.get("/api/gl/consolidation", headers=kepala_admin)
    resmi = await klien.get("/api/finance/consolidation/summary", headers=kepala_admin, params={"year": int(hari[:4]), "as_of": hari})
    assert lama.status_code == resmi.status_code == 200, (lama.text, resmi.text)
    a, b = lama.json(), resmi.json()
    for k in ("revenue", "cogs", "opex", "net_income", "assets", "liabilities"):
        assert a["consolidated"][k] == b["consolidated"][k], k
        assert round(sum(r[k] for r in a["entities"]), 2) == a["gross"][k] == b["gross"][k], k
    assert b["elimination"]["revenue"] == -400 and a["consolidated"]["revenue"] == a["gross"]["revenue"] - 400
    assert {"cash", "ar", "ap", "journal_count", "net_margin"} <= set(a["entities"][0])


async def test_SSOT18_orang_yang_sama_dihitung_sekali(klien, db, kepala_admin):
    masa = "2026-10"
    for i, orang in enumerate((("e1", "e2", "e3"), ("e2", "e3"))):   # proses reguler, lalu susulan untuk dua orang yang sama
        rid = f"run_g2c_{i}"
        await db.hr_payroll_runs.insert_one({"id": rid, "entity_id": KSC, "period": masa, "status": "paid",
                                             "totals": {"employees": len(orang), "gross": 1000}})
        await db.hr_payslips.insert_many([{"id": f"{rid}_{e}", "run_id": rid, "employee_id": e, "entity_id": KSC} for e in orang])
    await db.hr_payroll_runs.insert_one({"id": "run_g2c_lama", "entity_id": KSC, "period": "2026-09", "status": "paid",
                                         "totals": {"employees": 7, "gross": 1000}})   # data lama tanpa slip
    r = await klien.get("/api/hr/analytics/summary", headers=kepala_admin, params={"period": masa, "entity_id": KSC})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["payroll"]["employees"], j["payroll"]["gross"]) == (3, 2000)
    assert {t["period"]: t["employees"] for t in j["payroll_trend"]}["2026-09"] == 7


def test_SSOT20_faktor_yard_hanya_di_uom_service():
    boleh = {"uom_service.py", "uom_rules_service.py"}   # sumbernya, dan baris bawaan tabel aturan konversi
    liar = [p.name for d in ("services", "routers") for p in (BACKEND / d).rglob("*.py")
            if p.name not in boleh and re.search(r"0\.9144|1\.0936", p.read_text(encoding="utf-8"))]
    assert not liar, f"pakai uom_service.METER_PER_YARD: {liar}"
