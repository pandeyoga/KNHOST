"""Pintu menulis status dokumen (G2-B): menulis dan mencatat kejadiannya sekaligus.

Pengganti langsung untuk `db.<koleksi>.update_one(...)` / `find_one_and_update(..., AFTER)` pada dokumen yang terdaftar di
`doc_status_registry`. Yang berubah hanya pintunya: saringan (CAS) dan isi tulisannya tetap ditentukan pemanggil.

    r = await pintu_status.tulis("sales_orders", {"id": oid, "status": "reserved"}, {"$set": {...}})   # r.modified_count
    doc = await pintu_status.ambil("wms_tasks", saring, ubah, aktor=nama)                                # dokumen sesudahnya
    r = await pintu_status.tulis_banyak("sales_orders", saring, ubah)                                    # satu kejadian per dokumen
    r = await pintu_status.ganti("makloon_orders", saring, dokumen)                                      # `replace_one`

KEPUTUSAN HANYA BERHASIL SEKALI (G2-C, SKM-15). Setujui, tolak, batal, kirim, dan sejenisnya menyebut status yang tadi
diperiksa: `hanya_dari=doc["status"]` (satu status, daftar status, atau syarat lain berbentuk saringan). Tulisannya terjadi
hanya bila dokumen masih begitu DAN tidak sedang dipegang proses lain (`saga_lock`); yang kalah mendapat 409 dan tidak
mengubah apa pun. Tulis dulu keputusannya, baru efek sampingnya (notifikasi, dokumen turunan), supaya yang kalah tidak
meninggalkan jejak. Keputusan yang harus menulis dokumen lain LEBIH DULU memakai `atomic_claim.claim`.
    await pintu_status.tulis("rfqs", {"id": rid}, {"$set": {"status": "cancelled"}}, hanya_dari=rfq["status"])

SETIAP TULISAN STATUS MENYEBUT DARI MANA (INV-PUTUS-01, ditegakkan di sini saat berjalan). Tulisan yang mengubah status wajib
bersyarat: `hanya_dari`, status di saringannya, atau pegangan yang membuktikan dokumennya masih seperti yang dibaca (kunci
`saga_lock.token` milik sendiri, nomor versi, `updated_at`). Yang memang tidak bisa bersyarat menulis alasannya:
`tanpa_syarat="status turunan dihitung ulang dari isi terkini"`. Tanpa keduanya: galat saat uji (`KN_PINTU_KETAT=1`, dipasang
kerangka uji), peringatan di log saat produksi, dan pekerjaannya tetap jalan. Pembaca kode tidak bisa menggantikannya: status
lewat variabel, `dict(...)`, atau pembantu penulis baru kelihatan saat tulisannya terjadi.

Tanpa `aktor`, pelakunya = pengguna permintaan yang sedang berjalan. Pekerjaan otomatis yang kebetulan berjalan di permintaan
seseorang menyebut `aktor="Sistem"` (atau dibungkus `doc_events.oleh_sistem()`); orangnya tertulis di catatannya sebagai
pemicu ("dipicu oleh …").

Tulisan yang tidak memuat status diteruskan apa adanya, jadi pemanggil yang kadang mengganti status kadang tidak boleh selalu
lewat sini. Begitu juga koleksi yang tidak punya linimasa (`kamus.TANPA_KEJADIAN`): ditulis tanpa kejadian. Pintu ini tidak
pernah menolak tulisan karena nama koleksinya; nama yang tidak dikenal ditangkap penjaga INV-STATUS-01, bukan pengguna.
Penjaga yang sama menolak penulis status baru di luar pintu ini.
"""
from __future__ import annotations

import logging
import os
import sys
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Set

from pymongo import ReturnDocument

import doc_status_registry as kamus
from db import db
from services.atomic_claim import LOCK, tolak_kalah
from services.doc_events import catat_kejadian, catat_tenggat, keterangan, sedang_ditulis

log = logging.getLogger("pintu_status")

