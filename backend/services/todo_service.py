"""G4-E (N5-1; permintaan pemilik 29 Nov, keputusan O4-2…O4-4) — TUGAS manual & berulang per staf.

Koleksi `todo_tasks` (per PT, SCOPED; id `tdo_…`): judul, catatan, tenggat, prioritas, pelaksana, pemberi tugas, tautan
dokumen, status (`terbuka` → `selesai` | `batal`; tugas "perlu diperiksa" → `menunggu_periksa` dulu), komentar. Wewenang:

  * `task.view`            — melihat & menyelesaikan tugas yang ditugaskan kepada saya / saya buat, berkomentar;
  * `task.create`          — membuat tugas untuk DIRI SENDIRI;
  * `task.assign`          — menugaskan ke ORANG LAIN (akun aktif yang ditugaskan di PT tugas DAN memegang `task.view`);
  * `task.view_team`       — melihat tugas orang lain dalam cakupan data peran (`data_scope`: tim / semua);
  * `task.template_manage` — templat berulang (lihat bagian bawah berkas).
G8-B (Kotak Kerja) menambah: daftar periksa; tugas dari orang lain dijawab `terima`/`tolak`; tugas TIM (`assignee_id` kosong,
`tim_izin` + gudang) yang diambil salah satu anggotanya; tugas OTOMATIS dari kejadian dokumen (`services/tugas_otomatis.py`)
yang selesai saat pekerjaan dokumennya selesai; dan jejak pendelegasi (`delegasi_ids`) supaya yang meneruskan tetap memantau.
Tidak ada cek nama peran. Selesai dicentang pelaksana (O4-3 usul "dipilih per tugas"): tugas bertanda `perlu_periksa`
menunggu pemberi tugas menyetujui atau mengembalikan. Lewat tenggat diberitahukan ke pemberi tugas satu kali
(`tugas.lewat_tenggat_beri_tahu`). Tugas tidak menyimpan angka uang; judul tugas otomatis (templat) diisi orang, bukan sistem.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db

logger = logging.getLogger(__name__)

STATUS_TERBUKA, STATUS_PERIKSA, STATUS_SELESAI, STATUS_BATAL = "terbuka", "menunggu_periksa", "selesai", "batal"
STATUS = (STATUS_TERBUKA, STATUS_PERIKSA, STATUS_SELESAI, STATUS_BATAL)
AKTIF = (STATUS_TERBUKA, STATUS_PERIKSA)
PRIORITAS = {"tinggi": 0, "normal": 1, "rendah": 2}
SORT_BOLEH = ("due_sort", "updated_at", "created_at", "priority_rank", "title", "status", "assignee_name")
TAMPIL = ("saya", "dibuat", "tim", "selesai")
MENUNGGU, DITERIMA, DITOLAK = "menunggu", "diterima", "ditolak"   # jawaban penerima; "" = tidak ditanya (tugas lama)
OTOMATIS = "otomatis"
BATAS_PERIKSA = 30
#: Nama yang ditulis di tugas yang ditutup sistem (pelaksananya tidak menekan apa pun).
DITUTUP_SISTEM = "Ditutup sistem"
#: Tempat mengerjakan tugas (`kerjakan`) → jenis dokumennya di `dokumen_kerja.PINTU`.
_TEMPAT_KERJA = {"wms_task": "picking_task", "perjalanan_kirim": "perjalanan_kirim"}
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
    out["jumlah_komentar"] = len(out.get("comments") or []) + int(out.pop("jumlah_pesan", 0) or 0)
    periksa = out.get("daftar_periksa") or []
    out["periksa_selesai"], out["periksa_total"] = sum(1 for x in periksa if x.get("selesai")), len(periksa)
    if not detail:
        out.pop("comments", None)
    for k in ("due_sort", "priority_rank", "event_ids", "penonton_ids", "cakup", "izin_kerja"):
        out.pop(k, None)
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


async def akun_nonaktif(ids: Iterable[Any]) -> Set[str]:
    """Dari `ids`: akun yang sudah tidak aktif atau tidak ada."""
    ids = sorted({str(i) for i in ids if i})
    return set(ids) - set(await db.users.distinct("id", {"id": {"$in": ids}, "status": "active"})) if ids else set()


async def tandai_penerima(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tugas berjalan yang dipegang akun nonaktif diberi `penerima_nonaktif`, supaya diteruskan."""
    mati = await akun_nonaktif(t.get("assignee_id") for t in docs if t.get("status") in AKTIF)
    return [{**t, "penerima_nonaktif": True} if t.get("status") in AKTIF and t.get("assignee_id") in mati else t for t in docs]


