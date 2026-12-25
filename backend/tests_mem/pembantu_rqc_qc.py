"""RQC-T7 — pembantu SPK QC retur (QC Rancamalang) untuk uji retur qc2 (dipakai Task 7 dan sesudahnya; jangan disalin).

Fungsi biasa, bukan fixture. Pelengkap `pembantu_rqc.py` (berkas itu sudah penuh 400 baris).

* `spk_retur(ret_id)` — dokumen SPK `return_customer` retur ini (lahir otomatis saat retur disetujui).
* `baris_spk(spk_id, roll_id)` — baris SPK roll itu (dibaca ulang dari DB).
* `tugaskan(klien, h, spk_id)` — tugaskan SPK ke akun admin seed (harus 200; baris baru bisa diisi sesudah ditugaskan).
* `isi_baris(klien, h, spk_id, roll_id, **isian)` — isi baris roll bagian `qc` (form 4-point + isian qc2).
  → respons mentah.
* `tutup_spk(klien, h, spk_id, decision="terima")` — tutup SPK dengan keputusan. → respons mentah.
* `retur_lama_disetujui(db, dunia, kode="RX", qty=50)` — retur ALUR LAMA (tanpa `flow`) berstatus `approved`, roll sudah
  diterima di GDJ (bukan area QC — gerbang lama tetap membolehkan QC).
"""
from typing import Any, Dict

from core_utils import now_iso
from db import db as _db
from pembantu_rqc import uid

ADMIN = "admin@kainnusantara.id"


async def spk_retur(ret_id: str) -> Dict[str, Any]:
    spk = await _db.inspections.find_one({"kind": "return_customer", "ref_doc_id": ret_id}, {"_id": 0})
    assert spk, f"SPK QC retur {ret_id} belum ada"
    return spk


async def baris_spk(spk_id: str, roll_id: str) -> Dict[str, Any]:
    spk = await _db.inspections.find_one({"id": spk_id}, {"_id": 0})
    return next(ln for ln in spk["lines"] if ln.get("roll_id") == roll_id)


async def tugaskan(klien, h, spk_id: str) -> Dict[str, Any]:
    admin = await _db.users.find_one({"email": ADMIN}, {"_id": 0, "id": 1})
    r = await klien.post(f"/api/inspections/{spk_id}/assign", headers=h, json={"assigned_to": admin["id"]})
    assert r.status_code == 200, r.text
    return r.json()


async def isi_baris(klien, h, spk_id: str, roll_id: str, **isian: Any):
    """Seperti layar yang baru dimuat: membawa `seen` (G3-C), jadi mengisi ulang baris yang sudah berisi tetap boleh."""
    ln = await baris_spk(spk_id, roll_id)
    return await klien.post(f"/api/inspections/{spk_id}/lines/{ln['id']}/inspect", headers=h,
                            json={"part": "qc", "condition": "ok", "seen": [ln[k] for k in ("qc_at", "md_quality_at") if ln.get(k)], **isian})


async def tutup_spk(klien, h, spk_id: str, decision: str = "terima"):
    return await klien.post(f"/api/inspections/{spk_id}/finish", headers=h,
                            json={"decision": decision, "remark": "QC retur uji RQC selesai"})


async def retur_lama_disetujui(db, dunia: Dict[str, Any], kode: str = "RX", qty: float = 50) -> str:
    """Retur alur lama `approved` atas roll `kode` (Toko Lain), sudah diterima di GDJ. → id retur."""
    roll, so = dunia["rolls"][kode], dunia["so"]["lain"]
    sr = uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/RQC7/{sr[-6:]}", "entity_id": dunia["entity_id"], "status": "approved",
        "order_id": so["id"], "order_number": so["number"], "customer_id": dunia["lain"]["id"],
        "customer_name": "Toko Lain", "attachments": [{"id": "att_rqc7", "name": "foto.jpg"}], "created_at": now_iso(),
        "roll_locations": {roll["id"]: {"stage": "received", "warehouse_id": dunia["gdj"], "is_qc_area": False}},
        "goods_arrived_at": now_iso(),
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": qty,
                   "unit": "yard", "condition": "ok", "reason": "salah warna", "roll_ids": [roll["id"]],
                   "roll_qtys": {roll["id"]: qty}}]})
    return sr
