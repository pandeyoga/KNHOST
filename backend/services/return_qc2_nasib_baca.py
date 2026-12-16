"""RQC-T8 — bacaan nasib barang retur qc2: panel Nasib barang per roll (`GET /sales-returns/{id}/qc2/fates`), temuan QC
retur di kartu pelanggan (`GET /sales-returns-findings`), dan ringkasan dokumen nasib tanpa nilai uang untuk pengguna
tanpa `costing.view` (S-10). Penulisnya `return_qc2_nasib` (dipisah supaya tiap berkas ≤ 400 baris).
"""
from typing import Any, Dict, List, Optional

from db import db
from services import return_qc2_flow as qflow
from services import return_qc2_nasib as nasib

#: nilai uang di dokumen nasib — hanya untuk pemegang `costing.view` (S-10)
MONEY_KEYS = ("unit_cost", "base_unit_cost", "adjust_amount", "impairment_amount", "writeoff_amount")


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
    fates = {f["roll_id"]: f async for f in db[nasib.COLL].find({"return_id": ret["id"]}, {"_id": 0})}
    items = []
    for rid in qflow.expected_rolls(ret):
        ln, f = lines.get(rid) or {}, fates.get(rid)
        if f and f.get("status") == "done":
            blocked = "NASIB_SUDAH_DITERAPKAN"
        elif not f and not await nasib.stock_roll(ret["id"], rid):
            blocked = "UANG_PELANGGAN_BELUM_DIPROSES"
        else:
            blocked = "" if ln.get("grade_after") else "HASIL_QC_BELUM_ADA"
        no = ln.get("roll_no") or (f or {}).get("roll_no") or await nasib.roll_no_of(rid)
        items.append({"roll_id": rid, "roll_no": no, "location": (ret.get("roll_locations") or {}).get(rid) or {},
                      "qc": {k: ln.get(k) for k in nasib.QC_KEYS} if ln.get("grade_after") else None,
                      "proposal": ln.get("qc2") or None, "fate_status": (f or {}).get("status", ""),
                      "fate": ringkas(f, nilai_terlihat), "blocked": blocked})
    return {"items": items, "goods_stage": ret.get("goods_stage", "")}


async def findings_for(customer_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    """Temuan QC retur (penyebab pelanggan) untuk kartu pelanggan, terbaru dulu."""
    return await db[nasib.FINDINGS].find({"customer_id": customer_id}, {"_id": 0}).sort("at", -1).to_list(limit)
