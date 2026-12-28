"""Kotak Kerja (G8-B): satu daftar pekerjaan untuk satu orang, apa pun asalnya.

Tidak ada antrean baru di sini. Isinya disusun dari yang sudah ada — tugas (`todo_service`), antrean Meja Saya
(`role_desk_service`), dan meja kerja peran itu sendiri (Keuangan, Admin Sales, MD, Gudang, Sample) — lalu baris yang kunci
pekerjaannya sama (`kunci_kerja`) digabung: tugas menang atas antrean, antrean atas meja peran, meja peran atas notifikasi giliran.
Pekerjaan yang sudah diambil rekan tampil satu baris bertulisan "Sedang dikerjakan <nama>".

* `giliran` — menunggu saya. Meja peran yang punya layar sendiri diringkas satu baris per antrean supaya daftar ini lengkap
  tanpa menyalin barisnya.
* `minta`   — tugas yang saya berikan atau teruskan, dan pesanan saya yang menunggu orang lain.
Tab "Tim saya" dan "Selesai" = daftar tugas berhalaman (`GET /api/todo/tasks?tampil=tim|selesai`).
Membaca notifikasi tidak mengosongkan daftar ini: pekerjaan hilang hanya bila pekerjaannya selesai.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from db import db
from services import kunci_kerja as kk, todo_service as td

log = logging.getLogger("kotak_kerja")

GILIRAN, MINTA = "giliran", "minta"
TAB = (GILIRAN, MINTA)
#: Antrean Meja Saya yang isinya menunggu ORANG LAIN: tempatnya di "Saya minta".
MENUNGGU_ORANG_LAIN = ("so_menunggu", "sampel_saya")
#: Siapa mewakili pekerjaan yang sama, dari yang menang. Antrean lain di antara "po_terima" dan "tugas_wms".
_URUTAN = {"tugas_saya": 0, "tugas_wms": 2, "giliran_saya": 4}
_ANTREAN, _MEJA = 1, 3
#: Meja peran yang lebih lama dari ini menyusul (`meja_menyusul`), supaya daftarnya sendiri tidak ikut menunggu.
SABAR_MEJA = 0.7
#: Ringkasan meja peran satu akun dipakai ulang selama ini (detik); yang lebih tua (sampai `USANG_MEJA`) tetap tampil selagi yang
#: baru dihitung.
UMUR_MEJA = 30.0
USANG_MEJA = 600.0
_BATAS = 200
PemuatMeja = Callable[[], Awaitable[Optional[Dict[str, Any]]]]


async def _tugas_diminta(actor: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    from services.role_desk_service import baris_tugas
    from services.work_desk_service import _ent_q, _queue
    uid = str(actor.get("id") or "")
    q = {"$and": [await td.saring_pt(actor, _ent_q(scope)), td.klausa_tampil(actor, "dibuat", tim_ids=None, view_team=False), {"status": {"$in": list(td.AKTIF)}},
                  {"$nor": [td.klausa_kembali(uid)]}]}   # yang kembali kepadanya ada di Giliran saya
    docs = await db.todo_tasks.find(q, {"_id": 0}).sort([("due_sort", 1), ("priority_rank", 1), ("created_at", 1)]).to_list(_BATAS)
    out = _queue("tugas_minta", "Tugas yang saya berikan", "", baris_tugas(await td.tandai_penerima(docs), uid, tab=MINTA),
                 action_label="Buka", owner="me", value_kind="count", value_label="Tugas")
    return {**out, "count": await db.todo_tasks.count_documents(q)} if len(docs) == _BATAS else out


async def _bertugas(actor: Dict[str, Any], queues: List[Dict[str, Any]]) -> Tuple[kk.Kumpulan, kk.Kumpulan]:
    """Pekerjaan di `queues` yang punya tugas otomatis berjalan: (ada di "Tugas saya", juga yang di luar baris yang tampil;
    sedang dikerjakan orang lain → namanya)."""
    ids = kk.id_dokumen([q for q in queues if q["id"] != "tugas_saya"])
    saya, rekan = kk.Kumpulan(), kk.Kumpulan()
    if not ids:
        return saya, rekan
    uid, tim = str(actor.get("id") or ""), await td.tugas_tim_giliran(actor)
    punya_daftar = any(q["id"] == "tugas_saya" for q in queues)
    async for t in db.todo_tasks.find({"doc_ref.id": {"$in": ids}, "source": td.OTOMATIS, "status": {"$in": list(td.AKTIF)}}, {
            "_id": 0, "doc_ref": 1, "aturan": 1, "gudang_id": 1, "assignee_id": 1, "assignee_name": 1, "tim_izin": 1, "tim_gudang_id": 1}):
        pemegang = t.get("assignee_id") or ""
        if pemegang and pemegang != uid:
            rekan.tambah(kk.tugas(t), t.get("assignee_name") or "orang lain")
        elif punya_daftar and (pemegang or td.cocok_tim(tim, t)):
            saya.tambah(kk.tugas(t))
    return saya, rekan


def satukan(queues: List[Dict[str, Any]], meja: List[Dict[str, Any]], rekan: Optional[kk.Kumpulan] = None,
            saya: Optional[kk.Kumpulan] = None) -> List[Dict[str, Any]]:
    """Satu pekerjaan satu baris: hanya baris berkunci sama (`kunci_kerja`) yang digabung. `meja` = antrean meja peran (barisnya
    tidak ikut tampil, tetapi pekerjaannya sudah terwakili); `rekan`, `saya` = `_bertugas`."""
    rekan, saya = rekan or kk.Kumpulan(), saya or kk.Kumpulan()
    urut = sorted([(_URUTAN.get(q["id"], _ANTREAN), i, q) for i, q in enumerate(queues)] + [(_MEJA, -1, q) for q in meja],
                  key=lambda x: x[:2])
    sudah = kk.Kumpulan()
    hasil: Dict[int, Dict[str, Any]] = {}
    for tahap, i, q in urut:
        tampil, baru = [], []
        for r in q.get("rows") or []:
            kunci = kk.wakil(q["id"], r)
            if kunci and tahap and (kunci[0] in sudah or kunci[0] in saya):
                continue
            nama = rekan.cari(kunci[0]) if kunci and tahap else None
            if nama and tahap != _MEJA:   # satu baris saja, walau antreannya memuat satu baris per barang
                r, kunci = {**r, "badge": f"Sedang dikerjakan {nama}", "action": "Lihat", "dikerjakan": nama}, kunci[:1]
                sudah.tambah(kunci[0])
            baru += kunci
            tampil.append(r)
        for k in baru:   # sesudah antreannya habis: baris per barang dalam satu antrean tidak saling menyembunyikan
            sudah.tambah(k)
        n = len(q.get("rows") or []) - len(tampil)
        tampil = tampil[:_BATAS]
        hasil[i] = {**q, "rows": tampil, "count": q["count"] - n, "shown": len(tampil)} if i >= 0 else q
    return [hasil[i] for i in range(len(queues))]


def ringkas_meja(view: str, judul: str, queues: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Satu baris per antrean berisi dari meja peran itu; menekannya membuka mejanya."""
    from services.work_desk_service import _queue, _row
    isi = [q for q in queues if int(q.get("count") or len(q.get("rows") or []))]
    rows = [_row(ref_type="meja", ref_id=f"{view}:{q['id']}", number=judul, title=str(q.get("label") or ""),
                 subtitle=f"{int(q.get('count') or len(q.get('rows') or []))} menunggu", age_days=int(q.get("oldest_age_days") or 0),
                 action="Buka meja", extra={"link": view, "jumlah": int(q.get("count") or len(q.get("rows") or []))}) for q in isi]
    return _queue(f"meja:{view}", judul, "", rows, action_label="Buka meja", owner="me", value_kind="count", value_label="Antrean")


