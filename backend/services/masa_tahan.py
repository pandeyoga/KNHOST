"""PP-28 (C32) — sampai kapan barang ditahan selama pesanannya menunggu keputusan manajer.

Dulu batas tahan 3 hari tetap berjalan selagi manajer belum memutus: pesanannya gugur, rollnya lepas, dan sales mengetik ulang semuanya.
Keputusan pemilik C32 (28 Des 2026): batas tersendiri selama menunggu, paling lama 7 hari; manajer diingatkan tiap hari; sales dikabari
sebelum barangnya lepas.

SATU KOLOM. Batasnya tetap `sales_orders.reservation_expires_at`, jadi semua layar, pengingat, dan penyapu membaca angka yang sama:
  mulai menunggu                    paling cepat sekian hari sejak diajukan (`sales.tahan_tunggu_putusan_hari`), tidak pernah maju
  putusannya keluar, belum jalan    masa tahan biasa mulai lagi dari awal (`sales.reservation_days`)
  barangnya baru ditahan lagi       masa tahan biasa dari awal (pesanan Pending yang barangnya datang; pesanan yang dipesan ulang)
Penulisnya memanggil `ubahan` di tulisan yang sama; yang terlewat (pesanan lama) dibetulkan penyapu sebelum apa pun dilepas.

BATASNYA BISA DISAMBUNG TERUS (pemilik ingin longgar dulu): Perpanjang, Pesan ulang, dan batas bayar yang mulai lagi tidak dibatasi. Yang
ada catatannya: sudah berapa kali dan sejak kapan stoknya ditahan (`tahan_ke`, `tahan_sejak`; `tercatat`), tampil di Keep & Pending dan
di layar keputusan manajer.

SESUDAH BATASNYA LEWAT pesanannya tidak gugur: rollnya dilepas dan pesanannya hidup sebagai Pending (`lepas_reservasi.lepas_semua`),
jadi keputusan manajer yang menyusul tetap berarti dan sales cukup menekan Pesan ulang barangnya.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db import db

#: Pesanan yang barangnya ditahan sampai batas waktu (sama dengan `inventory_service.EXPIRABLE_SO_STATUSES`).
BERBATAS = ("reserved", "waiting_approval")
BELUM_DITAHAN = ("draft", "waiting_stock")
#: Bayar sample menunggu pembelinya, bukan keputusan orang dalam.
BUKAN_PUTUSAN = ("pembayaran_sampel",)


def waktu(iso: Any) -> Optional[datetime]:
    try:
        t = datetime.fromisoformat(str(iso or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _putusan(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [p for p in order.get("pending_approvals") or [] if p.get("status") == "pending" and p.get("type") not in BUKAN_PUTUSAN]


def menunggu(order: Dict[str, Any]) -> bool:
    """Barangnya ditahan dan ada keputusan orang dalam yang belum keluar."""
    return order.get("status") in BERBATAS and bool(_putusan(order))


async def _hari(kunci: str, entity_id: str) -> int:
    from services.nilai_pengaturan import nilai
    return int(await nilai(kunci, entity_id))


async def hari_tunggu(entity_id: str) -> int:
    """Pembaca satu-satunya `sales.tahan_tunggu_putusan_hari`."""
    from services.nilai_pengaturan import nilai
    return int(await nilai("sales.tahan_tunggu_putusan_hari", entity_id))


async def batas_menunggu(order: Dict[str, Any]) -> datetime:
    """Paling lama barangnya ditahan selama menunggu: sejak pengajuan tertua yang belum diputus."""
    diajukan = [t for t in (waktu(p.get("requested_at")) for p in _putusan(order)) if t]
    return (min(diajukan) if diajukan else datetime.now(timezone.utc)) + timedelta(days=await hari_tunggu(order.get("entity_id") or ""))


async def ubahan(lama: Dict[str, Any], baru: Dict[str, Any]) -> Dict[str, str]:
    """`{reservation_expires_at}` yang ikut ditulis bersama perubahan `lama` → `baru`; {} = batasnya tidak berubah."""
    from services.inventory_service import reservation_expires_at
    if baru.get("status") not in BERBATAS or baru.get("order_type") == "sample":
        return {}
    sekarang, kini = datetime.now(timezone.utc), waktu(lama.get("reservation_expires_at"))
    dari_awal = lama.get("status") in BELUM_DITAHAN or (menunggu(lama) and not menunggu(baru))
    if dari_awal:
        kini = await reservation_expires_at(baru.get("entity_id"), sekarang)
    if menunggu(baru) and (dari_awal or not menunggu(lama)):
        tunggu = await batas_menunggu(baru)
        kini = max(kini, tunggu) if kini else tunggu
    elif not dari_awal:
        return {}
    return {"reservation_expires_at": kini.isoformat()} if kini else {}


def memegang(alokasi: Any) -> bool:
    return any(float(a.get("quantity") or 0) > 0.01 for a in alokasi or [])


def tercatat(order: Dict[str, Any]) -> Dict[str, Any]:
    """`{kali, sejak}` — sudah berapa kali stoknya ditahan atau diperpanjang untuk pesanan ini, dan sejak kapan pertama kalinya. 0 = belum
    pernah. Pesanan dari versi lama (tanpa `tahan_ke`): sejak riwayatnya pertama kali bukan Pending, ditambah perpanjangan di riwayat itu."""
    if order.get("tahan_ke"):
        return {"kali": int(order["tahan_ke"]), "sejak": order.get("tahan_sejak") or order.get("created_at") or ""}
    if not (memegang(order.get("allocations")) or order.get("reservation_releases") or order.get("status") == "draft"):
        return {"kali": 0, "sejak": ""}
    from services.status_history import time_of
    riwayat = order.get("status_history") or []
    datang = next((time_of(h) for h in riwayat if h.get("status") not in (None, "", *BELUM_DITAHAN)), "")   # Pending sejak lahir: bukan sejak dibuat
    lahir_pending = bool(riwayat) and riwayat[0].get("status") == "waiting_stock"
    return {"kali": 1 + sum(h.get("stage") == "batas_diperpanjang" for h in riwayat), "sejak": (lahir_pending and datang) or order.get("created_at") or ""}


def hitung_lagi(order: Dict[str, Any]) -> Dict[str, Any]:
    """Isi `$set` untuk tulisan yang membuat stoknya mulai ditahan (lagi) atau batasnya disambung. `order` = isinya sebelum tulisan itu."""
    t = tercatat(order)
    return {"tahan_ke": t["kali"] + 1, "tahan_sejak": t["sejak"] or datetime.now(timezone.utc).isoformat()}


async def geser_bila_menunggu(order: Dict[str, Any]) -> bool:
    """Penyapu: batas tersimpannya sudah lewat, tetapi pesanannya masih menunggu keputusan dan belum mencapai batas menunggunya (pesanan
    lama, atau batasnya sempat tidak ikut tertulis). → batasnya digeser, tidak ada yang dilepas."""
    from services.atomic_claim import LOCK
    if not menunggu(order):
        return False
    sampai = await batas_menunggu(order)
    if sampai <= datetime.now(timezone.utc):
        return False
    await db.sales_orders.update_one(
        {"id": order["id"], "status": order["status"], "reservation_expires_at": order.get("reservation_expires_at"), LOCK: {"$exists": False}},
        {"$set": {"reservation_expires_at": sampai.isoformat()}})
    return True


async def menunggu_di(entity_id: str) -> List[Dict[str, Any]]:
    """Pesanan PT itu yang menahan barang sambil menunggu keputusan, yang paling cepat lepas dulu: untuk pengingat harian manajer."""
    kolom = {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "status": 1, "entity_id": 1, "reservation_expires_at": 1, "order_type": 1,
             "pending_approvals.status": 1, "pending_approvals.type": 1, "pending_approvals.requested_at": 1}
    rows = await db.sales_orders.find({"entity_id": entity_id, "status": {"$in": list(BERBATAS)}, "pending_approvals.status": "pending",
                                       "tugas_tertahan": None}, kolom).to_list(None)
    return sorted((o for o in rows if menunggu(o)), key=lambda o: str(o.get("reservation_expires_at") or "9"))
