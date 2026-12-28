"""Klaim atomik dokumen induk untuk endpoint tulis multi-koleksi (T-01 Opsi B — saga).

Keputusan 2026-09 (§7 LAPORAN_PERBAIKAN_2026-09): TANPA replica set / transaksi Mongo.
Pola: (1) semua validasi 400 selesai → (2) `claim()` = satu `find_one_and_update`
berprasyarat status + belum ada `saga_lock` → hanya SATU pemanggil lolos, sisanya 409;
(3) tulis koleksi turunan; (4) tulisan status akhir memakai `finish_set()` yang ikut
mencabut kunci. Proses yang mati di tengah meninggalkan `saga_lock` — TERLIHAT lewat
`GET /api/saga-locks` dan bisa dilepas admin — bukan menulis dua kali diam-diam.

G7-T — kunci yang MENYIMPAN NIAT (`claim(..., niat={…})`) bisa dilanjutkan: isi permintaan ada di `saga_lock.niat`,
langkah yang sudah jalan di `saga_lock.langkah` (`catat`), dan pelanjutnya di `services/niat.PELANJUT_KUNCI`. Pelanjut
memakai `ambil_alih` (hanya kunci basi atau gagal, tepat satu pemenang) lalu menjalankan langkah yang sama lagi.
Selama prosesnya hidup kuncinya didetakkan, dan proses yang kehilangan kuncinya berhenti menulis (`services/pegangan`).
Tidak ada fungsi di sini yang menyentuh kunci milik proses lain.
Penjaga: INV-ATOMIC-01 (`scripts/guardrails/verify_atomic_claim.py`).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso, safe_doc
from db import db
from services import pegangan, saldo_tertinggal

logger = logging.getLogger(__name__)
LOCK = "saga_lock"
#: Jeda (detik) `claim_tunggu`: cukup untuk satu simpanan biasa selesai, tidak menahan pengguna lama.
JEDA_TUNGGU: Tuple[float, ...] = (0.15, 0.3, 0.6, 1.0)
#: G7-T3 — kunci terhenti yang sedang diteruskan di alur ini: (koleksi, id, aksi, token).
_DITERUSKAN: ContextVar[Optional[Tuple[str, str, str, str]]] = ContextVar("kunci_diteruskan", default=None)


@contextmanager
def meneruskan(collection: str, doc: Dict[str, Any], action: str) -> Iterator[None]:
    """G7-T3 — di dalamnya, `claim` atas dokumen dan aksi ini memakai kunci yang sudah diambil alih, sehingga pintu aslinya
    bisa dijalankan lagi dari awal tanpa pernah melepas dokumennya ke orang lain (`niat.teruskan`)."""
    t = _DITERUSKAN.set((collection, doc["id"], action, doc[LOCK]["token"]))
    try:
        yield
    finally:
        _DITERUSKAN.reset(t)


async def _kunci_terusan(collection: str, doc_id: str, action: str, precondition: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    warisan = _DITERUSKAN.get()
    if not warisan or warisan[:3] != (collection, doc_id, action):
        return None
    doc = await db[collection].find_one({"id": doc_id, f"{LOCK}.token": warisan[3], **(precondition or {})}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=409, detail="Dokumen ini sudah berpindah sejak prosesnya terhenti. Periksa "
                                                    "keadaannya, lalu lepas kuncinya di Pengaturan › Kunci Saga.")
    return doc


def kunci_baru(action: str, actor: str = "", niat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isi `saga_lock` untuk dipasang di tulisan perubahan status itu sendiri (status dan kuncinya lahir bersamaan).
    Sesudah tulisannya berhasil, daftarkan dengan `pegangan.pegang_kunci`."""
    return {"action": action, "by": actor, "started_at": now_iso(), "token": new_id("lk"),
            **({"niat": niat} if niat is not None else {})}


