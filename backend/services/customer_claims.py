"""PLB-T8 (Tahap 2, T3 spec §5.6) — permintaan pegang toko lepas (`customer_claim_requests`).

Sales mengajukan diri memegang toko yang belum punya pemegang; Admin Sales memutus di mejanya. Satu permintaan `diajukan`
per toko (indeks unik sebagian `uq_claim_open`). Status: `diajukan` · `disetujui` · `ditolak` · `dibatalkan`.
Setuju = `customer_ownership.pindah_pengelola(kind="ambil", harap_sales_id="")` — pemeriksaan "toko masih lepas" ikut
atomik dengan pemindahannya, jadi sales tidak bisa mengambil toko yang sudah dipegang sales lain.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger(__name__)

COLL = "customer_claim_requests"
AKSI = ("setujui", "tolak")
_STATUS_AKHIR = {"setujui": "disetujui", "tolak": "ditolak"}


def _galat(status: int, kode: str, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan})


def _sudah_diputus(r: Optional[Dict[str, Any]]) -> HTTPException:
    nama = (r or {}).get("decided_by_name") or "pengguna lain"
    return _galat(409, "KASUS_SUDAH_DIPUTUS", f"Kasus ini sudah diputus oleh {nama}. Muat ulang daftar.")


def _alasan_sah(reason: str) -> str:
    from services.customer_ownership import ALASAN_MIN_HURUF, PESAN_ALASAN, jumlah_huruf
    reason = (reason or "").strip()
    if jumlah_huruf(reason) < ALASAN_MIN_HURUF:
        raise _galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    return reason


def _sudah_dipegang(c: Dict[str, Any]) -> HTTPException:
    return _galat(409, "TOKO_SUDAH_DIPEGANG",
                  f"Toko {c.get('name') or '-'} sudah dipegang {c.get('assigned_sales_name') or '-'}. "
                  "Permintaan pegang ditutup.")


async def permintaan_terbuka(customer_ids: Iterable[str]) -> Dict[str, Dict[str, str]]:
    """Permintaan `diajukan` untuk sekumpulan toko, SATU kueri → `{customer_id: {id, requested_by_id, requested_by_name}}`
    (dipakai pemilih toko untuk baris `lepas`)."""
    ids = [i for i in dict.fromkeys(customer_ids) if i]
    if not ids:
        return {}
    out: Dict[str, Dict[str, str]] = {}
    async for r in db[COLL].find({"customer_id": {"$in": ids}, "status": "diajukan"},
                                 {"_id": 0, "id": 1, "customer_id": 1, "requested_by_id": 1, "requested_by_name": 1}):
        out[r["customer_id"]] = {"id": r["id"], "requested_by_id": r["requested_by_id"],
                                 "requested_by_name": r.get("requested_by_name") or ""}
    return out


async def ajukan(customer_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ajukan diri memegang toko lepas. Lihat kepala modul; galat: 400 `ALASAN_WAJIB`/`SALES_BUKAN_DAFTAR`, 409
    `PELANGGAN_*`/`TOKO_SUDAH_DIPEGANG`/`PERMINTAAN_PEGANG_ADA`."""
    from services.customer_identity import assert_customer_usable
    from services.customer_ownership import periksa_daftar_sales
    from services.notification_service import create_addressed
    reason = _alasan_sah(reason)
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    await assert_customer_usable(c)
    if c.get("assigned_sales_id"):
        raise _sudah_dipegang(c)
    pt = c.get("entity_id") or ""
    await periksa_daftar_sales([actor["id"]], pt)
    doc = {"id": new_id("ccr"), "customer_id": customer_id, "customer_name": c.get("name") or "", "entity_id": pt,
           "requested_by_id": actor["id"], "requested_by_name": actor.get("name") or "", "reason": reason,
           "status": "diajukan", "decided_by_id": "", "decided_by_name": "", "decided_at": None, "decision_reason": "",
           "created_at": now_iso()}
    from indexes import is_duplicate_on
    ada = await db[COLL].find_one({"customer_id": customer_id, "status": "diajukan"}, {"_id": 0})
    for _ in range(2):   # sisip; bentrok lalu lawan keburu diputus -> sisip sekali lagi; notifikasi hanya bila tersimpan
        if ada:
            break
        try:
            await db[COLL].insert_one(dict(doc))
            break
        except DuplicateKeyError as exc:   # balapan: indeks unik sebagian `uq_claim_open` yang memutus
            if not is_duplicate_on(exc, "customer_id"):
                raise
            ada = await db[COLL].find_one({"customer_id": customer_id, "status": "diajukan"}, {"_id": 0})
    else:
        raise _galat(409, "PERMINTAAN_PEGANG_ADA",
                     "Toko ini sudah diajukan pegang oleh sales lain. Tunggu keputusan Admin Sales/manajer.")
    if ada:
        raise _galat(409, "PERMINTAAN_PEGANG_ADA",
                     f"Toko ini sudah diajukan pegang oleh {ada.get('requested_by_name') or 'sales lain'}. "
                     "Tunggu keputusan Admin Sales/manajer.")
    await create_addressed(
        permission=("sales_force", "assign"), entity_id=pt or None, notif_type="customer_claim_request",
        title=f"Permintaan pegang toko: {doc['customer_name']}",
        body=f"{doc['requested_by_name']} ingin memegang {doc['customer_name']}. Alasan: {reason}",
        link="sales-admin-desk", ref=f"claim-request:{doc['id']}")
    return doc


