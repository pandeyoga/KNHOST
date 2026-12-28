"""Lampiran bukti tagihan pemasok (faktur, nota, foto), satu tempat untuk semua jenis tagihan (PP-12, PG-1127; pola PK-24).

Diunggah selama tagihannya belum disahkan: tagihan biaya saat draf, tagihan dari PO saat draf atau menunggu persetujuan, tagihan kampanye
saat menunggu persetujuan, faktur jasa saat menunggu faktur mitra. Wajib tidaknya diatur PT: `isi_tagihan.periksa_lampiran`."""
from __future__ import annotations

from typing import Any, Dict, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services.isi_tagihan import lampiran_aktif

_BOLEH: Dict[str, Tuple[str, ...]] = {"expense": ("draft",), "campaign_expense": ("draft", "pending_approval"),
                                      "makloon_service": ("awaiting_invoice",)}


def status_boleh(bill: Dict[str, Any]) -> Tuple[str, ...]:
    return _BOLEH.get(bill.get("bill_type") or "", ("draft", "pending_approval"))


def _periksa_status(bill: Dict[str, Any]) -> None:
    if bill.get("status") not in status_boleh(bill):
        raise HTTPException(status_code=409, detail="Tagihan ini sudah disahkan atau dibatalkan, jadi lampirannya tidak bisa diubah lagi.")


async def tambah(bill: Dict[str, Any], filename: str, content_type: str, data: bytes, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    _periksa_status(bill)
    try:
        ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    att_id = new_id("att")
    path = f"vendor_bills/{bill['id']}/{att_id}.{storage.ext_of(filename)}"
    await storage.put_object(path, data, ct)
    att = {"id": att_id, "filename": filename or "lampiran", "content_type": ct, "size": len(data), "path": path,
           "uploaded_by": actor.get("name", ""), "uploaded_by_id": actor.get("id", ""), "uploaded_at": now_iso()}
    res = await db.vendor_bills.update_one({"id": bill["id"], "status": {"$in": list(status_boleh(bill))}},
                                           {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()},
                                            "$addToSet": {"editors": actor.get("id", "")}})   # R1 M6-3 — pengubah draf
    if not res.modified_count:
        try:
            await storage.delete_object(path)
        except Exception:  # noqa: BLE001
            pass
        raise HTTPException(status_code=409, detail="Tagihan baru saja diajukan — lampiran tidak disimpan.")
    await audit(actor.get("name", ""), "expense_bill_attachment_added", "vendor_bill", bill["id"],
                {"attachment_id": att_id, "filename": att["filename"]})
    return att


async def ambil(bill: Dict[str, Any], att_id: str):
    from services import storage_service as storage
    att = next((a for a in lampiran_aktif(bill) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    try:
        data, _ = await storage.get_object(att["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return att, data


async def hapus(bill: Dict[str, Any], att_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services import storage_service as storage
    _periksa_status(bill)
    att = next((a for a in lampiran_aktif(bill) if a.get("id") == att_id), None)
    if not att:
        raise HTTPException(status_code=404, detail="Lampiran tidak ditemukan.")
    res = await db.vendor_bills.update_one({"id": bill["id"], "status": {"$in": list(status_boleh(bill))}},
                                           {"$pull": {"attachments": {"id": att_id}}, "$set": {"updated_at": now_iso()},
                                            "$addToSet": {"editors": actor.get("id", "")}})   # R1 M6-3 — pengubah draf
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Tagihan baru saja diajukan — lampiran tidak dihapus.")
    try:
        await storage.delete_object(att["path"])
    except Exception:  # noqa: BLE001 — berkas yatim tidak menggagalkan penghapusan dari dokumen
        pass
    await audit(actor.get("name", ""), "expense_bill_attachment_deleted", "vendor_bill", bill["id"],
                {"attachment_id": att_id})
    return {"deleted": att_id}
