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

G6-A putaran perbaikan 1 — satu urutan untuk dua pintu batal bayar (kontrabon & per tagihan):

    await periksa_pembalik(kas, entity_id, tgl)                  # PERIKSA tanpa tulisan (sebelum klaim dokumen)
    hasil = await batalkan(kas, token, alasan=..., oleh=..., tgl=tgl)   # EFEK kas (sesudah klaim dokumen)

Keduanya melempar `KasTidakDibatalkan` (kalimat untuk pengguna) dan tidak meninggalkan perubahan pada kas: pembalik yang
gagal memulihkan kas ke status sebelum klaim selama memang belum ada pembalik (juga untuk pembatalan terputus).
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


class KasTidakDibatalkan(Exception):
    """Kas tidak dibatalkan dan tidak berubah (pembalik belum terbit). `str(exc)` = kalimat untuk pengguna."""


async def periksa_pembalik(txn: Dict[str, Any], entity_id: str, tgl: str) -> None:
    """PERIKSA tanpa tulisan: periode tanggal pembalik + baris pembalik jurnal kas (Dr↔Cr) lolos `preflight_entry`."""
    from services import gl_service as gl
    try:
        await gl.preflight_posting(entity_id, tgl or now_iso())
        je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": txn["id"],
                                                "status": {"$ne": "void"}}, {"_id": 0, "lines": 1})
        if je:
            await gl.preflight_entry(lines=[{"account_code": ln.get("account_code"),
                                             "debit": float(ln.get("credit") or 0),
                                             "credit": float(ln.get("debit") or 0)} for ln in je.get("lines") or []],
                                     entity_id=entity_id, date=tgl or now_iso(), source_type="cash_transaction_void")
    except gl.ClosedPeriodError as exc:
        raise KasTidakDibatalkan(f"{exc} Tidak ada yang dibatalkan.") from exc
    except ValueError as exc:
        raise KasTidakDibatalkan(f"Jurnal pembalik kas {txn.get('number') or ''} belum bisa diterbitkan: {exc}. Tidak "
                                 "ada yang dibatalkan.") from exc


async def _sudah_dibalik(txn_id: str) -> bool:
    """Jurnal kas asal sudah (atau sedang) dibalik — pembalik pintu ini, atau pembalik manual / rekonsiliasi."""
    if await db.journal_entries.find_one({"source_type": "cash_transaction_void", "source_id": txn_id,
                                          "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
        return True
    asal = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": txn_id,
                                              "status": {"$ne": "void"}},
                                             {"_id": 0, "reversed": 1, "reversed_by_entry_id": 1}) or {}
    return bool(asal.get("reversed") or asal.get("reversed_by_entry_id"))


async def batalkan(txn: Dict[str, Any], token: str, *, alasan: str, oleh: str, tgl: str) -> Dict[str, Any]:
    """EFEK pembatalan kas, dipanggil SESUDAH dokumen induk diklaim (`token` = token kunci dokumen itu):
    jurnal kas asal dipastikan → kas diklaim bersyarat → pembalik lewat `post_durable(raise_on_fail)` → `selesai`.

    → `{"hasil": DIKLAIM | TERPUTUS | SUDAH_VOID, "jurnal": {...pembalik} | {}}`. `SUDAH_VOID` = void lama tanpa penanda
    (tidak dibalik lagi). Gagal → `KasTidakDibatalkan`; pembalik gagal → kas dipulihkan bila belum ada pembalik sama
    sekali (klaim ini ATAU klaim terputus sebelumnya), selain itu dibiarkan `void` + penanda supaya diteruskan saat
    diulang. Pemanggil melepas kunci dokumennya."""
    from services import cash_ledger
    from services import gl_service as gl
    nomor = txn.get("number") or ""
    try:
        await cash_ledger.ensure_posted(txn["id"])
    except Exception as exc:  # noqa: BLE001 — jurnal kas asal belum bisa dipastikan: tidak ada yang berubah
        raise KasTidakDibatalkan(f"Jurnal kas {nomor} belum bisa dipastikan: {str(exc)[:200]}. Tidak ada yang "
                                 "dibatalkan; perbaiki penyebabnya lalu ulangi.") from exc
    hasil = await klaim(txn["id"], token, alasan=alasan, oleh=oleh)
    if hasil == TERCOCOK:
        raise KasTidakDibatalkan("Kas pembayaran ini sudah dicocokkan dengan mutasi bank — lepaskan dulu.")
    if hasil == BERUBAH:
        raise KasTidakDibatalkan("Kas pembayaran ini baru saja berubah. Muat ulang lalu ulangi.")
    if hasil == SUDAH_VOID:
        return {"hasil": hasil, "jurnal": {}}
    try:
        res = await gl.post_durable(
            COLL, txn["id"], lambda: gl.post_cash_void(txn["id"], label=nomor, created_by=oleh, date=tgl),
            source_type="cash_transaction_void", source_id=txn["id"], field="void_gl_status", raise_on_fail=True)
    except Exception as exc:  # noqa: BLE001 — `void_gl_status=failed` tercatat di kas
        if not await _sudah_dibalik(txn["id"]):
            await pulihkan(txn["id"], token)
        raise KasTidakDibatalkan(f"Jurnal pembalik kas {nomor} gagal diterbitkan: {str(exc)[:200]}. Tidak ada yang "
                                 "dibatalkan; perbaiki penyebabnya lalu ulangi.") from exc
    rev = res.get("journal") or ({"id": res["journal_entry_id"]} if res.get("journal_entry_id") else {})
    await selesai(txn["id"], token, rev.get("id", ""))
    return {"hasil": hasil, "jurnal": rev}