_BANYAK = 5000
_BEBAS: Any = object()   # `hanya_dari` tidak diisi: tulisan biasa, bukan keputusan
#: Nilai yang hanya cocok bila dokumennya persis yang dibaca (atau kuncinya milik pemanggil).
_PEGANGAN = (f"{LOCK}.token", "versi", "version", "updated_at")
_ALASAN_MIN = 15
#: Tulisan tanpa syarat yang ketahuan di proses ini ("berkas:baris fungsi → koleksi"). Kerangka uji memeriksanya sesudah tiap uji,
#: jadi pelanggaran yang tertelan `except` pemanggil tetap membuat ujinya merah.
TANPA_SYARAT: List[str] = []
_SUDAH_DICATAT: Set[str] = set()


class StatusTanpaSyarat(AssertionError):
    """Status dokumen ditulis tanpa menyebut status asalnya dan tanpa alasan (hanya saat uji)."""


def _field(koleksi: str) -> str:
    """Kolom status koleksi ini; "" = koleksinya tidak punya linimasa, tulisannya diteruskan tanpa kejadian."""
    if koleksi in kamus.KOLEKSI:
        return kamus.JENIS[kamus.KOLEKSI[koleksi][0]]["field"]
    if koleksi not in kamus.TANPA_KEJADIAN:
        log.error("[pintu_status] koleksi %s tidak ada di doc_status_registry: ditulis tanpa kejadian", koleksi)
    return ""


def _status_baru(koleksi: str, ubah: Any) -> Optional[str]:
    """Status yang ditulis `ubah`; None = tulisan ini tidak menyentuh status."""
    f = _field(koleksi)
    isi = (ubah.get("$set") or {}) if isinstance(ubah, dict) else {}
    return str(isi[f] or "") if f in isi else None


def _menulis_status(koleksi: str, ubah: Any) -> bool:
    f = _field(koleksi) if koleksi in kamus.KOLEKSI else "status"
    tahap = ubah if isinstance(ubah, list) else [ubah]
    return any(f in (t.get(op) or {}) for t in tahap if isinstance(t, dict) for op in ("$set", "$addFields"))


def _menyebut_asal(saring: Any, f: str) -> bool:
    """Saringan ini hanya cocok pada status (atau versi dokumen) tertentu. Semua cabang `$or` harus menyebutnya."""
    if not isinstance(saring, dict):
        return False
    for k, v in saring.items():
        if k == f and v != {"$exists": True}:
            return True
        if k in _PEGANGAN and (not isinstance(v, dict) or (v == {"$exists": False} and not k.startswith(LOCK))):
            return True
        if k == "$and" and any(_menyebut_asal(x, f) for x in v):
            return True
        if k == "$or" and v and all(_menyebut_asal(x, f) for x in v):
            return True
        if k == "$nor" and any(_menyebut_asal(x, f) for x in v):
            return True
        if k == "$expr" and f"${f}'" in repr(v):
            return True
    return False


def _tempat(bingkai: Any) -> str:
    return f"{'/'.join(bingkai.f_code.co_filename.split('/')[-2:])}:{bingkai.f_lineno} {bingkai.f_code.co_name}"


def _wajib_bersyarat(koleksi: str, saring: Dict[str, Any], hanya_dari: Any, tanpa_syarat: str) -> None:
    f = _field(koleksi) if koleksi in kamus.KOLEKSI else "status"
    if (isinstance(hanya_dari, dict) and hanya_dari) or _menyebut_asal(saring, f) or len(str(tanpa_syarat).strip()) >= _ALASAN_MIN:
        return
    bingkai = sys._getframe(1)
    while bingkai.f_back and bingkai.f_code.co_filename == __file__:
        bingkai = bingkai.f_back
    tempat = f"{_tempat(bingkai)}{f' (dari {_tempat(bingkai.f_back)})' if bingkai.f_back else ''} → {koleksi}"
    if os.environ.get("KN_PINTU_KETAT") == "1":
        TANPA_SYARAT.append(tempat)
        raise StatusTanpaSyarat(f"{tempat}: status ditulis tanpa status asal. Sebutkan `hanya_dari=...`, atau `tanpa_syarat=\"alasan\"` "
                                "bila memang tidak bisa.")
    if tempat not in _SUDAH_DICATAT:   # sekali per tempat: cukup untuk ditindaklanjuti, tidak membanjiri log
        _SUDAH_DICATAT.add(tempat)
        log.warning("[pintu_status] status ditulis tanpa syarat status asal: %s", tempat)


