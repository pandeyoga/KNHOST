"""PP-05 (PG-912, PG-913) — tempat menyimpan isi opname per roll: roll yang diharapkan, pindaian, dan catatan operasinya.

Dulu semuanya di dalam satu dokumen sesi. Opname gudang 22.825 roll tidak muat (batas satu dokumen 16 MB, 20.000 pindaian sudah 14,3 MB),
dan tiap pindaian memuat serta menulis ulang seluruh isinya, jadi satu orang memindai membuat semua orang menunggu.

Kini satu pintu dengan dua bentuk; pemanggilnya tidak membedakan:

* **sesi kecil** (paling banyak `BATAS_SATU_DOKUMEN` roll): di dalam dokumen sesi, seperti sebelumnya. Semua sesi lama berbentuk ini.
* **sesi besar**: satu dokumen per roll di `cycle_count_lines`. Dokumen sesinya hanya menyimpan kepala (`roll_count.potret` = tandanya).
  Memindai satu roll membaca dan menulis roll itu saja, berapa pun yang sudah dipindai.

`muat(session)` mengembalikan sesi dengan `expected`, `scans`, `ops`, `missing_*` lengkap, bentuk yang dibaca `opname_per_pt` dan
`stock_count_roll_service`. Yang menghitung hasil atau memutus selalu lewat situ.

Tulisan hitungan di sesi besar menyangkut dua dokumen, jadi didaftarkan dulu di sesinya (`roll_count.masuk.<id>`) selama sesinya masih
terbuka dan tidak dikunci; mengunci sesi (`syarat_kunci`) menunggu daftar itu kosong. Dengan begitu tidak ada pindaian yang diterima petugasnya
tetapi tidak ikut diterapkan. Proses yang mati di tengah meninggalkan tandanya; sesudah `MASUK_BASI` detik tanda itu dibuang.
"""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from pymongo.errors import BulkWriteError, DuplicateKeyError

from core_utils import new_id, now_iso
from db import db
from services.muat_data import per_kelompok

SESI = "cycle_count_sessions"
ISI = "cycle_count_lines"
HARAP, PINDAI, OPERASI = "harap", "pindai", "operasi"
#: Roll yang diharapkan di atas ini → satu dokumen per roll. Di bawahnya satu dokumen sesi paling besar ±7 MB (batas basis data 16 MB).
BATAS_SATU_DOKUMEN = 1000
MASUK_BASI = 60.0
KELOMPOK = 2000
OPS = "roll_count.ops"


class SesiBerubah(Exception):
    """Sesi ditutup, dikunci, atau dipotret ulang selagi hitungannya disimpan."""


def terpisah(session: Dict[str, Any]) -> str:
    """Tanda potret sesi besar; "" = isinya di dalam dokumen sesi."""
    return str((session.get("roll_count") or {}).get("potret") or "")


def _kunci(scan: Dict[str, Any]) -> str:
    return str(scan.get("roll_id") or "") or f"kode:{scan.get('code') or ''}"


def _id(potret: str, jenis: str, kunci: str) -> str:
    return f"{potret}:{jenis}:{kunci}"


def _dok(session_id: str, potret: str, jenis: str, kunci: str, isi: Dict[str, Any], urut: float) -> Dict[str, Any]:
    # id-nya memuat rollnya: satu roll satu baris, dijaga indeks unik `id`
    return {"id": _id(potret, jenis, kunci), "session_id": session_id, "potret": potret, "jenis": jenis, "kunci": kunci, "urut": urut, "isi": isi}


async def _tulis_banyak(dok: List[Dict[str, Any]]) -> None:
    for i in range(0, len(dok), KELOMPOK):
        try:
            await db[ISI].insert_many(dok[i:i + KELOMPOK], ordered=False)
        except BulkWriteError as exc:   # diulang sesudah terputus: baris yang sudah ada dibiarkan
            if any(e.get("code") != 11000 for e in exc.details.get("writeErrors", [])):
                raise
        await asyncio.sleep(0)


