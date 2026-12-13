"""PLB-T5 — kasus toko tanpa belanja (`customer_dormancy_cases`), satu kasus `terbuka` per toko (indeks unik sebagian
`uq_dormancy_open`). Dibuka tugas harian (`customer_dormancy_job`), diputus manajer (Task 6).

Status: `terbuka` · `dipertahankan` · `dipindah` · `dilepas` · `batal`. `decision` = `{aksi, by_id, by_name, at, reason,
to_sales_id, to_entity_id}`; aktor otomatis = `SISTEM`. Hitungan "tanpa belanja" hanya dari `customer_dormancy`.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db

COLL = "customer_dormancy_cases"
SISTEM = {"id": "system", "name": "Sistem"}


def id_kasus() -> str:
    return new_id("cdc")


def keputusan(aksi: str, alasan: str, *, aktor: Optional[Dict[str, Any]] = None, to_sales_id: str = "",
              to_entity_id: str = "") -> Dict[str, Any]:
    a = aktor or SISTEM
    return {"aksi": aksi, "by_id": a["id"], "by_name": a["name"], "at": now_iso(), "reason": alasan,
            "to_sales_id": to_sales_id, "to_entity_id": to_entity_id}


async def buka_kasus(row: Dict[str, Any], *, status: str = "terbuka", decision: Optional[Dict[str, Any]] = None,
                     case_id: str = "") -> Optional[Dict[str, Any]]:
    """Sisip kasus dari satu baris `customer_dormancy.daftar_toko_pt`. `None` bila toko itu sudah punya kasus terbuka
    (`DuplicateKeyError` ditelan → tugas harian boleh jalan berkali-kali). `case_id` = id yang sudah dipakai sebagai `ref`
    riwayat pemilik (lepas otomatis)."""
    from indexes import is_duplicate_on
    now = now_iso()
    doc = {"id": case_id or id_kasus(), "customer_id": row["customer_id"], "customer_name": row.get("name") or "",
           "customer_code": row.get("code") or "", "entity_id": row.get("entity_id") or "",
           "owner_sales_id": row.get("sales_id") or "", "owner_sales_name": row.get("sales_name") or "",
           "reference_date": row.get("reference_date") or "", "days_without_order": int(row.get("hari") or 0),
           "batas": int(row.get("batas") or 0), "status": status, "decision": decision,
           "created_at": now, "closed_at": None if status == "terbuka" else now}
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError as exc:
        if is_duplicate_on(exc, "customer_id"):
            return None
        raise
    return doc


async def _alasan_basi(k: Dict[str, Any], c: Optional[Dict[str, Any]], akt: Dict[str, str], hari_ini: str,
                       batas: int) -> str:
    from services import customer_dormancy as dorm
    if not c or c.get("status") not in dorm.STATUS_DIHITUNG:
        return "Toko nonaktif"
    if (c.get("assigned_sales_id") or "") != k["owner_sales_id"] or (c.get("entity_id") or "") != k["entity_id"]:
        return "Pemegang berubah"
    if not dorm.tanpa_belanja(c, akt.get("last_order_at") or "", hari_ini, batas):
        return "Toko belanja lagi"
    return ""


async def tutup_kasus_basi(entity_id: str, hari_ini: str) -> int:
    """Tutup (`batal`) kasus `terbuka` PT ini yang sudah basi: toko belanja lagi / tidak lagi tanpa belanja, pemegang
    atau PT-nya berubah, atau toko nonaktif. Mengembalikan jumlah kasus yang ditutup."""
    from services import customer_dormancy as dorm
    from services.customer_activity import aktivitas_toko
    kasus = [k async for k in db[COLL].find({"entity_id": entity_id, "status": "terbuka"}, {"_id": 0})]
    if not kasus:
        return 0
    batas = await dorm.batas_hari(entity_id, hari_ini)
    ids = [k["customer_id"] for k in kasus]
    toko = {c["id"]: c async for c in db.customers.find({"id": {"$in": ids}}, {**dorm._PROYEKSI, "status": 1})}
    akt = await aktivitas_toko(ids)
    ditutup = 0
    for k in kasus:
        alasan = await _alasan_basi(k, toko.get(k["customer_id"]), akt.get(k["customer_id"]) or {}, hari_ini, batas)
        if not alasan:
            continue
        hasil = await db[COLL].update_one({"id": k["id"], "status": "terbuka"},
                                          {"$set": {"status": "batal", "closed_at": now_iso(),
                                                    "decision": keputusan("batal", alasan)}})
        ditutup += hasil.modified_count
    return ditutup
