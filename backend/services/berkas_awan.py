"""G9-A — di mana satu berkas disimpan (server atau Cloudflare), dan kapan salinannya boleh dihapus.

`storage_service` tetap satu-satunya pintu; berkas ini menjalankan bagian Cloudflare-nya. Janji yang dijaga:

1. Berkas di server HANYA dihapus sesudah isi yang sama persis (ukuran dan MD5) baru saja terbukti ada di Cloudflare,
   atau karena pengguna memang menghapusnya.
2. Berkas di Cloudflare tidak pernah langsung dihapus: disalin dulu ke `terhapus/`, dipastikan utuh, baru aslinya dibuang.
   Salinan di server yang belum terkirim juga diarsipkan ke sana. Isi `terhapus/` dibuang sesudah masa simpannya, dan
   hanya bila catatannya berkata berkas itu memang dihapus; bukti uang dan persetujuan tidak dibuang otomatis.
3. Setiap langkah dicatat SEBELUM dikerjakan di `sys_berkas_awan` (satu baris per berkas, `_id` = path). Proses yang mati
   di tengah meninggalkan baris yang bisa diambil lagi; setiap langkah aman diulang.

Status baris: `menunggu` (belum terbukti ada di Cloudflare) · `terkirim` · `hapus` (penghapusan sedang berjalan) ·
`dihapus` (tinggal di `terhapus/`) · `tidak_ada` (tidak ditemukan di mana pun).
Asal: `langsung` (unggahan baru ke Cloudflare) · `gagal_kirim` (unggahan yang terpaksa ditaruh di server) · `lama`
(berkas lama yang dipindahkan lewat tombol).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db
from services import penyimpanan_awan as awan
from services import storage_service as st
from services.penyimpanan_jenis import SEMUA, SIMPAN_TERUS, jenis_dari

logger = logging.getLogger("berkas_awan")

KOLEKSI = "sys_berkas_awan"
#: Lama satu pekerja memegang satu baris (detik). Lebih lama dari batas waktu unggahan paling lambat, jadi baris yang
#: sewanya habis berarti pekerjanya sudah mati.
SEWA = 900
SEBAB_PUTUS = "Cloudflare belum bisa dihubungi. Dicoba lagi otomatis."
SEBAB_TIDAK_SAMA = "Isi di Cloudflare tidak sama dengan yang di server. Berkas di server tidak dihapus; dicoba lagi otomatis."
SEBAB_BERUBAH = "Berkas di server berubah sesudah dikirim. Keduanya dibiarkan."
SEBAB_TIDAK_ADA = "Berkas ini tidak ditemukan di server maupun di Cloudflare."
SEBAB_SERVER = "Berkas di server tidak bisa dibaca."
SEBAB_LAIN = "Berkas ini belum berhasil diproses. Dicoba lagi otomatis."


class GagalBerkas(Exception):
    """Satu berkas gagal diproses (pesan untuk layar); berkas lain tetap jalan."""


def _nanti(detik: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=detik)).isoformat()


def kunci_dari(path: str) -> str:
    """Nama berkas di Cloudflare = letaknya di folder unggahan. Path yang keluar folder ditolak di pintu yang sama
    dengan disk (`storage_service._abs_path`)."""
    return st._abs_path(path).relative_to(st.STORAGE_DIR.resolve()).as_posix()


def _baca_lokal(kunci: str) -> Optional[Tuple[bytes, os.stat_result]]:
    p = st._abs_path(kunci)
    try:
        stat = p.stat()
        return (p.read_bytes(), stat) if p.is_file() else None
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise GagalBerkas(SEBAB_SERVER) from exc


def _hapus_lokal_bila_sama(kunci: str, stat: os.stat_result) -> bool:
    """Hapus berkas server hanya bila masih berkas yang tadi dibaca (tidak diganti di sela pengecekan)."""
    p = st._abs_path(kunci)
    try:
        kini = p.stat()
    except FileNotFoundError:
        return False
    if (kini.st_ino, kini.st_size, kini.st_mtime_ns) != (stat.st_ino, stat.st_size, stat.st_mtime_ns):
        return False
    p.unlink(missing_ok=True)
    return True


def _dipilih(cfg: Dict[str, Any], jenis: str) -> bool:
    """Berkas jenis ini boleh dikirim ke Cloudflare sekarang."""
    return bool(cfg.get("aktif")) and jenis in (cfg.get("jenis") or [])


# ═══ simpan ═════════════════════════════════════════════════════════════════════
async def tulis(path: str, data: bytes, jenis_isi: str) -> Optional[Dict[str, Any]]:
    """Simpan unggahan baru. None = bukan urusan Cloudflare; `storage_service` menyimpannya di server seperti biasa."""
    cfg = await awan.pengaturan_aman()
    if not cfg.get("aktif"):
        return None
    kunci = kunci_dari(path)
    j = jenis_dari(kunci)
    if not j or not _dipilih(cfg, j.id):
        return None
    ukuran, md5, kini = len(data), awan.md5_hex(data), now_iso()
    baris = {"_id": kunci, "path": kunci, "jenis": j.id, "ukuran": ukuran, "md5": md5, "asal": "langsung",
             "status": "menunggu", "di_server": False, "kosongkan": False, "percobaan": 0, "galat": "", "klaim": new_id("klm"),
             "sewa_sampai": _nanti(SEWA), "coba_lagi_pada": kini, "dibuat_pada": kini, "diperbarui_pada": kini}
    try:
        await db[KOLEKSI].insert_one(baris)
    except DuplicateKeyError:   # path yang sama dipakai lagi: lewat server supaya isi lama di Cloudflare diarsipkan dulu
        return await _taruh_di_server(path, kunci, j.id, data, jenis_isi, "")
    except Exception as exc:  # noqa: BLE001 — catatan gagal ditulis: jangan kirim sesuatu yang tidak tercatat
        logger.warning("[berkas] catatan unggahan gagal: %s", type(exc).__name__)
        return None
    if await asyncio.to_thread(st._abs_path(path).is_file):
        return await _taruh_di_server(path, kunci, j.id, data, jenis_isi, "")
    try:
        await awan.taruh(cfg, kunci, data, jenis_isi)
    except awan.PenyimpananTakTerhubung:
        return await _taruh_di_server(path, kunci, j.id, data, jenis_isi, SEBAB_PUTUS)
    try:
        await _tutup(baris, {"status": "terkirim", "dikirim_pada": now_iso()})
    except Exception as exc:  # noqa: BLE001 — berkasnya sudah aman; pekerja melengkapi catatannya
        logger.warning("[berkas] catatan terkirim gagal: %s", type(exc).__name__)
    return {"path": path, "size": ukuran, "content_type": jenis_isi}


async def _taruh_di_server(path: str, kunci: str, jenis: str, data: bytes, jenis_isi: str, galat: str) -> Dict[str, Any]:
    """Cadangan unggahan: berkas ditulis di server DULU, baru dicatat untuk dikirim belakangan."""
    hasil = await asyncio.to_thread(st._put_sync, path, data, jenis_isi)
    kini = now_iso()
    try:
        await db[KOLEKSI].update_one({"_id": kunci}, {
            "$set": {"path": kunci, "jenis": jenis, "ukuran": len(data), "md5": awan.md5_hex(data), "asal": "gagal_kirim",
                     "status": "menunggu", "di_server": True, "kosongkan": False, "percobaan": 0, "galat": galat, "klaim": "",
                     "sewa_sampai": "", "coba_lagi_pada": _nanti(60) if galat else kini, "diperbarui_pada": kini},
            "$setOnInsert": {"dibuat_pada": kini}}, upsert=True)
    except Exception as exc:  # noqa: BLE001 — berkasnya sudah aman di server; tombol "Pindahkan foto lama" menemukannya
        logger.warning("[berkas] antrean kirim gagal dicatat: %s", type(exc).__name__)
    return hasil


# ═══ baca ═══════════════════════════════════════════════════════════════════════
async def baca(path: str) -> Optional[bytes]:
    """Dipanggil bila berkas tidak ada di server. None = memang tidak ada. Cloudflare putus = `PenyimpananTakTerhubung`."""
    cfg = await awan.pernah_dipakai()
    if not cfg:
        return None
    kunci = kunci_dari(path)
    j = jenis_dari(kunci)
    if not j and not await db[KOLEKSI].find_one({"_id": kunci}, {"_id": 1}):
        return None   # bukan foto: selalu tinggal di server, tidak dicari ke luar
    for k in (kunci, awan.TERHAPUS + kunci):
        try:
            return await awan.ambil(cfg, k)
        except awan.TidakAda:
            continue
    return None


# ═══ hapus ══════════════════════════════════════════════════════════════════════
async def hapus(path: str) -> Optional[bool]:
    """Penghapusan oleh pengguna. None = Cloudflare tidak terlibat. Tidak pernah gagal karena Cloudflare putus: niatnya
    sudah tercatat dan diteruskan pekerja."""
    cfg = await awan.pernah_dipakai()
    if not cfg:
        return None
    kunci = kunci_dari(path)
    j, kini = jenis_dari(kunci), now_iso()
    lama = await db[KOLEKSI].find_one({"_id": kunci}, {"status": 1})
    if not lama and not j:
        return None
    if (lama or {}).get("status") != "dihapus":
        await db[KOLEKSI].update_one({"_id": kunci}, {
            "$set": {"status": "hapus", "klaim": "", "sewa_sampai": "", "kosongkan": False, "percobaan": 0, "galat": "",
                     "coba_lagi_pada": kini, "diperbarui_pada": kini},
            "$setOnInsert": {"path": kunci, "jenis": j.id if j else "", "ukuran": 0, "md5": "", "asal": "langsung",
                             "di_server": False, "dibuat_pada": kini}}, upsert=True)
    if _dipilih(cfg, j.id if j else ""):   # salinan di server ikut masuk `terhapus/` dulu (`_hapus_satu`)
        ada = await asyncio.to_thread(st._abs_path(path).is_file)
    else:
        ada = await asyncio.to_thread(st._delete_sync, path)
    try:
        baris = await _klaim({"_id": kunci, "status": "hapus"})
        if baris:
            await asyncio.wait_for(_proses(cfg, baris), 15)   # pengguna tidak menunggu lebih lama dari ini
    except Exception as exc:  # noqa: BLE001 — pekerja melanjutkan dari catatan
        logger.warning("[berkas] penghapusan dilanjutkan nanti: %s", type(exc).__name__)
    return ada or bool(lama and lama["status"] not in ("dihapus", "tidak_ada"))


# ═══ pekerja ════════════════════════════════════════════════════════════════════
async def _klaim(saring: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Ambil satu baris. Satu perintah basis data, jadi dua pekerja tidak pernah memegang baris yang sama."""
    return await db[KOLEKSI].find_one_and_update(
        {**saring, "sewa_sampai": {"$lt": now_iso()}},
        {"$set": {"klaim": new_id("klm"), "sewa_sampai": _nanti(SEWA)}},
        sort=[("coba_lagi_pada", 1)], return_document=ReturnDocument.AFTER)