class _Meja:
    """Meja peran memuat puluhan antrean. Permintaan yang sama memakai pemuatan yang masih berjalan, atau hasilnya selama
    `UMUR_MEJA`; layar yang sering disegarkan tidak menghitung ulang semuanya."""

    def __init__(self) -> None:
        self.mulai = self.jadi = 0.0
        self.kerja: Optional["asyncio.Task[Any]"] = None
        self.isi: Optional[Dict[str, Any]] = None

    async def muat(self, muat: PemuatMeja, sabar: Optional[float]) -> Tuple[Dict[str, Any], bool]:
        """(isi meja, masih dihitung)."""
        kini = time.monotonic()
        if self.kerja and self.kerja.done() and (self.isi is None or kini - self.mulai > UMUR_MEJA):
            self.kerja = None
        if not self.kerja:
            self.mulai, self.kerja = kini, asyncio.get_running_loop().create_task(self._hitung(muat))
        selesai, _ = await asyncio.wait({self.kerja}, timeout=sabar)
        if selesai:
            return await self.kerja, False
        return (self.isi or {} if time.monotonic() - self.jadi < USANG_MEJA else {}), True

    async def _hitung(self, muat: PemuatMeja) -> Dict[str, Any]:
        self.isi = None if time.monotonic() - self.jadi > USANG_MEJA else self.isi
        try:
            isi = await muat() or {}
        except Exception:
            self.isi = None
            raise
        self.isi, self.jadi = isi, time.monotonic()
        return isi


