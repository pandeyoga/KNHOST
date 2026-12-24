"""Lampiran bukti retur — satu jalur untuk retur ke supplier & retur antar-PT (permintaan pemilik 23 Okt 2026).

Retur pelanggan sudah punya lampiran sendiri (`routers/sales_returns.py`); dua retur lainnya dulu tanpa bukti sama
sekali, padahal klaim ke supplier / PT penjual justru butuh foto cacat PER ROLL. Lampiran berlabel `roll_id`
adalah foto roll itu; kosong = bukti dokumen. Bentuk lampiran sama dengan retur pelanggan supaya satu panel
(`ReturnRollsPanel`) bisa menampilkan ketiganya.
"""
import logging
from typing import Any, Dict, Optional

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response

from core_utils import new_id, now_iso
from db import db
from services import storage_service as storage

logger = logging.getLogger("lampiran")


def claimed_roll_ids(doc: Dict[str, Any]) -> set:
    return {r for it in doc.get("items") or [] for r in (it.get("roll_ids") or [])}


async def store(coll: str, doc: Dict[str, Any], file: UploadFile, roll_id: str, actor_name: str,
                match: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Simpan satu berkas. `match` = filter dokumen yang ikut menerima lampiran (dokumen kembar antar-PT).
    ValueError → 400 di router."""
    roll_id = (roll_id or "").strip()
    if roll_id and roll_id not in claimed_roll_ids(doc):
        raise ValueError("Foto per roll: roll ini bukan roll klaim retur.")
    data = await file.read()
    content_type = storage.validate_upload(file.filename, file.content_type, len(data), data[:16])
    path = f"{coll}/{doc['id']}/{new_id('att')}-{file.filename}"
    result = await storage.put_object(path, data, content_type)
    att = {"id": new_id("att"), "filename": file.filename, "url": result.get("url", ""), "path": path,
           "size": len(data), "content_type": content_type, "uploaded_by": actor_name, "uploaded_at": now_iso(),
           "is_deleted": False, "roll_id": roll_id}
    await db[coll].update_many(match or {"id": doc["id"]},
                               {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}})
    return att


def disposition(att: Dict[str, Any], download: bool = False) -> str:
    """UAT 24 Okt (P17.2) — foto/video bukti tampil di halaman (inline); unduhan hanya bila diminta eksplisit."""
    ct = str(att.get("content_type") or "")
    mode = "attachment" if download or not ct.startswith(("image/", "video/")) else "inline"
    return f'{mode}; filename="{att.get("filename") or "lampiran"}"'


def kepala_berkas(att: Dict[str, Any], download: bool = False) -> Dict[str, str]:
    """G9-A — kepala jawaban lampiran uang dan bukti: tidak disimpan peramban atau perantara mana pun."""
    return {"Content-Disposition": disposition(att, download), **storage.TANPA_SIMPAN}


async def isi_berkas(path: str):
    """G9-A — (isi, tipe) satu lampiran. Pesan galatnya tidak memuat letak atau nama berkas."""
    try:
        return await storage.get_object(path)
    except HTTPException:
        raise                         # penyimpanan foto sedang putus (503)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    except Exception as exc:  # noqa: BLE001
        logger.warning("lampiran gagal dibaca: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Lampiran belum bisa dibuka. Coba lagi sebentar lagi.") from exc


async def simpan_berkas(path: str, data: bytes, content_type: str) -> Dict[str, Any]:
    """G9-A — simpan satu lampiran; sebab kegagalan di server masuk log, bukan layar."""
    try:
        return await storage.put_object(path, data, content_type)
    except Exception as exc:  # noqa: BLE001
        logger.warning("lampiran gagal disimpan: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Lampiran belum tersimpan. Coba lagi sebentar lagi.") from exc


async def download(doc: Dict[str, Any], att_id: str, download: bool = False) -> Response:
    att = next((a for a in (doc.get("attachments") or []) if a.get("id") == att_id and not a.get("is_deleted")), None)
    if not att:
        raise LookupError("Lampiran tidak ditemukan")
    try:
        data, _ = await storage.get_object(att["path"])
    except FileNotFoundError as exc:
        raise LookupError("Berkas lampiran tidak ditemukan di penyimpanan.") from exc
    return Response(content=data, media_type=att.get("content_type", "application/octet-stream"),
                    headers=kepala_berkas(att, download))