# ─── Membaca ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def muat(session: Dict[str, Any]) -> Dict[str, Any]:
    """Sesi beserta seluruh isinya. Sesi kecil dan sesi yang sudah lengkap dikembalikan apa adanya."""
    potret, rc = terpisah(session), session.get("roll_count") or {}
    if not potret or "expected" in rc:
        return session
    isi: Dict[str, Any] = {"expected": [], "scans": [], "missing_recounts": {}, "missing_adjustments": {}, "ops": {}}
    kursor = db[ISI].find({"potret": potret}, {
        "_id": 0, "jenis": 1, "kunci": 1, "isi": 1, "recount": 1, "adjustment": 1, "op.status": 1, "op.roll": 1}).sort([("jenis", 1), ("urut", 1)])
    async for bagian in per_kelompok(kursor, KELOMPOK):
        for d in bagian:
            if d["jenis"] == PINDAI:
                isi["scans"].append(d["isi"])
            elif d["jenis"] == OPERASI:
                isi["ops"][d["kunci"]] = d.get("op") or {}
            else:
                isi["expected"].append(d["isi"])
                for k, tujuan in (("recount", "missing_recounts"), ("adjustment", "missing_adjustments")):
                    if d.get(k):
                        isi[tujuan][d["kunci"]] = d[k]
        await asyncio.sleep(0)   # orang lain tidak menunggu sampai semuanya terbaca
    return {**session, "roll_count": {**rc, **isi}}


async def muat_roll(session: Dict[str, Any], roll_id: str, code: str) -> Dict[str, Any]:
    """Sesi yang isinya hanya tentang satu roll (atau satu kode tak dikenal): cukup untuk menilai dan menyimpan satu pindaian."""
    potret, rc = terpisah(session), session.get("roll_count") or {}
    if not potret or "expected" in rc:
        return session
    ids = [_id(potret, PINDAI, _kunci({"roll_id": roll_id, "code": code}))] + ([
        _id(potret, HARAP, roll_id), _id(potret, OPERASI, f"scan_{roll_id}")] if roll_id else [])
    ada = {d["jenis"]: d async for d in db[ISI].find({"id": {"$in": ids}}, {"_id": 0})}
    return {**session, "roll_count": {**rc, "expected": [ada[HARAP]["isi"]] if HARAP in ada else [], "scans": [ada[PINDAI]["isi"]] if PINDAI in ada else [],
                                      "ops": {ada[OPERASI]["kunci"]: ada[OPERASI].get("op") or {}} if OPERASI in ada else {}}}


async def jumlah(session: Dict[str, Any]) -> Dict[str, int]:
    """{expected_rolls, scanned_rolls} tanpa membaca isinya: kemajuan yang ikut di jawaban tiap pindaian."""
    potret, rc = terpisah(session), session.get("roll_count") or {}
    if potret:
        return {"expected_rolls": int(rc.get("n_harap") or 0),
                "scanned_rolls": await db[ISI].count_documents({"session_id": session["id"], "jenis": PINDAI, "ber_roll": True})}
    kini = (await db[SESI].find_one({"id": session["id"]}, {"_id": 0, "roll_count.scans.roll_id": 1}) or {}).get("roll_count") or {}
    return {"expected_rolls": len(rc.get("expected") or []), "scanned_rolls": sum(1 for s in kini.get("scans") or [] if s.get("roll_id"))}


async def roll_terhitung(roll_ids: List[str]) -> Dict[str, str]:
    """{id roll: nama sesi} untuk roll-roll ini yang sudah dipindai di opname yang masih dihitung atau menunggu disetujui."""
    terbuka, ids, out, besar = {"status": {"$in": ["open", "submitted"]}, "mode": {"$ne": "registration"}}, set(roll_ids), {}, {}
    async for s in db[SESI].find({**terbuka, "$or": [{"roll_count.scans.roll_id": {"$in": roll_ids}}, {"roll_count.potret": {"$exists": True}}]},
                                 {"_id": 0, "name": 1, "roll_count.scans.roll_id": 1, "roll_count.potret": 1}):
        rc, nama = s.get("roll_count") or {}, s.get("name") or "opname"
        out.update({x["roll_id"]: nama for x in rc.get("scans") or [] if x.get("roll_id") in ids})
        if rc.get("potret"):
            besar[rc["potret"]] = nama
    if besar:
        async for x in db[ISI].find({"id": {"$in": [_id(p, PINDAI, i) for p in besar for i in roll_ids]}}, {"_id": 0, "kunci": 1, "potret": 1}):
            out[x["kunci"]] = besar[x["potret"]]
    return out


