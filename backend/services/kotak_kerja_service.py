"""Kotak Kerja (G8-B): satu daftar pekerjaan untuk satu orang, apa pun asalnya.

Tidak ada antrean baru di sini. Isinya disusun dari yang sudah ada — tugas (`todo_service`), antrean Meja Saya
(`role_desk_service`), dan meja kerja peran itu sendiri (Keuangan, Admin Sales, MD, Gudang, Sample) — lalu yang membicarakan
pekerjaan yang sama digabung: tugas menang atas baris antrean, baris antrean menang atas notifikasi giliran.

* `giliran` — menunggu saya. Meja peran yang punya layar sendiri diringkas satu baris per antrean supaya daftar ini lengkap
  tanpa menyalin barisnya.
* `minta`   — tugas yang saya berikan atau teruskan, dan pesanan saya yang menunggu orang lain.
Tab "Tim saya" dan "Selesai" = daftar tugas berhalaman (`GET /api/todo/tasks?tampil=tim|selesai`).
Membaca notifikasi tidak mengosongkan daftar ini: pekerjaan hilang hanya bila pekerjaannya selesai.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

from db import db
from services import todo_service as td

log = logging.getLogger("kotak_kerja")

GILIRAN, MINTA = "giliran", "minta"
TAB = (GILIRAN, MINTA)
#: Antrean Meja Saya yang isinya menunggu ORANG LAIN: tempatnya di "Saya minta".
MENUNGGU_ORANG_LAIN = ("so_menunggu", "sampel_saya")
#: Status tugas gudang yang pekerjaannya sudah diwakili tugas "ambil barang".
_BELUM_DIAMBIL = ("created", "picking")
#: Tugas gudang per barang yang pekerjaannya sudah diwakili baris "PO menunggu penerimaan".
_BELUM_DITERIMA = ("created", "receiving")
_BATAS = 200


async def _tugas_diminta(actor: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    from services.role_desk_service import baris_tugas
    from services.work_desk_service import _ent_q, _queue
    uid = str(actor.get("id") or "")
    q = {"$and": [await td.saring_pt(actor, _ent_q(scope)), td.klausa_tampil(actor, "dibuat", tim_ids=None, view_team=False), {"status": {"$in": list(td.AKTIF)}},
                  {"$nor": [td.klausa_kembali(uid)]}]}   # yang kembali kepadanya ada di Giliran saya
    docs = await db.todo_tasks.find(q, {"_id": 0}).sort([("due_sort", 1), ("priority_rank", 1), ("created_at", 1)]).to_list(_BATAS)
    out = _queue("tugas_minta", "Tugas yang saya berikan", "", baris_tugas(docs, uid, tab=MINTA),
                 action_label="Buka", owner="me", value_kind="count", value_label="Tugas")
    return {**out, "count": await db.todo_tasks.count_documents(q)} if len(docs) == _BATAS else out


def _buang(q: Dict[str, Any], cocok: Callable[[Dict[str, Any]], bool]) -> Dict[str, Any]:
    baris = [r for r in q["rows"] if not cocok(r)]
    n = len(q["rows"]) - len(baris)
    return {**q, "rows": baris, "count": q["count"] - n, "shown": len(baris)} if n else q


def satukan(queues: List[Dict[str, Any]], meja: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Satu pekerjaan satu baris. `meja` = antrean meja peran (barisnya tidak ikut tampil, tetapi pekerjaannya sudah terwakili)."""
    tugas = [r for q in queues if q["id"] == "tugas_saya" for r in q["rows"] if (r.get("doc_ref") or {}).get("id")]
    dok_tugas = {r["doc_ref"]["id"] for r in tugas}
    ambil = {(r["doc_ref"]["id"], r.get("gudang_id") or "") for r in tugas if r.get("aturan") == "ambil_barang"}
    periksa = {r["doc_ref"]["id"] for r in tugas if r.get("aturan") == "retur_diperiksa"}
    po = {r["ref_id"] for q in queues if q["id"] == "po_terima" for r in q["rows"]}
    terwakili = dok_tugas | {str(r.get("ref_id")) for q in meja for r in q.get("rows") or []}
    out = []
    for q in queues:
        if q["id"] == "giliran_saya":
            q = _buang(q, lambda r: r["ref_id"] in terwakili)
        elif q["id"] == "tugas_wms":
            q = _buang(q, lambda r: (r.get("status") in _BELUM_DIAMBIL and (r.get("order_id") or "", r.get("warehouse_id") or "") in ambil)
                       or (r.get("status") in _BELUM_DITERIMA and r.get("po_id") in po))
        elif q["id"] == "retur_terima_qc":
            q = _buang(q, lambda r: r["ref_id"] in periksa)
        out.append(q)
    return out


def ringkas_meja(view: str, judul: str, queues: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Satu baris per antrean berisi dari meja peran itu; menekannya membuka mejanya."""
    from services.work_desk_service import _queue, _row
    isi = [q for q in queues if int(q.get("count") or len(q.get("rows") or []))]
    rows = [_row(ref_type="meja", ref_id=f"{view}:{q['id']}", number=judul, title=str(q.get("label") or ""),
                 subtitle=f"{int(q.get('count') or len(q.get('rows') or []))} menunggu", age_days=int(q.get("oldest_age_days") or 0),
                 action="Buka meja", extra={"link": view, "jumlah": int(q.get("count") or len(q.get("rows") or []))}) for q in isi]
    return _queue(f"meja:{view}", judul, "", rows, action_label="Buka meja", owner="me", value_kind="count", value_label="Antrean")


async def susun(actor: Dict[str, Any], perms: Dict[str, Any], scope: Dict[str, Any], ids: List[str], tab: str,
                muat_meja: Optional[Callable[[], Awaitable[Optional[Dict[str, Any]]]]] = None) -> Dict[str, Any]:
    """`muat_meja` = pemuat meja kerja peran ini (`{view, judul, queues}`), dijalankan bersamaan; gagalnya dilaporkan di `catatan`."""
    from services import role_desk_service as rdesk, work_desk_service as desks
    catatan: List[str] = []

    async def meja() -> Dict[str, Any]:
        try:
            return (await muat_meja() if muat_meja and tab == GILIRAN else None) or {}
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
        queues = satukan(milik, antre_meja) + ([ringkas_meja(m["view"], m["judul"], antre_meja)] if m else [])
    return await desks.cap_warna_umur({"tab": tab, "queues": queues, "count": sum(q["count"] for q in queues), "catatan": catatan})
