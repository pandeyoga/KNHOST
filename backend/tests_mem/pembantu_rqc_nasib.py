"""RQC-T8 — pembantu uji "Terapkan nasib" barang retur qc2 (dipakai Task 8 dan sesudahnya; jangan disalin).

Fungsi biasa, bukan fixture. Pelengkap `pembantu_rqc.py` (penuh) dan `pembantu_rqc_qc.py` (SPK QC retur).

* `terapkan(klien, h, ret_id, roll_id, override=None)` — `POST /api/sales-returns/{id}/qc2/rolls/{roll}/fate`.
  → respons mentah.
* `nasib(ret_id, roll_id)` — dokumen `return_roll_fates` roll itu (None bila belum ada).
* `temuan(klien, h, customer_id)` — `GET /api/sales-returns-findings?customer_id=`. → respons mentah.
* `daftar_nasib(klien, h, ret_id)` — `GET /api/sales-returns/{id}/qc2/fates`. → respons mentah.
* `roll_fisik(ret_id, roll_id)` — roll karantina retur (bernilai) untuk roll klaim itu (roll utuh = id sama; roll
  dipotong pelanggan = roll anak bernomor induk).
* `jurnal_aktif(daftar)` — jurnal yang belum dibatalkan.
"""
from typing import Any, Dict, List, Optional

from db import db as _db


def fid(ret_id: str, roll_id: str) -> str:
    return f"{ret_id}:{roll_id}"


async def terapkan(klien, h, ret_id: str, roll_id: str, override: Optional[Dict[str, Any]] = None):
    """PP-06 — alasannya selalu dikirim dan baris SPK-nya diberi foto: keduanya wajib bila nasibnya dibuang."""
    await _db.inspections.update_one({"kind": "return_customer", "lines": {"$elemMatch": {"roll_id": roll_id, "qc_photos": {"$exists": False}}}},
                                     {"$set": {"lines.$.qc_photos": [{"id": "foto_uji", "content_type": "image/png"}]}})
    return await klien.post(f"/api/sales-returns/{ret_id}/qc2/rolls/{roll_id}/fate", headers=h,
                            json={"alasan": "Kainnya lapuk", **({"override": override} if override else {})})


async def nasib(ret_id: str, roll_id: str) -> Optional[Dict[str, Any]]:
    return await _db.return_roll_fates.find_one({"return_id": ret_id, "roll_id": roll_id}, {"_id": 0})


async def temuan(klien, h, customer_id: str):
    return await klien.get("/api/sales-returns-findings", headers=h, params={"customer_id": customer_id})


async def daftar_nasib(klien, h, ret_id: str):
    return await klien.get(f"/api/sales-returns/{ret_id}/qc2/fates", headers=h)


async def roll_fisik(ret_id: str, roll_id: str) -> Dict[str, Any]:
    roll = await _db.inventory_rolls.find_one({"return_intake.return_id": ret_id,
                                               "return_intake.source_roll_id": roll_id,
                                               "cutloss_piece": {"$exists": False}}, {"_id": 0})
    assert roll, f"roll karantina retur {roll_id} tidak ada"
    return roll


def jurnal_aktif(daftar: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [j for j in daftar if j.get("status") not in ("void", "reversed")]