async def _tutup(baris: Dict[str, Any], isi: Dict[str, Any]) -> bool:
    """Tulis hasil dan lepaskan baris, hanya bila baris masih dipegang pekerja ini dan statusnya belum berubah."""
    r = await db[KOLEKSI].update_one(
        {"_id": baris["_id"], "klaim": baris["klaim"], "status": baris["status"]},
        {"$set": {"klaim": "", "sewa_sampai": "", "diperbarui_pada": now_iso(), **isi}})
    return bool(r.matched_count)


async def _proses(cfg: Dict[str, Any], baris: Dict[str, Any]) -> str:
    """Kerjakan satu baris: "beres" | "gagal" | "putus"."""
    kerja = {"hapus": _hapus_satu, "terkirim": _kosongkan_satu}.get(baris["status"], _kirim_satu)
    try:
        await kerja(cfg, baris)
        return "beres"
    except awan.PenyimpananTakTerhubung as exc:
        if not exc.satu_berkas:   # bukan salah berkasnya: tidak dihitung sebagai percobaan
            await _tutup(baris, {"galat": SEBAB_PUTUS, "coba_lagi_pada": _nanti(60)})
            return "putus"
        sebab = SEBAB_TIDAK_SAMA
    except awan.TidakAda:
        sebab = SEBAB_TIDAK_SAMA
    except GagalBerkas as exc:
        sebab = str(exc)
    except Exception as exc:  # noqa: BLE001 — satu berkas bermasalah tidak menghentikan yang lain
        logger.warning("[berkas] satu berkas gagal diproses: %s", type(exc).__name__)
        sebab = SEBAB_LAIN
    n = int(baris.get("percobaan") or 0) + 1
    await _tutup(baris, {"galat": sebab, "percobaan": n, "coba_lagi_pada": _nanti(min(3600, 60 * 2 ** min(n, 6)))})
    return "gagal"


