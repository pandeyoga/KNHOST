"""RQC-T8 — bacaan nasib barang retur qc2: panel Nasib barang per roll (`GET /sales-returns/{id}/qc2/fates`), temuan QC
retur di kartu pelanggan (`GET /sales-returns-findings`), dan ringkasan dokumen nasib tanpa nilai uang untuk pengguna
tanpa `costing.view` (S-10), plus pembantu bersama penulisnya `return_qc2_nasib` (nama koleksi, roll
bernilai, nomor roll) — dipisah supaya tiap berkas ≤ 400 baris.
"""
from typing import Any, Dict, List, Optional

from db import db
from services import return_qc2_flow as qflow

COLL = "return_roll_fates"
FINDINGS = "customer_return_findings"
#: hasil QC baris SPK yang dipotret di dokumen nasib / ditampilkan panel
QC_KEYS = ("grade_after", "actual_qty", "points_snapshot", "defects", "condition", "qc_by", "qc_at", "inspected_by",
           "inspected_at")
#: nilai uang di dokumen nasib — hanya untuk pemegang `costing.view` (S-10)
MONEY_KEYS = ("unit_cost", "base_unit_cost", "adjust_amount", "impairment_amount", "writeoff_amount")


async def roll_no_of(roll_id: str) -> str:
    r = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "roll_no": 1})
    return (r or {}).get("roll_no") or roll_id


async def stock_roll(return_id: str, roll_id: str) -> Optional[Dict[str, Any]]:
    """Roll karantina retur yang SUDAH dinilai (sejak nota kredit) untuk roll klaim ini (bukan potongan cutloss)."""
    return await db.inventory_rolls.find_one(
        {"return_intake.return_id": return_id, "return_intake.source_roll_id": roll_id,
         "return_intake.state": "valued", "cutloss_piece": {"$exists": False}}, {"_id": 0})


async def stok_gagal(ret: Dict[str, Any], roll_id: str, roll_no: str = "") -> str:
    """RQC-FIX T4 — teks perbaikan bila roll tercatat diterima/tiba di gudang KN tetapi tidak punya roll karantina retur
    (penerimaan stok gagal saat dipindai). Jalan perbaikannya: pindai terima ulang di gudang itu
    (`return_journey_service.scan`). "" = bukan kasus itu."""
    loc = (ret.get("roll_locations") or {}).get(roll_id) or {}
    if loc.get("stage") not in ("received", "arrived"):
        return ""
    from services import return_intake_service as _intake
    if await _intake.has_intake(ret["id"], roll_id):
        return ""
    from services.return_journey_service import PESAN_STOK_GAGAL
    return PESAN_STOK_GAGAL.format(roll=roll_no or await roll_no_of(roll_id),
                                   gudang=loc.get("warehouse_name") or "gudang itu")


async def nilai_tertunda(ret: Dict[str, Any], roll_id: str) -> bool:
    """P2-C — uangnya sudah diproses dan rollnya sudah di gudang, tetapi nilainya masih dalam perjalanan (pendaratannya ditunda)."""
    di = ((ret.get("roll_locations") or {}).get(roll_id) or {}).get("stage")
    return di in ("received", "arrived") and bool(await db.return_transit_values.find_one(
        {"return_id": ret["id"], "roll_id": roll_id, "status": "open"}, {"_id": 1}))


def ringkas(fate: Optional[Dict[str, Any]], nilai_terlihat: bool) -> Optional[Dict[str, Any]]:
    """Dokumen nasib untuk layar; nilai uang hanya bila `nilai_terlihat` (`costing.view`)."""
    if not fate or nilai_terlihat:
        return fate
    out = {k: v for k, v in fate.items() if k not in MONEY_KEYS}
    if out.get("split"):
        tanpa = ("value", "impairment_amount")
        out["split"] = {**out["split"], "pieces": [{k: v for k, v in p.items() if k not in tanpa}
                                                   for p in out["split"].get("pieces") or []]}
    return out


async def list_fates(ret: Dict[str, Any], nilai_terlihat: bool) -> Dict[str, Any]:
    """Panel Nasib barang: per roll yang ditunggu — lokasi, hasil QC baris SPK, usulan, status nasib, dan galat §12 yang
    sekarang menahan "Terapkan nasib" (`blocked`, "" = siap)."""
    lines = await qflow.spk_lines(ret, db)
    fates = {f["roll_id"]: f async for f in db[COLL].find({"return_id": ret["id"]}, {"_id": 0})}
    transit = {t["roll_id"]: t["status"] async for t in db.return_transit_values.find(
        {"return_id": ret["id"], "status": {"$in": ["open", "lost"]}}, {"_id": 0, "roll_id": 1, "status": 1})}   # P2-C
    items = []
    for rid in qflow.expected_rolls(ret):
        ln, f = lines.get(rid) or {}, fates.get(rid)
        if f and f.get("status") == "done":
            blocked = "NASIB_SUDAH_DITERAPKAN"
        elif not f and not await stock_roll(ret["id"], rid):   # RQC-FIX T4 — penerimaan stok gagal: pindai ulang
            blocked = "PENERIMAAN_STOK_GAGAL" if await stok_gagal(ret, rid) else "NILAI_BELUM_MASUK" if await nilai_tertunda(ret, rid) \
                else "UANG_PELANGGAN_BELUM_DIPROSES"
        else:
            blocked = "" if ln.get("grade_after") else "HASIL_QC_BELUM_ADA"
        no = ln.get("roll_no") or (f or {}).get("roll_no") or await roll_no_of(rid)
        items.append({"roll_id": rid, "roll_no": no, "location": (ret.get("roll_locations") or {}).get(rid) or {},
                      "qc": {k: ln.get(k) for k in QC_KEYS} if ln.get("grade_after") else None,
                      "proposal": ln.get("qc2") or None, "fate_status": (f or {}).get("status", ""),
                      "fate": ringkas(f, nilai_terlihat), "blocked": blocked, "transit": transit.get(rid, "")})
    return {"items": items, "goods_stage": ret.get("goods_stage", "")}


async def findings_for(customer_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    """Temuan QC retur (penyebab pelanggan) untuk kartu pelanggan, terbaru dulu."""
    return await db[FINDINGS].find({"customer_id": customer_id}, {"_id": 0}).sort("at", -1).to_list(limit)
