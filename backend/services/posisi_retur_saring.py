"""G4-B — saringan "Posisi" di daftar retur jual dan retur beli, dikerjakan server supaya halaman dan jumlahnya benar.

Pasangan `posisi_retur.kunci_jual` / `kunci_beli`: aturan dan urutannya sama, dan dijaga satu uji atas semua bentuk dokumen
(`tests_mem/test_GB_G4B_posisi.py`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from services import purchase_return_state as prs
from services import return_qc2_flow as qflow
from services import return_state as st
from services.posisi_retur import AKHIR, BELI, DARI_TAHAP, PILIHAN


def _qc2_jalur_pulang() -> Dict[str, Any]:
    return {"goods_return_pending": {"$gt": 0},
            "$or": [{"status": {"$in": list(qflow.END_STATUSES)}}, {"goods_stage": {"$in": list(qflow.GOODS_TERMINAL)}}]}


def _ada_roll_di_jalan() -> Dict[str, Any]:
    return {"$expr": {"$in": ["in_transit", {"$map": {
        "input": {"$objectToArray": {"$ifNull": ["$roll_locations", {}]}}, "as": "l", "in": "$$l.v.stage"}}]}}


_DIBAWA = {"$or": [{"jemput.status": "dibawa"}, {"return_shipment.shipped": True}, {"shipped_to_store_at": {"$nin": [None, ""]}}]}
_TIBA = {"$or": [{"goods_arrived_at": {"$nin": [None, ""]}}, {"status": st.INSPECTED}]}


def _saring_lama(kunci: str) -> Optional[Dict[str, Any]]:
    """Retur alur lama: sama urutannya dengan `_kunci_lama`."""
    if kunci == "tuntas":
        return {"status": {"$in": list(AKHIR)}}
    if kunci == "periksa":
        return {"status": st.INSPECTING}
    terbuka = {"status": {"$nin": [*AKHIR, st.INSPECTING]}}
    jalan = _ada_roll_di_jalan()
    if kunci == "jalan":
        return {"$and": [terbuka, {"$or": [jalan, {"$and": [{"$nor": [_TIBA]}, _DIBAWA]}]}]}
    if kunci == "gudang":
        return {"$and": [terbuka, _TIBA, {"$nor": [jalan]}]}
    if kunci == "pelanggan":
        return {"$and": [terbuka, {"$nor": [_TIBA, _DIBAWA, jalan]}]}
    return None


def _saring_qc2(kunci: str) -> Dict[str, Any]:
    pulang = _qc2_jalur_pulang()
    if kunci == "kembalikan":
        return pulang
    if kunci == "tuntas":
        inti: Dict[str, Any] = {"goods_stage": {"$in": list(qflow.GOODS_TERMINAL)}}
    elif kunci == "pelanggan":
        inti = {"goods_stage": {"$in": ["at_customer", None, ""]}, "jemput.status": {"$ne": "dibawa"}}
    elif kunci == "jalan":
        inti = {"$or": [{"goods_stage": {"$in": ["with_holder", "in_transit"]}},
                        {"goods_stage": {"$in": ["at_customer", None, ""]}, "jemput.status": "dibawa"}]}
    else:
        inti = {"goods_stage": {"$in": [t for t, k in DARI_TAHAP.items() if k == kunci]}}
    return {"$and": [inti, {"$nor": [pulang]}]}


def _saring_beli(kunci: str) -> Dict[str, Any]:
    berakhir = {"status": {"$in": ["rejected", "cancelled"]}}
    menunggu = {"supplier_rejected_rolls": {"$elemMatch": {"goods_back_at": {"$in": [None, ""]}}}}
    di_pemasok = {"$and": [{"status": "approved"}, {"$or": [{"supplier_status": prs.REJECTED},
                                                             {"$and": [{"supplier_status": prs.ACCEPTED}, menunggu]}]}]}
    jalan = {"status": "approved", "supplier_status": prs.SHIPPED}
    if kunci == "jalan":
        return jalan
    if kunci == "pemasok":
        return di_pemasok
    tuntas = {"$or": [berakhir, {"$and": [{"status": "approved", "supplier_status": {"$in": [prs.ACCEPTED, prs.GOODS_BACK]}},
                                          {"$nor": [di_pemasok]}]}]}
    return tuntas if kunci == "tuntas" else {"$nor": [jalan, di_pemasok, tuntas]}


def saringan(jenis: str, kunci: str) -> Dict[str, Any]:
    """Kueri saringan "Posisi" (`a` atau `a,b`); kunci tak dikenal = tidak ada baris; kosong = tanpa saringan."""
    minta = [k for k in str(kunci or "").split(",") if k]
    if not minta:
        return {}
    out: List[Dict[str, Any]] = []
    for k in minta:
        if k not in PILIHAN[jenis]:
            continue
        if jenis == BELI:
            out.append(_saring_beli(k))
            continue
        out.append({"$and": [{"flow": qflow.QC2}, _saring_qc2(k)]})
        lama = _saring_lama(k)
        if lama:
            out.append({"$and": [{"flow": {"$ne": qflow.QC2}}, lama]})
    return {"$or": out} if out else {"id": "__none__"}