async def _beri_tahu_pengaju(r: Dict[str, Any], hasil: str, alasan: str) -> None:
    """Notifikasi ke pengaju — tidak pernah menggagalkan keputusan yang sudah tersimpan."""
    from services.notification_service import create_notification
    try:
        await create_notification(
            notif_type="customer_claim_decided", title=f"Permintaan pegang {r['customer_name']} {hasil}",
            body=f"Permintaan pegang {r['customer_name']} {hasil}: {alasan}", link="customers-crm",
            entity_id=r.get("entity_id") or None, recipient_role="", recipient_user=r["requested_by_id"],
            ref=f"claim-decided:{r['id']}", dedupe_scope="ever")
    except Exception:  # noqa: BLE001
        logger.exception("[PLB-T8] notifikasi keputusan permintaan pegang %s gagal", r.get("id"))


async def _kembalikan(req_id: str, dec_at: str) -> None:
    """Aksi gagal → permintaan kembali `diajukan` (CAS pada `decided_at` milik klaim ini)."""
    try:
        await db[COLL].update_one({"id": req_id, "decided_at": dec_at},
                                  {"$set": {"status": "diajukan", "decided_by_id": "", "decided_by_name": "",
                                            "decided_at": None, "decision_reason": ""}})
    except DuplicateKeyError as exc:   # sales lain sempat mengajukan baru selagi toko masih lepas
        from indexes import is_duplicate_on
        if not is_duplicate_on(exc, "customer_id"):
            raise
        await db[COLL].update_one({"id": req_id, "decided_at": dec_at},
                                  {"$set": {"status": "dibatalkan",
                                            "decision_reason": "Ada permintaan pegang baru untuk toko ini."}})


async def _batal_sudah_dipegang(r: Dict[str, Any], dec_at: str) -> HTTPException:
    """Toko sudah punya pemegang: permintaan `dibatalkan` dengan pesan `TOKO_SUDAH_DIPEGANG` sebagai alasannya."""
    c = await db.customers.find_one({"id": r["customer_id"]}, {"_id": 0, "name": 1, "assigned_sales_name": 1}) or {}
    galat = _sudah_dipegang({"name": c.get("name") or r["customer_name"],
                             "assigned_sales_name": c.get("assigned_sales_name")})
    await db[COLL].update_one({"id": r["id"], "decided_at": dec_at},
                              {"$set": {"status": "dibatalkan", "decision_reason": galat.detail["message"]}})
    return galat


#: Galat pintu/toko yang membuat permintaan TIDAK BERLAKU lagi (bukan galat sementara): permintaan ditutup, bukan
#: dikembalikan ke `diajukan` (review akhir M4 — tanpa putaran setujui → gagal → diajukan lagi).
_KODE_BASI = ("TOKO_SUDAH_DIPEGANG", "PELANGGAN_DIGABUNG", "PELANGGAN_NONAKTIF")


async def _batal_tidak_berlaku(r: Dict[str, Any], dec_at: str, galat: HTTPException) -> HTTPException:
    """Toko sudah digabung / nonaktif: permintaan `dibatalkan` dengan pesan galat toko sebagai alasannya."""
    pesan = galat.detail.get("message") if isinstance(galat.detail, dict) else str(galat.detail)
    await db[COLL].update_one({"id": r["id"], "decided_at": dec_at},
                              {"$set": {"status": "dibatalkan", "decision_reason": pesan}})
    return galat