async def kabari_penerima_nonaktif(t: Dict[str, Any]) -> None:
    """Yang menunggu hasil tugas ini dikabari sekali per penerima yang tidak aktif."""
    calon = [*reversed(t.get("delegasi_ids") or []), t.get("created_by_id") or ""]
    mati = await akun_nonaktif(calon)
    await kabari(t, next((i for i in calon if i and i not in mati), ""), {}, f"Penerima tugas tidak aktif: {t['title']}",
                 f"{t.get('assignee_name') or 'Penerimanya'} sudah tidak aktif. Teruskan tugasnya ke orang lain atau batalkan.",
                 f"nonaktif:{t['assignee_id']}", sekali=True)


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
    if not t["assignee_id"] or t["assignee_id"] == oleh.get("id"):
        return
    try:
        from services import notification_service as ns
        from services.payment_code_service import label_tanggal
        await ns.create_notification(
            notif_type="todo_assigned", title=f"Tugas baru: {t['title'][:80]}",
            body=f"{oleh.get('name', 'Seseorang')} menugaskan Anda{(' · tenggat ' + label_tanggal(t['due_date'])) if t.get('due_date') else ''}.",
            link="todo-tasks", entity_id=t.get("entity_id"), recipient_role="", recipient_user=t["assignee_id"],
            ref=f"todo:{t['id']}:{t['assignee_id']}", dedupe_scope="ever")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[todo] notifikasi tugas %s gagal diabaikan: %s", t.get("id"), exc)


async def kabari(t: Dict[str, Any], uid: str, oleh: Dict[str, Any], judul: str, isi: str, peristiwa: str, *, sekali: bool = False) -> None:
    """Kabar satu peristiwa tugas ke satu orang (ditolak, pesan baru, disebut). Galatnya tidak menggagalkan aksi."""
    if not uid or uid == oleh.get("id"):
        return
    try:
        from services import notification_service as ns
        await ns.create_notification(notif_type="todo_kabar", title=judul[:140], body=isi[:300], link="todo-tasks",
                                     entity_id=t.get("entity_id"), recipient_role="", recipient_user=uid,
                                     ref=f"todo_{peristiwa}:{t['id']}:{uid}", **({"dedupe_scope": "ever"} if sekali else {}))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[todo] kabar tugas %s gagal diabaikan: %s", t.get("id"), exc)


