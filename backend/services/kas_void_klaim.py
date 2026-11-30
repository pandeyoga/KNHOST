"""G6-A T3 (butir parkir tinjauan akhir G4, sisa NB-3) — klaim BERSYARAT atas kas yang akan dibatalkan, SEBELUM jurnal
pembaliknya diterbitkan.

Pencocok mutasi bank (`bank_recon_service`) menempel ke kas lewat tulisan bersyarat `status != void` dan tidak mengenal
kunci saga dokumen induk (kontrabon). Bila kas baru ditulis `void` SESUDAH pembalik, pencocokan yang jatuh di antaranya
lolos → mutasi bank menunjuk kas batal. Maka kas diklaim lebih dulu dengan satu tulisan bersyarat:

    status == <status yang dibaca> · status != void · reconciled_amount tidak > 0
      → status = void, void_klaim = token, status_sebelum_void = <status lama>

Sesudahnya pencocok gagal (kas sudah `void`). Pembalik gagal → `pulihkan` (status lama, penanda dihapus). Pembalik
berhasil → `selesai` (penanda dihapus, rujukan jurnal pembalik ditulis). Kas `void` yang MASIH membawa `void_klaim` =
pembatalan yang terputus di tengah: pemanggil meneruskannya (pembalik idempoten), bukan menganggapnya "sudah batal".

    hasil = await klaim(kas_id, token, alasan=..., oleh=...)   # "diklaim" | "sudah_void" | "tercocok" | "terputus"
"""
from __future__ import annotations

from typing import Any, Dict

from core_utils import now_iso
from db import db

COLL = "cash_transactions"
PENANDA = "void_klaim"
STATUS_LAMA = "status_sebelum_void"
DIKLAIM, SUDAH_VOID, TERCOCOK, TERPUTUS, BERUBAH = "diklaim", "sudah_void", "tercocok", "terputus", "berubah"
#: Batas teknis pengulangan bila kas berubah di sela baca dan tulis (bukan aturan bisnis).
_ULANG = 3


def terputus(txn: Dict[str, Any]) -> bool:
    """Kas `void` yang diklaim pembatalan tetapi belum selesai (pembalik mungkin belum terbit)."""
    return (txn or {}).get("status") == "void" and bool((txn or {}).get(PENANDA))


async def klaim(txn_id: str, token: str, *, alasan: str, oleh: str, _ke: int = 0) -> str:
    """Klaim kas untuk dibatalkan. → `diklaim` (kas kini `void` + penanda token ini), `terputus` (kas sudah diklaim
    pembatalan sebelumnya yang tidak selesai — penanda diganti token ini, lanjutkan pembalik), `sudah_void` (void lama
    tanpa penanda — tidak dibalik lagi), `tercocok` (kas tercocok mutasi bank — tidak diubah), atau `berubah` (kas terus
    berubah di sela baca dan tulis — tidak diubah, pemanggil meminta pengguna mengulang)."""
    if _ke >= _ULANG:
        return BERUBAH
    kini = await db[COLL].find_one({"id": txn_id}, {"_id": 0, "status": 1, "reconciled_amount": 1, PENANDA: 1}) or {}
    if float(kini.get("reconciled_amount") or 0) > 0:
        return TERCOCOK
    if terputus(kini):
        res = await db[COLL].update_one({"id": txn_id, "status": "void", PENANDA: kini[PENANDA]},
                                        {"$set": {PENANDA: token, "updated_at": now_iso()}})
        return TERPUTUS if res.modified_count else await klaim(txn_id, token, alasan=alasan, oleh=oleh, _ke=_ke + 1)
    if kini.get("status") == "void":
        return SUDAH_VOID
    lama = kini.get("status")
    res = await db[COLL].update_one(
        {"id": txn_id, "status": lama if lama is not None else {"$exists": False},
         "reconciled_amount": {"$not": {"$gt": 0}}},
        {"$set": {"status": "void", PENANDA: token, STATUS_LAMA: lama or "posted", "void_reason": alasan,
                  "voided_by": oleh, "voided_at": now_iso(), "updated_at": now_iso()}})
    if res.modified_count:
        return DIKLAIM
    # Berubah di sela baca dan tulis (tercocok, atau di-void proses lain) → nilai ulang dari keadaan terbaru.
    return await klaim(txn_id, token, alasan=alasan, oleh=oleh, _ke=_ke + 1)


async def pulihkan(txn_id: str, token: str) -> None:
    """Pembalik gagal → kas kembali ke status sebelum klaim (hanya klaim milik `token`)."""
    kas = await db[COLL].find_one({"id": txn_id, PENANDA: token}, {"_id": 0, STATUS_LAMA: 1}) or {}
    if not kas:
        return
    await db[COLL].update_one({"id": txn_id, PENANDA: token},
                              {"$set": {"status": kas.get(STATUS_LAMA) or "posted", "updated_at": now_iso()},
                               "$unset": {PENANDA: "", STATUS_LAMA: "", "void_reason": "", "voided_by": "",
                                          "voided_at": ""}})


async def selesai(txn_id: str, token: str, void_journal_entry_id: str) -> None:
    """Pembalik terbit → penanda dihapus, rujukan jurnal pembalik dicatat (kas tetap `void`)."""
    await db[COLL].update_one({"id": txn_id, PENANDA: token},
                              {"$set": {"void_journal_entry_id": void_journal_entry_id, "updated_at": now_iso()},
                               "$unset": {PENANDA: "", STATUS_LAMA: ""}})