def _bersyarat(koleksi: str, saring: Dict[str, Any], hanya_dari: Any) -> Dict[str, Any]:
    """Saringan keputusan: keadaan yang tadi diperiksa pemanggil, dan dokumennya tidak sedang dipegang proses lain. Pemilik
    kunci menyebut kuncinya sendiri di `saring` (`saga_lock.token`)."""
    if hanya_dari is _BEBAS:
        return saring
    if not isinstance(hanya_dari, dict):
        hanya_dari = {_field(koleksi) or "status": {"$in": list(hanya_dari)} if isinstance(hanya_dari, (list, tuple, set, frozenset))
                      else hanya_dari}
    bebas = {} if any(k.split(".")[0] == LOCK for k in saring) else {LOCK: {"$exists": False}}
    return {**saring, **bebas, **hanya_dari}


async def _kalah(koleksi: str, saring: Dict[str, Any], hanya_dari: Any) -> None:
    if hanya_dari is not _BEBAS:
        await tolak_kalah(koleksi, saring.get("id"), field=_field(koleksi) or "status")


def _sesudah(sebelum: Dict[str, Any], ubah: Dict[str, Any]) -> Dict[str, Any]:
    return {**sebelum, **{k: v for k, v in (ubah.get("$set") or {}).items() if "." not in k}}


async def _catat(koleksi: str, dok: Dict[str, Any], dari: Any, ke: Any, aktor: Any, catatan: str,
                 lama: Optional[Dict[str, Any]] = None) -> None:
    """`lama` = isi dokumen sebelum ditulis, bila diketahui: tanggal yang diganti pada tulisan yang sama (PO diubah) dicatat
    sendiri, baik statusnya ikut berpindah maupun tidak."""
    jenis = kamus.jenis_dari(koleksi, dok)
    if not jenis:
        return
    pindah, catatan = str(dari or "") != str(ke or ""), keterangan(aktor, catatan)
    if pindah:
        await catat_kejadian(jenis, dok, "status", dari, ke, aktor, catatan=catatan)
    if lama:
        await catat_tenggat(koleksi, lama, dok, aktor, catatan, pindah=pindah)


async def tulis(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None, catatan: str = "",
                hanya_dari: Any = _BEBAS, tanpa_syarat: str = "", **opsi: Any) -> Any:
    """`update_one` + kejadian. Status lama diambil pada tulisan yang sama (bukan dibaca terpisah), jadi tidak bisa basi;
    kecuali tulisan ber-`array_filters` (baris di dalam dokumen), yang status lamanya dibaca tepat sebelumnya.
    Hasil: `.matched_count` / `.modified_count` seperti `update_one`. `hanya_dari` = keputusan sekali jadi (lihat atas):
    kalah → 409. `tanpa_syarat` = alasan tulisan status yang memang tidak bisa bersyarat."""
    ke = _status_baru(koleksi, ubah)
    asli, saring = saring, _bersyarat(koleksi, saring, hanya_dari)
    if _menulis_status(koleksi, ubah):
        _wajib_bersyarat(koleksi, saring, hanya_dari, tanpa_syarat)
    if ke is None or opsi.get("upsert"):
        r = await db[koleksi].update_one(saring, ubah, **opsi)
        if not r.matched_count and not opsi.get("upsert"):
            await _kalah(koleksi, asli, hanya_dari)
        return r
    kolom = {"_id": 0, **{k: 1 for k in kamus.kolom_koleksi(koleksi)}}
    with sedang_ditulis(koleksi, saring):
        if opsi.get("array_filters"):
            lama = await db[koleksi].find_one(saring, kolom)
            r = await db[koleksi].update_one(saring, ubah, **opsi)
            if lama and r.modified_count:
                await _catat(koleksi, _sesudah(lama, ubah), lama.get(_field(koleksi)), ke, aktor, catatan, lama)
            if not r.matched_count:
                await _kalah(koleksi, asli, hanya_dari)
            return r
        lama = await db[koleksi].find_one_and_update(saring, ubah, projection=kolom, return_document=ReturnDocument.BEFORE,
                                                     **opsi)
        if lama is None:
            await _kalah(koleksi, asli, hanya_dari)
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)
        await _catat(koleksi, _sesudah(lama, ubah), lama.get(_field(koleksi)), ke, aktor, catatan, lama)
        return SimpleNamespace(matched_count=1, modified_count=1, upserted_id=None)