async def claim(collection: str, doc_id: str, action: str, *, precondition: Optional[Dict[str, Any]] = None,
                actor: str = "", detail: str = "", niat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Klaim atomik: dokumen harus memenuhi `precondition` DAN belum terkunci. Kalah → 409."""
    if terusan := await _kunci_terusan(collection, doc_id, action, precondition):
        return terusan
    kunci = kunci_baru(action, actor, niat)
    doc = await db[collection].find_one_and_update(
        {"id": doc_id, LOCK: {"$exists": False}, **(precondition or {})}, {"$set": {LOCK: kunci}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if doc:
        pegangan.pegang_kunci(collection, doc)
        await _sesudah_saldo_awal(collection, doc)
        return doc
    await tolak_kalah(collection, doc_id, detail=detail)
    raise AssertionError("tidak tercapai")


async def _sesudah_saldo_awal(collection: str, doc: Dict[str, Any]) -> None:
    """G7-T3 — stok PT ini tidak berubah selagi saldo awal persediaannya dihitung (`services/persediaan_berjalan.py`)."""
    from services.persediaan_berjalan import tunggu_saldo_awal
    try:
        await tunggu_saldo_awal(collection, doc)
    except BaseException:
        await release(collection, doc["id"], doc[LOCK]["token"])
        raise


async def tolak_kalah(collection: str, doc_id: str, *, detail: str = "", field: str = "status") -> None:
    """409 untuk yang KALAH: dokumennya sedang dipegang proses lain, atau sudah berpindah sejak diperiksa. Dipakai `claim`
    dan keputusan bersyarat (`pintu_status.tulis/ambil(..., hanya_dari=...)`), jadi kalimat dan kodenya satu."""
    cur = await db[collection].find_one({"id": doc_id}, {"_id": 0, field: 1, LOCK: 1}) or {}
    lock = cur.get(LOCK)
    if lock:
        # Uji adversarial pelatihan 18 Nov — yang KALAH balapan (dua pengguna membayar tagihan yang sama) dulu membaca kode
        # aksi mentah + jam UTC mentah ("Aksi 'ap_pay_vendor_bill' … mulai 2026-11-17T19:05:45.335365+00:00 …"). Kini:
        # siapa yang sedang memproses, jam WIB, dan langkahnya. `code` dan `lock` tetap untuk layar Kunci Saga.
        oleh = f" oleh {lock['by']}" if lock.get("by") else ""
        if lock.get("failed_at"):
            raise HTTPException(status_code=409, detail={
                "code": "SAGA_IN_PROGRESS",
                "message": (f"Dokumen ini tertahan: proses{oleh} sejak {_jam_wib(lock.get('sejak') or lock.get('started_at'))} gagal"
                            f"{': ' + str(lock['error']).rstrip('. ') if lock.get('error') else ''}. Lanjutkan atau lepas dulu di Pengaturan › Kunci Saga."),
                "lock": {k: v for k, v in lock.items() if k not in ("niat", "langkah")}})
        raise HTTPException(status_code=409, detail={
            "code": "SAGA_IN_PROGRESS",
            "message": (f"Dokumen ini sedang diproses{oleh} sejak {_jam_wib(lock.get('sejak') or lock.get('started_at'))}. Tunggu sebentar "
                        "lalu muat ulang untuk melihat hasilnya. Bila beberapa menit kemudian masih tertahan, minta "
                        "admin melepas kuncinya di Pengaturan › Kunci Saga."),
            "lock": {k: v for k, v in lock.items() if k not in ("niat", "langkah")}})
    raise HTTPException(status_code=409, detail=detail or {
        "code": "STATE_CHANGED",
        "message": "Dokumen ini sudah diubah lebih dulu (mungkin oleh pengguna lain) sehingga aksi ini tidak dijalankan. "
                   "Muat ulang layar lalu periksa keadaannya.",
        "current_status": cur.get(field)})


async def claim_terbaca(collection: str, dibaca: Dict[str, Any], action: str, *, precondition: Optional[Dict[str, Any]] = None,
                        actor: str = "", detail: str = "", sebutan: str = "Pesanan ini",
                        niat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`claim` untuk jalur yang menghitung dari `dibaca` (bacaan SEBELUM kunci) lalu menulis hasilnya. Isi dokumen yang
    sudah berbeda dari `dibaca` → kunci dilepas dan 409: hitungan dari isi lama akan menimpa perubahan orang lain
    (G1-D; dulu dua Ubah Pesanan bersamaan menghilangkan yang pertama, padahal rollnya sudah dicadangkan)."""
    doc = await claim(collection, dibaca["id"], action, precondition=precondition, actor=actor, detail=detail, niat=niat)
    if _isi(doc) == _isi(dibaca):
        return doc
    await release(collection, dibaca["id"], doc[LOCK]["token"])
    raise HTTPException(status_code=409, detail={
        "code": "STATE_CHANGED", "message": f"{sebutan} baru saja diubah orang lain. Muat ulang lalu coba lagi.",
        "current_status": doc.get("status")})


def _isi(doc: Dict[str, Any]) -> Dict[str, Any]:
    # `backorder_fill_retry` = catatan antrean pengisian otomatis (`backorder_service`), bukan isi pesanan.
    return {k: v for k, v in (safe_doc(doc) or {}).items() if k not in (LOCK, "updated_at", "backorder_fill_retry")}


async def claim_tunggu(collection: str, doc_id: str, action: str, **kw: Any) -> Dict[str, Any]:
    """`claim` yang mencoba lagi sebentar bila dokumen sedang dikunci orang lain (pekerjaan otomatis: tidak ada orang yang
    bisa diminta mengulang). Sebab lain (status berubah, dokumen hilang) langsung 409."""
    for jeda in (*JEDA_TUNGGU, None):
        try:
            return await claim(collection, doc_id, action, **kw)
        except HTTPException as exc:
            if jeda is None or not (sedang_dikunci(exc) or await _baru_terlepas(collection, doc_id, kw.get("precondition"))):
                raise
            await _jeda(jeda)
    raise AssertionError("tidak tercapai")


async def _baru_terlepas(collection: str, doc_id: str, precondition: Optional[Dict[str, Any]]) -> bool:
    """`claim` gagal padahal dokumennya memenuhi syarat: kuncinya lepas di antara percobaan mengunci dan bacaan sebabnya.
    Tidak ada yang berubah, jadi boleh dicoba lagi."""
    return await db[collection].find_one({"id": doc_id, **(precondition or {})}, {"_id": 1}) is not None


def sedang_dikunci(exc: BaseException) -> bool:
    detail = getattr(exc, "detail", None)
    return isinstance(detail, dict) and detail.get("code") == "SAGA_IN_PROGRESS"


def sedang_dipakai(exc: BaseException) -> bool:
    """Terkunci oleh proses yang masih berjalan, jadi menunggu ada gunanya. Kunci yang prosesnya GAGAL (`failed_at`) menunggu orang: yang
    terbentur padanya juga (`niat.belum_jadi`). `sedang_dikunci` = salah satunya; dipakai yang hanya perlu tahu "bukan ditolak aturan"."""
    return sedang_dikunci(exc) and not (exc.detail.get("lock") or {}).get("failed_at")   # type: ignore[attr-defined]


async def _jeda(detik: float) -> None:
    await asyncio.sleep(detik)


def _jam_wib(iso: Any) -> str:
    """'2026-11-17T19:05:45+00:00' → '02.05 WIB, 18/11' (jam buku WIB); bentuk lain apa adanya."""
    from datetime import datetime, timedelta, timezone
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        w = dt.astimezone(timezone(timedelta(hours=7)))
        return f"{w:%H.%M} WIB, {w:%d/%m}"
    except (TypeError, ValueError):
        return str(iso or "tadi")


def finish_set(set_fields: Dict[str, Any]) -> Dict[str, Any]:
    """Update-doc untuk tulisan akhir: `$set` field status + cabut `saga_lock` sekaligus."""
    return {"$set": set_fields, "$unset": {LOCK: ""}}


def _token(collection: str, doc_id: str, token: str) -> str:
    """Token pemanggil: yang diberikan, atau yang sedang dipegang proses ini. "" = pemanggil tidak memegang apa pun."""
    return token or pegangan.token(collection, doc_id)


def milik(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Syarat tulis "kuncinya masih milik proses ini" untuk dokumen hasil `claim`/`ambil_alih` (kosong bila tak terkunci)."""
    token = (doc.get(LOCK) or {}).get("token")
    return {f"{LOCK}.token": token} if token else {}


async def release(collection: str, doc_id: str, token: str = "") -> None:
    """Lepas kunci MILIK pemanggil (CX-13); kunci orang lain, atau yang sudah dilepas, dibiarkan. G5-B — barang yang tiba
    selagi pesanannya terkunci dibagikan begitu kuncinya lepas."""
    token = _token(collection, doc_id, token)
    if token:
        await _sesudah_lepas(collection, await _akhiri(collection, doc_id, token))


async def lepas_terhenti(collection: str, doc_id: str, token: str) -> None:
    """Penyapu (`niat.LEPAS_OTOMATIS`): lepas kunci ini hanya bila masih terhenti saat ditulis. Proses beku yang bangun selagi
    penyapu mengerjakan butir lain sudah memperpanjangnya, jadi dibiarkan."""
    from services.niat import batas_basi
    if token:
        await _sesudah_lepas(collection, await db[collection].find_one_and_update(
            {"id": doc_id, f"{LOCK}.token": token, f"{LOCK}.started_at": {"$lt": batas_basi()}, f"{LOCK}.failed_at": None},
            {"$unset": {LOCK: ""}}, _DILEPAS))


#: Yang dibaca dari dokumen yang kuncinya baru dilepas (`_sesudah_lepas`).
_DILEPAS = {"_id": 0, "id": 1, "backorder_fill_retry": 1}


async def _sesudah_lepas(collection: str, doc: Optional[Dict[str, Any]]) -> None:
    if collection == "sales_orders" and (doc or {}).get("backorder_fill_retry"):
        from services.backorder_service import isi_yang_dilepas
        from services.kunci_pesanan import dipegang
        if not dipegang(doc["id"]):   # kunci bersama pesanannya yang meneruskan saat lepas
            await isi_yang_dilepas([doc["id"]])


async def _akhiri(collection: str, doc_id: str, token: str, galat: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Kunci bertoken itu dilepas, atau ditandai gagal bila `galat` diisi. Hanya menyentuh `saga_lock`. → dokumennya, atau
    None bila kuncinya sudah bukan milik pemanggil."""
    ubah = {"$unset": {LOCK: ""}} if galat is None else {
        "$set": {f"{LOCK}.failed_at": now_iso(), f"{LOCK}.error": galat[:500]}}
    with pegangan.di_luar_pagar():
        doc = await db[collection].find_one_and_update({"id": doc_id, f"{LOCK}.token": token}, ubah, _DILEPAS)
    pegangan.selesai(collection, doc_id, bool(doc))
    return doc


def terhenti(lock: Optional[Dict[str, Any]]) -> bool:
    """Kunci yang prosesnya sudah tidak berjalan: tercatat gagal, atau lebih tua dari `niat.BASI_MENIT`."""
    from services.niat import batas_basi
    return bool(lock) and bool(lock.get("failed_at") or str(lock.get("started_at") or "") < batas_basi())


async def ambil_alih(collection: str, doc_id: str, action: str, *, paksa: bool = False, **milik: Any) -> Optional[Dict[str, Any]]:
    """Ambil alih kunci TERHENTI ber-aksi sama yang menyimpan niat; tepat satu pemenang. → dokumen (niat dan langkah di
    `saga_lock` utuh) atau None. `sejak` = saat permintaan pertama; dipakai mencari efeknya. `milik` = isi niat yang harus sama (mis. `grn_id`).
    `paksa` = umurnya tidak dilihat: pemanggil sudah memenangkan kunci dokumen induknya, jadi prosesnya pasti sudah mati."""
    cur = (await db[collection].find_one({"id": doc_id}, {"_id": 0, LOCK: 1}) or {}).get(LOCK) or {}
    if cur.get("action") != action or "niat" not in cur or not (paksa or terhenti(cur)):
        return None
    if any(cur["niat"].get(k) != v for k, v in milik.items()):
        return None
    doc = await db[collection].find_one_and_update(
        {"id": doc_id, f"{LOCK}.token": cur.get("token"), f"{LOCK}.started_at": cur.get("started_at"),
         f"{LOCK}.failed_at": cur.get("failed_at")},
        {"$set": {f"{LOCK}.token": new_id("lk"), f"{LOCK}.started_at": now_iso(),
                  f"{LOCK}.sejak": cur.get("sejak") or cur.get("started_at")},
         "$unset": {f"{LOCK}.failed_at": "", f"{LOCK}.error": ""}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if doc:
        pegangan.pegang_kunci(collection, doc)
        await saldo_tertinggal.cocokkan(doc[LOCK]["sejak"])
    return doc


async def _tulis_kunci(collection: str, doc: Dict[str, Any], isi: Dict[str, Any]) -> None:
    """Tulis ke dalam `saga_lock` milik `doc`; 409 bila kuncinya sudah berpindah (tidak pernah melahirkan kunci baru)."""
    res = await db[collection].update_one({"id": doc["id"], f"{LOCK}.token": doc[LOCK].get("token")},
                                          {"$set": {f"{LOCK}.{k}": v for k, v in isi.items()}})
    if not res.matched_count:
        raise pegangan.terputus()


async def menunggu_lagi(collection: str, doc: Dict[str, Any], sebab: str) -> None:
    """Kelanjutan yang terbentur dokumen yang sedang dipakai belum bergerak: waktunya kembali ke permintaan pertamanya, jadi batas penyapu
    (`niat.OTOMATIS_HARI`) tidak mundur sendiri. Sebabnya terbaca di Kunci Saga."""
    pegangan.lepas(collection, doc["id"])
    with pegangan.di_luar_pagar():
        await db[collection].update_one({"id": doc["id"], f"{LOCK}.token": doc[LOCK].get("token")},
                                        {"$set": {f"{LOCK}.started_at": doc[LOCK].get("sejak") or doc[LOCK].get("started_at"), f"{LOCK}.error": sebab[:300]}})


async def catat(collection: str, doc: Dict[str, Any], **langkah: Any) -> None:
    """Catat langkah yang sudah jalan pada kunci `doc` (dan di `doc` sendiri); terlihat di Kunci Saga dan dibaca pelanjut."""
    doc[LOCK].setdefault("langkah", {}).update(langkah)
    await _tulis_kunci(collection, doc, {f"langkah.{k}": v for k, v in langkah.items()})


async def catat_operasi(collection: str, doc: Dict[str, Any], operasi: Dict[str, Any]) -> None:
    """Ringkasan yang akan dilahirkan proses ini (nomor surat jalan, roll), untuk diperiksa orang di Kunci Saga."""
    await _tulis_kunci(collection, doc, {"operation": operasi})


async def rencanakan(collection: str, doc: Dict[str, Any], rencana: Dict[str, Any]) -> None:
    """G7-T3 — simpan rencana lengkap di kunci `doc` SEBELUM perubahan pertama (`niat.teruskan_rencana` meneruskannya). Kuncinya
    sudah bukan milik pemanggil → 409, belum ada yang berubah."""
    res = await db[collection].update_one({"id": doc["id"], f"{LOCK}.token": doc[LOCK]["token"]}, {"$set": {f"{LOCK}.langkah.rencana": rencana}})
    if not res.matched_count:
        await tolak_kalah(collection, doc["id"])
    doc[LOCK].setdefault("langkah", {})["rencana"] = rencana


async def mark_failed(collection: str, doc_id: str, error: str, token: str = "") -> None:
    """Saga gagal SESUDAH klaim: kunci dibiarkan (agar tidak ditulis dua kali) + alasan tercatat. Hanya kunci pemanggil."""
    token = _token(collection, doc_id, token)
    if token:
        await _akhiri(collection, doc_id, token, str(error))
    else:
        logger.warning("[saga] %s %s gagal tanpa kunci yang dipegang: %s", collection, doc_id, str(error)[:200])