async def putuskan(req_id: str, *, aksi: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Setujui / tolak permintaan `diajukan`: (1) alasan ≥ 5 huruf; (2) klaim dengan CAS `{id, status: diajukan}` (kalah →
    409 `KASUS_SUDAH_DIPUTUS`); (3) setuju → toko sudah berpemegang = permintaan `dibatalkan` + 409 `TOKO_SUDAH_DIPEGANG`,
    selain itu `pindah_pengelola(kind="ambil", harap_sales_id="")` (galat pintu → permintaan kembali `diajukan`);
    (4) notifikasi ke pengaju. Toko yang sudah digabung / nonaktif → permintaan `dibatalkan` + 409 `PELANGGAN_DIGABUNG` /
    `PELANGGAN_NONAKTIF` (review akhir M4: permintaan basi ditutup, tidak kembali `diajukan`)."""
    from services.customer_identity import assert_customer_usable
    from services.customer_ownership import KODE_BERSAING, pindah_pengelola
    if aksi not in AKSI:
        raise _galat(400, "AKSI_TIDAK_SAH", "Pilih salah satu: setujui atau tolak.")
    reason = _alasan_sah(reason)
    r = await db[COLL].find_one({"id": req_id}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Permintaan tidak ditemukan")
    if r["status"] != "diajukan":
        raise _sudah_diputus(r)
    dec_at = now_iso()
    klaim = await db[COLL].update_one(
        {"id": req_id, "status": "diajukan"},
        {"$set": {"status": _STATUS_AKHIR[aksi], "decided_by_id": actor["id"], "decided_by_name": actor.get("name") or "",
                  "decided_at": dec_at, "decision_reason": reason}})
    if not klaim.modified_count:
        raise _sudah_diputus(await db[COLL].find_one({"id": req_id}, {"_id": 0}))
    if aksi == "setujui":
        try:
            c = await db.customers.find_one({"id": r["customer_id"]}, {"_id": 0, "assigned_sales_id": 1, "status": 1,
                                                                       "merged_into": 1, "name": 1})
            if c and c.get("assigned_sales_id"):
                raise await _batal_sudah_dipegang(r, dec_at)
            if c:
                try:
                    await assert_customer_usable(c)
                except HTTPException as exc:
                    raise await _batal_tidak_berlaku(r, dec_at, exc)
            try:
                await pindah_pengelola(r["customer_id"], to_sales_id=r["requested_by_id"], reason=reason, kind="ambil",
                                       actor=actor, ref=req_id, harap_sales_id="")
            except HTTPException as exc:
                kode = (exc.detail or {}).get("code") if isinstance(exc.detail, dict) else ""
                if exc.status_code == 409 and kode == KODE_BERSAING:   # toko dapat pemegang di sela pemeriksaan
                    raise await _batal_sudah_dipegang(r, dec_at)
                if kode in _KODE_BASI:   # toko digabung / dinonaktifkan di sela pemeriksaan
                    raise await _batal_tidak_berlaku(r, dec_at, exc)
                raise
        except HTTPException as exc:
            kode = (exc.detail or {}).get("code") if isinstance(exc.detail, dict) else ""
            if kode not in _KODE_BASI:
                await _kembalikan(req_id, dec_at)
            raise
        except Exception:
            await _kembalikan(req_id, dec_at)
            raise
    hasil = await db[COLL].find_one({"id": req_id}, {"_id": 0})
    await _beri_tahu_pengaju(hasil, "disetujui" if aksi == "setujui" else "ditolak", reason)
    return hasil


async def batalkan_terbuka(customer_id: str, alasan: str) -> int:
    """Batalkan (`dibatalkan`, aktor Sistem) semua permintaan `diajukan` SATU toko. Dipakai gabung toko (review akhir I3)
    sebelum rujukan dipindah: sapuan `customer_id` tidak boleh membawa permintaan terbuka sumber ke target yang juga
    punya permintaan terbuka (`uq_claim_open`). Idempoten; mengembalikan jumlah permintaan yang dibatalkan."""
    res = await db[COLL].update_many({"customer_id": customer_id, "status": "diajukan"},
                                     {"$set": {"status": "dibatalkan", "decided_by_id": "system", "decided_by_name": "Sistem",
                                               "decided_at": now_iso(), "decision_reason": alasan}})
    return res.modified_count


async def batalkan(req_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pengaju menarik permintaannya (`diajukan` → `dibatalkan`). Orang lain → 403."""
    r = await db[COLL].find_one({"id": req_id}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Permintaan tidak ditemukan")
    if r["requested_by_id"] != actor["id"]:
        raise HTTPException(status_code=403, detail="Hanya pengaju yang boleh membatalkan permintaan ini")
    if r["status"] != "diajukan":
        raise _sudah_diputus(r)
    hasil = await db[COLL].update_one(
        {"id": req_id, "status": "diajukan"},
        {"$set": {"status": "dibatalkan", "decided_by_id": actor["id"], "decided_by_name": actor.get("name") or "",
                  "decided_at": now_iso(), "decision_reason": "Dibatalkan pengaju"}})
    if not hasil.modified_count:
        raise _sudah_diputus(await db[COLL].find_one({"id": req_id}, {"_id": 0}))
    return await db[COLL].find_one({"id": req_id}, {"_id": 0})