_MEJA_DIMUAT: Dict[Tuple[Any, ...], _Meja] = {}


def _meja(kunci: Tuple[Any, ...]) -> _Meja:
    kini = time.monotonic()
    for k in [k for k, m in _MEJA_DIMUAT.items() if kini - m.mulai > USANG_MEJA and (not m.kerja or m.kerja.done())]:
        del _MEJA_DIMUAT[k]
    return _MEJA_DIMUAT.setdefault(kunci, _Meja())


async def susun(actor: Dict[str, Any], perms: Dict[str, Any], scope: Dict[str, Any], ids: List[str], tab: str,
                muat_meja: Optional[PemuatMeja] = None, *, tunggu_meja: bool = False, lokasi: str = "") -> Dict[str, Any]:
    """`muat_meja` = pemuat meja kerja peran ini (`{view, judul, queues}`), dijalankan bersamaan; gagalnya dilaporkan di `catatan`.
    Meja yang belum selesai sesudah `SABAR_MEJA` ditandai `meja_menyusul` (isinya yang terakhir diketahui, bila ada): layar meminta
    lagi dengan `tunggu_meja`."""
    from services import role_desk_service as rdesk, work_desk_service as desks
    catatan: List[str] = []
    menyusul = False

    async def meja() -> Dict[str, Any]:
        nonlocal menyusul
        if not muat_meja or tab != GILIRAN:
            return {}
        try:
            isi, menyusul = await _meja((actor.get("id"), actor.get("role"), repr(scope), tuple(ids), lokasi)).muat(
                muat_meja, None if tunggu_meja else SABAR_MEJA)
            return isi
        except Exception as exc:  # noqa: BLE001 — daftar lainnya tetap tampil; pemakai diberi tahu bagian yang kurang
            log.exception("[kotak_kerja] meja peran gagal dimuat: %s", exc)
            catatan.append("Antrean meja kerja Anda belum termuat. Buka mejanya langsung, atau muat ulang.")
        return {}

    jenis, sumber = rdesk.rencana_meja(actor, perms)
    if not jenis:
        jenis, sumber = rdesk.RAKIT, ("tugas",)
    if tab == MINTA:
        sumber = tuple(s for s in sumber if s == "pesanan_saya")
    rd, m = await asyncio.gather(rdesk.role_desk(jenis, actor, scope, ids, perms, sumber), meja())
    milik = [q for q in rd["queues"] if (q["id"] in MENUNGGU_ORANG_LAIN) == (tab == MINTA)]
    if tab == MINTA:
        queues = [await _tugas_diminta(actor, scope), *milik]
    else:
        antre_meja = m.get("queues") or []
        saya, rekan = await _bertugas(actor, milik)
        queues = satukan(milik, antre_meja, rekan, saya) + ([ringkas_meja(m["view"], m["judul"], antre_meja)] if m else [])
    return await desks.cap_warna_umur({"tab": tab, "queues": queues, "count": sum(q["count"] for q in queues), "catatan": catatan,
                                       "meja_menyusul": menyusul})
