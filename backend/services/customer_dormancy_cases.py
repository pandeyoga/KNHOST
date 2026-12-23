"""PLB-T5/T6 — kasus toko tanpa belanja (`customer_dormancy_cases`), satu kasus `terbuka` per toko (indeks unik sebagian
`uq_dormancy_open`). Dibuka tugas harian (`customer_dormancy_job`), diputus manajer (`putuskan`, T6).

Status: `terbuka` · `dipertahankan` · `dipindah` · `dilepas` · `batal`. `decision` = `{aksi, by_id, by_name, at, reason,
to_sales_id, to_entity_id}`; aktor otomatis = `SISTEM`. Hitungan "tanpa belanja" hanya dari `customer_dormancy`.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Optional

from fastapi import HTTPException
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


async def alasan_basi(k: Dict[str, Any], c: Optional[Dict[str, Any]], akt: Dict[str, str], hari_ini: str,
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
        alasan = await alasan_basi(k, toko.get(k["customer_id"]), akt.get(k["customer_id"]) or {}, hari_ini, batas)
        if not alasan:
            continue
        hasil = await db[COLL].update_one({"id": k["id"], "status": "terbuka"},
                                          {"$set": {"status": "batal", "closed_at": now_iso(),
                                                    "decision": keputusan("batal", alasan)}})
        ditutup += hasil.modified_count
    return ditutup


async def tutup_kasus_toko(customer_id: str, alasan: str) -> int:
    """Tutup (`batal`, aktor Sistem) semua kasus `terbuka` SATU toko. Dipakai gabung toko (review akhir I3) sebelum
    rujukan dipindah: sapuan `customer_id` tidak boleh membawa kasus terbuka sumber ke target yang juga punya kasus
    terbuka (`uq_dormancy_open`). Idempoten; mengembalikan jumlah kasus yang ditutup."""
    res = await db[COLL].update_many({"customer_id": customer_id, "status": "terbuka"},
                                     {"$set": {"status": "batal", "closed_at": now_iso(),
                                               "decision": keputusan("batal", alasan)}})
    return res.modified_count


# ═══ PLB-T6 — keputusan manajer ═══════════════════════════════════════════════════════════════════════════════════════
AKSI_KEPUTUSAN = ("pertahankan", "pindah_sales", "pindah_pt", "lepas")
_STATUS_AKHIR = {"pertahankan": "dipertahankan", "pindah_sales": "dipindah", "pindah_pt": "dipindah", "lepas": "dilepas"}


def _galat(status: int, kode: str, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan})


def _kasus_diputus(k: Optional[Dict[str, Any]]) -> HTTPException:
    nama = ((k or {}).get("decision") or {}).get("by_name") or "pengguna lain"
    return _galat(409, "KASUS_SUDAH_DIPUTUS", f"Kasus ini sudah diputus oleh {nama}. Muat ulang daftar.")


def tanggal_tunda(hari_ini: str, batas: int) -> str:
    """`keep_until` = hari ini + batas hari kalender (`YYYY-MM-DD`)."""
    return (date.fromisoformat(hari_ini[:10]) + timedelta(days=int(batas))).isoformat()


async def _tutup_basi(k: Dict[str, Any], alasan: str, dec_at: str = "") -> HTTPException:
    """Kasus basi → `batal` + 409 `KASUS_TIDAK_BERLAKU`. `dec_at` kosong = kasus masih `terbuka` (CAS status); diisi =
    kasus yang sudah diklaim keputusan ini (CAS `decision.at`, review akhir M3: pintu menjawab `GANTI_BERSAING`)."""
    saring = {"id": k["id"], "decision.at": dec_at} if dec_at else {"id": k["id"], "status": "terbuka"}
    await db[COLL].update_one(saring, {"$set": {"status": "batal", "closed_at": now_iso(),
                                                "decision": keputusan("batal", alasan)}})
    return _galat(409, "KASUS_TIDAK_BERLAKU",
                  "Toko ini sudah belanja lagi atau pemegangnya sudah berubah, jadi kasus ditutup.")


async def _kembalikan(k: Dict[str, Any], dec: Dict[str, Any]) -> None:
    """Langkah 6 — aksi gagal: kasus kembali `terbuka` (CAS pada `decision.at`). Bila sementara itu toko sudah punya
    kasus terbuka lain (tugas harian), kasus ini ditutup `batal` saja."""
    from indexes import is_duplicate_on
    try:
        await db[COLL].update_one({"id": k["id"], "decision.at": dec["at"]},
                                  {"$set": {"status": "terbuka", "decision": None, "closed_at": None}})
    except DuplicateKeyError as exc:
        if not is_duplicate_on(exc, "customer_id"):
            raise
        await db[COLL].update_one({"id": k["id"], "decision.at": dec["at"]},
                                  {"$set": {"status": "batal", "decision": keputusan("batal", "Digantikan kasus baru")}})


async def _pertahankan(k: Dict[str, Any], c: Dict[str, Any], dec: Dict[str, Any], hari_ini: str, batas: int,
                       actor: Dict[str, Any]) -> None:
    from dependencies import audit
    from services.notification_service import create_notification
    sampai = tanggal_tunda(hari_ini, batas)
    # `keep_until` ditulis TERAKHIR: audit/notifikasi yang gagal tidak meninggalkan penundaan setengah jadi, sehingga
    # kasus yang dikembalikan ke `terbuka` bisa diputus ulang (bukan 409 "belanja lagi" palsu).
    await audit(actor.get("name", ""), "customer_dipertahankan", "customer", k["customer_id"],
                {"keep_until": sampai, "case_id": k["id"], "batas": batas}, reason=dec["reason"],
                before={"keep_until": c.get("keep_until") or ""})
    if k.get("owner_sales_id"):
        await create_notification(
            notif_type="customer_dormancy_kept", title=f"Toko dipertahankan: {k['customer_name']}",
            body=f"Toko {k['customer_name']} dipertahankan sampai {sampai}.", link="customers-crm",
            entity_id=k["entity_id"], recipient_role="", recipient_user=k["owner_sales_id"],
            ref=f"dormancy-kept:{k['id']}", dedupe_scope="ever")
    await db.customers.update_one({"id": k["customer_id"]}, {"$set": {"keep_until": sampai, "updated_at": now_iso()}})


async def putuskan(case_id: str, *, aksi: str, reason: str, to_sales_id: str = "", to_entity_id: str = "",
                   actor: Dict[str, Any], hari_ini: Optional[str] = None) -> Dict[str, Any]:
    """Putuskan kasus `terbuka` (PLB-T6, spec §6.5): `pertahankan` | `pindah_sales` | `pindah_pt` | `lepas`.

    Urutan: (1) alasan ≥ 5 huruf; (2) kasus harus `terbuka`; (3) periksa ulang toko (basi → kasus `batal`, 409
    `KASUS_TIDAK_BERLAKU`); (4) klaim kasus dengan CAS `{id, status: terbuka}`; (5) kerjakan aksinya — perubahan
    pemegang/PT hanya lewat pintu `customer_ownership.pindah_pengelola` dengan `harap_sales_id` = pemegang saat kasus
    dibuka, sehingga pemeriksaan ulang atomik dengan pemindahannya; (6) aksi gagal → kasus kembali `terbuka`, kecuali
    pintu menjawab `GANTI_BERSAING` (pemegang berganti di sela langkah 3 dan 5): kasus ditutup `batal` "Pemegang berubah"
    + 409 `KASUS_TIDAK_BERLAKU` (review akhir M3)."""
    from services import customer_dormancy as dorm
    from services.customer_activity import aktivitas_toko
    from services.customer_ownership import ALASAN_MIN_HURUF, KODE_BERSAING, PESAN_ALASAN, jumlah_huruf, pindah_pengelola
    if aksi not in AKSI_KEPUTUSAN:
        raise _galat(400, "AKSI_TIDAK_SAH", "Pilih salah satu: pertahankan, pindah sales, pindah PT, atau lepas.")
    reason = (reason or "").strip()
    if jumlah_huruf(reason) < ALASAN_MIN_HURUF:
        raise _galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    k = await db[COLL].find_one({"id": case_id}, {"_id": 0})
    if not k:
        raise HTTPException(status_code=404, detail="Kasus tidak ditemukan")
    if k["status"] != "terbuka":
        raise _kasus_diputus(k)
    to_sales_id, to_entity_id = (to_sales_id or "").strip(), (to_entity_id or "").strip()
    if aksi == "pindah_pt" and (not to_entity_id or to_entity_id == k["entity_id"]):
        raise _galat(400, "PT_TUJUAN_WAJIB", "Pilih PT tujuan yang berbeda dari PT asal.")
    if aksi == "pindah_sales" and (not to_sales_id or to_sales_id == k["owner_sales_id"]):
        raise _galat(400, "SALES_TUJUAN_WAJIB", "Pilih sales tujuan yang berbeda dari pemegang sekarang.")
    if aksi == "pindah_sales":
        to_entity_id = ""
    elif aksi == "lepas":
        to_sales_id = to_entity_id = ""
    hari = dorm.hari_ini_atau(hari_ini)
    batas = await dorm.batas_hari(k["entity_id"], hari)
    c = await db.customers.find_one({"id": k["customer_id"]}, {**dorm._PROYEKSI, "status": 1})
    akt = (await aktivitas_toko([k["customer_id"]])).get(k["customer_id"]) or {}
    basi = await alasan_basi(k, c, akt, hari, batas)
    if basi:
        raise await _tutup_basi(k, basi)
    dec = keputusan(aksi, reason, aktor=actor, to_sales_id=to_sales_id, to_entity_id=to_entity_id)
    klaim = await db[COLL].update_one({"id": case_id, "status": "terbuka"},
                                      {"$set": {"status": _STATUS_AKHIR[aksi], "closed_at": dec["at"], "decision": dec}})
    if not klaim.modified_count:
        raise _kasus_diputus(await db[COLL].find_one({"id": case_id}, {"_id": 0}))
    try:
        if aksi == "pertahankan":
            await _pertahankan(k, c, dec, hari, batas, actor)
        else:
            await pindah_pengelola(k["customer_id"], to_sales_id=to_sales_id, to_entity_id=to_entity_id,
                                   reason=reason, kind=aksi, actor=actor, ref=case_id,
                                   harap_sales_id=k["owner_sales_id"])
    except HTTPException as exc:
        kode = exc.detail.get("code") if isinstance(exc.detail, dict) else ""
        if exc.status_code == 409 and kode == KODE_BERSAING:   # pemegang berganti di sela pemeriksaan → kasus basi
            raise await _tutup_basi(k, "Pemegang berubah", dec["at"]) from exc
        await _kembalikan(k, dec)
        raise
    except Exception:
        await _kembalikan(k, dec)
        raise
    return await db[COLL].find_one({"id": case_id}, {"_id": 0})