async def jumlah_pindaian(sessions: List[Dict[str, Any]]) -> Dict[str, int]:
    """{session_id: banyak pindaian} untuk daftar sesi yang isinya terpisah."""
    ids = [s["id"] for s in sessions if s.get("potret")]
    if not ids:
        return {}
    return {r["_id"]: r["n"] async for r in db[ISI].aggregate([
        {"$match": {"session_id": {"$in": ids}, "potret": {"$in": [s["potret"] for s in sessions if s.get("potret")]}, "jenis": PINDAI}},
        {"$group": {"_id": "$session_id", "n": {"$sum": 1}}}])}


# ─── Potret ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def kepala(rc: Dict[str, Any], potret: str) -> Dict[str, Any]:
    """`roll_count` yang tinggal di dokumen sesi besar. `pt` = PT pemilik roll yang diharapkan (saringan daftar per PT)."""
    return {**{k: v for k, v in rc.items() if k not in ("expected", "scans", "ops", "missing_recounts", "missing_adjustments")}, "potret": potret,
            "n_harap": len(rc.get("expected") or []), "pt": sorted({e.get("owner_entity_id") or "" for e in rc.get("expected") or []} - {""})}


async def siapkan(session_id: str, rc: Dict[str, Any], potret: str = "") -> Dict[str, Any]:
    """`roll_count` siap disimpan di dokumen sesi. Sesi besar: isinya ditulis lebih dulu di bawah tanda potret baru, jadi baru terbaca
    sesudah dokumen sesinya menunjuk ke situ. Gagal menunjuk → `buang(session_id, kecuali=…)`."""
    if len(rc.get("expected") or []) <= BATAS_SATU_DOKUMEN:
        return rc
    potret, dasar = potret or new_id("ptr"), time.time()
    await _tulis_banyak([_dok(session_id, potret, HARAP, e["roll_id"], e, i) for i, e in enumerate(rc["expected"])]
                        + [{**_dok(session_id, potret, PINDAI, _kunci(s), s, dasar + i / 1000), "ber_roll": bool(s.get("roll_id"))}
                           for i, s in enumerate(rc.get("scans") or [])])
    return kepala(rc, potret)


async def buang(session_id: str, kecuali: str = "") -> None:
    """Isi dari potret yang tidak dipakai sesi ini lagi (cakupannya diganti, atau menyimpannya kalah cepat)."""
    await db[ISI].delete_many({"session_id": session_id, "potret": {"$ne": kecuali}})


async def simpan_potret(session: Dict[str, Any], rc: Dict[str, Any], terbuka: Dict[str, Any]) -> bool:
    """Pasang cakupan baru; False bila sesinya sudah berubah atau sudah ada yang dipindai."""
    siap = await siapkan(session["id"], rc)
    if siap.get("potret"):   # dua cakupan dipasang bersamaan: yang kedua kalah, supaya tidak menunjuk ke isi yang sudah dibuang yang pertama
        terbuka = {**terbuka, "updated_at": session.get("updated_at")}
    r = await db[SESI].update_one({**terbuka, "roll_count.scans.0": {"$exists": False}, "roll_count.terpakai": {"$ne": True}},
                                  {"$set": {"roll_count": siap, "mode": "roll", "updated_at": now_iso()}})
    if r.modified_count != 1:
        kini = await db[SESI].find_one({"id": session["id"]}, {"_id": 0, "roll_count.potret": 1}) or {}
        await buang(session["id"], terpisah(kini))
        return False
    await buang(session["id"], siap.get("potret") or "")
    return True


# ─── Menulis hitungan (sesi terbuka) ────────────────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def _masuk(session: Dict[str, Any], terbuka: Dict[str, Any], tanda: str) -> AsyncIterator[None]:
    jalur = f"roll_count.masuk.{tanda}"
    r = await db[SESI].update_one({**terbuka, "roll_count.potret": terpisah(session)},
                                  {"$set": {jalur: now_iso(), "roll_count.terpakai": True, "updated_at": now_iso()}})
    if r.matched_count != 1:
        raise SesiBerubah
    try:
        yield
    finally:
        selesai = await db[SESI].update_one({"id": session["id"], jalur: {"$exists": True}}, {"$unset": {jalur: ""}, "$set": {"updated_at": now_iso()}})
    if selesai.matched_count != 1:   # dianggap mati dan tandanya sudah dibuang: tulisannya belum tentu ikut dihitung
        raise SesiBerubah


