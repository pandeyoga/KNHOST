"""G1-I putaran 2 butir 4 — SATU keputusan "penyesuaian nilai persediaan ini tanpa jurnal"
(`adaptasi_service.penyesuaian_tanpa_jurnal`) untuk semua kejadian yang jurnalnya hanya persediaan lawan beban/pendapatan
penyesuaian. PT mode adaptasi: stok dan nilainya berubah, mutasinya tercatat bertanda `adaptasi`, buku besar tidak
disentuh; sesudah SEMUA kejadian saldo awal tetap boleh dicatat (K-06). PT biasa tetap berjurnal.

Roll uji 50 yd × Rp20.000 = 1.000.000. Nilai penyesuaian per kejadian (dihitung tangan) ada di `KEJADIAN`.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_bsk import produk, roll, uid

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
AKTOR, LAIN = {"id": "usr_admin", "name": "Admin", "role": "admin"}, {"id": "usr_lain", "name": "Lain", "role": "admin"}


@pytest.fixture(scope="module")
async def adaptasi_kanda(aplikasi):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KANDA,
                                    reason="uji G1-I mode adaptasi", actor="uji")
    return KANDA


async def _hapus_bs(db, ent: str) -> Dict[str, Any]:
    from services import bs_penghapusan as bp
    r = await roll(db, ent, "BS", 50)
    d = await bp.ajukan(entity_id=ent, roll_ids=[r["id"]], alasan="Rusak kena air di gudang", kunci=uid("k"), actor=AKTOR)
    d = await bp.putuskan(d["id"], setuju=True, alasan="Setuju dihapus", actor=LAIN)
    assert (d["status"], d["nilai_dihapus"]) == ("selesai", 1_000_000.0)
    return {"roll": r["id"], "status": d["gl_status"], "sisa": 0, "jenis": {"bs_dihapus"}}


async def _susut_potong(db, ent: str) -> Dict[str, Any]:
    from services import roll_service as rs
    r, rsv = await roll(db, ent, "A", 50), uid("rsv")
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"length_reserved": 10, "length_reservations": [
        {"id": rsv, "qty": 10, "ref": {"type": "uji", "id": "uji"}, "status": "reserved"}]}})
    o = await rs.confirm_cut(r["id"], rsv, actual_length=9, waste=1, actor="uji", waste_reason="Ujung kain kotor")
    return {"roll": r["id"], "status": o["waste_gl"]["gl_status"], "sisa": 40, "jenis": {"cut_waste"}}


async def _potong_mdq(db, ent: str) -> Dict[str, Any]:
    from services import mdq_cut_service as mdq
    r, ins = await roll(db, ent, "A", 50), uid("ins")
    await db.inspections.insert_one({"id": ins, "number": ins, "kind": "po_receipt", "status": "draft", "entity_id": ent,
                                     "lines": [{"id": "l1", "roll_id": r["id"]}]})
    d = await mdq.cut(ins, "l1", cut_yard=0.5, actor=AKTOR)
    assert (d["status"], d["value"]) == ("posted", 10_000.0)
    return {"roll": r["id"], "sisa": 49.5, "jenis": {"mdq_cut"}}


async def _retur(db, ent: str, **lain: Any) -> Dict[str, Any]:
    ret = {"id": uid("ret"), "number": uid("RTR"), "entity_id": ent, "status": "inspected", "customer_id": "cus_uji",
           "items": [], "created_at": now_iso(), **lain}
    await db.sales_returns.insert_one(dict(ret))
    return ret


async def _roll_retur(db, ent: str, ret: Dict[str, Any], **lain: Any) -> Dict[str, Any]:
    pid = await produk(db, f"Kain Retur {uid('x')[-4:]}")
    await db.products.update_one({"id": pid}, {"$set": {"price": 30_000}})
    return await roll(db, ent, lain.pop("grade", "A"), 50, 20_000.0, product_id=pid, **{
        "status": "quarantine", "return_id": ret["id"], "origin_type": "return", **lain})


async def _scrap_retur(db, ent: str) -> Dict[str, Any]:
    from services import return_service as rs
    ret = await _retur(db, ent)
    r = await _roll_retur(db, ent, ret)
    await rs.release_quarantine(ret["id"], "uji", [{"roll_id": r["id"], "action": "scrap"}], "kain sobek")
    d = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert (d["status"], d["unit_cost"], d["writeoff_amount"]) == ("damaged", 0.0, 1_000_000.0), d
    return {"roll": r["id"], "sisa": 50, "jenis": {"quarantine_scrap"}, "retur": ret["id"]}


async def _turun_mutu_retur(db, ent: str) -> Dict[str, Any]:
    """A 100 % → B 70 % dari harga Rp30.000 = rugi Rp9.000/yd × 50 = 450.000; biaya roll 20.000 → 11.000."""
    from services import return_service as rs
    ret = await _retur(db, ent)
    r = await _roll_retur(db, ent, ret)
    await rs.release_quarantine(ret["id"], "uji", [{"roll_id": r["id"], "action": "release", "grade": "B"}], "turun mutu")
    d = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert (d["grade"], d["unit_cost"]) == ("B", 11_000.0), d
    assert (await db.return_grade_impairments.find_one({"roll_id": r["id"]}))["amount"] == 450_000.0
    return {"roll": r["id"], "sisa": 50, "jenis": {"quarantine_release"}}


async def _buang_retur(db, ent: str) -> Dict[str, Any]:
    from services import return_disposition_service as rds
    ret = await _retur(db, ent)
    r = await _roll_retur(db, ent, ret, status="available", grade="BS")
    assert await rds._dispose(ret, [r], "tidak bisa dijual", "uji") == 1_000_000.0
    return {"roll": r["id"], "sisa": 0, "jenis": {"return_disposal"}}


async def _nasib(db, ent: str, qty_qc: float, **putusan: Any) -> Dict[str, Any]:
    from services import return_qc2_nasib as n
    ret = await _retur(db, ent, flow="qc2", status="settled")
    r = await _roll_retur(db, ent, ret)
    f = await n._start(ret, r["id"], r, {"id": "l1", "roll_no": r["roll_no"], "actual_qty": qty_qc, "grade_after": "A"},
                       {"cause": "", "finding": "", "cut_from": None, "cut_to": None, "cut_treatment": "", "grade": "A",
                        **putusan}, "uji", "usr_admin", now_iso())
    f = await n._run(ret, f, AKTOR, now_iso())
    assert f["status"] == "done", f
    return {"roll": r["id"], "fate": f}


async def _nasib_buang(db, ent: str) -> Dict[str, Any]:
    """QC mengukur 48 dari 50 yd (koreksi 40.000), lalu dibuang (960.000)."""
    o = await _nasib(db, ent, 48, fate="buang", grade="BS")
    assert (o["fate"]["adjust_amount"], o["fate"]["writeoff_amount"]) == (40_000.0, 960_000.0)
    assert o["fate"]["adjust_gl_status"] == o["fate"]["writeoff_gl_status"]
    # PP-06 (PG-450) — roll yang dibuang panjangnya nol dari pintu mana pun, sama dengan Tujuan barang retur; yang dibuang tercatat 48 yd
    assert (await db.inventory_rolls.find_one({"id": o["roll"]}))["disposed_qty"] == 48
    return {**o, "status": o["fate"]["writeoff_gl_status"], "sisa": 0, "jenis": {"return_qc_adjust", "quarantine_scrap"}}


async def _nasib_potong(db, ent: str) -> Dict[str, Any]:
    """5 yd cacat dibuang = 100.000; sisanya masuk stok grade A."""
    o = await _nasib(db, ent, 50, fate="potong", cut_from=45, cut_to=50, cut_treatment="dispose")
    return {**o, "sisa": 45, "jenis": {"return_disposal"}}


async def _bahan_sample(db, ent: str) -> Dict[str, Any]:
    from services import rnd_sample_service as smp
    r, sid = await roll(db, ent, "A", 50), uid("smp")
    await db.md_samples.insert_one({"id": sid, "number": sid, "status": "in_progress", "entity_id": ent, "rounds": [],
                                    "material_issues": [], "timeline": [], "created_at": now_iso()})
    o = await smp.issue_material(sid, {"roll_id": r["id"], "qty": 3}, "uji")
    assert o["issue"]["cost"] == 60_000.0
    return {"roll": r["id"], "sisa": 47, "jenis": {"sample_issue"}}


#: kejadian → nominal tiap jurnalnya di PT biasa (urut naik)
KEJADIAN = {_hapus_bs: [1_000_000], _susut_potong: [20_000], _potong_mdq: [10_000], _scrap_retur: [1_000_000],
            _turun_mutu_retur: [450_000], _buang_retur: [1_000_000], _nasib_buang: [40_000, 960_000],
            _nasib_potong: [100_000], _bahan_sample: [60_000]}


async def _jurnal(db, ent: str) -> Dict[str, Any]:
    return {j["id"]: j async for j in db.journal_entries.find({"entity_id": ent}, {"_id": 0})}


@pytest.mark.parametrize("kejadian", list(KEJADIAN), ids=lambda f: f.__name__.strip("_"))
@pytest.mark.parametrize("ent", [KANDA, KSC])
async def test_G1I_P2_4_U1_kejadian(db, adaptasi_kanda, kejadian, ent):
    lama = await _jurnal(db, ent)
    o = await kejadian(db, ent)
    baru: List[Dict[str, Any]] = [j for i, j in (await _jurnal(db, ent)).items() if i not in lama]
    rolls = await db.inventory_rolls.find({"$or": [{"id": o["roll"]}, {"parent_roll_id": o["roll"]}]}, {"_id": 0}).to_list(9)
    assert next(r for r in rolls if r["id"] == o["roll"])["length_remaining"] == o["sisa"]
    mutasi = [m async for m in db.inventory_movements.find({"roll_id": {"$in": [r["id"] for r in rolls]},
                                                           "movement_type": {"$in": list(o["jenis"])}}, {"_id": 0})]
    assert {m["movement_type"] for m in mutasi} == o["jenis"]
    if ent == KANDA:
        assert baru == [], [(j["source_type"], j["total_debit"]) for j in baru]
        assert all(m.get("adaptasi") is True for m in mutasi), mutasi
        assert o.get("status", "not_required") == "not_required"
    else:
        assert sorted(j["total_debit"] for j in baru) == KEJADIAN[kejadian]
        assert not any(m.get("adaptasi") for m in mutasi)


async def test_G1I_P2_4_U2_saldo_awal_tetap_boleh(db, adaptasi_kanda):
    """K-06 — di PT mode adaptasi, sesudah SEMUA kejadian di atas saldo awal masih boleh dicatat."""
    from services import gl_service as gl
    for kejadian in KEJADIAN:
        await kejadian(db, KANDA)
    await gl.assert_trueup_allowed(KANDA)
    with pytest.raises(gl.TrueupNotAllowed):
        await _susut_potong(db, KSC)
        await gl.assert_trueup_allowed(KSC)


async def test_G1I_P2_4_U3_batal_scrap_tanpa_jurnal(db, adaptasi_kanda):
    from services import return_service as rs
    o, lama = await _scrap_retur(db, KANDA), await _jurnal(db, KANDA)
    await rs.reverse_writeoff(o["retur"], "uji", reason="salah pilih roll")
    d = await db.inventory_rolls.find_one({"id": o["roll"]}, {"_id": 0})
    assert (d["status"], d["unit_cost"], d["writeoff_reversed"]) == ("available", 20_000.0, True)
    m = await db.inventory_movements.find_one({"roll_id": o["roll"], "movement_type": "writeoff_reversal"})
    assert m["adaptasi"] is True and await _jurnal(db, KANDA) == lama


async def test_G1I_P2_4_U4_mode_tak_terbaca_ditolak_sebelum_stok(db, adaptasi_kanda, monkeypatch):
    """Pengaturan tak terbaca → ditolak 503 sebelum apa pun berubah, bukan diam-diam berjurnal."""
    from fastapi import HTTPException
    from services import adaptasi_service

    async def rusak(entity_id):
        raise HTTPException(status_code=503, detail="Pengaturan mode adaptasi belum terbaca.")
    monkeypatch.setattr(adaptasi_service, "mode_aktif_ketat", rusak)
    for kejadian in KEJADIAN:
        lama = await _jurnal(db, KANDA)
        gerak = await db.inventory_movements.count_documents({})
        with pytest.raises(HTTPException) as e:
            await kejadian(db, KANDA)
        assert e.value.status_code == 503, kejadian
        assert await _jurnal(db, KANDA) == lama and await db.inventory_movements.count_documents({}) == gerak, kejadian


def test_G1I_P2_4_U5_satu_pemutus():
    """Tidak ada lagi keputusan mode adaptasi tersendiri di jalur nilai persediaan."""
    import pathlib
    akar = pathlib.Path(__file__).resolve().parents[1] / "services"
    lain = [p.name for p in akar.glob("*.py") if p.name != "adaptasi_service.py" and "mode_aktif_ketat" in p.read_text("utf-8")]
    assert lain == []
