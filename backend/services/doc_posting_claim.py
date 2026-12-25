"""ADAPTASI — mesin POSTING DOKUMEN BER-KLAIM yang dipakai bersama Barang Masuk Manual (`manual_receipt_service`) dan
Barang Keluar Manual (`manual_issue_service`). Bagian khusus dokumen (periksa, kerja stok, kompensasi) tetap di modul
dokumennya; modul ini hanya memegang aturan klaim yang sama untuk keduanya.

Urutan `jalankan` (posting satu dokumen di koleksi `coll`):
  1. Baca dokumen. Bukan `draft` dan bukan posting tertinggal (`bisa_diambil_alih`) → 409 `SUDAH_DIPOSTING`.
  2. `periksa(doc)` SEBELUM klaim — tanpa tulisan apa pun (mode mati / beku / periode tertutup → dokumen tidak disentuh).
  3. Klaim: `draft` → `posting` lewat CAS (+ `posting_token` baru, `posting_started_at`, detak `posting_beat_at`), atau
     — posting tertinggal — `ambil_alih` (CAS token + detak lama seperti dibaca; `posting_failed`/`rolls_tertahan`
     dicabut sehingga yang mengambil alih hanya dilindungi detaknya sendiri). Kalah → 409.
  4. `periksa(doc)` diulang atas dokumen yang diklaim, lalu `kerja(doc, isi, tok, pulih)` (wajib memanggil detak per
     butir) → field tambahan dokumen `posted`; CAS `posting`+token → `posted` (token hilang → 409 `POSTING_DIAMBIL_ALIH`).
  5. Galat apa pun sesudah klaim — termasuk `CancelledError` (klien putus, server berhenti/dimuat ulang) — →
     `kompensasi(doc, tok, akhir=…, isi=…)` sebagai tugas terpisah di balik `asyncio.shield` (dirujuk kuat di
     `TUGAS_LATAR`, galatnya dicatat callback selesai). Jawaban: diabaikan (token hilang) → 409 `POSTING_DIAMBIL_ALIH`;
     tertahan → `POSTING_TERHENTI` (status galat asli / 500) menyebut butir yang dibiarkan; HTTPException → apa adanya;
     lain → 500 `kode_gagal`.
Posting tanpa detak lebih dari `KLAIM_BASI_MENIT` (proses mati tanpa kompensasi) atau bertanda `posting_failed`
(kompensasi tertahan) boleh diambil alih `post` / `cancel` berikutnya. `batalkan` = alur batal yang sama untuk kedua
dokumen (draf langsung; posting tertinggal diambil alih lalu dikompensasi); `nama_gudang` = nama gudang layar daftar/rincian.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso
from db import db

logger = logging.getLogger(__name__)

#: Posting tanpa detak lebih dari ini = prosesnya mati (crash/restart) → `post`/`cancel` berikutnya boleh mengambil alih.
#: Batas teknis (pola `cash_voucher_service.KLAIM_BASI_MENIT`), bukan aturan bisnis; detak ditulis tiap butir.
KLAIM_BASI_MENIT = 10
#: Field keadaan posting (dicabut saat posting selesai / dikembalikan).
FIELD_POSTING = ("posting_token", "posting_started_at", "posting_beat_at", "posting_by", "posting_failed",
                 "rolls_tertahan", "posting_blocked")
STATUS_LABEL = {"draft": "Draf", "posting": "Sedang diposting", "posted": "Sudah diposting", "cancelled": "Dibatalkan"}
#: Tugas kompensasi yang sedang berjalan — rujukan kuat (dokumen asyncio: tugas tanpa rujukan bisa dibuang pengumpul
#: sampah di tengah jalan), dilepas saat selesai.
TUGAS_LATAR: set = set()


def galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def pesan_galat(exc: BaseException) -> str:
    if isinstance(exc, HTTPException):
        d = exc.detail
        return str(d.get("message") or d) if isinstance(d, dict) else str(d)
    return str(exc) or exc.__class__.__name__


def aktor(actor: Dict[str, Any]) -> Dict[str, str]:
    return {"id": (actor or {}).get("id") or "", "name": (actor or {}).get("name") or ""}


def jam_wib(iso: Any) -> str:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        wib = dt.astimezone(timezone(timedelta(hours=7)))
        return f"{wib:%H.%M} WIB, {wib:%d/%m}"
    except (TypeError, ValueError):
        return "tadi"


_TGL = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def tanggal_dokumen(raw: Any, *, kata: str = "dokumen") -> str:
    """Tanggal dokumen gudang (TTTT-BB-HH, kosong = hari ini WIB), tidak boleh sesudah hari ini (`kata` = "barang datang"
    / "barang keluar" pada pesan)."""
    from services.book_date import tanggal_buku
    teks = str(raw or "").strip()
    if teks and not _TGL.match(teks):
        raise galat(400, "TANGGAL_TIDAK_SAH", f"Tanggal '{teks}' tidak dikenali — pakai bentuk TTTT-BB-HH.")
    try:
        tgl = tanggal_buku(teks or None)
    except ValueError as exc:
        raise galat(400, "TANGGAL_TIDAK_SAH", f"Tanggal '{teks}' tidak dikenali — pakai bentuk TTTT-BB-HH.") from exc
    if tgl > tanggal_buku():
        raise galat(400, "TANGGAL_TIDAK_SAH", f"Tanggal {kata} tidak boleh sesudah hari ini.")
    return tgl


def bisa_diambil_alih(doc: Dict[str, Any]) -> bool:
    """Posting yang tertinggal: kompensasinya tertahan (`posting_failed`), atau tanpa detak lebih dari
    `KLAIM_BASI_MENIT` (proses mati di tengah)."""
    if doc.get("status") != "posting":
        return False
    batas = (datetime.now(timezone.utc) - timedelta(minutes=KLAIM_BASI_MENIT)).isoformat()
    return bool(doc.get("posting_failed")) or str(doc.get("posting_beat_at") or doc.get("posting_started_at") or "") < batas


def petunjuk_posting(doc: Dict[str, Any], *, sebab_tertahan: str, ulang: str) -> str:
    """Keadaan `posting` yang terbaca manusia (dokumen tidak tampak macet tanpa penjelasan)."""
    if doc.get("status") != "posting":
        return ""
    if doc.get("posting_failed"):
        return (f"Posting terhenti di tengah dan tidak bisa dibatalkan otomatis karena {sebab_tertahan} — tekan Posting "
                f"lagi untuk menyelesaikannya ({ulang}).")
    return (f"Posting sedang berjalan (aktivitas terakhir {jam_wib(doc.get('posting_beat_at') or doc.get('posting_started_at'))}). "
            f"Bila prosesnya terputus, dokumen ini bisa diposting ulang sesudah {KLAIM_BASI_MENIT} menit tanpa aktivitas — "
            f"{ulang}.")


async def nama_gudang(ids: Any) -> Dict[str, str]:
    """id gudang → nama (kode bila tanpa nama), satu kueri untuk satu halaman daftar / satu rincian."""
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    return {w["id"]: w.get("name") or w.get("code") or "" async for w in db.warehouses.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}


# ── Klaim, detak, ambil alih ─────────────────────────────────────────────────────────────────────────────────────────
async def klaim_draf(coll: str, doc_id: str, actor: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """CAS `draft` → `posting` + token baru. → (dokumen sesudah klaim | None bila kalah, token)."""
    tok, mulai = new_id("pst"), now_iso()
    klaim = {"id": doc_id, "status": "draft"}
    doc = await db[coll].find_one_and_update(
        klaim, {"$set": {"status": "posting", "posting_token": tok, "posting_started_at": mulai,
                         "posting_beat_at": mulai, "posting_by": aktor(actor), "posting_failed": False,
                         "updated_at": mulai}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return doc, tok


async def ambil_alih(coll: str, cur: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """CAS posting yang tertinggal → token baru milik pemanggil. Saringan = token DAN detak terakhir seperti dibaca
    (posting yang ternyata masih berdetak sesudah dibaca tidak diambil alih). `posting_failed`/`rolls_tertahan` dicabut:
    posting yang diambil alih hanya dilindungi detaknya sendiri (tidak bisa langsung diambil alih orang ketiga). Kalah →
    409."""
    tok, mulai = new_id("pst"), now_iso()
    alih = {"id": cur["id"], "status": "posting", "posting_token": cur.get("posting_token"),
            "posting_beat_at": cur.get("posting_beat_at")}
    doc = await db[coll].find_one_and_update(alih, {"$set": {
        "posting_token": tok, "posting_started_at": mulai, "posting_beat_at": mulai, "posting_by": aktor(actor),
        "posting_failed": False,
        "posting_reclaimed": {"at": mulai, "by": aktor(actor), "from_started_at": cur.get("posting_started_at"),
                              "from_beat_at": cur.get("posting_beat_at"), "failed": bool(cur.get("posting_failed"))},
        "updated_at": mulai}, "$unset": {"rolls_tertahan": "", "posting_blocked": ""}}, projection={"_id": 0},
        return_document=ReturnDocument.AFTER)
    if not doc:
        raise galat(409, "SUDAH_DIPOSTING", "Dokumen ini baru saja diambil alih / diposting proses lain — muat ulang.")
    from services import saldo_tertinggal
    await saldo_tertinggal.cocokkan(cur.get("posting_started_at"))   # G7-T — roll sudah lepas, saldonya belum dihitung
    return doc, tok


async def masih_milik(coll: str, doc_id: str, tok: str) -> bool:
    """Perbarui detak (dasar `KLAIM_BASI_MENIT`) bila dokumen masih `posting` dengan token ini → True; False = sudah
    selesai / diambil alih proses lain."""
    res = await db[coll].update_one({"id": doc_id, "status": "posting", "posting_token": tok},
                                    {"$set": {"posting_beat_at": now_iso()}})
    return bool(res.matched_count)


def galat_diambil_alih(sebab: str = "") -> HTTPException:
    return galat(409, "POSTING_DIAMBIL_ALIH", "Posting dokumen ini sudah diambil alih proses lain (dianggap terputus) — "
                                              f"muat ulang untuk melihat hasilnya.{sebab}")


# ── Kompensasi terlindung ────────────────────────────────────────────────────────────────────────────────────────────
async def terlindung(coro: Awaitable[Any], *, log: Optional[logging.Logger] = None, tag: str = "posting") -> Any:
    """Jalankan kompensasi sampai selesai walau permintaan dibatalkan (klien putus, server berhenti/dimuat ulang):
    tugas terpisah di balik `asyncio.shield` — bila penunggunya dibatalkan, tugasnya tetap berjalan sampai selesai."""
    tugas = asyncio.ensure_future(coro)
    TUGAS_LATAR.add(tugas)
    tugas.add_done_callback(_selesai_cb(log or logger, tag))
    return await asyncio.shield(tugas)


def _selesai_cb(log: logging.Logger, tag: str) -> Callable[["asyncio.Future"], None]:
    def _kompensasi_selesai(tugas: "asyncio.Future") -> None:
        """Lepas rujukan kuat; galat kompensasi SELALU dicatat di sini (juga bila penunggunya sudah dibatalkan — tidak
        ada lagi yang membaca hasilnya). Membaca `exception()` juga mencegah peringatan "exception was never retrieved"."""
        TUGAS_LATAR.discard(tugas)
        if tugas.cancelled():
            log.error("[%s] kompensasi posting ikut dibatalkan — dokumen tertinggal `posting`, diambil alih sesudah "
                      "%s menit", tag, KLAIM_BASI_MENIT)
            return
        exc = tugas.exception()
        if exc is not None:
            log.error("[%s] kompensasi posting gagal: %r — dokumen tertinggal `posting`, diambil alih sesudah %s menit",
                      tag, exc, KLAIM_BASI_MENIT)
    return _kompensasi_selesai


async def tutup(coll: str, doc_id: str, tok: str, akhir: Dict[str, Any]) -> None:
    """Kompensasi tuntas: dokumen (masih milik token) ditutup dengan `akhir` (draf + error, atau `cancelled`)."""
    await db[coll].update_one({"id": doc_id, "status": "posting", "posting_token": tok},
                              {"$set": {**akhir, "updated_at": now_iso()},
                               "$unset": {k: "" for k in FIELD_POSTING}})


async def tandai_tertahan(coll: str, doc_id: str, tok: str, *, pesan: str, ids: Iterable[str],
                         blokir: Optional[Dict[str, Any]] = None) -> None:
    """Kompensasi tidak bisa tuntas: dokumen tetap `posting` + `posting_failed` (boleh langsung diambil alih) +
    `error` yang menyebut butir yang dibiarkan. `blokir` (`posting_blocked`: {code, ...}) = posting ulang TIDAK akan
    menyelesaikannya (perlu admin) — layar menampilkan petunjuk keadaan itu, bukan "tekan Posting lagi"."""
    await db[coll].update_one({"id": doc_id, "status": "posting", "posting_token": tok},
                              {"$set": {"posting_failed": True, "error": pesan, "error_at": now_iso(),
                                        "rolls_tertahan": list(ids), "updated_at": now_iso(),
                                        **({"posting_blocked": dict(blokir)} if blokir else {})}})


# ── Batal (draf, atau posting yang tertinggal) ───────────────────────────────────────────────────────────────────────
async def batalkan(*, coll: str, doc_id: str, reason: str, actor: Dict[str, Any],
                   muat: Callable[[str], Awaitable[Dict[str, Any]]],
                   kompensasi: Callable[..., Awaitable[Dict[str, Any]]],
                   petunjuk: Callable[[Dict[str, Any]], str], kode_tertahan: str,
                   ambil: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Tuple[Dict[str, Any], str]]]] = None,
                   log: Optional[logging.Logger] = None, tag: str = "posting") -> Dict[str, Any]:
    """Batalkan draf (CAS `draft` → `cancelled`). Posting yang tertinggal (`bisa_diambil_alih`) juga boleh: diambil
    alih, `kompensasi(doc, tok, akhir=<cancelled>)` terlindung, lalu `cancelled`. Kompensasi tertahan (butir yang sudah
    dipakai/keluar dibiarkan) → 409 `kode_tertahan` (selesaikan dengan Posting); token hilang → 409 `SUDAH_DIPOSTING`."""
    akhir = {"status": "cancelled", "cancelled_by": aktor(actor), "cancelled_at": now_iso(),
             "cancel_reason": (reason or "").strip(), "updated_at": now_iso()}
    doc = await db[coll].find_one_and_update({"id": doc_id, "status": "draft"}, {"$set": akhir}, projection={"_id": 0},
                                             return_document=ReturnDocument.AFTER)
    if doc:
        return doc
    cur = await muat(doc_id)
    if not bisa_diambil_alih(cur):
        raise galat(409, "BUKAN_DRAF", "Hanya draf yang bisa dibatalkan — dokumen ini "
                                       f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}. "
                                       f"{petunjuk(cur)}".strip())
    klaimed, tok = await (ambil(cur, actor) if ambil else ambil_alih(coll, cur, actor))
    hasil = await terlindung(kompensasi(klaimed, tok, akhir=akhir), log=log, tag=tag)
    if hasil.get("diabaikan"):
        raise galat(409, "SUDAH_DIPOSTING", "Dokumen ini baru saja diambil alih / diposting proses lain — muat ulang.")
    if hasil.get("tertahan"):
        raise galat(409, kode_tertahan, hasil["pesan"])
    return await muat(doc_id)


# ── Orkestrasi satu posting ──────────────────────────────────────────────────────────────────────────────────────────
async def jalankan(*, coll: str, doc_id: str, actor: Dict[str, Any],
                   muat: Callable[[str], Awaitable[Dict[str, Any]]],
                   periksa: Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]],
                   kerja: Callable[[Dict[str, Any], Dict[str, Any], str, bool], Awaitable[Dict[str, Any]]],
                   kompensasi: Callable[..., Awaitable[Dict[str, Any]]],
                   petunjuk: Callable[[Dict[str, Any]], str],
                   ambil: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Tuple[Dict[str, Any], str]]]] = None,
                   kode_gagal: str, pesan_dibatalkan: str, log: Optional[logging.Logger] = None,
                   tag: str = "posting") -> Dict[str, Any]:
    """Posting satu dokumen (urutan di docstring modul). `kerja` → field tambahan dokumen `posted` (mis. roll yang
    lahir). `kompensasi(doc, tok, *, akhir, isi)` → `{"diabaikan"?, "tertahan": [...], "pesan"?}`."""
    log = log or logger
    cur = await muat(doc_id)
    pulih = cur.get("status") == "posting"
    if cur.get("status") != "draft" and not bisa_diambil_alih(cur):
        sisa = f" {petunjuk(cur)}" if pulih else " Muat ulang."
        raise galat(409, "SUDAH_DIPOSTING", "Dokumen sedang/sudah diposting (atau sudah dibatalkan): "
                                            f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}.{sisa}")
    await periksa(cur)   # PERIKSA tanpa tulisan SEBELUM klaim: mode mati / beku / periode tertutup → dokumen tidak disentuh
    pelaku = aktor(actor)
    if pulih:   # posting tertinggal (proses mati / kompensasi tertahan): diambil alih
        doc, tok = await (ambil(cur, actor) if ambil else ambil_alih(coll, cur, actor))
    else:
        doc, tok = await klaim_draf(coll, doc_id, actor)
        if not doc:
            raise galat(409, "SUDAH_DIPOSTING", "Dokumen sedang/sudah diposting (atau baru saja diubah) — muat ulang.")
    isi: Optional[Dict[str, Any]] = None
    try:
        isi = await periksa(doc)   # ulang atas dokumen yang diklaim (draf bisa berubah di antara baca dan klaim)
        tambahan = await kerja(doc, isi, tok, pulih)
        selesai = await db[coll].find_one_and_update(
            {"id": doc_id, "status": "posting", "posting_token": tok},
            {"$set": {**tambahan, "status": "posted", "posted_by": pelaku, "posted_at": now_iso(), "error": None,
                      "updated_at": now_iso()},
             "$unset": {k: "" for k in FIELD_POSTING}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not selesai:
            raise galat(409, "POSTING_DIAMBIL_ALIH", "Posting dokumen ini sudah diambil alih proses lain — muat ulang.")
    except BaseException as exc:  # noqa: BLE001 — termasuk CancelledError (klien putus / server berhenti): kompensasi dulu
        pesan = pesan_galat(exc) if isinstance(exc, HTTPException) else "Posting gagal di tengah dan dibatalkan."
        hasil: Optional[Dict[str, Any]] = None
        try:
            hasil = await terlindung(kompensasi(doc, tok, akhir={"status": "draft", "error": pesan,
                                                                 "error_at": now_iso()}, isi=isi), log=log, tag=tag)
        except BaseException:  # noqa: BLE001 — dibatalkan lagi / gagal (dicatat callback selesai): diambil alih nanti
            hasil = None
        if not isinstance(exc, Exception):   # CancelledError / KeyboardInterrupt / SystemExit: tidak ada penerima jawaban
            raise
        if hasil and hasil.get("diabaikan"):   # token hilang (diambil alih proses lain): tidak ada yang dihapus/dikembalikan
            kode = (exc.detail or {}).get("code") if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) else ""
            sebab = "" if kode == "POSTING_DIAMBIL_ALIH" else (
                f" Posting ini berhenti karena: {pesan_galat(exc)}" if isinstance(exc, HTTPException) else
                " Posting ini berhenti karena gangguan di tengah.")
            raise galat_diambil_alih(sebab) from exc
        if hasil and hasil.get("tertahan"):   # butir terpakai dibiarkan → pemanggil diberi tahu, bukan galat asli saja
            sebab = pesan_galat(exc) if isinstance(exc, HTTPException) else "Posting gagal di tengah."
            raise galat(exc.status_code if isinstance(exc, HTTPException) else 500, "POSTING_TERHENTI",
                        f"{sebab.rstrip('.')}. {hasil['pesan']}") from exc
        if isinstance(exc, HTTPException):
            raise
        log.exception("[%s] posting %s gagal", tag, doc.get("number"))
        if hasil is None:
            raise galat(500, kode_gagal, "Posting gagal di tengah dan pembersihannya belum selesai — dokumen bisa "
                                         f"diposting ulang sesudah {KLAIM_BASI_MENIT} menit.") from exc
        raise galat(500, kode_gagal, pesan_dibatalkan) from exc
    return selesai
