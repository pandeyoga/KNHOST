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

P1-F — SATU PINTU: kas hanya menjadi `void` lewat modul ini (`scripts/guardrails/verify_uang_mundur.py`), karena
syarat "belum dicocokkan dengan mutasi bank" harus ikut di tulisannya, bukan hanya diperiksa sebelumnya:

    batal_kas(...)      kas satu dokumen; pembaliknya diterbitkan di sini (kas manual, kas kecil, opname, Pindah Dana,
                        setor pajak, setoran BPJS/PPh, biaya kampanye, kas catat dari mutasi)
    batalkan(...)       batal bayar tagihan dan kontrabon
    void_dokumen(...)   dokumen yang menerbitkan pembaliknya sendiri lewat pintu tahan-gagal (kwitansi, keputusan selisih,
                        titipan bank, biaya/bunga bank); beberapa langkah lebih dulu → `tahan` kasnya sejak awal
    selama_dibalik(...) retur jual dan retur beli: kasnya tidak berjurnal sendiri, ikut jurnal returnya. Kasnya ditahan
                        sebelum jurnal itu dibalik, lalu `void_dokumen`

Kas yang sedang dibatalkan (`voiding: true`) tidak bisa dicocokkan (`bank_recon_service._link`).
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List

from core_utils import new_id, now_iso
from db import db

COLL = "cash_transactions"
PENANDA = "void_klaim"
STATUS_LAMA = "status_sebelum_void"
DIKLAIM, SUDAH_VOID, TERCOCOK, TERPUTUS, BERUBAH = "diklaim", "sudah_void", "tercocok", "terputus", "berubah"
#: Syarat tulisan: kas belum dicocokkan dengan mutasi bank (PK-21 — hanya pencocokan nyata yang menahan).
BELUM_TERCOCOK: Dict[str, Any] = {"reconciled_amount": {"$not": {"$gt": 0}}}
PESAN_TERCOCOK = ("Kas {nomor} sudah dicocokkan dengan mutasi bank. Lepaskan dulu pencocokannya di Rekonsiliasi Bank, lalu "
                  "batalkan lagi.")
_BUANG_VOIDING = {"voiding": "", "voiding_niat": "", "voiding_dokumen": ""}
#: Batas teknis pengulangan bila kas berubah di sela baca dan tulis (bukan aturan bisnis).
_ULANG = 3


# ── PP-41 (PG-1141) — tanggal batal: buku kas per tanggal lama sama dengan buku besar ─────────────────────────────────────────
async def _tanggal_batal(txn_id: str) -> str:
    """Tanggal buku kas ini berhenti dihitung = tanggal jurnal pembaliknya. Pembaliknya menyusul → hari ini, atau tanggal kasnya bila kasnya
    bertanggal maju. Kas yang tidak pernah masuk buku besar → tanggal kasnya sendiri: tidak pernah dihitung."""
    from services import gl_service as gl
    from services.book_date import tanggal_buku
    kas = await db[COLL].find_one({"id": txn_id}, {"_id": 0}) or {}
    asal = _tanggal_kas(kas)
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": txn_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "reversed_by_entry_id": 1}) \
        or await gl.jurnal_induk_kas(kas)
    if not je and kas.get("gl_posted") is not True:
        return asal
    balik = await db.journal_entries.find_one({"id": (je or {}).get("reversed_by_entry_id") or "__none__"}, {"_id": 0, "date": 1}) \
        or await db.journal_entries.find_one({"source_type": "cash_transaction_void", "source_id": txn_id, "status": {"$ne": "void"}}, {"_id": 0, "date": 1})
    return max(asal, tanggal_buku((balik or {}).get("date")))


def _tanggal_kas(kas: Dict[str, Any]) -> str:
    from services.book_date import tanggal_buku
    mentah = kas.get("txn_date") or kas.get("created_at") or ""
    try:
        return tanggal_buku(mentah) if mentah else ""
    except ValueError:
        return str(mentah)[:10]