async def _kirim_satu(cfg: Dict[str, Any], baris: Dict[str, Any]) -> None:
    kunci = baris["_id"]
    lokal = await asyncio.to_thread(_baca_lokal, kunci)
    if lokal is None:
        return await _tanpa_salinan_server(cfg, baris)
    data, _ = lokal
    ukuran, md5 = len(data), awan.md5_hex(data)
    info = await awan.kepala(cfg, kunci)
    if not await awan.sama(cfg, kunci, info, ukuran, md5):
        if info:   # isi lain sudah ada di sana: disimpan dulu di `terhapus/`, tidak ditimpa begitu saja
            await awan.salin(cfg, kunci, awan.TERHAPUS + kunci)
        await awan.taruh(cfg, kunci, data, st.MIME_BY_EXT.get(st.ext_of(kunci), "application/octet-stream"))
        if not await awan.sama(cfg, kunci, await awan.kepala(cfg, kunci, pasti=True), ukuran, md5):
            raise GagalBerkas(SEBAB_TIDAK_SAMA)
    # Berkas yang ada di server hanya karena Cloudflare sempat putus dikosongkan otomatis sesudah terbukti sama.
    kosongkan = bool(baris.get("kosongkan")) or baris.get("asal") == "gagal_kirim"
    if not await _tutup(baris, {"status": "terkirim", "ukuran": ukuran, "md5": md5, "di_server": True, "galat": "",
                                "percobaan": 0, "kosongkan": kosongkan, "dikirim_pada": now_iso(),
                                "coba_lagi_pada": now_iso()}):
        # Pengguna menghapusnya selagi dikirim: kiriman yang baru mendarat ikut dihapus.
        await db[KOLEKSI].update_one({"_id": kunci, "status": "dihapus"}, {
            "$set": {"status": "hapus", "coba_lagi_pada": now_iso(), "sewa_sampai": ""}})