async def tambah_pindai(session: Dict[str, Any], scan: Dict[str, Any], terbuka: Dict[str, Any]) -> bool:
    """Simpan satu pindaian baru. False = TIDAK tersimpan: roll atau kode itu sudah tercatat, atau sesi atau cakupannya baru saja berubah."""
    if not terpisah(session):
        kembar = {"roll_id": scan["roll_id"]} if scan.get("roll_id") else {"roll_id": "", "code": scan["code"]}
        # `snapshot_at` = cakupannya masih yang dinilai tadi: raknya sudah diperiksa terhadap cakupan itu
        r = await db[SESI].update_one({**terbuka, "roll_count.snapshot_at": (session.get("roll_count") or {}).get("snapshot_at"), "roll_count.scans": {"$not": {"$elemMatch": kembar}}},
                                      {"$push": {"roll_count.scans": scan}, "$set": {"updated_at": now_iso()}})
        return r.modified_count == 1
    dok = {**_dok(session["id"], terpisah(session), PINDAI, _kunci(scan), scan, time.time()), "ber_roll": bool(scan.get("roll_id"))}
    try:
        async with _masuk(session, terbuka, scan["id"]):
            await db[ISI].insert_one(dict(dok))
    except DuplicateKeyError:
        return False
    except SesiBerubah:
        await db[ISI].delete_one({"id": dok["id"], "isi.id": scan["id"], "isi.adjustment": {"$exists": False}})
        return False
    return True


async def ubah_pindai(session: Dict[str, Any], scan: Dict[str, Any], terbuka: Dict[str, Any], *, ganti: Optional[Dict[str, Any]] = None,
                      kolom: Optional[Dict[str, Any]] = None, syarat: Optional[Dict[str, Any]] = None, tanpa_operasi: str = "") -> bool:
    """Ganti seluruh pindaian (`ganti`) atau tulis sebagian `kolom`-nya, hanya bila barisnya masih sama dengan `syarat`.
    `tanpa_operasi` = kunci operasi yang belum boleh ada (rollnya sudah atau sedang disesuaikan → tidak diganti)."""
    syarat = {"id": scan["id"], **(syarat or {})}
    if not terpisah(session):
        r = await db[SESI].update_one({**terbuka, **({f"{OPS}.{tanpa_operasi}": {"$exists": False}} if tanpa_operasi else {}),
                                       "roll_count.scans": {"$elemMatch": syarat}},
                                      {"$set": {**({"roll_count.scans.$": ganti} if ganti else {}),
                                                **{f"roll_count.scans.$.{k}": v for k, v in (kolom or {}).items()}, "updated_at": now_iso()}})
        return r.modified_count == 1
    potret = terpisah(session)
    try:
        async with _masuk(session, terbuka, scan["id"]):
            if tanpa_operasi and await db[ISI].find_one({"id": _id(potret, OPERASI, tanpa_operasi)}, {"_id": 1}):
                return False
            r = await db[ISI].update_one({"id": _id(potret, PINDAI, _kunci(scan)), **{f"isi.{k}": v for k, v in syarat.items()}},
                                         {"$set": {**({"isi": ganti} if ganti else {}), **{f"isi.{k}": v for k, v in (kolom or {}).items()}}})
            return r.modified_count == 1
    except SesiBerubah:
        return False


async def buang_pindai(session: Dict[str, Any], scan: Dict[str, Any], terbuka: Dict[str, Any]) -> bool:
    """Pindaian yang salah dibuang, hanya bila barisnya masih yang dibaca dan rollnya belum mulai disesuaikan."""
    kunci = f"scan_{scan.get('roll_id') or ''}"
    if not terpisah(session):
        syarat = {"id": scan["id"], "at": scan.get("at"), "adjustment.status": {"$nin": ["applied", "proses"]}}
        r = await db[SESI].update_one({**terbuka, f"{OPS}.{kunci}": {"$exists": False}, "roll_count.scans": {"$elemMatch": syarat}},
                                      {"$pull": {"roll_count.scans": {"id": scan["id"]}}, "$set": {"updated_at": now_iso()}})
        return r.modified_count == 1
    potret = terpisah(session)
    try:
        async with _masuk(session, terbuka, scan["id"]):
            if await db[ISI].find_one({"id": _id(potret, OPERASI, kunci)}, {"_id": 1}):
                return False
            r = await db[ISI].delete_one({"id": _id(potret, PINDAI, _kunci(scan)), "isi.id": scan["id"], "isi.at": scan.get("at"),
                                          "isi.adjustment.status": {"$nin": ["applied", "proses"]}})
            return r.deleted_count == 1
    except SesiBerubah:
        return False


