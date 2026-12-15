"""PLB-T9 (Tahap 2, T4 spec §6.7) — verifikasi toko: foto depan toko + lokasi, diputus orang lain (Admin Sales).

`customers.verification` = `{status, photo{id "cvp_…", path, content_type, size}, lat, lng, accuracy_m, captured_at,
captured_by_id, captured_by_name, submitted_at, decided_by_id, decided_by_name, decided_at, note}`; status `belum` (tanpa
field) · `menunggu` · `terverifikasi` · `ditolak`. `captured_at` = waktu ambil foto menurut HP (teks apa adanya);
`submitted_at` = waktu server.

Pengunci pesanan opsional `pelanggan.verifikasi_sebelum_order` (bertanggal): mengunci hanya bila menyala PADA saat toko
didaftarkan DAN hari ini (`wajib_terverifikasi`), jadi mengaktifkannya tidak mengunci toko lama dan mematikannya melepas
semuanya; pesanan lanjutan dan walk-in tidak pernah terkunci (lihat `customer_order_guard`).
"""
from __future__ import annotations

import logging
import math
from typing import Any, Dict, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services.customer_identity import status_verifikasi

logger = logging.getLogger(__name__)

HASIL = ("terverifikasi", "ditolak")
AKSI_KONTROL = "customer_verify"
FOLDER_FOTO = "customer-verification"
PESAN_FOTO = "Ambil foto depan toko dan izinkan lokasi HP dulu."


def _galat(status: int, kode: str, pesan: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan})


async def wajib_foto_lokasi(entity_id: str) -> bool:
    """`pelanggan.wajib_foto_lokasi` PT `entity_id` (tidak bertanggal; bawaan mati)."""
    from services.nilai_pengaturan import nilai
    return bool(await nilai("pelanggan.wajib_foto_lokasi", entity_id or ""))


async def wajib_terverifikasi(customer: Dict[str, Any], hari_ini: Optional[str] = None) -> bool:
    """Toko ini harus terverifikasi sebelum dipesan? Walk-in → tidak. Selain itu `pelanggan.verifikasi_sebelum_order` PT
    pengelola harus menyala DUA kali (review akhir I4 — "mati = tidak mengunci"):

    * pada SAAT toko didaftarkan (`created_at` apa adanya lewat `config_resolver.saat_tanggal`: stempel ber-jam = detik
      itu, jadi toko yang didaftarkan lebih awal pada hari pengaturan dinyalakan tidak ikut terkunci; `created_at` tanggal
      saja = akhir hari itu WIB) — toko lama tidak terkunci, toko tanpa / dengan tanggal daftar tak terbaca (data lama)
      tidak pernah terkunci;
    * dan HARI INI (`hari_ini` `TTTT-BB-HH` = akhir hari itu WIB, untuk uji; `None` = sekarang) — pengaturan yang
      dimatikan melepas kembali toko yang didaftarkan selama ia menyala."""
    if (customer or {}).get("shared_walk_in"):
        return False
    from services.config_resolver import nilai_pada, saat_tanggal
    kunci = "pelanggan.verifikasi_sebelum_order"
    ctx = {"entity_id": customer.get("entity_id") or ""}
    try:   # data lama tanpa tanggal daftar (atau tak terbaca) tidak pernah terkunci
        saat_daftar = saat_tanggal(customer["created_at"]) if customer.get("created_at") else None
    except Exception:  # noqa: BLE001
        saat_daftar = None
    if saat_daftar is None or not await nilai_pada(kunci, ctx, saat_daftar):
        return False
    return bool(await nilai_pada(kunci, ctx, hari_ini or None))


#: Isian metadata yang boleh keluar (GET dan jawaban POST sama): tanpa `photo.path` (jalur penyimpanan) dan id pengambil.
METADATA = ("status", "lat", "lng", "accuracy_m", "captured_at", "captured_by_name", "submitted_at", "decided_by_name",
            "decided_at", "note")