async def _tanpa_salinan_server(cfg: Dict[str, Any], baris: Dict[str, Any]) -> None:
    """Baris menunggu, tetapi berkasnya tidak ada di server: unggahan langsung yang catatannya terputus, atau berkas yang
    sudah dipindah sebelum basis data dipulihkan dari cadangan."""
    kunci = baris["_id"]
    info = await awan.kepala(cfg, kunci, pasti=True)
    if not info and await awan.kepala(cfg, awan.TERHAPUS + kunci, pasti=True):
        info = await awan.salin(cfg, awan.TERHAPUS + kunci, kunci)
    if info:
        etag_md5 = info.etag if re.fullmatch(r"[0-9a-f]{32}", info.etag) else awan.md5_hex(await awan.ambil(cfg, kunci))
        await _tutup(baris, {"status": "terkirim", "ukuran": info.ukuran, "md5": etag_md5, "di_server": False,
                             "kosongkan": False, "galat": "", "percobaan": 0, "dikirim_pada": now_iso()})
    elif baris.get("asal") == "langsung":
        # Unggahan yang prosesnya mati sebelum sampai: pengguna tidak pernah mendapat jawaban berhasil.
        await db[KOLEKSI].delete_one({"_id": kunci, "klaim": baris["klaim"], "status": "menunggu"})
    else:
        await _tutup(baris, {"status": "tidak_ada", "di_server": False, "kosongkan": False, "galat": SEBAB_TIDAK_ADA})