async def ambil(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None, catatan: str = "",
                dari: Optional[str] = None, hanya_dari: Any = _BEBAS, tanpa_syarat: str = "",
                **opsi: Any) -> Optional[Dict[str, Any]]:
    """`find_one_and_update` yang mengembalikan dokumen SESUDAH tulis + kejadian. `dari` = status lama bila pemanggil sudah
    tahu; tanpa itu diambil dari saringan, dan bila saringannya mengizinkan beberapa status dibaca dulu sebentar.
    `hanya_dari` = keputusan sekali jadi (lihat atas): kalah → 409, jadi hasilnya selalu dokumen."""
    f, ke = _field(koleksi), _status_baru(koleksi, ubah)
    asli, saring = saring, _bersyarat(koleksi, saring, hanya_dari)
    if _menulis_status(koleksi, ubah):
        _wajib_bersyarat(koleksi, saring, hanya_dari, tanpa_syarat)
    if ke is not None and dari is None:
        s = saring.get(f)
        dari = s if isinstance(s, str) else str((await db[koleksi].find_one(saring, {"_id": 0, f: 1}) or {}).get(f) or "")
    with sedang_ditulis(koleksi, saring):
        dok = await db[koleksi].find_one_and_update(saring, ubah, return_document=ReturnDocument.AFTER,
                                                    **{"projection": {"_id": 0}, **opsi})
        if dok and ke is not None:
            await _catat(koleksi, dok, dari, ke, aktor, catatan)
    if dok is None:
        await _kalah(koleksi, asli, hanya_dari)
    return dok


async def ganti(koleksi: str, saring: Dict[str, Any], isi: Dict[str, Any], *, aktor: Any = None, catatan: str = "",
                tanpa_syarat: str = "") -> Any:
    """`replace_one` + kejadian bila statusnya ikut berganti. Hasil seperti `tulis`."""
    f = _field(koleksi)
    if (f or "status") in isi:
        _wajib_bersyarat(koleksi, saring, _BEBAS, tanpa_syarat)
    with sedang_ditulis(koleksi, saring):
        # putus-ok: ini pintunya sendiri; syarat ditentukan pemanggil dan tiap pemanggil `ganti` dinilai penjaga yang sama
        lama = await db[koleksi].find_one_and_replace(saring, isi, return_document=ReturnDocument.BEFORE,
                                                      projection={"_id": 0, **{k: 1 for k in kamus.kolom_koleksi(koleksi)}})
        if lama is None:
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=None)
        if f and f in isi:
            await _catat(koleksi, isi, lama.get(f), isi[f], aktor, catatan, lama)
        return SimpleNamespace(matched_count=1, modified_count=1, upserted_id=None)


async def tulis_banyak(koleksi: str, saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None,
                       catatan: str = "", tanpa_syarat: str = "", **opsi: Any) -> Any:
    """`update_many` + satu kejadian per dokumen. Hanya dokumen yang terbaca di awal yang dicatat (saringannya sama)."""
    ke = _status_baru(koleksi, ubah)
    if _menulis_status(koleksi, ubah):
        _wajib_bersyarat(koleksi, saring, _BEBAS, tanpa_syarat)
    lama: List[Dict[str, Any]] = [] if ke is None else await db[koleksi].find(
        saring, {"_id": 0, **{k: 1 for k in kamus.kolom_koleksi(koleksi)}}).to_list(_BANYAK)
    with sedang_ditulis(koleksi, {}):
        r = await db[koleksi].update_many(saring, ubah, **opsi)
        if r.modified_count:
            for d in lama:
                await _catat(koleksi, _sesudah(d, ubah), d.get(_field(koleksi)), ke, aktor, catatan)
    return r