def metadata(c: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Bentuk jawaban verifikasi untuk layar: `METADATA` + `has_photo` + `pengambil_adalah_anda` (kontrol dua orang:
    pengambil foto tidak memutus fotonya sendiri — id pengambil tidak dikirim). Dipakai `GET` dan kedua `POST`
    (review akhir M6: jawaban kirim bukti dulu memuat dokumen toko utuh termasuk `verification.photo.path`)."""
    v = (c or {}).get("verification") or {}
    return {**{k: v.get(k) for k in METADATA}, "has_photo": bool((v.get("photo") or {}).get("path")),
            "pengambil_adalah_anda": bool(v.get("captured_by_id")) and v.get("captured_by_id") == (actor or {}).get("id")}


PESAN_LOKASI = "Lokasi dari HP tidak terbaca dengan benar. Coba ambil lokasi lagi."
_EKSTENSI = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}


def _angka(nilai: Any, batas: Optional[float] = None) -> Optional[float]:
    """Angka hingga terbatas (bukan nan/inf); `batas` = harga mutlak maksimum (lat 90, lng 180); `None` = tanpa batas atas
    tetapi tidak boleh negatif (akurasi). Salah → 400 `LOKASI_TIDAK_SAH`."""
    if nilai is None or nilai == "":
        return None
    try:
        x = float(nilai)
    except (TypeError, ValueError):
        raise _galat(400, "LOKASI_TIDAK_SAH", PESAN_LOKASI)
    if not math.isfinite(x) or (abs(x) > batas if batas is not None else x < 0):
        raise _galat(400, "LOKASI_TIDAK_SAH", PESAN_LOKASI)
    return x


async def kirim_bukti(customer_id: str, *, data: Optional[bytes], filename: str, content_type: str, lat: Optional[float],
                      lng: Optional[float], accuracy_m: Optional[float], captured_at: str,
                      actor: Dict[str, Any]) -> Dict[str, Any]:
    """Simpan foto + lokasi sebagai `verification` berstatus `menunggu` (isian keputusan lama dikosongkan), beri tahu
    pemegang `customer.verify`; jawaban = `metadata` (tanpa jalur berkas). Galat: 403 (tidak berhak atas toko), 404, 409
    `SUDAH_TERVERIFIKASI`, 400 `FOTO_LOKASI_WAJIB` / tipe-ukuran file."""
    from services import storage_service as st
    from services.customer_service import UBAH, can_access_customer
    from services.notification_service import create_addressed
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, c, untuk=UBAH):
        raise HTTPException(status_code=403, detail="Anda tidak berhak mengirim bukti verifikasi toko ini.")
    if status_verifikasi(c) == "terverifikasi":
        raise _galat(409, "SUDAH_TERVERIFIKASI", "Toko ini sudah terverifikasi.")
    pt = c.get("entity_id") or ""
    lat, lng, acc = _angka(lat, 90), _angka(lng, 180), _angka(accuracy_m)   # sebelum foto disimpan
    if not data or (await wajib_foto_lokasi(pt) and (lat is None or lng is None)):
        raise _galat(400, "FOTO_LOKASI_WAJIB", PESAN_FOTO)   # tanpa foto verifikasi tidak bermakna
    try:
        ct = st.validate_upload(filename, content_type, len(data), data[:16])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if ct not in _EKSTENSI:
        raise HTTPException(status_code=400, detail="Bukti verifikasi harus berupa foto (JPG, PNG, WEBP, atau GIF).")
    path = st.build_path(FOLDER_FOTO, _EKSTENSI[ct])   # ekstensi dari tipe yang lolos, bukan dari nama berkas
    await st.put_object(path, data, ct)
    ver = {"status": "menunggu",
           "photo": {"id": new_id("cvp"), "path": path, "content_type": ct, "size": len(data)},
           "lat": lat, "lng": lng, "accuracy_m": acc, "captured_at": captured_at or "",
           "captured_by_id": actor["id"], "captured_by_name": actor.get("name") or "", "submitted_at": now_iso(),
           "decided_by_id": "", "decided_by_name": "", "decided_at": None, "note": ""}
    # CAS: tidak menimpa verifikasi yang keburu `terverifikasi` oleh orang lain di sela pemeriksaan.
    res = await db.customers.update_one({"id": customer_id, "verification.status": {"$ne": "terverifikasi"}},
                                        {"$set": {"verification": ver, "updated_at": now_iso()}})
    if not res.matched_count:
        raise _galat(409, "SUDAH_TERVERIFIKASI", "Toko ini sudah terverifikasi.")
    try:
        await create_addressed(
            permission=("customer", "verify"), entity_id=pt or None, notif_type="customer_verification_request",
            title=f"Verifikasi toko: {c.get('name') or '-'}",
            body=f"{ver['captured_by_name']} mengirim foto dan lokasi {c.get('name') or '-'}. Periksa lalu putuskan.",
            link="sales-admin-desk", ref=f"customer-verification:{customer_id}:{ver['photo']['id']}")
    except Exception:  # noqa: BLE001 — bukti sudah tersimpan; notifikasi tidak boleh menggagalkan
        logger.exception("[PLB-T9] notifikasi verifikasi toko %s gagal", customer_id)
    return metadata(await db.customers.find_one({"id": customer_id}, {"_id": 0, "verification": 1}), actor)


async def _beri_tahu_pengambil(c: Dict[str, Any], ver: Dict[str, Any], hasil: str) -> None:
    """Notifikasi ke pengambil foto — tidak pernah menggagalkan keputusan yang sudah tersimpan."""
    from services.notification_service import create_notification
    kata = "disetujui" if hasil == "terverifikasi" else "ditolak"
    try:
        await create_notification(
            notif_type="customer_verification_decided", title=f"Verifikasi toko {c.get('name') or '-'} {kata}",
            body=f"Verifikasi {c.get('name') or '-'} {kata}: {ver.get('note') or '-'}", link="customers-crm",
            entity_id=c.get("entity_id") or None, recipient_role="", recipient_user=ver.get("captured_by_id") or None,
            ref=f"customer-verification-decided:{c['id']}:{(ver.get('photo') or {}).get('id', '')}",
            dedupe_scope="ever")
    except Exception:  # noqa: BLE001
        logger.exception("[PLB-T9] notifikasi keputusan verifikasi %s gagal", c.get("id"))


async def putuskan(customer_id: str, *, hasil: str, note: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Setujui (`terverifikasi`) / tolak (`ditolak`, catatan ≥ 5 huruf) verifikasi yang `menunggu`. Pengambil foto tidak
    boleh memutus fotonya sendiri (`dual_control` aksi `customer_verify`). CAS `verification.status == "menunggu"`; kalah
    → 409 `VERIFIKASI_TIDAK_MENUNGGU`. Jejak audit `customer_verification_{hasil}` + notifikasi ke pengambil foto. Jawaban
    = `metadata`."""
    from dependencies import audit
    from services import dual_control
    from services.customer_ownership import ALASAN_MIN_HURUF, PESAN_ALASAN, jumlah_huruf
    if hasil not in HASIL:
        raise _galat(400, "HASIL_TIDAK_SAH", "Pilih salah satu: terverifikasi atau ditolak.")
    note = (note or "").strip()
    if hasil == "ditolak" and jumlah_huruf(note) < ALASAN_MIN_HURUF:
        raise _galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    ver = c.get("verification") or {}
    tidak_menunggu = _galat(409, "VERIFIKASI_TIDAK_MENUNGGU", "Verifikasi toko ini tidak sedang menunggu keputusan.")
    if status_verifikasi(c) != "menunggu":
        raise tidak_menunggu
    pt = c.get("entity_id") or ""
    # Literal aksi (bukan `AKSI_KONTROL`): penjaga statik KFT6 U15 mencari `tolak_bila_pelaku_sama("<aksi>"`.
    await dual_control.tolak_bila_pelaku_sama("customer_verify", c, actor, pt,
                                              pengaju=[ver.get("captured_by_id") or ""])
    sekarang = now_iso()
    klaim = await db.customers.update_one(
        {"id": customer_id, "verification.status": "menunggu", "verification.photo.id": (ver.get("photo") or {}).get("id")},
        {"$set": {"verification.status": hasil, "verification.decided_by_id": actor["id"],
                  "verification.decided_by_name": actor.get("name") or "", "verification.decided_at": sekarang,
                  "verification.note": note, "updated_at": sekarang}})
    if not klaim.modified_count:
        raise tidak_menunggu
    await audit(actor.get("name", ""), f"customer_verification_{hasil}", "customer", customer_id,
                {"status": hasil, "note": note, "captured_by_id": ver.get("captured_by_id", "")}, reason=note,
                before={"status": "menunggu"})
    baru = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    await _beri_tahu_pengambil(baru, baru.get("verification") or {}, hasil)
    return metadata(baru, actor)