async def _kosongkan_satu(cfg: Dict[str, Any], baris: Dict[str, Any]) -> None:
    """Hapus salinan di server. Isi server dihitung ulang dan dicocokkan ke Cloudflare tepat sebelum dihapus."""
    kunci = baris["_id"]
    lokal = await asyncio.to_thread(_baca_lokal, kunci)
    if lokal is None:
        await _tutup(baris, {"di_server": False, "kosongkan": False, "galat": ""})
        return
    data, stat = lokal
    ukuran, md5 = len(data), awan.md5_hex(data)
    info = await awan.kepala(cfg, kunci, pasti=True)
    if await awan.sama(cfg, kunci, info, ukuran, md5):
        if await asyncio.to_thread(_hapus_lokal_bila_sama, kunci, stat):
            await _tutup(baris, {"di_server": False, "kosongkan": False, "galat": "", "percobaan": 0})
        else:
            await _tutup(baris, {"coba_lagi_pada": now_iso()})
    elif await awan.sama(cfg, kunci, info, int(baris.get("ukuran") or 0), str(baris.get("md5") or "")):
        await _tutup(baris, {"kosongkan": False, "galat": SEBAB_BERUBAH})
    else:   # hilang atau berbeda di Cloudflare: berkas server tidak disentuh, dikirim ulang
        await _tutup(baris, {"status": "menunggu", "galat": SEBAB_TIDAK_SAMA, "coba_lagi_pada": now_iso()})


async def _hapus_satu(cfg: Dict[str, Any], baris: Dict[str, Any]) -> None:
    """Arsipkan ke `terhapus/`, buang aslinya, baru hapus salinan di server. Mati di langkah mana pun, sisanya diulang."""
    kunci = baris["_id"]
    arsip = awan.TERHAPUS + kunci
    lokal = await asyncio.to_thread(_baca_lokal, kunci)
    info = await awan.kepala(cfg, kunci, pasti=True)
    ukuran, md5 = (len(lokal[0]), awan.md5_hex(lokal[0])) if lokal else (0, "")
    if lokal and _dipilih(cfg, baris.get("jenis") or "") and not await awan.sama(cfg, kunci, info, ukuran, md5):   # belum sempat terkirim: arsipnya dari server
        if not await awan.sama(cfg, arsip, await awan.kepala(cfg, arsip, pasti=True), ukuran, md5):
            await awan.taruh(cfg, arsip, lokal[0], st.MIME_BY_EXT.get(st.ext_of(kunci), "application/octet-stream"))
            if not await awan.sama(cfg, arsip, await awan.kepala(cfg, arsip, pasti=True), ukuran, md5):
                raise GagalBerkas(SEBAB_TIDAK_SAMA)
    elif info:
        await awan.salin(cfg, kunci, arsip)
    if not await db[KOLEKSI].find_one({"_id": kunci, "klaim": baris["klaim"], "status": "hapus"}, {"_id": 1}):
        return   # path ini baru saja dipakai lagi untuk unggahan lain: jangan sentuh berkas barunya
    if info:
        await awan.buang(cfg, kunci)
    if lokal:
        await asyncio.to_thread(_hapus_lokal_bila_sama, kunci, lokal[1])
    # G2-D — ukuran arsipnya dicatat (0 = memang tidak ada arsipnya): acuan saat bucket diganti dan yang lama tak terbaca.
    isi_arsip = await awan.kepala(cfg, arsip, pasti=True)
    await _tutup(baris, {"status": "dihapus", "dihapus_pada": now_iso(), "di_server": False, "galat": "", "percobaan": 0,
                         "ukuran": isi_arsip.ukuran if isi_arsip else 0,
                         "md5": isi_arsip.etag if isi_arsip and re.fullmatch(r"[0-9a-f]{32}", isi_arsip.etag) else ""})


