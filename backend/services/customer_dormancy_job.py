"""PLB-T5 — tugas harian "Toko tanpa belanja" (06.30 WIB, supaya kasus sudah ada saat manajer mulai kerja).

Per PT aktif: (1) tutup kasus basi; (2) menurut `pelanggan.tindakan_tanpa_belanja` — `laporan` tidak berbuat apa-apa,
`antrean` membuka satu kasus per toko tanpa belanja dan memberi tahu pemegang + pemegang izin `sales_force.assign`,
`lepas` melepas toko lewat pintu `customer_ownership` lalu mencatat kasus `dilepas` oleh Sistem; (3) pengingat ke
pemegang sebelum batas (`pelanggan.hari_pengingat_sebelum`). Mode `laporan` tanpa pengingat hanya menutup kasus basi
(toko tidak dipindai); pergantian `antrean` → `laporan` sengaja membiarkan kasus terbuka sampai diputus atau basi.
Idempoten: kasus unik per toko terbuka, notifikasi
`dedupe_scope="ever"`, lepas hanya menyentuh toko yang masih berpemegang.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from services import customer_dormancy as dorm
from services import customer_dormancy_cases as kasus

logger = logging.getLogger(__name__)
LINK = "sales-admin-desk"


async def _beri_tahu_kasus(row: Dict[str, Any], case_id: str) -> None:
    from services.notification_service import create_addressed, create_notification
    pt, ref = row["entity_id"], f"dormancy:{case_id}"
    isi = dict(notif_type="customer_dormancy_case", title=f"Toko tanpa belanja: {row['name']}",
               body=(f"{row['name']} belum belanja {row['hari']} hari (batas {row['batas']}). "
                     "Manajer akan memutuskan: pertahankan, pindah sales/PT, atau lepas."),
               link=LINK, entity_id=pt, severity="warning")
    await create_notification(**isi, recipient_role="", recipient_user=row["sales_id"], ref=ref, dedupe_scope="ever")
    await create_addressed(permission=("sales_force", "assign"), ref=ref, dedupe_scope="ever",
                           exclude_users=(row["sales_id"],), **isi)


async def _pengingat(row: Dict[str, Any]) -> bool:
    from services.notification_service import create_notification
    sisa = row["batas"] - row["hari"]
    n = await create_notification(
        notif_type="customer_dormancy_reminder", title=f"Toko hampir tanpa belanja: {row['name']}",
        body=f"{row['name']} belum belanja {row['hari']} hari. Dalam {sisa} hari toko masuk daftar tanpa belanja.",
        link=LINK, entity_id=row["entity_id"], recipient_role="", recipient_user=row["sales_id"],
        ref=f"dormancy-remind:{row['customer_id']}:{row['reference_date']}", dedupe_scope="ever")
    return bool(n)


async def _lepas(row: Dict[str, Any]) -> Optional[bool]:
    """True = kasus `dilepas` dicatat; None = dilewati karena pemegang sudah berubah."""
    from services.customer_ownership import pindah_pengelola
    case_id = kasus.id_kasus()
    try:
        await pindah_pengelola(row["customer_id"], to_sales_id="", kind="lepas", ref=case_id, actor=kasus.SISTEM,
                               harap_sales_id=row["sales_id"],
                               reason=f"Otomatis: {row['hari']} hari tanpa belanja (batas {row['batas']} hari).")
    except HTTPException as exc:
        kode = exc.detail.get("code") if isinstance(exc.detail, dict) else ""
        if kode != "GANTI_BERSAING":
            raise
        return None   # pemegang sudah berubah (proses lain melepas/memindah lebih dulu): lewati, tanpa kasus
    dec = kasus.keputusan("lepas", f"Otomatis: {row['hari']} hari tanpa belanja (batas {row['batas']} hari).")
    return await kasus.buka_kasus(row, status="dilepas", decision=dec, case_id=case_id) is not None


async def _satu_pt(pt: str, hari_ini: str, catatan: List[str]) -> Dict[str, int]:
    from services.config_resolver import nilai_pada
    ctx = {"entity_id": pt}
    hasil = {"created": 0, "scanned": 0, "dilewati": 0}
    await kasus.tutup_kasus_basi(pt, hari_ini)
    tindakan = str(await nilai_pada("pelanggan.tindakan_tanpa_belanja", ctx, hari_ini))
    ingat = int(await nilai_pada("pelanggan.hari_pengingat_sebelum", ctx, hari_ini))
    if tindakan == "laporan" and ingat <= 0:
        return hasil   # tidak ada yang dikerjakan: jangan memindai toko PT ini
    for row in await dorm.daftar_toko_pt(pt, hari_ini):
        hasil["scanned"] += 1
        try:
            if row["tanpa_belanja"]:
                if tindakan == "antrean":
                    baru = await kasus.buka_kasus(row)
                    if baru:
                        hasil["created"] += 1
                        await _beri_tahu_kasus(row, baru["id"])
                elif tindakan == "lepas":
                    ok = await _lepas(row)
                    if ok:
                        hasil["created"] += 1
                    elif ok is None:
                        hasil["dilewati"] += 1
            elif ingat > 0 and row["batas"] - ingat <= row["hari"] < row["batas"]:
                await _pengingat(row)
        except Exception as exc:  # noqa: BLE001 — satu toko gagal tidak menghentikan pemindaian
            logger.warning("[PLB-T5] toko %s gagal diproses: %s", row["customer_id"], exc)
            catatan.append(f"{row['name']}: {getattr(exc, 'detail', exc)}")
    return hasil


async def job_customer_dormancy_scan(hari_ini: Optional[str] = None) -> Dict[str, Any]:
    """Pindai semua PT aktif → `{created, scanned, detail}` (`created` = kasus baru, termasuk yang dilepas otomatis)."""
    from services.reminder_policy import active_entity_ids
    hari = dorm.hari_ini_atau(hari_ini)
    created = scanned = dilewati = 0
    catatan: List[str] = []
    for pt in await active_entity_ids():
        h = await _satu_pt(pt, hari, catatan)
        created += h["created"]
        scanned += h["scanned"]
        dilewati += h["dilewati"]
    detail = f"{scanned} toko dipindai · {created} kasus baru"
    if dilewati:
        detail += f" · {dilewati} dilewati (pemegang sudah berubah)"
    if catatan:
        detail += f" · {len(catatan)} galat: " + "; ".join(catatan[:5])
    return {"created": created, "scanned": scanned, "detail": detail}