def _susun_periksa(isi: Any, lama: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Daftar periksa dari layar: teks (baris baru) atau {id, teks}; centang butir lama dipertahankan."""
    pegang = {x["id"]: x for x in lama or []}
    out: List[Dict[str, Any]] = []
    for x in isi or []:
        teks = _teks(x.get("teks") if isinstance(x, dict) else x, BATAS_JUDUL, "Butir daftar periksa")
        if not teks:
            continue
        ada = pegang.get(str(x.get("id") or "")) if isinstance(x, dict) else None
        out.append({**ada, "teks": teks} if ada else {"id": new_id("tdp"), "teks": teks, "selesai": False, "oleh": "", "pada": ""})
    if len(out) > BATAS_PERIKSA:
        raise _gagal(422, f"Daftar periksa maksimal {BATAS_PERIKSA} butir.")
    return out


def dokumen_tugas(*, tid: str, entity_id: str, judul: str, catatan: str = "", tenggat: str = "", prioritas: str = "normal",
                  pelaksana: Optional[Dict[str, Any]] = None, pemberi: Optional[Dict[str, Any]] = None,
                  doc_ref: Optional[Dict[str, Any]] = None, sumber: str = "manual", **lain: Any) -> Dict[str, Any]:
    """Bentuk SATU dokumen `todo_tasks` — dipakai tugas manual/berulang (`buat`) dan tugas otomatis."""
    sekarang = now_iso()
    pelaksana, pemberi = pelaksana or {}, pemberi or {}
    return {"id": tid, "entity_id": entity_id, "title": judul, "note": catatan, "due_date": tenggat,
            "due_sort": tenggat or "9999-12-31", "priority": prioritas, "priority_rank": PRIORITAS[prioritas],
            "assignee_id": pelaksana.get("id", ""), "assignee_name": pelaksana.get("name", ""),
            "created_by_id": pemberi.get("id", ""), "created_by_name": pemberi.get("name", ""), "perlu_periksa": False,
            "status": STATUS_TERBUKA, "doc_ref": doc_ref, "comments": [], "source": sumber, "template_id": "", "period_key": "",
            "overdue_notified_at": "", "done_at": "", "done_by": "", "done_by_id": "", "jawaban": "", "daftar_periksa": [],
            "delegasi_ids": [], "penonton_ids": [], "jumlah_pesan": 0,
            "created_at": sekarang, "updated_at": sekarang, **lain}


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
    if doc_ref:
        doc_ref = await _tautan_sah(doc_ref, actor, penerima)
    periksa = _susun_periksa(body.get("daftar_periksa"))
    kunci = str(body.get("client_key") or "").strip()
    uid = str(actor.get("id") or "")
    tid = id_tetap or (f"tdo_{hashlib.sha1(f'{uid}|{kunci}'.encode()).hexdigest()[:12]}" if kunci else new_id("tdo"))
    ada = await db.todo_tasks.find_one({"id": tid}, {"_id": 0})
    if ada:
        return ada          # kirim ulang (kunci sama / periode sama) = tugas yang sama
    lain_orang = penerima["id"] != actor.get("id")
    doc = dokumen_tugas(tid=tid, entity_id=entity_id, judul=judul, catatan=catatan, tenggat=tenggat, prioritas=prio,
                        pelaksana=penerima, pemberi=actor, doc_ref=doc_ref, sumber=sumber, template_id=template_id,
                        period_key=period_key, perlu_periksa=bool(body.get("perlu_periksa")) and lain_orang,
                        daftar_periksa=periksa, jawaban=MENUNGGU if lain_orang and sumber == "manual" else "")
    try:
        await db.todo_tasks.insert_one(dict(doc))
    except Exception as exc:  # noqa: BLE001 — balapan id turunan (indeks unik `uq_id`): yang menang sudah menulis
        if "duplicate" not in str(exc).lower() and "E11000" not in str(exc):
            raise
        return await db.todo_tasks.find_one({"id": tid}, {"_id": 0}) or doc
    await _beri_tahu_tugas(doc, actor)
    return doc


async def _tautan_sah(ref: Dict[str, Any], actor: Dict[str, Any], penerima: Dict[str, Any]) -> Dict[str, Any]:
    """Tautan dokumen ikut pagar dokumennya: pemberi dan pelaksana harus boleh membukanya. Nomornya dibaca dari dokumennya."""
    from services import dokumen_kerja as dk
    dok = await dk.muat(ref["type"], ref["id"])
    if dok is None or not await dk.boleh_lihat(actor, ref["type"], dok):
        raise _gagal(404, "Dokumen yang ditautkan tidak ditemukan.")
    if penerima["id"] != actor.get("id") and not await dk.boleh_lihat(penerima, ref["type"], dok):
        raise _gagal(422, f"{penerima.get('name') or 'Penerima tugas'} tidak bisa membuka dokumen ini. Pilih orang lain, "
                          "atau buat tugasnya tanpa tautan dokumen.")
    return {**ref, "number": dk.nomor(ref["type"], dok) or ref.get("number") or ""}


async def tautan(t: Dict[str, Any]) -> List[Tuple[str, Optional[Dict[str, Any]]]]:
    """Dokumen tugas ini: yang ditautkan, dan tempat mengerjakannya bila itu dokumen lain. Kosong = tugas tanpa dokumen."""
    from services import dokumen_kerja as dk
    ref, kerja = t.get("doc_ref") or {}, t.get("kerjakan") or {}
    isi = [(ref.get("type"), ref.get("id")), (_TEMPAT_KERJA.get(kerja.get("type") or ""), kerja.get("id"))]
    return [(jenis, await dk.muat(jenis, did)) for jenis, did in isi if jenis and did]


async def boleh_dokumennya(orang: Dict[str, Any], dokumen: List[Tuple[str, Optional[Dict[str, Any]]]]) -> bool:
    """Orang ini boleh membuka dokumen tugasnya, lewat dokumennya sendiri atau lewat tempat mengerjakannya."""
    from services import dokumen_kerja as dk
    return not dokumen or any([await dk.boleh_lihat(orang, jenis, dok) for jenis, dok in dokumen])


async def alasan_bukan_pelaksana(u: Optional[Dict[str, Any]], t: Dict[str, Any],
                                 dokumen: List[Tuple[str, Optional[Dict[str, Any]]]]) -> str:
    """'' bila akun ini boleh MENGERJAKAN tugas `t`; selain itu kalimat penolakannya. Dipakai saat meneruskan dan di pilihan
    orangnya: boleh menerima tugas di PT itu, memegang izin pekerjaannya, bekerja di gudangnya, dan boleh membuka dokumennya."""
    from dependencies import has_permission
    nama = (u or {}).get("name") or "Akun ini"
    kode = await alasan_bukan_penerima(u, t["entity_id"])
    if kode:
        return BUKAN_PENERIMA[kode][0].format(nama=nama)
    izin = str(t.get("izin_kerja") or "")
    if (t.get("tim_izin") and not await _anggota_tim(u, t)) or (izin and not await has_permission(u, *izin.split(".", 1))):
        return f"{nama} tidak memegang izin pekerjaan ini atau tidak bekerja di gudangnya. Pilih orang lain."
    return "" if await boleh_dokumennya(u, dokumen) else f"{nama} tidak bisa membuka dokumen ini. Pilih orang lain."


async def _cakupan_tim(actor: Dict[str, Any]) -> Optional[List[str]]:
    """Id pelaksana yang boleh dilihat pemegang `task.view_team`: `None` = semua; selain itu milik sendiri + anggota tim."""
    from services.data_scope import owner_ids
    return await owner_ids(actor)


async def saring_pt(actor: Dict[str, Any], dasar: Dict[str, Any]) -> Dict[str, Any]:
    """Cakupan PT daftar tugas = `dasar`. Yang bekerja per gudang (G3-A, hanya di pintu gudang): tugas PT penugasannya,
    ditambah dari PT lain hanya tugas tim gudang tempat kerjanya dan yang menyangkut dirinya (diambil, diserahkan, dipantau)."""
    from request_context import pt_gudang
    if not pt_gudang(actor):
        return dasar
    from entity_scope import penugasan_pt
    from services.lingkup_gudang import lingkup_gudang
    ids = await lingkup_gudang(actor)
    return {"$or": [{"entity_id": {"$in": await penugasan_pt(actor)}},
                    *({k: actor["id"]} for k in ("assignee_id", "delegasi_ids", "penonton_ids")),
                    {"tim_gudang_id": {"$nin": ["", None]} if ids is None else {"$in": ids}}]}


async def klausa_tugas_tim(actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tugas tim yang belum diambil siapa pun dan boleh dikerjakan pelaku: ia memegang izinnya dan gudangnya cocok dengan
    lokasi kerjanya."""
    from dependencies import permission_matrix
    perms = (await permission_matrix()).get(actor.get("role") or "", {}) or {}
    izin = [f"{res}.{act}" for res, acts in perms.items() for act in acts or []]
    if not izin:
        return None
    from services import location_scope as lok
    gudang = await lok.home_warehouse_ids(actor)
    pagar = await lok.warehouse_ids_for(actor)
    boleh = gudang if pagar is None else pagar
    return {"assignee_id": "", "tim_izin": {"$in": izin},
            **({} if boleh is None else {"tim_gudang_id": {"$in": ["", *boleh]}})}


async def tugas_tim_giliran(actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`klausa_tugas_tim` untuk daftar "Giliran saya". Peran pengawas memegang hampir semua izin tetapi bukan pelaksananya, jadi
    baginya tugas tim ditaruh di "Tim saya" (tetap boleh ia ambil bila izinnya ada)."""
    from role_registry import category_of
    if category_of(actor.get("role")) == "pengawas":   # tata-letak: memilih tab tempat tugas tim tampil
        return None
    return await klausa_tugas_tim(actor)


def klausa_tampil(actor: Dict[str, Any], tampil_: str, *, tim_ids: Optional[List[str]], view_team: bool,
                  tugas_tim: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    uid = str(actor.get("id") or "")
    if tampil_ == "dibuat":   # yang saya berikan + yang saya teruskan (delegasi)
        return {"assignee_id": {"$ne": uid}, "$or": [{"created_by_id": uid}, {"delegasi_ids": uid}]}
    if tampil_ == "tim":
        if not view_team:
            raise _gagal(403, "Anda tidak berwenang melihat tugas orang lain (izin: Lihat tugas tim).")
        base: Dict[str, Any] = {"assignee_id": {"$ne": uid}}
        if tim_ids is None:
            return base
        milik = {"assignee_id": {"$in": [i for i in tim_ids if i != uid] or ["__tanpa__"]}}
        return {"$or": [milik, tugas_tim]} if tugas_tim else milik
    if tampil_ == "selesai":
        return {"$or": [{"assignee_id": uid}, {"created_by_id": uid}, {"delegasi_ids": uid}],
                "status": {"$in": [STATUS_SELESAI, STATUS_BATAL]}}
    # yang saya tolak kembali ke pemberinya; tugas tim yang belum diambil tampil bagi semua anggota timnya
    saya = {"assignee_id": uid, "jawaban": {"$ne": DITOLAK}}
    return {"$or": [saya, tugas_tim]} if tugas_tim else saya


def klausa_kembali(uid: str) -> Dict[str, Any]:
    """Tugas yang diberikan/diteruskan pelaku dan kini menunggunya lagi: hasilnya perlu ia periksa, atau penerimanya menolak."""
    return {"assignee_id": {"$ne": uid}, "$or": [
        {"created_by_id": uid, "status": STATUS_PERIKSA},
        {"status": STATUS_TERBUKA, "jawaban": DITOLAK, "delegasi_ids": uid},
        {"status": STATUS_TERBUKA, "jawaban": DITOLAK, "created_by_id": uid, "delegasi_ids.0": {"$exists": False}}]}


def cocok_tim(k: Optional[Dict[str, Any]], t: Dict[str, Any]) -> bool:
    """`klausa_tugas_tim` dibaca pada satu dokumen: timnya cocok, siapa pun yang sedang memegangnya."""
    return bool(k and t.get("tim_izin") in k["tim_izin"]["$in"]
                and ("tim_gudang_id" not in k or (t.get("tim_gudang_id") or "") in k["tim_gudang_id"]["$in"]))


async def _anggota_tim(actor: Dict[str, Any], t: Dict[str, Any]) -> bool:
    """Pelaku anggota tim tugas ini."""
    return cocok_tim(await klausa_tugas_tim(actor), t)


async def _tim_saya(actor: Dict[str, Any], t: Dict[str, Any]) -> bool:
    """Tugas tim yang belum diambil ini boleh dibuka/diambil pelaku."""
    return bool(t.get("tim_izin")) and not t.get("assignee_id") and await _anggota_tim(actor, t)


async def boleh_buka(actor: Dict[str, Any], t: Dict[str, Any], *, view_team: bool) -> bool:
    uid = str(actor.get("id") or "")
    if uid and uid in (t.get("assignee_id"), t.get("created_by_id"), *(t.get("delegasi_ids") or []),
                       *(t.get("penonton_ids") or [])):
        return True
    if await _tim_saya(actor, t):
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
    if getattr(ctx, "lintas_pt_gudang", False):
        if not await db.todo_tasks.find_one({"$and": [{"id": tugas_id}, await saring_pt(actor, {})]}, {"_id": 0, "id": 1}):
            raise _gagal(404, "Tugas tidak ditemukan.")
    else:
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
    if t.get("jawaban") == DITOLAK:
        raise _gagal(409, "Tugas ini sudah Anda tolak dan kembali ke pemberinya.")
    if t.get("selesai_otomatis"):
        raise _gagal(409, "Tugas ini selesai sendiri begitu pekerjaan di dokumennya selesai. Buka dokumennya untuk mengerjakannya.")
    jawab = {"jawaban": DITERIMA} if t.get("jawaban") == MENUNGGU else {}   # langsung dikerjakan = diterima
    if t.get("perlu_periksa"):
        return await _simpan(t["id"], {"status": STATUS_PERIKSA, "submitted_at": now_iso(), **jawab}, {"status": STATUS_TERBUKA})
    return await _simpan(t["id"], {"status": STATUS_SELESAI, "done_at": now_iso(), "done_by": actor.get("name", ""),
                                   "done_by_id": actor.get("id", ""), **jawab}, {"status": STATUS_TERBUKA})


def _pelaksana_aktif(actor: Dict[str, Any], t: Dict[str, Any], pesan: str) -> None:
    if t.get("assignee_id") != actor.get("id"):
        raise _gagal(403, pesan)
    if t["status"] != STATUS_TERBUKA:
        raise _gagal(409, "Tugas ini tidak sedang terbuka.")


async def terima(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    _pelaksana_aktif(actor, t, "Hanya penerima tugas yang menerima atau menolaknya.")
    return await _simpan(t["id"], {"jawaban": DITERIMA, "dijawab_at": now_iso()},
                         {"assignee_id": actor["id"], "status": STATUS_TERBUKA, "jawaban": MENUNGGU})


async def tolak(actor: Dict[str, Any], t: Dict[str, Any], alasan: str) -> Dict[str, Any]:
    """Penerima menolak dengan alasan. Tugas tim kembali ke timnya; selain itu kembali ke yang memberikannya, di Giliran saya
    miliknya, untuk diserahkan ke orang lain atau dibatalkan."""
    _pelaksana_aktif(actor, t, "Hanya penerima tugas yang menerima atau menolaknya.")
    alasan = _teks(alasan, BATAS_KOMENTAR, "Alasan menolak", wajib=True)
    if t.get("jawaban") != MENUNGGU:
        raise _gagal(409, "Tugas ini sudah Anda terima. Sampaikan kendalanya di obrolan tugas supaya pemberinya memutuskan.")
    syarat = {"assignee_id": actor["id"], "status": STATUS_TERBUKA, "jawaban": MENUNGGU}
    if t.get("tim_izin"):
        t2 = await _simpan(t["id"], {"assignee_id": "", "assignee_name": "", "jawaban": "", "alasan_tolak": alasan,
                                     "ditolak_oleh": actor.get("name", "")}, syarat)
    else:
        t2 = await _simpan(t["id"], {"jawaban": DITOLAK, "alasan_tolak": alasan, "ditolak_oleh": actor.get("name", ""),
                                     "dijawab_at": now_iso()}, syarat)
    await kabari(t2, pemantau(t2), actor, f"Tugas ditolak: {t['title']}",
                 f"{actor.get('name', 'Penerima')} menolak: {alasan}. Serahkan ke orang lain atau batalkan tugasnya.", "tolak")
    return t2


def pemantau(t: Dict[str, Any]) -> str:
    """Yang menunggu hasil tugas ini: pendelegasi terakhir, atau pemberinya."""
    return ((t.get("delegasi_ids") or [])[-1:] or [t.get("created_by_id") or ""])[0]


async def ambil_tugas_tim(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    """Salah satu anggota tim mengerjakannya. Dua orang menekan bersamaan: yang kedua diberi tahu sudah diambil."""
    if t.get("assignee_id"):
        raise _gagal(409, f"Tugas ini sudah dikerjakan {t.get('assignee_name') or 'orang lain'}.")
    if not await _tim_saya(actor, t):
        raise _gagal(403, "Tugas ini untuk tim lain.")
    return await _simpan(t["id"], {"assignee_id": actor["id"], "assignee_name": actor.get("name", ""), "jawaban": DITERIMA,
                                   "dijawab_at": now_iso()}, {"assignee_id": "", "status": STATUS_TERBUKA})


async def lepas_tugas_tim(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    _pelaksana_aktif(actor, t, "Hanya yang mengambil tugas ini yang melepasnya.")
    if not t.get("tim_izin"):
        raise _gagal(409, "Tugas ini diberikan langsung kepada Anda, bukan tugas tim.")
    return await _simpan(t["id"], {"assignee_id": "", "assignee_name": "", "jawaban": ""},
                         {"assignee_id": actor["id"], "status": STATUS_TERBUKA})


async def centang(actor: Dict[str, Any], t: Dict[str, Any], butir_id: str, selesai_: bool) -> Dict[str, Any]:
    if actor.get("id") not in (t.get("assignee_id"), t.get("created_by_id")):
        raise _gagal(403, "Hanya pelaksana atau pemberi tugas yang mencentang daftar periksanya.")
    if t["status"] not in AKTIF:
        raise _gagal(409, "Tugas ini sudah selesai atau dibatalkan.")
    hasil = await db.todo_tasks.find_one_and_update(
        {"id": t["id"], "daftar_periksa.id": butir_id, "status": {"$in": list(AKTIF)}},
        {"$set": {"daftar_periksa.$.selesai": bool(selesai_), "daftar_periksa.$.oleh": actor.get("name", "") if selesai_ else "",
                  "daftar_periksa.$.pada": now_iso() if selesai_ else "", "updated_at": now_iso()}},
        return_document=True, projection={"_id": 0})
    if not hasil:
        raise _gagal(404, "Butir daftar periksa tidak ditemukan. Muat ulang tugasnya.")
    return hasil


async def ubah(actor: Dict[str, Any], t: Dict[str, Any], isi: Dict[str, Any]) -> Dict[str, Any]:
    """Pemberi mengubah isi tugas yang masih aktif (judul, catatan, tenggat, prioritas, daftar periksa)."""
    if t.get("created_by_id") != actor.get("id"):
        raise _gagal(403, "Hanya pemberi tugas yang mengubah isinya.")
    if t["status"] not in AKTIF:
        raise _gagal(409, "Tugas ini sudah selesai atau dibatalkan.")
    set_: Dict[str, Any] = {}
    if isi.get("title") is not None:
        set_["title"] = _teks(isi["title"], BATAS_JUDUL, "Judul tugas", wajib=True)
    if isi.get("note") is not None:
        set_["note"] = _teks(isi["note"], BATAS_CATATAN, "Catatan")
    if isi.get("priority") is not None:
        if isi["priority"] not in PRIORITAS:
            raise _gagal(422, "Prioritas harus tinggi, normal, atau rendah.")
        set_.update(priority=isi["priority"], priority_rank=PRIORITAS[isi["priority"]])
    if isi.get("due_date") is not None:
        tgl = _tgl(isi["due_date"])
        set_.update(due_date=tgl, due_sort=tgl or "9999-12-31", overdue_notified_at="")
    if isi.get("daftar_periksa") is not None:
        set_["daftar_periksa"] = _susun_periksa(isi["daftar_periksa"], t.get("daftar_periksa"))
    return await _simpan(t["id"], set_, {"status": {"$in": list(AKTIF)}}) if set_ else t


def _pemberi(actor: Dict[str, Any], t: Dict[str, Any]) -> None:
    if t.get("created_by_id") != actor.get("id"):
        raise _gagal(403, "Hanya pemberi tugas yang memeriksa hasilnya.")


async def setujui(actor: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    _pemberi(actor, t)
    return await _simpan(t["id"], {"status": STATUS_SELESAI, "done_at": now_iso(), "done_by": t.get("assignee_name", ""),
                                   "done_by_id": t.get("assignee_id", "")}, {"status": STATUS_PERIKSA})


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
    if t.get("source") == OTOMATIS:
        raise _gagal(409, "Tugas ini dibuat dan ditutup mengikuti dokumennya. Buat tugas baru bila masih ada yang harus dikerjakan.")
    return await _simpan(t["id"], {"status": STATUS_TERBUKA, "done_at": "", "done_by": "", "done_by_id": "", "overdue_notified_at": ""},
                         {"status": t["status"]})


async def batal(actor: Dict[str, Any], t: Dict[str, Any], alasan: str = "") -> Dict[str, Any]:
    if t.get("created_by_id") != actor.get("id"):
        raise _gagal(403, "Hanya pemberi tugas yang membatalkan tugas.")
    if t["status"] not in AKTIF:
        raise _gagal(409, "Tugas ini sudah selesai atau dibatalkan.")
    return await _simpan(t["id"], {"status": STATUS_BATAL, "done_at": now_iso(), "done_by": actor.get("name", ""),
                                   "done_by_id": actor.get("id", ""), "alasan_batal": _teks(alasan, BATAS_KOMENTAR, "Alasan")}, {"status": {"$in": list(AKTIF)}})


async def tugaskan_ulang(actor: Dict[str, Any], t: Dict[str, Any], assignee_id: str) -> Dict[str, Any]:
    """Pindah pelaksana (izin `task.assign` dicek router). Tugas harus masih aktif; pelaksana baru diberi tahu."""
    if t["status"] not in AKTIF:
        raise _gagal(409, "Hanya tugas yang masih aktif yang dapat ditugaskan ulang.")
    # Tinjauan akhir G4 Tugas I-2 — alih ke DIRI SENDIRI juga diperiksa (dulu dilewati: tugas PT lain bisa dipegang akun
    # yang tidak ditugaskan di PT itu).
    p = await db.users.find_one({"id": assignee_id}, {"_id": 0})
    alasan = await alasan_bukan_pelaksana(p, t, await tautan(t))
    if alasan:
        raise _gagal(422, alasan)
    lain_orang = p["id"] != actor.get("id")
    set_ = {"assignee_id": p["id"], "assignee_name": p.get("name", ""), "status": STATUS_TERBUKA, "overdue_notified_at": "",
            "perlu_periksa": bool(t.get("perlu_periksa")) and p["id"] != t.get("created_by_id"),
            "jawaban": MENUNGGU if lain_orang else DITERIMA, "alasan_tolak": "", "ditolak_oleh": "",
            # yang meneruskan tetap memantau di "Saya minta"; pemberinya sendiri sudah tercatat di created_by_id
            "delegasi_ids": [i for i in dict.fromkeys([*(t.get("delegasi_ids") or []), actor.get("id", "")])
                             if i and i not in (p["id"], t.get("created_by_id"))]}
    t2 = await _simpan(t["id"], set_, {"status": {"$in": list(AKTIF)}})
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
