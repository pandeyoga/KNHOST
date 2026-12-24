"""Pintu menulis status dokumen (G2-B): menulis dan mencatat kejadiannya sekaligus.

Pengganti langsung untuk `db.<koleksi>.update_one(...)` / `find_one_and_update(..., AFTER)` pada dokumen yang terdaftar di
`doc_status_registry`. Yang berubah hanya pintunya: saringan (CAS) dan isi tulisannya tetap ditentukan pemanggil.

    r = await pintu_status.tulis("sales_orders", {"id": oid, "status": "reserved"}, {"$set": {...}})   # r.modified_count
    doc = await pintu_status.ambil("wms_tasks", saring, ubah, aktor=nama)                                # dokumen sesudahnya
    r = await pintu_status.tulis_banyak("sales_orders", saring, ubah)                                    # satu kejadian per dokumen

Tulisan yang tidak memuat status diteruskan apa adanya, jadi pemanggil yang kadang mengganti status kadang tidak boleh selalu
lewat sini. Penjaga INV-STATUS-01 menolak penulis status baru di luar pintu ini.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from pymongo import ReturnDocument

import doc_status_registry as kamus
from db import db
from services.doc_events import catat_kejadian

_BANYAK = 5000


def _field(koleksi: str) -> str:
    if koleksi not in kamus.KOLEKSI:   # koleksi lain (mis. roll) punya pintunya sendiri
        raise ValueError(f"Koleksi {koleksi} tidak terdaftar di doc_status_registry")
    return kamus.JENIS[kamus.KOLEKSI[koleksi][0]]["field"]


def _status_baru(koleksi: str, ubah: Any) -> Optional[str]:
    """Status yang ditulis `ubah`; None = tulisan ini tidak menyentuh status."""
    f = _field(koleksi)
    isi = (ubah.get("$set") or {}) if isinstance(ubah, dict) else {}
    return str(isi[f] or "") if f in isi else None


def _sesudah(sebelum: Dict[str, Any], ubah: Dict[str, Any]) -> Dict[str, Any]:
    return {**sebelum, **{k: v for k, v in (ubah.get("$set") or {}).items() if "." not in k}}


async def _catat(koleksi: str, dok: Dict[str, Any], dari: Any, ke: Any, aktor: Any, catatan: str) -> None:
    jenis = kamus.jenis_dari(koleksi, dok)
    if jenis:
        await catat_kejadian(jenis, dok, "status", dari, ke, aktor, catatan=catatan)


async def tulis(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None, catatan: str = "",
                **opsi: Any) -> Any:
    """`update_one` + kejadian. Status lama diambil pada tulisan yang sama (bukan dibaca terpisah), jadi tidak bisa basi;
    kecuali tulisan ber-`array_filters` (baris di dalam dokumen), yang status lamanya dibaca tepat sebelumnya.
    Hasil: `.matched_count` / `.modified_count` seperti `update_one`."""
    ke = _status_baru(koleksi, ubah)
    if ke is None or opsi.get("upsert"):
        return await db[koleksi].update_one(saring, ubah, **opsi)
    kolom = {"_id": 0, **{k: 1 for k in kamus.kolom_koleksi(koleksi)}}
    if opsi.get("array_filters"):
        lama = await db[koleksi].find_one(saring, kolom)
        r = await db[koleksi].update_one(saring, ubah, **opsi)
        if lama and r.modified_count:
            await _catat(koleksi, _sesudah(lama, ubah), lama.get(_field(koleksi)), ke, aktor, catatan)
        return r
    lama = await db[koleksi].find_one_and_update(saring, ubah, projection=kolom, return_document=ReturnDocument.BEFORE,
                                                 **opsi)
    if lama is None:
        return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)
    await _catat(koleksi, _sesudah(lama, ubah), lama.get(_field(koleksi)), ke, aktor, catatan)
    return SimpleNamespace(matched_count=1, modified_count=1, upserted_id=None)


async def ambil(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None, catatan: str = "",
                dari: Optional[str] = None, **opsi: Any) -> Optional[Dict[str, Any]]:
    """`find_one_and_update` yang mengembalikan dokumen SESUDAH tulis + kejadian. `dari` = status lama bila pemanggil sudah
    tahu; tanpa itu diambil dari saringan, dan bila saringannya mengizinkan beberapa status dibaca dulu sebentar."""
    f, ke = _field(koleksi), _status_baru(koleksi, ubah)
    if ke is not None and dari is None:
        s = saring.get(f)
        dari = s if isinstance(s, str) else str((await db[koleksi].find_one(saring, {"_id": 0, f: 1}) or {}).get(f) or "")
    dok = await db[koleksi].find_one_and_update(saring, ubah, return_document=ReturnDocument.AFTER,
                                                **{"projection": {"_id": 0}, **opsi})
    if dok and ke is not None:
        await _catat(koleksi, dok, dari, ke, aktor, catatan)
    return dok


async def tulis_banyak(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None,
                       catatan: str = "", **opsi: Any) -> Any:
    """`update_many` + satu kejadian per dokumen. Hanya dokumen yang terbaca di awal yang dicatat (saringannya sama)."""
    ke = _status_baru(koleksi, ubah)
    lama: List[Dict[str, Any]] = [] if ke is None else await db[koleksi].find(
        saring, {"_id": 0, **{k: 1 for k in kamus.kolom_koleksi(koleksi)}}).to_list(_BANYAK)
    r = await db[koleksi].update_many(saring, ubah, **opsi)
    if r.modified_count:
        for d in lama:
            await _catat(koleksi, _sesudah(d, ubah), d.get(_field(koleksi)), ke, aktor, catatan)
    return r
