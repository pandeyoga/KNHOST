"""Obrolan Kotak Kerja (G8-B): satu bentuk pesan untuk dokumen, tugas, dan kanal tim.

Koleksi `kerja_pesan`, satu baris per pesan: ruangnya (`ruang_tipe` = `tugas` | `kanal` | jenis dokumen, `ruang_id`), teks,
orang yang disebut, dan berkasnya (gambar/PDF ≤ 10 MB, penyimpanan yang sama dengan lampiran lain).

* Pagar ada di pintunya (`routers/kerja._ruang`): siapa yang boleh membuka dokumen, tugas, atau kanalnya. Berkas memakai pagar
  yang sama.
* Yang disebut harus boleh membuka ruangnya. Menyebut orang di obrolan tugas membuatnya ikut memantau tugas itu.
* Notifikasi tidak menyalin isi pesan: kotak masuk dan WhatsApp tidak berpagar dokumen.
* Komentar tugas lama (`todo_tasks.comments`) tetap terbaca di obrolannya; tidak dipindahkan.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, UploadFile

from core_utils import new_id, now_iso
from db import db
from services import storage_service as storage

log = logging.getLogger("obrolan")

TUGAS, KANAL = "tugas", "kanal"
BATAS_TEKS, BATAS_BERKAS, BATAS_HALAMAN = 2000, 5, 50


def _gagal(kode: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


def tampil(p: Dict[str, Any], uid: str = "") -> Dict[str, Any]:
    hapus = bool(p.get("dihapus_at"))
    return {"id": p["id"], "by_id": p.get("by_id", ""), "by_name": p.get("by_name", ""), "at": p.get("at", ""),
            "teks": "" if hapus else p.get("teks", ""), "dihapus": hapus, "milik_saya": bool(uid) and p.get("by_id") == uid,
            "sebut": [] if hapus else p.get("sebut") or [],
            "berkas": [] if hapus else [{k: b.get(k) for k in ("id", "filename", "size", "content_type")} for b in p.get("berkas") or []]}


async def daftar(ruang: Dict[str, Any], uid: str, sebelum: str = "", batas: int = BATAS_HALAMAN) -> Dict[str, Any]:
    """Halaman terbaru, urut waktu naik. `sebelum` = waktu pesan teratas yang sudah tampil."""
    q: Dict[str, Any] = {"ruang_tipe": ruang["tipe"], "ruang_id": ruang["id"], **({"at": {"$lt": sebelum}} if sebelum else {})}
    baris = await db.kerja_pesan.find(q, {"_id": 0}).sort("at", -1).limit(batas + 1).to_list(batas + 1)
    lagi = len(baris) > batas
    items = [tampil(p, uid) for p in reversed(baris[:batas])]
    if ruang["tipe"] == TUGAS and not lagi:   # komentar tugas dari sebelum obrolan ada
        lama = [{**tampil({**k, "teks": k.get("text", "")}, uid), "milik_saya": False} for k in ruang["isi"].get("comments") or []
                if not sebelum or str(k.get("at") or "") < sebelum]
        items = sorted([*lama, *items], key=lambda x: x["at"])
    return {"items": items, "masih_ada": lagi, "judul": ruang["judul"]}


async def boleh_ikut(orang: Dict[str, Any], ruang: Dict[str, Any]) -> bool:
    """Orang ini boleh membuka ruangnya (atau, untuk tugas, boleh diajak memantau)."""
    from services import dokumen_kerja as dk, kanal_service, todo_service as td
    if ruang["tipe"] == KANAL:
        return await kanal_service.anggota(orang, ruang["isi"])
    if ruang["tipe"] == TUGAS:
        if await td.alasan_bukan_penerima(orang, ruang["entity_id"]):
            return False
        return await td.boleh_dokumennya(orang, await td.tautan(ruang["isi"]))
    return await dk.boleh_lihat(orang, ruang["tipe"], ruang["isi"])


async def orang_ruang(ruang: Dict[str, Any], uid: str, cari: str = "", batas: int = 20) -> List[Dict[str, str]]:
    """Yang bisa disebut di ruang ini, urut nama."""
    cari = cari.strip().lower()
    out: List[Dict[str, str]] = []
    async for u in db.users.find({"status": "active", "id": {"$ne": uid}}, {"_id": 0, "password_hash": 0}).sort("name", 1):
        if (not cari or cari in str(u.get("name") or "").lower()) and await boleh_ikut(u, ruang):
            out.append({"id": u["id"], "name": u.get("name") or ""})
            if len(out) >= batas:
                break
    return out


async def _simpan_berkas(berkas: List[UploadFile], oleh: str) -> List[Dict[str, Any]]:
    """Semua berkas diperiksa sebelum satu pun disimpan."""
    berkas = [b for b in berkas if b and b.filename]
    if len(berkas) > BATAS_BERKAS:
        raise _gagal(422, f"Paling banyak {BATAS_BERKAS} berkas per pesan.")
    siap = []
    for b in berkas:
        data = await b.read(storage.MAX_FILE_BYTES + 1)
        try:
            siap.append((b.filename, storage.validate_upload(b.filename, b.content_type, len(data), data[:16]), data))
        except ValueError as exc:
            raise _gagal(422, f"{b.filename}: {exc}") from exc
    out = []
    for nama, jenis, data in siap:
        jalur = storage.build_path("obrolan", storage.ext_of(nama) or "bin")
        await storage.put_object(jalur, data, jenis)
        out.append({"id": new_id("att"), "filename": nama, "path": jalur, "size": len(data), "content_type": jenis,
                    "uploaded_by": oleh, "uploaded_at": now_iso(), "is_deleted": False})
    return out


async def kirim(ruang: Dict[str, Any], actor: Dict[str, Any], teks: str, sebut: List[str], berkas: List[UploadFile]) -> Dict[str, Any]:
    if ruang["tipe"] == KANAL and ruang["isi"].get("arsip"):
        raise _gagal(409, "Kanal ini sudah diarsipkan. Pesannya masih bisa dibaca, tetapi tidak bisa ditambah.")
    teks = str(teks or "").strip()
    if len(teks) > BATAS_TEKS:
        raise _gagal(422, f"Pesan maksimal {BATAS_TEKS} huruf.")
    if not teks and not any(b and b.filename for b in berkas):
        raise _gagal(422, "Tulis pesannya, atau lampirkan berkas.")
    disebut = []
    for uid in [i for i in dict.fromkeys(str(x) for x in sebut or []) if i and i != actor["id"]][:20]:
        u = await db.users.find_one({"id": uid, "status": "active"}, {"_id": 0})
        if not u or not await boleh_ikut(u, ruang):
            raise _gagal(422, f"{(u or {}).get('name') or 'Orang itu'} tidak bisa membuka {ruang['sebutan']} ini, jadi tidak bisa disebut.")
        disebut.append({"id": u["id"], "name": u.get("name") or ""})
    p = {"id": new_id("kps"), "ruang_tipe": ruang["tipe"], "ruang_id": ruang["id"], "entity_id": ruang["entity_id"], "teks": teks,
         "sebut": disebut, "berkas": await _simpan_berkas(berkas, actor.get("name", "")), "by_id": actor["id"],
         "by_name": actor.get("name", ""), "at": now_iso()}
    await db.kerja_pesan.insert_one(dict(p))
    if ruang["tipe"] == TUGAS:
        ikut = [x["id"] for x in disebut]
        await db.todo_tasks.update_one({"id": ruang["id"]}, {
            "$inc": {"jumlah_pesan": 1}, **({"$addToSet": {"penonton_ids": {"$each": ikut}}} if ikut else {})})
    elif ruang["tipe"] == KANAL:
        await db.kerja_kanal.update_one({"id": ruang["id"]}, {"$set": {"pesan_terakhir_at": p["at"]}})
    await _beri_tahu(ruang, p, actor)
    return tampil(p, actor["id"])


async def _beri_tahu(ruang: Dict[str, Any], p: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Yang disebut, lalu (di obrolan tugas) pelaksana, pemberi, dan yang meneruskannya. Tanpa isi pesan."""
    from entity_scope import penugasan_pt
    from services import notification_service as ns
    dokumen = ruang["tipe"] not in (TUGAS, KANAL)
    alamat = {"link": "doc-trace" if dokumen else "my-desk", "entity_id": ruang["entity_id"]}
    if dokumen:
        alamat.update(doc_type=ruang["tipe"], doc_id=ruang["id"])
    oleh = actor.get("name") or "Seseorang"
    try:
        for x in p["sebut"]:   # ia bisa membuka ruangnya dari PT lain (sopirnya, petugas gudangnya): kabarnya tampil di semua PT-nya
            orang = await db.users.find_one({"id": x["id"]}, {"_id": 0}) or {}
            alamat["entity_id"] = ruang["entity_id"] if ruang["entity_id"] in await penugasan_pt(orang) else ""
            await ns.create_notification(notif_type="obrolan_sebut", title=f"{oleh} menyebut Anda di {ruang['judul']}"[:140],
                                         body="Buka obrolannya untuk membaca dan membalas.", recipient_role="", recipient_user=x["id"],
                                         ref=f"obrolan:{ruang['tipe']}:{ruang['id']}:{x['id']}", **alamat)
        alamat["entity_id"] = ruang["entity_id"]
        if ruang["tipe"] == TUGAS:
            t = ruang["isi"]
            sudah = {actor["id"], *(x["id"] for x in p["sebut"])}
            for uid in dict.fromkeys([t.get("assignee_id"), t.get("created_by_id"), *(t.get("delegasi_ids") or [])]):
                if uid and uid not in sudah:
                    await ns.create_notification(notif_type="todo_kabar", title=f"Pesan baru di tugas: {t['title']}"[:140],
                                                 body=f"{oleh} menulis di obrolan tugas ini.", recipient_role="", recipient_user=uid,
                                                 ref=f"todo_pesan:{t['id']}:{uid}", **alamat)
    except Exception as exc:  # noqa: BLE001 — pesannya sudah terkirim; notifikasi hanya kabar
        log.warning("[obrolan] notifikasi pesan %s gagal: %s", p["id"], exc)


async def hapus(p: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    if p.get("by_id") != actor["id"]:
        raise _gagal(403, "Hanya penulisnya yang menghapus pesan.")
    at = now_iso()
    await db.kerja_pesan.update_one({"id": p["id"], "dihapus_at": {"$exists": False}}, {"$set": {"dihapus_at": at}})
    return tampil({**p, "dihapus_at": at}, actor["id"])
