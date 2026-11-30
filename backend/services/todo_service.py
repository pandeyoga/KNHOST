"""G4-E (N5-1; permintaan pemilik 29 Nov, keputusan O4-2…O4-4) — TUGAS manual & berulang per staf.

Koleksi `todo_tasks` (per PT, SCOPED; id `tdo_…`): judul, catatan, tenggat, prioritas, pelaksana, pemberi tugas, tautan
dokumen, status (`terbuka` → `selesai` | `batal`; tugas "perlu diperiksa" → `menunggu_periksa` dulu), komentar. Wewenang:

  * `task.view`            — melihat & menyelesaikan tugas yang ditugaskan kepada saya / saya buat, berkomentar;
  * `task.create`          — membuat tugas untuk DIRI SENDIRI;
  * `task.assign`          — menugaskan ke ORANG LAIN (akun aktif yang ditugaskan di PT tugas DAN memegang `task.view`);
  * `task.view_team`       — melihat tugas orang lain dalam cakupan data peran (`data_scope`: tim / semua);
  * `task.template_manage` — templat berulang (lihat bagian bawah berkas).
Tidak ada cek nama peran. Selesai dicentang pelaksana (O4-3 usul "dipilih per tugas"): tugas bertanda `perlu_periksa`
menunggu pemberi tugas menyetujui atau mengembalikan. Lewat tenggat diberitahukan ke pemberi tugas satu kali
(`tugas.lewat_tenggat_beri_tahu`). Tugas tidak menyimpan angka uang; judul tugas otomatis (templat) diisi orang, bukan sistem.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db

logger = logging.getLogger(__name__)

STATUS_TERBUKA, STATUS_PERIKSA, STATUS_SELESAI, STATUS_BATAL = "terbuka", "menunggu_periksa", "selesai", "batal"
STATUS = (STATUS_TERBUKA, STATUS_PERIKSA, STATUS_SELESAI, STATUS_BATAL)
AKTIF = (STATUS_TERBUKA, STATUS_PERIKSA)
PRIORITAS = {"tinggi": 0, "normal": 1, "rendah": 2}
SORT_BOLEH = ("due_sort", "created_at", "priority_rank", "title", "status", "assignee_name")
TAMPIL = ("saya", "dibuat", "tim")
BATAS_JUDUL, BATAS_CATATAN, BATAS_KOMENTAR = 200, 2000, 1000


def _gagal(kode: int, pesan: str) -> HTTPException:
    return HTTPException(status_code=kode, detail=pesan)


async def tenggat_bawaan(entity_id: str) -> int:
    from config_registry import default_of
    from services.nilai_pengaturan import nilai
    try:
        return int(await nilai("tugas.tenggat_bawaan_hari", entity_id))
    except (TypeError, ValueError):
        return int(default_of("tugas.tenggat_bawaan_hari"))


def hari_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()


def _tgl(v: Any, label: str = "Tenggat") -> str:
    s = str(v or "").strip()
    if not s:
        return ""
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        raise _gagal(422, f"{label} harus berformat tanggal YYYY-MM-DD.")


def _teks(v: Any, batas: int, label: str, wajib: bool = False) -> str:
    s = str(v or "").strip()
    if wajib and not s:
        raise _gagal(422, f"{label} wajib diisi.")
    if len(s) > batas:
        raise _gagal(422, f"{label} maksimal {batas} huruf.")
    return s


def tampil(d: Dict[str, Any], *, hari: Optional[str] = None, detail: bool = False) -> Dict[str, Any]:
    """Bentuk baris untuk layar: tanda `lewat_tenggat` dihitung dari tanggal buku WIB (bukan disimpan)."""
    out = safe_doc(dict(d))
    hari = hari or hari_ini()
    out["lewat_tenggat"] = bool(out.get("due_date") and out.get("status") in AKTIF and out["due_date"] < hari)
    out["jumlah_komentar"] = len(out.get("comments") or [])
    if not detail:
        out.pop("comments", None)
    out.pop("due_sort", None)
    out.pop("priority_rank", None)
    return out


#: Tinjauan akhir G4 Tugas I-3/M-10 — SATU aturan "akun boleh menerima tugas di PT ini", dipakai pemilih orang
#: (`GET /api/todo/people`), buat & tugaskan (`_penerima`), dan templat berulang (target akun saat disimpan; semua
#: target saat tugas dilahirkan). Kode → (pesan penolakan, alasan singkat untuk catatan templat).
BUKAN_PENERIMA = {
    "tidak_aktif": ("Penerima tugas tidak ditemukan atau tidak aktif.", "tidak aktif"),
    "bukan_pt": ("Penerima tugas tidak ditugaskan di PT ini.", "tidak ditugaskan di PT ini"),
    "tanpa_izin": ("{nama} tidak punya izin Lihat tugas, jadi tugas ini tidak akan terlihat olehnya. Tambahkan izin "
                   "Lihat tugas di Peran & Hak Akses, atau pilih orang lain.", "tanpa izin Lihat tugas"),
}


async def alasan_bukan_penerima(u: Optional[Dict[str, Any]], entity_id: str) -> str:
    """'' bila akun boleh menerima tugas di PT `entity_id`; selain itu kode `BUKAN_PENERIMA`. Syarat: akun aktif,
    ditugaskan di PT itu (`entity_scope.allowed_entities_for` — termasuk peran lintas PT), dan memegang izin `task.view`
    (dari izin, bukan nama peran) — tanpa izin itu tugasnya tidak pernah bisa dibuka atau diselesaikan."""
    from dependencies import has_permission
    from entity_scope import allowed_entities_for
    if not u or u.get("status") != "active":
        return "tidak_aktif"
    if not await has_permission(u, "task", "view"):
        return "tanpa_izin"
    if entity_id not in (await allowed_entities_for(u) or []):
        return "bukan_pt"
    return ""


async def _penerima(assignee_id: str, entity_id: str) -> Dict[str, Any]:
    """Akun pelaksana: lolos `alasan_bukan_penerima` (aktif, ditugaskan di PT tugas, memegang `task.view`); selain itu
    422 berpesan."""
    u = await db.users.find_one({"id": assignee_id}, {"_id": 0})
    kode = await alasan_bukan_penerima(u, entity_id)
    if kode:
        raise _gagal(422, BUKAN_PENERIMA[kode][0].format(nama=(u or {}).get("name") or "Akun ini"))
    return u


async def _beri_tahu_tugas(t: Dict[str, Any], oleh: Dict[str, Any]) -> None:
    """Pelaksana (orang lain) diberi tahu tugas barunya. Galat notifikasi tidak menggagalkan tugas."""
    if t["assignee_id"] == oleh.get("id"):
        return
    try:
        from services import notification_service as ns
        await ns.create_notification(
            notif_type="todo_assigned", title=f"Tugas baru: {t['title'][:80]}",
            body=f"{oleh.get('name', 'Seseorang')} menugaskan Anda{(' · tenggat ' + t['due_date']) if t.get('due_date') else ''}.",
            link="todo-tasks", entity_id=t.get("entity_id"), recipient_role="", recipient_user=t["assignee_id"],
            ref=f"todo:{t['id']}:{t['assignee_id']}", dedupe_scope="ever")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[todo] notifikasi tugas %s gagal diabaikan: %s", t.get("id"), exc)


async def buat(actor: Dict[str, Any], body: Dict[str, Any], entity_id: str, *, boleh_menugaskan: bool,
               sumber: str = "manual", template_id: str = "", period_key: str = "",
               id_tetap: str = "") -> Dict[str, Any]:
    """Buat tugas. Pelaksana bawaan = pembuat. Menugaskan ke orang lain butuh `boleh_menugaskan` (izin `task.assign`)."""
    judul = _teks(body.get("title"), BATAS_JUDUL, "Judul tugas", wajib=True)
    catatan = _teks(body.get("note"), BATAS_CATATAN, "Catatan")
    prio = str(body.get("priority") or "normal").lower()
    if prio not in PRIORITAS:
        raise _gagal(422, "Prioritas harus tinggi, normal, atau rendah.")
    tenggat = _tgl(body.get("due_date"))
    if not tenggat and sumber == "manual":
        hari = await tenggat_bawaan(entity_id)
        if hari > 0:
            tenggat = (date.fromisoformat(hari_ini()) + timedelta(days=hari)).isoformat()
    pelaksana_id = str(body.get("assignee_id") or actor.get("id") or "")
    if pelaksana_id != actor.get("id") and not boleh_menugaskan:
        raise _gagal(403, "Anda tidak berwenang menugaskan pekerjaan kepada orang lain (izin: Tugaskan pekerjaan kepada orang lain).")
    penerima = await _penerima(pelaksana_id, entity_id)   # G4 Tugas I-3 — diri sendiri juga wajib bisa melihat tugasnya
    ref = body.get("doc_ref") or {}
    doc_ref = ({"type": _teks(ref.get("type"), 60, "Jenis dokumen"), "id": _teks(ref.get("id"), 80, "Id dokumen"),
                "number": _teks(ref.get("number"), 80, "Nomor dokumen")} if isinstance(ref, dict) and ref.get("id") else None)
    kunci = str(body.get("client_key") or "").strip()
    uid = str(actor.get("id") or "")
    tid = id_tetap or (f"tdo_{hashlib.sha1(f'{uid}|{kunci}'.encode()).hexdigest()[:12]}" if kunci else new_id("tdo"))
    ada = await db.todo_tasks.find_one({"id": tid}, {"_id": 0})
    if ada:
        return ada          # kirim ulang (kunci sama / periode sama) = tugas yang sama
    sekarang = now_iso()
    doc = {"id": tid, "entity_id": entity_id, "title": judul, "note": catatan, "due_date": tenggat,
           "due_sort": tenggat or "9999-12-31", "priority": prio, "priority_rank": PRIORITAS[prio],
           "assignee_id": penerima["id"], "assignee_name": penerima.get("name", ""),
           "created_by_id": actor.get("id", ""), "created_by_name": actor.get("name", ""),
           "perlu_periksa": bool(body.get("perlu_periksa")) and penerima["id"] != actor.get("id"),
           "status": STATUS_TERBUKA, "doc_ref": doc_ref, "comments": [], "source": sumber, "template_id": template_id,
           "period_key": period_key, "overdue_notified_at": "", "done_at": "", "done_by": "",
           "created_at": sekarang, "updated_at": sekarang}
    try:
        await db.todo_tasks.insert_one(dict(doc))
    except Exception as exc:  # noqa: BLE001 — balapan id turunan (indeks unik `uq_id`): yang menang sudah menulis
        if "duplicate" not in str(exc).lower() and "E11000" not in str(exc):
            raise
        return await db.todo_tasks.find_one({"id": tid}, {"_id": 0}) or doc
    await _beri_tahu_tugas(doc, actor)
    return doc


async def _cakupan_tim(actor: Dict[str, Any]) -> Optional[List[str]]:
    """Id pelaksana yang boleh dilihat pemegang `task.view_team`: `None` = semua; selain itu milik sendiri + anggota tim."""
    from services.data_scope import owner_ids
    return await owner_ids(actor)


def klausa_tampil(actor: Dict[str, Any], tampil_: str, *, tim_ids: Optional[List[str]], view_team: bool) -> Dict[str, Any]:
    uid = str(actor.get("id") or "")
    if tampil_ == "dibuat":
        return {"created_by_id": uid, "assignee_id": {"$ne": uid}}
    if tampil_ == "tim":
        if not view_team:
            raise _gagal(403, "Anda tidak berwenang melihat tugas orang lain (izin: Lihat tugas tim).")
        base: Dict[str, Any] = {"assignee_id": {"$ne": uid}}
        return base if tim_ids is None else {**base, "assignee_id": {"$in": [i for i in tim_ids if i != uid] or ["__tanpa__"]}}
    return {"assignee_id": uid}


async def boleh_buka(actor: Dict[str, Any], t: Dict[str, Any], *, view_team: bool) -> bool:
    uid = str(actor.get("id") or "")
    if uid in (t.get("assignee_id"), t.get("created_by_id")):
        return True
    if not view_team:
        return False
    ids = await _cakupan_tim(actor)
    return ids is None or t.get("assignee_id") in ids


async def ambil(actor: Dict[str, Any], tugas_id: str, *, view_team: bool, ctx: Any) -> Dict[str, Any]:
    """Pagar IDOR: tugas harus di cakupan PT sesi (`ctx`) seketat daftarnya — PT aktif; mode Semua PT = PT penugasan
    (`entity_scope.assert_active_entity_access`; tinjauan akhir G4 Tugas I-2) — lalu bukan pelaksana/pemberi → butuh
    `task.view_team` dalam cakupan data. Selain itu 404 (tidak membocorkan ada)."""
    from entity_scope import assert_active_entity_access
    t = await db.todo_tasks.find_one({"id": tugas_id}, {"_id": 0})
    if not t:
        raise _gagal(404, "Tugas tidak ditemukan.")
    try:
        assert_active_entity_access(t, "todo_tasks", ctx)
    except HTTPException:
        raise _gagal(404, "Tugas tidak ditemukan.")
    if not await boleh_buka(actor, t, view_team=view_team):
        raise _gagal(404, "Tugas tidak ditemukan.")
    return t


async def _simpan(tugas_id: str, set_: Dict[str, Any], syarat: Dict[str, Any]) -> Dict[str, Any]:
    """Ubah bersyarat status (klaim atomik: dua orang menekan bersamaan, satu menang)."""
    hasil = await db.todo_tasks.find_one_and_update(
        {"id": tugas_id, **syarat}, {"$set": {**set_, "updated_at": now_iso()}}, return_document=True, projection={"_id": 0})
    if not hasil:
        raise _gagal(409, "Status tugas sudah berubah — muat ulang daftar.")
    return hasil


async def selesai(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    if t["assignee_id"] != actor.get("id"):
        raise _gagal(403, "Hanya pelaksana tugas yang menyelesaikannya.")
    if t["status"] != STATUS_TERBUKA:
        raise _gagal(409, "Tugas ini tidak sedang terbuka.")
    if t.get("perlu_periksa"):
        return await _simpan(t["id"], {"status": STATUS_PERIKSA, "submitted_at": now_iso()}, {"status": STATUS_TERBUKA})
    return await _simpan(t["id"], {"status": STATUS_SELESAI, "done_at": now_iso(), "done_by": actor.get("name", "")},
                         {"status": STATUS_TERBUKA})


def _pemberi(actor: Dict[str, Any], t: Dict[str, Any]) -> None:
    if t.get("created_by_id") != actor.get("id"):
        raise _gagal(403, "Hanya pemberi tugas yang memeriksa hasilnya.")


async def setujui(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    _pemberi(actor, t)
    return await _simpan(t["id"], {"status": STATUS_SELESAI, "done_at": now_iso(), "done_by": t.get("assignee_name", "")},
                         {"status": STATUS_PERIKSA})


async def kembalikan(actor: Dict[str, Any], t: Dict[str, Any], alasan: str) -> Dict[str, Any]:
    _pemberi(actor, t)
    alasan = _teks(alasan, BATAS_KOMENTAR, "Alasan", wajib=True)
    t2 = await _simpan(t["id"], {"status": STATUS_TERBUKA}, {"status": STATUS_PERIKSA})
    return await komentar(actor, t2, f"Dikembalikan: {alasan}", izinkan_tertutup=True)


async def buka_lagi(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    if actor.get("id") not in (t.get("assignee_id"), t.get("created_by_id")):
        raise _gagal(403, "Hanya pelaksana atau pemberi tugas yang membuka tugas lagi.")
    if t["status"] not in (STATUS_SELESAI, STATUS_BATAL):
        raise _gagal(409, "Tugas ini sedang terbuka.")
    return await _simpan(t["id"], {"status": STATUS_TERBUKA, "done_at": "", "done_by": "", "overdue_notified_at": ""},
                         {"status": t["status"]})


async def batal(actor: Dict[str, Any], t: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    if t.get("created_by_id") != actor.get("id"):
        raise _gagal(403, "Hanya pemberi tugas yang membatalkan tugas.")
    if t["status"] not in AKTIF:
        raise _gagal(409, "Tugas ini sudah selesai atau dibatalkan.")
    return await _simpan(t["id"], {"status": STATUS_BATAL, "done_at": now_iso(), "done_by": actor.get("name", ""),
                                   "alasan_batal": _teks(alasan, BATAS_KOMENTAR, "Alasan")}, {"status": {"$in": list(AKTIF)}})


async def tugaskan_ulang(actor: Dict[str, Any], t: Dict[str, Any], assignee_id: str) -> Dict[str, Any]:
    """Pindah pelaksana (izin `task.assign` dicek router). Tugas harus masih aktif; pelaksana baru diberi tahu."""
    if t["status"] not in AKTIF:
        raise _gagal(409, "Hanya tugas yang masih aktif yang dapat ditugaskan ulang.")
    # Tinjauan akhir G4 Tugas I-2 — alih ke DIRI SENDIRI juga diperiksa (dulu dilewati: tugas PT lain bisa dipegang akun
    # yang tidak ditugaskan di PT itu).
    p = await _penerima(assignee_id, t["entity_id"])
    t2 = await _simpan(t["id"], {"assignee_id": p["id"], "assignee_name": p.get("name", ""), "status": STATUS_TERBUKA,
                                 "overdue_notified_at": "", "perlu_periksa": bool(t.get("perlu_periksa")) and p["id"] != t.get("created_by_id")},
                       {"status": {"$in": list(AKTIF)}})
    await _beri_tahu_tugas(t2, actor)
    return t2


async def komentar(actor: Dict[str, Any], t: Dict[str, Any], teks: str, *, izinkan_tertutup: bool = False) -> Dict[str, Any]:
    teks = _teks(teks, BATAS_KOMENTAR, "Komentar", wajib=True)
    if t["status"] == STATUS_BATAL and not izinkan_tertutup:
        raise _gagal(409, "Tugas yang dibatalkan tidak menerima komentar.")
    k = {"id": new_id("tdc"), "by_id": actor.get("id", ""), "by_name": actor.get("name", ""), "text": teks, "at": now_iso()}
    hasil = await db.todo_tasks.find_one_and_update(
        {"id": t["id"]}, {"$push": {"comments": k}, "$set": {"updated_at": k["at"]}}, return_document=True, projection={"_id": 0})
    return hasil
