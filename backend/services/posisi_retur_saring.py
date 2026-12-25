"""G4-B — saringan "Posisi" di daftar retur jual dan retur beli, dikerjakan server supaya halaman dan jumlahnya benar.

Pasangan `posisi_retur.kunci_jual` / `kunci_beli`: aturannya sama, dan dijaga satu uji atas semua bentuk dokumen
(`tests_mem/test_GB_G4B_posisi.py`). Tidak ada ringkasan yang disimpan, jadi tidak ada yang bisa basi.

Supaya tidak membaca semua retur PT: tiap posisi dipecah menjadi cabang yang tidak tumpang tindih, masing-masing dengan indeksnya
(`indexes.py`), dan menghitungnya memakai indeks itu. "Selesai" berisi hampir semua retur lama, jadi jumlahnya = semua dikurangi yang
belum selesai: setiap retur ada di tepat satu posisi.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Tuple

from services import purchase_return_state as prs
from services import return_qc2_flow as qflow
from services import return_state as st
from services.posisi_retur import _AKHIR_TANPA_TIBA, AKHIR, BELI, DARI_TAHAP, PILIHAN

logger = logging.getLogger(__name__)
Kueri = Dict[str, Any]
_STATUS = "entity_id_1_status_1_created_at_-1"
_TAHAP = "flow_1_goods_stage_1_entity_id_1"
_PULANG = "flow_1_goods_return_pending_1_entity_id_1"
_JEMPUT = "jemput.status_1_entity_id_1_status_1"
_PEMASOK = "entity_id_1_status_1_supplier_status_1_created_at_-1"
_DITOLAK = "entity_id_1_supplier_rejected_rolls.roll_id_1"
_DI_TOKO = ["at_customer", None, ""]


def _qc2_jalur_pulang() -> Kueri:
    return {"goods_return_pending": {"$gt": 0},
            "$or": [{"status": {"$in": list(qflow.END_STATUSES)}}, {"goods_stage": {"$in": list(qflow.GOODS_TERMINAL)}}]}


def _ada_roll_di_jalan() -> Kueri:
    return {"$expr": {"$in": ["in_transit", {"$map": {
        "input": {"$objectToArray": {"$ifNull": ["$roll_locations", {}]}}, "as": "l", "in": "$$l.v.stage"}}]}}


def saring_pulang_lama() -> Kueri:
    """Sama dengan `posisi_retur.pulang_lama` (tanpa alurnya)."""
    return {"jemput.status": "dibawa", "jemput.dikembalikan_pada": {"$in": [None, ""]}, "status": {"$in": [st.REJECTED, *_AKHIR_TANPA_TIBA]},
            "$or": [{"status": st.REJECTED}, {"goods_arrived_at": {"$in": [None, ""]}}]}


_DIBAWA = {"$or": [{"jemput.status": "dibawa"}, {"return_shipment.shipped": True}, {"shipped_to_store_at": {"$nin": [None, ""]}}]}
_TIBA = {"$or": [{"goods_arrived_at": {"$nin": [None, ""]}}, {"status": st.INSPECTED}]}


def _lama(kunci: str) -> Tuple[Kueri, str]:
    """Retur alur lama: sama urutannya dengan `_kunci_lama`."""
    if kunci == "kembalikan":
        return saring_pulang_lama(), _JEMPUT
    if kunci == "tuntas":
        return {"status": {"$in": list(AKHIR)}, "$nor": [saring_pulang_lama()]}, _STATUS
    if kunci == "periksa":
        return {"status": st.INSPECTING}, _STATUS
    terbuka = {"status": {"$nin": [*AKHIR, st.INSPECTING]}}
    jalan = _ada_roll_di_jalan()
    if kunci == "jalan":
        return {"$and": [terbuka, {"$or": [jalan, {"$and": [{"$nor": [_TIBA]}, _DIBAWA]}]}]}, _STATUS
    if kunci == "gudang":
        return {"$and": [terbuka, _TIBA, {"$nor": [jalan]}]}, _STATUS
    return {"$and": [terbuka, {"$nor": [_TIBA, _DIBAWA, jalan]}]}, _STATUS


def _qc2(kunci: str) -> Tuple[Kueri, str]:
    pulang = _qc2_jalur_pulang()
    if kunci == "kembalikan":
        return pulang, _PULANG
    if kunci == "tuntas":
        inti: Kueri = {"goods_stage": {"$in": list(qflow.GOODS_TERMINAL)}}
    elif kunci == "pelanggan":
        inti = {"goods_stage": {"$in": _DI_TOKO}, "jemput.status": {"$ne": "dibawa"}}
    elif kunci == "jalan":
        inti = {"goods_stage": {"$in": ["with_holder", "in_transit", *_DI_TOKO]},
                "$or": [{"goods_stage": {"$in": ["with_holder", "in_transit"]}}, {"jemput.status": "dibawa"}]}
    else:
        inti = {"goods_stage": {"$in": [t for t, k in DARI_TAHAP.items() if k == kunci]}}
    return {"$and": [inti, {"$nor": [pulang]}]}, _TAHAP


def _beli(kunci: str) -> List[Tuple[Kueri, str]]:
    # `roll_id` ikut disaring supaya hanya retur yang punya roll ditolak yang dibaca
    menunggu = {"supplier_rejected_rolls": {"$elemMatch": {"roll_id": {"$gt": ""}, "goods_back_at": {"$in": [None, ""]}}}}
    diterima = {"status": "approved", "supplier_status": prs.ACCEPTED}
    if kunci == "jalan":
        return [({"status": "approved", "supplier_status": prs.SHIPPED}, _PEMASOK)]
    if kunci == "pemasok":
        return [({"status": "approved", "supplier_status": prs.REJECTED}, _PEMASOK), ({**diterima, **menunggu}, _DITOLAK)]
    if kunci == "tuntas":
        return [({"status": {"$in": ["rejected", "cancelled"]}}, _PEMASOK), ({"status": "approved", "supplier_status": prs.GOODS_BACK}, _PEMASOK),
                ({**diterima, "$nor": [menunggu]}, _PEMASOK)]
    return [({"status": {"$nin": ["approved", "rejected", "cancelled"]}}, _PEMASOK),
            ({"status": "approved", "supplier_status": {"$nin": [prs.SHIPPED, prs.REJECTED, prs.ACCEPTED, prs.GOODS_BACK]}}, _PEMASOK)]


def _cabang(jenis: str, kunci: List[str]) -> List[Tuple[Kueri, str]]:
    """`[(kueri, indeksnya)]` yang tidak tumpang tindih."""
    out: List[Tuple[Kueri, str]] = []
    for k in kunci:
        if jenis == BELI:
            out += _beli(k)
            continue
        (lama, a), (qc2, b) = _lama(k), _qc2(k)
        out += [({"$and": [{"flow": qflow.QC2}, qc2]}, b), ({"$and": [{"flow": {"$ne": qflow.QC2}}, lama]}, a)]
    return out


def _dikenal(jenis: str, kunci: str) -> List[str]:
    return [k for k in PILIHAN[jenis] if k in str(kunci or "").split(",")]


def saringan(jenis: str, kunci: str) -> Kueri:
    """Kueri saringan "Posisi" (`a` atau `a,b`); kunci tak dikenal = tidak ada baris; kosong = tanpa saringan."""
    if not [k for k in str(kunci or "").split(",") if k]:
        return {}
    out = [q for q, _ in _cabang(jenis, _dikenal(jenis, kunci))]
    return {"$or": out} if out else {"id": "__none__"}


def kueri_jumlah(jenis: str, dasar: Kueri, kunci: str) -> List[Tuple[int, Kueri, str]]:
    """`[(tanda, kueri, indeks)]`: jumlah dokumennya, ditambah atau dikurangkan menurut tandanya, = banyaknya dokumen di saringan ini."""
    from pagination import merge_query
    minta = _dikenal(jenis, kunci)
    if not str(kunci or "").strip(","):
        return [(1, dasar, "")]
    if "tuntas" not in minta:
        return [(1, merge_query(dasar, q), i) for q, i in _cabang(jenis, minta)]
    return [(1, dasar, ""), *((-1, merge_query(dasar, q), i) for q, i in _cabang(jenis, [k for k in PILIHAN[jenis] if k not in minta]))]


async def per_status(jenis: str, koleksi: Any, dasar: Kueri, kunci: str) -> Dict[str, int]:
    """Jumlah dokumen per status di saringan ini."""
    out: Dict[str, int] = {}
    for tanda, q, indeks in kueri_jumlah(jenis, dasar, kunci):
        pipa = [{"$match": q}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]
        try:
            baris = await koleksi.aggregate(pipa, **({"hint": indeks} if indeks else {})).to_list(100)
        except Exception as exc:  # noqa: BLE001 — indeksnya belum dibuat: hasilnya sama, hanya lebih lambat
            if not indeks:
                raise
            logger.warning("[posisi_retur] menghitung tanpa indeks %s: %s", indeks, exc)
            baris = await koleksi.aggregate(pipa).to_list(100)
        for r in baris:
            out[r.get("_id")] = out.get(r.get("_id"), 0) + tanda * int(r["n"])
    return {k: n for k, n in out.items() if n}


async def jumlah(jenis: str, koleksi: Any, dasar: Kueri, kunci: str) -> int:
    return sum((await per_status(jenis, koleksi, dasar, kunci)).values())