def _siap(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Baris yang boleh dikerjakan sekarang. Saat dimatikan hanya penghapusan yang diteruskan."""
    pilihan: List[Dict[str, Any]] = [{"status": "hapus"}]
    if cfg.get("aktif"):
        jenis = {"$in": list(cfg.get("jenis") or [])}
        pilihan += [{"status": "menunggu", "jenis": jenis}, {"status": "terkirim", "kosongkan": True, "jenis": jenis}]
    return {"$or": pilihan, "coba_lagi_pada": {"$lte": now_iso()}}


_JALAN: Dict[str, bool] = {}
_TUGAS: set = set()


async def jalankan(batas_detik: float = 240.0, pekerja: int = 3) -> Dict[str, Any]:
    """Kerjakan antrean sampai habis, waktunya habis, atau Cloudflare putus. Aman dijalankan bersamaan dari proses lain."""
    if _JALAN.get("ya") or not await awan.pernah_dipakai():
        return {"beres": 0, "gagal": 0, "putus": False}
    _JALAN["ya"] = True
    hitung = {"beres": 0, "gagal": 0, "putus": 0}
    habis = time.monotonic() + batas_detik

    async def _satu_pekerja() -> None:
        while time.monotonic() < habis and not hitung["putus"]:
            cfg = await awan.pernah_dipakai()   # dibaca tiap putaran: dimatikan di tengah jalan langsung berhenti
            baris = await _klaim(_siap(cfg)) if cfg else None
            if not baris:
                return
            hitung[await _proses(cfg, baris)] += 1
    try:
        galat = [x for x in await asyncio.gather(*(_satu_pekerja() for _ in range(pekerja)), return_exceptions=True) if x]
        if galat:
            raise galat[0]
    finally:
        _JALAN.pop("ya", None)
        _PINDAI.clear()
    return {**hitung, "putus": bool(hitung["putus"])}


def jalankan_di_latar() -> None:
    """Dipakai tombol di layar: mulai sekarang tanpa menunggu jadwal berikutnya."""
    t = asyncio.create_task(jalankan(batas_detik=3600))
    _TUGAS.add(t)
    t.add_done_callback(_selesai)


def _selesai(t: "asyncio.Task") -> None:
    _TUGAS.discard(t)
    if not t.cancelled() and t.exception():
        logger.warning("[berkas] pemindahan berhenti: %s", type(t.exception()).__name__)


async def tunggu_latar() -> None:
    while _TUGAS:
        await asyncio.gather(*list(_TUGAS), return_exceptions=True)


# ═══ tombol di layar ════════════════════════════════════════════════════════════
_PINDAI: Dict[str, Any] = {}


def _pindai() -> List[Tuple[str, str, int]]:
    """(path, jenis, ukuran) semua berkas di server yang jenisnya boleh pindah."""
    dasar = Path(st.STORAGE_DIR).resolve()
    out: List[Tuple[str, str, int]] = []
    for folder, _, nama in os.walk(dasar):
        for n in nama:
            p = Path(folder) / n
            kunci = p.relative_to(dasar).as_posix()
            j = jenis_dari(kunci)
            if j and not n.startswith("."):
                try:
                    out.append((kunci, j.id, p.stat().st_size))
                except OSError:
                    continue
    return out


async def di_server(segar: bool = False) -> List[Tuple[str, str, int]]:
    if segar or time.monotonic() - _PINDAI.get("pada", -1e9) > 60:
        # Catatan dibaca lebih dulu daripada folder: berkas yang salinannya baru saja dihapus tidak terhitung "belum pindah".
        tercatat = {r["_id"] async for r in db[KOLEKSI].find({"$or": [
            {"di_server": True}, {"status": {"$in": ["menunggu", "hapus", "dihapus"]}}]}, {"_id": 1})}
        isi = await asyncio.to_thread(_pindai)
        belum: Dict[str, int] = {}
        for kunci, j, _ in isi:
            if kunci not in tercatat:
                belum[j] = belum.get(j, 0) + 1
        _PINDAI.update(isi=isi, belum=belum, pada=time.monotonic())
    return _PINDAI["isi"]


async def isi_antrean(jenis: List[str]) -> int:
    """Catat berkas lama di server untuk dipindahkan. Berkas yang sudah tercatat tidak dicatat dua kali; yang sempat gagal
    dicoba lagi sekarang. Mengembalikan jumlah baris yang kini menunggu."""
    kini = now_iso()
    ada = {r["_id"]: r async for r in db[KOLEKSI].find({}, {"status": 1, "di_server": 1})}
    perintah = []
    for kunci, j, ukuran in await di_server(segar=True):
        if j not in jenis:
            continue
        r = ada.get(kunci)
        if not r:
            perintah.append(UpdateOne({"_id": kunci}, {"$setOnInsert": {
                "path": kunci, "jenis": j, "ukuran": ukuran, "md5": "", "asal": "lama", "status": "menunggu",
                "di_server": True, "kosongkan": False, "percobaan": 0, "galat": "", "klaim": "", "sewa_sampai": "",
                "coba_lagi_pada": kini, "dibuat_pada": kini, "diperbarui_pada": kini}}, upsert=True))
        elif r["status"] == "tidak_ada":
            perintah.append(UpdateOne({"_id": kunci, "status": "tidak_ada"}, {"$set": {
                "status": "menunggu", "di_server": True, "galat": "", "coba_lagi_pada": kini}}))
        elif r["status"] == "terkirim" and not r.get("di_server"):   # muncul lagi di server, mis. dari cadangan
            perintah.append(UpdateOne({"_id": kunci, "status": "terkirim"}, {"$set": {"di_server": True}}))
    for i in range(0, len(perintah), 500):
        await db[KOLEKSI].bulk_write(perintah[i:i + 500], ordered=False)
    _PINDAI.clear()
    saring = {"status": "menunggu", "jenis": {"$in": jenis}}
    await db[KOLEKSI].update_many(saring, {"$set": {"coba_lagi_pada": kini}})
    return await db[KOLEKSI].count_documents(saring)


async def minta_kosongkan(jenis: List[str]) -> int:
    """Tandai salinan di server yang boleh dihapus: hanya yang sudah terkirim. Pengecekan akhirnya di `_kosongkan_satu`."""
    r = await db[KOLEKSI].update_many({"status": "terkirim", "di_server": True, "jenis": {"$in": jenis}},
                                      {"$set": {"kosongkan": True, "coba_lagi_pada": now_iso()}})
    return r.matched_count


async def ringkasan() -> Dict[str, Any]:
    """Angka untuk layar: per jenis, per keadaan, dan yang bermasalah beserta sebabnya."""
    per: Dict[str, Dict[str, int]] = {j: {"server": 0, "server_ukuran": 0, "belum_pindah": 0, "awan": 0, "awan_ukuran": 0} for j in SEMUA}
    isi = await di_server()
    for j, n in (_PINDAI.get("belum") or {}).items():
        per[j]["belum_pindah"] = n
    for _, j, ukuran in isi:
        per[j]["server"] += 1
        per[j]["server_ukuran"] += ukuran
    jumlah = {"menunggu": 0, "terkirim": 0, "di_server": 0, "di_server_ukuran": 0, "kosongkan": 0}
    async for g in db[KOLEKSI].aggregate([{"$group": {
            "_id": {"jenis": "$jenis", "status": "$status", "di_server": "$di_server", "kosongkan": "$kosongkan"},
            "n": {"$sum": 1}, "ukuran": {"$sum": "$ukuran"}}}]):
        k = g["_id"]
        if k.get("status") == "menunggu":
            jumlah["menunggu"] += g["n"]
        elif k.get("status") == "terkirim":
            jumlah["terkirim"] += g["n"]
            if k.get("jenis") in per:
                per[k["jenis"]]["awan"] += g["n"]
                per[k["jenis"]]["awan_ukuran"] += g["ukuran"]
            if k.get("di_server"):
                jumlah["di_server"] += g["n"]
                jumlah["di_server_ukuran"] += g["ukuran"]
                jumlah["kosongkan"] += g["n"] if k.get("kosongkan") else 0
    saring = {"galat": {"$nin": ["", None]}, "status": {"$in": ["menunggu", "terkirim", "tidak_ada"]}}
    # Dikelompokkan per jenis dan sebab. Nama berkas tidak dikirim: sebagian memuat nama orang atau pelanggan.
    gagal = [{"jenis": g["_id"].get("jenis"), "sebab": g["_id"].get("galat"), "jumlah": g["n"]} async for g in db[KOLEKSI].aggregate(
        [{"$match": saring}, {"$group": {"_id": {"jenis": "$jenis", "galat": "$galat"}, "n": {"$sum": 1}}}])]
    gagal.sort(key=lambda g: (-g["jumlah"], str(g["jenis"])))
    return {"per_jenis": per, "jumlah": jumlah, "gagal": gagal, "gagal_jumlah": sum(g["jumlah"] for g in gagal),
            "berjalan": bool(_JALAN.get("ya"))}


# ═══ tugas harian: isi `terhapus/` ══════════════════════════════════════════════
async def bersihkan_terhapus(hari: int) -> Dict[str, int]:
    """Buang isi `terhapus/` yang lewat masa simpan, dan kembalikan berkas yang catatannya berkata masih dipakai (basis
    data pernah dipulihkan dari cadangan). Bukti uang dan persetujuan, serta berkas tanpa catatan, tidak pernah dibuang."""
    cfg = await awan.pernah_dipakai()
    hasil = {"dibuang": 0, "dikembalikan": 0, "tanpa_catatan": 0}
    if not cfg:
        return hasil
    batas = (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat()
    isi = await awan.daftar(cfg, awan.TERHAPUS)
    for k in sorted(isi):
        kunci = k[len(awan.TERHAPUS):]
        baris = await db[KOLEKSI].find_one({"_id": kunci})
        if not baris:
            hasil["tanpa_catatan"] += 1
        elif baris["status"] == "terkirim" and not await awan.kepala(cfg, kunci, pasti=True):
            if await asyncio.to_thread(st._abs_path(kunci).is_file):
                continue   # masih ada di server; tombol pindahkan mengirimnya lagi
            await awan.salin(cfg, k, kunci)
            hasil["dikembalikan"] += 1
    async for baris in db[KOLEKSI].find({
            "status": "dihapus", "dihapus_pada": {"$lt": batas}, "jenis": {"$nin": list(SIMPAN_TERUS)}}):
        kunci = baris["_id"]
        if await awan.kepala(cfg, kunci, pasti=True):   # kiriman yang mendarat sesudah dihapus: lewat `terhapus/` dulu
            await db[KOLEKSI].update_one({"_id": kunci, "status": "dihapus"}, {
                "$set": {"status": "hapus", "coba_lagi_pada": now_iso(), "sewa_sampai": ""}})
            continue
        await awan.buang(cfg, awan.TERHAPUS + kunci)
        await db[KOLEKSI].delete_one({"_id": kunci, "status": "dihapus"})
        hasil["dibuang"] += 1
    return hasil