async def catat_dicari(session: Dict[str, Any], roll_ids: List[str], isi: Dict[str, Any], terbuka: Dict[str, Any]) -> bool:
    """Roll-roll yang belum ketemu sudah dicari ulang dan tetap tidak ada."""
    if not terpisah(session):
        r = await db[SESI].update_one(terbuka, {"$set": {**{f"roll_count.missing_recounts.{i}": isi for i in roll_ids}, "updated_at": now_iso()}})
        return r.modified_count == 1
    try:
        async with _masuk(session, terbuka, new_id("cr")):
            r = await db[ISI].update_many({"id": {"$in": [_id(terpisah(session), HARAP, i) for i in roll_ids]}}, {"$set": {"recount": isi}})
            return r.matched_count == len(roll_ids)
    except SesiBerubah:
        return False


# ─── Mengunci, lalu menerapkan (pemegang kunci sesi) ────────────────────────────────────────────────────────────────
async def syarat_kunci(session: Dict[str, Any]) -> Dict[str, Any]:
    """Syarat tambahan untuk mengunci sesi: tidak ada pindaian yang sedang disimpan. Tanda milik proses yang mati dibuang dulu."""
    if not terpisah(session):
        return {}
    lalu = (datetime.now(timezone.utc) - timedelta(seconds=MASUK_BASI)).isoformat()
    kini = await db[SESI].find_one({"id": session["id"]}, {"_id": 0, "roll_count.masuk": 1}) or {}
    for k, sejak in ((kini.get("roll_count") or {}).get("masuk") or {}).items():
        if str(sejak) < lalu:
            await db[SESI].update_one({"id": session["id"], f"roll_count.masuk.{k}": sejak}, {"$unset": {f"roll_count.masuk.{k}": ""}})
    return {"roll_count.masuk": {"$in": [None, {}]}}


async def sesuaikan_pindai(session: Dict[str, Any], scan: Dict[str, Any], hasil: Dict[str, Any]) -> None:
    if terpisah(session):
        await db[ISI].update_one({"id": _id(terpisah(session), PINDAI, _kunci(scan)), "isi.id": scan["id"]}, {"$set": {"isi.adjustment": hasil}})
        return
    await db[SESI].update_one({"id": session["id"], "roll_count.scans.id": scan["id"]}, {"$set": {"roll_count.scans.$.adjustment": hasil}})


async def sesuaikan_hilang(session: Dict[str, Any], roll_id: str, hasil: Dict[str, Any]) -> None:
    if terpisah(session):
        await db[ISI].update_one({"id": _id(terpisah(session), HARAP, roll_id)}, {"$set": {"adjustment": hasil}})
        return
    await db[SESI].update_one({"id": session["id"]}, {"$set": {f"roll_count.missing_adjustments.{roll_id}": hasil}})


# ─── Catatan operasi bertahap per roll (`stock_count_roll_service`) ─────────────────────────────────────────────────
def tempat_operasi(session: Dict[str, Any], key: str) -> Tuple[Any, Dict[str, Any], str]:
    """(koleksi, saringan dokumennya, awalan kolomnya) catatan operasi `key`."""
    if terpisah(session):
        return db[ISI], {"id": _id(terpisah(session), OPERASI, key)}, "op"
    return db[SESI], {"id": session["id"]}, f"{OPS}.{key}"


async def baca_operasi(session: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    kol, saring, awalan = tempat_operasi(session, key)
    d: Any = await kol.find_one(saring, {"_id": 0, awalan: 1})
    for k in awalan.split("."):
        d = (d or {}).get(k)
    return d or None


async def mulai_operasi(session: Dict[str, Any], key: str, op: Dict[str, Any]) -> bool:
    """Catat operasi baru; False bila roll itu sudah punya."""
    if terpisah(session):
        try:
            await db[ISI].insert_one({**_dok(session["id"], terpisah(session), OPERASI, key, {}, time.time()), "op": op})
        except DuplicateKeyError:
            return False
        return True
    r = await db[SESI].update_one({"id": session["id"], f"{OPS}.{key}": {"$exists": False}}, {"$set": {f"{OPS}.{key}": op}})
    return r.modified_count == 1


async def lupakan_operasi(session: Dict[str, Any], key: str, token: str) -> None:
    if terpisah(session):
        await db[ISI].delete_one({"id": _id(terpisah(session), OPERASI, key), "op.token": token})
        return
    await db[SESI].update_one({"id": session["id"], f"{OPS}.{key}.token": token}, {"$unset": {f"{OPS}.{key}": ""}})