def baris_batal(kas: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kas batal di buku kas: barisnya tetap di tanggalnya, dan pembatalannya baris baru di tanggal batalnya, sama dengan buku besar. Dibatalkan
    di tanggal yang sama → tidak ada barisnya (jumlahnya nol). Kas lama tanpa `void_date` dibaca dari waktu pembatalannya. Murni."""
    if (kas or {}).get("status") != "void":
        return []
    asal = _tanggal_kas(kas)
    batal = kas.get("void_date") or (_tanggal_kas({"txn_date": kas.get("voided_at")}) if kas.get("voided_at") and kas.get("gl_status") != "failed" else asal)
    if not asal or batal <= asal:
        return []
    alasan = str(kas.get("void_reason") or "").strip()
    return [{**kas, "dibatalkan": True, "tanggal_batal": batal},
            {**kas, "id": f"{kas['id']}:batal", "txn_date": batal, "direction": "out" if kas.get("direction") == "in" else "in", "pembatalan": True,
             "description": f"Pembatalan {kas.get('number') or 'kas'}" + (f": {alasan}" if alasan else "")}]


async def baris_batal_dari(saring: Dict[str, Any]) -> List[Dict[str, Any]]:
    """`baris_batal` semua kas batal yang cocok `saring` (saringan buku kas pemanggil, tanpa statusnya)."""
    return [b async for k in db[COLL].find({**saring, "status": "void"}, {"_id": 0}) for b in baris_batal(k)]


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
        {"id": txn_id, "status": lama if lama is not None else {"$exists": False}, **BELUM_TERCOCOK},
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
                              {"$set": {"void_journal_entry_id": void_journal_entry_id, "void_date": await _tanggal_batal(txn_id), "updated_at": now_iso()},
                               "$unset": {PENANDA: "", STATUS_LAMA: ""}})


# ── G7-T (GJ-04) — batal kas satu dokumen (kas manual, pengeluaran kas kecil): kas tetap hidup sampai pembaliknya terbit ──
async def batal_kas(txn_id: str, *, alasan: str, pelaku: Dict[str, Any], tgl: str, label: str = "", dokumen: str = "",
                    pemilik: str = "", cermin: bool = False) -> Dict[str, Any]:
    """Klaim `voiding` → jurnal asal dipastikan → pembalik → `void`. → kas sesudah batal, atau {} bila kas sedang/sudah
    dibatalkan. Gagal → klaim dilepas dan galatnya dilempar; kas tidak berubah. Kas yang sudah dicocokkan dengan mutasi
    bank → `KasTidakDibatalkan` tanpa tulisan apa pun (P1-F — syaratnya ikut di klaim, jadi pencocokan yang datang
    sesudah pemeriksaan pemanggil juga menahan).

    Proses mati di tengah meninggalkan `voiding: True` + niatnya (`voiding_niat`). Klaim yang lebih tua dari
    `niat.BASI_MENIT` diambil alih; pembaliknya satu kali saja (`gl_service._reverse_once_ex`). `dokumen` = jenis dokumen
    pemilik yang punya jalan lanjut sendiri; `pemilik` = id dokumen itu (kuncinya sendiri sudah dipegang pemanggil, jadi
    klaimnya yang tertinggal langsung diteruskan tanpa menunggu). `cermin` = pembaliknya cermin jurnal kas itu
    (`reverse_document`, jenis `cash_transaction_reversal`: kas yang lahir dari baris mutasi), bukan `post_cash_void`."""
    from pymongo import ReturnDocument

    from services import cash_ledger
    from services import gl_service as gl
    from services.niat import batas_basi
    basi, token = batas_basi(), new_id("vk")
    niat = {"token": token, "alasan": alasan, "tgl": tgl, "label": label,
            "pelaku": {k: pelaku.get(k) for k in ("id", "name", "role") if pelaku.get(k)},
            **({"pemilik": pemilik} if pemilik else {})}
    kas = await db[COLL].find_one_and_update(
        {"id": txn_id, "status": {"$ne": "void"}, **BELUM_TERCOCOK, "$or": [
            {"voiding": {"$ne": True}}, {"voiding": True, "updated_at": {"$not": {"$gt": basi}}},
            *([{"voiding_niat.pemilik": pemilik}] if pemilik else [])]},
        {"$set": {"voiding": True, "voiding_niat": niat, "voiding_dokumen": dokumen, "updated_at": now_iso()}},
        projection={"_id": 0})
    if not kas:
        await _tolak_tercocok(txn_id)
        return {}
    buang = _BUANG_VOIDING
    oleh = pelaku.get("name") or "system"
    try:
        await cash_ledger.ensure_posted(txn_id)   # kas lama / jurnal yang gagal: terbit dulu supaya pembaliknya berpasangan
        if cermin:
            res = await gl.post_durable(
                COLL, txn_id, lambda: gl.reverse_document("cash_transaction", txn_id, reason=alasan[:200], actor_name=oleh, date=tgl),
                source_type="cash_transaction_reversal", source_id=txn_id, field="void_gl_status", raise_on_fail=True)
        else:
            res = await gl.post_durable(
                COLL, txn_id, lambda: gl.post_cash_void(txn_id, label=label or kas.get("number", ""), created_by=oleh, date=tgl),
                source_type="cash_transaction_void", source_id=txn_id, field="void_gl_status", raise_on_fail=True)
    except Exception:
        await db[COLL].update_one({"id": txn_id, "voiding_niat.token": token}, {"$unset": buang})
        raise
    return await db[COLL].find_one_and_update(   # klaim yang sudah diambil alih proses lain → dituntaskan proses itu
        {"id": txn_id, "voiding_niat.token": token}, {"$set": {"status": "void", "void_journal_entry_id": res.get("journal_entry_id") or "", "void_date": await _tanggal_batal(txn_id),
                                  "void_reason": alasan, "voided_by": oleh, "voided_at": now_iso(),
                                  "updated_at": now_iso()}, "$unset": buang},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER) or {}


async def _tolak_tercocok(txn_id: str, kecuali_baris: str = "") -> None:
    kas = await db[COLL].find_one({"id": txn_id}, {"_id": 0, "number": 1, "status": 1, "reconciled_amount": 1,
                                                   "matched_line_ids": 1, "matched_line_id": 1}) or {}
    baris = list(kas.get("matched_line_ids") or []) or [kas.get("matched_line_id") or ""]
    if kas.get("status") != "void" and float(kas.get("reconciled_amount") or 0) > 0 and baris != [kecuali_baris or None]:
        raise KasTidakDibatalkan(PESAN_TERCOCOK.format(nomor=kas.get("number") or ""))


# ── P1-F — kas dokumen yang pembaliknya diterbitkan dokumen itu sendiri ──────────────────────────────────────────────
async def tahan(txn_ids: List[str], *, pemilik: str, dokumen: str) -> List[str]:
    """Kas milik satu dokumen ditahan (`voiding`) SEBELUM efek pertama pembatalan dokumennya, supaya tidak dicocokkan
    dengan mutasi bank di tengah pembatalan. Salah satu sudah tercocok → semua yang baru ditahan dilepas,
    `KasTidakDibatalkan`, tidak ada yang berubah. Aman diulang oleh `pemilik` yang sama. → kas yang ditahan."""
    ditahan: List[str] = []
    for tid in [t for t in dict.fromkeys(txn_ids) if t]:
        niat = {"token": new_id("vk"), "pemilik": pemilik, "alasan": "", "tgl": "", "label": "", "pelaku": {}}
        res = await db[COLL].update_one(
            {"id": tid, "status": {"$ne": "void"}, **BELUM_TERCOCOK,
             "$or": [{"voiding": {"$ne": True}}, {"voiding_niat.pemilik": pemilik}]},
            {"$set": {"voiding": True, "voiding_niat": niat, "voiding_dokumen": dokumen, "updated_at": now_iso()}})
        if res.matched_count:
            ditahan.append(tid)
            continue
        kas = await db[COLL].find_one({"id": tid}, {"_id": 0, "status": 1, "number": 1}) or {}
        if not kas or kas.get("status") == "void":
            continue   # sudah batal: tidak ada yang ditahan
        await lepas(ditahan, pemilik=pemilik)
        await _tolak_tercocok(tid)
        raise KasTidakDibatalkan(f"Kas {kas.get('number') or ''} sedang dibatalkan proses lain. Muat ulang lalu coba lagi.")
    return ditahan


async def lepas(txn_ids: List[str], *, pemilik: str) -> None:
    """Pembatalan dokumennya tidak jadi → kas yang ditahan `pemilik` bisa dicocokkan lagi."""
    await db[COLL].update_many({"id": {"$in": list(txn_ids)}, "status": {"$ne": "void"}, "voiding_niat.pemilik": pemilik},
                               {"$unset": _BUANG_VOIDING, "$set": {"updated_at": now_iso()}})


@asynccontextmanager
async def selama_dibalik(jenis: str, ids: List[str], *, pemilik: str, dokumen: str) -> AsyncIterator[List[str]]:
    """Jurnal dokumen `jenis` (`ids`) dibalik di dalam blok ini, sebagai tulisan PERTAMA pembatalannya; kas yang lahir dari
    jurnal itu ditahan sejak sebelumnya. → kas yang ditahan, dibatalkan pemanggil lewat `void_dokumen`.

    Kasnya sudah dicocokkan → `KasTidakDibatalkan` tanpa tulisan apa pun. Jurnalnya gagal dibalik dan belum satu pun terbalik
    → kasnya dilepas lagi, tidak tertahan selamanya. `exc.terlanjur` = sebagian jurnalnya sudah terbalik (pembatalan yang
    diteruskan): kunci dokumennya jangan dilepas."""
    from services import gl_service as gl

    async def terbalik() -> bool:
        return bool(await db.journal_entries.find_one({"source_type": gl.jenis_pembalik(jenis), "source_id": {"$in": ids},
                                                       "status": {"$ne": "void"}}, {"_id": 1}))
    hidup = [k["id"] async for k in db[COLL].find({"ref_type": jenis, "ref_id": {"$in": ids}, "status": {"$ne": "void"}}, {"_id": 0, "id": 1})]
    try:
        kas = await tahan(hidup, pemilik=pemilik, dokumen=dokumen)
    except KasTidakDibatalkan as exc:
        exc.terlanjur = await terbalik()
        raise
    try:
        yield kas
    except Exception:
        if not await terbalik():
            await lepas(kas, pemilik=pemilik)
        raise


async def void_dokumen(txn_id: str, *, alasan: str, oleh: str, milik_baris: str = "") -> str:
    """Kas menjadi `void` dalam satu tulisan bersyarat: belum void dan belum dicocokkan dengan mutasi bank. Pembalik
    jurnalnya diterbitkan pemanggil lewat pintu tahan-gagal. `milik_baris` = kas yang lahir dari baris mutasi itu sendiri
    (titipan bank, biaya bank) dan hanya tertaut ke baris itu. → `DIKLAIM` | `SUDAH_VOID`; tercocok →
    `KasTidakDibatalkan` tanpa tulisan."""
    bebas: Dict[str, Any] = {"$or": [
        BELUM_TERCOCOK, {"matched_line_ids": [milik_baris]},
        {"matched_line_ids": {"$in": [None, []]}, "matched_line_id": milik_baris}]} if milik_baris else BELUM_TERCOCOK
    res = await db[COLL].update_one({"id": txn_id, "status": {"$ne": "void"}, **bebas}, {
        "$set": {"status": "void", "void_date": await _tanggal_batal(txn_id), "void_reason": alasan, "voided_by": oleh, "voided_at": now_iso(), "updated_at": now_iso()},
        "$unset": _BUANG_VOIDING})
    if res.modified_count:
        return DIKLAIM
    await _tolak_tercocok(txn_id, milik_baris)
    return SUDAH_VOID


async def lanjutkan_batal(kas: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Posting Gagal › Pembatalan Kas: teruskan batal kas yang prosesnya mati."""
    from services.posting_registry import tanggal_pembalik
    n = kas.get("voiding_niat") or {}
    if not await batal_kas(kas["id"], alasan=n.get("alasan") or "Dilanjutkan sesudah terhenti",
                           pelaku=n.get("pelaku") or actor, tgl=n.get("tgl") or tanggal_pembalik(kas.get("txn_date")),
                           label=n.get("label") or ""):
        raise RuntimeError("Kas ini sedang atau sudah dibatalkan. Muat ulang.")


class KasTidakDibatalkan(Exception):
    """Kas tidak dibatalkan dan tidak berubah (pembalik belum terbit). `str(exc)` = kalimat untuk pengguna."""
    terlanjur = False   # lihat `selama_dibalik`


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
